# SDD 进度看板

> 唯一进度来源。开工 / 收工 / 验收时更新。每个阶段同时维护 `rationale.md`（Why）、`spec.md`（What）、`plan.md / tasks.md`（How）；规则见 `specs/README.md` 与根目录 `AGENTS.md`。

| 阶段 | 名称 | 状态 | spec | plan | tasks | 备注 |
|---|---|---|---|---|---|---|
| 000 | 脏环骨架（walking skeleton） | done | — | — | — | 初版假模型骨架已被 001 取代并清理 |
| 001 | 最小可用 Agent（真实大模型 + 工具 + 过程追踪 + 输出/上下文控制） | done | done | done | done（T1–T13 全 [x]） | 用户 2026-12-21 确认收口；CLI + 网页对话 + 过程追踪 + 可调预算/继续执行 + 可见决策链 + 工具输出上限 + 旧结果压缩；26 个离线测试通过 |
| 002 | 上下文与工具结果治理（L1 完整化 + L2a 升级） | done | done | done | done（T1–T8 全 [x]） | SQLite artifact 落盘 + result_id + read_tool_result 分页回读 + 预算触发压缩 + 钉住最近错误/写入 + 类型感知预览 + 网页透明展示；38 个离线测试 + 真实模型/浏览器 E2E 通过 |
| 003 | 会话级摘要与上下文窗口预算（L2b） | done | done | done | done（T1–T9 全 [x]） | 启发式 token 预算 + L2b 结构化摘要 + summaries 落盘/原文快照/缓存复用/降级 + 网页过程追踪；55 个离线测试 + 真实模型 4 轮 E2E（摘要 `sum_e4ff05ec7b06`，保留率 100%，`saved_tokens=1020`，`read_tool_result` 回读）+ 浏览器验证 0 错误；2026-12-23 修复 Windows 反斜杠路径摘要校验误判并补 1 项回归测试 |
| 004 | 审批与治理（工具权限声明 + 审批关卡 + 幂等键） | in_progress | approved | approved | 11/11（T1–T11 全 [x]） | 实现与验证完成（2026-12-23）：独立复核后完成治理加固（SQLite 原子 claim + `unknown` 状态 + 落盘 fail closed + Web 超时归一 + 审批台账 `result_id`/迁移）；全量 88 tests OK + 既有真实模型 CLI 编码闭环 + 既有真实浏览器审批闭环 0 错误（加固前证据）；待用户验收后随阶段标 done；Q1–Q10 采用建议 |

## 001 交付物

- 代码：`agent-lab/app.py`（CLI）、`agent-lab/webapp.py`（网页服务）、`agent-lab/agentlab/`（核心包）、`agent-lab/agentlab/web/index.html`（对话界面）
- 可观测性：`loop.run` 产出 `context / model / tool / final / stopped` 事件；网页端「过程追踪」展示输入组装与策略横幅、每步模型判断与最终决策、每个工具调用的必填 reason 与参数、接口 reasoning（无则标注）、本次实际发送消息预览与压缩信息、token/耗时、工具输出（含截断/分页提示）
- 预算与继续：默认步数 20（1–100 可调，网页可按任务设置）；达到预算输出结构化进度、保留历史，可点击「继续执行」追加预算
- 输出与上下文控制：read_file ≤120 行/4096 字符可续读（next_start_line）；list_dir ≤100 项紧凑名称；bash 2048 字符头 1200 + 尾 600；`reason` 为工具必填参数；旧结果压缩在 002 中升级为预算触发与类型化预览
- 真实模型验收：CLI 读 README / 写读 note.txt；Web 多步任务；5 文件读取触发旧结果压缩；预算 1 触发 stopped + 进度汇总；继续执行完成；浏览器实测判断说明/最终决策/调用理由/策略横幅/压缩信息，控制台 0 错误
- 文档：`agent-lab/README.md`、`docs/architecture.md`、`specs/001-minimal-agent/{spec,plan,tasks}.md`

