'''离线测试：网页服务 /、/api/config 与 /api/chat（过程事件、预算、继续执行）。'''

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from webapp import make_server


def tool(name, arguments, call_id='c1'):
    args = dict(arguments)
    args.setdefault('reason', '网页测试调用')
    return {'type': 'tool', 'tool_calls': [{'id': call_id, 'name': name, 'arguments': args}]}


class RecordingModel:
    def __init__(self, decisions, sink):
        self.decisions = list(decisions)
        self.sink = sink

    def decide(self, messages, tools):
        self.sink.append(messages)
        if self.decisions:
            return self.decisions.pop(0)
        return {'type': 'final', 'answer': 'done'}


class WebAppTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.artifact_tmp = tempfile.TemporaryDirectory()
        self.env_keys = (
            'WORKSPACE_DIR',
            'OPENAI_API_KEY',
            'MAX_STEPS',
            'ARTIFACT_DIR',
            'KEEP_RECENT_TOOL_RESULTS',
            'OLD_TOOL_RESULT_MAX_CHARS',
            'TOOL_RESULT_BUDGET_CHARS',
            'MODEL_CONTEXT_TOKENS',
            'CONTEXT_TRIGGER_RATIO',
            'RESERVED_OUTPUT_TOKENS',
            'L2B_KEEP_RECENT_TURNS',
            'SUMMARY_TIMEOUT_SECONDS',
        )
        self.old_env = {key: os.environ.get(key) for key in self.env_keys}
        os.environ['WORKSPACE_DIR'] = self.tmp.name
        os.environ['OPENAI_API_KEY'] = 'test-key'
        os.environ['MAX_STEPS'] = '20'
        os.environ['ARTIFACT_DIR'] = str(Path(self.artifact_tmp.name, 'artifacts'))
        os.environ['KEEP_RECENT_TOOL_RESULTS'] = '3'
        os.environ['OLD_TOOL_RESULT_MAX_CHARS'] = '360'
        os.environ['TOOL_RESULT_BUDGET_CHARS'] = '12000'
        for key in (
            'MODEL_CONTEXT_TOKENS',
            'CONTEXT_TRIGGER_RATIO',
            'RESERVED_OUTPUT_TOKENS',
            'L2B_KEEP_RECENT_TURNS',
            'SUMMARY_TIMEOUT_SECONDS',
        ):
            os.environ.pop(key, None)
        Path(self.tmp.name, 'hello.txt').write_text('你好 web', encoding='utf-8')

        self.plans = []
        self.seen = []
        self.server = make_server('127.0.0.1', 0, model_factory=self._factory, write_trace=False)
        self.port = self.server.server_address[1]
        self.base = 'http://127.0.0.1:' + str(self.port)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        for key, old in self.old_env.items():
            if old is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = old
        self.artifact_tmp.cleanup()
        self.tmp.cleanup()

    def _factory(self, cfg):
        plan = self.plans.pop(0)
        return RecordingModel(plan, self.seen)

    def _request(self, path, payload=None):
        data = None if payload is None else json.dumps(payload).encode('utf-8')
        headers = {'Content-Type': 'application/json'} if data is not None else {}
        req = urllib.request.Request(self.base + path, data=data, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as res:
                return res.status, res.headers.get('Content-Type', ''), res.read().decode('utf-8')
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get('Content-Type', ''), exc.read().decode('utf-8')

    def test_index_page(self):
        status, content_type, body = self._request('/')
        self.assertEqual(status, 200)
        self.assertIn('text/html', content_type)
        self.assertIn('Agent Lab', body)
        self.assertIn('/api/chat', body)
        self.assertIn('过程追踪', body)
        self.assertIn('步数预算', body)
        self.assertIn('result_id', body)
        self.assertIn('类型化预览', body)
        self.assertIn('Token 预算', body)
        self.assertIn('L2b', body)
        self.assertIn('summary_id', body)

    def test_config_endpoint(self):
        status, content_type, body = self._request('/api/config')
        self.assertEqual(status, 200)
        self.assertIn('application/json', content_type)
        data = json.loads(body)
        self.assertEqual(data['max_steps'], 20)
        self.assertEqual(data['min_steps'], 1)
        self.assertEqual(data['max_steps_limit'], 100)
        self.assertIn('model', data)

    def test_chat_returns_process_events_and_answer(self):
        self.plans.append([tool('list_dir', {'path': '.'}), {'type': 'final', 'answer': '目录有 hello.txt'}])
        status, content_type, body = self._request('/api/chat', {'message': '列一下目录', 'history': []})
        self.assertEqual(status, 200)
        self.assertIn('application/json', content_type)
        data = json.loads(body)
        self.assertEqual(data['status'], 'done')
        self.assertEqual(data['answer'], '目录有 hello.txt')
        self.assertEqual(data['steps'], 2)
        self.assertEqual(data['max_steps'], 20)
        self.assertIsNone(data['progress'])
        types = [e['type'] for e in data['events']]
        self.assertEqual(types[0], 'context')
        self.assertIn('model', types)
        self.assertIn('tool', types)
        self.assertEqual(types[-1], 'final')
        ctx = data['events'][0]['context']
        self.assertEqual(ctx['tool_count'], 5)
        self.assertEqual(ctx['history_count'], 0)
        self.assertEqual(ctx['task'], '列一下目录')
        self.assertEqual(ctx['output_policy']['read_file_max_lines'], 120)
        self.assertEqual(ctx['context_policy']['keep_recent_tool_results'], 3)
        self.assertEqual(ctx['context_policy']['tool_result_budget_chars'], 12000)
        self.assertTrue(ctx['context_policy']['pin_last_error'])
        self.assertTrue(ctx['context_policy']['pin_last_write'])
        self.assertTrue(ctx['context_policy']['type_aware_preview'])
        tool_events = [e for e in data['events'] if e['type'] == 'tool']
        self.assertEqual(len(tool_events), 1)
        self.assertEqual(tool_events[0]['tool'], 'list_dir')
        self.assertEqual(tool_events[0]['reason'], '网页测试调用')
        self.assertRegex(tool_events[0]['result_id'], r'^res_[0-9a-f]{12}$')
        self.assertTrue(tool_events[0]['artifact_persisted'])
        model_events = [e for e in data['events'] if e['type'] == 'model']
        self.assertTrue(model_events)
        self.assertIn('context_compaction', model_events[0])
        self.assertTrue(model_events[0]['input_preview'])
        self.assertIsInstance(data['history'], list)
        self.assertTrue(any(m.get('role') == 'tool' for m in data['history']))

    def test_chat_exposes_compaction_after_old_tool_results(self):
        Path(self.tmp.name, 'big.txt').write_text(
            '\n'.join('line ' + str(i) + ' ' + ('x' * 24) for i in range(1, 400)),
            encoding='utf-8',
        )
        self.plans.append([
            tool('read_file', {'path': 'big.txt'}, 'c1'),
            tool('read_file', {'path': 'big.txt'}, 'c2'),
            tool('read_file', {'path': 'big.txt'}, 'c3'),
            tool('read_file', {'path': 'big.txt'}, 'c4'),
            {
                'type': 'final', 'answer': '完成', 'content': '目录已确认，直接回答。',
                'reasoning': '',
            },
        ])
        status, _, body = self._request('/api/chat', {'message': '连续看目录', 'history': []})
        self.assertEqual(status, 200)
        data = json.loads(body)
        model_events = [e for e in data['events'] if e['type'] == 'model']
        self.assertEqual(len(model_events), 5)
        compaction = model_events[-1]['context_compaction']
        self.assertTrue(compaction['triggered'])
        self.assertEqual(compaction['trigger_reason'], 'budget_exceeded')
        self.assertGreater(compaction['tool_result_chars'], 12000)
        self.assertEqual(compaction['tool_result_budget_chars'], 12000)
        self.assertEqual(compaction['compacted_tool_results'], 1)
        self.assertGreater(compaction['saved_chars'], 0)
        self.assertIsInstance(compaction['pinned'], list)
        self.assertTrue(any(item.get('compacted') for item in model_events[-1]['input_preview']))
        compacted_item = next(item for item in model_events[-1]['input_preview'] if item.get('compacted'))
        self.assertEqual(compacted_item.get('preview_type'), 'typed')
        self.assertIsInstance(compacted_item.get('compacted_preview'), dict)
        self.assertEqual(model_events[-1]['content'], '目录已确认，直接回答。')

    def test_chat_returns_l2b_summary_events_and_preserves_history(self):
        os.environ['MODEL_CONTEXT_TOKENS'] = '1024'
        os.environ['CONTEXT_TRIGGER_RATIO'] = '0.1'
        os.environ['RESERVED_OUTPUT_TOKENS'] = '128'
        os.environ['L2B_KEEP_RECENT_TURNS'] = '2'
        os.environ['KEEP_RECENT_TOOL_RESULTS'] = '2'
        history = [
            {'role': 'user', 'content': '旧第1轮 ' + ('历史正文' * 400)},
            {'role': 'assistant', 'content': '旧第1轮回答 ' + ('历史回答' * 400)},
            {'role': 'user', 'content': '旧第2轮 ' + ('历史补充' * 400)},
            {'role': 'assistant', 'content': '旧第2轮回答 ' + ('历史结论' * 400)},
            {'role': 'user', 'content': '最近旧第3轮问题'},
            {'role': 'assistant', 'content': '最近旧第3轮回答'},
        ]
        summary_payload = {
            'goal': '总结旧轮次历史任务',
            'constraints': [],
            'confirmed_facts': ['旧轮次已确认历史结论'],
            'files': [],
            'decisions': [],
            'todos': [],
            'open_questions': [],
            'recent_errors': [],
        }
        self.plans.append([
            {
                'type': 'final',
                'content': json.dumps(summary_payload, ensure_ascii=False),
                'usage': {'prompt_tokens': 40, 'completion_tokens': 12, 'total_tokens': 52},
            },
            {'type': 'final', 'answer': '摘要后网页完成'},
        ])
        status, _, body = self._request('/api/chat', {
            'message': '当前问题：基于旧轮次继续',
            'history': history,
        })
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data['status'], 'done')
        self.assertEqual(data['answer'], '摘要后网页完成')
        ctx = data['events'][0]['context']
        self.assertEqual(ctx['context_policy']['model_context_tokens'], 1024)
        self.assertEqual(ctx['context_policy']['context_trigger_ratio'], 0.1)
        self.assertEqual(ctx['context_policy']['l2b_keep_recent_turns'], 2)
        self.assertEqual(ctx['context_policy']['token_counter'], 'heuristic-v1')
        self.assertIn('context_budget', ctx)

        model_events = [e for e in data['events'] if e['type'] == 'model']
        self.assertEqual(len(model_events), 1)
        event = model_events[0]
        l2b = event['l2b']
        self.assertEqual(l2b['status'], 'generated')
        self.assertTrue(l2b['triggered'])
        self.assertRegex(l2b['summary_id'], r'^sum_[0-9a-f]{12}$')
        self.assertEqual(l2b['covered_start'], 1)
        self.assertEqual(l2b['covered_end'], 5)
        self.assertEqual(l2b['kept_recent_turns'], 2)
        self.assertIn('summary', l2b)
        self.assertEqual(l2b['preservation']['rate'], 1.0)
        self.assertEqual(l2b['summary_call']['usage']['total_tokens'], 52)
        self.assertTrue(event['context_budget']['triggered'])
        self.assertGreater(event['context_budget']['saved_tokens'], 0)
        preview = event['input_preview']
        self.assertTrue(any(row.get('summary_injected') for row in preview))
        self.assertEqual(len(data['summaries']), 1)
        self.assertEqual(data['summaries'][0]['summary_id'], l2b['summary_id'])

        self.assertEqual(len(self.seen), 2)
        main_input = json.dumps(self.seen[1], ensure_ascii=False)
        self.assertIn('[L2b 会话摘要]', main_input)
        self.assertIn('最近旧第3轮问题', main_input)
        self.assertIn('当前问题：基于旧轮次继续', main_input)
        self.assertNotIn('历史正文' * 50, main_input)
        self.assertNotIn('[L2b 会话摘要]', json.dumps(data['history'], ensure_ascii=False))

    def test_chat_keeps_history_across_turns(self):
        self.plans.append([{'type': 'final', 'answer': '第一轮回答'}])
        self.plans.append([{'type': 'final', 'answer': '第二轮回答'}])
        status, _, body = self._request('/api/chat', {'message': '第一问', 'history': []})
        self.assertEqual(status, 200)
        history = json.loads(body)['history']
        status, _, body = self._request('/api/chat', {'message': '第二问', 'history': history})
        self.assertEqual(status, 200)
        data2 = json.loads(body)
        self.assertEqual(data2['answer'], '第二轮回答')
        ctx2 = data2['events'][0]['context']
        self.assertEqual(ctx2['history_count'], len(history))
        self.assertEqual(ctx2['history'][0]['role'], 'user')
        messages = self.seen[1]
        user_texts = [m.get('content') for m in messages if m.get('role') == 'user']
        self.assertEqual(user_texts, ['第一问', '第二问'])
        assistant_texts = [m.get('content') for m in messages if m.get('role') == 'assistant']
        self.assertIn('第一轮回答', assistant_texts)

    def test_chat_max_steps_progress_and_continue(self):
        self.plans.append([tool('list_dir', {'path': '.'}), tool('list_dir', {'path': '.'})])
        self.plans.append([{'type': 'final', 'answer': '继续后完成'}])
        status, _, body = self._request('/api/chat', {'message': '多步任务', 'history': [], 'max_steps': 2})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data['status'], 'stopped')
        self.assertEqual(data['steps'], 2)
        self.assertEqual(data['max_steps'], 2)
        self.assertIsNotNone(data['progress'])
        self.assertEqual(data['progress']['steps_used'], 2)
        self.assertEqual(data['progress']['max_steps'], 2)
        self.assertEqual(data['progress']['tool_call_count'], 2)
        self.assertEqual(data['progress']['tool_counts'], {'list_dir': 2})
        self.assertIn('步数预算 2/2', data['answer'])
        self.assertTrue(any(e['type'] == 'stopped' for e in data['events']))
        self.assertEqual(data['history'][-1]['role'], 'assistant')
        self.assertIn('步数预算 2/2', data['history'][-1]['content'])

        status, _, body = self._request('/api/chat', {
            'message': '请继续完成刚才的任务。', 'history': data['history'], 'max_steps': 2,
        })
        self.assertEqual(status, 200)
        data2 = json.loads(body)
        self.assertEqual(data2['status'], 'done')
        self.assertEqual(data2['answer'], '继续后完成')
        self.assertTrue(any(m.get('content') == '请继续完成刚才的任务。' for m in self.seen[-1]))

    def test_chat_rejects_bad_payload(self):
        status, _, body = self._request('/api/chat', {'message': '   '})
        self.assertEqual(status, 400)
        self.assertEqual(json.loads(body)['error'], 'message 不能为空')
        status, _, body = self._request('/api/chat', {'message': 'x', 'history': 'bad'})
        self.assertEqual(status, 400)
        for bad in (0, 101, 'abc', True, 1.5):
            status, _, body = self._request('/api/chat', {'message': 'x', 'max_steps': bad})
            self.assertEqual(status, 400, msg='bad max_steps: ' + repr(bad))
            self.assertIn('max_steps', json.loads(body)['error'])

    def test_health(self):
        status, _, body = self._request('/api/health')
        self.assertEqual(status, 200)
        self.assertTrue(json.loads(body)['ok'])


if __name__ == '__main__':
    unittest.main()

