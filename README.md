# dig-project

系统思考与 Agent 学习资源入口。

- **Agent System Thinking（主目录）**：`agent-system/README.md`
  - 从概率到系统：`agent-system/00-foundations/system-stack.md`
  - 工具契约：`agent-system/01-contracts/tool-contract.md`
  - 工具契约深挖：`agent-system/02-playbooks/A-tool-contract.md`
  - 学习计划：`agent-system/04-learning/week-01-plan.md`

## 动手（Agent Lab · 002 上下文治理）

- 说明与运行方式：`agent-lab/README.md`
- CLI 入口：`agent-lab/app.py`
- 网页对话界面：`agent-lab/webapp.py`（启动后打开 <http://127.0.0.1:8000>）
- 主循环：`agent-lab/agentlab/loop.py`
- Artifact 存储与回读：`agent-lab/agentlab/artifacts.py`
- 工具与校验：`agent-lab/agentlab/tools/`（5 个声明：read_file / write_file / list_dir / bash / read_tool_result）
- 离线测试：`agent-lab/tests/`
- 运行产物：`agent-lab/artifacts/artifacts.db`（默认 artifact store）、`agent-lab/traces/`

## 架构

- 整体架构：`docs/architecture.md`
- 上下文与工具输出治理（L0–L3、002 落地结果与 003+ 候选）：`docs/context-management.md`

## 规格与进度（SDD）

- 工作方式与规则：`specs/README.md`
- 项目宪章：`specs/constitution.md`
- 进度看板：`specs/STATUS.md`
- 已完成阶段：`specs/001-minimal-agent/spec.md`、`specs/002-context-governance/spec.md`
- 下一阶段候选：003 会话级摘要 + token 预算（待立项）

> 旧的根目录文件已迁移到 `agent-system/`，避免同一概念出现两个版本。

