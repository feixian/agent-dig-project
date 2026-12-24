'''最小 Agent 主循环：组装上下文 → 预算内压缩 → 模型决策 → 校验 → 执行 → artifact 落盘 → 回填 → 停。'''

from __future__ import annotations

import json
import queue
import threading
import time
import uuid
from datetime import datetime, timezone

from . import config
from .artifacts import ArtifactStore, RESULT_ID_PATTERN
from .config import DEFAULT_MAX_STEPS, MAX_STEP_BUDGET, MIN_STEP_BUDGET
from .context_budget import HeuristicTokenCounter, estimate_request_tokens, evaluate_budget
from .governance import (
    ApprovalGovernor,
    args_digest,
    build_approval_request,
    derive_idempotency_key,
    requires_approval,
    tool_declarations,
    validate_tool_scope,
)
from .messages import (
    assistant_message,
    assistant_tool_calls_message,
    system_message,
    tool_message,
    user_message,
)
from .prompts import SYSTEM_PROMPT
from .summaries import (
    SUMMARY_PROMPT_VERSION,
    SummaryValidationError,
    build_summary_messages,
    build_summary_record,
    parse_summary_content,
    render_summary_message,
)
from .state import AgentState
from .tools.builtin import OUTPUT_POLICY
from .tools.registry import TOOL_FUNCS, TOOLS
from .tools.validate import validate_tool_call
from .trace import Tracer

KEEP_RECENT_TOOL_RESULTS = config.DEFAULT_KEEP_RECENT_TOOL_RESULTS
OLD_TOOL_RESULT_MAX_CHARS = config.DEFAULT_OLD_TOOL_RESULT_MAX_CHARS
TOOL_RESULT_BUDGET_CHARS = config.DEFAULT_TOOL_RESULT_BUDGET_CHARS
CONTEXT_POLICY = {
    'keep_recent_tool_results': KEEP_RECENT_TOOL_RESULTS,
    'old_tool_result_max_chars': OLD_TOOL_RESULT_MAX_CHARS,
    'tool_result_budget_chars': TOOL_RESULT_BUDGET_CHARS,
    'pin_last_error': True,
    'pin_last_write': True,
    'type_aware_preview': True,
}


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _message_chars(message: dict) -> int:
    content = message.get('content')
    if isinstance(content, str):
        chars = len(content)
    elif content is None:
        chars = 0
    else:
        chars = len(str(content))
    if message.get('tool_calls'):
        chars += len(json.dumps(message.get('tool_calls'), ensure_ascii=False))
    return chars


def _messages_chars(messages: list) -> int:
    return sum(_message_chars(m) for m in messages)


def _content_text(content) -> str:
    if content is None:
        return ''
    if isinstance(content, str):
        return content
    return json.dumps(content, ensure_ascii=False)


def _preview_message(message: dict, limit: int = 160) -> str:
    content = _content_text(message.get('content'))
    if message.get('tool_calls'):
        names = []
        for call in message.get('tool_calls') or []:
            fn = call.get('function') or {}
            names.append(fn.get('name') or '?')
        extra = 'tool_calls: ' + ', '.join(names)
        content = (content + ' | ' + extra) if content else extra
    text = content.replace('\r', ' ').replace('\n', ' ')
    if len(text) > limit:
        text = text[:limit] + '…'
    return text


def _clip(text, limit: int) -> str:
    text = '' if text is None else str(text)
    limit = int(limit)
    if limit <= 0:
        return ''
    if len(text) <= limit:
        return text
    if limit == 1:
        return '…'
    return text[:limit - 1] + '…'


def _parse_result(raw: str):
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _tool_name_map(messages: list) -> dict:
    mapping = {}
    for message in messages:
        if message.get('role') != 'assistant':
            continue
        for call in message.get('tool_calls') or []:
            fn = call.get('function') or {}
            call_id = call.get('id')
            name = fn.get('name')
            if call_id and name:
                mapping[call_id] = name
    return mapping


def _infer_tool_name(result: dict | None, fallback: str = 'unknown') -> str:
    if not isinstance(result, dict):
        return fallback
    if 'source_result_id' in result and 'total_chars' in result and 'content' in result:
        return 'read_tool_result'
    if 'returncode' in result:
        return 'bash'
    if 'bytes_written' in result:
        return 'write_file'
    if 'entries' in result and 'total' in result:
        return 'list_dir'
    if any(key in result for key in ('start_line', 'end_line', 'total_lines')):
        return 'read_file'
    if 'path' in result and 'content' in result:
        return 'read_file'
    if 'error' in result and 'message' in result:
        return 'error'
    return fallback


