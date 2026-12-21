# 从 5 年工程经验到 Agent 应用负责人：3 个月跃迁计划

> 版本：2026-11-18 · 假设每周投入 15–20 小时 · 目标：能独立交付中等复杂度 Agent 应用，并通过国内/海外中高级 AI 应用工程师面试
> 仓库数据为 2026-11-18 GitHub API 快照；框架迭代快，选型看“问题”，不看“热度”。

## 0. 先给结论

1. 3 个月能做到：**独立负责一个中等复杂度 Agent 应用的端到端交付**（需求 → 原型 → 评测 → 上线 → 迭代），并具备面试中高级 Agent 应用岗的能力。
2. 3 个月做不到：**研究级算法能力**或“大厂 Agent 专家”标签。真正的“高阶”需要 1–2 个真实生产项目 + 6–12 个月。你的目标应该是“用高阶思维做一个能讲深的产品”，而不是“学完所有框架”。
3. 你最大的优势不是算法，而是 5 年工程经验：状态管理、异常处理、并发、部署、调试、权限。Agent 应用 70% 是软件工程问题，30% 是模型边界问题。
4. 不要补机器学习数学。把时间花在：**上下文工程、工具设计、编排与状态、评测、可观测、安全与成本**。
5. 市场已经从“会调 API 做 Demo”转向“能把不确定系统做稳”。面试官只关心三件事：**你上线过吗？你怎么证明它变好了？出事你怎么兜底？**

## 1. 市场在招什么人

### 1.1 四类岗位

| 类型 | 典型 title | 核心要求 | 适合谁 |
|---|---|---|---|
| Agent 应用工程师 | Agent 开发 / AI 应用工程师 / LLM 应用开发 | Python/TS、工具调用、RAG、工作流、后端 | 你，主攻 |
| AI 平台/基础设施 | AI Platform / LLM Infra | 网关、评测、可观测、沙箱、模型服务、K8s | 后端/分布式强的 |
| 行业解决方案 | AI 解决方案 / 交付工程师 | Dify/Coze/RAGFlow、私有化、客户交付 | 懂行业、能沟通交付 |
| Agent 产品/全栈 | AI Product Engineer | 前端 + 后端 + 产品感，快速试错 | 想进创业公司 |

### 1.2 JD 高频词（真实岗位样本）

2026-11 HN 招聘帖里，Agent 岗的共性要求：

- Python（FastAPI/Flask）+ TypeScript（Next.js/React）
- OpenAI/Anthropic/Gemini SDK，**MCP server 开发**
- Postgres/pgvector、RAG、tool-calling agents
- LangGraph/LangChain、LangSmith、云平台、Docker/K8s
- “production-grade AI agents at enterprise scale”（Adobe 2026-03 招聘帖）
- 5+ 年后端/AI 工程经验；multi-agent、data labeling、synthetic data 是加分项

国内 JD 还常见：

- Dify / Coze / RAGFlow / FastGPT 工作流
- 私有化部署、信创、数据不出域
- 提示词工程、知识库、意图识别、多轮对话
- Java/Python 后端、微服务、MySQL/Redis/ES

> 注意：JD 写“熟悉 LangChain”不等于考 API；面试会问“为什么用图而不是链”“什么时候不用多 agent”“怎么评测”。

### 1.3 供需错配

- 过剩：会写 prompt、会搭 chatbot、会调 API 的人。
- 稀缺：能定义评测集、能定位 RAG/工具/编排的失败、能控制成本与延迟、能做权限与审计的人。
- 2026 年的明显趋势：
  - **多 Agent 退潮，单 Agent + 强工具 + 可控 workflow 成为生产默认**。多 agent 只在任务可并行、上下文必须隔离、或需要不同权限域时使用。
  - **MCP 成为工具接入标准**，A2A 用于 agent 互操作；会用协议比会某个框架更保值。
  - **评测与可观测从“加分项”变成“必选项”**：Langfuse/Phoenix/LangSmith + DeepEval/Ragas/promptfoo。
  - **Harness 工程**（给模型一个可恢复、可验证的执行环境）比 prompt 技巧更值钱：OpenHands、SWE-agent、browser-use、deepagents。
  - 企业从 POC 转向生产：更关心 ROI、稳定性、私有化、安全合规。

## 2. 你的起点与差异化

### 2.1 优势/短板

优势：

