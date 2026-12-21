# 第 1 周执行卡：每天 60 分钟，先把 Agent 看明白

> 开始日期：2026-11-19 · 每天 60 分钟 · 总投入约 7 小时
> 本周目标：建立判断力 + 产出 5 份可复用笔记，**不写框架、不追 18 课全看**
> 核心原则：1.5x 播放、每天必须写 5 行、合上材料复述 1 分钟

## 本周只回答 6 个问题

1. Agent 和 workflow 的区别是什么？什么场景不该用 Agent？
2. tool calling、RAG、memory、planning、multi-agent 各自解决什么问题？
3. 一个 Agent 的最小循环长什么样？什么时候停？
4. 怎么判断一个 Agent 变好了？看哪些指标？
5. MCP 是什么？它和 function calling 是什么关系？
6. 成本、延迟、权限、注入攻击，分别在哪一层控制？

答不出这 6 个，不进入第 2 周。

## 每天固定 60 分钟模板

| 时间 | 动作 | 目的 |
|---|---|---|
| 0–5 min | 回看昨天 3 句话 | 防止边学边忘 |
| 5–30 min | 输入第一段：视频/文章 1.5x | 建立地图 |
| 30–35 min | 站起来休息，不看手机 | 恢复注意力 |
| 35–50 min | 输入第二段或看代码/README | 补细节 |
| 50–57 min | 写 5 行概念卡 | 用自己的话压缩 |
| 57–60 min | 合上材料，口头复述 1 分钟 | 检验是否真懂 |

> 如果某天只有 30 分钟：只看当天标了「必看」的那一个视频，笔记压缩成 3 行。不要拖到第二天叠加。

## Day 1：LLM 直觉（先知道模型是什么）

**今日目标**：理解 token、预训练、幻觉、上下文窗口，知道“模型不是数据库”。

- 必看：Karpathy《Intro to Large Language Models》
  - 搜索链接：https://www.youtube.com/results?search_query=andrej+karpathy+intro+to+large+language+models
  - 1.5x 播放，约 40 分钟；看不完就优先看 token、预训练、幻觉、上下文窗口部分
- 60 分钟拆解：
  - 0–40：视频 1.5x
  - 40–52：写 8 条笔记
  - 52–60：用自己的话写 3 句总结
- 产出：`week-01-notes.md` 的 Day 1 部分
- 完成标准：能解释“为什么模型会一本正经地胡说”“为什么上下文不是越大越好”

## Day 2：Agent 全景（知道有哪些模式）

**今日目标**：分清 Agent 与 workflow，记住 4 种 Agentic 设计模式。

- 必看：
  - 微软 L1 Intro to AI Agents：https://youtu.be/3zgm60bXmQk
  - 微软 L3 Agentic Design Patterns：https://youtu.be/m9lM8qqoOEA
- 60 分钟拆解：
  - 0–20：L1 1.5x
  - 20–45：L3 1.5x
  - 45–60：画 4 种模式表（reflection / tool use / planning / multi-agent）
- 产出：4 行表格，每行写“解决什么问题 / 什么时候用 / 失败模式”
- 完成标准：能举一个“应该用 workflow 而不是 Agent”的例子

## Day 3：Tool Use（本周最重要的一课）

**今日目标**：知道工具怎么定义、模型怎么调用、失败怎么处理。

- 必看：
  - 微软 L4 Tool Use：https://youtu.be/vieRiPRx-gI
  - L4 文字版：https://github.com/microsoft/ai-agents-for-beginners/blob/main/04-tool-use/README.md
- 60 分钟拆解：
  - 0–25：L4 视频 1.5x
  - 25–40：只看 README 里的 tool schema 和调用循环，不看全部代码
  - 40–60：写 3 个工具的 JSON Schema
- 3 个工具建议：
  - `search_docs(query, top_k)`：返回文档片段 + 来源
  - `get_ticket(ticket_id)`：返回工单状态 + 历史
  - `calculate(expression)`：只做数学计算
- 每个工具写清：参数、返回、失败情况、是否只读
- 产出：`../03-artifacts/tool-schemas.json`
- 完成标准：能说出“工具描述写得差，会导致模型怎么乱调用”

## Day 4：Agentic RAG（知道检索为什么会坏）

**今日目标**：画出 RAG 全流程，能指出 3 个失败点。

- 必看：
  - 微软 L5 Agentic RAG：https://youtu.be/WcjAARvdL7I
  - L5 文字版：https://github.com/microsoft/ai-agents-for-beginners/blob/main/05-agentic-rag/README.md
