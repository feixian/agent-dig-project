# 项目架构（Architecture）

> 全项目的地图：东西在哪、彼此怎么连、按什么流程推进。先看这页。
> 关联：`specs/README.md`（SDD 规则）、`specs/constitution.md`（硬约束）、`specs/001-minimal-agent/`（已 done）、`specs/002-context-governance/`（当前阶段，done）。

## 1. 这是什么

从零手写的 Agent 实践项目：不依赖 LangChain 等框架，用 Python 标准库实现一个最小但边界正确、过程可观测的 Agent（真实大模型 + 工具调用）。后续阶段逐步补上审批、上下文裁剪、恢复、评测等能力。

## 2. 仓库地图

```
dig-project/
├─ agent-system/     # 思考与契约：五层栈、工具契约、学习计划（canonical）
├─ specs/            # SDD 过程：宪章 / 进度看板 / 每阶段 spec-plan-tasks
├─ docs/             # 项目级文档（本文）
├─ agent-lab/        # 可运行代码（002：CLI + 网页对话 + agentlab 包 + artifact store）
└─ README.md         # 入口
```

三层各管一件事：`agent-system` = 想清楚；`specs` = 怎么推进和验收；`agent-lab` = 做出来。

## 3. 运行时架构（002）

```
用户 ──► 浏览器（agentlab/web/index.html）
           │ GET /api/config、POST /api/chat {message, history, max_steps?}
           │ ← {answer, status, steps, max_steps, progress, events, history, model}
           ▼
        webapp.py ──┐
用户 ──► app.py（CLI）┴──► loop.run(task, model, history, max_steps, artifact_store=None)
                             │ 1) emit context（system + 历史 + 5 个工具 + output_policy/context_policy）
                             │ 2) compact_messages(state.messages)：按 12000 字符预算触发；
                             │    保留最近 3 条、钉住最近错误/写入；旧结果转类型化预览（不改原文）
                             │    decision = model.decide(模型输入副本, TOOLS)
                             │    └─ emit model（决策/参数+reason/content/reasoning/usage/compaction/input_preview）
                             │ 3) tool → validate_tool_call(name, args)（TOOL_SCHEMAS 白名单 + schema；reason 必填）
                             │           ├─► tools/builtin.py：read_file / write_file / list_dir / bash（L0 输出上限）
                             │           └─► ArtifactStore.read_tool_result：按 result_id 分页回读旧结果
                             │           → 生成 result_id + save_result(SQLite) → 完整结果 JSON 回填 state.messages
                             │           → emit tool（含 result_id / artifact_persisted）
                             │ 4) final → 结束；或达到 max_steps → progress + emit stopped
                             ▼
                          trace.py 每步写一条 JSONL
```

## 4. 模块职责

| 模块 | 文件 | 职责 | 不负责 |
|---|---|---|---|
| CLI | `agent-lab/app.py` | 单次任务 / 交互模式、调 loop、打印结果与 trace | 业务逻辑 |
| Web 入口 | `agent-lab/webapp.py` | 静态页、`/api/config`、`/api/chat`、`/api/health`；校验 `max_steps`；把 events / progress / history 返回前端 | 循环逻辑 |
| 对话界面 | `agent-lab/agentlab/web/index.html` | 对话气泡、过程追踪时间线、可见决策链（判断/最终决策/调用理由/参数）、输入组装、策略横幅、压缩触发原因/预算/钉住项、类型化预览、工具 result_id/落盘状态、预算输入、进度框与继续执行 | 模型 / 工具 / 存储 |
| 配置 | `agentlab/config.py` | 环境变量读 key / base_url / model / max_steps / workspace / 4 个上下文治理配置（预算/保留/预览/artifact 目录） | 存密钥 |
| 提示词 | `agentlab/prompts.py` | SYSTEM_PROMPT（必填 reason、分页读取、compacted 结果需 read_tool_result 回读、信息足够即回答） | 工具实现 |
| 主循环 | `agentlab/loop.py` | 上下文快照 → 预算压缩 `compact_messages` → 决策 → 校验 → 执行 → artifact 落盘 → 回填；事件记录；预算耗尽进度与停止 | 哪家模型 / SQL 细节 |
| Artifact 存储 | `agentlab/artifacts.py` | SQLite 表 artifacts；result_id 生成；保存/读取完整工具结果 JSON；分页回读与参数边界 | 模型 / 压缩策略 / Web |
| 状态 | `agentlab/state.py` | AgentState 数据结构（含 progress，可 `to_dict()`） | 持久化 |
| 消息 | `agentlab/messages.py` | system / user / assistant / tool 消息构造 | 裁剪预算 |
| 模型 | `agentlab/llm/openai_compat.py` | OpenAI 兼容 `/chat/completions` + tools；解析 content / reasoning / usage | 参数校验 |
| 工具注册 | `agentlab/tools/registry.py` | TOOLS 声明 5 个工具（含 read_tool_result，均含必填 reason）+ TOOL_SCHEMAS + TOOL_FUNCS（4 个工作区工具） | 具体实现 |
| 校验 | `agentlab/tools/validate.py` | 以 TOOL_SCHEMAS 为白名单的执行前 schema 校验 | 调工具 |
| 工具实现 | `agentlab/tools/builtin.py` | read_file / write_file / list_dir / bash；输出上限与 `OUTPUT_POLICY` | 判合法性 / artifact / 压缩 |
| trace | `agentlab/trace.py` | 每步一条 JSONL | 分析 / 评测 |

