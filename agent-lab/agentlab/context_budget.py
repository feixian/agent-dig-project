'''Token 估算与上下文窗口预算：可注入计数器、零依赖默认启发式。'''

from __future__ import annotations

import json
from typing import Protocol

DEFAULT_MESSAGE_OVERHEAD_TOKENS = 4
DEFAULT_TOOL_OVERHEAD_TOKENS = 8


class TokenCounter(Protocol):
    def count_text(self, text: str) -> int:
        ...


class HeuristicTokenCounter:
    name = 'heuristic-v1'

    def count_text(self, text: str) -> int:
        if not text:
            return 0
        cjk_chars = 0
        ascii_chars = 0
        for char in text:
            if char.isascii():
                ascii_chars += 1
            else:
                cjk_chars += 1
        return cjk_chars + (ascii_chars + 3) // 4


def _counter_name(counter) -> str:
    name = getattr(counter, 'name', None)
    if isinstance(name, str) and name.strip():
        return name.strip()
    return type(counter).__name__


def _count(counter, text: str) -> int:
    if not text:
        return 0
    value = counter.count_text(text)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError('TokenCounter.count_text 必须返回数值')
    return max(0, int(value))


def _json_text(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(',', ':'))


def _content_text(content) -> str:
    if content is None:
        return ''
    if isinstance(content, str):
        return content
    return _json_text(content)


def estimate_text_tokens(text: str, token_counter=None) -> int:
    counter = token_counter if token_counter is not None else HeuristicTokenCounter()
    return _count(counter, '' if text is None else str(text))


def estimate_message_tokens(message: dict, token_counter=None) -> int:
    counter = token_counter if token_counter is not None else HeuristicTokenCounter()
    tokens = DEFAULT_MESSAGE_OVERHEAD_TOKENS
    tokens += _count(counter, _content_text(message.get('content')))
    tool_calls = message.get('tool_calls')
    if tool_calls:
        tokens += _count(counter, _json_text(tool_calls))
    return tokens


def estimate_request_tokens(
    messages,
    tools,
    *,
    token_counter=None,
    reserved_output_tokens: int = 0,
) -> dict:
    counter = token_counter if token_counter is not None else HeuristicTokenCounter()
    system_tokens = 0
    conversation_tokens = 0
    for message in messages or []:
        if not isinstance(message, dict):
            continue
        tokens = estimate_message_tokens(message, counter)
        if message.get('role') == 'system':
            system_tokens += tokens
        else:
            conversation_tokens += tokens

    tool_list = list(tools or [])
    tool_schema_tokens = 0
    if tool_list:
        tool_schema_tokens = (
            len(tool_list) * DEFAULT_TOOL_OVERHEAD_TOKENS
            + _count(counter, _json_text(tool_list))
        )

    reserved = max(0, int(reserved_output_tokens or 0))
    input_tokens = system_tokens + tool_schema_tokens + conversation_tokens
    return {
        'token_counter': _counter_name(counter),
        'system_tokens': system_tokens,
        'tool_schema_tokens': tool_schema_tokens,
        'conversation_tokens': conversation_tokens,
        'input_tokens': input_tokens,
        'reserved_output_tokens': reserved,
        'total_tokens': input_tokens + reserved,
    }


def evaluate_budget(breakdown: dict, policy: dict) -> dict:
    context_tokens = int(policy['model_context_tokens'])
    trigger_ratio = float(policy['context_trigger_ratio'])
    reserved_tokens = int(policy['reserved_output_tokens'])
    trigger_tokens = max(1, int(context_tokens * trigger_ratio))
    total_tokens = int(breakdown.get('total_tokens', 0))
    triggered = total_tokens > trigger_tokens
    return {
        'model_context_tokens': context_tokens,
        'context_trigger_ratio': trigger_ratio,
        'context_trigger_tokens': trigger_tokens,
        'reserved_output_tokens': reserved_tokens,
        'triggered': triggered,
        'trigger_reason': 'token_threshold_exceeded' if triggered else 'below_threshold',
    }

