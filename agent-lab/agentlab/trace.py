'''结构化 trace：每步一条 JSONL。'''

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


class Tracer:
    def __init__(self, path=None) -> None:
        self.path = Path(path) if path else None
        self.file = None
        if self.path is not None:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.file = self.path.open('w', encoding='utf-8')

    def emit(self, event: dict) -> dict:
        record = {'ts': _now()}
        record.update(event)
        record.setdefault('tool', None)
        record.setdefault('args', None)
        record.setdefault('latency_ms', 0)
        record.setdefault('status', 'ok')
        if self.file is not None:
            self.file.write(json.dumps(record, ensure_ascii=False) + chr(10))
            self.file.flush()
        return record

    def close(self) -> None:
        if self.file is not None:
            self.file.close()
            self.file = None

