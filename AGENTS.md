# Agent 工作约定（项目级）

本仓库按 SDD（规格驱动开发）推进。开始工作前先读 `specs/STATUS.md` 与 `specs/README.md`，再读当前阶段目录下的文档。

## 每阶段必须遵守

1. **先 spec 后代码**：`spec.md` 未 approved 前不写本阶段实现代码；已有 done 阶段的行为不要回退。
2. **每个阶段同时维护三类文档**，放在 `specs/<阶段号>-<名称>/`：
   - `rationale.md`：**Why**——要解决的问题、背景缺口、核心设计思考点、为什么不选其他做法、明确不解决的问题与阶段边界；
   - `spec.md`：**What**——范围、可验证验收标准、Open Questions；
   - `plan.md` / `tasks.md`：**How**——spec approved 后编写；tasks 逐条带验收方式与证据。
3. **Why 必须落盘**：阶段讨论形成关键设计决策、取舍、边界或豁免时，及时写入该阶段 `rationale.md` 并记变更记录，不能只留在聊天记录里；`spec.md`、`STATUS.md` 与设计笔记应链接到它（一个概念一个 canonical 文档，只链接不复制）。
4. **进度唯一来源**：只在 `specs/STATUS.md` 更新阶段状态与下一步；候选编号与口径以 STATUS 为准；标 `done` 必须有可复现的验证证据，`tasks.md` 中不得留下未解释的 `[~]` 或 `[!]`。
5. **宪章与豁免**：硬约束见 `specs/constitution.md`；条款落地状态、延后豁免边界与目标阶段见 STATUS 的「宪章条款落地台账」，不得静默绕过或把豁免当默认。
6. **运行产物与敏感信息**：`agent-lab/traces/`、`agent-lab/artifacts/`、`.env*`、`.codex/`、`__pycache__/`、`roles.txt` 不进入 Git；提交前检查 `git status`，不要把真实 API Key、Token、个人邮箱或内网地址写进仓库。
7. **验证方式**：优先运行 `scripts\test.cmd`；Windows 下使用 cmd 兼容命令并设置 UTF-8（详见 `agent-lab/README.md` 与 `specs/002-context-governance/tasks.md`）。新阶段新增验收测试后，必须更新 tasks.md 中的实际命令与输出摘要。
8. **探索与承诺分离**：头脑风暴、市场调研、对标等探索内容写入 `docs/` 设计笔记，不写进 `specs/`、不提前起下一阶段目录；只有改变阶段顺序、范围、边界或验收标准的结论才回写 `specs/STATUS.md` 或对应阶段 `rationale.md`。候选编号与排期以 STATUS 为准，设计笔记里的 backlog 不等于正式候选；细则见 `specs/README.md` 推进规则第 10 条。
9. **文档维护**：新增、移动或归档 `docs/` 文档前先读 `docs/README.md`；按职责和领域放置，同步文档索引与全仓链接，并运行 `scripts\check_docs.cmd` 验证。

