# Agent 应用开发「扫盲阶段」学习资源清单

> 版本：2026-11-18 · 目标：用 7 天、约 12–14 小时建立 Agent 应用的全景认知
> 筛选原则：官方 / 开源 / 可运行 / 近 12 个月仍在更新。链接已逐条核验。

## 0. 扫盲结束时应能回答的 6 个问题

如果下面 6 个问题答不出来，先别学 LangGraph：

1. Agent 和 workflow 的区别是什么？什么场景不该用 Agent？
2. tool calling、RAG、memory、planning、multi-agent 各自解决什么问题？
3. 一个 Agent 的最小循环长什么样？什么时候停？
4. 怎么判断一个 Agent 变好了？离线评测和在线指标分别看什么？
5. MCP 是什么？它和 function calling 是什么关系？
6. 成本、延迟、权限、注入攻击，分别在哪一层控制？

## 1. 7 天扫盲路线（可直接照做）

| 天 | 内容 | 时间 | 当天产出 |
|---|---|---|---|
| Day 1 | Karpathy《Intro to LLMs》+ Anthropic《Building effective agents》 | 1.5h | 10 条笔记：LLM 能做什么/不能做什么 |
| Day 2 | 微软 L1 + L2 + L3（入门、框架、设计模式） | 2h | 画出 4 种 Agentic 设计模式 |
| Day 3 | 微软 L4 + L5（Tool Use、Agentic RAG） | 2h | 写一个工具 JSON Schema + RAG 流程图 |
| Day 4 | 微软 L7 + L8（Planning、Multi-Agent） | 1.5h | 一页“什么时候不该用多 Agent” |
| Day 5 | 微软 L10 + L11 + L12（生产、协议、上下文工程） | 2h | 评测指标清单 + MCP 一句话解释 |
| Day 6 | Hugging Face Unit 1 + 手写 100 行 tool agent | 2.5h | 可运行的最小 Agent 仓库 |
| Day 7 | Datawhale Hello-Agents 第 1/3/4 章 + 复盘 | 2h | 一页 Agent 全景图 + 20 个问题 |

合计约 13 小时。如果每天只有 1 小时，把它拉成 2 周，不要跳过 Day 6 的动手。

## 2. 国外视频与课程（按优先级）

### 2.1 微软 AI Agents for Beginners（P0，首选）

- 仓库：https://github.com/microsoft/ai-agents-for-beginners
- 中文版：https://github.com/microsoft/ai-agents-for-beginners/blob/main/translations/zh-CN/README.md
- 规模：18 课，80.2k stars，2026-11-17 仍在更新
- 特点：官方视频 + 代码 + 中文翻译，免费；最适合“从零到能讲清楚”
- 建议：**不要 18 课全看**。第一遍只看下面 8 课，每课 20–40 分钟。

| 课 | 主题 | 视频 | 为什么看 |
|---|---|---|---|
| L1 | Intro to AI Agents and Use Cases | https://youtu.be/3zgm60bXmQk | 建立“Agent 是什么/用在哪” |
| L3 | Agentic Design Patterns | https://youtu.be/m9lM8qqoOEA | 四种模式：reflection/tool/planning/multi-agent |
| L4 | Tool Use Design Pattern | https://youtu.be/vieRiPRx-gI | 最重要：工具定义、调用、错误处理 |
| L5 | Agentic RAG | https://youtu.be/WcjAARvdL7I | RAG 不是“塞文档”，是检索+决策 |
| L7 | Planning Design Pattern | https://youtu.be/kPfJ2BrBCMY | 任务分解与重规划 |
| L10 | AI Agents in Production | https://youtu.be/l4TP6IyJxmQ | 评测、人工监督、上线 |
| L11 | Agentic Protocols (MCP/A2A/NLWeb) | https://youtu.be/X-Dh9R3Opn8 | 2026 必备协议层 |
| L12 | Context Engineering | https://youtu.be/F5zqRV7gEag | 比 prompt engineering 更关键 |

