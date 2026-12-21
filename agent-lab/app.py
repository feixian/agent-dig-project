'''CLI 入口：python agent-lab/app.py 任务  或交互模式。'''

from __future__ import annotations

import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from agentlab import config
from agentlab.llm.openai_compat import ModelError, OpenAIModel
from agentlab.loop import run


def _trace_path(cfg) -> Path:
    cfg.trace_dir.mkdir(parents=True, exist_ok=True)
    return cfg.trace_dir / ('run-' + datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.jsonl')


def _build():
    cfg = config.load_config()
    model = OpenAIModel(api_key=cfg.api_key, base_url=cfg.base_url, model=cfg.model)
    return cfg, model


def main() -> None:
    try:
        cfg, model = _build()
    except config.ConfigError as exc:
        print('配置错误：' + str(exc))
        return

    args = sys.argv[1:]
    if args:
        task = ' '.join(args)
        try:
            state = run(task, model, max_steps=cfg.max_steps, verbose=True, trace_path=_trace_path(cfg))
        except ModelError as exc:
            print('模型调用失败：' + str(exc))
            return
        print('')
        print('状态：' + state.status + '  步数：' + str(state.steps))
        print('回答：' + str(state.answer))
        return

    print('Agent Lab 交互模式：输入任务回车发送；/reset 清空历史；q 退出')
    history = []
    while True:
        try:
            line = input(chr(10) + '你> ').strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not line:
            continue
        if line.lower() in ('q', 'quit', 'exit'):
            break
        if line == '/reset':
            history = []
            print('历史已清空')
            continue
        try:
            state = run(line, model, max_steps=cfg.max_steps, verbose=True, trace_path=_trace_path(cfg), history=history)
        except ModelError as exc:
            print('模型调用失败：' + str(exc))
            continue
        print('回答：' + str(state.answer))
        history = state.messages[1:]


if __name__ == '__main__':
    main()