## 002 交付物

- 代码：`agent-lab/agentlab/artifacts.py`（SQLite ArtifactStore + 分页回读）、`loop.py`（预算压缩/钉住/类型预览/落盘接线）、`config.py`（4 个新 env + context_policy）、`prompts.py`（回读规则）、`tools/registry.py + validate.py`（第 5 个工具与白名单）、`web/index.html`（策略/压缩/预览/result_id 展示）、`tests/test_artifacts.py` 与更新后的循环/网页测试
- Artifact 存储：默认 `agent-lab/artifacts/artifacts.db`（`ARTIFACT_DIR` 可改）；每次工具调用（ok/error/rejected）都生成 `result_id` 并保存完整 tool 消息 JSON；`read_tool_result(result_id, start, end, reason)` 默认 4096 / 最大跨度 8192，响应含 `source_result_id` / `truncated` / `next_start`
- 压缩策略：工具结果总字符 > `TOOL_RESULT_BUDGET_CHARS`（默认 12000）且条数 > `KEEP_RECENT_TOOL_RESULTS`（默认 3）才触发；保留最近 N 条完整；钉住最近一条错误/拒绝结果与最近一条 write_file 结果；旧结果生成类型感知预览（≤`OLD_TOOL_RESULT_MAX_CHARS`=360），仅当信封更短才替换；无 result_id 旧历史降级为前缀预览
- 原文保护：`state.messages` 与 trace 始终保存完整结果；只替换发给模型的副本；`input_preview` 标注压缩与类型化预览字段
- 测试与真实验收：全量 **38 tests — OK**（`scripts\test.cmd` 实测）；全部 Python 编译通过；真实 `deepseek-flash` 5 文件长任务 7 步完成，预算 12000 下第 5 步起压缩，模型调用 `read_tool_result` 回读 `res_138b25b0aa25` 后正确回答 `NEEDLE_7Q9-ORBIT-4821`；trace `agent-lab/traces/web-20261221-140500-627522.jsonl` 与 SQLite 对账一致（脱敏摘要见 `specs/002-context-governance/evidence/e2e-summary.json`）；浏览器控制台 0 错误
- 文档：`specs/002-context-governance/{spec,plan,tasks}.md`、`docs/architecture.md`、`docs/design/context-management.md`、根 `README.md`、`agent-lab/README.md`

## 003 交付物