第二遍再看：

- L6 Trustworthy Agents：https://youtu.be/iZKkMEGBCUQ
- L8 Multi-Agent：https://youtu.be/V6HpE9hZEx0
- L13 Agentic Memory：https://youtu.be/QrYbHesIxpw
- L14–L18（Microsoft Agent Framework、CUA、部署、本地 Agent、安全）：做项目时按需看

### 2.2 DeepLearning.AI《Agentic AI》（P0，预算允许）

- 链接：https://www.deeplearning.ai/courses/agentic-ai/
- 讲师：Andrew Ng
- 规模：9h55m，31 个视频，7 个代码示例，8 个作业；2026-10-30 更新
- 内容：reflection、tool use、planning、multi-agent、评估与优化
- 说明：PRO 付费课；如果不想付费，用微软 + Hugging Face 替代，不影响扫盲
- 建议：学完微软 L1–L5 后再看，否则会觉得重复

### 2.3 Hugging Face Agents Course（P0，免费动手）

- 链接：https://huggingface.co/learn/agents-course
- 仓库：https://github.com/huggingface/agents-course
- 规模：4 个 Unit，35.1k stars，免费
- 扫盲只看：
  - Unit 1 Introduction to Agents
  - Unit 2.3 LangGraph（如果时间够）
- 特点：有代码、有最终项目，比纯视频更适合建立手感

### 2.4 LangChain Academy《Introduction to LangGraph》（P1）

- 链接：https://academy.langchain.com/courses/intro-to-langgraph
- 免费、官方、约 4 小时
- 建议：**扫盲阶段不要看**。等手写完 loop、理解 state/edge/checkpoint 后再看，吸收率最高

### 2.5 Andrej Karpathy（P0，LLM 直觉）

- 《Intro to Large Language Models》（约 1 小时）
  - YouTube 搜索：https://www.youtube.com/results?search_query=andrej+karpathy+intro+to+large+language+models
- 《Deep Dive into LLMs like ChatGPT》（约 3.5 小时，选看）
  - YouTube 搜索：https://www.youtube.com/results?search_query=andrej+karpathy+deep+dive+into+llms
- 看什么：token、预训练、幻觉、上下文窗口、为什么模型不是数据库
- 不要看：从零训练 GPT 的代码课（现阶段不需要）

### 2.6 李宏毅《生成式 AI 导论》（P1，中文）

- 课程主页：https://speech.ee.ntu.edu.tw/~hylee/genai/2024-spring.php
- B 站搜索：https://search.bilibili.com/all?keyword=%E6%9D%8E%E5%AE%8F%E6%AF%85%20%E7%94%9F%E6%88%90%E5%BC%8FAI
- 选看 3–4 讲即可：Transformer/自注意力、LLM 训练与幻觉、Agent 相关讲次（以课程目录为准）
- 作用：补“模型为什么这样工作”的直觉，不写代码

### 2.7 DeepLearning.AI 短课（P1，1–2 小时/门）

- AI Agents in LangGraph：https://www.deeplearning.ai/short-courses/ai-agents-in-langgraph/
- Building Agentic RAG with LlamaIndex：https://www.deeplearning.ai/short-courses/building-agentic-rag-with-llamaindex/
- MCP: Build Rich-Context AI Apps with Anthropic：https://www.deeplearning.ai/short-courses/mcp-build-rich-context-ai-apps-with-anthropic/
- Multi AI Agent Systems with crewAI：https://www.deeplearning.ai/short-courses/multi-ai-agent-systems-with-crewai/（选看，别急着学多 Agent）

### 2.8 B 站使用方式

B 站没有官方认证的“唯一正确”课程，建议用搜索 + 播放量/更新时间筛选：

