'''离线测试：OpenAI 兼容适配层的响应解析。'''

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentlab.llm import openai_compat
from agentlab.llm.openai_compat import OpenAIModel


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return json.dumps(self.payload).encode('utf-8')


class OpenAIModelTests(unittest.TestCase):
    def _model_with(self, payload):
        original = openai_compat.urllib.request.urlopen
        openai_compat.urllib.request.urlopen = lambda req, timeout=60: FakeResponse(payload)
        self.addCleanup(lambda: setattr(openai_compat.urllib.request, 'urlopen', original))
        return OpenAIModel('k', 'http://example.test/v1', 'test-model')

    def test_tool_decision_keeps_content_reasoning_usage(self):
        payload = {
            'choices': [{
                'message': {
                    'role': 'assistant',
                    'content': '先看目录结构',
                    'reasoning_content': '需要确认项目布局',
                    'tool_calls': [{
                        'id': 'call_1',
                        'type': 'function',
                        'function': {'name': 'list_dir', 'arguments': '{"path": "."}'},
                    }],
                },
            }],
            'usage': {'prompt_tokens': 12, 'completion_tokens': 7, 'total_tokens': 19},
        }
        decision = self._model_with(payload).decide([{'role': 'user', 'content': 'hi'}], [])
        self.assertEqual(decision['type'], 'tool')
        self.assertEqual(decision['tool_calls'][0]['name'], 'list_dir')
        self.assertEqual(decision['tool_calls'][0]['arguments'], {'path': '.'})
        self.assertEqual(decision['content'], '先看目录结构')
        self.assertEqual(decision['reasoning'], '需要确认项目布局')
        self.assertEqual(decision['usage']['total_tokens'], 19)

    def test_final_decision(self):
        payload = {
            'choices': [{'message': {'role': 'assistant', 'content': '答案', 'reasoning_content': ''}}],
            'usage': {'total_tokens': 3},
        }
        decision = self._model_with(payload).decide([], [])
        self.assertEqual(decision['type'], 'final')
        self.assertEqual(decision['answer'], '答案')
        self.assertEqual(decision['usage'], {'total_tokens': 3})

    def test_empty_tools_omits_tools_and_tool_choice_from_payload(self):
        captured = []
        payload = {
            'choices': [{'message': {'role': 'assistant', 'content': '{}'}}],
        }
        original = openai_compat.urllib.request.urlopen

        def fake_urlopen(req, timeout=60):
            captured.append(json.loads(req.data.decode('utf-8')))
            return FakeResponse(payload)

        openai_compat.urllib.request.urlopen = fake_urlopen
        self.addCleanup(lambda: setattr(openai_compat.urllib.request, 'urlopen', original))
        model = OpenAIModel('k', 'http://example.test/v1', 'test-model')
        messages = [{'role': 'user', 'content': '摘要输入'}]
        model.decide(messages, [])
        tools = [{'type': 'function', 'function': {'name': 'list_dir'}}]
        model.decide(messages, tools)

        self.assertNotIn('tools', captured[0])
        self.assertNotIn('tool_choice', captured[0])
        self.assertEqual(captured[1]['tools'], tools)
        self.assertEqual(captured[1]['tool_choice'], 'auto')


if __name__ == '__main__':
    unittest.main()