- 代码：`agent-lab/agentlab/context_budget.py`（可注入 `TokenCounter` + 零依赖 `HeuristicTokenCounter` + 整请求 token 拆分/阈值判定）、`summaries.py`（版本化摘要 prompt、JSON 字段校验、identifier 提取/100% 保留断言、摘要块渲染）、`artifacts.py`（summaries 表 + `sum_<12 hex>` + 原文快照）、`loop.py`（L2a → token 预算 → 旧段 artifact 前置校验 → 摘要/缓存/降级 → 仅替换模型输入副本）、`llm/openai_compat.py`（空 tools 不发 tools/tool_choice）、`config.py`（5 个新 env 与钳制）、`prompts.py`、`state.py`（`summaries` 元数据）、`webapp.py`（`/api/chat` 返回 `summaries`）、`web/index.html`（预算/L2b/摘要注入/降级展示）
- 配置：`MODEL_CONTEXT_TOKENS` 默认 64000（1000–2000000）、`CONTEXT_TRIGGER_RATIO` 默认 0.75（0.1–0.99）、`RESERVED_OUTPUT_TOKENS` 默认 4096（0–32000）、`L2B_KEEP_RECENT_TURNS` 默认 4（1–20）、`SUMMARY_TIMEOUT_SECONDS` 默认 30（1–300）；002 原有 6 个字符策略字段保留
- 预算与触发：估算 system + tool schema + 全部消息 + 预留输出；`total_tokens > trigger_tokens` 才触发 L2b；仅摘要旧轮次（保留最近 N 轮与当前任务）；原文不二次摘要；L2a 继续作为廉价前哨与降级路径
- 摘要与恢复：8 字段结构化摘要（goal/constraints/confirmed_facts/files/decisions/todos/open_questions/recent_errors）；确定性 references 记录消息区间、`result_id` 列表、路径/错误码/关键数字/关键标记；identifier 保留率自动校验；`summaries` 表保存摘要 JSON、原文快照、token 估算与模型名；失败/超时/非法格式/摘要不更短均降级 L2a 并记录原因
- 可观测性：`context_policy` / `context_budget` / `l2b` / `input_preview.summary_injected` 全覆盖；网页显示触发线、输出预留、摘要前后 token、覆盖区间、`summary_id`、保留项、摘要调用统计、保留率与降级原因
- 测试与真实验收：`scripts\test.cmd` → **Ran 55 tests in 8.457s — OK**（002 原 38 项 + 003 新增 17 项）；`py_compile` 与内联 JS 语法通过；真实 `deepseek-flash` 4 轮 E2E：第 3 轮触发 L2b（覆盖消息 `[1, 8)`，预算 10185 → 9165，`saved_tokens=1020`，identifier 13/13 保留），第 4 轮 `read_tool_result` 两次 `ok` 回读确认第 55 行 `NEEDLE_7Q9-ORBIT-4821` 与第 56 行 `status=NOT_FOUND critical_number=4821`，缓存复用（`reused_cache`）生效；脱敏证据见 `specs/003-context-session-summary/evidence/e2e-summary.json`；浏览器实测 3 轮，控制台 0 错误；2026-12-23 补 Windows 反斜杠路径摘要校验回归修复与 1 项回归测试（全量 80 tests — OK，详见 `specs/003-context-session-summary/tasks.md`）
- 文档：`specs/003-context-session-summary/{rationale,spec,plan,tasks}.md`、`docs/architecture.md`、`docs/design/context-management.md`、`docs/design/context-flow.md`（机制图解导读）、根 `README.md`、`agent-lab/README.md`

## 004 交付物

- 代码：`agent-lab/agentlab/governance.py`（TOOL_POLICIES / scope / 幂等键 / ApprovalGovernor / 超时归一与 cancel、摘要参数）、`config.py`（APPROVAL_MODE / APPROVAL_TIMEOUT_SECONDS）、`artifacts.py`（approvals / idempotency 表与读写、原子 claim 状态机、旧库迁移、`result_id` 追溯）、`loop.py`（schema → scope → 原子幂等 claim → 审批 → 单次执行 → 台账，fail closed / unknown 处理）、`tools/registry.py` + `builtin.py`（可选 idempotency_key）、`webapp.py`（WebApprovalBroker + /api/approvals + 超时取消清理）、`web/index.html`（审批卡片 / 策略横幅 / 过程追踪）、`app.py`（CLI 审批提示）
- 权限与审批：5 个工具统一治理声明（access / scope / approval / timeout / 输出上限 / max_retries）；默认 `ask`，write_file / bash 逐次审批并支持同任务内 `allow_session`；显式 `auto` / `deny`；无 approver fail closed；审批超时默认 300s（1–3600）按拒绝处理；文件路径在审批前执行工作区 scope 校验，bash 固定工作区 cwd
- 幂等与审计：write / exec 可选显式幂等键或按 run_id + tool + call_id 派生；SQLite `BEGIN IMMEDIATE` 原子 claim（pending → completed；租约过期或执行后结果落盘失败 → unknown）；同 key 同参数完成重放首次结果（不二次执行、不二次审批），并发 pending 返回 `IDEMPOTENCY_IN_PROGRESS`，unknown 返回 `IDEMPOTENCY_UNCERTAIN`（retryable=false，不自动重跑），不同参数返回 `IDEMPOTENCY_CONFLICT`；拒绝/超时释放占位可重新审批。审批台账按 `result_id` 关联工具结果，记录真实 `created_at / decided_at`；审批/幂等占位执行前落盘失败 fail closed（零副作用），执行后结果落盘失败转 unknown 禁止重试；approvals / idempotency 台账与 trace 事件可对账
- 测试与真实验收：初始验收 79 tests、补 003 Windows 路径回归后 80 tests；2026-12-23 独立复核后完成治理加固并补 8 项并发/故障注入/迁移/Web 超时回归，全量 `scripts\test.cmd` → **Ran 88 tests in 15.454s — OK**（001–003 原 56 项无回退；`test_governance.py` 32 项）；5 个改动 Python 文件内存编译通过、既有内联 JS 语法检查通过；真实 `deepseek-flash` CLI `ask` 编码闭环完成 list_dir → write calc.py/test_calc.py → bash 跑 unittest（Ran 2 tests / OK）；真实浏览器页面完成审批卡片 → 点击本会话始终允许 → 3 步完成，工作区 `web_e2e.txt` 实读 `WEB_OK`、SQLite 台账对账一致、控制台 0 错误（真实模型 / 浏览器 E2E 为加固前证据，本轮未重跑）；脱敏摘要见 `specs/004-approval-governance/evidence/e2e-summary.json`
- 文档：`specs/004-approval-governance/{rationale,spec,plan,tasks}.md`、`agent-lab/README.md`、`docs/architecture.md`、`docs/design/context-management.md`、根 `README.md`、本看板

