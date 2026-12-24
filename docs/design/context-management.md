# 上下文与工具输出治理 · 设计笔记（002/003 已 done，004 实现验证完成待验收）

> 状态：design-note + 002/003 done、004 in_progress（实现与验证完成，待用户验收；正式规格见 `specs/002-context-governance/`、`specs/003-context-session-summary/`、`specs/004-approval-governance/`）
> 日期：2026-12-22  
> 关联：`docs/architecture.md`、`docs/design/context-flow.md`（机制图解导读）、`specs/001-minimal-agent/`、`specs/002-context-governance/`、`specs/003-context-session-summary/`、`specs/STATUS.md`、`agent-lab/agentlab/loop.py`、`agent-lab/agentlab/artifacts.py`、`agent-lab/agentlab/context_budget.py`、`agent-lab/agentlab/summaries.py`
> 使用方式：本文保留 001 时期的讨论、主流做法与后续候选拆解；002 与 003 已按 SDD 完成并通过测试验证，004 已实现并完成验证、待用户验收（结果见第 8 节）。后续从第 7 节候选 005 起继续按 SDD 立项，候选编号与状态以 `specs/STATUS.md` 为准。

## 1. 结论摘要

- 市面上没有统一的「工具输出过滤标准」。协议层基本会把工具结果原样作为 `tool` 消息回传；真正的筛选、截断、压缩发生在 Agent harness（CLI / 框架）层。
- 主流编码 Agent 的常见组合是：**工具源头限量（L0）+ 机械清洗/落盘/按需读（L1）+ 会话内保留近期、清理旧结果、必要时摘要（L2）+ 跨会话外部记忆/检索（L3，按需）**。
- 编码 Agent 很少对每一条工具输出做 LLM 语义过滤；更常见的是确定性截断、结构化输出、完整原文落盘、指针回读，接近上下文上限时才做会话级摘要。
- 001 当前完成度：**L0 完成；L1 只做了机械截断与 hint，未做完整结果落盘、`result_id` 与回读工具；L2 只做了 L2a 最小版（最近 3 条工具结果完整，更早替换为 360 字符前缀预览）；L2b / L3 未做**。
- 当前 360 字符预览是**机械前缀**，不是核心信息摘要，存在丢细节风险（例如 `bash` 的 `stderr` 在 JSON 后部时可能被截在预览外）。下一步优先补 L1 完整化与类型感知预览，不急着上向量库。
- **002 已落地（2026-12-21）**：L1 完整化 + L2a 升级完成——工具结果以 `result_id` 落盘 SQLite、`read_tool_result` 分页回读、按 12000 字符预算触发压缩、保留最近 3 条并钉住最近错误/写入、类型化预览与网页透明展示；38 个离线测试与真实模型 5 文件长任务/浏览器验证通过。
- **003 已落地（2026-12-22）**：L2b 会话级摘要 + token/窗口预算完成——可注入 `TokenCounter`（默认零依赖 `heuristic-v1`）估算 system + 工具 schema + 消息 + 预留输出；超过阈值时仅对旧轮次生成 8 字段结构化摘要并保存到 SQLite `summaries` 表，携带消息区间 / `result_id` / identifier 确定性引用；保留最近 N 轮与原文，摘要只替换模型输入副本；同覆盖区间缓存复用，失败/超时/非法输出降级 L2a；55 个离线测试、真实模型 4 轮 E2E 与浏览器验证通过（详见 `specs/003-context-session-summary/`）。

## 2. 协议层 vs 运行层

| 层 | 事实 | 含义 |
|---|---|---|
| 协议层 | OpenAI 兼容 function calling：模型返回 `tool_calls`，宿主执行后追加 `{"role":"tool","content": ...}`，下一轮整段带回模型 | API 不会替你筛选工具结果 |
| 协议层 | Anthropic Messages：工具结果是 `tool_result` content block；MCP 是 `content` 数组（text / image / resource_link）并有 `isError` | 只是载体，限流和裁剪由工具实现者与宿主决定 |
| 运行层 | harness / CLI / 框架决定工具返回多少、怎么截断、是否落盘、什么时候清理旧结果或摘要 | 同一工具在不同产品里的上下文占用可能完全不同 |

## 3. 市面主流做法（L0–L3）

> 说明：下面的产品机制来自公开资料与常见实现模式的归纳，具体阈值、字段名随版本变化；本项目借鉴模式，不绑定某个产品的实现。

