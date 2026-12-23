# 001 · 最小可用 Agent · Plan（技术方案）

状态：done（已按此实施，含过程追踪、决策可见性、输出筛选与上下文压缩；2026-12-21 验收收口）
依赖：spec.md 已 approved

## 1. 方案总览

    app.py（CLI） ──┐
    webapp.py（Web）┴──► loop.run(task, model, history, max_steps)
      1) emit context 事件（输入组装快照）
      state.messages = [system] + history + [user]
      loop（每次迭代 = 1 步模型决策）:
        compact_messages(state.messages) → 只压缩更早的工具结果（保留最近 3 条），记录 context_compaction
        emit model 事件（决策类型 / tool_calls(含 reason) / content / reasoning / usage / latency / context_compaction / input_preview）
        final → answer，结束
        tool  → validate(name, args) → 执行 / 拒绝 → 回填 messages → emit tool 事件
        达到 max_steps → 生成 progress，答案写进度汇总，emit stopped 事件
      每步写一条 JSONL trace

## 2. 文件清单

    agent-lab/
    ├─ app.py                      # CLI 入口（单次任务 + 交互）
    ├─ webapp.py                   # 网页服务：GET /、/api/config、/api/chat、/api/health
    ├─ agentlab/
    │  ├─ __init__.py
    │  ├─ config.py                # env: API key / BASE_URL / MODEL / MAX_STEPS (默认 20，1–100) / WORKSPACE_DIR
    │  ├─ prompts.py               # SYSTEM_PROMPT（判断说明 + 必填 reason + 分页读取 + 信息足够即回答）
    │  ├─ state.py                 # AgentState（含 progress）
    │  ├─ messages.py              # 消息构造（assistant tool_calls 可带说明文字）
    │  ├─ loop.py                  # run(task)：context/model/tool/final/stopped 事件 + 进度汇总 + compact_messages
    │  ├─ trace.py                 # JSONL 写入
    │  ├─ llm/
    │  │  ├─ __init__.py
    │  │  ├─ base.py               # Model 协议：decide(messages, tools) -> Decision
    │  │  └─ openai_compat.py      # 真实模型；解析 content / reasoning_content / usage
    │  ├─ tools/
    │  │  ├─ __init__.py
    │  │  ├─ registry.py           # TOOLS 声明（含必填 reason）+ TOOL_FUNCS 白名单
    │  │  ├─ validate.py           # schema 校验
    │  │  └─ builtin.py            # read_file / write_file / list_dir / bash（输出上限 + OUTPUT_POLICY）
    │  └─ web/index.html           # 对话界面：可见决策链 + 输入/压缩预览 + 工具卡片 + 预算/继续
    └─ tests/
       ├─ test_loop.py             # 循环 / 校验 / 工具 / trace / 过程事件 / 预算进度
       ├─ test_webapp.py           # 网页接口 / 过程事件 / 预算 / 继续执行 / 校验
       └─ test_openai_compat.py    # 响应解析（content / reasoning / usage / final）

旧 `skeleton.py` / `openai_model.py` 的逻辑搬进新包后已删除。

## 3. 工具清单与边界（4 个）

| 工具 | 参数 | 行为 | 边界 |
|---|---|---|---|
| read_file | path, start_line=1, end_line=None, reason | 读文本文件（可分段） | 仅工作区内；默认 ≤120 行 / 4096 字符，截断返回 next_start_line + hint |
| write_file | path, content, reason | 覆盖写文件 | 仅工作区内；自动建父目录；返回写入字节数 |
| list_dir | path（默认 .）, reason | 列目录项（紧凑名称列表，目录名带 /） | 仅工作区内；最多 100 项，超出返回 truncated + hint |
| bash | command, timeout_sec（默认 10）, reason | 执行 shell 命令 | cwd=工作区根；timeout ≤ 20s；stdout/stderr 各 ≤2048 字符（头 1200 + 尾 600，中间标注省略） |

- 路径限制：解析后必须落在 WORKSPACE_DIR 之内，否则 `FORBIDDEN`。
- bash 超时 → `TIMEOUT`；非零退出 → 返回 returncode + stderr，让模型判断。
- 所有工具参数新增必填 `reason`（调用目的），用于过程追踪；缺失会被 validate 以 `INVALID_ARGUMENT` 拒绝并回填给模型。
- 输出策略常量来自 `tools/builtin.py:OUTPUT_POLICY`，随 context 事件返回；旧结果压缩策略来自 `loop.py:CONTEXT_POLICY`（保留最近 3 条工具结果完整，更早压缩为 360 字符预览，且仅在更省字符时压缩）。
- 本阶段不做审批：bash / write_file 是危险能力，只靠「工作区限制 + timeout + 输出上限」兜底，不用于生产。

