# 004 · 审批与治理 · Plan（How）

状态：in_progress（实现与验证完成；待用户验收后随阶段标 done）
最后更新：2026-12-23
关联：`spec.md`（What / AC）、`rationale.md`（Why）、`tasks.md`（拆解与证据）

## 1. 设计总览

- 新增 `agent-lab/agentlab/governance.py`：工具治理声明 `TOOL_POLICIES`、`validate_tool_scope`、`args_digest`、`derive_idempotency_key`、`ApprovalGovernor`（ask / auto / deny、会话 grant、审批器超时与 fail closed）。
- `agent-lab/agentlab/config.py`：新增 `APPROVAL_MODE`（ask 默认 / auto / deny）与 `APPROVAL_TIMEOUT_SECONDS`（默认 300）。
- `agent-lab/agentlab/artifacts.py`：`artifacts.db` 新增 `approvals` 与 `idempotency` 两张表及读写 / 迁移方法；格式 `appr_<12hex>`、`idem_<24hex>`。`idempotency` 用 `BEGIN IMMEDIATE` 原子 claim，状态 `pending → completed`（租约过期或执行后结果落盘失败 → `unknown`）；`approvals` 增 `result_id` 并保留真实 `created_at / decided_at`。
- `agent-lab/agentlab/loop.py`：`run()` 新增 `approver` / `approval_mode` / `approval_timeout_seconds` / `run_id`；每次 write / exec 调用前：schema 校验 → scope 校验 → 原子幂等 claim（completed 命中则 replay；pending / unknown / conflict 拦截；拒绝/超时释放占位）→ 预分配 `result_id` → 审批策略（auto / deny / 会话 grant / ask）→ 写审批事件与台账（fail closed）→ 执行（仅一次，无自动重试）→ artifact 落盘 → 完成幂等台账（失败转 unknown 禁止重试）。拒绝/超时/无审批通道返回类型化错误（`APPROVAL_DENIED` / `APPROVAL_TIMEOUT` / `APPROVAL_REQUIRED`，retryable=false）；落盘故障返回 `APPROVAL_PERSIST_FAILED` / `IDEMPOTENCY_STORE_ERROR` / `IDEMPOTENCY_UNCERTAIN`。
- `agent-lab/agentlab/tools/registry.py`：`write_file` / `bash` 增加可选 `idempotency_key` 参数（`^[A-Za-z0-9._:-]{1,64}$`）；`builtin.py` 对应函数接收并忽略（key 由 loop 统一派生与记账）。
- `agent-lab/webapp.py`：`WebApprovalBroker` 维护待审批请求（memory，进程内）与有界 `_decisions`（256）；`GET /api/approvals` 返回待审批列表，`POST /api/approvals/<approval_id>` 提交 `allow_once` / `allow_session` / `deny`（重复提交幂等返回首次决定）；`/api/config` 返回 `approval_mode` / `approval_timeout_seconds`；`/api/chat` 为每次 run 注入 Web 审批器（阻塞等待决定；外层 `invoke_approver` 单一控制超时并回调 `cancel` 清理 `_pending`，超时统一为 `APPROVAL_TIMEOUT`）。
- `agent-lab/agentlab/web/index.html`：发送请求期间每 400ms 轮询 `/api/approvals`，渲染审批卡片（工具、参数摘要、理由、允许一次 / 本会话始终允许 / 拒绝）；过程追踪展示审批事件、幂等 replay 标记与审批策略横幅。
- `agent-lab/app.py`：交互式 CLI 审批提示（y=允许一次 / a=本会话始终允许 / 其它=拒绝；EOF / Ctrl+C 拒绝）。

## 2. 数据与事件约定

- 审批事件（trace + 网页）：`type=approval`、`approval_id`、`step`、`call_id`、`tool`、`args_digest`（前 16 位）、`params_summary`、`reason`、`decision`（allow_once / allow_session / deny / auto / timeout）、`decision_source`（user / session_grant / policy_auto / policy_deny / no_approver / approver_error / timeout）、`allowed`、`latency_ms`、`status`。
- 工具事件新增：`approval`（approval_id / decision 摘要）与 `idempotency`（key / replayed / original_result_id / replay_count，受治理工具才有）。
- `approvals` 表：approval_id、result_id、created_at（进入审批前请求时间）、decided_at（审批决定返回时间）、step、call_id、tool、args_json、decision、decision_source、status、latency_ms；旧表启动时补 `result_id` 列。
- `idempotency` 表：key、created_at、run_id、step、call_id、tool、args_digest、status、state（pending / completed / unknown）、state_detail、owner_token、updated_at、lease_expires_at、result_id、result_json、replay_count；旧表启动时补状态列（旧行按 `completed` 兼容）。

## 3. 关键流程