| 层级 | 典型做法 | 代表机制 | 保真度 | 成本 | 适用场景 |
|---|---|---|---|---|---|
| **L0 工具源头控制** | read 支持 offset/limit 分页、grep/glob 限条数、bash 分离 stdout/stderr、返回 exit code、结构化字段 | Claude Code 的 Read 默认约 2000 行并可分页；Codex CLI 的 `exec_command` 对长输出截断并给 session/分页提示；OpenCode 的 read/bash 也做行数/字节截断 | 高 | 低 | 所有工具型 Agent 的必备项 |
| **L1 机械清洗 + 落盘/指针** | 去 ANSI、去空输出、stdout/stderr 分离、单行限长、保留头尾、截断带 hint；完整输出写入临时文件/artifact store 并返回路径或 ID；模型需要时按需回读 | 各编码 CLI 的 bash 工具普遍有截断/落盘提示；Anthropic 的 memory tool 走文件式外部存储 | 高 | 低–中 | 所有编码 Agent；长输出/长任务 |
| **L2 会话内上下文管理** | L2a 确定性清理：保留最近 N 条工具结果完整，更早的清掉或替换为预览/占位，无需 LLM；L2b 会话级摘要：接近上下文上限时用模型生成结构化摘要，保留最近若干轮原文，原文归档；L2c 子上下文隔离：大范围探索交给 subagent，主线程只拿结论 | Anthropic Messages API 的 context editing（清理旧 `tool_result`、保留近期）；Claude Code / OpenCode / Codex 的自动 compaction、`/compact`；Claude Code / Codex 的 subagent | 中高（L2a）/ 中（L2b） | 低（L2a）/ 中（L2b） | 单会话长任务、接近上下文窗口 |
| **L3 外部记忆/检索** | 摘要库/事实表存数据库或文件、全文检索、embedding/向量库、实体/事实指针与原文追溯、过期与冲突处理 | MemGPT / Letta、Mem0、Zep、Cursor 的大仓索引、RAG 类 Agent | 取决于检索质量 | 高 | 跨会话记忆、超大知识库、长期助手 |

**几个代表性产品的侧重点**

- **Claude Code**：Read 分页并带行号；Bash 输出过长会截断/落盘提示；上下文接近上限时自动 compact（总结旧对话、保留近期），也有 `/compact`；大范围探索用 subagent 隔离上下文；跨会话规则用 `CLAUDE.md`。
- **Codex CLI**：`exec_command` 返回 session_id 支持继续读输出，对长输出有截断提示；长对话做上下文压缩；复杂探索倾向用 subagent，把噪声留在子上下文，主线程只拿结论。
- **OpenCode**：思路类似，`read` 支持 offset/limit，`bash` 等工具输出做截断并把完整结果落盘/给路径提示；会话层面有 compaction（摘要旧对话、保留近期消息），也有 task/subagent 机制。具体阈值随版本变化。
- **Aider / Cursor**：更多是「选什么进上下文」——Aider 用 repo map + 排序裁剪相关代码片段，Cursor 用代码索引/语义检索辅助上下文选择，而不是逐条改写工具输出。
- **Anthropic context editing / memory tool**：context editing 在接近阈值时清理旧 `tool_result`（保留最近 N 条/可配置）；memory tool 把关键信息写到文件系统跨上下文保留。这验证了「保留近期工具结果 + 清理更早结果 + 外部存储指针」是主流方向。
- **MemGPT / Letta、Mem0、Zep 等**：外部记忆、摘要库、向量检索，属于 L3 思路，常见于长期助手/跨会话记忆，不是单会话编码 CLI 的第一选择。

**为什么主流不对每条工具输出做 LLM 语义摘要**

1. 多一次模型调用增加延迟和成本；
2. 容易丢精确信息（行号、路径、错误栈、数字、hash）；
3. 摘要本身难排查，失败时无法定位是工具错了还是摘要错了；
4. 工具输出可能含不可信内容，额外经过模型处理增加注入面。

所以第一选择通常是：**确定性截断 + 结构化字段 + 原文可找回 + 需要时回读**；LLM 摘要只用在会话级 compaction 边界。

## 4. 001 当前实现盘点（以代码为准）

### 4.1 代码位置与常量

