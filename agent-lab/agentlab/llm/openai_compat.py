'''OpenAI 兼容 Chat Completions 适配（只用标准库）。'''

from __future__ import annotations

import json
import urllib.error
import urllib.request


class ModelError(RuntimeError):
    pass


def _normalize_content(content) -> str:
    if content is None:
        return ''
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict) and isinstance(part.get('text'), str):
                parts.append(part['text'])
        return '\n'.join(parts)
    return str(content)


def _normalize_usage(data) -> dict | None:
    if not isinstance(data, dict):
        return None
    usage = {}
    for key in ('prompt_tokens', 'completion_tokens', 'total_tokens'):
        value = data.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            usage[key] = value
    return usage or None


class OpenAIModel:
    def __init__(self, api_key: str, base_url: str, model: str, timeout: int = 60) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip('/')
        self.model = model
        self.timeout = timeout

    def decide(self, messages: list, tools: list) -> dict:
        payload = {
            'model': self.model,
            'messages': messages,
        }
        if tools:
            payload['tools'] = tools
            payload['tool_choice'] = 'auto'
        request = urllib.request.Request(
            self.base_url + '/chat/completions',
            data=json.dumps(payload, ensure_ascii=False).encode('utf-8'),
            headers={
                'Content-Type': 'application/json',
                'Authorization': 'Bearer ' + self.api_key,
            },
            method='POST',
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                data = json.loads(response.read().decode('utf-8'))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode('utf-8', errors='replace')[:500]
            raise ModelError('模型接口返回 HTTP ' + str(exc.code) + '：' + detail) from exc
        except urllib.error.URLError as exc:
            raise ModelError('连接模型接口失败：' + str(exc.reason)) from exc

        try:
            message = data['choices'][0]['message']
        except (KeyError, IndexError, TypeError) as exc:
            raise ModelError('模型返回格式异常：' + str(data)[:300]) from exc

        content = _normalize_content(message.get('content'))
        reasoning = message.get('reasoning_content')
        if not isinstance(reasoning, str):
            reasoning = message.get('reasoning') if isinstance(message.get('reasoning'), str) else ''
        usage = _normalize_usage(data.get('usage'))

        calls = message.get('tool_calls') or []
        if calls:
            tool_calls = []
            for i, call in enumerate(calls):
                function = call.get('function') or {}
                raw_args = function.get('arguments')
                try:
                    arguments = json.loads(raw_args) if raw_args else {}
                except json.JSONDecodeError:
                    arguments = {}
                if not isinstance(arguments, dict):
                    arguments = {}
                tool_calls.append({
                    'id': call.get('id') or ('call_' + str(i)),
                    'name': function.get('name') or '',
                    'arguments': arguments,
                })
            return {
                'type': 'tool',
                'tool_calls': tool_calls,
                'content': content,
                'reasoning': reasoning,
                'usage': usage,
            }

        return {
            'type': 'final',
            'answer': content,
            'content': content,
            'reasoning': reasoning,
            'usage': usage,
        }

