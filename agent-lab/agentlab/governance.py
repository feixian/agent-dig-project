'''审批与治理：工具权限声明、scope 校验、审批策略与幂等键派生。'''

from __future__ import annotations

import hashlib
import json
import queue
import threading
import time
import uuid

from . import config
from .tools.builtin import (
    MAX_BASH_OUTPUT,
    MAX_BASH_TIMEOUT,
    MAX_LIST_ENTRIES,
    MAX_READ_CHARS,
    _resolve,
)

APPROVAL_DECISIONS = ('allow_once', 'allow_session', 'deny')

# 执行层唯一的工具治理声明来源：access / scope / approval / timeout / 输出上限 / 重试上限。
TOOL_POLICIES = {
    'read_file': {
        'access': 'read',
        'scope': 'workspace',
        'approval': 'never',
        'timeout_seconds': None,
        'max_output_chars': MAX_READ_CHARS,
        'max_output_entries': None,
        'max_retries': 0,
    },
    'write_file': {
        'access': 'write',
        'scope': 'workspace',
        'approval': 'policy',
        'timeout_seconds': None,
        'max_output_chars': None,
        'max_output_entries': None,
        'max_retries': 0,
    },
    'list_dir': {
        'access': 'read',
        'scope': 'workspace',
        'approval': 'never',
        'timeout_seconds': None,
        'max_output_chars': None,
        'max_output_entries': MAX_LIST_ENTRIES,
        'max_retries': 0,
    },
    'bash': {
        'access': 'exec',
        'scope': 'workspace_cwd',
        'approval': 'policy',
        'timeout_seconds': MAX_BASH_TIMEOUT,
        'max_output_chars': MAX_BASH_OUTPUT,
        'max_output_entries': None,
        'max_retries': 0,
    },
    'read_tool_result': {
        'access': 'read',
        'scope': 'artifact_store',
        'approval': 'never',
        'timeout_seconds': None,
        'max_output_chars': 8192,
        'max_output_entries': None,
        'max_retries': 0,
    },
}


def tool_declarations() -> dict:
    return {name: dict(spec) for name, spec in TOOL_POLICIES.items()}


def requires_approval(tool_name: str) -> bool:
    spec = TOOL_POLICIES.get(tool_name)
    return bool(spec and spec.get('approval') == 'policy')


def validate_tool_scope(tool_name: str, args) -> dict | None:
    '''执行层 scope 校验：文件工具限制在工作区内，bash 由执行器固定工作区 cwd。'''
    if not isinstance(args, dict):
        return None
    if tool_name in ('read_file', 'write_file', 'list_dir'):
        path = args.get('path')
        if path is None and tool_name == 'list_dir':
            path = '.'
        if not isinstance(path, str):
            return None
        if _resolve(path) is None:
            return {'error': 'FORBIDDEN', 'message': '路径不在工作区内：' + str(path), 'retryable': False}
    return None


def _normalize_args(args) -> dict:
    return args if isinstance(args, dict) else {}


def business_args(args) -> dict:
    return {key: value for key, value in _normalize_args(args).items() if key not in ('reason', 'idempotency_key')}


def args_digest(tool_name: str, args) -> str:
    payload = json.dumps(
        {'tool': tool_name, 'args': business_args(args)},
        ensure_ascii=False,
        sort_keys=True,
        separators=(',', ':'),
    )
    return hashlib.sha256(payload.encode('utf-8')).hexdigest()


def derive_idempotency_key(run_id: str, tool_name: str, call_id: str, args) -> str:
    raw = _normalize_args(args).get('idempotency_key')
    if isinstance(raw, str) and raw.strip():
        seed = 'explicit|' + str(tool_name) + '|' + raw.strip()
    else:
        seed = 'auto|' + str(run_id) + '|' + str(tool_name) + '|' + str(call_id)
    return 'idem_' + hashlib.sha256(seed.encode('utf-8')).hexdigest()[:24]


def _clip(text, limit: int = 300) -> str:
    value = '' if text is None else str(text)
    if len(value) <= limit:
        return value
    return value[:limit - 1] + '…'


def summarize_params(tool_name: str, args) -> dict:
    data = _normalize_args(args)
    if tool_name == 'write_file':
        content = data.get('content')
        return {
            'path': data.get('path'),
            'content_chars': len(content) if isinstance(content, str) else None,
        }
    if tool_name == 'bash':
        return {
            'command': _clip(data.get('command'), 400),
            'timeout_sec': data.get('timeout_sec', 10),
        }
    if 'path' in data:
        return {'path': data.get('path')}
    return {
        key: _clip(value, 120)
        for key, value in list(data.items())[:4]
        if key not in ('reason', 'idempotency_key')
    }


def new_approval_id() -> str:
    return 'appr_' + uuid.uuid4().hex[:12]