## 5. 关键接口

### 5.1 Model 协议

```
decide(messages: list[dict], tools: list[dict]) -> Decision
Decision = {'type': 'tool', 'tool_calls': [{'id': str, 'name': str, 'arguments': dict}, ...],
            'content'?: str, 'reasoning'?: str, 'usage'?: dict}
         | {'type': 'final', 'answer': str, 'content'?: str, 'reasoning'?: str, 'usage'?: dict}
```

一次返回多个工具调用时，loop 按顺序逐个校验、执行并回填。

### 5.2 AgentState

```
{task, messages, steps, status, answer, events, progress}
status: running | done | stopped
progress: {steps_used, max_steps, tool_call_count, tool_counts, files_read,
           files_written, last_tool, last_args, last_status, last_result_preview,
           decision_notes[{step, decision_type, text}]}
```

### 5.3 网页接口

- `GET /`：对话页面（单文件 HTML/CSS/JS，无外部依赖）
- `GET /api/config`：`{model, max_steps, min_steps, max_steps_limit}`（不返回 key）
- `POST /api/chat`：请求 `{message, history, max_steps?}`（`max_steps` 1–100），响应
  `{answer, status, steps, max_steps, progress, events, history, model}`；错误返回对应 HTTP 状态与 `{error}`
- `GET /api/health`：`{ok: true}`

前端把 `history` 原样回传，实现多轮对话；把 `events` 渲染为「过程追踪」时间线；`status === 'stopped'` 时显示进度框与「继续执行」按钮（以普通对话附上 `history` 追加预算）。

### 5.4 工具声明与错误

```
声明：{'type': 'function', 'function': {'name', 'description', 'parameters'(JSON Schema 子集)}}
失败：{'error': 'UNKNOWN_TOOL'|'INVALID_ARGUMENT'|'FORBIDDEN'|'NOT_FOUND'|'TIMEOUT'|'TOOL_EXCEPTION', 'message': str, 'retryable': bool}
```

### 5.5 Trace / 过程事件（JSONL 一行一条，同时用于网页渲染）

```
{ts, step, type: 'context'|'model'|'tool'|'final'|'stopped', tool, args, latency_ms, status, ...}

context: {context: {model, system_prompt, history_count, history[{role, chars, preview}],
                    task, task_chars, messages_count, total_chars, tools[], tool_count, max_steps,
                    output_policy{read_file_max_lines, read_file_max_chars, list_dir_max_entries,
                                  bash_max_chars, bash_head_chars, bash_tail_chars},
                    context_policy{keep_recent_tool_results, old_tool_result_max_chars,
                                   tool_result_budget_chars, pin_last_error, pin_last_write,
                                   type_aware_preview}}}
model:   {step, decision_type: 'tool'|'final',
          tool_calls[{id, name, reason, arguments}], content, reasoning, usage, latency_ms,
          input_messages, input_chars,
          context_compaction{original_chars, effective_chars, saved_chars,
                             compacted_tool_results, keep_recent_tool_results,
                             old_tool_result_max_chars, tool_result_budget_chars,
                             tool_result_chars, triggered, trigger_reason,
                             pinned[{tool, result_id, reason}]},
          input_preview[{role, chars, compacted, preview,
                         tool?, result_id?, preview_type?, compacted_preview?, hint?}]}
tool:    {step, tool, reason, args, latency_ms, status, result_id, artifact_persisted, result}
final:   {step, answer, status}
stopped: {step, answer, progress, max_steps, status}
```

## 6. 工具集（002：5 个）

