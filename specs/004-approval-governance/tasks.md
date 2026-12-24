# 004 · 审批与治理 · Tasks（验收清单）

状态：in_progress（T1–T11 已完成并验证；待用户验收后随阶段标 done）
最后更新：2026-12-23
约定：每条给出「怎么算做完」；完成后勾选并写实际证据（命令 / 输出摘要）。

## 任务清单

- [x] **T1 治理声明与审批配置**（AC1）：governance.py 声明 5 个工具的 access / scope / approval / timeout / 输出上限 / max_retries；config.py 新增 APPROVAL_MODE / APPROVAL_TIMEOUT_SECONDS 并进 load_config；context 事件含 approval_policy 与 tool_policies。验收：断言声明完整与默认值。
- [x] **T2 执行层 scope 校验**（AC6）：validate_tool_scope 拒绝工作区外路径（..、越界绝对路径）；loop 在审批前执行；bash 固定 cwd。验收：越界被拒且错误码 FORBIDDEN、不进入审批/执行。
- [x] **T3 审批策略与 Governor**（AC2 / AC4）：ApprovalGovernor 支持 ask / auto / deny、会话 grant、approver 超时、无 approver fail closed；拒绝返回类型化错误。验收：单测覆盖全部模式与超时/无通道/approver 异常。
- [x] **T4 loop 集成审批**（AC2 / AC3）：run 新增 approver 等参数；审批事件与结果关联；拒绝不执行且任务继续。验收：stub Model 单测（允许一次 / 会话允许 / 拒绝 / auto / deny）。
- [x] **T5 SQLite 台账**（AC7）：artifacts.db 新增 approvals / idempotency 表与方法；格式校验。验收：单测落盘与读回、非法 id 拒绝。
- [x] **T6 幂等键与重放**（AC5）：write/exec 调用派生幂等键；同 key 重放返回首次结果 + replayed=true + original_result_id，不二次执行；同 key 不同参数返回 IDEMPOTENCY_CONFLICT；replay_count 递增。验收：单测（含 bash 真执行次数验证）。
- [x] **T7 Web 审批 API + 前端**（AC3 Web）：/api/approvals 列表与决定提交、/api/config 新字段、/api/chat 注入审批器；前端轮询、审批卡片、过程追踪事件与策略横幅。验收：Web 单测 + 真实浏览器审批卡片与放行闭环。
- [x] **T8 CLI 审批提示**（AC3 CLI）：交互式提示允许一次 / 会话始终允许 / 拒绝；EOF / 中断拒绝。验收：单测对提示函数 + 真实模型 CLI 审批闭环。
- [x] **T9 全量测试与真实/浏览器验收**（AC8）：scripts\test.cmd 全量通过；既有 55 项不回退；真实模型编码闭环；浏览器验证 0 错误。验收：命令与输出摘要见下。
- [x] **T10 文档与台账**（AC9）：更新 agent-lab/README.md、docs/architecture.md、docs/design/context-management.md、specs/STATUS.md（条款 2/3/6/4 状态与证据）；spec/rationale 状态同步。验收：文档变更可查。
- [x] **T11 独立复核后的治理加固**（AC5 / AC7 / AC8）：SQLite 原子幂等 claim（`pending / completed / unknown` + 租约，`BEGIN IMMEDIATE` 短事务）；审批/幂等占位执行前落盘失败 fail closed；执行后幂等结果落盘失败转 `unknown` 并禁止重试；拒绝/超时释放占位不占工具终态；`approvals` 补 `result_id`、真实 `created_at / decided_at` 与旧库增量迁移；Web 超时统一 `APPROVAL_TIMEOUT` 并清理 `_pending`，`_decisions` 有界。验收：并发 / 故障注入 / 迁移 / 追溯 / Web 超时 8 项回归 + 全量 88 tests OK。

## 验证记录

