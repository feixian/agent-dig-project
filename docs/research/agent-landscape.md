# 项目对标与差距清单（001–004 vs 市场编码 Agent）

> 状态：design-note / 评估输入（非正式，不替代 `specs/STATUS.md` 与阶段 spec）
> 日期：2026-12-23
> 关联：`docs/design/context-management.md`、`docs/design/state-and-memory.md`、`docs/architecture.md`、`specs/STATUS.md`
> 定位：以 001–004 的实际落地结果为准，对照主流编码 Agent / Agent 框架的公开机制，梳理优势、差距，并把差距映射到现有 005–008 或列为未排期 backlog。
> 口径说明：市场机制来自公开资料与常见实现模式的归纳，阈值/字段/产品形态随版本变化；本项目现状以代码、测试与 `specs/*/tasks.md` 证据为准；候选编号与排期以 `specs/STATUS.md` 为准。

## 1. 总评

- 上下文治理（L1 artifact 落盘回读、L2a 类型化预览、L2b 结构化摘要）在方向和机制上基本对齐 Claude Code / Codex CLI / OpenCode 这一档的主流做法；其中可观察性、identifier 保留率断言、摘要降级路径比多数个人项目和闭源 CLI 更扎实。
- 产品完整度仍是早期 MVP：工具面窄、无权限沙箱、无会话持久化、无 subagent、无 repo 索引、无流式/MCP/系统评测；离日常主力编码 Agent 有明确差距。
- 定位取决于目标：学上下文治理（001–004 已覆盖主路径）/ 日常自用编码（补工具面与持久化）/ 无人值守或上线（先验收 004，再补 OS 沙箱与策略体系）。

## 2. 001–004 已落地基线

| 能力 | 现状 | 证据 |
|---|---|---|
| 主循环与停止条件 | 手写 loop；`max_steps` 1–100；预算耗尽输出进度并可继续 | `agent-lab/agentlab/loop.py`、001/002 tasks |
| 工具集 | 5 个：`read_file` / `write_file` / `list_dir` / `bash` / `read_tool_result` | `agent-lab/agentlab/tools/registry.py` |
| L0 源头限量 | read_file 120 行/4096 字符可续读；list_dir 100 项；bash 头尾截断 | `agent-lab/agentlab/tools/builtin.py` |
| L1 完整化 | 每次工具调用落 SQLite artifact，带 `result_id`；`read_tool_result` 分页回读 | `agent-lab/agentlab/artifacts.py` |
| L2a 清理与预览 | 预算触发 + 保留最近 3 条 + 钉住最近错误/写入 + 类型感知预览 | `agent-lab/agentlab/loop.py` |
| L2b 会话摘要 | token 预算、8 字段结构化摘要、identifier 保留率 100% 断言、失败降级、缓存复用 | `agent-lab/agentlab/context_budget.py`、`summaries.py` |
| 过程可观测 | trace JSONL、网页过程追踪、实际发送消息预览、决策理由、压缩统计 | `agent-lab/agentlab/trace.py`、`web/index.html` |
| 审批与治理（004） | `TOOL_POLICIES` + scope 校验 + `ApprovalGovernor`（默认 `ask` / 会话授权 / 显式 `auto` / `deny`）+ 审批与幂等台账 + CLI/Web 审批 | `agent-lab/agentlab/governance.py`、`loop.py`、`artifacts.py`、`tests/test_governance.py` |
| 测试与证据 | 88 个离线测试（001–003 原 56 项无回退 + 004 治理与加固回归 32 项，含并发/落盘失败/迁移/Web 超时 8 项）；既有真实模型 CLI 编码闭环与真实浏览器审批闭环留档（治理加固后未重跑真实 E2E） | `scripts/test.cmd`、`specs/004-approval-governance/evidence/e2e-summary.json`、`specs/003-context-session-summary/tasks.md` |

## 3. 与市场对照

