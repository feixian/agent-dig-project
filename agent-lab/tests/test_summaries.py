'''离线测试：L2b 摘要解析/校验、identifier 保留率与摘要块渲染。'''

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from agentlab.summaries import (
    SUMMARY_PROMPT_VERSION,
    SummaryValidationError,
    build_summary_messages,
    build_summary_record,
    extract_source_identifiers,
    parse_summary_content,
    render_summary_message,
    validate_summary_fields,
    validate_summary_preservation,
)


def valid_fields():
    return {
        'goal': '核对 src/app.py 第 55 行与关键数字 4821',
        'constraints': ['只读检查'],
        'confirmed_facts': ['已确认 NEEDLE_7Q9-ORBIT-4821'],
        'files': ['src/app.py:55 — 目标行'],
        'decisions': [],
        'todos': [],
        'open_questions': [],
        'recent_errors': ['NOT_FOUND: 示例错误'],
    }


class SummaryTests(unittest.TestCase):
    def test_parse_valid_fenced_json_and_validate_fields(self):
        payload = json.dumps(valid_fields(), ensure_ascii=False)
        parsed = parse_summary_content('\n'.join(['```json', payload, '```']))
        self.assertEqual(parsed['goal'], valid_fields()['goal'])
        self.assertEqual(parsed['constraints'], ['只读检查'])
        self.assertEqual(parsed['recent_errors'], ['NOT_FOUND: 示例错误'])

        prefixed = parse_summary_content('摘要如下：\n' + payload + '\n完成')
        self.assertEqual(prefixed['files'], ['src/app.py:55 — 目标行'])

        normalized = validate_summary_fields({
            **valid_fields(),
            'confirmed_facts': ['  事实一  ', '   ', '事实二'],
            'extra_field': 'ignored',
        })
        self.assertEqual(normalized['confirmed_facts'], ['事实一', '事实二'])
        self.assertNotIn('extra_field', normalized)

    def test_reject_empty_malformed_and_incomplete_summaries(self):
        invalid_contents = [
            '',
            '   ',
            '不是 JSON',
            '[]',
            json.dumps({}),
            json.dumps({**valid_fields(), 'goal': ''}),
            json.dumps({**valid_fields(), 'constraints': '不是数组'}),
            json.dumps({**valid_fields(), 'files': [{'path': 'src/app.py'}]}),
            json.dumps({key: value for key, value in valid_fields().items() if key != 'todos'}),
        ]
        for content in invalid_contents:
            with self.assertRaises(SummaryValidationError, msg=repr(content)):
                parse_summary_content(content)

    def test_identifier_extraction_and_100_percent_preservation(self):
        messages = [
            {
                'role': 'user',
                'content': '读取 src/app.py 第 55 行，关键数字：4821，错误码 NOT_FOUND，标记 NEEDLE_7Q9-ORBIT-4821',
            },
            {
                'role': 'assistant',
                'content': None,
                'tool_calls': [{
                    'id': 'old_call',
                    'type': 'function',
                    'function': {
                        'name': 'read_file',
                        'arguments': json.dumps({'path': 'src/app.py', 'reason': '读取'}, ensure_ascii=False),
                    },
                }],
            },
            {
                'role': 'tool',
                'tool_call_id': 'old_call',
                'content': json.dumps({
                    'result_id': 'res_0123456789ab',
                    'path': 'data/report.txt',
                    'total_lines': 123,
                    'bytes_written': 456,
                    'error': 'INVALID_ARGUMENT',
                    'content': 'line 55 data',
                }, ensure_ascii=False),
            },
        ]
        result_ids = ['res_0123456789ab']
        identifiers = extract_source_identifiers(messages, 0, 3, result_ids)
        self.assertEqual(identifiers['result_ids'], ['res_0123456789ab'])
        self.assertIn('src/app.py', identifiers['paths'])
        self.assertIn('data/report.txt', identifiers['paths'])
        self.assertIn('NOT_FOUND', identifiers['error_codes'])
        self.assertIn('INVALID_ARGUMENT', identifiers['error_codes'])
        self.assertNotIn('NEEDLE_7Q9', identifiers['error_codes'])
        self.assertIn('NEEDLE_7Q9-ORBIT-4821', identifiers['key_literals'])
        self.assertIn('4821', identifiers['key_numbers'])
        self.assertIn('55', identifiers['key_numbers'])
        self.assertIn('123', identifiers['key_numbers'])
        self.assertIn('456', identifiers['key_numbers'])

        fields = {
            'goal': '读取文件并保留关键定位信息',
            'constraints': [],
            'confirmed_facts': [],
            'files': [],
            'decisions': [],
            'todos': [],
            'open_questions': [],
            'recent_errors': [],
        }
        record = build_summary_record(
            fields,
            message_start=0,
            message_end=3,
            result_ids=result_ids,
            original_messages=messages,
        )
        preservation = record['preservation']
        self.assertEqual(preservation['rate'], 1.0)
        self.assertEqual(preservation['missing'], [])
        self.assertGreater(preservation['checked'], 0)
        self.assertTrue(preservation['via_source_pointers'])
        self.assertEqual(record['references']['result_ids'], result_ids)
        self.assertEqual(record['references']['message_range']['start'], 0)
        self.assertEqual(record['references']['message_range']['end'], 3)

        rendered = render_summary_message(record, 'sum_0123456789ab')
        self.assertIn('[L2b 会话摘要]', rendered)
        self.assertIn('sum_0123456789ab', rendered)
        self.assertIn('res_0123456789ab', rendered)
        self.assertIn('src/app.py', rendered)
        self.assertIn('NOT_FOUND', rendered)
        self.assertIn('4821', rendered)
        self.assertIn('NEEDLE_7Q9-ORBIT-4821', rendered)
        self.assertIn('read_tool_result', rendered)

        pointer_only = build_summary_record(
            {
                'goal': '读取文件',
                'constraints': [],
                'confirmed_facts': [],
                'files': [],
                'decisions': [],
                'todos': [],
                'open_questions': [],
                'recent_errors': [],
            },
            message_start=0,
            message_end=3,
            result_ids=result_ids,
            original_messages=messages,
        )
        checked = validate_summary_preservation(pointer_only)
        self.assertEqual(checked['rate'], 1.0)
        self.assertEqual(checked['missing'], [])
        self.assertTrue(checked['via_source_pointers'])

    def test_windows_backslash_paths_preserved_in_body_and_source_pointers(self):
        messages = [
            {
                'role': 'user',
                'content': '读取 agent-lab\\README.md 与 scripts\\test.cmd',
            },
            {
                'role': 'tool',
                'content': json.dumps({'path': 'scripts\\test.cmd'}, ensure_ascii=False),
            },
        ]
        identifiers = extract_source_identifiers(messages, 0, 2, [])
        self.assertIn('agent-lab\\README.md', identifiers['paths'])
        self.assertIn('scripts\\test.cmd', identifiers['paths'])

        pointer_only = build_summary_record(
            {
                'goal': '读取 Windows 路径文件',
                'constraints': [],
                'confirmed_facts': [],
                'files': [],
                'decisions': [],
                'todos': [],
                'open_questions': [],
                'recent_errors': [],
            },
            message_start=0,
            message_end=2,
            result_ids=[],
            original_messages=messages,
        )
        checked = pointer_only['preservation']
        self.assertEqual(checked['rate'], 1.0)
        self.assertEqual(checked['missing'], [])
        self.assertIn('paths:agent-lab\\README.md', checked['via_source_pointers'])
        self.assertIn('paths:scripts\\test.cmd', checked['via_source_pointers'])

        in_body = build_summary_record(
            {
                'goal': '读取 agent-lab\\README.md',
                'constraints': [],
                'confirmed_facts': ['scripts\\test.cmd 保持可读'],
                'files': [],
                'decisions': [],
                'todos': [],
                'open_questions': [],
                'recent_errors': [],
            },
            message_start=0,
            message_end=2,
            result_ids=[],
            original_messages=messages,
        )
        checked = in_body['preservation']
        self.assertEqual(checked['rate'], 1.0)
        self.assertEqual(checked['missing'], [])
        self.assertEqual(checked['in_summary_body'], 2)
        self.assertEqual(checked['via_source_pointers'], [])

    def test_build_summary_messages_contains_version_range_and_result_ids(self):
        messages = [
            {'role': 'user', 'content': '旧问题'},
            {'role': 'assistant', 'content': '旧回答'},
        ]
        request = build_summary_messages(messages, 0, 2, ['res_0123456789ab'])
        self.assertEqual([m['role'] for m in request], ['system', 'user'])
        self.assertIn('JSON', request[0]['content'])
        payload = json.loads(request[1]['content'])
        self.assertEqual(payload['template_version'], SUMMARY_PROMPT_VERSION)
        self.assertEqual(payload['covered_message_range'], {'start': 0, 'end': 2})
        self.assertEqual(payload['known_result_ids'], ['res_0123456789ab'])
        self.assertEqual(payload['messages'], messages)


if __name__ == '__main__':
    unittest.main()

