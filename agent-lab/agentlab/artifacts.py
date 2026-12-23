'''工具结果 artifact 存储：完整原文落盘到 SQLite，支持按 result_id 分页回读。'''

from __future__ import annotations

import json
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

RESULT_ID_PATTERN = re.compile(r'^res_[0-9a-f]{12}$')
SUMMARY_ID_PATTERN = re.compile(r'^sum_[0-9a-f]{12}$')
APPROVAL_ID_PATTERN = re.compile(r'^appr_[0-9a-f]{12}$')
IDEMPOTENCY_KEY_PATTERN = re.compile(r'^idem_[0-9a-f]{24}$')
DEFAULT_READ_CHARS = 4096
MAX_READ_SPAN = 8192


def _error(code: str, message: str) -> dict:
    return {'error': code, 'message': message, 'retryable': False}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ArtifactStore:
    def __init__(self, db_path: Path):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute('PRAGMA busy_timeout = 10000')
        return conn

    @contextmanager
    def _connection(self):
        conn = self._connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._connection() as conn:
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS artifacts (
                  result_id TEXT PRIMARY KEY,
                  created_at TEXT NOT NULL,
                  step INTEGER,
                  tool TEXT,
                  call_id TEXT,
                  status TEXT,
                  args_json TEXT,
                  content TEXT NOT NULL,
                  original_chars INTEGER NOT NULL
                )
                '''
            )
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS approvals (
                  approval_id TEXT PRIMARY KEY,
                  created_at TEXT NOT NULL,
                  decided_at TEXT,
                  step INTEGER,
                  call_id TEXT,
                  tool TEXT,
                  args_json TEXT NOT NULL,
                  decision TEXT,
                  decision_source TEXT,
                  status TEXT,
                  latency_ms INTEGER
                )
                '''
            )
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS idempotency (
                  key TEXT PRIMARY KEY,
                  created_at TEXT NOT NULL,
                  run_id TEXT,
                  step INTEGER,
                  call_id TEXT,
                  tool TEXT,
                  args_digest TEXT NOT NULL,
                  status TEXT,
                  result_id TEXT,
                  result_json TEXT NOT NULL,
                  replay_count INTEGER NOT NULL DEFAULT 0
                )
                '''
            )
            conn.execute(
                '''
                CREATE TABLE IF NOT EXISTS summaries (
                  summary_id TEXT PRIMARY KEY,
                  created_at TEXT NOT NULL,
                  template_version TEXT NOT NULL,
                  message_start INTEGER NOT NULL,
                  message_end INTEGER NOT NULL,
                  result_ids_json TEXT NOT NULL,
                  summary_json TEXT NOT NULL,
                  original_messages_json TEXT NOT NULL,
                  original_chars INTEGER NOT NULL,
                  token_estimate INTEGER,
                  model TEXT
                )
                '''
            )

    def new_result_id(self) -> str:
        return 'res_' + uuid.uuid4().hex[:12]

    def new_summary_id(self) -> str:
        return 'sum_' + uuid.uuid4().hex[:12]

    def new_approval_id(self) -> str:
        return 'appr_' + uuid.uuid4().hex[:12]

    def save_result(self, result_id: str, *, tool: str, step, call_id, status: str, args, content: str) -> None:
        if not isinstance(result_id, str) or not RESULT_ID_PATTERN.fullmatch(result_id):
            raise ValueError('result_id 格式不合法')
        if not isinstance(content, str):
            raise TypeError('content 必须是字符串')
        args_json = json.dumps(args if args is not None else {}, ensure_ascii=False)
        with self._connection() as conn:
            conn.execute(
                '''
                INSERT OR REPLACE INTO artifacts
                  (result_id, created_at, step, tool, call_id, status, args_json, content, original_chars)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (result_id, _now(), step, tool, call_id, status, args_json, content, len(content)),
            )

    def get_result_text(self, result_id: str) -> str | None:
        if not isinstance(result_id, str) or not RESULT_ID_PATTERN.fullmatch(result_id):
            return None
        with self._connection() as conn:
            row = conn.execute(
                'SELECT content FROM artifacts WHERE result_id = ?',
                (result_id,),
            ).fetchone()
        return row['content'] if row is not None else None

    def save_summary(
        self,
        summary_id: str,
        *,
        template_version: str,
        message_start: int,
        message_end: int,
        result_ids,
        summary,
        original_messages,
        token_estimate=None,
        model=None,
    ) -> None:
        if not isinstance(summary_id, str) or not SUMMARY_ID_PATTERN.fullmatch(summary_id):
            raise ValueError('summary_id 格式不合法')
        if not isinstance(template_version, str) or not template_version.strip():
            raise ValueError('template_version 不能为空')
        if (
            isinstance(message_start, bool)
            or isinstance(message_end, bool)
            or not isinstance(message_start, int)
            or not isinstance(message_end, int)
            or message_start < 0
            or message_end < message_start
        ):
            raise ValueError('摘要覆盖区间不合法')
        if not isinstance(result_ids, list) or not all(
            isinstance(item, str) and RESULT_ID_PATTERN.fullmatch(item)
            for item in result_ids
        ):
            raise ValueError('result_ids 必须是合法 result_id 数组')
        if not isinstance(summary, dict):
            raise TypeError('summary 必须是字典')
        if not isinstance(original_messages, list):
            raise TypeError('original_messages 必须是数组')
        if token_estimate is not None:
            if isinstance(token_estimate, bool) or not isinstance(token_estimate, (int, float)):
                raise TypeError('token_estimate 必须是数值')
            token_estimate = int(token_estimate)
        result_ids_json = json.dumps(result_ids, ensure_ascii=False)
        summary_json = json.dumps(summary, ensure_ascii=False)
        original_messages_json = json.dumps(original_messages, ensure_ascii=False)
        with self._connection() as conn:
            conn.execute(
                '''
                INSERT OR REPLACE INTO summaries
                  (summary_id, created_at, template_version, message_start, message_end,
                   result_ids_json, summary_json, original_messages_json, original_chars,
                   token_estimate, model)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (
                    summary_id,
                    _now(),
                    template_version,
                    message_start,
                    message_end,
                    result_ids_json,
                    summary_json,
                    original_messages_json,
                    len(original_messages_json),
                    token_estimate,
                    None if model is None else str(model),
                ),
            )

    def get_summary(self, summary_id: str) -> dict | None:
        if not isinstance(summary_id, str) or not SUMMARY_ID_PATTERN.fullmatch(summary_id):
            return None
        with self._connection() as conn:
            row = conn.execute(
                'SELECT * FROM summaries WHERE summary_id = ?',
                (summary_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            'summary_id': row['summary_id'],
            'created_at': row['created_at'],
            'template_version': row['template_version'],
            'message_start': row['message_start'],
            'message_end': row['message_end'],
            'result_ids': json.loads(row['result_ids_json']),
            'summary': json.loads(row['summary_json']),
            'original_messages': json.loads(row['original_messages_json']),
            'original_chars': row['original_chars'],
            'token_estimate': row['token_estimate'],
            'model': row['model'],
        }

    def read_tool_result(self, result_id: str, start: int = 0, end: int | None = None, reason: str = '') -> dict:
        if not isinstance(result_id, str) or not RESULT_ID_PATTERN.fullmatch(result_id):
            return _error('INVALID_ARGUMENT', 'result_id 格式不合法，应为 res_ + 12 位小写十六进制')
        if not isinstance(reason, str) or not reason.strip():
            return _error('INVALID_ARGUMENT', '缺少参数或参数为空：reason')
        if not isinstance(start, int) or isinstance(start, bool) or start < 0:
            return _error('INVALID_ARGUMENT', 'start 必须是 >= 0 的整数')
        if end is not None:
            if not isinstance(end, int) or isinstance(end, bool) or end < 1:
                return _error('INVALID_ARGUMENT', 'end 必须是 >= 1 的整数')
            if end <= start:
                return _error('INVALID_ARGUMENT', 'end 必须大于 start')
            if end - start > MAX_READ_SPAN:
                return _error('INVALID_ARGUMENT', '单次读取跨度不能超过 ' + str(MAX_READ_SPAN) + ' 字符')
            requested_end = end
        else:
            requested_end = start + DEFAULT_READ_CHARS

        with self._connection() as conn:
            row = conn.execute(
                'SELECT tool, step, status, content FROM artifacts WHERE result_id = ?',
                (result_id,),
            ).fetchone()
        if row is None:
            return _error('NOT_FOUND', '找不到该 result_id 对应的工具结果：' + result_id)

        text = row['content']
        total_chars = len(text)
        actual_start = min(start, total_chars)
        actual_end = min(requested_end, total_chars)
        piece = text[actual_start:actual_end]
        truncated = actual_end < total_chars
        result = {
            'source_result_id': result_id,
            'tool': row['tool'],
            'step': row['step'],
            'status': row['status'],
            'start': actual_start,
            'end': actual_end,
            'total_chars': total_chars,
            'content': piece,
            'truncated': truncated,
        }
        if truncated:
            result['next_start'] = actual_end
        return result

    def save_approval(
        self,
        approval_id: str,
        *,
        step,
        call_id,
        tool: str,
        args,
        decision: str,
        decision_source: str,
        status: str,
        latency_ms: int = 0,
    ) -> None:
        if not isinstance(approval_id, str) or not APPROVAL_ID_PATTERN.fullmatch(approval_id):
            raise ValueError('approval_id 格式不合法')
        now = _now()
        args_json = json.dumps(args if args is not None else {}, ensure_ascii=False)
        try:
            latency = int(latency_ms or 0)
        except (TypeError, ValueError):
            latency = 0
        with self._connection() as conn:
            conn.execute(
                '''
                INSERT OR REPLACE INTO approvals
                  (approval_id, created_at, decided_at, step, call_id, tool, args_json,
                   decision, decision_source, status, latency_ms)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''',
                (approval_id, now, now, step, call_id, tool, args_json,
                 decision, decision_source, status, latency),
            )

    def get_approval(self, approval_id: str) -> dict | None:
        if not isinstance(approval_id, str) or not APPROVAL_ID_PATTERN.fullmatch(approval_id):
            return None
        with self._connection() as conn:
            row = conn.execute(
                'SELECT * FROM approvals WHERE approval_id = ?',
                (approval_id,),
            ).fetchone()
        if row is None:
            return None
        return {
            'approval_id': row['approval_id'],
            'created_at': row['created_at'],
            'decided_at': row['decided_at'],
            'step': row['step'],
            'call_id': row['call_id'],
            'tool': row['tool'],
            'args': json.loads(row['args_json']),
            'decision': row['decision'],
            'decision_source': row['decision_source'],
            'status': row['status'],
            'latency_ms': row['latency_ms'],
        }

    def get_idempotency(self, key: str) -> dict | None:
        if not isinstance(key, str) or not IDEMPOTENCY_KEY_PATTERN.fullmatch(key):
            return None
        with self._connection() as conn:
            row = conn.execute(
                'SELECT * FROM idempotency WHERE key = ?',
                (key,),
            ).fetchone()
        if row is None:
            return None
        return {
            'key': row['key'],
            'created_at': row['created_at'],
            'run_id': row['run_id'],
            'step': row['step'],
            'call_id': row['call_id'],
            'tool': row['tool'],
            'args_digest': row['args_digest'],
            'status': row['status'],
            'result_id': row['result_id'],
            'result': json.loads(row['result_json']),
            'replay_count': row['replay_count'],
        }

    def save_idempotency(
        self,
        key: str,
        *,
        run_id,
        step,
        call_id,
        tool: str,
        args_digest: str,
        status: str,
        result_id: str,
        result: dict,
    ) -> None:
        if not isinstance(key, str) or not IDEMPOTENCY_KEY_PATTERN.fullmatch(key):
            raise ValueError('idempotency key 格式不合法')
        if not isinstance(args_digest, str) or not args_digest:
            raise ValueError('args_digest 不能为空')
        if not isinstance(result, dict):
            raise TypeError('result 必须是字典')
        result_json = json.dumps(result, ensure_ascii=False)
        with self._connection() as conn:
            conn.execute(
                '''
                INSERT OR IGNORE INTO idempotency
                  (key, created_at, run_id, step, call_id, tool, args_digest,
                   status, result_id, result_json, replay_count)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0)
                ''',
                (key, _now(), run_id, step, call_id, tool, args_digest,
                 status, result_id, result_json),
            )

    def record_idempotency_replay(self, key: str) -> int:
        if not isinstance(key, str) or not IDEMPOTENCY_KEY_PATTERN.fullmatch(key):
            return 0
        with self._connection() as conn:
            conn.execute(
                'UPDATE idempotency SET replay_count = replay_count + 1 WHERE key = ?',
                (key,),
            )
            row = conn.execute(
                'SELECT replay_count FROM idempotency WHERE key = ?',
                (key,),
            ).fetchone()
        return int(row['replay_count']) if row is not None else 0