- `agent-lab/agentlab/tools/builtin.py:22`：`OUTPUT_POLICY`（read_file 120 行 / 4096 字符；list_dir 100 项；bash 2048 字符头 1200 + 尾 600）；`read_file` 支持 `start_line/end_line` 并返回 `next_start_line` / `hint` / `total_lines`；`list_dir` 返回紧凑字符串列表；`bash` 返回 `returncode`、非空 `stdout/stderr`、`truncated`、`hint`。
- `agent-lab/agentlab/tools/registry.py:7`：`REASON_PROPERTY`，四个工具 schema 的 `reason` 均为必填。
- `agent-lab/agentlab/loop.py:25`：`KEEP_RECENT_TOOL_RESULTS = 3`、`OLD_TOOL_RESULT_MAX_CHARS = 360`、`CONTEXT_POLICY`。
- `agent-lab/agentlab/loop.py:71`：`compact_messages(messages, keep_recent=3, old_max_chars=360)`，返回 `(发给模型的副本, 压缩统计, 每条消息是否压缩的标记)`。
- `agent-lab/agentlab/loop.py:197`：`run()` 在每次 `model.decide()` 前调用 `compact_messages(state.messages)`；`model` 事件包含 `context_compaction` 与 `input_preview`；`tool` 事件包含 `reason`；`progress` 包含 `decision_notes`。
- `agent-lab/agentlab/web/index.html`：`renderContext` / `renderModelEvent` / `renderToolEvent` / `renderProcess` 展示策略横幅、判断说明、最终决策、调用理由、实际发送消息预览（含已压缩标记）与压缩前后字符数。
- 离线测试：26 个通过（`test_loop.py` 16、`test_openai_compat.py` 2、`test_webapp.py` 8）。

### 4.2 当前压缩的精确行为

1. 每次调用模型前，从完整的 `state.messages` 生成一份**消息副本**；`state.messages` 原文和 JSONL trace 不变。
2. 在副本中找出所有 `role == "tool"` 的消息，按顺序保留最后 3 条完整，更早的尝试压缩。
3. 更早工具结果的原始 `content` 字符串若超过 360 字符，就截取前 360 字符加省略号，包成：

```json
{"compacted": true, "original_chars": 4312, "preview": "原始结果字符串的前 360 个字符…"}
```

4. **仅当压缩后的 JSON 字符串比原文更短时才替换**；小结果（例如只有 114 字符的 list_dir 结果）保持不变，不会因为包装而变大。
5. 每次模型调用都从 `state.messages` 重新计算，不会对压缩结果二次压缩。
6. `preview` 是**原文前缀**，不是 LLM 摘要，也不是按结构挑出的核心字段。对于 JSON 工具结果，前缀通常包含开头的元数据（如 `path`、`start_line`、`total_lines`）和正文开头；对 `bash`，`stderr` 若在 JSON 后部则可能不在预览内。

示意：一条约 4.3KB 的 read_file 原始结果：

```text
{"path":"docs/architecture.md","start_line":1,"end_line":120,"total_lines":200,"content":"# 项目架构...","truncated":true,"next_start_line":121,"hint":"..."}
```

被压缩后，发给模型的该条 tool 消息变为：

```json
{"compacted":true,"original_chars":4312,"preview":"{\"path\":\"docs/architecture.md\", ...前 360 字符..."}
```

（`preview` 内部是原始结果字符串的字面前缀，所以原 JSON 的引号会带转义；此处仅作示意。）

### 4.3 「保留最近 3 条完整」的滑动窗口

指消息数组中按顺序最后出现的 3 条 `role == "tool"` 消息，**不分工具类型、不分步骤**；一次模型决策产生多个工具调用时，每个 tool 消息单独计数；跨轮对话时 history 里的 tool 消息也算在队列里。

| 时刻 | 工具结果顺序 | 下一次调用模型时的输入副本 |
|---|---|---|
| 第 1 步调用 A、B、C、D、E | A B C D E | C、D、E 完整；A、B 变压缩预览 |
| 第 2 步又调用 F | A B C D E F | D、E、F 完整；A、B、C 变压缩预览 |
| 后续每新增一个 tool 结果 | … | 窗口向前滑动；总是最后 3 条完整，其余为预览 |

### 4.4 001 实测数据

- 真实模型读取 5 个文件（docs/architecture.md、agent-lab/README.md、agent-lab/agentlab/loop.py、agent-lab/tests/test_loop.py、specs/001-minimal-agent/spec.md）：第 1 步 5 个 read_file 结果各约 3.4–4.4KB；第 2 步压缩统计 `compacted_tool_results=2`，字符数 `21567 → 14517`，节省 7050；`input_preview` 中 2 条标为已压缩。
- 浏览器继续推进到 4/20 步：出现 3 次压缩，分别节省 7050 / 10750 / 14701 字符；页面显示策略横幅与压缩前后字符数。
- 小结果不膨胀：list_dir 等结果较短时 `compacted_tool_results=0`、`saved_chars=0`。