- 60 分钟拆解：
  - 0–25：L5 视频 1.5x
  - 25–40：看 README 的 RAG 流程图
  - 40–60：画自己的流程：ingest → chunk → embed → retrieve → rerank → generate → cite
- 产出：`../03-artifacts/rag-flow.md`
  - 流程图
  - 3 个失败点：召回不到、召回了但不相关、生成了但没有引用
  - 每个失败点写“怎么发现、怎么修”
- 完成标准：能解释“RAG 不是把文档塞进 prompt”

## Day 5：生产化 + 上下文工程（知道怎么判断好坏）

**今日目标**：知道上线看哪些指标，知道上下文工程比 prompt 更重要。

- 必看：
  - 微软 L12 Context Engineering：https://youtu.be/F5zqRV7gEag
  - 微软 L10 AI Agents in Production：https://youtu.be/l4TP6IyJxmQ
- 60 分钟拆解：
  - 0–25：L12 1.5x
  - 25–50：L10 1.5x
  - 50–60：写 6 个指标
- 6 个指标：
  - 任务成功率
  - 人工接管率
  - P95 时延
  - 单任务成本
  - 工具错误率
  - 注入攻击拦截率
- 产出：`../03-artifacts/metrics.md`，每个指标写“定义 + 怎么测 + 目标”
- 完成标准：能回答“你怎么证明这个 Agent 值得上线”
- 如果超时：L10 移到 Day 6，L11 只看前 15 分钟

## Day 6：MCP + 中文系统化（把概念连起来）

**今日目标**：搞清 MCP 与 function calling 的关系，用中文教材补齐术语。

- 必看：
  - 微软 L11 Agentic Protocols：https://youtu.be/X-Dh9R3Opn8
  - Datawhale Hello-Agents 第 1 章：https://datawhalechina.github.io/hello-agents/
- 60 分钟拆解：
  - 0–20：L11 1.5x
  - 20–45：Hello-Agents 第 1 章
  - 45–60：写 MCP vs function calling 对比
- 产出：`../03-artifacts/mcp-vs-function-calling.md`
  - MCP 解决什么问题
  - 和 function calling 的分工
  - 一个你所在领域的 MCP server 设想
- 完成标准：能用一句话说清“MCP 是工具接入协议，不是模型”

## Day 7：整理 + 一页全景图（本周最重要的一天）

**今日目标**：把 6 天输入压缩成一页图 + 20 个问题，形成自己的知识结构。

- 必看/选看：
  - Datawhale Hello-Agents 第 4 章（ReAct / Plan-and-Solve / Reflection）：https://datawhalechina.github.io/hello-agents/
  - 只看“经典范式”部分，不跟着写代码
- 60 分钟拆解：
  - 0–30：第 4 章 skim
  - 30–50：画一页 Agent 全景图
  - 50–60：列 20 个问题
- 产出：
  - `../03-artifacts/agent-map.md`
  - `week-01-notes.md` 的“20 个问题”部分
- 全景图建议包含：
  - LLM → Agent（loop + tools + state + stop condition）
  - workflow vs agent
  - RAG / memory / planning / multi-agent
  - MCP / A2A
  - eval / observability / cost / security
- 完成标准：能对着图讲 3 分钟，不看书

## 本周产出清单

- [ ] `week-01-notes.md`：Day 1–7 笔记填完
- [ ] `../03-artifacts/tool-schemas.json`：3 个工具
- [ ] `../03-artifacts/rag-flow.md`：流程图 + 3 个失败点
- [ ] `../03-artifacts/metrics.md`：6 个指标
- [ ] `../03-artifacts/mcp-vs-function-calling.md`：对比 + 领域设想
- [ ] `../03-artifacts/agent-map.md`：一页全景图
- [ ] 20 个问题清单
- [ ] 3 个“我的领域可以做 Agent”的点子

## 周末验收（10 分钟）

合上所有材料，回答：

1. Agent 和 workflow 的区别？各举一个例子。
2. 工具描述为什么会影响模型行为？
3. RAG 最常见的 3 个失败点？
4. 上线看哪 6 个指标？
5. MCP 和 function calling 的关系？
6. 你所在领域最值得做的一个 Agent 是什么？为什么？

有一题卡住，回到对应那天的笔记，不用重看整门课。

## 时间不够时的优先级

- 只有 3 小时：只看 L4（工具）、L5（RAG）、L12（上下文），其余跳过。
- 只有 5 小时：再加 L10（生产）、L11（MCP）。
- 不要为了“看完”而看；宁可少看一节，也要留下 5 行字。

## 下周预告（先不要开始）

第 2 周：不用框架，手写 150 行 agent loop；3 个工具、10 条测试任务、JSON trace。  
本周先把“判断力”建立起来，下周再练“手感”。