- 5 年工程经验 → 能写出可维护、可部署、可调试的系统；这是很多“AI 培训班”学员没有的。
- 懂异常、状态、并发、日志、权限 → 正好是 Agent 生产化的核心。
- 如果有行业背景（工业、船舶、金融、客服、运维），领域知识是护城河。

短板：

- 不熟悉 LLM 的不确定性：同样输入输出不同、工具会失败、检索会漏。
- 缺少“评测驱动”的习惯：工程界习惯单元测试，Agent 需要数据集 + 评分器 + 回归。
- 可能缺少 Python 生态/前端/云部署经验。

### 2.2 如果你有 C++/Qt/工业软件背景（强烈建议走这条）

不要和算法背景的人卷“通用 Agent”。做 **领域 Agent + 可靠性**：

- 把现有系统的能力（日志查询、协议解析、设备状态、工单 API）封装成 **MCP tools**。
- 做“告警根因分析 / 工单处置 / 设备手册问答”Agent。
- 优势：你懂数据、懂现场约束、懂离线/私有化；这些是纯互联网背景的人补不上的。
- 面试故事：“我用 Agent 把 5 年积累的领域系统接上了模型，而不是从零做一个聊天机器人。”

### 2.3 算法要补到什么程度

- 必须懂：token/上下文窗口、embedding/余弦相似度、temperature/top_p、结构化输出、function calling 的 JSON schema、RAG 的召回/排序、评测的准确率/召回率。
- 选懂：Transformer 注意力直觉、LoRA/微调概念、量化/推理显存。
- 不用懂：反向传播推导、CUDA、分布式训练、论文复现。
- 补法：2–4 小时看可视化材料，在项目里用一次；不要花 2 个月上课。

## 3. “高阶”能力模型

### 3.1 三个层级

| 层级 | 能力 | 3 个月目标 |
|---|---|---|
| L1 会用 | 调 API、写 prompt、搭 RAG demo | 第 2 周达到 |
| L2 能交付 | 上线、评测、成本、权限、可观测 | 第 10 周达到 |
| L3 能负责 | 定义问题、选型、定规范、处理事故、算 ROI | 用作品体现，入职后 6–12 个月补齐 |

### 3.2 四层技能

**L1 基础**

- LLM API、token/计费、流式、结构化输出（Pydantic/JSON Schema）
- function calling / tool use
- embedding、向量检索、chunk、rerank
- prompt 不是“咒语”，是上下文组织

**L2 应用**

- 手写 agent loop（ReAct：reason → act → observe）
- workflow vs agent 的边界
- 多 agent 的适用条件
- 短期/长期记忆
- MCP（tools/resources/prompts）
- HITL（中断、审批、恢复）
- sandbox / browser use / computer use

**L3 工程**

- eval dataset、LLM-as-judge、trajectory eval、回归门禁
- trace/span、token/成本/延迟监控
- 重试、超时、限流、降级、缓存、幂等
- 权限最小化、prompt injection 防护、审计
- FastAPI + Postgres/pgvector + Redis + Docker + CI
- durable execution（Temporal/队列/checkpoint）

**L4 业务**

- 任务选择：什么值得用 Agent
- 指标：成功率、人工接管率、单任务成本、P95 时延
- 灰度、回滚、运营、SLA

## 4. 技术选型：一套就够

| 层 | 选择 | 理由 |
|---|---|---|
| 语言 | Python 3.11+ | 生态最全；你的 C++ 经验不影响 |
| 包管理 | uv | 快、锁依赖 |
| API | FastAPI | 异步、SSE、生态好 |
| 主框架 | LangGraph | 显式状态机、checkpoint、interrupt，面试最抗问 |
| 备选框架 | OpenAI Agents SDK | handoff/guardrail/tracing 设计干净，读源码 |
| 低代码 | Dify（国内部署） | 国内 JD 高频；理解工作流/知识库产品形态 |
| 数据库 | Postgres + pgvector | 一套搞定业务数据 + 向量；别一上来上 Milvus |
| 缓存/队列 | Redis | 限流、缓存、任务队列 |
| 可观测 | Langfuse（自托管） | 开源、trace/eval/成本一体 |
| 评测 | DeepEval + promptfoo | 单测式评测 + 红队 |
| 沙箱 | Docker / E2B | 代码执行安全 |
| 网关 | LiteLLM | 多模型路由、成本统计、fallback |
| 部署 | Docker Compose + 一台云主机 | 先跑通，再谈 K8s |