## 5. 关键术语澄清

| 术语 | 本文与代码中的含义 | 不是什么 |
|---|---|---|
| 360 字符预览 | 原始工具结果字符串的字面前 360 个字符 + 标记 | 不是 LLM 摘要，不是核心信息提取 |
| 最近 3 条完整 | 消息数组中最后 3 条 `role == "tool"` 的消息，原文完整传输给模型 | 不是按工具种类各留 3 条，也不是按步骤数计算 |
| 循环内压缩 | 只改「发给本次模型调用的消息副本」，原文保留在 `state.messages` 与 trace | 不是删除历史，不是持久化改写 |
| L1 | 机械清洗/规范化 + 完整结果持久化（artifact store）+ 返回指针/hint + 模型按需回读 | 不等于摘要，也不等于只截断不落盘 |
| 当前 compact 所属层 | L2a 最小版（确定性保留近期 + 旧结果占位预览） | 不是 L1 落盘，也不是 L2b LLM 会话摘要 |

## 6. 风险与边界（当前方案）

> 下表是 001 收口时的风险视图；002 已完成对应缓解，落地结果见第 8 节。

| 风险 | 当前缓解 | 缺口 / 后续处理 |
|---|---|---|
| 360 字符前缀可能漏掉关键内容（典型：bash 的 stderr 在 JSON 后部） | 保留最近 3 条完整；compacted JSON 带 `compacted: true` 与 `original_chars`；工具自身已做头尾截断 | 002 做类型感知预览：bash 保留 returncode + stdout 头尾 + stderr 关键段；read_file 保留路径/行号/前几行；list_dir 保留总数/前若干项 |
| 模型不知道或不主动回读被压缩的结果 | preview 里有截断信号；prompt 提示信息足够就回答 | prompt 明确要求「看到 compacted 结果视为不完整，需要细节就回读」；提供 `read_tool_result` 工具 |
| 固定按「>3 条」触发，而非按实际预算触发 | 仅当更省字符时才替换，小结果不会膨胀 | 002 改为按字符/ token 预算阈值触发，并支持钉住重要结果（最近错误、最近写入等） |
| 回读需要重新调 read_file，或重跑可能有副作用的 bash | read_file 支持行范围续读 | 002 落盘完整结果并返回 `result_id`，新增按 ID 分页回读工具 |
| 原文保留在 state / trace，但模型不可直接寻址 | 人工排查与 UI 可见 | artifact store + 指针（result_id / path）+ 回读工具 |

**当前明确不做**：每条工具输出都调用 LLM 摘要；向量数据库；伪造或展示模型隐藏思维链；无条件删除历史。

## 7. 后续阶段任务草案（005+；002/003 已完成，004 实现验证待验收）

> 候选编号与状态以 `specs/STATUS.md` 为准；本节仅为立项前的设计输入草稿，不替代正式 spec。

### 已归档草案 002：L1 完整化 + L2a 升级（已落地；正式规格见 `specs/002-context-governance/`）

目标：在 001 基础上把「输出截断 → 完整结果落盘 → 指针回读 → 类型感知预览 → 按预算压缩」做完整，使长任务不因压缩丢失可找回的信息。

> 以下为立项前草案，最终落地范围、接口与阈值以 002 的 spec / plan / tasks 为准。