## 宪章条款落地台账

> 宪章定义硬约束；本表登记每条约束的落地状态、证据、目标阶段与豁免边界。状态：done / partial / deferred。

| 条款 | 要求摘要 | 状态 | 证据 / 现状 | 目标阶段与口径 |
|---|---|---|---|---|
| 1 | 边界校验：模型输出进执行层前 schema 校验 | done | `agent-lab/agentlab/tools/validate.py` + `TOOL_SCHEMAS`；`test_invalid_argument_rejected` / `test_unknown_tool_rejected` | 001/002 |
| 2 | 默认只读；写操作显式声明；不可逆操作默认审批 | done | `governance.py` TOOL_POLICIES + ApprovalGovernor（默认 ask；auto/deny 显式）；`loop.py` 审批关卡；CLI/Web 同意/拒绝/会话授权；`test_governance.py`；004 实现与验证完成（待用户验收同步） | 004；默认无通道 fail closed；显式 auto 仅本机受信开关，非无人值守默认安全 |
| 3 | 写必幂等：写操作带 idempotency key，重试不产生第二次副作用 | done | `governance.py` 派生 / 显式键 + args_digest；`artifacts.py` SQLite 原子 claim（pending/completed/unknown + 租约）、条件完成、旧库迁移；`loop.py` replay / IDEMPOTENCY_CONFLICT / IDEMPOTENCY_STORE_ERROR / APPROVAL_PERSIST_FAILED / IDEMPOTENCY_UNCERTAIN；`test_governance.py` 含并发同 key 单次执行、落盘故障注入、bash 追加一次验证 | 004；同 key 同参数不二次执行，不同参数冲突拒绝；拒绝/超时不占终态；执行前落盘失败零副作用，执行后落盘失败 unknown 禁止重试；跨进程自动对账留 005 |
| 4 | 处处有界：每个工具有 timeout、输出上限、重试上限 | done | `TOOL_POLICIES` 含 timeout_seconds / max_output_* / max_retries=0；loop 不自动重试 write/exec；bash 1–20s、read/list 输出上限、max_steps 1–100 保持 | 001/002/004 |
| 5 | 错误类型化：稳定 error_code + retryable + message，不泄漏 stack trace | done | 工具错误统一返回 `error/message/retryable`；`agent-lab/agentlab/tools/builtin.py`、`artifacts.py` | 001/002 |
| 6 | 最小权限：工具声明 scope，执行层校验，不依赖 prompt | done | `governance.py` TOOL_POLICIES.scope + validate_tool_scope（先于审批/幂等）；文件工具限制在工作区，bash cwd 固定工作区；`test_governance.py` 覆盖越界拒绝且在审批前拦截 | 004 已落执行层 scope；OS 级沙箱 / 网络隔离仍未做，生产 / 远程 / 多用户 / 无人值守仍需后续安全增强 |
| 7 | 可审计：每步有 trace | done | `agent-lab/agentlab/trace.py`；每次运行输出 `agent-lab/traces/web-*.jsonl` / `run-*.jsonl`；003 摘要事件含 `summary_id` 与覆盖区间 | 001/002/003 |
| 8 | 观察裁剪：返回给模型的内容受预算约束 | done | 002：类型化预览 + 预算触发压缩 + `read_tool_result`；003：整请求 token 预算 + L2b 结构化摘要 + 原文/指针回读；55 tests + 真实 E2E（002/003 各自的 `evidence/e2e-summary.json`） | 002/003 |
| 9 | 停止条件显式：必须有步数/预算硬上限 | done | `max_steps` 1–100；到达后 `stopped` + 进度汇总 + 可继续；`test_max_steps_stops_with_progress` | 001/002 |
| 10 | 状态可序列化：state 能 dump / load，为恢复留缝 | partial | `AgentState.to_dict()` 已实现；无 load / 会话持久化；网页 history 仅在浏览器内存 | 005 状态持久化与恢复 |