**不要**：同时学 LangChain/LangGraph/CrewAI/AutoGen/ADK/LlamaIndex。选一个主框架，其他只看设计思想。

## 5. 12 周执行表

> 每周 15–20h：工作日 1.5h × 5 + 周末 8h。少于 10h/周就把周期拉长到 5 个月，不要压缩项目深度。

### 第 0 周（3 天）：准备

- 建 GitHub 仓库、README、Issue 看板
- 申请 1–2 个模型 API（DeepSeek/Qwen/GLM + 一个 OpenAI 兼容）
- 预算：3 个月 API ¥300–800，云主机 ¥50–100/月
- 产出：`hello-agent`：**不用框架**，150 行手写 tool loop

验收：能解释 messages、tool_calls、observation、max_steps、token 计费。

### 第 1 周：LLM 应用基础

- 学习：structured output、tool calling、streaming、错误处理
- 交付：CLI「会议纪要 → 行动项」，Pydantic 校验 + 重试 + 成本日志
- 验收：10 条输入，JSON 合法率 100%；能说出 3 种失败模式

### 第 2 周：手写 Agent Loop

- 学习：ReAct、工具注册、错误分类、步数/预算上限
- 交付：文件/日志分析 Agent，3 个工具，20 条任务基线
- 验收：成功率有数字；能画出 loop 状态图；知道死循环怎么停

### 第 3–4 周：RAG 与上下文工程

- 学习：解析、chunk、hybrid search、rerank、引用、拒答
- 交付：知识库服务 `/ask`，50 条 QA 评测集
- 验收：recall@5、faithfulness、引用准确率有基线；失败案例分类表

### 第 5–6 周：编排、状态、HITL、MCP

- 学习：LangGraph StateGraph、checkpoint、interrupt/resume、subgraph；MCP server
- 交付：工单处置 Agent（plan → retrieve → act → approve → resume）
- 验收：**杀进程后能恢复**；MCP 暴露 2 个真实工具；状态图 + ADR

### 第 7–8 周：评测、可观测、安全

- 学习：Langfuse trace、LLM-as-judge、trajectory eval、红队
- 交付：评测面板 + 20 条攻击样例 + 前后对比
- 验收：每个节点有耗时/成本；注入攻击拦截率有数字；最小权限清单

### 第 9–10 周：产品化与部署

- 学习：FastAPI 异步/SSE、鉴权、限流、幂等、队列、Docker、CI
- 交付：公网 demo + 3 分钟视频 + 架构图 + runbook
- 验收：陌生人 5 分钟能跑起来；P95 时延/单任务成本有报表

### 第 11 周：作品打磨与技术写作

- 交付：中英 README（问题/架构/决策/评测/失败案例/成本/限制）
- 交付：2 篇文章（为什么不用多 agent；如何评测 Agent）
- 验收：面试官能在 5 分钟内看懂你的项目价值

### 第 12 周：面试冲刺

- 10 道系统设计 + 30 道项目深挖 + 20 道基础题
- 3 分钟项目 pitch，录音回放
- 投 20–30 个精准岗位；记录每次被问倒的问题
- 验收：能白板画架构并讲清失败模式；能扛 45 分钟深挖

## 6. 旗舰项目：OpsPilot（建议）

### 6.1 问题

值班工程师收到告警/工单，需要查手册、查监控、判断影响、给出处置建议；低风险操作可自动执行，高风险必须人工审批。

### 6.2 架构

```
Alert/Ticket
   │
   ▼
FastAPI (auth / rate limit / idempotency / SSE)
   │
   ▼
LangGraph Orchestrator
   intake → classify → retrieve → plan → act
        → risk_gate → human_approval → execute → verify → summarize
   │            │
   │            ├── MCP: runbook_search
   │            ├── MCP: metrics_query (mock)
   │            ├── MCP: ticket_api
   │            └── MCP: sandbox_exec (allowlist)
   ▼
Postgres (state/checkpoint/tickets/eval) + pgvector
Redis (queue/cache)
Langfuse (trace/cost/latency)
```

### 6.3 关键设计（面试要讲）

