'''配置：全部来自环境变量。'''

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_BASE_URL = 'http://127.0.0.1:57321/v1'
DEFAULT_MODEL = 'deepseek-flash'
DEFAULT_MAX_STEPS = 20
MIN_STEP_BUDGET = 1
MAX_STEP_BUDGET = 100

DEFAULT_KEEP_RECENT_TOOL_RESULTS = 3
DEFAULT_OLD_TOOL_RESULT_MAX_CHARS = 360
DEFAULT_TOOL_RESULT_BUDGET_CHARS = 12000
MIN_KEEP_RECENT_TOOL_RESULTS = 0
MAX_KEEP_RECENT_TOOL_RESULTS = 20
MIN_OLD_TOOL_RESULT_MAX_CHARS = 120
MAX_OLD_TOOL_RESULT_MAX_CHARS = 2000
MIN_TOOL_RESULT_BUDGET_CHARS = 1000
MAX_TOOL_RESULT_BUDGET_CHARS = 200000

REPO_ROOT = Path(__file__).resolve().parents[2]


class ConfigError(RuntimeError):
    pass


@dataclass
class Config:
    api_key: str
    base_url: str
    model: str
    max_steps: int
    workspace_dir: Path
    trace_dir: Path
    keep_recent_tool_results: int
    old_tool_result_max_chars: int
    tool_result_budget_chars: int
    artifact_dir: Path
    artifact_db_path: Path


def workspace_dir() -> Path:
    raw = os.environ.get('WORKSPACE_DIR')
    return Path(raw).resolve() if raw else REPO_ROOT


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def keep_recent_tool_results() -> int:
    return _env_int(
        'KEEP_RECENT_TOOL_RESULTS',
        DEFAULT_KEEP_RECENT_TOOL_RESULTS,
        MIN_KEEP_RECENT_TOOL_RESULTS,
        MAX_KEEP_RECENT_TOOL_RESULTS,
    )


def old_tool_result_max_chars() -> int:
    return _env_int(
        'OLD_TOOL_RESULT_MAX_CHARS',
        DEFAULT_OLD_TOOL_RESULT_MAX_CHARS,
        MIN_OLD_TOOL_RESULT_MAX_CHARS,
        MAX_OLD_TOOL_RESULT_MAX_CHARS,
    )


def tool_result_budget_chars() -> int:
    return _env_int(
        'TOOL_RESULT_BUDGET_CHARS',
        DEFAULT_TOOL_RESULT_BUDGET_CHARS,
        MIN_TOOL_RESULT_BUDGET_CHARS,
        MAX_TOOL_RESULT_BUDGET_CHARS,
    )


def artifact_dir() -> Path:
    raw = os.environ.get('ARTIFACT_DIR')
    return Path(raw).resolve() if raw else REPO_ROOT / 'agent-lab' / 'artifacts'


def artifact_db_path() -> Path:
    return artifact_dir() / 'artifacts.db'


def context_policy() -> dict:
    return {
        'keep_recent_tool_results': keep_recent_tool_results(),
        'old_tool_result_max_chars': old_tool_result_max_chars(),
        'tool_result_budget_chars': tool_result_budget_chars(),
        'pin_last_error': True,
        'pin_last_write': True,
        'type_aware_preview': True,
    }


def load_config() -> Config:
    api_key = os.environ.get('OPENAI_API_KEY') or os.environ.get('DEEPSEEK_API_KEY') or ''
    if not api_key:
        raise ConfigError('缺少 API key：请设置 OPENAI_API_KEY 或 DEEPSEEK_API_KEY 环境变量。')
    base_url = (os.environ.get('OPENAI_BASE_URL') or DEFAULT_BASE_URL).rstrip('/')
    model = os.environ.get('OPENAI_MODEL') or DEFAULT_MODEL
    try:
        max_steps = int(os.environ.get('MAX_STEPS', str(DEFAULT_MAX_STEPS)))
    except ValueError:
        max_steps = DEFAULT_MAX_STEPS
    max_steps = max(MIN_STEP_BUDGET, min(max_steps, MAX_STEP_BUDGET))
    return Config(
        api_key=api_key,
        base_url=base_url,
        model=model,
        max_steps=max_steps,
        workspace_dir=workspace_dir(),
        trace_dir=REPO_ROOT / 'agent-lab' / 'traces',
        keep_recent_tool_results=keep_recent_tool_results(),
        old_tool_result_max_chars=old_tool_result_max_chars(),
        tool_result_budget_chars=tool_result_budget_chars(),
        artifact_dir=artifact_dir(),
        artifact_db_path=artifact_db_path(),
    )

