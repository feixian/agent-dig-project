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

    def new_result_id(self) -> str:
        return 'res_' + uuid.uuid4().hex[:12]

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
