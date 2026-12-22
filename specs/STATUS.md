# SDD 进度看板

> 唯一进度来源。开工 / 收工 / 验收时更新。每个阶段同时维护 `rationale.md`（Why）、`spec.md`（What）、`plan.md / tasks.md`（How）；规则见 `specs/README.md` 与根目录 `AGENTS.md`。

| 阶段 | 名称 | 状态 | spec | plan | tasks | 备注 |
|---|---|---|---|---|---|---|
| 000 | 脏环骨架（walking skeleton） | done | — | — | — | 初版假模型骨架已被 001 取代并清理 |
| 001 | 最小可用 Agent（真实大模型 + 工具 + 过程追踪 + 输出/上下文控制） | done | done | done | done（T1–T13 全 [x]） | 用户 2026-12-21 确认收口；CLI + 网页对话 + 过程追踪 + 可调预算/继续执行 + 可见决策链 + 工具输出上限 + 旧结果压缩；26 个离线测试通过 |
| 002 | 上下文与工具结果治理（L1 完整化 + L2a 升级） | done | done | done | done（T1–T8 全 [x]） | SQLite artifact 落盘 + result_id + read_tool_result 分页回读 + 预算触发压缩 + 钉住最近错误/写入 + 类型感知预览 + 网页透明展示；38 个离线测试 + 真实模型/浏览器 E2E 通过 |
| 003 | 会话级摘要与上下文窗口预算（L2b） | spec_draft | draft | — | — | 待用户确认 Open Questions 后转 approved；见 `specs/003-context-session-summary/spec.md`；阶段阐述见同目录 `rationale.md` |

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
- 文档：`specs/002-context-governance/{spec,plan,tasks}.md`、`docs/architecture.md`、`docs/context-management.md`、根 `README.md`、`agent-lab/README.md`

## 宪章条款落地台账

> 宪章定义硬约束；本表登记每条约束的落地状态、证据、目标阶段与豁免边界。状态：done / partial / deferred。

| 条款 | 要求摘要 | 状态 | 证据 / 现状 | 目标阶段与口径 |
|---|---|---|---|---|
| 1 | 边界校验：模型输出进执行层前 schema 校验 | done | `agent-lab/agentlab/tools/validate.py` + `TOOL_SCHEMAS`；`test_invalid_argument_rejected` / `test_unknown_tool_rejected` | 001/002 |
| 2 | 默认只读；写操作显式声明；不可逆操作默认审批 | deferred（豁免中） | `write_file` / `bash` 无审批关卡；`agent-lab/README.md` 已标注不用于生产 | 004 审批与治理；豁免边界：仅本机单用户实验，禁止生产/远程/无人值守；进入这些场景前必须先完成 |
| 3 | 写必幂等：写操作带 idempotency key，重试不产生第二次副作用 | deferred（豁免中） | 工具入参无幂等键；`write_file` / `bash` 未做重试去重 | 004；同上豁免边界 |
| 4 | 处处有界：每个工具有 timeout、输出上限、重试上限 | partial | `bash` timeout 1–20s + 输出上限；`read_file` / `list_dir` 上限；步数硬上限；重试上限未做 | 001/002 已覆盖 timeout/输出/步数；重试上限随 004 或后续补齐 |
| 5 | 错误类型化：稳定 error_code + retryable + message，不泄漏 stack trace | done | 工具错误统一返回 `error/message/retryable`；`agent-lab/agentlab/tools/builtin.py`、`artifacts.py` | 001/002 |
| 6 | 最小权限：工具声明 scope，执行层校验，不依赖 prompt | partial | 文件工具路径限制在工作区；`bash` 仅固定 cwd 且 `shell=True`，无 OS 级沙箱或 scope 声明 | 004；豁免期间风险已登记，禁止生产/远程/无人值守 |
| 7 | 可审计：每步有 trace | done | `agent-lab/agentlab/trace.py`；每次运行输出 `agent-lab/traces/web-*.jsonl` / `run-*.jsonl` | 001/002 |
| 8 | 观察裁剪：返回给模型的内容受预算约束 | done | 002：类型化预览 + 预算触发压缩 + `read_tool_result`；38 tests + 真实 E2E（`specs/002-context-governance/evidence/e2e-summary.json`） | 002 |
| 9 | 停止条件显式：必须有步数/预算硬上限 | done | `max_steps` 1–100；到达后 `stopped` + 进度汇总 + 可继续；`test_max_steps_stops_with_progress` | 001/002 |
| 10 | 状态可序列化：state 能 dump / load，为恢复留缝 | partial | `AgentState.to_dict()` 已实现；无 load / 会话持久化；网页 history 仅在浏览器内存 | 005 状态持久化与恢复 |

## 下一步

- [x] 001 验收并标 done（用户 2026-12-21 确认）
- [x] 002 按默认方案实现、测试验证并标 done（2026-12-21）
- [x] 002 收尾补强：Git 基线 + `.gitignore`、宪章条款台账、`scripts/test.cmd`、运行产物说明与脱敏证据、候选清单对齐（2026-12-21）
- [~] 003 spec：L2b 会话级摘要 + token/窗口预算（spec_draft，待确认 Q1–Q6；见 `specs/003-context-session-summary/spec.md`）
- [ ] 004：审批与治理（宪章 2/3/6：显式读写声明、审批关卡、幂等键/重放收敛；非本机单用户/无人值守使用前必须完成）
- [ ] 005：状态持久化与恢复（`state` dump/load、会话存储、刷新恢复；与 003 协同）
- [ ] 006：SSE 流式推送过程事件
- [ ] 007：artifact/trace 归档与保留策略（归档/压缩，不自动删除）
- [ ] 候选：L2c subagent / L3 跨会话长期记忆与检索（有真实需求再立项）

## 设计输入（非正式 spec）

- `docs/context-management.md`：上下文与工具输出治理分析（协议层/运行层区别、L0–L3 主流做法、001 完成度、002 决议与落地结果、候选 003–008 任务草案；候选编号与状态以本看板为准）