## 下一步

- [x] 001 验收并标 done（用户 2026-12-21 确认）
- [x] 002 按默认方案实现、测试验证并标 done（2026-12-21）
- [x] 002 收尾补强：Git 基线 + `.gitignore`、宪章条款台账、`scripts/test.cmd`、运行产物说明与脱敏证据、候选清单对齐（2026-12-21）
- [x] 003：L2b 会话级摘要 + token/窗口预算（已实现并完成离线/真实模型/浏览器验收，2026-12-22；见 `specs/003-context-session-summary/`）
- [ ] 004：审批与治理（in_progress：T1–T11 全 [x]，实现与验证完成；2026-12-23 独立复核后完成治理加固，全量 88 tests OK；待用户验收后随阶段标 done；宪章 2/3/6/4 已落地，OS 沙箱 / 无人值守策略仍为后续边界）
- [ ] 005：状态持久化与恢复（`state` dump/load、会话存储、刷新恢复；与 003 协同）
- [ ] 006：SSE 流式推送过程事件
- [ ] 007：artifact/trace 归档与保留策略（归档/压缩，不自动删除）
- [ ] 候选：L2c subagent / L3 跨会话长期记忆与检索（有真实需求再立项）

## 设计输入（非正式 spec）

- `docs/design/context-management.md`：上下文与工具输出治理分析（协议层/运行层区别、L0–L3 主流做法、001–004 完成度与落地结果、005–008 任务草案；候选编号与状态以本看板为准）
- `docs/design/context-flow.md`：上下文流转与压缩机制图解导读（完整底稿 `state.messages` vs 临时 `model_messages`、L2a/L2b 对照与触发条件、`result_id` 与 `read_tool_result` 本地回读闭环、网页过程追踪字段对照、常见误解与边界）
- `docs/design/state-and-memory.md`：会话状态持久化（005）与 L3 长期记忆（008）的边界、三层记忆模型与市场会话/记忆产品对照（非正式；Context/State/Memory 的 canonical 定义在 `agent-system/00-foundations/glossary.md`）
- `docs/research/agent-landscape.md`：001–004 与市场编码 Agent / Agent 框架的对标、优势与差距清单（差距映射到 005–008、后续安全增强或未排期 backlog；候选编号与排期以本看板为准）
- `docs/design/autonomy-and-safety.md`：审批/策略/沙箱/审计四类基础能力、分支 vs 沙箱、个人项目 human-on-the-loop 无人值守与阶段验收节奏讨论（非正式；不改变当前阶段与候选编号）
