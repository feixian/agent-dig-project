# specs · SDD 工作区

本项目按 SDD（Spec-Driven Development，规格驱动开发）推进：先写清「要什么 + 怎么验收」，再定「怎么做」，拆成带验收的任务，最后逐条实现并留下证据。

## 目录

    specs/
    ├─ constitution.md       # 项目宪章：跨阶段不变的硬约束
    ├─ STATUS.md             # 进度看板：唯一进度来源
    ├─ 000-template/         # 新阶段模板（rationale / spec / plan / tasks）
    ├─ 001-minimal-agent/    # 已归档（done）
    ├─ 002-context-governance/ # 已归档（done）
    ├─ 003-context-session-summary/ # 已归档（done）
    └─ 004-approval-governance/ # 当前阶段（in_progress：实现与验证完成，待验收）
       ├─ rationale.md       # 阶段阐述（Why / 设计思考点 / 取舍 / 边界）
       ├─ spec.md            # 要什么（不写实现）
       ├─ plan.md            # 怎么做（模块 / 接口 / 风险）
       ├─ tasks.md           # 任务清单与验证证据
       └─ evidence/          # 脱敏验收证据

## 阶段状态机

    todo → spec_draft → spec_approved → plan_approved → in_progress → done

| 状态 | 进入条件 | 谁确认 |
|---|---|---|
| spec_draft | 写出 spec，open questions 列出 | — |
| spec_approved | open questions 有答案，验收标准可验证 | 你 |
| plan_approved | 技术方案 / 文件清单 / 任务拆分确认 | 你 |
| in_progress | 按 tasks 顺序实现，逐条勾 | — |
| done | tasks 全 [x] + 验收标准逐条有证据 | 你验收 |

## 推进规则（避免混乱）

1. **先 spec 后代码**：spec 没 approved 不写这一阶段的代码。
2. **一次只推进一个阶段**：上一阶段 done 才开下一阶段的 spec。
3. **一个阶段一个文件夹**：不跨阶段混改；下一阶段要的缝写进本阶段 plan。
4. **任务带验收**：tasks.md 每条任务都有「怎么算做完」。
5. **进度只在 STATUS.md 改**：开工标 in_progress，收工勾 tasks 并写证据。
6. **变更走回写**：发现 spec 错了 → 先改 spec → 确认 → 改 plan/tasks → 再写代码。
7. **没有证据不算 done**：验证命令的输出 / 断言 / 现象写进 tasks.md。
8. **每阶段必须有 rationale.md**：在 spec 立项时同步写清 Why（问题、设计思考点、取舍、明确不做与边界）；后续关键决策或边界变化要回写并记变更记录；spec / plan / tasks / STATUS 与设计笔记链接它，不把 Why 只留在聊天记录里。
9. **阶段文档三件套**：`rationale.md`（Why）+ `spec.md`（What）+ `plan.md / tasks.md`（How）；模板见 `specs/000-template/`，项目级约定见根目录 `AGENTS.md`。
10. **探索与承诺分离**：头脑风暴、市场调研、对比评估、机制推导属于探索，写入 `docs/` 设计笔记（标注非正式，不替代 spec / STATUS），不得提前写进 `specs/<阶段>/` 或据此开工；只有改变阶段顺序、范围、边界或验收标准的结论，才回写 `specs/STATUS.md`（进度 / 候选）或对应阶段 `rationale.md`（Why）。候选编号与排期以 STATUS 为准，设计笔记里的 backlog 不等于正式候选。

### 探索内容放哪

| 内容性质 | 落点 |
|---|---|
| 纯头脑风暴 / 中间推导，没有结论 | 留在讨论即可；有沉淀价值再整理进 `docs/` |
| 市场调研 / 机制认知 / 对标评估 / 机制推导 | `docs/` 设计笔记（明确标注非正式、不替代 spec 与 STATUS） |
| 改变阶段顺序 / 范围 / 边界 / 验收标准 | 回写 `specs/STATUS.md`；立项后写进该阶段 `rationale.md` 的 Why |
| 某阶段正式要什么、怎么验收 | 只有该阶段立项时才写进 `specs/<阶段>/`；spec 可链接 docs，不复制 docs |

