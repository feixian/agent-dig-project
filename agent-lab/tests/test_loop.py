'''离线测试：用 stub Model 验证循环 / 校验 / 白名单 / 步数上限 / 过程事件。'''

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentlab import config
from agentlab.artifacts import ArtifactStore, RESULT_ID_PATTERN
from agentlab.loop import compact_messages, run


class ScriptedModel:
    def __init__(self, decisions):
        self.decisions = list(decisions)

    def decide(self, messages, tools):
        if self.decisions:
            return self.decisions.pop(0)
        return {'type': 'final', 'answer': 'done'}


def tool(name, arguments, call_id='c1'):
    args = dict(arguments)
    args.setdefault('reason', '测试调用')
    return {'type': 'tool', 'tool_calls': [{'id': call_id, 'name': name, 'arguments': args}]}


def events_of(state, kind):
    return [e for e in state.events if e.get('type') == kind]


def tool_pair(call_id, name, result):
    return [
        {
            'role': 'assistant',
            'content': None,
            'tool_calls': [{
                'id': call_id,
                'type': 'function',
                'function': {'name': name, 'arguments': '{}'},
            }],
        },
        {'role': 'tool', 'tool_call_id': call_id, 'content': json.dumps(result, ensure_ascii=False)},
    ]


class LoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.artifact_tmp = tempfile.TemporaryDirectory()
        self.env_keys = (
            'WORKSPACE_DIR',
            'ARTIFACT_DIR',
            'KEEP_RECENT_TOOL_RESULTS',
            'OLD_TOOL_RESULT_MAX_CHARS',
            'TOOL_RESULT_BUDGET_CHARS',
        )
        self.old_env = {key: os.environ.get(key) for key in self.env_keys}
        os.environ['WORKSPACE_DIR'] = self.tmp.name
        os.environ['ARTIFACT_DIR'] = str(Path(self.artifact_tmp.name, 'artifacts'))
        os.environ['KEEP_RECENT_TOOL_RESULTS'] = '3'
        os.environ['OLD_TOOL_RESULT_MAX_CHARS'] = '360'
        os.environ['TOOL_RESULT_BUDGET_CHARS'] = '12000'
        Path(self.tmp.name, 'hello.txt').write_text('你好 agent', encoding='utf-8')

    def tearDown(self):
        for key, old in self.old_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self.artifact_tmp.cleanup()
        self.tmp.cleanup()

    def test_multistep_list_and_read_then_final(self):
        model = ScriptedModel([
            tool('list_dir', {'path': '.'}),
            tool('read_file', {'path': 'hello.txt'}),
            {'type': 'final', 'answer': 'hello.txt 内容是 你好 agent'},
        ])
        state = run('看看 hello.txt', model, max_steps=8)
        self.assertEqual(state.status, 'done')
        self.assertEqual(state.steps, 3)
        self.assertEqual(state.answer, 'hello.txt 内容是 你好 agent')
        tools_called = events_of(state, 'tool')
        self.assertEqual(len(tools_called), 2)
        self.assertIn('hello.txt', json.dumps(state.events, ensure_ascii=False))
        models = events_of(state, 'model')
        self.assertEqual(len(models), 3)
        self.assertEqual(models[0]['decision_type'], 'tool')
        self.assertEqual(models[-1]['decision_type'], 'final')

    def test_context_and_model_events(self):
        decision_with_meta = {
            'type': 'tool',
            'tool_calls': [{'id': 'c1', 'name': 'list_dir', 'arguments': {'path': '.'}}],
            'content': '先看目录结构',
            'reasoning': '需要确认项目布局',
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15},
        }
        final_with_meta = {
            'type': 'final', 'answer': '完成', 'content': '完成',
            'reasoning': '信息已足够',
            'usage': {'prompt_tokens': 20, 'completion_tokens': 3, 'total_tokens': 23},
        }
        model = ScriptedModel([decision_with_meta, final_with_meta])
        history = [
            {'role': 'user', 'content': '上一轮问题'},
            {'role': 'assistant', 'content': '上一轮回答'},
        ]
        state = run('本轮任务', model, history=history)
        self.assertEqual(state.events[0]['type'], 'context')
        ctx = state.events[0]['context']
        self.assertEqual(ctx['task'], '本轮任务')
        self.assertEqual(ctx['history_count'], 2)
        self.assertEqual(ctx['tool_count'], 5)
        self.assertEqual(len(ctx['tools']), 5)
        self.assertTrue(ctx['system_prompt'])
        self.assertEqual(ctx['messages_count'], 4)
        self.assertEqual([item['role'] for item in ctx['history']], ['user', 'assistant'])
        self.assertTrue(ctx['max_steps'] >= 1)
        self.assertEqual(ctx['context_policy']['tool_result_budget_chars'], 12000)
        self.assertTrue(ctx['context_policy']['pin_last_error'])
        self.assertTrue(ctx['context_policy']['pin_last_write'])
        self.assertTrue(ctx['context_policy']['type_aware_preview'])

        models = events_of(state, 'model')
        self.assertEqual(len(models), 2)
        self.assertEqual(models[0]['content'], '先看目录结构')
        self.assertEqual(models[0]['reasoning'], '需要确认项目布局')
        self.assertEqual(models[0]['usage']['total_tokens'], 15)
        self.assertIn('latency_ms', models[0])
        self.assertEqual(models[1]['decision_type'], 'final')
        self.assertEqual(models[1]['reasoning'], '信息已足够')

        assistant_tool_msgs = [m for m in state.messages if m.get('role') == 'assistant' and m.get('tool_calls')]
        self.assertEqual(len(assistant_tool_msgs), 1)
        self.assertEqual(assistant_tool_msgs[0]['content'], '先看目录结构')

    def test_unknown_tool_rejected(self):
        model = ScriptedModel([
            tool('delete_everything', {'path': '.'}),
            {'type': 'final', 'answer': '抱歉'},
        ])
        state = run('x', model)
        self.assertEqual(state.status, 'done')
        ev = events_of(state, 'tool')[0]
        self.assertEqual(ev['status'], 'rejected')
        self.assertEqual(ev['result']['error'], 'UNKNOWN_TOOL')

    def test_invalid_argument_rejected(self):
        model = ScriptedModel([
            tool('read_file', {}),
            {'type': 'final', 'answer': '参数错了'},
        ])
        state = run('x', model)
        ev = events_of(state, 'tool')[0]
        self.assertEqual(ev['status'], 'rejected')
        self.assertEqual(ev['result']['error'], 'INVALID_ARGUMENT')

    def test_missing_reason_rejected(self):
        model = ScriptedModel([
            {'type': 'tool', 'tool_calls': [{'id': 'c1', 'name': 'list_dir', 'arguments': {'path': '.'}}]},
            {'type': 'final', 'answer': 'ok'},
        ])
        state = run('x', model)
        ev = events_of(state, 'tool')[0]
        self.assertEqual(ev['status'], 'rejected')
        self.assertEqual(ev['result']['error'], 'INVALID_ARGUMENT')
        self.assertIn('reason', ev['result']['message'])

    def test_max_steps_stops_with_progress(self):
        model = ScriptedModel([
            tool('list_dir', {'path': '.'}),
            tool('list_dir', {'path': '.'}),
            tool('list_dir', {'path': '.'}),
            tool('list_dir', {'path': '.'}),
        ])
        state = run('x', model, max_steps=2)
        self.assertEqual(state.status, 'stopped')
        self.assertEqual(state.steps, 2)
        stopped = events_of(state, 'stopped')
        self.assertEqual(len(stopped), 1)
        progress = state.progress
        self.assertIsNotNone(progress)
        self.assertEqual(progress['steps_used'], 2)
        self.assertEqual(progress['max_steps'], 2)
        self.assertEqual(progress['tool_call_count'], 2)
        self.assertEqual(progress['tool_counts'], {'list_dir': 2})
        self.assertTrue(progress.get('decision_notes'))
        self.assertIn('步数预算 2/2', state.answer)
        self.assertIn('list_dir', state.answer)
        self.assertEqual(stopped[0]['progress']['steps_used'], 2)
        self.assertEqual(state.messages[-1]['role'], 'assistant')
        self.assertEqual(state.messages[-1]['content'], state.answer)

    def test_path_traversal_forbidden(self):
        model = ScriptedModel([
            tool('read_file', {'path': '../outside.txt'}),
            {'type': 'final', 'answer': '被拒'},
        ])
        state = run('x', model)
        ev = events_of(state, 'tool')[0]
        self.assertEqual(ev['status'], 'error')
        self.assertEqual(ev['result']['error'], 'FORBIDDEN')

    def test_write_then_read_roundtrip(self):
        model = ScriptedModel([
            tool('write_file', {'path': 'sub/out.txt', 'content': 'abc'}),
            tool('read_file', {'path': 'sub/out.txt'}),
            {'type': 'final', 'answer': 'ok'},
        ])
        state = run('x', model)
        self.assertEqual(state.status, 'done')
        out = Path(self.tmp.name, 'sub', 'out.txt')
        self.assertTrue(out.exists())
        self.assertEqual(out.read_text(encoding='utf-8'), 'abc')
        tools_called = events_of(state, 'tool')
        self.assertEqual(tools_called[1]['result']['content'], 'abc')

    def test_trace_jsonl_fields(self):
        with tempfile.TemporaryDirectory() as d:
            trace = Path(d, 't.jsonl')
            model = ScriptedModel([tool('list_dir', {'path': '.'}), {'type': 'final', 'answer': 'ok'}])
            run('x', model, trace_path=trace)
            lines = [json.loads(s) for s in trace.read_text(encoding='utf-8').splitlines() if s.strip()]
            types = [line['type'] for line in lines]
            self.assertEqual(types[0], 'context')
            self.assertIn('model', types)
            self.assertIn('tool', types)
            self.assertEqual(types[-1], 'final')
            for line in lines:
                for key in ('step', 'type', 'tool', 'args', 'latency_ms', 'status'):
                    self.assertIn(key, line)
            self.assertIn('context', lines[0])

    def test_bash_timeout(self):
        cmd = chr(34) + sys.executable + chr(34) + ' -c ' + chr(34) + 'import time; time.sleep(3)' + chr(34)
        model = ScriptedModel([tool('bash', {'command': cmd, 'timeout_sec': 1}), {'type': 'final', 'answer': 'timeout'}])
        state = run('x', model)
        self.assertEqual(events_of(state, 'tool')[0]['result'].get('error'), 'TIMEOUT')

    def test_bash_output_truncated(self):
        cmd = chr(34) + sys.executable + chr(34) + ' -c ' + chr(34) + "print('x' * 6000)" + chr(34)
        model = ScriptedModel([tool('bash', {'command': cmd, 'timeout_sec': 10}), {'type': 'final', 'answer': 'ok'}])
        state = run('x', model)
        ev = events_of(state, 'tool')[0]
        result = ev['result']
        self.assertEqual(ev['status'], 'ok')
        self.assertTrue(result['truncated'])
        self.assertIn('省略', result['stdout'])
        self.assertLess(len(result['stdout']), 1900)
        self.assertTrue(result['stdout'].startswith('x' * 50))
        self.assertTrue(result['stdout'].rstrip('\r\n').endswith('x' * 50))

    def test_read_file_pagination_and_truncation(self):
        Path(self.tmp.name, 'big.txt').write_text(
            '\n'.join('line ' + str(i) for i in range(1, 301)),
            encoding='utf-8',
        )
        model = ScriptedModel([
            tool('read_file', {'path': 'big.txt'}, 'c1'),
            tool('read_file', {'path': 'big.txt', 'start_line': 121, 'end_line': 125}, 'c2'),
            {'type': 'final', 'answer': 'ok'},
        ])
        state = run('读大文件', model, max_steps=6)
        tools_called = events_of(state, 'tool')
        first = tools_called[0]['result']
        self.assertTrue(first['truncated'])
        self.assertEqual(first['start_line'], 1)
        self.assertEqual(first['end_line'], 120)
        self.assertEqual(first['total_lines'], 300)
        self.assertEqual(first['next_start_line'], 121)
        self.assertIn('line 1\n', first['content'])
        self.assertNotIn('line 121\n', first['content'])
        second = tools_called[1]['result']
        self.assertFalse(second['truncated'])
        self.assertEqual(second['content'].strip().splitlines(), ['line 121', 'line 122', 'line 123', 'line 124', 'line 125'])

    def test_list_dir_compact_entries(self):
        os.makedirs(Path(self.tmp.name, 'sub'))
        model = ScriptedModel([tool('list_dir', {'path': '.'}), {'type': 'final', 'answer': 'ok'}])
        state = run('x', model)
        result = events_of(state, 'tool')[0]['result']
        self.assertEqual(result['total'], 2)
        self.assertIn('hello.txt', result['entries'])
        self.assertIn('sub/', result['entries'])
        self.assertTrue(all(isinstance(item, str) for item in result['entries']))

    def test_model_and_tool_events_expose_judgement_and_reason(self):
        decision = {
            'type': 'tool',
            'tool_calls': [{
                'id': 'c1', 'name': 'read_file',
                'arguments': {'path': 'hello.txt', 'reason': '确认问候语内容'},
            }],
            'content': '先读取 hello.txt，看看里面写了什么。',
            'reasoning': '需要读取文件内容才能回答。',
            'usage': {'total_tokens': 12},
        }
        model = ScriptedModel([decision, {'type': 'final', 'answer': '你好 agent'}])
        state = run('hello.txt 写了什么', model)
        m_ev = events_of(state, 'model')[0]
        self.assertEqual(m_ev['content'], '先读取 hello.txt，看看里面写了什么。')
        self.assertEqual(m_ev['reasoning'], '需要读取文件内容才能回答。')
        self.assertEqual(m_ev['tool_calls'][0]['reason'], '确认问候语内容')
        self.assertIn('context_compaction', m_ev)
        self.assertTrue(m_ev['input_preview'])
        t_ev = events_of(state, 'tool')[0]
        self.assertEqual(t_ev['reason'], '确认问候语内容')

    def test_old_tool_results_compacted_only_for_model_input(self):
        Path(self.tmp.name, 'big.txt').write_text(
            '\n'.join('line ' + str(i) + ' ' + ('x' * 24) for i in range(1, 400)),
            encoding='utf-8',
        )

        class RecordingModel:
            def __init__(self):
                self.seen = []
                self.calls = 0

            def decide(self, messages, tools):
                self.seen.append(messages)
                self.calls += 1
                if self.calls <= 4:
                    return tool('read_file', {'path': 'big.txt'}, 'c' + str(self.calls))
                return {'type': 'final', 'answer': 'ok'}

        model = RecordingModel()
        state = run('连续列目录', model, max_steps=8)
        self.assertEqual(state.status, 'done')
        ctx = state.events[0]['context']
        self.assertEqual(ctx['context_policy']['keep_recent_tool_results'], 3)
        self.assertEqual(ctx['context_policy']['old_tool_result_max_chars'], 360)
        self.assertEqual(ctx['output_policy']['read_file_max_lines'], 120)
        self.assertEqual(ctx['output_policy']['list_dir_max_entries'], 100)
        self.assertEqual(ctx['output_policy']['bash_max_chars'], 2048)

        last_messages = model.seen[4]
        tool_msgs = [m for m in last_messages if m.get('role') == 'tool']
        self.assertEqual(len(tool_msgs), 4)
        oldest = json.loads(tool_msgs[0]['content'])
        self.assertTrue(oldest['compacted'])
        self.assertIn('preview', oldest)
        self.assertRegex(oldest['result_id'], RESULT_ID_PATTERN)
        self.assertIn('read_tool_result', oldest['hint'])
        self.assertNotIn('compacted', json.loads(tool_msgs[-1]['content']))

        last_model_ev = events_of(state, 'model')[4]
        compaction = last_model_ev['context_compaction']
        self.assertTrue(compaction['triggered'])
        self.assertEqual(compaction['trigger_reason'], 'budget_exceeded')
        self.assertGreater(compaction['tool_result_chars'], 12000)
        self.assertEqual(compaction['tool_result_budget_chars'], 12000)
        self.assertEqual(compaction['compacted_tool_results'], 1)
        self.assertGreater(compaction['saved_chars'], 0)
        self.assertEqual(compaction['original_chars'] - compaction['effective_chars'], compaction['saved_chars'])
        self.assertTrue(last_model_ev['input_preview'][3]['compacted'])
        self.assertFalse(last_model_ev['input_preview'][5]['compacted'])

        stored_tools = [m for m in state.messages if m.get('role') == 'tool']
        self.assertEqual(len(stored_tools), 4)
        stored_first = json.loads(stored_tools[0]['content'])
        self.assertTrue(stored_first['truncated'])
        self.assertEqual(stored_first['total_lines'], 399)
        self.assertRegex(stored_first['result_id'], RESULT_ID_PATTERN)
        self.assertEqual(stored_first['result_id'], events_of(state, 'tool')[0]['result_id'])

    def test_artifacts_persisted_for_ok_error_and_rejected(self):
        model = ScriptedModel([
            tool('read_file', {'path': 'hello.txt'}, 'c1'),
            tool('read_file', {'path': 'missing.txt'}, 'c2'),
            tool('delete_everything', {'path': '.'}, 'c3'),
            {'type': 'final', 'answer': 'ok'},
        ])
        state = run('验证落盘', model, max_steps=6)
        tool_events = events_of(state, 'tool')
        self.assertEqual([ev['status'] for ev in tool_events], ['ok', 'error', 'rejected'])
        store = ArtifactStore(Path(self.artifact_tmp.name, 'artifacts', 'artifacts.db'))
        stored_messages = [m for m in state.messages if m.get('role') == 'tool']
        self.assertEqual(len(stored_messages), 3)
        for ev, message in zip(tool_events, stored_messages):
            self.assertRegex(ev['result_id'], RESULT_ID_PATTERN)
            self.assertTrue(ev['artifact_persisted'])
            self.assertEqual(ev['result']['result_id'], ev['result_id'])
            self.assertEqual(store.get_result_text(ev['result_id']), message['content'])
            self.assertEqual(json.loads(message['content'])['result_id'], ev['result_id'])

    def test_read_tool_result_returns_original_slice_and_persists(self):
        Path(self.tmp.name, 'big.txt').write_text(
            '\n'.join('line ' + str(i) + ' ' + ('q' * 30) for i in range(1, 250)),
            encoding='utf-8',
        )

        class ReadBackModel:
            def __init__(self):
                self.calls = 0
                self.first_rid = None

            def decide(self, messages, tools):
                self.calls += 1
                if self.calls == 1:
                    return tool('read_file', {'path': 'big.txt'}, 'c1')
                if self.calls == 2:
                    self.first_rid = json.loads(messages[-1]['content'])['result_id']
                    return tool('read_tool_result', {
                        'result_id': self.first_rid,
                        'start': 100,
                        'end': 200,
                    }, 'c2')
                return {'type': 'final', 'answer': '回读完成'}

        model = ReadBackModel()
        state = run('读取并回读', model, max_steps=5)
        self.assertEqual(state.status, 'done')
        tool_events = events_of(state, 'tool')
        self.assertEqual(len(tool_events), 2)
        read_event = tool_events[1]
        original_rid = tool_events[0]['result_id']
        original_message = json.loads([m for m in state.messages if m.get('role') == 'tool'][0]['content'])
        original_text = json.dumps(original_message, ensure_ascii=False)
        result = read_event['result']
        self.assertEqual(read_event['status'], 'ok')
        self.assertTrue(read_event['artifact_persisted'])
        self.assertEqual(result['source_result_id'], original_rid)
        self.assertNotEqual(result['result_id'], original_rid)
        self.assertEqual(result['result_id'], read_event['result_id'])
        self.assertEqual(result['content'], original_text[100:200])
        self.assertEqual(result['total_chars'], len(original_text))
        self.assertTrue(result['truncated'])
        self.assertEqual(result['next_start'], 200)

        store = ArtifactStore(Path(self.artifact_tmp.name, 'artifacts', 'artifacts.db'))
        self.assertEqual(store.get_result_text(original_rid), original_text)
        read_message = [m for m in state.messages if m.get('role') == 'tool'][1]
        self.assertEqual(store.get_result_text(read_event['result_id']), read_message['content'])

    def test_read_tool_result_unknown_id_and_missing_reason(self):
        model = ScriptedModel([
            tool('read_tool_result', {'result_id': 'res_000000000000'}, 'c1'),
            {
                'type': 'tool',
                'tool_calls': [{
                    'id': 'c2',
                    'name': 'read_tool_result',
                    'arguments': {'result_id': 'res_000000000000'},
                }],
            },
            {'type': 'final', 'answer': 'ok'},
        ])
        state = run('回读异常', model, max_steps=5)
        tool_events = events_of(state, 'tool')
        self.assertEqual(len(tool_events), 2)
        self.assertEqual(tool_events[0]['status'], 'error')
        self.assertEqual(tool_events[0]['result']['error'], 'NOT_FOUND')
        self.assertTrue(tool_events[0]['artifact_persisted'])
        self.assertRegex(tool_events[0]['result_id'], RESULT_ID_PATTERN)
        self.assertEqual(tool_events[1]['status'], 'rejected')
        self.assertEqual(tool_events[1]['result']['error'], 'INVALID_ARGUMENT')
        self.assertIn('reason', tool_events[1]['result']['message'])
        self.assertTrue(tool_events[1]['artifact_persisted'])

    def test_budget_below_does_not_compact(self):
        model = ScriptedModel([
            tool('read_file', {'path': 'hello.txt'}, 'c1'),
            tool('read_file', {'path': 'hello.txt'}, 'c2'),
            tool('read_file', {'path': 'hello.txt'}, 'c3'),
            tool('read_file', {'path': 'hello.txt'}, 'c4'),
            {'type': 'final', 'answer': 'ok'},
        ])
        state = run('小结果不压缩', model, max_steps=8)
        last_model = events_of(state, 'model')[-1]
        compaction = last_model['context_compaction']
        self.assertFalse(compaction['triggered'])
        self.assertEqual(compaction['trigger_reason'], 'below_budget')
        self.assertEqual(compaction['compacted_tool_results'], 0)
        self.assertLessEqual(compaction['tool_result_chars'], compaction['tool_result_budget_chars'])
        self.assertFalse(any(item.get('compacted') for item in last_model['input_preview']))

    def test_typed_previews_pins_and_legacy_fallback(self):
        messages = [
            {'role': 'system', 'content': 'sys'},
            {'role': 'user', 'content': 'task'},
        ]
        messages += tool_pair('c1', 'read_file', {
            'path': 'a.txt', 'start_line': 1, 'end_line': 120, 'total_lines': 300,
            'content': 'L' * 3000, 'truncated': True, 'next_start_line': 121,
            'result_id': 'res_111111111111',
        })
        messages += tool_pair('c2', 'bash', {
            'returncode': 2,
            'stdout': 'out-' + ('a' * 1500) + '-tail',
            'stderr': 'err-' + ('b' * 800),
            'truncated': True,
            'result_id': 'res_222222222222',
        })
        messages += tool_pair('c3', 'read_file', {
            'error': 'NOT_FOUND', 'message': 'missing file ' + ('e' * 600),
            'retryable': False, 'result_id': 'res_333333333333',
        })
        messages += tool_pair('c4', 'write_file', {
            'path': 'out.txt', 'bytes_written': 123, 'pad': 'w' * 1000,
            'result_id': 'res_444444444444',
        })
        messages += tool_pair('c5', 'list_dir', {
            'path': '.', 'total': 80,
            'entries': ['file_' + str(i) + '_' + ('n' * 20) for i in range(80)],
            'result_id': 'res_555555555555',
        })
        messages += tool_pair('c6', 'read_file', {
            'path': 'z.txt', 'start_line': 1, 'end_line': 120, 'total_lines': 10,
            'content': 'z' * 1000, 'truncated': False, 'result_id': 'res_666666666666',
        })
        original_tools = [m for m in messages if m.get('role') == 'tool']
        original_contents = [m['content'] for m in original_tools]

        out, stats, flags = compact_messages(
            messages,
            keep_recent=1,
            old_max_chars=360,
            tool_result_budget_chars=100,
        )
        out_tools = [m for m in out if m.get('role') == 'tool']
        parsed = [json.loads(m['content']) for m in out_tools]
        self.assertEqual([bool(p.get('compacted')) for p in parsed], [True, True, False, False, True, False])
        self.assertTrue(stats['triggered'])
        self.assertEqual(stats['trigger_reason'], 'budget_exceeded')
        self.assertEqual(stats['compacted_tool_results'], 3)
        self.assertEqual(stats['saved_chars'], stats['original_chars'] - stats['effective_chars'])
        self.assertEqual([item['reason'] for item in stats['pinned']], ['recent_error', 'recent_write_file'])
        self.assertEqual(stats['pinned'][0]['result_id'], 'res_333333333333')
        self.assertEqual(stats['pinned'][1]['result_id'], 'res_444444444444')

        read_env = parsed[0]
        self.assertEqual(read_env['tool'], 'read_file')
        self.assertEqual(read_env['result_id'], 'res_111111111111')
        self.assertEqual(read_env['original_chars'], len(original_contents[0]))
        self.assertIn('read_tool_result', read_env['hint'])
        self.assertEqual(read_env['preview']['path'], 'a.txt')
        self.assertEqual(read_env['preview']['total_lines'], 300)
        self.assertEqual(read_env['preview']['next_start_line'], 121)
        self.assertTrue(read_env['preview']['content_head'].startswith('LLL'))

        bash_env = parsed[1]
        self.assertEqual(bash_env['tool'], 'bash')
        self.assertEqual(bash_env['preview']['returncode'], 2)
        self.assertTrue(bash_env['preview']['stdout_head'].startswith('out-'))
        self.assertTrue(bash_env['preview']['stdout_tail'].endswith('-tail'))
        self.assertTrue(bash_env['preview']['stderr'].startswith('err-'))

        list_env = parsed[4]
        self.assertEqual(list_env['tool'], 'list_dir')
        self.assertEqual(list_env['preview']['path'], '.')
        self.assertEqual(list_env['preview']['total'], 80)
        self.assertTrue(list_env['preview']['entries'])
        self.assertTrue(list_env['preview']['entries_truncated'])

        self.assertEqual([m['content'] for m in original_tools], original_contents)
        self.assertEqual(flags.count(True), 3)

        small_and_legacy = []
        small_and_legacy += tool_pair('s1', 'list_dir', {
            'path': '.', 'total': 1, 'entries': ['a'], 'result_id': 'res_aaaaaaaaaaaa',
        })
        small_and_legacy += tool_pair('s2', 'read_file', {
            'path': 'old.txt', 'start_line': 1, 'end_line': 5, 'total_lines': 5,
            'content': 'legacy-' + ('x' * 500), 'truncated': False,
        })
        out2, stats2, flags2 = compact_messages(
            small_and_legacy,
            keep_recent=0,
            old_max_chars=50,
            tool_result_budget_chars=1,
            pin_last_error=False,
            pin_last_write=False,
        )
        out2_tools = [m for m in out2 if m.get('role') == 'tool']
        self.assertFalse(json.loads(out2_tools[0]['content']).get('compacted'))
        legacy = json.loads(out2_tools[1]['content'])
        self.assertTrue(legacy['compacted'])
        self.assertIsNone(legacy['result_id'])
        self.assertIsInstance(legacy['preview'], str)
        self.assertIn('重新调用', legacy['hint'])
        self.assertEqual(stats2['compacted_tool_results'], 1)
        self.assertEqual(flags2.count(True), 1)

    def test_run_budget_trigger_readback_and_state_unmodified(self):
        os.environ['TOOL_RESULT_BUDGET_CHARS'] = '1000'
        os.environ['KEEP_RECENT_TOOL_RESULTS'] = '1'
        os.environ['OLD_TOOL_RESULT_MAX_CHARS'] = '200'
        Path(self.tmp.name, 'big.txt').write_text(
            '\n'.join('line ' + str(i) + ' ' + ('q' * 40) for i in range(1, 250)),
            encoding='utf-8',
        )

        class BudgetReadModel:
            def __init__(self):
                self.calls = 0
                self.first_rid = None
                self.first_was_compacted = False

            def decide(self, messages, tools):
                self.calls += 1
                if self.calls <= 3:
                    return tool('read_file', {'path': 'big.txt'}, 'c' + str(self.calls))
                if self.calls == 4:
                    tool_messages = [m for m in messages if m.get('role') == 'tool']
                    first = json.loads(tool_messages[0]['content'])
                    self.first_rid = first.get('result_id')
                    self.first_was_compacted = bool(first.get('compacted'))
                    return tool('read_tool_result', {
                        'result_id': self.first_rid,
                        'start': 50,
                        'end': 150,
                    }, 'c4')
                return {'type': 'final', 'answer': '回读完成'}

        with tempfile.TemporaryDirectory() as trace_dir:
            trace = Path(trace_dir, 'run.jsonl')
            model = BudgetReadModel()
            state = run('预算触发并回读', model, max_steps=6, trace_path=trace)
            lines = [json.loads(line) for line in trace.read_text(encoding='utf-8').splitlines() if line.strip()]

        self.assertEqual(state.status, 'done')
        self.assertEqual(state.steps, 5)
        self.assertTrue(model.first_was_compacted)
        self.assertRegex(model.first_rid, RESULT_ID_PATTERN)
        ctx = state.events[0]['context']
        self.assertEqual(ctx['context_policy']['tool_result_budget_chars'], 1000)
        self.assertEqual(ctx['context_policy']['keep_recent_tool_results'], 1)
        self.assertEqual(ctx['context_policy']['old_tool_result_max_chars'], 200)
        self.assertIn('read_tool_result', ctx['system_prompt'])
        self.assertIn('compacted=true', ctx['system_prompt'])

        tool_events = events_of(state, 'tool')
        self.assertEqual([ev['tool'] for ev in tool_events], ['read_file', 'read_file', 'read_file', 'read_tool_result'])
        read_event = tool_events[3]
        read_result = read_event['result']
        self.assertEqual(read_result['source_result_id'], model.first_rid)
        self.assertNotEqual(read_result['result_id'], model.first_rid)
        self.assertTrue(read_event['artifact_persisted'])

        stored_tools = [m for m in state.messages if m.get('role') == 'tool']
        original_first = stored_tools[0]['content']
        self.assertFalse(json.loads(original_first).get('compacted'))
        self.assertEqual(read_result['content'], original_first[50:150])
        self.assertEqual(read_result['total_chars'], len(original_first))

        model_events = events_of(state, 'model')
        step4_compaction = model_events[3]['context_compaction']
        self.assertTrue(step4_compaction['triggered'])
        self.assertEqual(step4_compaction['trigger_reason'], 'budget_exceeded')
        self.assertEqual(step4_compaction['compacted_tool_results'], 2)
        self.assertGreater(step4_compaction['saved_chars'], 0)
        self.assertIsInstance(step4_compaction['pinned'], list)
        compacted_previews = [m for m in model_events[3]['input_preview'] if m.get('compacted')]
        self.assertTrue(compacted_previews)
        self.assertTrue(all(item.get('preview_type') == 'typed' for item in compacted_previews))
        self.assertTrue(all(isinstance(item.get('compacted_preview'), dict) for item in compacted_previews))

        trace_tools = [line for line in lines if line.get('type') == 'tool']
        self.assertEqual(len(trace_tools), 4)
        self.assertEqual(trace_tools[0]['result'], tool_events[0]['result'])
        self.assertRegex(trace_tools[0]['result_id'], RESULT_ID_PATTERN)

    def test_missing_key_raises_config_error(self):
        old = dict(os.environ)
        try:
            for k in ('OPENAI_API_KEY', 'DEEPSEEK_API_KEY'):
                os.environ.pop(k, None)
            with self.assertRaises(config.ConfigError):
                config.load_config()
        finally:
            os.environ.clear()
            os.environ.update(old)


if __name__ == '__main__':
    unittest.main()

