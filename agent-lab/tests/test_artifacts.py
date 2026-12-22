'''离线测试：artifact 存储、分页回读、参数边界与工具白名单。'''

from __future__ import annotations

import concurrent.futures
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentlab.artifacts import (
    ArtifactStore,
    DEFAULT_READ_CHARS,
    MAX_READ_SPAN,
    RESULT_ID_PATTERN,
    SUMMARY_ID_PATTERN,
)
from agentlab.tools.registry import TOOL_FUNCS, TOOL_SCHEMAS, TOOLS
from agentlab.tools.validate import validate_tool_call


class ArtifactStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ArtifactStore(Path(self.tmp.name, 'artifacts.db'))

    def tearDown(self):
        self.tmp.cleanup()

    def _save(self, content: str) -> str:
        result_id = self.store.new_result_id()
        self.store.save_result(
            result_id,
            tool='read_file',
            step=1,
            call_id='call_1',
            status='ok',
            args={'path': 'a.txt', 'reason': '测试'},
            content=content,
        )
        return result_id

    def test_new_result_id_format_and_unique(self):
        ids = {self.store.new_result_id() for _ in range(100)}
        self.assertEqual(len(ids), 100)
        for result_id in ids:
            self.assertRegex(result_id, RESULT_ID_PATTERN)

    def test_save_get_roundtrip_exact(self):
        payload = json.dumps({'path': '文档.txt', 'content': '你好\n世界', 'result_id': 'res_placeholder'}, ensure_ascii=False)
        result_id = self._save(payload)
        self.assertEqual(self.store.get_result_text(result_id), payload)
        self.assertIsNone(self.store.get_result_text('res_000000000000'))

        part = self.store.read_tool_result(result_id, start=0, end=8, reason='检查开头')
        self.assertEqual(part['source_result_id'], result_id)
        self.assertEqual(part['tool'], 'read_file')
        self.assertEqual(part['step'], 1)
        self.assertEqual(part['status'], 'ok')
        self.assertEqual(part['content'], payload[:8])
        self.assertEqual(part['total_chars'], len(payload))
        self.assertEqual(part['start'], 0)
        self.assertEqual(part['end'], 8)
        self.assertTrue(part['truncated'])
        self.assertEqual(part['next_start'], 8)

    def test_read_pagination_default_max_and_clamping(self):
        content = ''.join(chr(ord('a') + (i % 26)) for i in range(10000))
        result_id = self._save(content)

        first = self.store.read_tool_result(result_id, reason='第一页')
        self.assertEqual(first['start'], 0)
        self.assertEqual(first['end'], DEFAULT_READ_CHARS)
        self.assertEqual(first['content'], content[:DEFAULT_READ_CHARS])
        self.assertTrue(first['truncated'])
        self.assertEqual(first['next_start'], DEFAULT_READ_CHARS)

        second = self.store.read_tool_result(result_id, start=first['next_start'], reason='第二页')
        self.assertEqual(second['start'], DEFAULT_READ_CHARS)
        self.assertEqual(second['end'], DEFAULT_READ_CHARS * 2)
        self.assertEqual(second['content'], content[DEFAULT_READ_CHARS:DEFAULT_READ_CHARS * 2])

        tail = self.store.read_tool_result(result_id, start=9000, end=15000, reason='读尾部')
        self.assertEqual(tail['start'], 9000)
        self.assertEqual(tail['end'], 10000)
        self.assertEqual(tail['content'], content[9000:])
        self.assertFalse(tail['truncated'])
        self.assertNotIn('next_start', tail)

        max_span = self.store.read_tool_result(result_id, start=0, end=MAX_READ_SPAN, reason='最大跨度')
        self.assertEqual(max_span['end'], MAX_READ_SPAN)

        past_end = self.store.read_tool_result(result_id, start=12000, reason='超过末尾')
        self.assertEqual(past_end['content'], '')
        self.assertFalse(past_end['truncated'])

    def test_invalid_arguments_and_not_found(self):
        result_id = self._save('{"ok":true}')
        bad_calls = [
            lambda: self.store.read_tool_result('bad-id', reason='x'),
            lambda: self.store.read_tool_result('res_ABCDEF123456', reason='x'),
            lambda: self.store.read_tool_result(result_id),
            lambda: self.store.read_tool_result(result_id, reason='   '),
            lambda: self.store.read_tool_result(result_id, start=-1, reason='x'),
            lambda: self.store.read_tool_result(result_id, start=True, reason='x'),
            lambda: self.store.read_tool_result(result_id, start=0, end=0, reason='x'),
            lambda: self.store.read_tool_result(result_id, start=10, end=10, reason='x'),
            lambda: self.store.read_tool_result(result_id, start=0, end=MAX_READ_SPAN + 1, reason='x'),
        ]
        for call in bad_calls:
            result = call()
            self.assertEqual(result.get('error'), 'INVALID_ARGUMENT', msg=repr(result))

        missing = self.store.read_tool_result('res_000000000000', reason='不存在')
        self.assertEqual(missing.get('error'), 'NOT_FOUND')
        self.assertFalse(missing.get('retryable'))

    def test_concurrent_saves_and_reads(self):
        def worker(index):
            content = json.dumps({'index': index, 'pad': 'x' * 200}, ensure_ascii=False)
            result_id = self._save(content)
            return result_id, content

        with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
            saved = list(pool.map(worker, range(24)))
        for result_id, content in saved:
            self.assertEqual(self.store.get_result_text(result_id), content)
            part = self.store.read_tool_result(result_id, start=0, end=32, reason='并发检查')
            self.assertEqual(part['content'], content[:32])

    def test_registry_and_validation(self):
        self.assertEqual(len(TOOLS), 5)
        self.assertEqual(len(TOOL_SCHEMAS), 5)
        self.assertEqual(len(TOOL_FUNCS), 4)
        self.assertIn('read_tool_result', TOOL_SCHEMAS)
        self.assertNotIn('read_tool_result', TOOL_FUNCS)

        missing_reason = validate_tool_call('read_tool_result', {'result_id': 'res_0123456789ab'})
        self.assertEqual(missing_reason['error'], 'INVALID_ARGUMENT')
        self.assertIn('reason', missing_reason['message'])

        bad_pattern = validate_tool_call('read_tool_result', {'result_id': 'res_bad', 'reason': 'x'})
        self.assertEqual(bad_pattern['error'], 'INVALID_ARGUMENT')

        extra = validate_tool_call('read_tool_result', {'result_id': 'res_0123456789ab', 'reason': 'x', 'unknown': 1})
        self.assertEqual(extra['error'], 'INVALID_ARGUMENT')

        ok = validate_tool_call('read_tool_result', {'result_id': 'res_0123456789ab', 'start': 0, 'end': 100, 'reason': 'x'})
        self.assertIsNone(ok)

    def test_summary_id_format_save_get_roundtrip_and_validation(self):
        ids = {self.store.new_summary_id() for _ in range(100)}
        self.assertEqual(len(ids), 100)
        for summary_id in ids:
            self.assertRegex(summary_id, SUMMARY_ID_PATTERN)
        self.assertIsNone(self.store.get_summary('sum_000000000000'))
        self.assertIsNone(self.store.get_summary('bad-id'))

        summary_id = self.store.new_summary_id()
        record = {
            'template_version': 'l2b-summary-v1',
            'summary': {
                'goal': '测试摘要',
                'constraints': [],
                'confirmed_facts': ['事实一'],
                'files': ['src/app.py:55 — 目标行'],
                'decisions': [],
                'todos': [],
                'open_questions': [],
                'recent_errors': [],
            },
            'references': {
                'message_range': {'start': 1, 'end': 4, 'message_count': 3},
                'result_ids': ['res_0123456789ab'],
            },
        }
        originals = [
            {'role': 'user', 'content': '旧问题'},
            {'role': 'assistant', 'content': '旧回答'},
            {'role': 'tool', 'tool_call_id': 'c1', 'content': '{"result_id":"res_0123456789ab"}'},
        ]
        self.store.save_summary(
            summary_id,
            template_version='l2b-summary-v1',
            message_start=1,
            message_end=4,
            result_ids=['res_0123456789ab'],
            summary=record,
            original_messages=originals,
            token_estimate=321,
            model='test-model',
        )
        loaded = self.store.get_summary(summary_id)
        self.assertIsNotNone(loaded)
        self.assertEqual(loaded['summary_id'], summary_id)
        self.assertEqual(loaded['template_version'], 'l2b-summary-v1')
        self.assertEqual(loaded['message_start'], 1)
        self.assertEqual(loaded['message_end'], 4)
        self.assertEqual(loaded['result_ids'], ['res_0123456789ab'])
        self.assertEqual(loaded['summary'], record)
        self.assertEqual(loaded['original_messages'], originals)
        self.assertEqual(loaded['token_estimate'], 321)
        self.assertEqual(loaded['model'], 'test-model')
        self.assertEqual(loaded['original_chars'], len(json.dumps(originals, ensure_ascii=False)))

        bad_calls = [
            lambda: self.store.save_summary(
                'bad-id',
                template_version='l2b-summary-v1',
                message_start=0,
                message_end=1,
                result_ids=[],
                summary=record,
                original_messages=originals,
            ),
            lambda: self.store.save_summary(
                self.store.new_summary_id(),
                template_version='',
                message_start=0,
                message_end=1,
                result_ids=[],
                summary=record,
                original_messages=originals,
            ),
            lambda: self.store.save_summary(
                self.store.new_summary_id(),
                template_version='l2b-summary-v1',
                message_start=2,
                message_end=1,
                result_ids=[],
                summary=record,
                original_messages=originals,
            ),
            lambda: self.store.save_summary(
                self.store.new_summary_id(),
                template_version='l2b-summary-v1',
                message_start=0,
                message_end=1,
                result_ids=['bad-result-id'],
                summary=record,
                original_messages=originals,
            ),
        ]
        for call in bad_calls:
            with self.assertRaises(ValueError):
                call()


if __name__ == '__main__':
    unittest.main()
