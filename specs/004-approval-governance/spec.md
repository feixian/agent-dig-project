# 004 · 审批与治理 · Spec

状态：approved（2026-12-22 用户指示按建议推进；2026-12-23 实现与验证完成，待用户验收）
最后更新：2026-12-23
关联：`rationale.md`（Why / 取舍 / 边界）

## 1. 目标

一句话：为工具执行层加上显式的权限声明、写 / 执行审批关卡、幂等执行台账与 scope 校验，使本机单用户编码 Agent 在「默认只读、写 / 执行需批准」下仍然顺畅可用，并为多 Agent 与 005 / 006 留缝。

## 2. 范围

### 要做

1. **工具权限声明与执行层校验**
   - 工具声明包含访问类别（read / write / exec）、scope（工作区路径或 cwd）、审批要求、timeout、输出上限、重试上限。
   - 执行器入口统一校验 scope：文件工具路径解析后必须仍在 `WORKSPACE_DIR` 内（拒绝 `..`、越界绝对路径、越界 symlink）；`bash` 固定在 `WORKSPACE_DIR` 执行。
   - 现有 5 个工具分类：`read_file` / `list_dir` / `read_tool_result` = read（免审批）；`write_file` = write（需审批）；`bash` = exec（需审批）。
2. **审批模式与策略**
   - 默认 `ask`：write / exec 执行前要求审批，逐次确认；支持「本会话始终允许该工具」。
   - 显式 `auto`（仅显式配置开启）：自动放行 write / exec，仍写审批 / 执行审计并提示风险。
   - 显式 `deny`（只读模式）：一律拒绝 write / exec。
   - 无交互 approver（非交互 stdin、无审批通道）时 fail closed：默认拒绝，返回类型化 `APPROVAL_REQUIRED` / `APPROVAL_DENIED`（retryable=false，带清晰 message），不让任务静默继续或无限阻塞。
   - 会话授权（session grant）作用域：当前任务运行（一次 CLI run / 一次 Web 任务）内有效；不跨进程 / 重启。
3. **审批交互（CLI + Web，均可用）**
   - CLI：交互模式下在执行前提示工具名、参数摘要 / 风险说明、选项（允许一次 / 本会话始终允许 / 拒绝）。
   - Web：工具执行前暂停并展示审批卡片（工具、参数摘要、原因、允许一次 / 本会话始终允许 / 拒绝）；用户选择后本次任务继续。批准后模型拿到的工具结果与正常执行一致；拒绝返回类型化错误结果给模型。
   - Web 审批不依赖 SSE：以 `awaiting_approval` 状态返回待审批信息与可恢复上下文，用户选择后再次提交恢复（或短轮询，细节 plan 定）。
   - 审批等待有超时；超时按拒绝处理，不无限挂起（阈值见 Q6）。
4. **审批审计**
   - trace 新增审批事件：`approval_id`、tool、参数摘要、决定（allow_once / allow_session / deny / timeout / auto）、时间、关联 step / call_id。
   - SQLite 审批台账（复用 `ARTIFACT_DIR/artifacts.db` 新增表）持久化审批请求与决定，可按 `approval_id` / `result_id` 追溯。
5. **幂等键与重试去重**
   - write / exec 调用带 idempotency key（运行时派生，模型可选显式提供，缺省由运行时生成）。
   - 同一 key 的已执行结果重复提交返回首次结果并注明 replay；并行同 key 通过原子 claim 只允许一个请求进入审批 / 执行；结果不确定时标记 unknown 且禁止自动重试；拒绝 / 超时无副作用，不占工具幂等终态。
   - 幂等台账落 SQLite（key → tool / call / state / result / 时间），可对账；旧库可增量迁移。
   - 声明并执行层强制「重试上限」：write / exec 自动重试 0 次；读工具按声明执行（补齐宪章 4 的「重试上限」）。
6. **可观测与文档**
   - 网页过程追踪展示审批模式、审批事件、幂等 replay 标记、scope 拒绝原因。
   - 更新 `agent-lab/README.md`（审批模式、风险提示）、`docs/architecture.md`、`docs/design/context-management.md` 候选 004、`specs/STATUS.md` 宪章条款台账（条款 2/3/6/4 状态与证据）。