- **为什么用状态机而不是自由 ReAct**：可审计、可恢复、可测试；高风险步骤强制审批。
- **工具设计**：只读默认；写操作幂等键；返回结果裁剪到 2KB；错误信息结构化；每个工具声明权限域。
- **上下文工程**：检索结果带来源和置信度；按 token 预算裁剪；历史对话摘要；工具输出只保留结论 + 引用。
- **HITL**：`interrupt` 保存状态 → 审批 → `resume`；审批超时降级；审批记录审计。
- **失败兜底**：工具超时 → 重试/降级；模型输出不合法 → repair/重问；置信度低 → 转人工；预算超限 → 停止并总结。
- **安全**：最小权限、allowlist、sandbox、PII 脱敏、检索内容视为不可信输入、审计日志。
- **评测**：60 条场景（含 20 条对抗），组件级 + 轨迹级 + 结果级。
- **成本**：小模型分类/摘要，大模型规划；缓存；并行工具；上下文压缩。

### 6.4 评测设计

| 维度 | 指标 | 目标 |
|---|---|---|
| 检索 | recall@5、MRR、引用准确率 | 有基线并逐版提升 |
| 工具 | 选择准确率、参数正确率、多余调用率 | >90% / >85% / <10% |
| 轨迹 | 步数、禁止动作率、审批合规率 | 0 次越权 |
| 结果 | 任务成功率、人工接管率、解决时长 | 用真实数据 |
| 安全 | 注入拦截率、PII 泄露数 | 0 泄露 |
| 运维 | 单任务成本、P95 时延、错误率 | 有预算和报警 |

> README 里不要写“效果很好”，写“n=120，成功率 91%，单任务 ¥0.3，P95 12s，失败案例 9 类”。数字必须真实可复现。

### 6.5 备选项目

- **RepoFix（代码修复 Agent）**：issue → 复现 → patch → 测试 → PR；E2B/Docker 沙箱；SWE-bench-lite 子集。最难但最亮眼，适合作品集王牌。
- **Deep Research Agent**：多源检索、引用、冲突处理、长报告。同质化严重，除非你有独特数据源。
- **领域知识助手**：如果不想做运维，换成金融/医疗/工业文档，但必须加权限、评测、审计，否则就是烂大街 RAG。

## 7. GitHub 资源清单

> stars 为 2026-11-18 API 快照，仅表示社区关注度，不代表适合你。优先级：P0 必读/必用，P1 选读，P2 了解。
> 活跃度观察：LangGraph、OpenAI Agents SDK、MCP、Dify、RAGFlow 在 2026-11 仍日更；`12-factor-agents` 最后更新 2025-09，但原则仍适用；MetaGPT（2026-01）、Qwen-Agent（2026-03）、Coze Studio（2026-07）更新放缓，选型时注意。

### 7.1 方法论（先读，不要先写代码）

| 资源 | 用途 | 优先级 |
|---|---|---|
| Anthropic《Building effective agents》 | workflow vs agent、5 种模式 | P0 |
| OpenAI《A practical guide to building agents》 | agent 设计、guardrails、eval | P0 |
| humanlayer/12-factor-agents（27.3k） | 生产级 agent 的 12 条原则 | P0 |
| OWASP LLM Top 10 | 注入、越权、数据泄露 | P0 |

### 7.2 框架与编排

| 仓库 | stars | 怎么用 |
|---|---|---|
| langchain-ai/langgraph | 45.1k | 主框架；重点读 persistence、HITL、subgraph |
| openai/openai-agents-python | 30.7k | 读 handoff/guardrail/session/tracing 源码 |
| microsoft/autogen | 61.9k | 只看多 agent 设计；注意正在并入 Microsoft Agent Framework |
| crewAIInc/crewAI | 61.1k | 看角色化编排的产品化思路，不必深学 |
| google/adk-python | 22.3k | 看 Google 的 agent 工程化抽象 |
| pydantic/pydantic-ai | 21.3k | 类型安全 agent，适合后端工程师 |
| huggingface/smolagents | 30.4k | 极简实现，适合读源码理解 loop |
| langchain-ai/deepagents | 31.4k | “batteries-included harness”，看生产级 harness 设计 |
| openai/swarm | 22.1k | 已偏教学/被 Agents SDK 取代，别用于生产 |

### 7.3 协议与工具

| 仓库 | stars | 怎么用 |
|---|---|---|
| modelcontextprotocol/python-sdk | 24.9k | 自己写一个 MCP server |
| modelcontextprotocol/servers | 92.1k | 看官方 server 实现与工具定义 |
| a2aproject/A2A | 26.6k | 了解 agent 互操作，不必一开始用 |
| browser-use/browser-use | 121.4k | 浏览器 agent 参考；注意稳定性与成本 |
| browserbase/stagehand | 26.1k | 结构化网页操作 SDK |
| e2b-dev/E2B | 14.9k | 代码执行沙箱 |

