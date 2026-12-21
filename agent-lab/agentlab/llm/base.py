'''Model 协议：loop 只依赖这个接口。'''

from __future__ import annotations

from typing import Protocol


class Model(Protocol):
    def decide(self, messages: list, tools: list) -> dict:
        ...