7. **测试与验收证据**
   - 离线测试覆盖：`ask` / `auto` / `deny` 模式、允许 / 拒绝 / 会话允许、无交互 fail closed、scope 越界拒绝、幂等重放不二次执行、审批 / 幂等台账落盘、trace 事件、Web 审批接口、CLI 审批流程（stub Model，不联网）。
   - 真实模型 E2E：编码闭环（读 → 写 → 跑测试）在 `ask` + 会话允许下完成；拒绝路径返回可解释错误；浏览器验证 0 控制台错误。
   - 既有 001–003 行为不回退：`scripts\test.cmd` 全量通过。

### 不做

- 状态持久化 / 刷新恢复 / 会话存储（005）；
- SSE 流式推送（006）；artifact / trace 归档（007）；长期记忆（008）；
- OS 级沙箱（Seatbelt / Landlock / Windows 隔离）、多用户 RBAC / 身份认证、真正无人值守的 allowlist 策略体系；本阶段无交互默认拒绝，显式 `auto` 仅作本机受信开关；
- 增量编辑 / `apply_patch`、grep / glob、subagent 等 coding 工具扩展（backlog）；
- 借机重做 002 / 003 的上下文治理语义。

## 3. 用户故事

- 作为本机编码用户，我在 Web 里让 Agent 改一个文件：页面先展示「write_file 想写 path，理由…」，我点「本会话始终允许」，后续写文件不再重复询问；我点「拒绝」，模型收到 `APPROVAL_DENIED` 并调整方案。
- 作为本机编码用户，我在 CLI 里让 Agent 跑测试：提示是否运行 bash 命令，我选「允许一次」，命令执行并返回结果；重复提交同一审批不会重复执行。
- 作为使用者，我配置 `auto` 时任务自动通过写 / 执行（审计仍在）；配置 `deny` 时只读工具可用、写 / 执行被拒绝。
- 作为审计者，我能在 trace 与 SQLite 审批台账中查到每次审批请求、决定、时间与关联工具调用，以及幂等 replay 记录。
- 作为攻击面检查者，模型用 `write_file` 写 `../outside.txt` 或指向工作区外的路径会被执行层拒绝，不依赖 prompt 自觉。

## 4. 验收标准（可验证）

- [x] AC1 工具声明：执行层可枚举每个工具的 access / scope / approval / timeout / output limit / retry limit；现有 5 工具分类符合第 2 节（测试断言）。
- [x] AC2 默认只读与审批：默认 `ask` 下 read 工具免审批；`write_file` 与 `bash` 在未获批准前不产生副作用，批准后才执行（stub Model 测试）。
- [x] AC3 审批交互：CLI 与 Web 均可完成「允许一次 / 本会话始终允许 / 拒绝」；会话允许后同工具同任务内不再询问；拒绝返回类型化错误给模型且任务继续（离线测试 + Web 接口测试 + 真实浏览器验证）。
- [x] AC4 模式：`auto` 仅显式开启才自动放行且仍有审计；`deny` 拒绝写 / 执行；无交互通道时 fail closed、不挂起（测试）。
- [x] AC5 幂等：同一幂等 key 并行提交时仅一个请求可 claim 并进入审批/执行，其余返回 `IDEMPOTENCY_IN_PROGRESS`（retryable=true）或完成后 replay 首次结果；同 key 不同参数返回 `IDEMPOTENCY_CONFLICT`；拒绝/超时释放占位不占工具幂等终态（同 key 可重新申请审批）；执行前落盘失败零副作用，执行后落盘失败转 `unknown` 并返回 `IDEMPOTENCY_UNCERTAIN`（retryable=false）禁止重试；旧库可迁移、`replay_count` 可对账（并发/故障注入/迁移测试）。
- [x] AC6 scope：`write_file` 越界路径（`..`、绝对路径、工作区外路径解析）被拒绝；`bash` 仅在工作区 cwd 执行；拒绝原因进入工具错误与 trace（测试）。工作区外 symlink 沿用 `Path.resolve()` 校验，未单独构造 OS 级竞态测试（无 OS 沙箱，见边界）。
- [x] AC7 审计：trace 事件含 `approval_id`、tool、参数摘要、decision、时间；审批台账与幂等台账落 SQLite，审批可按 `approval_id` / `result_id` 追溯，`created_at` / `decided_at` 记录真实请求与决定时间，旧库可迁移；幂等台账记录 `pending / completed / unknown` 与 replay 次数（迁移/追溯测试 + 样例 trace + 真实浏览器台账对账）。
- [x] AC8 回归与真实 E2E：`scripts\test.cmd` 全量通过（含既有 55 项与治理加固回归，总数以实际为准）；真实模型编码闭环（读 → 写 → 跑测试）在 `ask` + 会话允许下完成；Web 浏览器控制台 0 错误。（2026-12-23 治理加固后实测 88 项；详见 `tasks.md` 与 `evidence/e2e-summary.json`）
- [x] AC9 文档与台账：`agent-lab/README.md`、`docs/architecture.md`、`docs/design/context-management.md`、`specs/STATUS.md` 的条款 2/3/6/4 状态与证据更新；tasks.md 记录实际命令与输出摘要。