| 维度 | 市场主流做法（代表） | 本项目现状 | 评价 |
|---|---|---|---|
| 增量编辑 | `apply_patch` / diff / str_replace 类编辑工具 | 仅整文件 `write_file`，无 patch/diff 工具 | 明显落后（backlog） |
| 搜索与文件发现 | grep / glob / 代码搜索工具 | 仅 `list_dir` + `read_file`，无内容搜索 | 落后（backlog） |
| 工具结果限量与落盘 | Claude Code Read 分页；Codex CLI 截断 + 全量落盘/提示；Anthropic context editing | L0 + artifact SQLite + `result_id` + 分页回读 | 对齐，审计性更好 |
| L2a 旧结果清理 | 保留最近 N 条，清理更早 `tool_result` | 预算触发 + 类型化预览 + 钉住最近错误/写入 | 对齐，钉住策略是加分项 |
| L2b 会话摘要 | Claude Code `/compact`、Codex compaction、OpenCode summary | 8 字段摘要 + identifier 保留率断言 + 原文快照 + 降级 + 缓存 | 对齐，可验证性/降级更强 |
| Token 计数与预算 | 真实 tokenizer / API usage；覆盖 system+tools+输出预留；关注 prompt caching 前缀稳定 | 启发式 `heuristic-v1`；覆盖 system/tools/消息/预留；未做 prompt caching 感知 | 方向对，精度与缓存友好度落后（backlog） |
| 权限/沙箱/审批 | Claude Code permission modes + hooks；Codex CLI OS 级沙箱（如 Seatbelt/Landlock）；写操作审批 | 004 已实现待验收：TOOL_POLICIES + ApprovalGovernor（默认 ask、会话授权、显式 auto/deny）+ 原子幂等 claim / unknown / 落盘 fail closed + 审批台账追溯；`bash` 仍无 OS 沙箱 | 执行层审批、幂等与审计已对齐；OS 沙箱仍是上线差距（后续增强） |
| 会话持久化 | LangGraph checkpointer；Agents SDK Sessions；Claude Code/Codex resume | trace/artifacts/summaries 已落盘；会话 state 在内存，刷新丢 history | 落后（005；边界见 `docs/design/state-and-memory.md`） |
| Subagent / 上下文隔离 | Claude Code Task、Codex 多 agent、OpenCode task | 未做（L2c 候选） | 落后（backlog） |
| 代码库上下文选择 | Cursor 代码索引；Aider repo map | 模型靠 `list_dir`/`read_file` 自己挑 | 落后（backlog） |
| 长期记忆 | ChatGPT Memory、Claude memory tool、Mem0/Zep/Letta；编码 Agent 多用 AGENTS.md/CLAUDE.md + repo map | `AGENTS.md` 已有；L3 候选 008 未立项 | 编码场景符合主流（按需，不急于做） |
| 可观测性 | trace/span、成本延迟仪表；闭源 CLI 通常不展示完整 prompt 组装 | trace JSONL + 过程追踪 + input_preview + 决策理由 + 压缩前后统计 | 相对领先（透明度） |
| 流式与交互扩展 | SSE/streaming 输出、hooks、斜杠命令、MCP 工具 | 无（006 候选；hooks/MCP backlog） | 落后 |
| 系统评测 | SWE-bench 类基准、回归评测集、轨迹评测 | 88 个离线测试 + 既有真实模型/浏览器 E2E 证据，无系统 eval 集 | 中等偏弱（backlog） |
| 多模型/协议 | OpenAI、Anthropic、本地模型、MCP | 单一 OpenAI 兼容协议；Model 协议可替换缝已有 | 基础可用 |

## 4. 做得扎实的点

- **原文可追溯**：`state.messages` / trace / artifact 始终保留完整原文，只改发给模型的临时副本；摘要必须带 `summary_id`、消息区间与 `result_id` 指针，精确内容走 `read_tool_result` 回读。
- **摘要正确性门槛**：摘要不是「非空就注入」，而是结构化字段校验 + identifier 保留率 100% 断言 + 摘要必须更短 + 失败降级 L2a。
- **过程透明**：网页能看到实际发送的消息预览、压缩标记、决策理由、工具调用 reason、token/耗时；排查「模型为何答错」时不用猜。
- **预算与停止显式**：步数硬上限、token 预算、到达后 `stopped` + 进度汇总 + 可继续。
- **工程纪律**：SDD 分阶段、rationale 落盘、逐条 tasks 带验收证据、离线可测（stub Model）、真实模型 E2E。

