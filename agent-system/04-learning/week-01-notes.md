# 第 1 周笔记：Agent 扫盲

> 开始：2026-11-19 · 规则：每天 5 行，不抄课件；合上材料用自己的话写。
> 配套：`week-01-plan.md`

## Day 1：LLM 直觉

- 概念（用一句话解释 LLM）：
- 它解决什么问题：
- 它不能解决什么：
- 失败模式（幻觉/上下文/知识过期）：
- 我的项目怎么用：
- 一句话总结：

## Day 2：Agent 全景

### Agent vs workflow

| | Agent | Workflow |
|---|---|---|
| 谁决定下一步 | | |
| 适合场景 | | |
| 失败风险 | | |
| 我的例子 | | |

### 4 种 Agentic 模式

| 模式 | 解决什么问题 | 何时用 | 失败模式 |
|---|---|---|---|
| Reflection | | | |
| Tool Use | | | |
| Planning | | | |
| Multi-Agent | | | |

## Day 3：Tool Use

### 3 个工具 Schema

粘贴到 `../03-artifacts/tool-schemas.json`，这里写设计理由：

1. `search_docs`
   - 参数：
   - 返回：
   - 失败情况：
   - 是否只读：
2. `get_ticket`
   - 参数：
   - 返回：
   - 失败情况：
   - 是否只读：
3. `calculate`
   - 参数：
   - 返回：
   - 失败情况：
   - 是否只读：

### 工具设计检查

- 工具名是否动词开头、语义明确？
- 参数是否最少、是否有默认值？
- 返回是否裁剪到模型能读的长度？
- 错误是否结构化（code + message + retryable）？
- 写操作是否幂等、是否需要审批？

## Day 4：Agentic RAG

### 流程图（文字版即可）

```
ingest → parse → chunk → embed → index
                                  ↓
query → rewrite → retrieve → rerank → generate → cite
```

### 3 个失败点

| 失败点 | 怎么发现 | 怎么修 |
|---|---|---|
| 召回不到 | | |
| 召回了但不相关 | | |
| 生成了但没有引用 | | |

### 一句话

RAG 不是把文档塞进 prompt，而是：

## Day 5：生产指标

| 指标 | 定义 | 怎么测 | 目标 |
|---|---|---|---|
| 任务成功率 | | | |
| 人工接管率 | | | |
| P95 时延 | | | |
| 单任务成本 | | | |
| 工具错误率 | | | |
| 注入攻击拦截率 | | | |

### 一句话

怎么证明这个 Agent 值得上线：

## Day 6：MCP 与 function calling

- function calling 是什么：
- MCP 是什么：
- 两者关系：
- MCP 解决的最大问题：
- 我所在领域可以暴露的一个 MCP server：

## Day 7：一页全景图

把图放在 `../03-artifacts/agent-map.md`，这里写讲解提纲：

1. LLM 层：
2. Agent 层（loop/tools/state/stop）：
3. 上下文层（RAG/memory/context engineering）：
4. 编排层（workflow/multi-agent）：
5. 协议层（MCP/A2A）：
6. 生产层（eval/observability/cost/security）：

## 20 个问题

> 先写自己的问题，不要抄。下面 8 个是种子，补到 20 个。

1. Agent 和 workflow 的边界到底在哪？
2. 为什么工具描述会影响模型行为？
3. RAG 召回不准，先查哪一层？
4. 什么情况下应该用多 Agent？
5. 如何评测一个 Agent 的“轨迹”而不只是最终答案？
6. MCP 和 function calling 的真实分工是什么？
7. 如何防止检索文档里的 prompt injection？
8. 单任务成本怎么算、怎么降？
9.
10.
11.
12.
13.
14.
15.
16.
17.
18.
19.
20.

## 三个“我的领域可以做 Agent”的点子

1.
2.
3.

每个写一句：谁用、解决什么问题、为什么现在能做。

## 本周复盘

- 最清楚的概念：
- 最模糊的概念：
- 最想动手做的：
- 下周要补的：
- 本周投入时间（实际）：