## 5. Open Questions

| # | 问题 | 选项 / 建议 | 结论 |
|---|---|---|---|
| Q1 | 默认审批模式 | 建议：`ask`（write / exec 逐次审批 + 本会话始终允许），另提供显式 `auto` / `deny`（环境变量或启动参数） | 采用建议 |
| Q2 | 审批范围 | 建议：`write_file` 与 `bash` 需审批；`read_file` / `list_dir` / `read_tool_result` 免审批；`bash` 即使可能只读也统一按 exec 处理 | 采用建议 |
| Q3 | `auto` 模式边界 | 建议：仅显式配置开启，仍写审计并在 UI 显示风险提示；不等于「无人值守默认安全」 | 采用建议 |
| Q4 | 会话允许作用域 | 建议：单次任务运行内有效（一次 `/api/chat` 流程 / 一次 CLI 运行）；跨刷新 / 重启留给 005 | 采用建议 |
| Q5 | Web 审批交互方式 | 实际实现：同步 `/api/chat` + 短轮询 `/api/approvals` + `POST` 决定；不依赖 SSE | 采用建议（短轮询） |
| Q6 | 审批超时 | 建议：审批等待有超时（默认 300 秒，1–3600 可配置），超时按拒绝并告知模型；CLI / Web 均适用 | 采用建议 |
| Q7 | `bash` 沙箱边界 | 建议：004 只做固定 cwd + timeout + 审批 + scope 声明，不做 OS 级沙箱；OS 沙箱另立候选或后续增强 | 采用建议（不做 OS 沙箱） |
| Q8 | 幂等键来源 | 建议：运行时按 `run_id + call_id` 派生（模型无感），工具 schema 可选收 `idempotency_key` 覆盖；同 key 重放返回首次已执行结果（拒绝/超时不占终态） | 采用建议 |
| Q9 | 审计 / 台账落点 | 建议：复用 `ARTIFACT_DIR/artifacts.db` 新增审批表与幂等表；trace 同步事件；005 再做会话恢复 | 采用建议 |
| Q10 | 宪章 4 重试上限 | 建议：004 顺带落「每工具声明重试上限并由执行层强制」；write / exec 自动重试 0 次，读工具默认 0 或 1 | 采用建议（全工具 0） |

## 6. 变更记录

- 2026-12-22 初稿（spec_draft）：按用户「先做单 Agent 编码可用、后续多 Agent；当前保证 004 正常可用」方向起草范围、验收标准与 Open Questions；未写 plan / tasks 与实现代码。
- 2026-12-22 用户确认按建议推进，Q1–Q10 采用建议；spec / rationale approved，进入实现。
- 2026-12-23 实现与验证完成：79 项离线测试、真实模型 CLI 编码闭环、真实浏览器审批闭环（控制台 0 错误）；AC1–AC9 勾选，待用户验收后随阶段标 done。
- 2026-12-23 独立复核后治理加固：AC5/AC7 补精确口径（原子 claim、`pending/completed/unknown`、拒绝/超时不占终态、执行后落盘失败禁止重试、`approvals.result_id` 与真实时间、旧库迁移、Web 超时归类 `APPROVAL_TIMEOUT`）；新增 8 项并发/故障注入/迁移/Web 超时回归，全量 88 tests OK，仍保持 in_progress 待用户验收。
