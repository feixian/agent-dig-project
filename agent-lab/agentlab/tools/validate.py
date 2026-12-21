'''执行前校验：白名单 + JSON Schema 子集。'''

from __future__ import annotations

import re

from .registry import TOOL_SCHEMAS


def _err(code: str, message: str) -> dict:
    return {'error': code, 'message': message, 'retryable': False}


def validate_tool_call(name: str, args) -> dict | None:
    if name not in TOOL_SCHEMAS:
        return _err('UNKNOWN_TOOL', '工具不在白名单：' + str(name))
    schema = TOOL_SCHEMAS[name]
    if not isinstance(args, dict):
        return _err('INVALID_ARGUMENT', '参数必须是对象')
    props = schema.get('properties', {})
    for key in schema.get('required', []):
        if key not in args:
            return _err('INVALID_ARGUMENT', '缺少参数：' + key)
    if schema.get('additionalProperties') is False:
        for key in args:
            if key not in props:
                return _err('INVALID_ARGUMENT', '多余参数：' + key)
    for key, value in args.items():
        spec = props.get(key, {})
        expected = spec.get('type')
        if expected == 'string' and not isinstance(value, str):
            return _err('INVALID_ARGUMENT', '参数类型不对：' + key + ' 应为 string')
        if expected == 'integer' and (not isinstance(value, int) or isinstance(value, bool)):
            return _err('INVALID_ARGUMENT', '参数类型不对：' + key + ' 应为 integer')
        if expected == 'integer' and isinstance(value, int):
            minimum = spec.get('minimum')
            maximum = spec.get('maximum')
            if minimum is not None and value < minimum:
                return _err('INVALID_ARGUMENT', key + ' 不能小于 ' + str(minimum))
            if maximum is not None and value > maximum:
                return _err('INVALID_ARGUMENT', key + ' 不能大于 ' + str(maximum))
        pattern = spec.get('pattern')
        if pattern and isinstance(value, str) and not re.fullmatch(pattern, value):
            return _err('INVALID_ARGUMENT', '参数格式不对：' + key)
    return None

