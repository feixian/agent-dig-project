# 项目架构（Architecture）

> 全项目的地图：东西在哪、彼此怎么连、按什么流程推进。先看这页。
> 关联：`docs/README.md`（文档地图）、`specs/README.md`（SDD 规则）、`specs/constitution.md`（硬约束）、`specs/001-minimal-agent/`（done）、`specs/002-context-governance/`（done）、`specs/003-context-session-summary/`（done）、`specs/004-approval-governance/`（当前阶段，in_progress：实现验证完成待验收）。

## 1. 这是什么

从零手写的 Agent 实践项目：不依赖 LangChain 等框架，用 Python 标准库实现一个最小但边界正确、过程可观测的 Agent（真实大模型 + 工具调用）。已落地最小循环、上下文治理与审批治理；后续阶段逐步补上状态恢复、评测等能力。

## 2. 仓库地图

```
dig-project/
├─ agent-system/     # 思考与契约：五层栈、工具契约、学习计划（canonical）
├─ specs/            # SDD 过程：宪章 / 进度看板 / 每阶段 spec-plan-tasks
├─ docs/             # 项目级文档（本文）
├─ agent-lab/        # 可运行代码（004：CLI + 网页对话 + agentlab 包 + artifact store + L2b 摘要 + 审批治理）
└─ README.md         # 入口
```

三层各管一件事：`agent-system` = 想清楚；`specs` = 怎么推进和验收；`agent-lab` = 做出来。

## 3. 运行时架构（004）

```
用户 ──► 浏览器（agentlab/web/index.html）
           │ GET /api/config、GET /api/approvals、POST /api/approvals/<approval_id>
           │ POST /api/chat {message, history, max_steps?}
           │ ← {answer, status, steps, max_steps, progress, events, history, summaries, model, approval_mode}
           ▼
        webapp.py（WebApprovalBroker）─┐
用户 ──► app.py（CLI 审批提示）┴──► loop.run(task, model, history, max_steps, artifact_store=None,
                                               approver=None, approval_mode=None, approval_timeout_seconds=None)
                             │ 1) emit context（system + 历史 + 5 个工具 + output_policy/context_policy/
                             │    approval_policy/tool_policies/run_id）
                             │ 2) L2a：compact_messages(state.messages)：按 12000 字符预算触发，保留最近 3 条、
                             │    钉住最近错误/写入，旧结果转类型化预览（不改原文）
                             │ 3) Token 预算：estimate_request_tokens(system + tools + 消息 + 预留输出)
                             │    未超阈值 → 直接用 L2a 副本；超阈值 → 仅对旧轮次生成/复用 L2b 摘要
                             │    L2b：校验旧段 result_id 可回读 → 摘要模型无工具调用 → 字段/identifier 校验
                             │         → summaries 表落盘 → 仅替换模型输入副本；失败/超时降级 L2a
                             │    decision = model.decide(模型输入副本, TOOLS)
                             │    └─ emit model（决策/参数+reason/content/reasoning/usage/compaction/context_budget/l2b/input_preview）
                             │ 4) tool → validate_tool_call(name, args)（TOOL_SCHEMAS 白名单 + schema；reason 必填）
                             │           → validate_tool_scope(name, args)（TOOL_POLICIES + WORKSPACE_DIR；越界 FORBIDDEN）
                             │           → 幂等原子 claim（idempotency_key + args_digest；SQLite BEGIN IMMEDIATE 短事务）
                             │               conflict → IDEMPOTENCY_CONFLICT；pending → IDEMPOTENCY_IN_PROGRESS；unknown → IDEMPOTENCY_UNCERTAIN
                             │               completed → 原结果 replay（replayed=true + original_result_id）
                             │           → 审批关卡（ApprovalGovernor：ask / auto / deny；无交互 fail closed；会话 grant）
                             │                └─ emit approval（approval_id/tool/params_summary/decision/
                             │                   decision_source/allowed/latency_ms/status）
                             │           → 预分配 result_id → 审批台账（result_id / 真实 created_at / decided_at）与 claim 落盘
                             │                （执行前落盘失败 → 零副作用 fail closed；拒绝 / 超时释放 pending）
                             │           → 单次执行（max_retries=0；read_file / write_file / list_dir / bash /
                             │             read_tool_result）
                             │           → result_id 结果落盘 → complete 幂等台账（失败转 unknown，禁止同 key 自动重试）
                             │           → 结果 JSON 回填 state.messages
                             │           → emit tool（result_id / artifact_persisted / approval / idempotency）
                             │ 5) final → 结束；或达到 max_steps → progress + emit stopped
                             ▼
                          trace.py 每步写一条 JSONL
```

