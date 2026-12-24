# dig-project

系统思考与 Agent 学习资源入口。

> 项目当前状态与验收口径以 `specs/STATUS.md` 为唯一来源；本页是仓库入口与运行概览。

- **Agent System Thinking（主目录）**：`agent-system/README.md`
  - 从概率到系统：`agent-system/00-foundations/system-stack.md`
  - 工具契约：`agent-system/01-contracts/tool-contract.md`
  - 工具契约深挖：`agent-system/02-playbooks/A-tool-contract.md`
  - 学习计划：`agent-system/04-learning/week-01-plan.md`

## 动手（Agent Lab · 004 审批与治理）

- 说明与运行方式：`agent-lab/README.md`
- CLI 入口：`agent-lab/app.py`
- 网页对话界面：`agent-lab/webapp.py`（启动后打开 <http://127.0.0.1:8000>）
- 主循环：`agent-lab/agentlab/loop.py`
- 治理与审批：`agent-lab/agentlab/governance.py`
- Token 预算：`agent-lab/agentlab/context_budget.py`
- L2b 会话摘要：`agent-lab/agentlab/summaries.py`
- Artifact 存储与回读：`agent-lab/agentlab/artifacts.py`（含 `approvals` / `idempotency` 台账）
- 工具与校验：`agent-lab/agentlab/tools/`（5 个声明：read_file / write_file / list_dir / bash / read_tool_result）
- 离线测试：`agent-lab/tests/`
- 一键验证：`scripts\test.cmd`（自动处理 Python 路径、UTF-8 与不写 pyc）
- 运行产物（不入库）：`agent-lab/artifacts/artifacts.db`（完整工具结果、L2b 摘要/原文快照、`approvals` 审批台账与 `idempotency` 幂等台账；`result_id` / `summary_id` 回读依赖）、`agent-lab/traces/`（审计 trace，归档保留，不自动删除）

## 架构

- 文档地图与维护约定（先看这页）：`docs/README.md`
- 整体架构：`docs/architecture.md`
- 上下文与工具输出治理（L0–L3、002/003/004 落地结果与 005+ 候选）：`docs/design/context-management.md`
- 上下文流转与压缩机制图解（对照网页过程追踪阅读）：`docs/design/context-flow.md`
- 会话状态持久化与记忆分层（005/008 边界与市场形态）：`docs/design/state-and-memory.md`
- 项目对标与差距清单（001–004 vs 市场 Agent）：`docs/research/agent-landscape.md`
- 自主执行、隔离边界与验收节奏（审批/策略/沙箱/审计、分支 vs 沙箱、无人值守）：`docs/design/autonomy-and-safety.md`

## 规格与进度（SDD）

- 工作方式与规则：`specs/README.md`
- Agent 项目约定（新会话自动加载）：`AGENTS.md`
- 项目宪章：`specs/constitution.md`
- 进度看板：`specs/STATUS.md`
- 已完成阶段：`specs/001-minimal-agent/spec.md`、`specs/002-context-governance/spec.md`、`specs/003-context-session-summary/spec.md`
- 当前阶段：004 审批与治理（`in_progress`：T1–T11 全 `[x]`，实现与验证完成；88 项离线测试（含 003 Windows 反斜杠路径摘要回归 1 项与 004 治理加固回归 8 项）+ 既有真实 CLI 编码闭环 + 真实浏览器审批闭环，待用户验收；阶段阐述见 `specs/004-approval-governance/rationale.md`，验收证据见同目录 `tasks.md` 与 `evidence/e2e-summary.json`）
- 下一阶段候选：005 状态持久化与恢复；006 SSE 流式推送；007 artifact/trace 归档与保留策略；008 跨会话长期记忆/检索（有真实需求再立项）
- 宪章条款落地台账（2/3/4/6 已随 004 实现并验证；OS 级沙箱 / 无人值守策略仍为后续边界）：`specs/STATUS.md`

> 旧的根目录文件已迁移到 `agent-system/`，避免同一概念出现两个版本。

