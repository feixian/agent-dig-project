# 004 · 审批与治理 · 阶段阐述（Why）

状态：in_progress（spec / plan approved；实现与验证完成，待用户验收）
最后更新：2026-12-23
关联：`spec.md`（要什么 / 怎么验收）、`docs/design/context-management.md`（候选 004）、`docs/research/agent-landscape.md`（差距 #2）、`docs/design/state-and-memory.md`（005 边界）、`specs/STATUS.md`
定位：本文记录本阶段的 Why——要解决的问题、设计思考点、取舍与边界；接口与验收以 `spec.md` 为准。

## 1. 一句话 Why

让编码 Agent 在保留「默认只读、写 / 执行要点头、重复不产生二次副作用」的前提下真的可用：本机单用户日常写代码不被审批拖死，拒绝 / 失败可解释可审计，同时为后续多 Agent 与显式策略的无人值守留好权限声明与执行层的缝。

## 2. 前置背景：001–003 做到什么、立项时还缺什么

001–003 已落地：手写 loop、5 个工具（`read_file` / `write_file` / `list_dir` / `bash` / `read_tool_result`）、schema 校验、错误类型化、trace、artifact 落盘、上下文治理（L1 / L2a / L2b）。

仍缺（宪章条款台账现状）：

- 条款 2（默认只读，写操作显式声明，不可逆操作默认审批）：立项前为 `deferred（豁免中）`——工具没有显式读写属性，`write_file` 与 `bash` 没有审批关卡。
- 条款 3（写必幂等）：立项前为 `deferred（豁免中）`——写 / 执行调用无幂等键，重试或恢复可能重复副作用。
- 条款 6（最小权限）：`partial`——文件工具有工作区路径限制，但未作为执行层的统一 scope 声明与校验；`bash` 为固定 cwd + `shell=True`，无 OS 级沙箱。
- 条款 4（处处有界）：`partial`——timeout / 输出上限 / 步数已有，重试上限未做。

按用户 2026-12-22 的方向：先做成单 Agent 编码可用的编码 Agent，后续再扩多 Agent；当前阶段先把 004 做扎实、保证正常可用，再按 backlog 补工具面（增量编辑 / 搜索等）。003 已在上下文治理对齐主流；`docs/research/agent-landscape.md` 把权限 / 治理列为差距 #2，`specs/STATUS.md` 把 004 列为下一阶段优先，且明确「进入生产 / 远程 / 无人值守前必须先完成」。

## 3. 核心设计思考点

### 3.1 「能用」优先：审批不能把编码体验拖死

- 编码 Agent 的高频动作是读文件、写文件、跑测试。默认只读 + 写 / 执行逐次弹窗会很烦，但直接全自动又违背宪章。
- 折中：默认 `ask`（写 / 执行逐次审批），同时提供「本次会话始终允许此工具」（session grant）；另提供显式 `auto` / `deny` 模式供本机受信任务或只读演示使用。模式切换必须是显式配置，不是静默默认。
- 拒绝 / 未响应要给模型清晰的类型化结果（如 `APPROVAL_DENIED` / `APPROVAL_REQUIRED`），让模型能换方案而不是卡死；CLI 与 Web 都要走得通。

### 3.2 权限声明与执行层校验：不依赖 prompt

- 每个工具在执行层有一份声明：访问类别（read / write / exec）、scope（工作区路径或 cwd）、审批要求、timeout、输出上限、重试上限。
- 校验发生在执行器入口（schema 校验之后、真正执行之前），不依赖 system prompt 让模型自觉。
- 文件工具的 scope 校验要防路径穿越与越界（`..`、绝对路径、工作区外 symlink）；`bash` 固定工作区 cwd + timeout。OS 级沙箱本阶段单独评估（Q7），不假装有。

### 3.3 审批是一个可暂停、可恢复、可审计的 HITL 流程

- 审批不是 UI 弹窗 toast，而是「暂停 → 人决定 → 继续」。决定只有三种语义：允许本次 / 本会话始终允许 / 拒绝；另外记录超时拒绝与显式 auto 放行。
- Web 现状是同步 `/api/chat` 一次性返回；本阶段不依赖 006（SSE）：审批需求以 `awaiting_approval` 状态返回（含待审批工具、参数摘要、`approval_id` 与可恢复上下文），用户选择后再次提交恢复执行（或短轮询，plan 阶段定）。
- 每次审批请求与决定写入 trace 事件 + SQLite 审批台账（复用 `ARTIFACT_DIR/artifacts.db`）；005 做会话持久化时可直接接管恢复。