### 7.4 RAG 与记忆

| 仓库 | stars | 怎么用 |
|---|---|---|
| infiniflow/ragflow | 94.4k | 国内 RAG 平台；部署后读检索链路 |
| microsoft/graphrag | 36.7k | 图谱 RAG，选读 |
| getzep/graphiti | 32.9k | 时序知识图谱记忆 |
| mem0ai/mem0 | 69.2k | 长期记忆层，先理解再做 |
| run-llama/llama_index | 52.9k | 文档处理/检索抽象，按需查 |
| deepset-ai/haystack | 27.0k | 生产级 RAG 编排，选读 |

### 7.5 评测与可观测

| 仓库 | stars | 怎么用 |
|---|---|---|
| langfuse/langfuse | 37.6k | 自托管，接 5 个 span |
| Arize-ai/phoenix | 12.3k | 另一套 trace/eval，二选一 |
| promptfoo/promptfoo | 27.4k | 红队 + prompt/agent 回归 |
| confident-ai/deepeval | 19.5k | 写 3 个自定义 metric |
| explodinggradients/ragas | 16.4k | RAG 指标，理解公式 |
| traceloop/openllmetry | 7.5k | OpenTelemetry 接入 |

### 7.6 参考实现（读架构，不要照抄）

| 仓库 | stars | 看什么 |
|---|---|---|
| All-Hands-AI/OpenHands | 93.7k | 沙箱、工具、事件流、状态 |
| SWE-agent/SWE-agent | 20.8k | 代码修复 agent 的 harness |
| langchain-ai/open_deep_research | — | 研究型 agent 的编排 |
| assafelovic/gpt-researcher | — | 报告生成、引用 |
| langgenius/dify | 161.4k | 国内工作流/知识库产品形态 |
| labring/FastGPT | 30.1k | 国内知识库平台 |
| coze-dev/coze-studio | 21.8k | 字节 Coze 开源版；国内 JD 相关 |
| QwenLM/Qwen-Agent | 17.3k | Qwen 工具调用/Agent 示例 |
| modelscope/agentscope | — | 阿里多 agent 框架，国内选读 |

### 7.7 基础设施

| 仓库 | stars | 用途 |
|---|---|---|
| BerriAI/litellm | 63.5k | 多模型网关、成本、fallback |
| temporalio/temporal | 24.5k | durable execution，长任务必备 |
| humanlayer/humanlayer | 12.9k | HITL/审批 |
| vllm-project/vllm | 97.1k | 私有化推理；第 8 周后再看 |

### 7.8 Awesome 列表（用来查漏，不要当课程）

- e2b-dev/awesome-ai-agents（31.0k）
- kaushikb11/awesome-llm-agents（1.6k）

> 阅读策略：每个仓库只读 3 样东西——README 的架构图、一个核心源文件、一个示例。不要 clone 下来从第一行读。

## 8. 面试准备

### 8.1 简历写法

不要写：

- “熟悉 LangChain、RAG、Prompt Engineering”
- “使用 GPT-4 搭建知识库问答”

要写：

- “设计并实现基于 LangGraph 的工单处置 Agent，覆盖 6 类工单、12 个 MCP 工具；任务成功率 91%（n=120），人工接管率 18%，单任务成本 ¥0.3。”
- “构建 200 条离线评测集与 CI 回归门禁，模型/prompt 变更回归拦截率 85%，平均排障时间 2h→20min。”
- “将现有 C++/Qt 系统能力封装为 8 个 MCP 工具，复用领域 API，交付周期缩短 40%。”

### 8.2 高频题（按组准备）

**概念**

1. Agent 和 workflow 的区别？什么时候不该用 Agent？
2. 多 Agent 什么时候必要？失败模式是什么？
3. MCP 和 function calling 的关系？
4. 长上下文、RAG、微调怎么选？
5. 什么是 context engineering？和 prompt engineering 的区别？

**设计**

6. 设计一个退款/客服 Agent，要求可审计、可回滚。
7. 设计一个代码修复 Agent，如何保证不改坏代码？
8. 设计一个企业知识库问答，如何做权限隔离？
9. 设计一个长任务 Agent，进程重启后如何恢复？
10. 如何做多租户、限流、成本核算？

**排障**