## 4. 模块职责

| 模块 | 文件 | 职责 | 不负责 |
|---|---|---|---|
| CLI | `agent-lab/app.py` | 单次任务 / 交互模式、调 loop、打印结果与 trace；审批模式提示 y/a/其它（EOF / Ctrl+C 按拒绝） | 业务逻辑 |
| Web 入口 | `agent-lab/webapp.py` | 静态页、`/api/config`、`/api/approvals`（GET / POST）、`/api/chat`、`/api/health`；`WebApprovalBroker` 登记待审批并在请求线程等待决定（外层超时取消并清理 pending，决定缓存有界）；校验 `max_steps`；返回 events / progress / history / approval_mode | 循环逻辑 |
| 对话界面 | `agent-lab/agentlab/web/index.html` | 对话气泡、过程追踪时间线、可见决策链（判断/最终决策/调用理由/参数）、输入组装、策略横幅、L2a 压缩/预览、Token 预算与 L2b 状态（`summary_id`/覆盖区间/保留率/降级原因/摘要注入标记）、审批卡片与短轮询（允许一次 / 本会话始终允许 / 拒绝）、工具 result_id/落盘状态、审批事件与幂等 replay 显示、进度框与继续执行 | 模型 / 工具 / 存储 |
| 配置 | `agentlab/config.py` | 环境变量读 key / base_url / model / max_steps / workspace / L2a 字符策略 / L2b token 与摘要策略 / `APPROVAL_MODE` / `APPROVAL_TIMEOUT_SECONDS` / artifact 目录，并做边界钳制 | 存密钥 |
| 提示词 | `agentlab/prompts.py` | SYSTEM_PROMPT（必填 reason、分页读取、compacted 结果需 read_tool_result 回读、信息足够即回答） | 工具实现 |
| Token 预算 | `agentlab/context_budget.py` | 可注入 `TokenCounter` 协议、零依赖 `HeuristicTokenCounter`（heuristic-v1）、整请求 token 拆分估算与阈值判定 | 模型调用 / 存储 |
| L2b 摘要 | `agentlab/summaries.py` | 版本化摘要 prompt（l2b-summary-v1）、JSON 解析/8 字段校验、identifier 提取与保留率校验、摘要块渲染 | 模型调用编排 / SQL |
| 治理与审批 | `agentlab/governance.py` | `TOOL_POLICIES` 工具声明（access / scope / approval / timeout / 输出上限 / `max_retries`）、scope 校验、幂等键派生 / args_digest、`ApprovalGovernor`（ask / auto / deny、会话授权、无通道 fail closed）、审批超时归一/取消回调、参数摘要与审批请求构造 | 模型 / 工具执行 / UI |
| 主循环 | `agentlab/loop.py` | 上下文快照 → L2a → token 预算 → 旧段校验/L2b 摘要/缓存/降级 → 决策 → schema 校验 → scope 校验 → 幂等原子 claim（冲突 / in-progress / unknown / replay）→ 审批（拒绝/超时释放占位）→ 单次执行 → result 落盘与 complete/unknown 台账 → 回填；事件记录；预算耗尽进度与停止 | 哪家模型 / SQL 细节 |
| Artifact 存储 | `agentlab/artifacts.py` | SQLite 表 artifacts + summaries + approvals + idempotency；result_id / summary_id / approval_id 生成；保存/读取完整工具结果 JSON、摘要与原文快照、审批（含 result_id 与真实时间）与幂等记录（原子 claim / completed / unknown / 租约，旧库增量迁移）；分页回读、replay 计数与参数边界 | 模型 / 压缩策略 / Web |
| 状态 | `agentlab/state.py` | AgentState 数据结构（含 progress / summaries 元数据，可 `to_dict()`） | 持久化 |
| 消息 | `agentlab/messages.py` | system / user / assistant / tool 消息构造 | 裁剪预算 |
| 模型 | `agentlab/llm/openai_compat.py` | OpenAI 兼容 `/chat/completions` + tools；解析 content / reasoning / usage | 参数校验 |
| 工具注册 | `agentlab/tools/registry.py` | TOOLS 声明 5 个工具（含 read_tool_result，均含必填 reason；write_file / bash 可选 `idempotency_key`）+ TOOL_SCHEMAS + TOOL_FUNCS（4 个工作区工具） | 具体实现 |
| 校验 | `agentlab/tools/validate.py` | 以 TOOL_SCHEMAS 为白名单的执行前 schema 校验 | 调工具 |
| 工具实现 | `agentlab/tools/builtin.py` | read_file / write_file / list_dir / bash；输出上限与 `OUTPUT_POLICY`；write_file / bash 接受可选 `idempotency_key` | 判合法性 / scope 校验 / 审批 / artifact / 压缩 |
| trace | `agentlab/trace.py` | 每步一条 JSONL | 分析 / 评测 |