- 吴恩达 Agentic AI 中文字幕：https://search.bilibili.com/all?keyword=%E5%90%B4%E6%81%A9%E8%BE%BE%20Agentic%20AI
- 李宏毅 生成式 AI：https://search.bilibili.com/all?keyword=%E6%9D%8E%E5%AE%8F%E6%AF%85%20%E7%94%9F%E6%88%90%E5%BC%8FAI
- Hello-Agents：https://search.bilibili.com/all?keyword=Hello-Agents
- 微软 AI Agents for Beginners：https://search.bilibili.com/all?keyword=AI%20Agents%20for%20Beginners%20%E5%BE%AE%E8%BD%AF

选择标准：近 6 个月更新、有代码仓库、评论区有人能跑通。不要看“3 天精通”类营销课。

## 3. 中文必看

### 3.1 Datawhale《Hello-Agents》（P0，中文系统教程）

- 在线阅读：https://datawhalechina.github.io/hello-agents/
- 仓库：https://github.com/datawhalechina/hello-agents
- 规模：16 章，87.3k stars，2026-11-13 更新，免费
- 扫盲先读：
  - 第 1 章 初识智能体
  - 第 3 章 大语言模型基础
  - 第 4 章 智能体经典范式构建（ReAct / Plan-and-Solve / Reflection）
- 项目阶段再读：
  - 第 6 章 框架开发实践（LangGraph 等）
  - 第 8 章 记忆与检索
  - 第 9 章 上下文工程
  - 第 10 章 智能体通信协议（MCP/A2A/ANP）
  - 第 12 章 智能体性能评估
- 配套视频：仓库的 Extra-Chapter/Extra13-Hello-Agents视频课录制共创.md，包含 ReAct、Coze、LangGraph、记忆、上下文工程、DeepResearch 的讲解（发布在小红书）
- 注意：第 11 章 Agentic-RL、第 15 章赛博小镇，现阶段跳过

### 3.2 Datawhale《All-in-RAG》（P1，第 3 周再看）

- 在线阅读：https://datawhalechina.github.io/all-in-rag/
- 仓库：https://github.com/datawhalechina/all-in-rag
- 规模：13.2k stars，2026-11-16 更新
- 用途：RAG 全栈；扫盲阶段只看“RAG 是什么/流程图”，第 3–4 周再深入

### 3.3 Datawhale《动手学大模型应用开发》（P1，Python 弱时看）

- 在线阅读：https://datawhalechina.github.io/llm-universe/
- 仓库：https://github.com/datawhalechina/llm-universe
- 规模：14.3k stars
- 用途：补 Python LLM 应用基础、API 调用、向量库、Streamlit

### 3.4 Prompt Engineering Guide 中文版（P0，1 小时）

- 链接：https://www.promptingguide.ai/zh
- 看什么：prompt 基础、few-shot、CoT、function calling 相关章节
- 不要背模板；理解“上下文给什么、以什么顺序给”

### 3.5 国内平台官方文档（P2，项目阶段再看）

- Dify：https://docs.dify.ai/
- RAGFlow：https://ragflow.io/docs/dev/
- Coze（扣子）：https://www.coze.cn/open/docs
- 用途：国内 JD 高频；先会用一个，再读源码

## 4. 长文必读（比视频更保值）

| 资源 | 时间 | 读什么 | 优先级 |
|---|---|---|---|
| Anthropic《Building effective agents》 https://www.anthropic.com/engineering/building-effective-agents | 30min | workflow vs agent、5 种模式、何时不用 agent | P0 |
| Anthropic《Effective context engineering for AI agents》 https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents | 30min | 上下文预算、压缩、工具输出裁剪 | P0 |
| Anthropic《Writing effective tools for agents》 https://www.anthropic.com/engineering/writing-tools-for-agents | 20min | 工具粒度、命名、返回值设计 | P0 |
| OpenAI《A practical guide to building agents》 https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf | 45min | 企业级 agent 设计、guardrails、eval | P0 |
| humanlayer/12-factor-agents https://github.com/humanlayer/12-factor-agents | 1h | 生产级 agent 的 12 条原则 | P0 |
| LangGraph persistence https://langchain-ai.github.io/langgraph/concepts/persistence/ | 30min | checkpoint、thread、恢复 | P1 |
| LangGraph human-in-the-loop https://langchain-ai.github.io/langgraph/concepts/human_in_the_loop/ | 30min | interrupt、approve、resume | P1 |
| MCP 官方文档 https://modelcontextprotocol.io/ | 1h | tools/resources/prompts、安全 | P1 |
| OWASP LLM Top 10 https://owasp.org/www-project-top-10-for-large-language-model-applications/ | 30min | 注入、越权、数据泄露 | P1 |

