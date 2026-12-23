# 会话状态、持久化与记忆分层（State / Persistence / Memory）

> 状态：design-note（非正式设计输入，不替代 `specs/STATUS.md` 与阶段 spec）
> 日期：2026-12-22
> 关联：`agent-system/00-foundations/glossary.md`（Context vs State vs Memory 的 canonical 定义）、`docs/design/context-management.md`、`docs/research/agent-landscape.md`、`docs/architecture.md`、`specs/003-context-session-summary/rationale.md`、`specs/STATUS.md`
> 定位：澄清候选 005「状态持久化与恢复」与 L3「跨会话长期记忆」的边界，梳理市场的会话持久化 / 记忆形态，作为 005、008 立项前的设计输入。
> 使用方式：术语定义以 `agent-system/00-foundations/glossary.md` 为准，本文只做分层应用与市场对照；候选编号与排期以 `specs/STATUS.md` 为准；正式要什么、怎么验收，等对应阶段立项后写进 `specs/<阶段>/spec.md`。

## 1. 一句话结论

005 是「会话状态持久化 / checkpoint」，解决刷新、重启、崩溃后接着跑；它不是 memory。长期语义记忆是另一层（候选 008）。005 是 008 与 004（审批中断恢复）的地基，但三者不能混成一个阶段。

## 2. 三层模型

> 定义只引用，不复制：`agent-system/00-foundations/glossary.md` 的「Context vs State vs Memory」。

| 层 | 回答什么 | 典型内容 | 生命周期 | 本项目对应 |
|---|---|---|---|---|
| 工作记忆（Context） | 这一次模型调用能看到什么 | system prompt、工具 schema、近期消息、压缩预览、L2b 摘要、预留输出 | 单次模型调用 | 002（L1/L2a）+ 003（L2b）已落地 |
| 会话状态与持久化（State / Checkpoint） | 进程重启或页面刷新后，这次任务怎么接着跑 | `state.messages` 原文、步数/预算计数、`summary_id` 与 `result_id` 关联、会话元数据、待审批状态（004 台账已落盘，005 接会话恢复） | 跨请求 / 跨进程 / 可恢复 | 候选 005（未立项） |
| 长期记忆（Memory, L3） | 跨会话记住什么、下次怎么召回 | 用户偏好、项目事实、历史决策、可检索索引（FTS/向量） | 跨会话 / 长期 | 候选 008（有真实需求再立项） |

补充：

- **Trace / artifact / summaries 已经是部分落盘，但不等于 005 已完成**：trace 是审计流，artifact 是工具结果原文，summaries 是摘要快照；它们都不负责恢复一次会话的完整运行状态（消息列表、步数、预算、当前待办、审批状态等）。
- **编码 Agent 的「项目记忆」更常见的是文件**：`AGENTS.md` / `CLAUDE.md` / 规则文件 + repo map / 代码索引。它不是语义记忆系统，但承担了「下次开工不用重新交代」的职责。

## 3. 005 的边界：解决什么，不解决什么

**解决（宪章 10）**

- `state` 能 dump / load；会话可以存盘并按 `session_id` / `thread_id` 恢复；
- 网页 history 不再只活在浏览器内存（当前 400 条 / 1MB 上限），刷新后能恢复；
- 复用 003 已落盘的 `state.summaries` 与 `summaries` 表，避免每个请求重算摘要；原文仍可从 artifact/trace 追溯；
- 长时间任务、达到步数预算后「继续执行」、进程崩溃后的 checkpoint 恢复；
- 接入 004 已落地的审批/幂等台账，为审批中断/人工介入（HITL）与 007 的保留策略留出持久化挂点。

**不解决（属于其他阶段）**

- 跨会话检索、实体/事实抽取、偏好记忆、冲突/过期治理——008；
- 向量库 / embedding / RAG——008，有真实需求再评估；
- 权限、审批语义、幂等键——004 已落执行层（005 只负责「把待审批/已审批状态与会话一起恢复」）；
- artifact / trace 的归档、压缩、自动清理——007；
- 流式事件推送与断线重连——006。

**两个容易走偏的点**

- 把 005 做成「memory」：开始自动提炼事实、做召回排序。那是 008 的题，005 做深了会引入不必要的依赖和隐私问题。
- 把 005 做成「重写压缩」：003 已经完成摘要生成与注入；005 只负责持久化与恢复，不改变 L2a/L2b 语义。

## 4. 市场形态 A：会话持久化 / checkpoint

> 以下为公开资料与常见实现模式的归纳；具体 API 与命名随版本变化。

