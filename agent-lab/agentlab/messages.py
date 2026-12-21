'''消息构造：统一 OpenAI chat 消息格式。'''

from __future__ import annotations

import json


def system_message(content: str) -> dict:
    return {'role': 'system', 'content': content}


def user_message(content: str) -> dict:
    return {'role': 'user', 'content': content}


def assistant_message(content: str) -> dict:
    return {'role': 'assistant', 'content': content}


def assistant_tool_calls_message(tool_calls: list, content: str | None = None) -> dict:
    return {
        'role': 'assistant',
        'content': content or None,
        'tool_calls': [
            {
                'id': call['id'],
                'type': 'function',
                'function': {
                    'name': call['name'],
                    'arguments': json.dumps(call['arguments'], ensure_ascii=False),
                },
            }
            for call in tool_calls
        ],
    }


def tool_message(tool_call_id: str, content: str) -> dict:
    return {'role': 'tool', 'tool_call_id': tool_call_id, 'content': content}