## 5. 暂时不要看（很重要）

| 内容 | 为什么先不看 |
|---|---|
| 吴恩达 Machine Learning 专项课 | 大量数学推导，对 Agent 应用不是瓶颈 |
| 李沐论文精读 | 研究导向，离应用落地远 |
| 3Blue1Brown 神经网络全系列 | 只看 Transformer/注意力一集即可，别刷完 |
| Happy-LLM / 从零训练大模型 | 你不需要训练模型 |
| LoRA/微调/量化/vLLM 深入 | 第 8 周后再看；先 API + RAG + 评测 |
| AutoGPT / MetaGPT 源码 | 代码量大、范式旧，容易劝退 |
| CrewAI/AutoGen 多智能体深挖 | 生产默认是单 Agent + 工具 + workflow |
| “3 天精通 Agent”训练营 | 多数是 API 调用 + 营销，缺少评测与工程化 |
| 各种框架大战对比视频 | 框架每周变，问题不变 |

## 6. 视频怎么看才有效

1. **第一遍 1.5x，不跟着敲**：先建立地图，避免卡在环境配置。
2. **每看完一集，回答 3 个问题**：
   - 它解决什么问题？
   - 什么时候不该用？
   - 最小实现是什么？
3. **只做 3 个动手练习**：tool calling、RAG、手写 loop。其他先看懂。
4. **概念卡片**（每张 5 行）：
   - 概念：
   - 解决什么问题：
   - 何时用/不用：
   - 失败模式：
   - 我的项目怎么用：
5. **不要截图存课件**：用自己的话写 5 行，比存 50 张图有用。

## 7. 7 天后的第一个动手任务

写一个 **100–150 行、不用框架** 的 tool agent：

- 3 个工具：calculator、file_search、mock_ticket_api
- 最大 8 步；每步有 timeout；工具失败重试 1 次
- 输出 JSON trace：step、tool、args、result、tokens、latency
- 10 条测试任务，记录成功/失败原因

验收：

- 10 条里至少 8 条成功
- 能解释 2 个失败案例
- 能说出“如果换成 LangGraph，哪些代码会变成节点/边/state”

完成这个，再进入 12 周计划第 3 周的 RAG。

## 8. 资源使用顺序（一页图）

```
LLM 直觉
  Karpathy / 李宏毅（选看）
        ↓
Agent 全景
  微软 AI Agents for Beginners（8 课）
        ↓
中文系统化
  Datawhale Hello-Agents（第 1/3/4 章）
        ↓
动手
  Hugging Face Unit 1 + 手写 tool agent
        ↓
框架
  LangChain Academy Intro to LangGraph
        ↓
RAG
  Datawhale All-in-RAG
        ↓
生产化
  Langfuse + DeepEval + 12-factor-agents
```

## 9. 预算与时间

- 7 天扫盲：12–14 小时；API 成本约 ¥30–100
- 30 天基础：40–50 小时；API 成本约 ¥100–300
- 付费可选项：DeepLearning.AI PRO（Agentic AI）；其他全部免费
- 不需要买课、不需要买 GPU、不需要本地大模型

## 10. 一句话

扫盲阶段的目标不是“学会 LangGraph”，而是**建立判断力**：知道一个问题该用 workflow 还是 agent，知道 RAG 为什么会失败，知道怎么证明它变好了。判断力有了，框架一周就能上手。