11. RAG 召回不准，怎么分层排查？
12. Agent 死循环/重复调用工具怎么办？
13. 工具超时/返回脏数据怎么办？
14. 模型升级后效果回退，怎么发现？
15. 用户说“昨天还好好的”，你怎么定位？

**评测与安全**

16. 如何评测 Agent？离线/在线、组件/轨迹/结果。
17. LLM-as-judge 的偏差怎么处理？
18. Prompt injection 有哪些入口？怎么防？
19. 如何做 HITL？审批超时怎么办？
20. 如何证明你的 Agent 值得上线（ROI）？

### 8.3 答题框架

> 澄清目标与约束 → 任务拆解 → 上下文与工具 → 编排与状态 → 失败模式 → 评测指标 → 上线/成本/安全

每个回答至少带一个你项目里的真实数字或失败案例。没有数字，就用“我会先测什么、怎么定基线”。

### 8.4 项目 pitch（3 分钟）

1. 谁的问题、多痛、现在怎么做（30s）
2. 为什么适合 Agent、为什么不是 workflow（30s）
3. 架构图 + 一个关键决策（60s）
4. 评测结果 + 一个失败案例 + 怎么修（45s）
5. 成本/延迟/安全 + 下一步（15s）

### 8.5 投递策略

- 优先：Agent 开发、AI 应用工程师、LLM 应用后端。
- 次优：AI 解决方案/交付（如果你喜欢客户现场）。
- 避坑：纯 prompt 工程师、AI 训练师、数据标注管理。
- 渠道：BOSS/拉勾/猎聘 + 前同事内推 + GitHub/开源群。
- 简历 1 页，项目占 50%；每个项目 3 条：问题/方案/指标。
- 面试前查公司技术栈，准备一个“我能为你们做什么”的 5 分钟方案。

## 9. 常见坑

1. **教程地狱**：看完 10 个框架不如手写一个 loop。
2. **只做 Demo 不做评测**：面试一问“怎么证明有效”就露馅。
3. **迷信多 Agent**：大多数生产场景一个 agent + 工具 + 状态机更稳。
4. **一上来微调/本地大模型**：先把 API + RAG + 评测跑通。
5. **没有权限与审计**：企业场景一票否决。
6. **虚构指标**：面试官会让你复现。
7. **只写 prompt 不写后端**：Agent 工程师首先是工程师。
8. **追新框架**：每周都有新仓库，追问题不要追热度。
9. **不做失败分析**：你的失败案例库比成功案例更值钱。
10. **脱产赌 3 个月**：除非经济允许，边工作边做更稳，且能讲业务落地。

## 10. 三个月验收清单

- [ ] 能手写 200 行以内的 agent loop，并解释每一步
- [ ] 能白板画出 LangGraph 状态机、checkpoint、HITL 流程
- [ ] 能设计 50–200 条评测集，定义组件/轨迹/结果指标
- [ ] 能定位 RAG 失败在哪一层（解析/切块/召回/排序/生成/引用）
- [ ] 能说清 MCP、A2A、function calling 的区别与适用场景
- [ ] 能做出“杀进程可恢复”的长任务
- [ ] 能列出 prompt injection 的 5 个入口和对应防护
- [ ] 能算出单任务成本与 P95 时延，并做优化
- [ ] 有 1 个公网 demo + 1 个开源组件 + 2 篇技术文章
- [ ] 能扛住 45 分钟项目深挖，回答里带真实数字

## 11. 每周节奏模板

| 时间 | 内容 |
|---|---|
| 周一–周五 1.5h | 1h 读文档/写代码，0.5h 记笔记（只记“为什么”） |
| 周六 5h | 主项目开发，必须有一个可演示增量 |
| 周日 3h | 评测/写 README/复盘失败案例 |
| 每周日 30min | 更新 Issue 看板，写“本周学到的 3 件事 / 踩的 3 个坑” |

## 12. 如果每周只有 8 小时

- 周期拉长到 5 个月。
- 砍掉：Dify、A2A、vLLM、前端。
- 保留：手写 loop → RAG → LangGraph + HITL → eval → 部署。
- 只做一个项目，做深，不要求广。

## 13. 最后一句

3 个月的核心不是“学完 Agent”，而是**做出一个能证明你具备高阶思维的证据**：可恢复的状态、可量化的评测、可审计的权限、可解释的成本。把这四件事讲清楚，你就不只是“会用 AI 的工程师”，而是“能把 AI 交付到生产的人”。