| 工具 | 参数 | 行为 | 边界 |
|---|---|---|---|
| read_file | path, start_line=1, end_line=None, reason | 读文本文件（可分段） | 仅工作区内；默认 ≤120 行 / 4096 字符；截断返回 next_start_line + hint |
| write_file | path, content, reason | 覆盖写文件 | 仅工作区内；自动建父目录 |
| list_dir | path（默认 .）, reason | 列目录项（紧凑名称列表，目录名带 /） | 仅工作区内；最多 100 项；超出返回 truncated + hint |
| bash | command, timeout_sec=10, reason | 执行 shell 命令 | cwd=工作区根；timeout ≤ 20s；stdout/stderr 各 ≤2048 字符（头 1200 + 尾 600，中间标注省略） |
| read_tool_result | result_id, start=0, end=None, reason | 按 result_id 分页回读历史工具结果原文 | result_id 格式 res_+12 hex；默认 4096、单次跨度 ≤8192；未知 id NOT_FOUND；非法参数 INVALID_ARGUMENT |

公共约束：`reason` 为必填参数（缺失 → `INVALID_ARGUMENT`）；执行前必过 `validate`；路径解析后必须落在 `WORKSPACE_DIR` 内；越界返回 `FORBIDDEN`。

输出与上下文策略：
- 工具输出端硬上限见上表，截断结果带 `truncated` / `hint`（读取可续 `next_start_line`）；
- 每次工具执行结果（ok/error/rejected）写入 SQLite artifact store（默认 `agent-lab/artifacts/artifacts.db`），结果 JSON 与 tool 事件都带 `result_id`；
- 每次调模型前 `compact_messages` 统计所有 tool 消息 content 总字符：≤ `TOOL_RESULT_BUDGET_CHARS`（默认 12000）或条数 ≤ `KEEP_RECENT_TOOL_RESULTS`（默认 3）时不压缩；超过时保留最近 N 条完整、钉住最近错误/拒绝与最近 `write_file` 结果，其余替换为类型感知信封 `{"compacted":true,"tool":...,"result_id":...,"original_chars":N,"preview":{...},"hint":...}`（预览预算由 `OLD_TOOL_RESULT_MAX_CHARS` 控制）；仅当信封更短才替换；只作用于发给模型的副本，`state.messages` 与 trace 原文不变。

## 7. 一条任务怎么走

1. 入口读任务 → 生成 `context` 事件（system + 历史 + 工具 + 预算的输入组装快照）
2. loop：`compact_messages(messages)` 按预算/保留/钉住规则生成模型输入副本 → `decision = llm.decide(model_messages, TOOLS)` → 生成 `model` 事件（决策、工具参数+reason、content、reasoning、usage、耗时、context_compaction、input_preview）
3. `final` → 保存 answer，status=done，结束
4. `tool` → `validate(name, args)`：不合法 → rejected 结果也落盘；合法 → 执行（read_tool_result 绑定 ArtifactStore）→ 生成 result_id 并写 artifact store → 结果 JSON 回填 → 生成 `tool` 事件（含 result_id/artifact_persisted）
5. 每步写一条 trace JSONL
6. steps 达到 `max_steps` 仍无 final → 汇总 `progress`、把进度汇总写入 answer 与 assistant 历史、生成 `stopped` 事件；网页端可查看进度并「继续执行」
7. 注意：1 步 = 一次模型决策，可包含多个工具调用；界面同时显示步数与工具调用次数

## 8. 配置（环境变量）

| 变量 | 说明 | 默认 |
|---|---|---|
| OPENAI_API_KEY / DEEPSEEK_API_KEY | API Key（二选一，优先 OPENAI_API_KEY） | 必填 |
| OPENAI_BASE_URL | OpenAI 兼容端点 | `http://127.0.0.1:57321/v1` |
| OPENAI_MODEL | 模型名 | `deepseek-flash` |
| MAX_STEPS | 默认步数预算（1–100） | `20` |
| WORKSPACE_DIR | 工具可访问的工作区 | 项目根 |
| KEEP_RECENT_TOOL_RESULTS | 保留最近多少条工具结果完整（0–20） | `3` |
| OLD_TOOL_RESULT_MAX_CHARS | 类型化预览的字符预算（120–2000） | `360` |
| TOOL_RESULT_BUDGET_CHARS | 触发压缩的工具结果总字符阈值（1000–200000） | `12000` |
| ARTIFACT_DIR | artifact SQLite 目录（库文件 artifacts.db） | `agent-lab/artifacts` |

## 9. 研发流程（SDD）

每阶段：`spec_draft → spec_approved → plan_approved → in_progress → done`。
规则见 `specs/README.md`；进度看 `specs/STATUS.md`；001 / 002 均已 done，当前阶段文档见 `specs/002-context-governance/`，下一阶段候选为 003。

## 10. 专题设计

- 上下文与工具输出治理（主流做法、L0–L3 分层、002 决议与落地结果、候选 003/004 任务草案）：`docs/context-management.md`

