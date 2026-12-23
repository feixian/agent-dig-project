'''L2b 会话摘要：版本化 prompt、结构化校验、identifier 保留与摘要块渲染。'''

from __future__ import annotations

import json
import re

from .artifacts import RESULT_ID_PATTERN
from .messages import system_message, user_message

SUMMARY_PROMPT_VERSION = 'l2b-summary-v1'
SUMMARY_REQUIRED_FIELDS = (
    'goal',
    'constraints',
    'confirmed_facts',
    'files',
    'decisions',
    'todos',
    'open_questions',
    'recent_errors',
)
SUMMARY_LIST_FIELDS = SUMMARY_REQUIRED_FIELDS[1:]

SUMMARY_SYSTEM_PROMPT = (
    '你是会话压缩器。请把给出的较早会话消息压缩成一个可校验的 JSON 对象，只输出 JSON，不要输出 markdown 或解释。'
    'JSON 必须包含且只使用以下字段：'
    'goal（非空字符串，说明会话目标）；'
    'constraints、confirmed_facts、files、decisions、todos、open_questions、recent_errors（均为字符串数组，可为空数组）。'
    'files 的每一项写成 "path:line-range — 说明"，保留原始路径和行号。'
    '必须原样保留消息中出现的路径、result_id、关键数字、错误码、唯一标记和已确认事实；不得编造，不确定的信息放入 open_questions。'
    '这是有损工作索引，不是原文；摘要要短而准确，便于后续按 result_id 回读原文。'
)

PATH_SLASH_PATTERN = re.compile(r'(?<![\w./\\-])(?:[\w.-]+[\\/])+[\w.-]+\.[A-Za-z0-9]{1,8}')
PATH_FILE_PATTERN = re.compile(
    r'(?<![\w./\\-])[\w.-]+\.(?:txt|md|py|json|jsonl|ya?ml|toml|cfg|ini|log|csv|js|ts|html|css)(?![\w.-])',
    re.IGNORECASE,
)
ERROR_CODE_PATTERN = re.compile(r'\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+(?![A-Za-z0-9_-])')
ERROR_LABEL_PATTERN = re.compile(r'(?:错误码|error(?:\s+code)?)\s*[:：=#]?\s*([A-Z][A-Z0-9_-]{1,})', re.IGNORECASE)
KEY_NUMBER_PATTERN = re.compile(r'(?:关键数字|编号|行号|number)\s*[:：=#]?\s*(-?\d{1,10})', re.IGNORECASE)
LINE_NUMBER_PATTERN = re.compile(r'第\s*(\d{1,10})\s*行')
KEY_LITERAL_PATTERN = re.compile(r'\b[A-Z][A-Z0-9]*(?:[_-][A-Z0-9]+)+\b')

SEMANTIC_NUMBER_KEYS = {
    'start_line',
    'end_line',
    'total_lines',
    'returncode',
    'bytes_written',
    'total',
    'total_chars',
    'next_start_line',
    'next_start',
}
PATH_KEYS = {'path', 'file', 'file_path', 'target_path', 'filename'}


class SummaryValidationError(ValueError):
    pass


def _add_unique(items: list, value: str) -> None:
    if value and value not in items:
        items.append(value)


def _scan_text(text: str, paths: list, error_codes: list, key_numbers: list, key_literals: list) -> None:
    if not text:
        return
    for match in PATH_SLASH_PATTERN.findall(text):
        _add_unique(paths, match)
    for match in PATH_FILE_PATTERN.findall(text):
        _add_unique(paths, match)
    for match in ERROR_CODE_PATTERN.findall(text):
        _add_unique(error_codes, match)
    for match in ERROR_LABEL_PATTERN.findall(text):
        _add_unique(error_codes, match.upper())
    for match in KEY_NUMBER_PATTERN.findall(text):
        _add_unique(key_numbers, match)
    for match in LINE_NUMBER_PATTERN.findall(text):
        _add_unique(key_numbers, match)
    for match in KEY_LITERAL_PATTERN.findall(text):
        if any(ch.isdigit() for ch in match):
            _add_unique(key_literals, match)