- **T1 Artifact 存储**：完整工具结果写入 `agent-lab/artifacts/` 或 SQLite（仅标准库 `sqlite3` / 文件），生成 `result_id`/`artifact_path`；`tool` 事件与 tool 结果带指针；`state.messages` 原文不动。验收：任一工具结果能通过 `result_id` 取回完整内容；artifact 与 trace 都能追溯。
- **T2 类型感知预览**：确定性、不调用 LLM。`read_file` 保留 `path / start_line / end_line / total_lines / truncated / next_start_line / 前几行`；`list_dir` 保留 `path / total / 前若干条目`；`bash` 保留 `returncode / stdout 头尾 / stderr 关键段`；`write_file` 保留 `path / bytes_written`。验收：压缩消息带 `compacted: true`、`original_chars`、`result_id`、`hint`（如何回读）。
- **T3 预算触发与钉住**：不再单纯按条数触发；当「工具结果总字符」或「估算输入 token」超过阈值（具体值在 002 spec 确认，例如字符 12k 或预算的 60%）时才压缩；支持钉住最近错误、最近写入等关键结果不参与淘汰；保留最近 N 条可配置（默认 3）。验收：短任务不压缩；长任务按阈值触发；钉住项保持完整。
- **T4 回读工具**：新增 `read_tool_result(result_id, start=0, end=None, reason)`（命名待定），走白名单 + schema + 路径校验，返回分页片段与剩余信息；模型可读旧结果，不必重跑命令。验收：能读回被压缩结果的任意片段；越权/未知 ID 被拒绝；与 read_file 一样有输出上限与分页。
- **T5 Prompt + UI**：prompt 明确「compacted 结果是不完整的占位，需要细节请用 read_tool_result 回读」；UI 展示 `result_id`、预览类型、原文 artifact 位置、压缩前后字符数、哪些结果被钉住/保留完整；过程追踪仍显示实际发送消息预览。验收：浏览器可见并可解释每次压缩。
- **T6 测试与评估**：补齐「小结果不压缩」「按阈值触发」「滑动窗口」「artifact 可取回完整原文」「按 ID 分页回读」「越权/非法参数拒绝」测试；增加长任务回归（读取 5+ 大文件后回答不丢关键信息）；对比改造前后 token 与步数。验收：全量单测通过 + 真实模型演示。

### 已归档草案 003：L2b 会话级摘要 + token/窗口预算（已落地；正式规格见 `specs/003-context-session-summary/`）

> 阶段阐述（Why / 设计思考点 / 取舍 / 边界）见 `specs/003-context-session-summary/rationale.md`，正式规格与验收证据见同目录 `spec.md` / `tasks.md` / `evidence/e2e-summary.json`；以下为立项前草案，保留作设计背景。

- 计数单位：定义可注入的 `TokenCounter`；默认使用零依赖的保守估算函数（中文按更保守比例估算），精确 tokenizer 仅作为可选适配器，不强制第三方依赖；离线测试注入固定 stub，保证可复现。
- 预算口径：统计 system prompt + 工具 schema + 历史消息 + 预留输出空间；接近模型上下文阈值（例如 60–80%）或 token 预算上限才触发，不每步都做；字符阈值保留为 L2a 的廉价前哨。
- 结构化摘要模板：目标 / 约束 / 已确认事实 / 文件路径与行号 / 关键决策 / 待办 / 未决问题 / 最近错误；摘要必须保留可定位信息与 `result_id`/消息区间指针；保留最近 N 轮对话与最近工具结果原文；旧对话摘要 + 原文归档（可追溯）。
- 滚动摘要（增量更新）；摘要进入上下文时在 UI/事件中标注；原文始终可从 trace/artifact 找回。
- 风险与验收（必须写进 003 spec 的 AC）：
  - 关键 identifier 保留率断言：路径、id、数字、错误码、`result_id` 指针不得丢失（不能只测“摘要非空”）。
  - 原文必须先写入 artifact 数据库，并验证可通过 `result_id` 回读；这是摘要出错时唯一的恢复手段。
  - 摘要生成失败或超时必须降级到 L2a 确定性清理，不能抛错中断任务。
- 评估：needle 测试（关键信息藏在长输出尾部/旧轮次）、多文件任务准确率、步数、token；不降准确率才默认开启，保留开关/回退。
- 可选 L2c（subagent 子上下文隔离）：未纳入 003，留作后续候选，有真实需求再立项。

### 004：审批与治理（宪章 2/3/6；in_progress，实现验证完成待验收）

- 显式声明每个工具的读写属性与 scope；执行层校验，不依赖 prompt。
- 写操作/不可逆操作审批关卡（如 `write_file`、`bash` 及未来的外发工具）；审批结果可审计。
- 幂等键与重试去重；`bash` 的沙箱/工作区隔离边界收敛。
- 状态：in_progress（2026-12-23 实现与验证完成，待用户验收；见 `specs/004-approval-governance/` 与 `specs/STATUS.md` 宪章条款台账）。已落盘：5 工具治理声明、scope 前置校验、默认 ask 审批 + 会话授权（auto/deny 显式）、无通道 fail closed、超时拒绝、SQLite approvals / idempotency 台账、原子幂等 claim（`pending / completed / unknown` + 租约）、执行前落盘 fail closed、审批台账 `result_id` 与真实 `created_at / decided_at` 及旧库迁移、Web 审批 API/卡片与 CLI 审批提示；仍不做 OS 级沙箱，生产 / 远程 / 无人值守使用前必须补齐沙箱与策略体系。