def _typed_preview(tool: str, data: dict, raw: str, budget: int) -> dict:
    budget = max(60, int(budget))
    if 'error' in data:
        return {
            'error': data.get('error'),
            'message': _clip(data.get('message') or '', max(40, budget - 40)),
            'retryable': data.get('retryable'),
        }
    if tool == 'read_file':
        preview = {
            'path': data.get('path'),
            'start_line': data.get('start_line'),
            'end_line': data.get('end_line'),
            'total_lines': data.get('total_lines'),
            'truncated': bool(data.get('truncated')),
            'content_head': _clip(data.get('content') or '', max(20, budget - 80)),
        }
        if data.get('next_start_line') is not None:
            preview['next_start_line'] = data.get('next_start_line')
        return preview
    if tool == 'list_dir':
        entries = data.get('entries') or []
        entry_budget = max(20, budget - 70)
        shown = []
        used = 0
        for entry in entries:
            entry_text = str(entry)
            remaining = entry_budget - used
            if remaining <= 4:
                break
            piece = entry_text if len(entry_text) + 2 <= remaining else _clip(entry_text, remaining - 2)
            shown.append(piece)
            used += len(piece) + 2
            if used >= entry_budget:
                break
        preview = {
            'path': data.get('path'),
            'total': data.get('total'),
            'entries': shown,
            'entries_shown': len(shown),
            'entries_truncated': bool(len(shown) < len(entries) or data.get('truncated')),
        }
        if data.get('truncated') is not None:
            preview['truncated'] = bool(data.get('truncated'))
        return preview
    if tool == 'bash':
        stdout = data.get('stdout') or ''
        stderr = data.get('stderr') or ''
        stderr_cap = min(len(stderr), max(20, budget * 35 // 100)) if stderr else 0
        remaining = max(40, budget - stderr_cap)
        head_cap = max(20, remaining * 60 // 100)
        tail_cap = max(12, remaining - head_cap)
        preview = {'returncode': data.get('returncode')}
        stdout_cut = False
        if stdout:
            if len(stdout) <= head_cap:
                preview['stdout_head'] = stdout
                preview['stdout_tail'] = stdout[-tail_cap:]
            else:
                preview['stdout_head'] = _clip(stdout, head_cap)
                tail_raw = stdout[-tail_cap:]
                preview['stdout_tail'] = _clip(tail_raw, tail_cap)
                stdout_cut = len(stdout) > head_cap + tail_cap
        stderr_cut = False
        if stderr:
            preview['stderr'] = _clip(stderr, stderr_cap)
            stderr_cut = len(stderr) > stderr_cap
        preview['truncated'] = bool(data.get('truncated') or stdout_cut or stderr_cut)
        return preview
    if tool == 'write_file':
        return {
            'path': data.get('path'),
            'bytes_written': data.get('bytes_written'),
        }
    if tool == 'read_tool_result':
        preview = {
            'source_result_id': data.get('source_result_id'),
            'tool': data.get('tool'),
            'start': data.get('start'),
            'end': data.get('end'),
            'total_chars': data.get('total_chars'),
            'truncated': bool(data.get('truncated')),
            'content_head': _clip(data.get('content') or '', max(20, budget - 100)),
        }
        if data.get('next_start') is not None:
            preview['next_start'] = data.get('next_start')
        return preview
    return {
        'keys': list(data.keys())[:10],
        'text_head': _clip(raw, max(40, budget - 60)),
    }


def _build_envelope(entry: dict, old_max_chars: int, type_aware_preview: bool) -> dict:
    raw = entry['raw']
    result = entry['result']
    result_id = entry['result_id']
    if result_id:
        if type_aware_preview and isinstance(result, dict):
            preview = _typed_preview(entry['tool'], result, raw, old_max_chars)
        else:
            preview = _clip(raw, old_max_chars)
        hint = '已压缩；需要完整原文请调用 read_tool_result(result_id="' + result_id + '", start=0)'
    else:
        preview = _clip(raw, old_max_chars)
        hint = '该历史结果没有 result_id，无法用 read_tool_result 回读；如需细节请重新调用工具。'
    return {
        'compacted': True,
        'tool': entry['tool'],
        'result_id': result_id,
        'original_chars': len(raw),
        'preview': preview,
        'hint': hint,
    }


def compact_messages(
    messages,
    *,
    keep_recent=KEEP_RECENT_TOOL_RESULTS,
    old_max_chars=OLD_TOOL_RESULT_MAX_CHARS,
    tool_result_budget_chars=TOOL_RESULT_BUDGET_CHARS,
    pin_last_error=True,
    pin_last_write=True,
    type_aware_preview=True,
):
    '''按预算压缩更早的工具结果；保留最近 N 条并钉住最近错误/写入；不修改输入原文。'''
    messages = list(messages or [])
    keep = max(0, int(keep_recent))
    old_max = max(1, int(old_max_chars))
    budget = max(0, int(tool_result_budget_chars))
    names_by_call = _tool_name_map(messages)

    tool_entries = []
    for index, message in enumerate(messages):
        if message.get('role') != 'tool':
            continue
        raw = _content_text(message.get('content'))
        parsed = _parse_result(raw)
        tool_name = names_by_call.get(message.get('tool_call_id'))
        if not tool_name:
            tool_name = _infer_tool_name(parsed)
        result_id = None
        if isinstance(parsed, dict) and isinstance(parsed.get('result_id'), str):
            result_id = parsed.get('result_id')
        tool_entries.append({
            'index': index,
            'message': message,
            'raw': raw,
            'result': parsed,
            'tool': tool_name or 'unknown',
            'result_id': result_id,
        })

    tool_result_chars = sum(len(entry['raw']) for entry in tool_entries)
    if len(tool_entries) <= keep:
        triggered = False
        trigger_reason = 'too_few_results'
    elif tool_result_chars <= budget:
        triggered = False
        trigger_reason = 'below_budget'
    else:
        triggered = True
        trigger_reason = 'budget_exceeded'

    pin_targets = {}
    if pin_last_error:
        for entry in reversed(tool_entries):
            if isinstance(entry['result'], dict) and 'error' in entry['result']:
                target = pin_targets.setdefault(entry['index'], {'entry': entry, 'reasons': []})
                target['reasons'].append('recent_error')
                break
    if pin_last_write:
        for entry in reversed(tool_entries):
            if entry['tool'] == 'write_file':
                target = pin_targets.setdefault(entry['index'], {'entry': entry, 'reasons': []})
                target['reasons'].append('recent_write_file')
                break

    pinned = []
    for index in sorted(pin_targets):
        entry = pin_targets[index]['entry']
        pinned.append({
            'tool': entry['tool'],
            'result_id': entry['result_id'],
            'reason': '+'.join(pin_targets[index]['reasons']),
        })

    recent_indices = {entry['index'] for entry in tool_entries[-keep:]} if keep > 0 else set()
    protected_indices = set(recent_indices) | set(pin_targets)
    candidates = set()
    if triggered:
        candidates = {entry['index'] for entry in tool_entries if entry['index'] not in protected_indices}
    entries_by_index = {entry['index']: entry for entry in tool_entries}

    original_chars = _messages_chars(messages)
    out = []
    flags = []
    compacted_count = 0
    for index, message in enumerate(messages):
        if index in candidates:
            entry = entries_by_index[index]
            envelope = _build_envelope(entry, old_max, type_aware_preview)
            packed = json.dumps(envelope, ensure_ascii=False, separators=(',', ':'))
            if len(packed) < len(entry['raw']):
                copied = dict(message)
                copied['content'] = packed
                out.append(copied)
                flags.append(True)
                compacted_count += 1
                continue
        out.append(message)
        flags.append(False)

    effective_chars = _messages_chars(out)
    stats = {
        'original_chars': original_chars,
        'effective_chars': effective_chars,
        'saved_chars': original_chars - effective_chars,
        'compacted_tool_results': compacted_count,
        'keep_recent_tool_results': keep,
        'old_tool_result_max_chars': old_max,
        'tool_result_budget_chars': budget,
        'tool_result_chars': tool_result_chars,
        'triggered': triggered,
        'trigger_reason': trigger_reason,
        'pinned': pinned,
    }
    return out, stats, flags


class SummaryCallTimeout(RuntimeError):
    pass


def _call_with_timeout(model, messages, tools, timeout_seconds):
    try:
        timeout = float(timeout_seconds)
    except (TypeError, ValueError):
        timeout = 0.0
    if timeout <= 0:
        return model.decide(messages, tools)
    result_queue = queue.Queue(maxsize=1)

    def worker():
        try:
            result_queue.put(('ok', model.decide(messages, tools)))
        except Exception as exc:
            result_queue.put(('error', exc))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        status, value = result_queue.get(timeout=timeout)
    except queue.Empty as exc:
        raise SummaryCallTimeout('摘要模型调用超时') from exc
    if status == 'error':
        raise value
    return value


def _old_segment_boundary(messages, keep_recent_turns: int):
    if not messages:
        return None
    start_index = 1 if messages[0].get('role') == 'system' else 0
    user_indices = [
        index
        for index in range(start_index, len(messages))
        if messages[index].get('role') == 'user'
    ]
    keep = max(1, int(keep_recent_turns))
    if len(user_indices) <= keep:
        return None
    old_end = user_indices[-keep]
    if old_end <= start_index:
        return None
    return start_index, old_end


def _validate_summary_sources(artifact_store, messages, start: int, end: int):
    result_ids = []
    errors = []
    for message in list(messages or [])[start:end]:
        if not isinstance(message, dict) or message.get('role') != 'tool':
            continue
        raw = _content_text(message.get('content'))
        parsed = _parse_result(raw)
        if not isinstance(parsed, dict):
            errors.append('invalid_tool_result_json')
            continue
        result_id = parsed.get('result_id')
        if not isinstance(result_id, str) or not RESULT_ID_PATTERN.fullmatch(result_id):
            errors.append('missing_result_id')
            continue
        stored = artifact_store.get_result_text(result_id)
        if stored is None:
            errors.append('artifact_unavailable:' + result_id)
            continue
        if stored != raw:
            errors.append('artifact_mismatch:' + result_id)
            continue
        if result_id not in result_ids:
            result_ids.append(result_id)
    return result_ids, errors


def _compose_with_summary(model_messages, compacted_flags, old_end: int, summary_text: str):
    summary_message = system_message(summary_text)
    if model_messages and model_messages[0].get('role') == 'system':
        out_messages = [model_messages[0], summary_message] + list(model_messages[old_end:])
        out_flags = [False, False] + list(compacted_flags[old_end:])
        summary_index = 1
    else:
        out_messages = [summary_message] + list(model_messages[old_end:])
        out_flags = [False] + list(compacted_flags[old_end:])
        summary_index = 0
    return out_messages, out_flags, summary_index


def _base_l2b_info(policy, budget_before) -> dict:
    return {
        'attempted': False,
        'triggered': False,
        'status': 'not_needed',
        'trigger_reason': budget_before.get('trigger_reason'),
        'summary_id': None,
        'template_version': SUMMARY_PROMPT_VERSION,
        'covered_start': None,
        'covered_end': None,
        'kept_recent_turns': policy.get('l2b_keep_recent_turns'),
        'kept_recent_tool_results': policy.get('keep_recent_tool_results'),
        'result_ids': [],
        'degraded': False,
        'degrade_reason': None,
        'summary_call': None,
        'summary': None,
        'references': None,
        'preservation': None,
    }


def _budget_event(before_breakdown, after_breakdown, policy) -> dict:
    before_eval = evaluate_budget(before_breakdown, policy)
    after_eval = evaluate_budget(after_breakdown, policy)
    before_total = int(before_breakdown.get('total_tokens', 0))
    after_total = int(after_breakdown.get('total_tokens', 0))
    return {
        'token_counter': before_breakdown.get('token_counter'),
        'model_context_tokens': before_eval['model_context_tokens'],
        'context_trigger_ratio': before_eval['context_trigger_ratio'],
        'context_trigger_tokens': before_eval['context_trigger_tokens'],
        'reserved_output_tokens': before_eval['reserved_output_tokens'],
        'triggered': before_eval['triggered'],
        'trigger_reason': before_eval['trigger_reason'],
        'before': before_breakdown,
        'after': after_breakdown,
        'input_tokens_before': int(before_breakdown.get('input_tokens', 0)),
        'total_tokens_before': before_total,
        'input_tokens_after': int(after_breakdown.get('input_tokens', 0)),
        'total_tokens_after': after_total,
        'saved_tokens': max(0, before_total - after_total),
        'still_over_threshold': after_eval['triggered'],
    }


def _input_preview(messages, flags, limit: int = 120, summary_info=None) -> list:
    rows = []
    summary_index = summary_info.get('index') if isinstance(summary_info, dict) else None
    for i, message in enumerate(messages):
        compacted = bool(flags[i]) if i < len(flags) else False
        row = {
            'role': message.get('role') or '?',
            'chars': _message_chars(message),
            'compacted': compacted,
            'preview': _preview_message(message, limit),
        }
        if summary_index is not None and i == summary_index:
            row['summary_injected'] = True
            row['summary_id'] = summary_info.get('summary_id')
            row['summary_range'] = summary_info.get('range')
            row['preview_type'] = 'l2b_summary'
        if compacted:
            parsed = _parse_result(_content_text(message.get('content')))
            if isinstance(parsed, dict) and parsed.get('compacted'):
                row['tool'] = parsed.get('tool')
                row['result_id'] = parsed.get('result_id')
                row['preview_type'] = 'typed' if isinstance(parsed.get('preview'), dict) else 'legacy'
                row['compacted_preview'] = parsed.get('preview')
                row['hint'] = parsed.get('hint')
        rows.append(row)
    return rows


def _build_progress(state, tool_events, max_steps) -> dict:
    counts = {}
    files_read = []
    files_written = []
    for ev in tool_events:
        name = ev.get('tool') or '?'
        counts[name] = counts.get(name, 0) + 1
        args = ev.get('args') or {}
        if name == 'read_file' and args.get('path'):
            files_read.append(str(args['path']))
        elif name == 'write_file' and args.get('path'):
            files_written.append(str(args['path']))
    notes = []
    for ev in state.events:
        if ev.get('type') != 'model':
            continue
        text = (ev.get('content') or ev.get('reasoning') or '').strip()
        if not text:
            text = '；'.join(c.get('reason') for c in (ev.get('tool_calls') or []) if c.get('reason'))
        if text:
            notes.append({
                'step': ev.get('step'),
                'decision_type': ev.get('decision_type'),
                'text': text[:240] + ('…' if len(text) > 240 else ''),
            })
    last = tool_events[-1] if tool_events else None
    return {
        'steps_used': state.steps,
        'max_steps': max_steps,
        'tool_call_count': len(tool_events),
        'tool_counts': counts,
        'files_read': list(dict.fromkeys(files_read)),
        'files_written': list(dict.fromkeys(files_written)),
        'last_tool': last.get('tool') if last else None,
        'last_args': last.get('args') if last else None,
        'last_status': last.get('status') if last else None,
        'last_result_preview': (json.dumps(last.get('result'), ensure_ascii=False)[:300] if last else None),
        'decision_notes': notes,
    }


def _format_progress(progress: dict) -> str:
    counts = progress.get('tool_counts') or {}
    count_text = '、'.join(k + ' × ' + str(v) for k, v in counts.items()) or '无'
    lines = [
        '已达到步数预算 ' + str(progress['steps_used']) + '/' + str(progress['max_steps']) + '，任务尚未给出最终回答。',
        '',
        '已完成进度：',
        '- 工具调用：共 ' + str(progress['tool_call_count']) + ' 次（' + count_text + '）',
    ]
    if progress.get('files_read'):
        lines.append('- 已读取文件：' + '、'.join(progress['files_read'][:10]))
    if progress.get('files_written'):
        lines.append('- 已写入文件：' + '、'.join(progress['files_written'][:10]))
    if progress.get('last_tool'):
        lines.append('- 最近一次调用：' + str(progress['last_tool']) + ' '
                     + json.dumps(progress.get('last_args') or {}, ensure_ascii=False)
                     + ' → ' + str(progress.get('last_status')))
    if progress.get('last_result_preview'):
        lines.append('- 最近结果摘要：' + str(progress['last_result_preview']))
    notes = progress.get('decision_notes') or []
    if notes:
        lines.append('- 模型给出的阶段判断（最近 ' + str(min(5, len(notes))) + ' 条）：')
        for note in notes[-5:]:
            lines.append('  · 第 ' + str(note.get('step')) + ' 步：' + str(note.get('text')))
    lines.append('')
    return '\n'.join(lines)


def _prepare_model_messages(
    state,
    artifact_store,
    token_counter,
    summary_model,
    policy,
    summary_cache,
    step,
):
    model_messages, compaction, compacted_flags = compact_messages(
        state.messages,
        keep_recent=policy['keep_recent_tool_results'],
        old_max_chars=policy['old_tool_result_max_chars'],
        tool_result_budget_chars=policy['tool_result_budget_chars'],
        pin_last_error=policy['pin_last_error'],
        pin_last_write=policy['pin_last_write'],
        type_aware_preview=policy['type_aware_preview'],
    )
    before_breakdown = estimate_request_tokens(
        model_messages,
        TOOLS,
        token_counter=token_counter,
        reserved_output_tokens=policy['reserved_output_tokens'],
    )
    before_eval = evaluate_budget(before_breakdown, policy)
    l2b = _base_l2b_info(policy, before_eval)
    after_messages = model_messages
    after_flags = compacted_flags
    summary_info = None

    if before_eval['triggered']:
        boundary = _old_segment_boundary(state.messages, policy['l2b_keep_recent_turns'])
        if boundary is None:
            l2b['status'] = 'unavailable'
            l2b['trigger_reason'] = 'only_recent_turns'
        else:
            old_start, old_end = boundary
            l2b['covered_start'] = old_start
            l2b['covered_end'] = old_end
            result_ids, source_errors = _validate_summary_sources(
                artifact_store,
                state.messages,
                old_start,
                old_end,
            )
            l2b['result_ids'] = result_ids
            cache_key = (old_start, old_end)
            if source_errors:
                reason = source_errors[0]
                l2b['status'] = 'degraded'
                l2b['degraded'] = True
                l2b['degrade_reason'] = reason
                summary_cache[cache_key] = {'ok': False, 'reason': reason, 'summary_call': None}
            elif cache_key in summary_cache:
                cached = summary_cache[cache_key]
                if cached.get('ok'):
                    summary_text = render_summary_message(cached['record'], cached['summary_id'])
                    candidate_messages, candidate_flags, summary_index = _compose_with_summary(
                        model_messages,
                        compacted_flags,
                        old_end,
                        summary_text,
                    )
                    after_messages = candidate_messages
                    after_flags = candidate_flags
                    summary_info = {
                        'index': summary_index,
                        'summary_id': cached['summary_id'],
                        'range': {'start': old_start, 'end': old_end},
                    }
                    l2b['status'] = 'reused'
                    l2b['triggered'] = True
                    l2b['summary_id'] = cached['summary_id']
                    l2b['summary'] = cached['record'].get('summary')
                    l2b['references'] = cached['record'].get('references')
                    l2b['preservation'] = cached['record'].get('preservation')
                    l2b['summary_call'] = {
                        'status': 'reused_cache',
                        'latency_ms': 0,
                        'input_tokens_estimate': 0,
                        'usage': None,
                    }
                else:
                    l2b['status'] = 'degraded'
                    l2b['degraded'] = True
                    l2b['degrade_reason'] = cached.get('reason')
                    l2b['summary_call'] = cached.get('summary_call')
            else:
                l2b['attempted'] = True
                summary_messages = build_summary_messages(
                    model_messages,
                    old_start,
                    old_end,
                    result_ids,
                )
                summary_input_estimate = estimate_request_tokens(
                    summary_messages,
                    [],
                    token_counter=token_counter,
                    reserved_output_tokens=0,
                )['input_tokens']
                model_name = (
                    getattr(summary_model, 'model', None)
                    or getattr(summary_model, 'name', None)
                    or type(summary_model).__name__
                )
                summary_call = {
                    'status': 'ok',
                    'input_tokens_estimate': summary_input_estimate,
                    'latency_ms': 0,
                    'usage': None,
                    'model': model_name,
                }
                started_summary = time.perf_counter()
                stage = 'summary_model_call'
                explicit_reason = None
                try:
                    decision = _call_with_timeout(
                        summary_model,
                        summary_messages,
                        [],
                        policy['summary_timeout_seconds'],
                    )
                    if not isinstance(decision, dict):
                        raise SummaryValidationError('摘要模型返回不是对象')
                    usage = decision.get('usage')
                    if isinstance(usage, dict):
                        summary_call['usage'] = usage
                    stage = 'summary_parse'
                    if decision.get('type') == 'tool' or decision.get('tool_calls'):
                        raise SummaryValidationError('摘要模型返回了工具调用')
                    content = decision.get('content')
                    if not isinstance(content, str) or not content.strip():
                        alt_content = decision.get('answer')
                        content = alt_content if isinstance(alt_content, str) else ''
                    fields = parse_summary_content(content)
                    record = build_summary_record(
                        fields,
                        message_start=old_start,
                        message_end=old_end,
                        result_ids=result_ids,
                        original_messages=state.messages,
                    )
                    summary_id = artifact_store.new_summary_id()
                    summary_text = render_summary_message(record, summary_id)
                    candidate_messages, candidate_flags, summary_index = _compose_with_summary(
                        model_messages,
                        compacted_flags,
                        old_end,
                        summary_text,
                    )
                    candidate_breakdown = estimate_request_tokens(
                        candidate_messages,
                        TOOLS,
                        token_counter=token_counter,
                        reserved_output_tokens=policy['reserved_output_tokens'],
                    )
                    if int(candidate_breakdown['total_tokens']) >= int(before_breakdown['total_tokens']):
                        explicit_reason = 'summary_not_smaller'
                        raise SummaryValidationError('summary_not_smaller')
                    stage = 'summary_persist'
                    original_slice = state.messages[old_start:old_end]
                    artifact_store.save_summary(
                        summary_id,
                        template_version=record['template_version'],
                        message_start=old_start,
                        message_end=old_end,
                        result_ids=result_ids,
                        summary=record,
                        original_messages=original_slice,
                        token_estimate=summary_input_estimate,
                        model=model_name,
                    )
                    summary_call['latency_ms'] = int((time.perf_counter() - started_summary) * 1000)
                    summary_call['summary_block_tokens_estimate'] = estimate_request_tokens(
                        [system_message(summary_text)],
                        [],
                        token_counter=token_counter,
                        reserved_output_tokens=0,
                    )['input_tokens']
                    after_messages = candidate_messages
                    after_flags = candidate_flags
                    summary_info = {
                        'index': summary_index,
                        'summary_id': summary_id,
                        'range': {'start': old_start, 'end': old_end},
                    }
                    summary_cache[cache_key] = {
                        'ok': True,
                        'summary_id': summary_id,
                        'record': record,
                        'summary_call': summary_call,
                    }
                    state.summaries.append({
                        'summary_id': summary_id,
                        'template_version': record['template_version'],
                        'message_start': old_start,
                        'message_end': old_end,
                        'result_ids': list(result_ids),
                        'original_chars': len(json.dumps(original_slice, ensure_ascii=False)),
                        'token_estimate': summary_input_estimate,
                        'preservation_rate': record['preservation']['rate'],
                        'created_step': step,
                    })
                    l2b['status'] = 'generated'
                    l2b['triggered'] = True
                    l2b['summary_id'] = summary_id
                    l2b['summary'] = record.get('summary')
                    l2b['references'] = record.get('references')
                    l2b['preservation'] = record.get('preservation')
                    l2b['summary_call'] = summary_call
                except Exception as exc:
                    summary_call['latency_ms'] = int((time.perf_counter() - started_summary) * 1000)
                    summary_call['status'] = 'error'
                    summary_call['error'] = str(exc)
                    if isinstance(exc, SummaryCallTimeout):
                        reason = 'summary_timeout'
                    elif explicit_reason:
                        reason = explicit_reason
                    elif stage == 'summary_model_call':
                        reason = 'summary_model_error'
                    elif stage == 'summary_parse':
                        reason = 'invalid_summary_output'
                    elif stage == 'summary_persist':
                        reason = 'summary_persist_failed'
                    else:
                        reason = 'summary_generation_failed'
                    summary_call['error_type'] = reason
                    summary_cache[cache_key] = {
                        'ok': False,
                        'reason': reason,
                        'summary_call': summary_call,
                    }
                    l2b['status'] = 'degraded'
                    l2b['degraded'] = True
                    l2b['degrade_reason'] = reason
                    l2b['summary_call'] = summary_call

    after_breakdown = estimate_request_tokens(
        after_messages,
        TOOLS,
        token_counter=token_counter,
        reserved_output_tokens=policy['reserved_output_tokens'],
    )
    budget_info = _budget_event(before_breakdown, after_breakdown, policy)
    input_preview = _input_preview(after_messages, after_flags, summary_info=summary_info)
    return {
        'messages': after_messages,
        'compaction': compaction,
        'budget': budget_info,
        'l2b': l2b,
        'input_preview': input_preview,
    }


def run(
    task: str,
    model,
    *,
    max_steps: int = DEFAULT_MAX_STEPS,
    verbose: bool = False,
    trace_path=None,
    history=None,
    artifact_store=None,
    token_counter=None,
    summary_model=None,
    approver=None,
    approval_mode=None,
    approval_timeout_seconds=None,
    run_id=None,
) -> AgentState:
    try:
        max_steps = int(max_steps)
    except (TypeError, ValueError):
        max_steps = DEFAULT_MAX_STEPS
    max_steps = max(MIN_STEP_BUDGET, min(max_steps, MAX_STEP_BUDGET))
    if approval_timeout_seconds is None:
        approval_timeout_seconds = config.approval_timeout_seconds()
    try:
        approval_timeout_seconds = int(approval_timeout_seconds)
    except (TypeError, ValueError):
        approval_timeout_seconds = config.DEFAULT_APPROVAL_TIMEOUT_SECONDS
    approval_timeout_seconds = max(
        config.MIN_APPROVAL_TIMEOUT_SECONDS,
        min(approval_timeout_seconds, config.MAX_APPROVAL_TIMEOUT_SECONDS),
    )
    governor = ApprovalGovernor(
        mode=approval_mode,
        approver=approver,
        timeout_seconds=approval_timeout_seconds,
    )
    run_id = run_id or ('run_' + uuid.uuid4().hex[:12])

    token_counter = token_counter if token_counter is not None else HeuristicTokenCounter()
    summary_model = summary_model if summary_model is not None else model
    policy = config.context_policy()
    policy['token_counter'] = (
        getattr(token_counter, 'name', None)
        or type(token_counter).__name__
    )
    summary_cache = {}
    if artifact_store is None:
        artifact_store = ArtifactStore(config.artifact_db_path())
    executors = dict(TOOL_FUNCS)
    executors['read_tool_result'] = artifact_store.read_tool_result

    messages = [system_message(SYSTEM_PROMPT)]
    if history:
        messages.extend(history)
    messages.append(user_message(task))
    state = AgentState(task=task, messages=messages)
    tracer = Tracer(trace_path)

    try:
        visible_history = list(history or [])
        tools_decl = []
        for item in TOOLS:
            fn = item.get('function') or {}
            tools_decl.append({
                'name': fn.get('name'),
                'description': fn.get('description'),
                'parameters': fn.get('parameters'),
            })
        initial_breakdown = estimate_request_tokens(
            messages,
            TOOLS,
            token_counter=token_counter,
            reserved_output_tokens=policy['reserved_output_tokens'],
        )
        initial_budget = {
            'breakdown': initial_breakdown,
            **evaluate_budget(initial_breakdown, policy),
        }
        state.events.append(tracer.emit({
            'step': 0,
            'type': 'context',
            'status': 'ok',
            'context': {
                'model': getattr(model, 'model', None) or getattr(model, 'name', None),
                'system_prompt': SYSTEM_PROMPT,
                'history_count': len(visible_history),
                'history': [
                    {
                        'role': m.get('role'),
                        'chars': _message_chars(m),
                        'preview': _preview_message(m),
                    }
                    for m in visible_history
                ],
                'task': task,
                'task_chars': len(task),
                'messages_count': len(messages),
                'total_chars': _messages_chars(messages),
                'tools': tools_decl,
                'tool_count': len(tools_decl),
                'max_steps': max_steps,
                'output_policy': dict(OUTPUT_POLICY),
                'context_policy': dict(policy),
                'context_budget': initial_budget,
                'approval_policy': {
                    'mode': governor.mode,
                    'timeout_seconds': governor.timeout_seconds,
                    'default_decision': 'deny',
                    'session_grant_scope': 'run',
                },
                'tool_policies': tool_declarations(),
                'run_id': run_id,
            },
        }))

        while state.status == 'running':
            if state.steps >= max_steps:
                tool_events = [e for e in state.events if e.get('type') == 'tool']
                progress = _build_progress(state, tool_events, max_steps)
                state.status = 'stopped'
                state.progress = progress
                state.answer = _format_progress(progress)
                state.messages.append(assistant_message(state.answer))
                state.events.append(tracer.emit({
                    'step': state.steps,
                    'type': 'stopped',
                    'status': 'stopped',
                    'answer': state.answer,
                    'progress': progress,
                    'max_steps': max_steps,
                }))
                if verbose:
                    print('[stopped] ' + state.answer)
                break

            state.steps += 1
            step = state.steps
            prepared = _prepare_model_messages(
                state,
                artifact_store,
                token_counter,
                summary_model,
                policy,
                summary_cache,
                step,
            )
            model_messages = prepared['messages']
            compaction = prepared['compaction']
            context_budget = prepared['budget']
            l2b = prepared['l2b']
            input_preview = prepared['input_preview']
            input_messages = len(model_messages)
            input_chars = _messages_chars(model_messages)
            started = time.perf_counter()
            try:
                decision = model.decide(model_messages, TOOLS)
            except Exception as exc:
                state.events.append(tracer.emit({
                    'step': step,
                    'type': 'model',
                    'status': 'error',
                    'decision_type': 'error',
                    'error': str(exc),
                    'message': str(exc),
                    'latency_ms': int((time.perf_counter() - started) * 1000),
                    'input_messages': input_messages,
                    'input_chars': input_chars,
                    'context_compaction': compaction,
                    'context_budget': context_budget,
                    'l2b': l2b,
                    'input_preview': input_preview,
                }))
                raise
            decision_latency_ms = int((time.perf_counter() - started) * 1000)
            decision_type = decision.get('type') or 'unknown'
            model_content = decision.get('content') or ''
            if not isinstance(model_content, str):
                model_content = str(model_content)
            model_reasoning = decision.get('reasoning') or ''
            if not isinstance(model_reasoning, str):
                model_reasoning = str(model_reasoning)
            usage = decision.get('usage') if isinstance(decision.get('usage'), dict) else None

            if decision_type == 'final':
                answer = decision.get('answer') or ''
                state.events.append(tracer.emit({
                    'step': step,
                    'type': 'model',
                    'status': 'ok',
                    'decision_type': 'final',
                    'tool_calls': [],
                    'content': model_content or answer,
                    'reasoning': model_reasoning,
                    'usage': usage,
                    'latency_ms': decision_latency_ms,
                    'input_messages': input_messages,
                    'input_chars': input_chars,
                    'context_compaction': compaction,
                    'context_budget': context_budget,
                    'l2b': l2b,
                    'input_preview': input_preview,
                }))
                state.answer = answer
                state.status = 'done'
                state.messages.append(assistant_message(answer))
                state.events.append(tracer.emit({
                    'step': step,
                    'type': 'final',
                    'status': 'done',
                    'answer': answer,
                }))
                if verbose:
                    print('[step ' + str(step) + '] final -> ' + answer)
                break

            calls = decision.get('tool_calls') or []
            normalized = []
            for i, call in enumerate(calls):
                arguments = call.get('arguments')
                if not isinstance(arguments, dict):
                    arguments = {}
                raw_reason = arguments.get('reason')
                if raw_reason is None:
                    reason = ''
                elif isinstance(raw_reason, str):
                    reason = raw_reason.strip()
                else:
                    reason = str(raw_reason)
                normalized.append({
                    'id': call.get('id') or ('call_' + str(step) + '_' + str(i)),
                    'name': call.get('name') or '',
                    'arguments': arguments,
                    'reason': reason,
                })

            state.events.append(tracer.emit({
                'step': step,
                'type': 'model',
                'status': 'ok',
                'decision_type': 'tool' if normalized else 'final',
                'tool_calls': [
                    {'id': c['id'], 'name': c['name'], 'reason': c['reason'], 'arguments': c['arguments']}
                    for c in normalized
                ],
                'content': model_content,
                'reasoning': model_reasoning,
                'usage': usage,
                'latency_ms': decision_latency_ms,
                'input_messages': input_messages,
                'input_chars': input_chars,
                'context_compaction': compaction,
                'context_budget': context_budget,
                'l2b': l2b,
                'input_preview': input_preview,
            }))

            if not normalized:
                state.status = 'done'
                state.answer = ''
                state.events.append(tracer.emit({
                    'step': step, 'type': 'final', 'status': 'done', 'answer': '',
                }))
                if verbose:
                    print('[step ' + str(step) + '] final -> (空)')
                break

            state.messages.append(assistant_tool_calls_message(normalized, content=model_content or None))

            for call in normalized:
                name = call['name']
                args = call['arguments']
                started = time.perf_counter()
                reason = call.get('reason') or ''
                if not reason:
                    raw_reason = args.get('reason')
                    reason = raw_reason.strip() if isinstance(raw_reason, str) else ''
                approval_meta = None
                idempotency_meta = None
                idem_key = None
                claim_owner = None
                result_id = None
                executed = False
                invalid = validate_tool_call(name, args)
                if invalid is not None:
                    result = dict(invalid)
                    status = 'rejected'
                else:
                    violation = validate_tool_scope(name, args)
                    if violation is not None:
                        result = dict(violation)
                        status = 'error'
                    else:
                        governed = requires_approval(name)
                        idem_key = derive_idempotency_key(run_id, name, call['id'], args) if governed else None
                        should_execute = True
                        if idem_key:
                            claim = None
                            try:
                                claim = artifact_store.claim_idempotency(
                                    idem_key,
                                    run_id=run_id,
                                    step=step,
                                    call_id=call['id'],
                                    tool=name,
                                    args_digest=args_digest(name, args),
                                    lease_seconds=governor.timeout_seconds + 60,
                                )
                            except Exception as exc:
                                result = {
                                    'error': 'IDEMPOTENCY_STORE_ERROR',
                                    'message': '幂等台账不可用，已拒绝执行：' + str(exc),
                                    'retryable': True,
                                }
                                status = 'error'
                                idempotency_meta = {'key': idem_key, 'replayed': False, 'store_error': str(exc)}
                                should_execute = False
                            else:
                                outcome = claim.get('outcome')
                                should_execute = False
                                if outcome == 'conflict':
                                    result = {
                                        'error': 'IDEMPOTENCY_CONFLICT',
                                        'message': '幂等键已被不同参数使用：' + idem_key,
                                        'retryable': False,
                                    }
                                    status = 'error'
                                    idempotency_meta = {'key': idem_key, 'replayed': False, 'conflict': True}
                                elif outcome == 'in_progress':
                                    result = {
                                        'error': 'IDEMPOTENCY_IN_PROGRESS',
                                        'message': '同一幂等键正在处理中，禁止并发重试：' + idem_key,
                                        'retryable': True,
                                    }
                                    status = 'error'
                                    idempotency_meta = {'key': idem_key, 'replayed': False, 'in_progress': True}
                                elif outcome == 'unknown':
                                    result = {
                                        'error': 'IDEMPOTENCY_UNCERTAIN',
                                        'message': '同一幂等键的执行结果不确定，禁止重试，需要人工对账：' + idem_key,
                                        'retryable': False,
                                    }
                                    status = 'error'
                                    idempotency_meta = {
                                        'key': idem_key,
                                        'replayed': False,
                                        'uncertain': True,
                                        'reason': claim.get('reason'),
                                    }
                                elif outcome == 'replay':
                                    existing = claim['row']
                                    replay = dict(existing['result'] or {})
                                    replay.pop('result_id', None)
                                    replay['replayed'] = True
                                    replay['original_result_id'] = existing['result_id']
                                    replay['idempotency_key'] = idem_key
                                    result = replay
                                    status = existing['status'] or ('error' if 'error' in result else 'ok')
                                    idempotency_meta = {
                                        'key': idem_key,
                                        'replayed': True,
                                        'original_result_id': existing['result_id'],
                                        'replay_count': existing['replay_count'],
                                    }
                                elif outcome == 'claimed':
                                    claim_owner = claim['owner_token']
                                    result_id = artifact_store.new_result_id()
                                    should_execute = True
                                else:
                                    result = {
                                        'error': 'IDEMPOTENCY_STORE_ERROR',
                                        'message': '幂等台账返回未知状态，已拒绝执行',
                                        'retryable': False,
                                    }
                                    status = 'error'
                                    idempotency_meta = {'key': idem_key, 'replayed': False, 'store_error': 'unknown_outcome'}
                            claim = None

                        if should_execute:
                            verdict = {'allowed': True}
                            can_execute = True
                            if governed:
                                approval_id = artifact_store.new_approval_id()
                                request = build_approval_request(
                                    approval_id,
                                    step=step,
                                    call_id=call['id'],
                                    tool=name,
                                    args=args,
                                    reason=reason,
                                    timeout_seconds=governor.timeout_seconds,
                                )
                                approval_requested_at = _utc_now()
                                verdict = governor.authorize(request)
                                approval_decided_at = _utc_now()
                                approval_status = 'allowed' if verdict.get('allowed') else 'denied'
                                approval_event_payload = {
                                    'step': step,
                                    'type': 'approval',
                                    'status': approval_status,
                                    'approval_id': approval_id,
                                    'tool': name,
                                    'call_id': call['id'],
                                    'args_digest': request['args_digest'],
                                    'params_summary': request['params_summary'],
                                    'reason': reason,
                                    'decision': verdict.get('decision'),
                                    'decision_source': verdict.get('source'),
                                    'allowed': bool(verdict.get('allowed')),
                                    'latency_ms': int(verdict.get('latency_ms') or 0),
                                }
                                if verdict.get('error_code'):
                                    approval_event_payload['error_code'] = verdict['error_code']
                                approval_persist_error = None
                                try:
                                    artifact_store.save_approval(
                                        approval_id,
                                        step=step,
                                        call_id=call['id'],
                                        tool=name,
                                        args=args,
                                        decision=verdict.get('decision') or 'deny',
                                        decision_source=verdict.get('source') or 'unknown',
                                        status=approval_status,
                                        latency_ms=verdict.get('latency_ms') or 0,
                                        result_id=result_id,
                                        created_at=approval_requested_at,
                                        decided_at=approval_decided_at,
                                    )
                                except Exception as exc:
                                    approval_persist_error = str(exc)
                                    approval_event_payload['status'] = 'error'
                                    approval_event_payload['allowed'] = False
                                    approval_event_payload['error_code'] = 'APPROVAL_PERSIST_FAILED'
                                    approval_event_payload['approval_persist_error'] = approval_persist_error
                                state.events.append(tracer.emit(approval_event_payload))
                                approval_meta = {
                                    'approval_id': approval_id,
                                    'decision': verdict.get('decision'),
                                    'decision_source': verdict.get('source'),
                                    'allowed': bool(verdict.get('allowed')),
                                }
                                if approval_persist_error:
                                    can_execute = False
                                    approval_meta['allowed'] = False
                                    approval_meta['persist_error'] = approval_persist_error
                                    result = {
                                        'error': 'APPROVAL_PERSIST_FAILED',
                                        'message': '审批台账落盘失败，已拒绝执行：' + approval_persist_error,
                                        'retryable': True,
                                        'approval_id': approval_id,
                                    }
                                    status = 'error'
                                elif not verdict.get('allowed', True):
                                    can_execute = False
                                    result = {
                                        'error': verdict.get('error_code') or 'APPROVAL_DENIED',
                                        'message': verdict.get('message') or ('审批未通过，已拒绝工具 ' + str(name)),
                                        'retryable': False,
                                    }
                                    if approval_meta:
                                        result['approval_id'] = approval_meta['approval_id']
                                    status = 'rejected'
                            if can_execute:
                                executor = executors.get(name)
                                if executor is None:
                                    result = {'error': 'UNKNOWN_TOOL', 'message': '工具不在白名单：' + str(name), 'retryable': False}
                                    status = 'rejected'
                                else:
                                    try:
                                        result = executor(**args)
                                    except Exception as exc:
                                        result = {'error': 'TOOL_EXCEPTION', 'message': str(exc), 'retryable': False}
                                    if not isinstance(result, dict):
                                        result = {'value': result}
                                    status = 'error' if 'error' in result else 'ok'
                                    executed = True
                latency_ms = int((time.perf_counter() - started) * 1000)

                if not executed and claim_owner:
                    try:
                        released = artifact_store.release_idempotency(idem_key, claim_owner)
                        if idempotency_meta is None:
                            idempotency_meta = {'key': idem_key, 'replayed': False}
                        idempotency_meta['released'] = bool(released)
                    except Exception as exc:
                        if idempotency_meta is None:
                            idempotency_meta = {'key': idem_key, 'replayed': False}
                        idempotency_meta['release_error'] = str(exc)
                    claim_owner = None

                if result_id is None:
                    result_id = artifact_store.new_result_id()
                result['result_id'] = result_id
                result_json = json.dumps(result, ensure_ascii=False)
                artifact_persisted = False
                artifact_error = None
                try:
                    artifact_store.save_result(
                        result_id,
                        tool=name,
                        step=step,
                        call_id=call['id'],
                        status=status,
                        args=args,
                        content=result_json,
                    )
                    artifact_persisted = True
                except Exception as exc:
                    artifact_error = str(exc)

                if executed and idem_key:
                    if claim_owner:
                        try:
                            completed = artifact_store.complete_idempotency(
                                idem_key,
                                claim_owner,
                                status=status,
                                result_id=result_id,
                                result=result,
                            )
                            if not completed:
                                raise RuntimeError('幂等占位已失效或不属于当前执行')
                            idempotency_meta = {'key': idem_key, 'replayed': False}
                        except Exception as exc:
                            unknown_persisted = False
                            unknown_error = None
                            try:
                                unknown_persisted = artifact_store.mark_idempotency_unknown(
                                    idem_key,
                                    claim_owner,
                                    reason='result_persist_failed',
                                )
                            except Exception as mark_exc:
                                unknown_error = str(mark_exc)
                            claim_owner = None
                            result = {
                                'error': 'IDEMPOTENCY_UNCERTAIN',
                                'message': '工具已执行，但幂等结果落盘失败，状态未知，禁止重试，需要人工对账',
                                'retryable': False,
                                'executed': True,
                                'original_result_id': result_id,
                                'idempotency_key': idem_key,
                                'result_id': result_id,
                            }
                            result_json = json.dumps(result, ensure_ascii=False)
                            status = 'error'
                            idempotency_meta = {
                                'key': idem_key,
                                'replayed': False,
                                'uncertain': True,
                                'persist_error': str(exc),
                                'unknown_persisted': unknown_persisted,
                            }
                            if unknown_error:
                                idempotency_meta['unknown_error'] = unknown_error
                        else:
                            claim_owner = None

                state.messages.append(tool_message(call['id'], result_json))
                event_payload = {
                    'step': step,
                    'type': 'tool',
                    'tool': name,
                    'reason': reason,
                    'args': args,
                    'latency_ms': latency_ms,
                    'status': status,
                    'result_id': result_id,
                    'artifact_persisted': artifact_persisted,
                    'result': result,
                }
                if approval_meta:
                    event_payload['approval'] = approval_meta
                if idempotency_meta:
                    event_payload['idempotency'] = idempotency_meta
                if artifact_error:
                    event_payload['artifact_error'] = artifact_error
                event = tracer.emit(event_payload)
                state.events.append(event)
                if verbose:
                    print('[step ' + str(step) + '] tool ' + name + ' ' + json.dumps(args, ensure_ascii=False)
                          + ' -> ' + status + ' (' + str(latency_ms) + 'ms, ' + result_id + ')')
    finally:
        tracer.close()

    return state