def _scan_value(value, paths: list, error_codes: list, key_numbers: list, key_literals: list) -> None:
    if isinstance(value, str):
        _scan_text(value, paths, error_codes, key_numbers, key_literals)
        stripped = value.strip()
        if stripped.startswith('{') or stripped.startswith('['):
            try:
                parsed = json.loads(stripped)
            except (TypeError, ValueError):
                parsed = None
            if isinstance(parsed, (dict, list)):
                _scan_value(parsed, paths, error_codes, key_numbers, key_literals)
        return
    if isinstance(value, list):
        for item in value:
            _scan_value(item, paths, error_codes, key_numbers, key_literals)
        return
    if not isinstance(value, dict):
        return
    for key, item in value.items():
        if key in PATH_KEYS and isinstance(item, str) and item.strip():
            _add_unique(paths, item.strip())
        if key == 'error' and isinstance(item, str) and item.strip():
            _add_unique(error_codes, item.strip())
        if key in SEMANTIC_NUMBER_KEYS and isinstance(item, (int, float)) and not isinstance(item, bool):
            number = str(int(item))
            _add_unique(key_numbers, number)
        _scan_value(item, paths, error_codes, key_numbers, key_literals)


def extract_source_identifiers(messages, start: int, end: int, result_ids) -> dict:
    paths = []
    error_codes = []
    key_numbers = []
    key_literals = []
    for message in list(messages or [])[start:end]:
        if not isinstance(message, dict):
            continue
        _scan_value(message.get('content'), paths, error_codes, key_numbers, key_literals)
        if message.get('tool_calls'):
            _scan_value(message.get('tool_calls'), paths, error_codes, key_numbers, key_literals)
    key_literals = [item for item in key_literals if item not in error_codes]
    clean_result_ids = []
    for result_id in result_ids or []:
        if isinstance(result_id, str) and RESULT_ID_PATTERN.fullmatch(result_id):
            _add_unique(clean_result_ids, result_id)
    return {
        'result_ids': clean_result_ids,
        'paths': paths,
        'error_codes': error_codes,
        'key_numbers': key_numbers,
        'key_literals': key_literals,
    }


def build_summary_request_payload(messages, start: int, end: int, result_ids) -> dict:
    covered = []
    for message in list(messages or [])[start:end]:
        if not isinstance(message, dict):
            continue
        item = {'role': message.get('role')}
        if 'content' in message:
            item['content'] = message.get('content')
        if message.get('tool_calls'):
            item['tool_calls'] = message.get('tool_calls')
        if message.get('name'):
            item['name'] = message.get('name')
        covered.append(item)
    return {
        'template_version': SUMMARY_PROMPT_VERSION,
        'covered_message_range': {'start': start, 'end': end},
        'known_result_ids': list(result_ids or []),
        'messages': covered,
    }


def build_summary_messages(messages, start: int, end: int, result_ids) -> list:
    payload = build_summary_request_payload(messages, start, end, result_ids)
    return [
        system_message(SUMMARY_SYSTEM_PROMPT),
        user_message(json.dumps(payload, ensure_ascii=False, separators=(',', ':'))),
    ]


def _strip_code_fence(text: str) -> str:
    stripped = text.strip()
    if not stripped.startswith('```'):
        return stripped
    lines = stripped.splitlines()
    if lines and lines[0].strip().startswith('```'):
        lines = lines[1:]
    if lines and lines[-1].strip() == '```':
        lines = lines[:-1]
    return '\n'.join(lines).strip()


def parse_summary_content(content) -> dict:
    if not isinstance(content, str) or not content.strip():
        raise SummaryValidationError('摘要内容为空')
    text = _strip_code_fence(content)
    try:
        parsed = json.loads(text)
    except (TypeError, ValueError):
        first = text.find('{')
        last = text.rfind('}')
        if first < 0 or last <= first:
            raise SummaryValidationError('摘要不是合法 JSON 对象')
        try:
            parsed = json.loads(text[first:last + 1])
        except (TypeError, ValueError) as exc:
            raise SummaryValidationError('摘要不是合法 JSON 对象') from exc
    if not isinstance(parsed, dict):
        raise SummaryValidationError('摘要必须是 JSON 对象')
    return validate_summary_fields(parsed)