## 5. 关键接口

### 5.1 Model 协议

```
decide(messages: list[dict], tools: list[dict]) -> Decision
Decision = {'type': 'tool', 'tool_calls': [{'id': str, 'name': str, 'arguments': dict}, ...],
            'content'?: str, 'reasoning'?: str, 'usage'?: dict}
         | {'type': 'final', 'answer': str, 'content'?: str, 'reasoning'?: str, 'usage'?: dict}
```

一次返回多个工具调用时，loop 按顺序逐个校验、治理、审批、执行并回填。

### 5.2 AgentState

```
{task, messages, steps, status, answer, events, progress, summaries}
status: running | done | stopped
progress: {steps_used, max_steps, tool_call_count, tool_counts, files_read,
           files_written, last_tool, last_args, last_status, last_result_preview,
           decision_notes[{step, decision_type, text}]}
```

### 5.3 网页接口

- `GET /`：对话页面（单文件 HTML/CSS/JS，无外部依赖）
- `GET /api/config`：`{model, max_steps, min_steps, max_steps_limit, approval_mode, approval_modes, approval_timeout_seconds}`（不返回 key）
- `POST /api/chat`：请求 `{message, history, max_steps?}`（`max_steps` 1–100），响应
  `{answer, status, steps, max_steps, progress, events, history, summaries, model, approval_mode}`；错误返回对应 HTTP 状态与 `{error}`
- `GET /api/approvals`：`{pending: [...]}`；`POST /api/approvals/<approval_id>`：请求 `{decision: allow_once|allow_session|deny}`，重复提交返回首次决定并带 `idempotent_replay: true`；错误码 `INVALID_APPROVAL_ID` / `INVALID_DECISION` / `NOT_FOUND`
- `GET /api/health`：`{ok: true}`

前端把 `history` 原样回传，实现多轮对话；把 `events` 渲染为「过程追踪」时间线；审批等待期间 `/api/chat` 线程经 `WebApprovalBroker` 阻塞，前端短轮询 `/api/approvals` 展示审批卡片并 POST 决定；`status === 'stopped'` 时显示进度框与「继续执行」按钮（以普通对话附上 `history` 追加预算）。

### 5.4 工具声明与错误

```
声明：{'type': 'function', 'function': {'name', 'description', 'parameters'(JSON Schema 子集)}}
失败：{'error': 'UNKNOWN_TOOL'|'INVALID_ARGUMENT'|'FORBIDDEN'|'NOT_FOUND'|'TIMEOUT'|'TOOL_EXCEPTION'|'APPROVAL_REQUIRED'|'APPROVAL_DENIED'|'APPROVAL_TIMEOUT'|'IDEMPOTENCY_CONFLICT', 'message': str, 'retryable': bool}
```

### 5.5 Trace / 过程事件（JSONL 一行一条，同时用于网页渲染）