- **离线全量回归**：scripts\test.cmd → **Ran 79 tests in 12.425s — OK**（001–003 原 55 项无回退；004 新增 test_governance.py 24 项，覆盖声明 / 配置 / scope / 审批模式 / 会话授权 / 超时 / 无通道 fail closed / 幂等 replay 与冲突 / SQLite 台账 / trace 关联 / Web HTTP + CLI 提示）。
- **2026-12-23 后续回归补充**：修复 003 摘要校验 Windows 反斜杠路径误判并新增 1 项回归测试后，scripts\test.cmd → **Ran 80 tests in 12.936s — OK**（004 原 79 项无回退；详见 specs\003-context-session-summary\tasks.md）。
- **2026-12-23 治理加固回归（T11）**：`scripts\test.cmd` → **Ran 88 tests in 15.454s — OK**（001–003 原 56 项无回退；`test_governance.py` 由 24 项增至 32 项，新增 8 项覆盖：同 key 并发仅执行一次（跨独立 ArtifactStore 实例）、审批台账落盘失败零副作用并释放占位、claim 落盘失败在审批前拦截、执行后幂等结果落盘失败转 `unknown` 且同 key 重试不二次执行、拒绝后同 key 可重新审批执行、审批记录 `result_id` 追溯与真实请求/决定时间、旧 SQLite schema 增量迁移与租约过期/释放/unknown 状态、Web 超时返回 `APPROVAL_TIMEOUT` 并清空 pending。本轮为离线自动化验证，未重跑真实模型 / 浏览器 E2E。
- **先红后绿**：新增 WebApprovalTests.test_approval_api_errors_and_empty_pending 初始真实失败（POST /api/approvals/appr_bad 提前返回未耗尽请求体，Windows 报 WinError 10053）；修复 agent-lab/webapp.py 为先有界读取请求体再校验 approval_id，同测试转绿后全量通过。
- **编译与前端语法**：10 个变更 / 新增 Python 文件内存 compile() → PY_COMPILE_OK 10；提取 agent-lab/agentlab/web/index.html 内联脚本以 vm.Script 编译 → ok (1 script block, 34852 chars)。
- **真实模型 CLI 编码闭环**（deepseek-flash，隔离 WORKSPACE_DIR，APPROVAL_MODE=ask，MAX_STEPS=10，管道输入审批 y/a/a/a）：4 步完成 list_dir → bash → write_file × 2 → bash → final；write_file 首次由 user allow_session、第二次 session_grant 复用；最终 bash 运行完整 Python -m unittest test_calc.py 返回 Ran 2 tests in 0.000s / OK，生成 calc.py 与 test_calc.py，状态 done。SQLite approvals 4 行与事件一致。
- **真实模型浏览器验收**（本机 http://127.0.0.1:8014，APPROVAL_MODE=ask）：在真实页面发送写入任务，审批卡片展示 write_file、path=web_e2e.txt / content_chars=6、理由与「允许一次 / 本会话始终允许 / 拒绝 / 超时 300s 自动拒绝」；点击「本会话始终允许」后页面显示过程追踪「write_file 允许本会话 · user」并完成 3/6 步、2 次工具调用，最终回答确认写入；临时工作区 web_e2e.txt 实读为 WEB_OK；SQLite approvals（allow_session / user / allowed）与 idempotency（write_file / ok / replay_count=0）对账一致；tab.dev.logs({levels:['error']}) 返回 []（控制台 0 错误）。
- **脱敏证据**：specs/004-approval-governance/evidence/e2e-summary.json（不含 key / 本机敏感路径；完整 trace / DB 保留在本地运行目录且不入库）。
- **未验证项（显式边界）**：OS 级沙箱、进程 / 网络隔离按 spec 不做；刷新恢复 / 跨进程会话与进程崩溃后的 `unknown` 自动对账属 005；Web 拒绝 / 超时路径由离线 HTTP + loop 测试覆盖，治理加固后未重跑真实模型 / 浏览器 E2E。