### 候选 005：状态持久化与恢复（宪章 10）

- `state` dump/load、会话存储与刷新恢复；解决网页 history 仅在浏览器内存、超过 400 条或 1MB 上限的问题。
- 可复用 003 已落地的 `state.summaries` 与 `summaries` 表，避免每个请求重算摘要；原文仍可从 artifact/trace 追溯。
- 边界与市场对照：见 `docs/design/state-and-memory.md`（005 是会话状态持久化，不是 L3 长期记忆）。

### 候选 006：SSE 流式推送过程事件

- 将过程事件从“请求完成后一次性返回”升级为流式推送，保持可观测性与断线恢复边界清晰。

### 候选 007：artifact / trace 归档与保留策略

- 不自动删除审计证据；归档/压缩、按保留周期清理策略与敏感数据脱敏；明确 `result_id` 回读的可用期。

### 候选 008：L3 跨会话长期记忆 / 检索（有真实需求再做）

- SQLite + FTS5 全文检索先行；表：sessions、messages、artifacts、summaries、facts、pointers；摘要和事实可追溯到原文。
- 确有模糊语义检索需求再加 embedding/向量库（第三方依赖届时再评估）；处理实体/事实去重、过期、冲突、权限与隐私。
- 适用场景：跨会话记忆、长期助手、超大知识库；单会话编码 Agent 先用 L1/L2 足够。
- 与 005 的分层边界及市场记忆形态：见 `docs/design/state-and-memory.md`。

## 8. 002 / 003 决议与落地结果

| # | 问题 | 最终决议（用户 2026-12-21 确认按默认推进） |
|---|---|---|
| 1 | 预算估算方式与阈值 | 字符启发式、零依赖：`TOOL_RESULT_BUDGET_CHARS` 默认 12000（1000–200000）；配合 `KEEP_RECENT_TOOL_RESULTS` 默认 3（0–20）、`OLD_TOOL_RESULT_MAX_CHARS` 默认 360（120–2000） |
| 2 | Artifact 存储介质 | 标准库 `sqlite3` 单库 `ARTIFACT_DIR/artifacts.db`（默认 `agent-lab/artifacts/`）；002 不做自动清理 |
| 3 | 回读工具接口 | `read_tool_result(result_id, start=0, end=None, reason)`；字符偏移分页，默认 4096、单次最大跨度 8192；`result_id` 格式 `^res_[0-9a-f]{12}$` |
| 4 | 钉住规则 | 钉住最近一条非 ok（错误/拒绝）工具结果 + 最近一条 `write_file` 结果；不做显式 pin 参数 |
| 5 | 配置暴露 | 环境变量配置；有效策略通过 `context` 事件的 `context_policy` 返回并在网页策略横幅展示 |
| 6 | 验收评估 | 离线单测 + 真实模型 5 文件长任务追问被压缩内容 + 浏览器实测；对比压缩字符数与回答正确性 |

**落地细节（相对草案的细化）**

- 每次工具调用（ok / error / rejected）都分配自身 `result_id` 并落盘完整 tool 消息 JSON；`read_tool_result` 自身也是工具调用，因此它返回 `source_result_id` 指向被回读的目标 artifact，自身 `result_id` 仍指向本次调用结果。
- 被压缩信封结构：`{"compacted":true,"tool":"...","result_id":"res_...","original_chars":N,"preview":{...},"hint":"..."}`；`bash` 保留 returncode/stdout 头尾/stderr，`read_file` 保留路径/行范围/总行数/前几行，`list_dir` 保留总数/条目预览，`write_file` 保留 path/bytes，错误保留 error/message/retryable。
- 每次模型调用都从 `state.messages` 原文重算压缩；仅替换发给模型的副本；`state.messages` 与 trace 中结果始终完整。无 `result_id` 的旧历史降级为前缀预览并提示重新调用工具。
- **验证证据（2026-12-21）**：全量离线 **38 tests — OK**；Python 文件编译与前端 JS 语法检查通过；真实 `deepseek-flash` 5 文件长任务 7 步完成，预算 12000 下第 5 步起压缩，模型调用 `read_tool_result` 回读 `res_138b25b0aa25` 后正确回答 `NEEDLE_7Q9-ORBIT-4821`；trace `agent-lab/traces/web-20261221-140500-627522.jsonl` 与 SQLite 对账一致；浏览器控制台 0 错误。详见 `specs/002-context-governance/tasks.md`。