```
{ts, step, type: 'context'|'model'|'approval'|'tool'|'final'|'stopped', tool, args, latency_ms, status, ...}

context: {context: {model, system_prompt, history_count, history[{role, chars, preview}],
                    task, task_chars, messages_count, total_chars, tools[], tool_count, max_steps,
                    output_policy{read_file_max_lines, read_file_max_chars, list_dir_max_entries,
                                  bash_max_chars, bash_head_chars, bash_tail_chars},
                    context_policy{keep_recent_tool_results, old_tool_result_max_chars,
                                   tool_result_budget_chars, pin_last_error, pin_last_write,
                                   type_aware_preview,
                                   model_context_tokens, context_trigger_ratio, context_trigger_tokens,
                                   reserved_output_tokens, l2b_keep_recent_turns,
                                   summary_timeout_seconds, token_counter},
                    context_budget{token_counter, system_tokens, tool_schema_tokens, conversation_tokens,
                                   input_tokens, reserved_output_tokens, total_tokens},
                    approval_policy{mode, timeout_seconds, default_decision, session_grant_scope},
                    tool_policies[...], run_id}}
model:   {step, decision_type: 'tool'|'final',
          tool_calls[{id, name, reason, arguments}], content, reasoning, usage, latency_ms,
          input_messages, input_chars,
          context_budget{model_context_tokens, context_trigger_tokens, reserved_output_tokens,
                         triggered, trigger_reason, before{}, after{}, saved_tokens, still_over_threshold},
          l2b{attempted, status: not_needed|unavailable|generated|reused|degraded, trigger_reason,
              summary_id, template_version, covered_start, covered_end, kept_recent_turns,
              result_ids, degraded, degrade_reason, preservation{checked, rate, missing},
              summary_call{status, latency_ms, input_tokens_estimate, usage, model,
                           summary_block_tokens_estimate}},
          context_compaction{original_chars, effective_chars, saved_chars,
                             compacted_tool_results, keep_recent_tool_results,
                             old_tool_result_max_chars, tool_result_budget_chars,
                             tool_result_chars, triggered, trigger_reason,
                             pinned[{tool, result_id, reason}]},
          input_preview[{role, chars, compacted, preview,
                         tool?, result_id?, preview_type?, compacted_preview?, hint?,
                         summary_injected?, summary_id?, summary_range?}]}
approval:{step, type: 'approval', status, approval_id, tool, call_id, args_digest, params_summary, reason,
          decision, decision_source, allowed, latency_ms, error_code?}
tool:    {step, tool, reason, args, latency_ms, status, result_id, artifact_persisted, result,
          approval?, idempotency?}
final:   {step, answer, status}
stopped: {step, answer, progress, max_steps, status}
```

## 6. 工具集（004：5 个）

| 工具 | 参数 | 行为 | 边界 |
|---|---|---|---|
| read_file | path, start_line=1, end_line=None, reason | 读文本文件（可分段） | 仅工作区内；默认 ≤120 行 / 4096 字符；截断返回 next_start_line + hint |
| write_file | path, content, reason, idempotency_key? | 覆盖写文件（审批 + 幂等治理） | 仅工作区内；自动建父目录；默认需审批；同 key 重放不二次执行；`max_retries=0` |
| list_dir | path（默认 .）, reason | 列目录项（紧凑名称列表，目录名带 /） | 仅工作区内；最多 100 项；超出返回 truncated + hint |
| bash | command, timeout_sec=10, reason, idempotency_key? | 执行 shell 命令（审批 + 幂等治理） | cwd=工作区根；timeout ≤ 20s；stdout/stderr 各 ≤2048 字符（头 1200 + 尾 600，中间标注省略）；默认需审批；`max_retries=0` |
| read_tool_result | result_id, start=0, end=None, reason | 按 result_id 分页回读历史工具结果原文 | result_id 格式 res_+12 hex；默认 4096、单次跨度 ≤8192；未知 id NOT_FOUND；非法参数 INVALID_ARGUMENT |

公共约束：`reason` 为必填参数（缺失 → `INVALID_ARGUMENT`）；执行前必过 `validate` 与 `governance` scope 校验；路径解析后必须落在 `WORKSPACE_DIR` 内；越界返回 `FORBIDDEN`；`write_file` / `bash` 默认需审批（`ask`），带幂等键与 `max_retries=0`；`read_file` / `list_dir` / `read_tool_result` 免审批。

输出与上下文策略：
- 工具输出端硬上限见上表，截断结果带 `truncated` / `hint`（读取可续 `next_start_line`）；
- 每次工具执行结果（ok/error/rejected）写入 SQLite artifact store（默认 `agent-lab/artifacts/artifacts.db`），结果 JSON 与 tool 事件都带 `result_id`；
- 每次调模型前 `compact_messages` 统计所有 tool 消息 content 总字符：≤ `TOOL_RESULT_BUDGET_CHARS`（默认 12000）或条数 ≤ `KEEP_RECENT_TOOL_RESULTS`（默认 3）时不压缩；超过时保留最近 N 条完整、钉住最近错误/拒绝与最近 `write_file` 结果，其余替换为类型感知信封 `{"compacted":true,"tool":...,"result_id":...,"original_chars":N,"preview":{...},"hint":...}`（预览预算由 `OLD_TOOL_RESULT_MAX_CHARS` 控制）；仅当信封更短才替换；只作用于发给模型的副本，`state.messages` 与 trace 原文不变。
- L2b：`estimate_request_tokens` 估算 system + 工具 schema + 全部消息 + 预留输出，严格 `total_tokens > trigger_tokens` 才触发；仅摘要旧轮次（保留最近 `L2B_KEEP_RECENT_TURNS` 轮与当前任务）；摘要模型单次无工具调用，返回 8 字段 JSON，确定性 references 保存消息区间、`result_id`、路径/错误码/关键数字/标记；摘要记录与旧段原文快照写入 `summaries` 表；同覆盖区间缓存复用；失败/超时/非法格式/摘要不更短自动降级 L2a；只替换模型输入副本，`state.messages` 与 trace 原文不变。