```text
tool_call (write_file / bash)
  → validate_tool_call（schema）
  → validate_tool_scope（工作区路径 / cwd 固定）
  → idempotency 原子 claim（BEGIN IMMEDIATE，立即提交）：
       completed 且 args_digest 一致 → 返回首次 result + replayed=true + original_result_id，不执行不审批
       pending → IDEMPOTENCY_IN_PROGRESS（retryable=true）；unknown → IDEMPOTENCY_UNCERTAIN（retryable=false）
       参数不一致 → IDEMPOTENCY_CONFLICT；无记录或租约过期 → 新建 pending 占位（过期 old pending 转 unknown）
       claimed → 预分配 result_id，进入审批
  → ApprovalGovernor.authorize：
       mode=auto → allow（decision=auto, source=policy_auto）
       mode=deny → reject APPROVAL_DENIED（source=policy_deny）
       mode=ask：会话 grant → allow（decision=allow_session, source=session_grant）
                approver=None → reject APPROVAL_REQUIRED（source=no_approver）
                调 approver（带单一超时控制；超时取消 Web broker 待审批）→ allow_once / allow_session（记入会话 grant）/ deny / timeout
  → 写 approval 事件 + approvals 台账（带 result_id 与真实请求/决定时间；落盘失败 → APPROVAL_PERSIST_FAILED，fail closed 零副作用）
  → 拒绝 / 超时 / 无通道：释放 pending 占位（不占工具幂等终态），tool result 为类型化错误（status=rejected），继续循环
  → 允许：执行器仅执行一次（max_retries=0）→ artifact 落盘 → completed 条件更新幂等台账（owner_token 匹配）
       落盘失败 → 尝试 mark unknown → 返回 IDEMPOTENCY_UNCERTAIN（executed=true, retryable=false，禁止重试）
  → tool 事件 → tool 消息回填
```

## 4. 文件清单

| 文件 | 变更 |
|---|---|
| `agent-lab/agentlab/governance.py` | 新增：声明、scope 校验、幂等键、审批 governor、摘要与摘要参数 |
| `agent-lab/agentlab/config.py` | 新增审批模式 / 超时配置与 `Config` 字段 |
| `agent-lab/agentlab/artifacts.py` | 新增 `approvals` / `idempotency` 表与方法 |
| `agent-lab/agentlab/loop.py` | 集成治理流程、事件与错误语义 |
| `agent-lab/agentlab/tools/registry.py` / `builtin.py` | 可选 `idempotency_key` 参数 |
| `agent-lab/webapp.py` | 审批 broker、`/api/approvals`、配置字段、注入审批器 |
| `agent-lab/agentlab/web/index.html` | 审批卡片、轮询、过程追踪展示 |
| `agent-lab/app.py` | CLI 审批提示 |
| `agent-lab/tests/test_governance.py` | 新增离线验收测试（声明 / 模式 / 审批 / 幂等 / scope / 台账 / Web / CLI 提示） |
| `agent-lab/tests/test_loop.py` | 既有 write/bash 机械测试改用显式 `approval_mode=auto`（避免与默认审批语义混淆） |
| `docs/architecture.md`、`docs/design/context-management.md`、`agent-lab/README.md`、`specs/STATUS.md` | 文档、台账与证据 |

## 5. 风险与缓解

- **默认 ask 改变既有离线测试行为**：只影响 write_file / bash 的 3 个既有测试，显式传 `approval_mode=auto`；read 工具与上下文治理行为不变。
- **Web 同步请求 + 轮询**：检查轮询生命周期（send 开始 / finally 清理）；审批重复提交幂等；语义超时由 `invoke_approver` 单一控制，超时调用 broker `cancel` 立即清理 `_pending`，broker 兜底等待 `timeout + 1s` 避免同刻竞态；决策缓存上限 256；刷新恢复留给 005。
- **幂等并发与冲突**：SQLite `BEGIN IMMEDIATE` 原子 claim；同一 key 同参数并行 → 仅一个执行，其余 `IDEMPOTENCY_IN_PROGRESS`（retryable=true）或完成后 replay；同 key 不同参数 → `IDEMPOTENCY_CONFLICT`（retryable=false）；租约过期 / 执行后结果落盘失败 → `unknown` + `IDEMPOTENCY_UNCERTAIN`（retryable=false，禁止自动重跑）；拒绝/超时释放占位以便重新审批。
- **Windows 路径与 symlink**：`_resolve` 使用 `Path.resolve()` 后校验仍在 `WORKSPACE_DIR` 内；测试覆盖 `..`、越界绝对路径。
- **超时线程与清理**：审批器在 daemon 线程运行；超时后主循环返回 `APPROVAL_TIMEOUT` 并调用可选的 `approver.cancel`（Web broker 立即移除 pending），CLI 的 input 线程随进程退出。

## 6. 实现与验证结果

- **实现完成**：治理声明 / scope / 审批 governor / SQLite approvals + idempotency 表 / loop 集成 / Web API + 审批卡片 / CLI 提示均已落盘；额外修复 Web 审批接口在非法 `approval_id` 时提前返回导致请求体未耗尽、Windows 客户端报 `WinError 10053` 的问题（先有界读取请求体，再校验 ID）。
- **验证结果**：初始 004 验收 79 tests / 补 003 回归后 80 tests；2026-12-23 治理加固并补 8 项回归后 `scripts\test.cmd` 全量 **Ran 88 tests in 15.454s — OK**（001–003 无回退，004 `test_governance.py` 32 项）；真实模型 CLI `ask` 编码闭环、真实浏览器审批闭环证据见 `tasks.md` 与 `evidence/e2e-summary.json`（本轮加固为离线自动化验证，未重跑真实模型/浏览器 E2E）。
- **保留边界**：OS 级沙箱 / 进程与网络隔离、跨刷新恢复（005）、SSE（006）均不在本阶段；显式 `auto` 仅作本机受信开关，不宣称生产或无人值守默认安全。
