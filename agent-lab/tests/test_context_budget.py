'''离线测试：TokenCounter 注入、预算拆分口径、阈值与配置钳制。'''

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentlab import config
from agentlab.context_budget import (
    HeuristicTokenCounter,
    estimate_request_tokens,
    estimate_text_tokens,
    evaluate_budget,
)


class FixedTokenCounter:
    name = 'fixed-v1'

    def __init__(self, value=7):
        self.value = value

    def count_text(self, text: str) -> int:
        return self.value if text else 0


class ContextBudgetTests(unittest.TestCase):
    def setUp(self):
        self.env_keys = (
            'MODEL_CONTEXT_TOKENS',
            'CONTEXT_TRIGGER_RATIO',
            'RESERVED_OUTPUT_TOKENS',
            'L2B_KEEP_RECENT_TURNS',
            'SUMMARY_TIMEOUT_SECONDS',
        )
        self.old_env = {key: os.environ.get(key) for key in self.env_keys}
        for key in self.env_keys:
            os.environ.pop(key, None)

    def tearDown(self):
        for key, old in self.old_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old

    def test_heuristic_counter_is_deterministic_and_zero_dependency(self):
        counter = HeuristicTokenCounter()
        self.assertEqual(counter.name, 'heuristic-v1')
        self.assertEqual(counter.count_text(''), 0)
        self.assertEqual(counter.count_text('abcd'), 1)
        self.assertEqual(counter.count_text('abcde'), 2)
        self.assertEqual(counter.count_text('你好'), 2)
        self.assertEqual(counter.count_text('你好abcd'), 3)
        self.assertEqual(estimate_text_tokens('你好abcd', counter), 3)
        self.assertEqual(estimate_text_tokens('你好abcd', counter), 3)

    def test_injectable_stub_breakdown_covers_all_request_parts(self):
        counter = FixedTokenCounter(7)
        messages = [
            {'role': 'system', 'content': '系统提示'},
            {'role': 'user', 'content': '任务'},
            {
                'role': 'assistant',
                'content': '先调用工具',
                'tool_calls': [{
                    'id': 'c1',
                    'type': 'function',
                    'function': {'name': 'list_dir', 'arguments': '{"path":"."}'},
                }],
            },
            {'role': 'tool', 'tool_call_id': 'c1', 'content': '{"entries":[]}'},
        ]
        tools = [{
            'type': 'function',
            'function': {
                'name': 'list_dir',
                'description': '列出目录',
                'parameters': {'type': 'object', 'properties': {'path': {'type': 'string'}}},
            },
        }]
        first = estimate_request_tokens(
            messages,
            tools,
            token_counter=counter,
            reserved_output_tokens=100,
        )
        second = estimate_request_tokens(
            messages,
            tools,
            token_counter=counter,
            reserved_output_tokens=100,
        )
        self.assertEqual(first, second)
        self.assertEqual(first['token_counter'], 'fixed-v1')
        self.assertEqual(first['system_tokens'], 11)
        self.assertEqual(first['conversation_tokens'], 40)
        self.assertEqual(first['tool_schema_tokens'], 15)
        self.assertEqual(first['input_tokens'], 66)
        self.assertEqual(first['reserved_output_tokens'], 100)
        self.assertEqual(first['total_tokens'], 166)

        no_tools = estimate_request_tokens(
            messages,
            [],
            token_counter=counter,
            reserved_output_tokens=100,
        )
        self.assertEqual(no_tools['tool_schema_tokens'], 0)
        self.assertEqual(no_tools['total_tokens'], 151)

        no_reserve = estimate_request_tokens(
            messages,
            tools,
            token_counter=counter,
            reserved_output_tokens=0,
        )
        self.assertEqual(no_reserve['total_tokens'], 66)

        more_system = estimate_request_tokens(
            [{'role': 'system', 'content': '更长系统提示'}] + messages[1:],
            tools,
            token_counter=counter,
            reserved_output_tokens=100,
        )
        self.assertEqual(more_system['system_tokens'], 11)
        longer = FixedTokenCounter(8)
        more_system2 = estimate_request_tokens(
            messages,
            tools,
            token_counter=longer,
            reserved_output_tokens=100,
        )
        self.assertGreater(more_system2['total_tokens'], first['total_tokens'])

    def test_evaluate_budget_is_strict_and_reports_threshold(self):
        policy = {
            'model_context_tokens': 1000,
            'context_trigger_ratio': 0.75,
            'reserved_output_tokens': 100,
        }
        at_limit = evaluate_budget({'total_tokens': 750}, policy)
        self.assertFalse(at_limit['triggered'])
        self.assertEqual(at_limit['trigger_reason'], 'below_threshold')
        self.assertEqual(at_limit['context_trigger_tokens'], 750)
        self.assertEqual(at_limit['reserved_output_tokens'], 100)

        above = evaluate_budget({'total_tokens': 751}, policy)
        self.assertTrue(above['triggered'])
        self.assertEqual(above['trigger_reason'], 'token_threshold_exceeded')

    def test_context_policy_defaults_and_clamping(self):
        policy = config.context_policy()
        self.assertEqual(policy['model_context_tokens'], 64000)
        self.assertEqual(policy['context_trigger_ratio'], 0.75)
        self.assertEqual(policy['context_trigger_tokens'], 48000)
        self.assertEqual(policy['reserved_output_tokens'], 4096)
        self.assertEqual(policy['l2b_keep_recent_turns'], 4)
        self.assertEqual(policy['summary_timeout_seconds'], 30)
        self.assertEqual(policy['token_counter'], 'heuristic-v1')
        for key in (
            'keep_recent_tool_results',
            'old_tool_result_max_chars',
            'tool_result_budget_chars',
            'pin_last_error',
            'pin_last_write',
            'type_aware_preview',
        ):
            self.assertIn(key, policy)

        os.environ['MODEL_CONTEXT_TOKENS'] = '1'
        os.environ['CONTEXT_TRIGGER_RATIO'] = '9'
        os.environ['RESERVED_OUTPUT_TOKENS'] = '999999'
        os.environ['L2B_KEEP_RECENT_TURNS'] = '0'
        os.environ['SUMMARY_TIMEOUT_SECONDS'] = '9999'
        clamped = config.context_policy()
        self.assertEqual(clamped['model_context_tokens'], 1024)
        self.assertEqual(clamped['context_trigger_ratio'], 0.95)
        self.assertEqual(clamped['reserved_output_tokens'], 512)
        self.assertEqual(clamped['l2b_keep_recent_turns'], 1)
        self.assertEqual(clamped['summary_timeout_seconds'], 300)

        os.environ['MODEL_CONTEXT_TOKENS'] = 'abc'
        os.environ['CONTEXT_TRIGGER_RATIO'] = 'not-a-number'
        os.environ['RESERVED_OUTPUT_TOKENS'] = 'abc'
        os.environ['L2B_KEEP_RECENT_TURNS'] = 'abc'
        os.environ['SUMMARY_TIMEOUT_SECONDS'] = 'abc'
        recovered = config.context_policy()
        self.assertEqual(recovered['model_context_tokens'], 64000)
        self.assertEqual(recovered['context_trigger_ratio'], 0.75)
        self.assertEqual(recovered['reserved_output_tokens'], 4096)
        self.assertEqual(recovered['l2b_keep_recent_turns'], 4)
        self.assertEqual(recovered['summary_timeout_seconds'], 30)


if __name__ == '__main__':
    unittest.main()