def validate_summary_fields(data: dict) -> dict:
    if not isinstance(data, dict):
        raise SummaryValidationError('摘要必须是 JSON 对象')
    missing = [field for field in SUMMARY_REQUIRED_FIELDS if field not in data]
    if missing:
        raise SummaryValidationError('摘要缺少字段：' + ', '.join(missing))
    goal = data.get('goal')
    if not isinstance(goal, str) or not goal.strip():
        raise SummaryValidationError('摘要 goal 必须是非空字符串')
    normalized = {'goal': goal.strip()}
    has_detail = False
    for field in SUMMARY_LIST_FIELDS:
        value = data.get(field)
        if not isinstance(value, list):
            raise SummaryValidationError('摘要字段 ' + field + ' 必须是字符串数组')
        items = []
        for item in value:
            if not isinstance(item, str):
                raise SummaryValidationError('摘要字段 ' + field + ' 只能包含字符串')
            clean = item.strip()
            if clean:
                items.append(clean)
        if items:
            has_detail = True
        normalized[field] = items
    if not has_detail and len(normalized['goal']) <= 1:
        raise SummaryValidationError('摘要内容为空')
    return normalized


def build_summary_record(
    summary_fields: dict,
    *,
    message_start: int,
    message_end: int,
    result_ids,
    original_messages,
    template_version: str = SUMMARY_PROMPT_VERSION,
) -> dict:
    source_identifiers = extract_source_identifiers(
        original_messages,
        message_start,
        message_end,
        result_ids,
    )
    references = {
        'message_range': {
            'start': int(message_start),
            'end': int(message_end),
            'message_count': max(0, int(message_end) - int(message_start)),
        },
        'result_ids': list(source_identifiers['result_ids']),
        'source_identifiers': {
            'paths': source_identifiers['paths'],
            'error_codes': source_identifiers['error_codes'],
            'key_numbers': source_identifiers['key_numbers'],
            'key_literals': source_identifiers['key_literals'],
        },
    }
    record = {
        'template_version': template_version,
        'summary': summary_fields,
        'references': references,
    }
    preservation = validate_summary_preservation(record)
    record['preservation'] = preservation
    return record


def validate_summary_preservation(record: dict) -> dict:
    summary_text = json.dumps(record.get('summary') or {}, ensure_ascii=False)
    references = record.get('references') or {}
    reference_text = json.dumps(references, ensure_ascii=False)
    identifiers = references.get('source_identifiers') or {}
    groups = [
        ('result_ids', references.get('result_ids') or []),
        ('paths', identifiers.get('paths') or []),
        ('error_codes', identifiers.get('error_codes') or []),
        ('key_numbers', identifiers.get('key_numbers') or []),
        ('key_literals', identifiers.get('key_literals') or []),
    ]
    checked = 0
    in_body = 0
    via_pointers = []
    missing = []
    for category, values in groups:
        for value in values:
            text = str(value)
            escaped_text = json.dumps(text, ensure_ascii=False)[1:-1]
            checked += 1
            if escaped_text in summary_text:
                in_body += 1
            elif escaped_text in reference_text:
                via_pointers.append(category + ':' + text)
            else:
                missing.append(category + ':' + text)
    rate = 1.0 if not missing else (checked - len(missing)) / checked if checked else 1.0
    result = {
        'checked': checked,
        'in_summary_body': in_body,
        'via_source_pointers': via_pointers,
        'missing': missing,
        'rate': rate,
    }
    if missing:
        raise SummaryValidationError('摘要丢失关键 identifier：' + ', '.join(missing))
    return result


def render_summary_message(record: dict, summary_id: str) -> str:
    template_version = record.get('template_version') or SUMMARY_PROMPT_VERSION
    message_range = ((record.get('references') or {}).get('message_range') or {})
    result_ids = (record.get('references') or {}).get('result_ids') or []
    lines = [
        '[L2b 会话摘要]',
        'summary_id: ' + summary_id,
        'template_version: ' + template_version,
        'covered_message_range: [' + str(message_range.get('start')) + ', ' + str(message_range.get('end')) + ')',
        '说明：这是较早对话的有损摘要，不是完整原文。精确内容请用 read_tool_result(result_id=..., start=0) 回读；'
        '没有工具 result_id 的内容可通过 summary_id 对应的原文快照追溯。',
        'result_ids: ' + json.dumps(result_ids, ensure_ascii=False),
        'summary_record: ' + json.dumps(record, ensure_ascii=False, separators=(',', ':')),
    ]
    return '\n'.join(lines)

