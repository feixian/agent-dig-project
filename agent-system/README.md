# Agent System Thinking

> 从概率到系统：把确定性移到边界。

## 为什么有这个目录

这里不是教程合集，也不是资料仓库。它只放一类东西：**把“模型是概率函数”推导成“系统需要哪些契约”的思考**。

判断一篇文档该不该进来，只问三个问题：

1. 它是否解释了一个“模型缺什么”的缺口？
2. 它是否给出了一个可验证的契约或失败模式？
3. 它是否能指向一个具体产物（schema、matrix、ADR、eval set）？

三个都答不上，就不放进来。

## 一页地图

```
L5 运营     cost / latency / SLO / versioning
L4 治理     scope / approval / audit
L3 证据     trace / eval / regression
L2 控制     state machine / checkpoint / retry
L1 接口     context + tools
L0 模型     P(token | context)
```

每一层回答一个问题：

- L1：模型看到什么、能做什么？
- L2：下一步谁决定、什么时候停、挂了怎么恢复？
- L3：怎么知道它做对了？
- L4：谁允许它做、出了事谁负责？
- L5：跑得起吗、改得动吗？

## 五层栈与文档

| 层 | 核心问题 | 契约 | Playbook | 证据 | 状态 |
|---|---|---|---|---|---|
| L0 模型 | 它能生成什么 | — | — | — | 外部 |
| L1 接口 | 看到什么/能做什么 | `01-contracts/tool-contract.md` | `02-playbooks/A-tool-contract.md` | `03-artifacts/tool-schemas.json` | v0.1 |
| L1 接口 | 上下文怎么给 | 计划中（context-contract） | 计划中（B） | — | planned |
| L2 控制 | 谁决定下一步/怎么恢复 | 计划中（state-contract） | 计划中（C） | — | planned |
| L3 证据 | 怎么知道做对了 | 计划中（evaluation-contract） | 计划中 | — | planned |
| L4 治理 | 谁允许/谁负责 | 计划中（governance-contract） | 计划中 | — | planned |
| L5 运营 | 成本/延迟/版本 | 计划中（ops-contract） | 计划中 | — | planned |

## 阅读顺序

1. `00-foundations/system-stack.md`：先看整体栈，知道每层补哪个缺口。
2. `00-foundations/why-tool-contract.md`：为什么工具契约必然膨胀成这么多问题。
3. `01-contracts/tool-contract.md`：工具契约的条款与不变量。
4. `02-playbooks/A-tool-contract.md`：2 小时怎么练。
5. `03-artifacts/tool-schemas.json` + `03-artifacts/tool-contract-workbench.md`：落地产物。
6. 之后按 B（上下文）→ C（状态机）→ 评测 → 治理 推进。

## 如果你在问

| 你在问 | 读这篇 |
|---|---|
| 工具契约为什么存在？ | `00-foundations/why-tool-contract.md` |
| 从概率到系统还差哪些层？ | `00-foundations/system-stack.md` |
| 工具应该怎么设计？ | `01-contracts/tool-contract.md` + `02-playbooks/A-tool-contract.md` |
| 上下文、状态、记忆有什么区别？ | `00-foundations/glossary.md` |
| 可观测和评测有什么区别？ | `00-foundations/glossary.md` |
| 权限、guardrail、审批、审计怎么分？ | `00-foundations/glossary.md` |
| 怎么开始练？ | `04-learning/week-01-plan.md` 或 `02-playbooks/A-tool-contract.md` |

## 目录约定

| 目录 | 放什么 | 不放什么 |
|---|---|---|
| `00-foundations` | 第一性原理、系统栈、术语 | 操作步骤、项目日志 |
| `01-contracts` | “必须为真”的条款、不变量、接口 | 教程、代码实现 |
| `02-playbooks` | 练习单、检查清单、时间盒 | 重复抄契约 |
| `03-artifacts` | schema、failure matrix、ADR、eval set | 纯理论 |
| `04-learning` | 学习计划、资源清单、笔记 | 长期 canonical 结论 |
| `03-artifacts/adr` | 结构性决策记录 | 日常笔记 |

## 演化规则

1. **类型优先，主题后置**：按文档类型分目录，不按“上下文/状态/工具”分文件夹；主题放在 README 的地图里。
2. **一个概念只有一个 canonical doc**：其他文档只链接，不复制。复制是文档腐烂的起点。
3. **每篇文档带 frontmatter**：id、status、version、last_reviewed、related。
4. **结构性变更写 ADR**：例如“为什么用状态机而不是自由 ReAct”“为什么重试放编排层”。
5. **按里程碑 review，不按黄历 review**：每完成一个项目阶段，删/并/改一次；没有新证据就不新增文档。
6. **删除与合并优先于新增**：文档数量不是资产，可验证的契约才是。
7. **文档必须能指向证据**：schema、failure matrix、eval 结果、trace、ADR；指不到就还是笔记。

## Frontmatter 模板

```
---
id: C-TC
title: Tool Contract
status: draft        # seed | draft | stable | deprecated
version: 0.1
last_reviewed: 2026-12-08
related: [F-WHY, P-A, A-SCHEMA]
---
```

## 当前版本

- v0：地图 + 工具契约（why / contract / playbook / artifact）
- v1：上下文契约 + 状态契约
- v2：评测契约 + 治理契约
- v3：真实项目实例 + 失败注入报告

## 变更记录

见 `CHANGELOG.md`。