| 代表 | 机制形态 | 可借鉴点 |
|---|---|---|
| LangGraph checkpointer | 以 `thread_id` 为单位，每个 super-step 保存状态快照；支持回放、time-travel、interrupt/resume、human-in-the-loop | 「按 thread 存快照」+「中断后可恢复」最贴近 005 的心智模型；HITL 必须建立在持久化状态上 |
| OpenAI Agents SDK Sessions | 自动把会话消息存入 session（SQLiteSession / Redis 等后端），下次 run 传入同一 session 继续 | 会话存储做成可替换后端；对上层保持简单 |
| Temporal / durable execution 类 | 记录 workflow 事件历史，进程崩溃后从事件重放恢复；配合幂等避免重复副作用 | 「恢复」必须和「幂等」一起设计（与 004 联动），否则重放可能放大副作用 |
| Claude Code / Codex CLI | 本地保存会话记录（项目目录下 jsonl / rollout 文件等），支持 resume / continue 继续上次会话 | 编码 CLI 的底线能力：至少能恢复会话；但这类恢复通常不等于跨会话语义记忆 |
| OpenCode / OpenHands / Aider 等 | 各有会话存储、历史加载、任务恢复机制；形态随版本变化 | 文件 vs SQLite、单会话 vs 多会话、项目级隔离，都是 005 要回答的取舍 |

## 5. 市场形态 B：长期记忆 / 语义记忆

| 代表 | 机制形态 | 备注 |
|---|---|---|
| ChatGPT Memory | 显式保存的偏好/事实 + 引用历史对话 | 产品级「长期记忆」代表；用户可控的显隐/删除是硬需求 |
| Claude Memory / memory tool / Projects | memory tool 通过客户端文件系统（如 `/memories` 目录）让模型按需读写文件；Projects 提供项目知识 | 文件式外部记忆；模型自主读写，但需要沙箱与权限（联动 004） |
| Mem0 / Zep / Letta（MemGPT） / LangMem | 独立记忆层：事实抽取、去重、更新、检索；可接向量库/图库 | 属于 L3 专门产品；单会话编码 Agent 通常不需要这么重 |
| RAG / 向量库 / File Search | 外部知识切块入向量库，按相关性检索回上下文 | 适合大知识库问答；不是会话恢复，也不该当 005 实现 |
| 编码 Agent 的「项目记忆」 | `AGENTS.md` / `CLAUDE.md` / 规则文件 + repo map / 代码索引 | 不是语义记忆；但解决「跨会话把项目约定带回来」的大部分真实需求 |

**市场趋势**：会话/线程持久化（checkpoint、resume）与长期语义记忆（facts、RAG）正在成为两个独立能力：前者拼可靠性、恢复和 HITL；后者拼召回质量、隐私与治理。先做好前者，再按真实需求决定是否要后者。

## 6. 对 005 / 008 的落盘建议（立项前输入，非 spec）

**005 设计时值得提前回答的问题**

- 存储介质：复用 `ARTIFACT_DIR/artifacts.db` 增表，还是独立 `sessions.db`？与外键/生命周期怎么处理？
- 会话标识：`session_id` 生成与隔离、支持多会话/多标签页吗？
- 存什么：`state.messages` 原文、步数/预算、摘要缓存引用、最后一步进度；工具副作用不重放，只恢复状态（与 004 幂等对齐）。
- 恢复语义：刷新恢复 vs 崩溃恢复 vs 人为暂停继续，是否共用一套接口？
- Schema 版本与迁移；与 007 的保留/清理策略如何衔接；敏感信息与运行产物不入库的边界。
- 为 005 预留：复用 004 的 approvals / idempotency 表，持久化待审批/已批准/拒绝决定与会话状态。

**008 的立项门槛（暂不建议做）**

- 出现真实需求：跨会话助手、长期偏好、超大知识库检索；
- 先 SQLite + FTS5 全文检索，确有模糊语义需求再评估 embedding/向量库；
- 事实可追溯原文，处理去重、过期、冲突、权限与隐私；
- 编码 Agent 场景优先把项目约定沉淀进 `AGENTS.md`，而不是先造记忆系统。

## 7. 相关 canonical 文档

- 术语定义（Context vs State vs Memory、Durable Execution、HITL、Idempotency）：`agent-system/00-foundations/glossary.md`
- 上下文治理、004 落地与 005+ 候选：`docs/design/context-management.md`
- 项目对标与差距：`docs/research/agent-landscape.md`
- 自主执行、沙箱与阶段验收节奏：`docs/design/autonomy-and-safety.md`
- 进度与候选编号：`specs/STATUS.md`
- 003 阶段 Why：`specs/003-context-session-summary/rationale.md`

## 8. 变更记录

- 2026-12-22 初稿：从 004/005 阶段讨论中沉淀「三层记忆模型 + 005/008 边界 + 市场会话持久化/长期记忆形态」，作为 005/008 立项前的非正式设计输入；术语定义链接 glossary，不重复。
- 2026-12-23 补充关联：新增 `docs/design/autonomy-and-safety.md`，记录审批/策略/沙箱/审计、分支隔离与无人值守边界；005 仍只负责会话持久化与恢复。