## 5. 差距清单（按影响排序）

| # | 差距 | 市场参照 | 对应落点 |
|---|---|---|---|
| 1 | 工具面窄：无增量编辑/patch、无 grep/glob | Codex CLI / Claude Code / OpenCode | backlog（未排期） |
| 2 | OS 级沙箱与无人值守身份/策略体系仍缺（执行层审批/幂等已随 004 落盘） | Codex 沙箱、Claude Code 权限模式 + hooks | 004 实现与验证完成（待验收）；OS 沙箱与策略体系另列后续增强 |
| 3 | 会话持久化与恢复缺失 | LangGraph checkpointer、Agents SDK Sessions、resume | 005 |
| 4 | 无 subagent / 子上下文隔离 | Claude Code Task、Codex 多 agent、OpenCode task | backlog / L2c（有需求再立项） |
| 5 | token 计数是启发式、未考虑 prompt caching | 真实 tokenizer、provider usage、前缀缓存 | backlog |
| 6 | 无代码库索引 / repo map | Cursor 索引、Aider repo map | backlog |
| 7 | 无流式推送 | SSE/streaming | 006 |
| 8 | 无 artifact/trace 保留归档策略 | 保留周期、压缩归档、脱敏 | 007 |
| 9 | 无长期记忆/检索 | ChatGPT Memory、Claude memory tool、Mem0/Zep/Letta | 008（有真实需求再立项） |
| 10 | 无 MCP / hooks / 斜杠命令 | Claude Code / Codex CLI / MCP 生态 | backlog |
| 11 | 无系统 eval / 轨迹评测 | SWE-bench 类、回归门禁 | backlog |
| 12 | `bash` 重试上限缺失（宪章 4 partial） | 工具级重试上限与错误类型化 | 已随 004 落盘（TOOL_POLICIES max_retries=0） |

> backlog 项只代表「已识别的差距」，不自动成为正式候选；是否新增阶段编号、何时排期，以 `specs/STATUS.md` 为准。

## 6. 定位结论（按目标）

- **学上下文治理 / 做机制研究**：001–004 已覆盖 L0–L2b 主路径与执行层治理，质量在个人项目中属上游；004 实现验证完成（待验收），继续按 005 走可把治理层补完整。
- **日常自用编码 Agent**：优先补工具面（增量编辑/搜索）+ 005 会话持久化 + prompt caching / 真实 tokenizer；subagent 和 repo 索引按体验痛点再上。
- **无人值守 / 远程 / 生产**：必须先验收 004（权限、审批、幂等已落盘）并补齐 OS 级 `bash` 沙箱、身份与策略体系；当前边界不允许直接进入。

## 7. 相关文档

- 上下文治理 L0–L3、004 落地与 005+ 候选：`docs/design/context-management.md`
- 会话持久化 vs 记忆分层：`docs/design/state-and-memory.md`
- 自主执行、沙箱与阶段验收节奏：`docs/design/autonomy-and-safety.md`
- 架构与模块：`docs/architecture.md`
- 进度看板与候选编号：`specs/STATUS.md`
- 术语底线：`agent-system/00-foundations/glossary.md`

## 8. 变更记录

- 2026-12-22 初稿：基于 001–003 落地结果与公开市场机制整理对标表、优势、差距清单与目标定位；差距映射到现有 004–008 或列为未排期 backlog，不改变 STATUS 的候选编号与顺序。
- 2026-12-23 同步 004 落地状态：审批/幂等/执行层 scope 已实现并验证（待验收），离线测试口径更新为 79；OS 沙箱与无人值守策略仍列为后续边界。
- 2026-12-23 治理加固同步：004 独立复核后补齐原子幂等 claim、unknown 状态、落盘 fail closed、审批台账 result_id/真实时间与旧库迁移、Web 超时归一；离线测试口径更新为 88（新增 8 项回归，未重跑真实 E2E），OS 沙箱/无人值守边界不变。
- 2026-12-23 补充自主执行与安全边界讨论链接：市场多策略收敛、分支与沙箱边界、个人项目 human-on-the-loop 与阶段验收节奏见 `docs/design/autonomy-and-safety.md`。
