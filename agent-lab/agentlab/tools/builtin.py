'''内置工具：read_file / write_file / list_dir / bash。

输出策略：所有返回给模型的结果都有上限，避免把大量原始内容直接塞进上下文。
'''

from __future__ import annotations

import subprocess
from pathlib import Path

from .. import config

MAX_READ_LINES = 120
MAX_READ_CHARS = 4096
MAX_LIST_ENTRIES = 100
MAX_BASH_OUTPUT = 2048
MAX_BASH_HEAD = 1200
MAX_BASH_TAIL = 600
MAX_BASH_TIMEOUT = 20
DEFAULT_BASH_TIMEOUT = 10

OUTPUT_POLICY = {
    'read_file_max_lines': MAX_READ_LINES,
    'read_file_max_chars': MAX_READ_CHARS,
    'list_dir_max_entries': MAX_LIST_ENTRIES,
    'bash_max_chars': MAX_BASH_OUTPUT,
    'bash_head_chars': MAX_BASH_HEAD,
    'bash_tail_chars': MAX_BASH_TAIL,
}


def _resolve(path: str):
    ws = config.workspace_dir()
    try:
        candidate = (ws / path).resolve()
    except (OSError, ValueError):
        return None
    if candidate != ws and ws not in candidate.parents:
        return None
    return candidate


def _rel(target: Path) -> str:
    ws = config.workspace_dir()
    try:
        return str(target.relative_to(ws)) or '.'
    except ValueError:
        return str(target)


def _forbidden(path) -> dict:
    return {'error': 'FORBIDDEN', 'message': '路径不在工作区内：' + str(path), 'retryable': False}


def read_file(path: str, start_line: int = 1, end_line: int | None = None, reason: str = '') -> dict:
    target = _resolve(path)
    if target is None:
        return _forbidden(path)
    if not target.exists():
        return {'error': 'NOT_FOUND', 'message': '文件不存在：' + str(path), 'retryable': False}
    if target.is_dir():
        return {'error': 'INVALID_ARGUMENT', 'message': '这是目录不是文件：' + str(path), 'retryable': False}
    raw = target.read_bytes()
    text = raw.decode('utf-8', errors='replace')
    lines = text.splitlines()
    total_lines = len(lines)
    if total_lines == 0:
        return {'path': _rel(target), 'start_line': 0, 'end_line': 0, 'total_lines': 0, 'content': '', 'truncated': False}
    try:
        start = int(start_line if start_line is not None else 1)
        end_arg = int(end_line) if end_line is not None else None
    except (TypeError, ValueError):
        return {'error': 'INVALID_ARGUMENT', 'message': 'start_line/end_line 必须是整数', 'retryable': True}
    start = max(1, start)
    if start > total_lines:
        return {'error': 'INVALID_ARGUMENT', 'message': 'start_line 超过总行数 ' + str(total_lines), 'retryable': True}
    requested_end = total_lines if end_arg is None else min(total_lines, max(start, end_arg))

    out_lines = []
    used = 0
    actual_end = start - 1
    truncated = False
    for idx in range(start, requested_end + 1):
        line = lines[idx - 1]
        piece = line + ('\n' if idx < total_lines else '')
        if len(out_lines) >= MAX_READ_LINES or (out_lines and used + len(piece) > MAX_READ_CHARS):
            truncated = True
            break
        if not out_lines and len(piece) > MAX_READ_CHARS:
            piece = piece[:MAX_READ_CHARS]
            truncated = True
        out_lines.append(piece)
        used += len(piece)
        actual_end = idx
        if used >= MAX_READ_CHARS:
            if idx < requested_end:
                truncated = True
            break
    if actual_end < requested_end:
        truncated = True
    result = {
        'path': _rel(target),
        'start_line': start,
        'end_line': actual_end,
        'total_lines': total_lines,
        'content': ''.join(out_lines),
        'truncated': truncated,
    }
    if truncated and actual_end >= start:
        result['next_start_line'] = actual_end + 1
        result['hint'] = '结果已截断（默认最多 ' + str(MAX_READ_LINES) + ' 行 / ' + str(MAX_READ_CHARS) + ' 字符）；需要更多内容请用 start_line/end_line 继续读取。'
    return result


def write_file(path: str, content: str, reason: str = '', idempotency_key: str | None = None) -> dict:
    target = _resolve(path)
    if target is None:
        return _forbidden(path)
    if target.is_dir():
        return {'error': 'INVALID_ARGUMENT', 'message': '目标是目录：' + str(path), 'retryable': False}
    target.parent.mkdir(parents=True, exist_ok=True)
    data = content.encode('utf-8')
    target.write_bytes(data)
    return {'path': _rel(target), 'bytes_written': len(data)}


def list_dir(path: str = '.', reason: str = '') -> dict:
    target = _resolve(path or '.')
    if target is None:
        return _forbidden(path)
    if not target.exists() or not target.is_dir():
        return {'error': 'NOT_FOUND', 'message': '目录不存在：' + str(path or '.'), 'retryable': False}
    entries = []
    total = 0
    truncated = False
    for child in sorted(target.iterdir(), key=lambda item: item.name):
        total += 1
        if len(entries) >= MAX_LIST_ENTRIES:
            truncated = True
            continue
        entries.append(child.name + ('/' if child.is_dir() else ''))
    result = {'path': _rel(target), 'total': total, 'entries': entries}
    if truncated:
        result['truncated'] = True
        result['hint'] = '仅列出前 ' + str(MAX_LIST_ENTRIES) + ' 项（共 ' + str(total) + ' 项），可用更具体的子目录继续查看。'
    return result


def _clip_output(text: str) -> tuple:
    text = text or ''
    if len(text) <= MAX_BASH_OUTPUT:
        return text, False
    head = text[:MAX_BASH_HEAD]
    tail = text[-MAX_BASH_TAIL:]
    omitted = len(text) - len(head) - len(tail)
    clipped = head + '\n…[省略 ' + str(omitted) + ' 字符]…\n' + tail
    return clipped, True


def bash(command: str, timeout_sec: int = DEFAULT_BASH_TIMEOUT, reason: str = '', idempotency_key: str | None = None) -> dict:
    try:
        timeout = int(timeout_sec)
    except (TypeError, ValueError):
        timeout = DEFAULT_BASH_TIMEOUT
    timeout = max(1, min(timeout, MAX_BASH_TIMEOUT))
    ws = str(config.workspace_dir())
    try:
        proc = subprocess.run(
            command,
            shell=True,
            cwd=ws,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {'error': 'TIMEOUT', 'message': '命令超过 ' + str(timeout) + 's，已终止', 'retryable': False}
    stdout, out_cut = _clip_output(proc.stdout)
    stderr, err_cut = _clip_output(proc.stderr)
    result = {'returncode': proc.returncode}
    if stdout:
        result['stdout'] = stdout
    if stderr:
        result['stderr'] = stderr
    if out_cut or err_cut:
        result['truncated'] = True
        result['hint'] = '输出过长，已保留开头 ' + str(MAX_BASH_HEAD) + ' 字符与结尾 ' + str(MAX_BASH_TAIL) + ' 字符；请用 findstr / grep 或重定向缩小范围。'
    return result