### 003：L2b 会话级摘要 + token/窗口预算（2026-12-22）

| # | 问题 | 最终决议 / 落地口径 |
|---|---|---|
| 1 | 计数单位 | 可注入 `TokenCounter`；默认 `HeuristicTokenCounter`（`heuristic-v1`，零第三方依赖：ASCII 约 4 字符/token，非 ASCII 约 1 字符/token）；离线测试可注入固定 stub |
| 2 | 预算与触发 | `MODEL_CONTEXT_TOKENS=64000`、`CONTEXT_TRIGGER_RATIO=0.75`（触发线 `trigger_tokens=48000`）、`RESERVED_OUTPUT_TOKENS=4096`、`L2B_KEEP_RECENT_TURNS=4`、`SUMMARY_TIMEOUT_SECONDS=30`；严格 `total_tokens > trigger_tokens` 才触发；002 的 L2a 字符策略保留为廉价前哨与降级路径 |
| 3 | 摘要生成方式 | 复用当前模型，单次无工具（`tools=[]` 时不发送 `tools/tool_choice`）调用；版本化 prompt `l2b-summary-v1`；8 字段 JSON（goal/constraints/confirmed_facts/files/decisions/todos/open_questions/recent_errors）；摘要调用不计工具步数但记录耗时与 usage |
| 4 | 摘要落盘与原文追溯 | 复用 `ARTIFACT_DIR/artifacts.db` 新增 `summaries` 表；`summary_id` 为 `sum_<12 hex>`；保存摘要 JSON、模板版本、覆盖消息区间、`result_id` 列表、旧段原文快照、token 估算与模型名；旧 `artifacts` 表与 `read_tool_result` 语义不变 |
| 5 | 更新频率与缓存 | 每个模型调用重算预算；仅超阈值且存在旧段时生成；同覆盖区间在本进程内缓存成功/失败结果，命中时 `l2b.status=reused`（或复用失败降级）不重复调用摘要模型 |
| 6 | 失败降级与验收 | 旧段 artifact 缺失/不匹配、摘要调用异常/超时、非法 JSON/字段、摘要不更短、落盘失败均记录 `l2b.status=degraded + degrade_reason` 并降级 L2a，不中断任务；identifier 保留率自动断言（正文或确定性指针必须 100%）；真实模型多轮 needle + `read_tool_result` 回读 + 浏览器展示 0 错误 |

**落地细节**

- 摘要只替换发给模型的临时副本：`model_messages = [system, summary_system_message] + model_messages[old_end:]`；`state.messages`、trace 与 artifact 原文始终不变，`input_preview` 用 `summary_injected/summary_id/summary_range` 标注注入行。
- 旧段校验：旧段中每条 tool 消息必须可解析为带合法 `result_id` 的对象，且 `ArtifactStore.get_result_text(result_id)` 与其完全一致；否则不调用摘要模型，直接降级（`artifact_unavailable:res_xxx` 等）。
- 摘要结构化校验 + 确定性 references（`message_range`、`result_ids`、`source_identifiers{paths,error_codes,key_numbers,key_literals}`）；`preservation.rate` 必须为 1.0，missing 非空即拒绝注入。
- **验证证据（2026-12-22）**：`scripts\test.cmd` → **Ran 55 tests in 8.457s — OK**（002 原 38 项 + 003 新增 17 项）；Python 编译与内联 JS 语法通过；真实 `deepseek-flash` 4 轮 E2E：第 3 轮触发 L2b（`summary_id=sum_e4ff05ec7b06`，覆盖消息 `[1, 8)`，budget before 10185 → after 9165，`saved_tokens=1020`，identifier 13/13 保留率 100%），第 4 轮两次 `read_tool_result` 回读原文确认第 55 行 `NEEDLE_7Q9-ORBIT-4821` 与第 56 行 `status=NOT_FOUND critical_number=4821`，同覆盖区间缓存复用生效；浏览器实测 3 轮、控制台 0 错误。脱敏证据见 `specs/003-context-session-summary/evidence/e2e-summary.json`。

### 004 决议与落地结果（2026-12-23，待用户验收）

