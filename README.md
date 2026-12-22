# dig-project

系统思考与 Agent 学习资源入口。

- **Agent System Thinking（主目录）**：`agent-system/README.md`
  - 从概率到系统：`agent-system/00-foundations/system-stack.md`
  - 工具契约：`agent-system/01-contracts/tool-contract.md`
  - 工具契约深挖：`agent-system/02-playbooks/A-tool-contract.md`
  - 学习计划：`agent-system/04-learning/week-01-plan.md`

## 动手（Agent Lab · 003 会话摘要与预算）

- 说明与运行方式：`agent-lab/README.md`
- CLI 入口：`agent-lab/app.py`
- 网页对话界面：`agent-lab/webapp.py`（启动后打开 <http://127.0.0.1:8000>）
- 主循环：`agent-lab/agentlab/loop.py`
- Token 预算：`agent-lab/agentlab/context_budget.py`
- L2b 会话摘要：`agent-lab/agentlab/summaries.py`
- Artifact 存储与回读：`agent-lab/agentlab/artifacts.py`
- 工具与校验：`agent-lab/agentlab/tools/`（5 个声明：read_file / write_file / list_dir / bash / read_tool_result）
- 离线测试：`agent-lab/tests/`
- 一键验证：`scripts\test.cmd`（自动处理 Python 路径、UTF-8 与不写 pyc）
- 运行产物（不入库）：`agent-lab/artifacts/artifacts.db`（完整工具结果与 L2b 摘要/原文快照存档，`result_id` / `summary_id` 回读依赖）、`agent-lab/traces/`（审计 trace，归档保留，不自动删除）

## 架构

- 整体架构：`docs/architecture.md`
- 上下文与工具输出治理（L0–L3、002/003 落地结果与 004+ 候选）：`docs/context-management.md`
- 上下文流转与压缩机制图解（对照网页过程追踪阅读）：`docs/context-flow.md`

## 规格与进度（SDD）

- 工作方式与规则：`specs/README.md`
- Agent 项目约定（新会话自动加载）：`AGENTS.md`
- 项目宪章：`specs/constitution.md`
- 进度看板：`specs/STATUS.md`
- 已完成阶段：`specs/001-minimal-agent/spec.md`、`specs/002-context-governance/spec.md`、`specs/003-context-session-summary/spec.md`
- 最近完成：003 L2b 会话级摘要 + token/窗口预算（done；阶段阐述见同目录 `rationale.md`，验收证据见 `tasks.md` 与 `evidence/e2e-summary.json`）
- 下一阶段候选：004 审批与治理（建议优先）；005 状态持久化与恢复；006 SSE 流式推送；007 artifact/trace 归档与保留策略；008 跨会话长期记忆/检索（有真实需求再立项）
- 宪章条款落地台账（含 2/3/6 延后豁免边界）：`specs/STATUS.md`

> 旧的根目录文件已迁移到 `agent-system/`，避免同一概念出现两个版本。