def build_approval_request(
    approval_id: str,
    *,
    step: int,
    call_id: str,
    tool: str,
    args,
    reason: str = '',
    timeout_seconds: int = 300,
) -> dict:
    return {
        'approval_id': approval_id,
        'step': step,
        'call_id': call_id,
        'tool': tool,
        'params_summary': summarize_params(tool, args),
        'args_digest': args_digest(tool, args)[:16],
        'reason': reason or '',
        'timeout_seconds': int(timeout_seconds),
    }


def invoke_approver(approver, request: dict, timeout_seconds) -> tuple:
    '''在 daemon 线程里调用审批器；超时返回 (decision, source, latency_ms)。'''
    started = time.perf_counter()
    box: queue.Queue = queue.Queue(maxsize=1)

    def run_approver():
        try:
            box.put(('ok', approver(dict(request))))
        except BaseException as exc:
            box.put(('error', str(exc)))

    thread = threading.Thread(target=run_approver, name='approval-waiter', daemon=True)
    thread.start()
    try:
        kind, value = box.get(timeout=max(0.01, float(timeout_seconds)))
    except queue.Empty:
        cancel = getattr(approver, 'cancel', None)
        if callable(cancel):
            try:
                cancel(request.get('approval_id'))
            except Exception:
                pass
        return 'timeout', 'timeout', int((time.perf_counter() - started) * 1000)
    latency_ms = int((time.perf_counter() - started) * 1000)
    if kind != 'ok':
        return 'deny', 'approver_error', latency_ms
    decision = str(value or '').strip().lower()
    if decision == 'timeout':
        return 'timeout', 'timeout', latency_ms
    if decision not in APPROVAL_DECISIONS:
        return 'deny', 'invalid_decision', latency_ms
    return decision, 'user', latency_ms


class ApprovalGovernor:
    '''单次任务运行内的审批策略：ask（默认）/ auto / deny，会话 grant 仅在本次 run 有效。'''

    def __init__(self, *, mode=None, approver=None, timeout_seconds=None):
        raw_mode = mode if mode is not None else config.approval_mode()
        raw_mode = str(raw_mode or config.DEFAULT_APPROVAL_MODE).strip().lower()
        self.mode = raw_mode if raw_mode in config.APPROVAL_MODES else config.DEFAULT_APPROVAL_MODE
        self.approver = approver
        raw_timeout = timeout_seconds if timeout_seconds is not None else config.approval_timeout_seconds()
        try:
            value = int(raw_timeout)
        except (TypeError, ValueError):
            value = config.DEFAULT_APPROVAL_TIMEOUT_SECONDS
        self.timeout_seconds = max(
            config.MIN_APPROVAL_TIMEOUT_SECONDS,
            min(value, config.MAX_APPROVAL_TIMEOUT_SECONDS),
        )
        self.session_grants = set()

    def authorize(self, request: dict) -> dict:
        tool = request.get('tool')
        if self.mode == 'auto':
            return {'allowed': True, 'decision': 'auto', 'source': 'policy_auto', 'latency_ms': 0}
        if self.mode == 'deny':
            return {
                'allowed': False,
                'decision': 'deny',
                'source': 'policy_deny',
                'error_code': 'APPROVAL_DENIED',
                'message': '当前审批模式为 deny（只读）：拒绝执行工具 ' + str(tool),
                'retryable': False,
                'latency_ms': 0,
            }
        if tool in self.session_grants:
            return {'allowed': True, 'decision': 'allow_session', 'source': 'session_grant', 'latency_ms': 0}
        if self.approver is None:
            return {
                'allowed': False,
                'decision': 'deny',
                'source': 'no_approver',
                'error_code': 'APPROVAL_REQUIRED',
                'message': '工具 ' + str(tool) + ' 需要审批，但当前没有可用的交互审批通道（fail closed）',
                'retryable': False,
                'latency_ms': 0,
            }
        decision, source, latency_ms = invoke_approver(self.approver, request, self.timeout_seconds)
        if decision == 'allow_once':
            return {'allowed': True, 'decision': 'allow_once', 'source': source, 'latency_ms': latency_ms}
        if decision == 'allow_session':
            self.session_grants.add(tool)
            return {'allowed': True, 'decision': 'allow_session', 'source': source, 'latency_ms': latency_ms}
        if decision == 'timeout':
            return {
                'allowed': False,
                'decision': 'deny',
                'source': 'timeout',
                'error_code': 'APPROVAL_TIMEOUT',
                'message': '审批超时（' + str(self.timeout_seconds) + 's），已拒绝工具 ' + str(tool),
                'retryable': False,
                'latency_ms': latency_ms,
            }
        return {
            'allowed': False,
            'decision': 'deny',
            'source': source,
            'error_code': 'APPROVAL_DENIED',
            'message': '审批未通过，已拒绝工具 ' + str(tool),
            'retryable': False,
            'latency_ms': latency_ms,
        }