### 3.4 幂等键防的是重试 / 恢复重放，不是任意语义去重

- 写 / 执行调用带幂等键（运行时派生；模型可选显式提供 `idempotency_key`，缺省由运行时补）；同 key 重复提交（重试、恢复重放、重复审批提交）命中台账返回首次结果，不再执行第二次副作用。
- `write_file` 同路径同内容天然幂等；`bash` 任意命令无法证明幂等，因此只承诺「同一幂等键不会执行两次」，不承诺两条语义相同但 key 不同的命令只跑一次。边界写清楚，避免过度承诺。

### 3.5 为多 Agent / 无人值守 / 005 留缝，但本阶段不做

- 工具声明（access / scope / approval）对上层通用，未来多 Agent 可给不同 Agent 不同 scope 与审批策略。
- 审批状态、幂等台账落 SQLite，005 做会话恢复时可整体恢复。
- 无人值守本阶段不默认允许：无交互 approver 时 fail closed（拒绝写 / 执行），除非显式配置 `auto`；不隐藏地引入「无人值守豁免」。

### 3.6 编码可用性的范围控制

- 本阶段只治理现有 5 个工具的生命周期与权限（新工具走同一套声明），不借机加增量编辑 / grep / subagent 等 coding 工具面（backlog）。
- 但审批设计必须让现有 `write_file` / `bash` 能顺畅跑通「读 → 写 → 跑测试」的编码闭环（session grant / 显式 auto）。

## 4. 为什么不选择其他做法

- **不做纯 prompt 约束**：模型可能被注入或忘记；宪章 6 明确执行层校验、不依赖 prompt。
- **不做逐命令风险分类器**（判断 bash 命令是否只读）：启发式不可靠、维护成本高；本阶段 `bash` 统一按 exec 需审批，简单可预测。
- **不在本阶段引入 OS 级沙箱**（Seatbelt / Landlock / Windows 隔离）：跨平台成本高、会拖慢 004 落地；本阶段以审批 + 固定 cwd + timeout + 工作区 scope 为边界，OS 沙箱作为后续增强（Q7 已确认另立后续增强）。
- **不引入通用规则引擎 / RBAC**：单用户本机场景不需要；固定枚举模式 + 会话 grant 即可，等真实多用户 / 多 Agent 需求再做。
- **不借 006 的 SSE 实现审批**：先用请求-响应状态机；流式推送是 006 的事，避免阶段耦合。
- **不在 004 做会话持久化（005）**：Web 的可恢复上下文可随响应返回（进程内 / 前端态）；跨刷新、重启恢复留给 005。

## 5. 本阶段明确不解决的问题

- 状态持久化 / 刷新恢复 / 跨进程会话（005）；
- SSE 流式推送（006）；artifact / trace 归档保留（007）；长期记忆（008）；
- 增量编辑 / `apply_patch`、grep / glob、subagent、repo 索引等 coding 工具面扩展（backlog）；
- OS 级沙箱、多用户身份认证 / RBAC、企业审计合规（后续）；
- 真正的无人值守策略（allowlist 配置体系）——本阶段只保证无交互时 fail closed，显式 `auto` 仅作本机受信开关；
- 除审批 / scope 之外的 prompt 注入综合防御（不把治理层当完整安全方案）。

## 6. 与阶段产物的关系

- Why：本文 `rationale.md`
- What（要什么 / 怎么验收 / Open Questions）：`spec.md`
- How（plan / tasks）：spec approved 后编写；spec 未 approved 前不写实现代码。

## 7. 变更记录

- 2026-12-22 初稿（spec_draft）：按用户「先做单 Agent 编码可用、后续多 Agent；当前保证 004 可用」方向起草 rationale 与 spec；取舍与 Open Questions 待用户确认，approved 后再写 plan / tasks。
- 2026-12-22 用户确认继续推进：Q1–Q10 采用建议项，spec approved；进入实现与验收。
- 2026-12-23 实现与验证收口：Web 审批采用同步 `/api/chat` + 进程内 `WebApprovalBroker` + 短轮询 `/api/approvals`（不引入 SSE）；所有工具声明 `max_retries=0`；scope 校验先于幂等与审批；审批台账与幂等台账复用 `artifacts.db`。79 项离线测试、真实模型 CLI 编码闭环、真实浏览器审批闭环均通过；按用户验收门槛保持在 `in_progress`（T1–T10 已勾选，待验收后标 done）。