- 默认 `ask` + 会话 grant（单次任务运行内有效）；显式 `auto` 保留审计、仅本机受信开关；`deny` 只读拒绝；无 approver 或审批超时按拒绝并返回类型化错误（`APPROVAL_REQUIRED` / `APPROVAL_TIMEOUT`）。
- 执行顺序固定为 schema → scope → 幂等原子 claim → 审批 → 单次执行 → 结果落盘 → complete 幂等台账；`write_file` / `bash` 重放同 key 同参数返回首次结果（`replayed=true` + `original_result_id`），同 key 不同参数返回 `IDEMPOTENCY_CONFLICT`；并行同 key 仅一个 claim 可继续，其余 `IDEMPOTENCY_IN_PROGRESS`；执行前落盘失败零副作用 fail closed；执行后落盘失败转 `unknown` 且同 key 禁止自动重试；拒绝 / 超时释放占位不占工具终态。
- Web 采用同步 `/api/chat` + 进程内 `WebApprovalBroker` + 短轮询 `/api/approvals`（不依赖 SSE）；CLI 交互提示 y/a/n；审批事件带 `approval_id` / `params_summary` / `decision_source` / `latency_ms` 并写入 trace 与 `approvals` 表；审批台账含 `result_id` 与真实 `created_at / decided_at`；超时由外层统一归一为 `APPROVAL_TIMEOUT` 并清理 broker pending，`_decisions` 有界（保留最近 256 条）。
- 验证：2026-12-23 治理加固后 `scripts\test.cmd` **88 tests OK**（001–003 原 56 项无回退 + `test_governance.py` 32 项，其中新增并发 / 故障注入 / 迁移 / Web 超时 8 项回归）；此前真实模型 CLI `ask` 编码闭环（读 → 写 calc.py/test_calc.py → bash 跑 unittest 2 tests OK）与真实浏览器审批卡片点击「本会话始终允许」完成写入、SQLite 台账对账一致、控制台 0 错误为治理加固前留档证据，本轮未重跑真实 E2E。证据见 `specs/004-approval-governance/tasks.md` 与 `evidence/e2e-summary.json`。

## 9. 变更记录

- 2026-12-21 初稿：沉淀 001 后续讨论——协议层/运行层区别、L0–L3 主流做法、001 当前实现与风险、候选 002/003/004 任务草案、002 待确认问题。
- 2026-12-21 002 落地回写：记录 002 六项决议、实现细化与测试/真实模型/浏览器验证结果；002 已标 done，后续候选转为 003/004。
- 2026-12-21 002 收尾补强：Git 基线 + `.gitignore`；新增宪章条款台账与 2/3/6 延后豁免边界；`scripts/test.cmd` 一键验证；运行产物保留策略与脱敏 E2E 证据摘要；候选清单统一为 003（L2b）、004（审批与治理）、005（状态持久化）、006（SSE）、007（artifact/trace 归档）、008（L3）。
- 2026-12-22 003 落地回写：记录 003 六项决议、实现细节与离线/真实模型/浏览器验证结果；003 标 done，候选清单转为 004+（004 建议优先）。
- 2026-12-23 004 落地回写：记录审批治理、幂等与审计实现、79 项离线测试、真实模型 CLI 编码闭环与真实浏览器审批闭环；004 保持 in_progress（任务全勾，待用户验收）。
- 2026-12-23 回归修复：003 摘要校验在 Windows 反斜杠路径下因 JSON 转义不一致误判 identifier 丢失，改为统一 JSON 转义匹配并补回归测试；全量 80 tests OK，004 保持 in_progress 待用户验收（详见 `specs/003-context-session-summary/tasks.md`）。
- 2026-12-23 004 独立复核治理加固：补齐原子幂等 claim（`pending / completed / unknown` + 租约）、执行前落盘 fail closed、执行后落盘失败 `unknown` 禁重试、拒绝 / 超时不占终态、审批台账 `result_id`/真实时间/旧库迁移、Web 超时归一 `APPROVAL_TIMEOUT` 与 pending 清理；全量 88 tests OK，004 保持 in_progress 待用户验收（详见 `specs/004-approval-governance/tasks.md`）。
- 2026-12-22 专题补充：新增 `docs/design/state-and-memory.md`（005/008 边界与市场记忆分层）与 `docs/research/agent-landscape.md`（001–003 市场对标与差距清单）；候选 005/008 加边界链接，候选编号与排期仍以 `specs/STATUS.md` 为准。