## 4. 接口与数据结构
- Decision：`{'type':'tool','tool_calls':[...],'content','reasoning','usage'}` 或 `{'type':'final','answer','content','reasoning','usage'}`
- AgentState：`task / messages / steps / status / answer / events / progress`
- 事件类型：
  - `context`：model / system_prompt / history 摘要（role、chars、preview）/ task / messages_count / total_chars / tools（完整声明）/ tool_count / max_steps / output_policy / context_policy
  - `model`：step / decision_type(tool|final) / tool_calls[{id,name,reason,arguments}] / content / reasoning / usage / latency_ms / input_messages / input_chars / context_compaction{original_chars,effective_chars,saved_chars,compacted_tool_results,keep_recent_tool_results,old_tool_result_max_chars} / input_preview[{role,chars,compacted,preview}]
  - `tool`：step / tool / reason / args / latency_ms / status / result
  - `final`：step / answer / status
  - `stopped`：step / answer / progress / max_steps
- progress：`steps_used / max_steps / tool_call_count / tool_counts / files_read / files_written / last_tool / last_args / last_status / last_result_preview / decision_notes`
- Web API：
  - `GET /` → 单文件 HTML 页面
  - `GET /api/config` → `{model, max_steps, min_steps, max_steps_limit}`（不返回 key）
  - `POST /api/chat` 请求 `{message, history, max_steps?}` → `{answer, status, steps, max_steps, progress, events, history, model}`
  - `GET /api/health` → `{ok: true}`

## 5. 关键流程
1. 入口读任务 → 生成 context 事件（输入组装快照）
2. 调 `compact_messages(state.messages)` 生成发给模型的副本（保留最近 3 条工具结果完整，更早压缩为 360 字符预览；原文不改），再调 `llm.decide(model_messages, TOOLS)`，记录 model 事件（含耗时、token、内容说明、reasoning、context_compaction、input_preview）
3. 若 `final` → 结束
4. 若 `tool` → 逐个 `validate(name, args)`：不合法回 error 给模型；合法执行 → 结果 JSON 回填 → 记录 tool 事件
5. 每步写一条 trace JSONL
6. 达到 MAX_STEPS → 汇总进度、写入 answer 与 assistant 历史、记录 stopped 事件（不直接丢弃）
7. 网页端把 events 渲染为时间线：输入组装 + 策略横幅 → 每步模型决策（判断说明 / 最终决策 / 调用理由与参数 / reasoning 或未返回标注 / 实际发送消息预览与压缩信息）→ 工具卡片 → 进度/回答；预算耗尽时显示「继续执行」，以普通对话回传 history 追加预算继续

## 6. 依赖与配置
- Python 3.11；仅标准库（urllib / json / re / subprocess / pathlib / http.server），不引第三方
- 环境变量：

  | 变量 | 说明 | 默认 |
  |---|---|---|
  | OPENAI_API_KEY / DEEPSEEK_API_KEY | key（优先 OPENAI_API_KEY） | 必填 |
  | OPENAI_BASE_URL | OpenAI 兼容端点 | `http://127.0.0.1:57321/v1` |
  | OPENAI_MODEL | 模型名 | `deepseek-flash` |
  | MAX_STEPS | 默认步数预算（1–100） | 20 |
  | WORKSPACE_DIR | 工具工作区 | 项目根 |

- trace 目录：`agent-lab/traces/`（运行时生成，可不入库）
- Web 默认只监听 `127.0.0.1:8000`（`--host` / `--port` 可改）

## 7. 风险与取舍
- 一次返回多个 tool_calls：按顺序逐个处理（同一 step 内）；界面同时显示「步数」与「工具调用次数」，便于观察是否浪费
- 无审批（本阶段）：靠工作区限制 + timeout + 输出上限兜底
- 上下文控制本阶段做两级：工具输出端硬上限 + 循环内旧工具结果预览压缩（保留最近 3 条完整）；跨轮摘要与精确 token 预算留到下一阶段。压缩只作用于发给模型的副本，历史原文保留，压缩前后字符数在过程追踪中展示
- 网页请求为一次性返回（非流式）：先显示「运行中…」，返回后渲染完整过程追踪与回答；事件结构可直接改为 SSE
- 模型接口不保证返回 reasoning 字段：有则展示；无则明确标注，并展示模型显式返回的判断说明、必填 reason 与结构化决策，不伪造隐藏思维链

## 8. 留给下一阶段的缝
- trace JSONL → 下一阶段 eval / 回归
- state / progress 可序列化 → 下一阶段 checkpoint / 恢复
- events 结构 → 下一阶段 SSE 流式推送 / 审计
- 工具输出策略 / 循环内旧结果压缩 → 下一阶段跨轮摘要压缩与精确 token 预算
- 工具声明预留 side_effect / approval 字段 → 下一阶段治理
- Model 协议不变 → 换模型 / 多模型
- 上下文与工具输出治理的完整分析、001 现状、风险与候选 002/003/004 任务草案 → `docs/design/context-management.md`（设计输入，非正式 spec）

