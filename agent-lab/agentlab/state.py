'''AgentState：一次任务运行的全部状态。'''

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class AgentState:
    task: str
    messages: list = field(default_factory=list)
    steps: int = 0
    status: str = 'running'
    answer: str | None = None
    events: list = field(default_factory=list)
    progress: dict | None = None
    summaries: list = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            'task': self.task,
            'messages': self.messages,
            'steps': self.steps,
            'status': self.status,
            'answer': self.answer,
            'events': self.events,
            'progress': self.progress,
            'summaries': self.summaries,
        }

