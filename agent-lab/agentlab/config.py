'''配置：全部来自环境变量。'''

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .context_budget import HeuristicTokenCounter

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

DEFAULT_MODEL_CONTEXT_TOKENS = 64000
MIN_MODEL_CONTEXT_TOKENS = 1024
MAX_MODEL_CONTEXT_TOKENS = 2000000
DEFAULT_CONTEXT_TRIGGER_RATIO = 0.75
MIN_CONTEXT_TRIGGER_RATIO = 0.10
MAX_CONTEXT_TRIGGER_RATIO = 0.95
DEFAULT_RESERVED_OUTPUT_TOKENS = 4096
MIN_RESERVED_OUTPUT_TOKENS = 128
MAX_RESERVED_OUTPUT_TOKENS = 32768
DEFAULT_L2B_KEEP_RECENT_TURNS = 4
MIN_L2B_KEEP_RECENT_TURNS = 1
MAX_L2B_KEEP_RECENT_TURNS = 50
DEFAULT_SUMMARY_TIMEOUT_SECONDS = 30
MIN_SUMMARY_TIMEOUT_SECONDS = 1
MAX_SUMMARY_TIMEOUT_SECONDS = 300
DEFAULT_APPROVAL_MODE = 'ask'
APPROVAL_MODES = ('ask', 'auto', 'deny')
DEFAULT_APPROVAL_TIMEOUT_SECONDS = 300
MIN_APPROVAL_TIMEOUT_SECONDS = 1
MAX_APPROVAL_TIMEOUT_SECONDS = 3600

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
    model_context_tokens: int
    context_trigger_ratio: float
    reserved_output_tokens: int
    l2b_keep_recent_turns: int
    summary_timeout_seconds: int
    approval_mode: str
    approval_timeout_seconds: int


def workspace_dir() -> Path:
    raw = os.environ.get('WORKSPACE_DIR')
    return Path(raw).resolve() if raw else REPO_ROOT


def _env_int(name: str, default: int, minimum: int, maximum: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    return max(minimum, min(value, maximum))


def _env_float(name: str, default: float, minimum: float, maximum: float) -> float:
    try:
        value = float(os.environ.get(name, str(default)))
    except (TypeError, ValueError):
        value = default
    if value != value:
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


def model_context_tokens() -> int:
    return _env_int(
        'MODEL_CONTEXT_TOKENS',
        DEFAULT_MODEL_CONTEXT_TOKENS,
        MIN_MODEL_CONTEXT_TOKENS,
        MAX_MODEL_CONTEXT_TOKENS,
    )


def context_trigger_ratio() -> float:
    return _env_float(
        'CONTEXT_TRIGGER_RATIO',
        DEFAULT_CONTEXT_TRIGGER_RATIO,
        MIN_CONTEXT_TRIGGER_RATIO,
        MAX_CONTEXT_TRIGGER_RATIO,
    )


def reserved_output_tokens() -> int:
    value = _env_int(
        'RESERVED_OUTPUT_TOKENS',
        DEFAULT_RESERVED_OUTPUT_TOKENS,
        MIN_RESERVED_OUTPUT_TOKENS,
        MAX_RESERVED_OUTPUT_TOKENS,
    )
    return min(value, model_context_tokens() // 2)


def context_trigger_tokens() -> int:
    return max(1, int(model_context_tokens() * context_trigger_ratio()))


def l2b_keep_recent_turns() -> int:
    return _env_int(
        'L2B_KEEP_RECENT_TURNS',
        DEFAULT_L2B_KEEP_RECENT_TURNS,
        MIN_L2B_KEEP_RECENT_TURNS,
        MAX_L2B_KEEP_RECENT_TURNS,
    )


def summary_timeout_seconds() -> int:
    return _env_int(
        'SUMMARY_TIMEOUT_SECONDS',
        DEFAULT_SUMMARY_TIMEOUT_SECONDS,
        MIN_SUMMARY_TIMEOUT_SECONDS,
        MAX_SUMMARY_TIMEOUT_SECONDS,
    )


def approval_mode() -> str:
    raw = (os.environ.get('APPROVAL_MODE') or DEFAULT_APPROVAL_MODE).strip().lower()
    return raw if raw in APPROVAL_MODES else DEFAULT_APPROVAL_MODE


def approval_timeout_seconds() -> int:
    return _env_int(
        'APPROVAL_TIMEOUT_SECONDS',
        DEFAULT_APPROVAL_TIMEOUT_SECONDS,
        MIN_APPROVAL_TIMEOUT_SECONDS,
        MAX_APPROVAL_TIMEOUT_SECONDS,
    )


def approval_policy() -> dict:
    return {
        'mode': approval_mode(),
        'timeout_seconds': approval_timeout_seconds(),
        'default_decision': 'deny',
        'session_grant_scope': 'run',
    }


def context_policy() -> dict:
    return {
        'keep_recent_tool_results': keep_recent_tool_results(),
        'old_tool_result_max_chars': old_tool_result_max_chars(),
        'tool_result_budget_chars': tool_result_budget_chars(),
        'pin_last_error': True,
        'pin_last_write': True,
        'type_aware_preview': True,
        'model_context_tokens': model_context_tokens(),
        'context_trigger_ratio': context_trigger_ratio(),
        'context_trigger_tokens': context_trigger_tokens(),
        'reserved_output_tokens': reserved_output_tokens(),
        'l2b_keep_recent_turns': l2b_keep_recent_turns(),
        'summary_timeout_seconds': summary_timeout_seconds(),
        'token_counter': HeuristicTokenCounter.name,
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
        model_context_tokens=model_context_tokens(),
        context_trigger_ratio=context_trigger_ratio(),
        reserved_output_tokens=reserved_output_tokens(),
        l2b_keep_recent_turns=l2b_keep_recent_turns(),
        summary_timeout_seconds=summary_timeout_seconds(),
        approval_mode=approval_mode(),
        approval_timeout_seconds=approval_timeout_seconds(),
    )