## 7. 一条任务怎么走

1. 入口读任务 → 生成 `context` 事件（system + 历史 + 工具 + 预算的输入组装快照 + `approval_policy` / `tool_policies` / `run_id`）
2. loop：`compact_messages(messages)` 生成 L2a 副本 → 估算 token 预算 → 超阈值时校验旧段 artifact 并生成/复用 L2b 摘要（失败降级 L2a）→ `decision = llm.decide(model_messages, TOOLS)` → 生成 `model` 事件（决策、工具参数+reason、content、reasoning、usage、耗时、context_compaction、context_budget、l2b、input_preview）
3. `final` → 保存 answer，status=done，结束
4. `tool` → `validate(name, args)`：不合法 → rejected 结果也落盘；合法 → scope 校验 → 幂等原子 claim（conflict / in-progress / unknown / replay 短路）→ 审批（写 / 执行，产生 `approval` 事件；审批台账带 result_id 与真实 created_at/decided_at，执行前落盘失败 fail closed）→ 单次执行 → result_id 结果落盘 → complete 幂等台账（失败转 unknown，禁止同 key 重试）→ 结果 JSON 回填 → 生成 `tool` 事件（含 result_id/artifact_persisted/approval/idempotency）
5. 每步写一条 trace JSONL（含 `context / model / approval / tool / final / stopped`）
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
| MODEL_CONTEXT_TOKENS | 模型上下文窗口估算上限（1000–2000000） | `64000` |
| CONTEXT_TRIGGER_RATIO | 触发 L2b 的预算比例（0.1–0.99） | `0.75` |
| RESERVED_OUTPUT_TOKENS | 预留输出 token（0–32000） | `4096` |
| L2B_KEEP_RECENT_TURNS | 保留最近多少轮对话不摘要（1–20） | `4` |
| SUMMARY_TIMEOUT_SECONDS | 单次摘要模型调用超时秒数（1–300） | `30` |
| APPROVAL_MODE | 审批模式：`ask` 逐次确认 + 会话始终允许 / `auto` 显式自动放行并审计 / `deny` 只读拒绝写与执行 | `ask` |
| APPROVAL_TIMEOUT_SECONDS | 审批等待超时秒数（1–3600），超时按拒绝 | `300` |
| ARTIFACT_DIR | artifact SQLite 目录（库文件 artifacts.db） | `agent-lab/artifacts` |

## 9. 研发流程（SDD）

每阶段：`spec_draft → spec_approved → plan_approved → in_progress → done`。
规则见 `specs/README.md`；进度看 `specs/STATUS.md`；001 / 002 / 003 均已 done；004 审批与治理为当前阶段（`in_progress`：T1–T11 全 `[x]`，实现与验证完成；治理加固后 88 tests OK，待用户验收，见 `specs/004-approval-governance/`）；下一阶段建议从 005 状态持久化与恢复开始。

## 10. 专题设计

- 上下文与工具输出治理（主流做法、L0–L3 分层、002/003/004 决议与落地结果、005+ 候选）：`docs/design/context-management.md`
- 上下文流转与压缩机制图解（完整底稿 → 模型输入副本、L2a/L2b 对照、`result_id` 本地回读闭环）：`docs/design/context-flow.md`
- 会话状态持久化与记忆分层（005/008 边界、市场会话/记忆产品对照）：`docs/design/state-and-memory.md`
- 项目对标与差距清单（001–004 vs 市场编码 Agent，差距→阶段/backlog）：`docs/research/agent-landscape.md`
- 自主执行、隔离边界与验收节奏（四类基础能力、分支 vs 沙箱、human-on-the-loop 与阶段验收讨论）：`docs/design/autonomy-and-safety.md`

