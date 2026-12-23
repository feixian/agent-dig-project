# 上下文流转与压缩机制 · 图解导读（Context Flow）

> 状态：机制导读文档（与 002/003 已落地代码对齐，2026-12-22）  
> 关联：`docs/architecture.md`、`docs/design/context-management.md`、`specs/003-context-session-summary/rationale.md`、`specs/003-context-session-summary/spec.md`、`specs/003-context-session-summary/tasks.md`
> 定位：把网页“过程追踪”里看到的一堆字段，翻译成一条能对照界面与代码理解的流水线。规则、决议与验收以关联文档为准，本文只做机制讲解与图解；不重复抄写规范。

## 0. 先记住四句话

1. **`state.messages` 是完整底稿**：系统提示词、历史消息、每次工具结果原文、助手决策都在里面，只追加，不因为压缩而改写。
2. **每次调用模型前，临时生成 `model_messages`**：从底稿出发，依次经过 **L2a → Token 预算 →（超阈值才）L2b**，只把这份临时副本发给模型，调用完即丢弃，下一步重新计算。
3. **L2a 和 L2b 不是一回事**：L2a 是旧工具结果的**类型化预览**（纯规则、不调模型）；L2b 才是通常说的**历史会话摘要**（调模型、8 字段结构化 + 回查指针）。最近几轮对话、最近几条工具结果、最近错误/最近写文件结果会被保留。
4. **`result_id` 指向本地 SQLite 里的原文**：不是提示词组装时自动把原文塞回去，而是模型需要细节时主动调用本地工具 `read_tool_result(result_id, start, end, reason)`，由宿主机查 `artifacts.db`，把片段作为新的 `tool` 消息带回下一轮。

## 1. 角色表：谁存什么、谁会被改

| 名字 | 存在哪 | 是什么 | 会不会被压缩/改写 |
|---|---|---|---|
| `state.messages` | 进程内存（单次 `run()`） | 完整底稿：`system` + 历史 + 当前 `user` + 历次 `assistant` / `tool` 消息 | **不会**，只追加 |
| `model_messages` | 进程内存（临时） | 本次真正发给模型的列表：经过 L2a / L2b 治理的副本 | 每次模型调用前重新生成 |
| `history` | 浏览器保存并随请求提交 | 上一轮返回的 `state.messages[1:]`，下一次请求用来重建底稿 | 不改写；网页目前是**无状态**会话，跨请求不保留服务端状态 |
| `artifacts.db` → `artifacts` 表 | 本地 SQLite | 每次工具结果的完整 JSON 原文，主键 `result_id` | 不自动清理，归档保留 |
| `artifacts.db` → `summaries` 表 | 本地 SQLite | L2b 摘要 JSON、模板版本、覆盖消息区间、`result_id` 列表、旧段原文快照 | 不自动清理，归档保留 |
| `traces/*.jsonl` | 本地文件 | 每步一条审计事件（`context` / `model` / `tool` / `final` / `stopped`） | 不改写，保存完整原文 |
| `context` / `model` / `tool` 事件 | 内存 + trace + 接口响应 | 网页“过程追踪”的数据来源 | 只是观察数据，不参与模型调用 |
| `SUMMARY_PROMPT` / 摘要块 | 模型输入副本 | 较早对话轮次的有损摘要，不是原文 | 只注入 `model_messages`，底稿不变 |

两个编号的格式：

- `result_id`：`res_` + 12 位小写十六进制，例如 `res_28e0658c1991`。每次工具调用（无论 `ok` / `error` / `rejected`）都会生成并落盘。
- `summary_id`：`sum_` + 12 位小写十六进制，例如 `sum_e4ff05ec7b06`。每次成功生成并落盘的 L2b 摘要对应一个。

## 2. 全景图：从一次用户提问到下一次模型调用

```mermaid
flowchart TD
    U["用户提问<br/>message + 上一轮 history"] --> API["POST /api/chat<br/>webapp.py"]
    API --> RUN["loop.run(task, model, history, max_steps)<br/>重建 state.messages 完整底稿"]
    RUN --> PREP["_prepare_model_messages(state.messages)<br/>生成临时副本 model_messages"]
    PREP --> M["model.decide(model_messages, TOOLS)"]
    M -->|final| FIN["state.answer<br/>status = done"]
    M -->|tool_calls| V["validate_tool_call<br/>白名单 + schema + reason 必填"]
    V --> T["执行工具<br/>read_file / write_file / list_dir / bash<br/>或 read_tool_result 本地回读"]
    T --> ART[("artifacts.db<br/>artifacts 表<br/>result_id → 完整原文")]
    T --> MSG["追加到 state.messages<br/>assistant(tool_calls) + role=tool 完整 JSON"]
    MSG --> PREP
    T --> EV["emit tool / model / final 事件"]
    RUN --> TR["traces/*.jsonl"]
    EV --> UI["网页过程追踪<br/>同一批事件渲染"]
    PREP -.->|摘要 / 预览只注入临时副本| M
    ART -.->|read_tool_result 按 result_id 分页取片段| T
```

### 跟着图走一遍

1. 浏览器把本轮 `message` 和上一轮返回的 `history` 一起 `POST /api/chat`。服务端用 `system + history + 当前 user` 重建 `state.messages`（当前网页无服务端会话状态）。
2. 进入循环后，每次调用模型前先执行 `_prepare_model_messages`：它**不会修改 `state.messages`**，只返回本次的 `model_messages`、压缩统计、预算信息和发送预览。
3. 模型返回 `final`：本轮结束，回答写入 `state.answer`。模型返回工具调用：先校验（白名单 + schema + 必填 `reason`），再执行。
4. 工具结果（无论成功、失败、被拒绝）都会：
   - 生成 `result_id`，把完整 JSON 写入 `artifacts.db` 的 `artifacts` 表；
   - 作为一条新的 `role=tool` 消息追加到 `state.messages`；
   - 生成 `tool` 事件，供 trace 与网页展示。
5. 下一步循环回到第 2 步：**再次从完整底稿重新计算** L2a → Token 预算 → L2b，而不是在上一份压缩结果上继续二次压缩。

## 3. 核心问题：每次调用模型前，上下文到底怎么装？

答案可以概括成一句话：**先跑 L2a 得到副本 → 对副本做整请求 Token 估算 → 只有超过阈值才生成或复用 L2b 摘要 → 最终列表发给模型。**

```mermaid
flowchart TD
    S["state.messages<br/>完整底稿，不压缩"] --> L2A{"L2a 触发判断<br/>工具结果条数 > 3<br/>且总字符 > 12000？"}
    L2A -->|否| A0["不压缩<br/>too_few_results / below_budget"]
    L2A -->|是| A1["保留最近 3 条工具结果完整<br/>钉住最近错误 + 最近 write_file<br/>更早工具结果 → 类型化预览 ≤ 360 字符"]
    A0 --> B["Token 估算<br/>system + 工具 schema + L2a 副本消息 + 预留输出"]
    A1 --> B
    B --> T{"total_tokens > 触发线？<br/>默认 64000 × 0.75 = 48000"}
    T -->|否| OUT["直接发送 L2a 副本<br/>l2b.status = not_needed"]
    T -->|是| C{"有更早连续轮次？<br/>保留最近 N 轮"}
    C -->|否| OUT2["l2b.status = unavailable<br/>只保留最近轮次，沿用 L2a"]
    C -->|是| CR{"旧段 tool 结果都能在<br/>artifacts.db 校验一致？"}
    CR -->|否| DEG["降级 L2a 副本<br/>l2b.status = degraded"]
    CR -->|是| CACHE{"同覆盖区间<br/>进程内缓存命中？"}
    CACHE -->|成功| REUSE["复用摘要<br/>l2b.status = reused<br/>0ms / 0 tokens"]
    CACHE -->|失败| DEG
    CACHE -->|未命中| CALL["摘要模型调用<br/>tools=[]，单次，超时默认 30s"]
    CALL -->|成功并通过校验| OK["摘要写入 summaries 表<br/>l2b.status = generated"]
    CALL -->|超时 / 非法 / 丢 identifier / 不更短 / 落盘失败| DEG
    REUSE --> INJ["模型输入副本 =<br/>system + L2b 摘要块 + 保留的最近轮次"]
    OK --> INJ
    DEG --> L2AOUT["模型输入副本 =<br/>L2a 副本"]
    OUT --> SEND["发送给模型"]
    OUT2 --> SEND
    L2AOUT --> SEND
    INJ --> SEND
```

### 3.1 关卡 1：L2a 工具结果类型化预览（纯规则，不调用模型）

代码入口：`agent-lab/agentlab/loop.py` 的 `compact_messages`。

**触发条件（两者同时满足才压缩）：**

- 所有 `role=tool` 消息的条数 **大于** `KEEP_RECENT_TOOL_RESULTS`（默认 3）；
- 且所有 `role=tool` 消息的 `content` 总字符 **大于** `TOOL_RESULT_BUDGET_CHARS`（默认 12000）。

否则不压缩：条数不够时 `trigger_reason=too_few_results`，字符没超时 `trigger_reason=below_budget`。

**触发后保留谁：**

- 最近 3 条工具结果完整保留；
- 额外“钉住”最近一条错误/拒绝结果（结果 JSON 带 `error` 字段）和最近一条 `write_file` 结果；
- 其余更早的旧工具结果替换为**类型感知预览信封**（预览预算默认 360 字符）。

信封结构类似：

```json
{"compacted":true,"tool":"read_file","result_id":"res_28e0658c1991","original_chars":4407,"preview":{"path":"...","start_line":1,"end_line":102,"total_lines":130,"truncated":true,"lines_preview":["..."]},"hint":"..."}
```

不同工具保留的要点不同：`read_file` 留路径/行范围/总行数/前几行；`list_dir` 留路径/总数/条目预览；`bash` 留 `returncode` / `stdout` 头尾 / `stderr`；`write_file` 留路径与字节数；错误留 `error` / `message` / `retryable`。只有在信封确实比原文更短时才替换；没有 `result_id` 的旧历史退化为前缀预览并提示重新调用工具。

### 3.2 关卡 2：Token 预算（决定要不要上 L2b）

代码入口：`agent-lab/agentlab/context_budget.py`、`config.py`。

默认估算器 `heuristic-v1`（零第三方依赖）：非 ASCII 字符约 1 字符 = 1 token，ASCII 约 4 字符 = 1 token，另加每条消息 4 tokens、每个工具 schema 8 tokens 的固定开销。

一次请求的预算拆分：

```
输入估算 input_tokens = system + 工具 schema(5 个) + 全部消息（使用 L2a 副本）
总预算   total_tokens = input_tokens + reserved_output_tokens（默认预留 4096）
触发线   trigger_tokens = model_context_tokens × context_trigger_ratio
默认值   64000 × 0.75 = 48000；严格 total_tokens > 48000 才触发 L2b
```

注意：**准备输出答案的空间（`RESERVED_OUTPUT_TOKENS`）也算在总预算里**，避免“输入看着没满，但加上回答就撞窗口”。

### 3.3 关卡 3：L2b 会话级摘要（只在超阈值时发生）

代码入口：`agent-lab/agentlab/loop.py` 的 `_prepare_model_messages`、`agent-lab/agentlab/summaries.py`。

1. **切旧段**：按 `role=user` 切分对话轮次，保留最近 `L2B_KEEP_RECENT_TURNS` 轮（默认 4 轮）与当前任务；其余较早的连续区间 `[old_start, old_end)` 才允许摘要；`system` 不参与摘要。若没有更早轮次，`l2b.status=unavailable`。
2. **先校验旧段原文可回查**：旧段中每条 `tool` 消息必须能解析为带合法 `result_id` 的 JSON，且 `ArtifactStore.get_result_text(result_id)` 与消息内容**完全一致**。校验不通过就不调用摘要模型，直接降级。
3. **查缓存**：同一覆盖区间 `[old_start, old_end)` 在本次 `run()` 内已有成功/失败结果时直接复用（`reused`，0ms、0 tokens），不重复调用摘要模型。
4. **调用摘要模型**：复用当前模型，`tools=[]`、单次、带超时（默认 30s）；要求输出 8 字段 JSON：`goal`、`constraints`、`confirmed_facts`、`files`、`decisions`、`todos`、`open_questions`、`recent_errors`。这次调用不计入工具步数，但耗时与 usage 会记录在事件里。
5. **确定性引用与校验**：除模型写的摘要正文外，宿主端自动抽取 references：覆盖消息区间、涉及的全部 `result_id`、路径 / 错误码 / 关键数字 / 关键标记。**identifier 保留率必须为 100%**（摘要正文或确定性指针里能看到）；缺失即拒绝注入。
6. **必须真的更短**：把摘要块拼回模型输入后重新估算，若总 token 没有比摘要前更小，按 `summary_not_smaller` 降级。
7. **写入 summaries 表**：保存 `summary_id`、模板版本、覆盖区间、`result_id` 列表、摘要 JSON、旧段原文快照、估算信息。UI/事件里展示 `summary_id`、覆盖区间、`identifier 保留率`。
8. **只替换临时副本**：成功时模型输入变成

```
model_messages = [system] + [一条 L2b 摘要 system 消息] + 原 L2a 副本中 old_end 之后的最近轮次
```

`state.messages`、trace 与 `artifacts.db` 里的原文都不变。

> 细节：摘要模型看到的旧段是 L2a 副本（若 L2a 已压缩，旧工具结果可能是类型化信封）；而 `references` 的 identifier 抽取与 `summaries` 表的旧段原文快照来自完整底稿 `state.messages`。

**失败一律降级**：摘要超时、模型报错、返回工具调用、非法 JSON、缺字段、丢失 identifier、摘要不更短、落盘失败、旧段 artifact 缺失/不匹配，都会把 `l2b.status` 记为 `degraded` 并带 `degrade_reason`，然后**沿用 L2a 副本继续执行任务**，不会抛错中断。

若摘要后仍然高于阈值，事件里 `still_over_threshold=true`；本轮不会为了压到阈值以下反复摘要，因为最近 N 轮与最近工具结果必须原样保留。

## 4. L2a 与 L2b 对照：最容易混淆的两个概念

| 维度 | L2a 工具结果类型化预览 | L2b 会话级摘要 |
|---|---|---|
| 压缩对象 | 更早的 `role=tool` 消息内容 | 更早的连续对话轮次（`user` / `assistant` / `tool` 整段） |
| 触发条件 | 工具结果条数 > 3 **且** 总字符 > 12000 | 整请求 token 估算（含预留输出）> 窗口 × 比例 |
| 实现手段 | 确定性规则，无模型调用 | 复用当前模型，单次无工具调用，8 字段 JSON |
| 产物 | `compacted` 信封：`tool` / `result_id` / `original_chars` / `preview` / `hint` | `summary_id` + 摘要正文 + 确定性 `references` |
| 原文可回查方式 | 信封带 `result_id`，用 `read_tool_result` 回读 | 摘要带 `result_ids` + 覆盖区间；`summaries` 表有旧段原文快照 |
| 失败行为 | 不存在“失败”，信封不比原文短就保留原文不替换 | 任何一步失败自动降级到 L2a（`degraded` + 原因） |
| 额外成本 | 纯 CPU | 一次模型调用（同覆盖区间会缓存复用；E2E 实测一次摘要调用约消耗 4k tokens） |
| 是否写数据库 | 不写（只是输入副本里的信封） | 成功摘要写入 `summaries` 表（摘要 + 原文快照） |

### 图 3：消息列表组装前后示意（以 keep_recent_turns = 2 为例）

`state.messages`（完整底稿，索引从 0 开始）：

```text
[0] system     SYSTEM_PROMPT
[1] user       第 1 轮：读取 e2e-report.txt
[2] assistant  tool_call: read_file(...)
[3] tool       read_file 完整结果 JSON（result_id=res_28e0658c1991，4407 字符）
[4] assistant  第 1 轮最终回答
[5] user       第 2 轮：长回答任务
[6] assistant  第 2 轮最终回答
[7] user       第 3 轮：回忆旧信息（当前任务）
```

按 `role=user` 切轮：user 在索引 1、5、7；保留最近 2 轮 → 旧段是 `[1, 5)`（第 1 轮），新段从 `old_end=5` 开始。

发给模型的临时副本 `model_messages`：

```text
[0] system     SYSTEM_PROMPT（原样）
[1] system     [L2b 会话摘要] summary_id=sum_e4ff05ec7b06
               covered_message_range: [1, 5)
               result_ids: ["res_28e0658c1991"]
               summary_record: {goal, constraints, confirmed_facts, files, ...}
               references: {message_range, result_ids, source_identifiers}
[2] user       第 2 轮：长回答任务（原样）
[3] assistant  第 2 轮最终回答（原样）
[4] user       第 3 轮：回忆旧信息（当前任务）
```

如果 L2a 在旧段里的工具结果上触发过，因为旧段被 L2b 整段替换，这些 L2a 信封也随之不再出现；最近轮次里的旧工具结果若满足 L2a 条件，仍以类型化预览形式保留。

## 5. `result_id` 与 `read_tool_result`：回读是本地唤起还是塞进提示词？

简短回答：**提示词里只放工具声明与 `result_id` 指针；真正的原文在本地 SQLite。模型需要细节时主动发起一次工具调用 `read_tool_result`，宿主机才去查库。**

```mermaid
sequenceDiagram
    participant U as 用户
    participant W as webapp / loop
    participant M as 模型
    participant DB as artifacts.db
    U->>W: POST /api/chat
    W->>M: model_messages（L2a 信封或 L2b 摘要里带 result_id）
    M-->>W: tool_call read_tool_result(result_id, start, end, reason)
    W->>W: validate_tool_call（白名单 + schema + reason 必填）
    W->>DB: SELECT content FROM artifacts WHERE result_id = ?
    DB-->>W: 存档的完整工具结果 JSON 文本
    W->>W: 按字符偏移切片 content[start:end]
    W->>DB: 本次回读结果也生成新 result_id 并 save_result
    W->>W: 作为新 role=tool 消息追加进 state.messages
    W->>M: 下一步 model_messages 中看到回读片段
```

### 5.1 `result_id` 怎么产生、原文存在哪

- 每次工具调用结束后，宿主机生成新的 `result_id`，把结果 dict 补上 `result_id` 再序列化成完整 JSON 字符串。
- 这个 JSON 字符串原样写入 SQLite `artifacts` 表的 `content` 列，同时作为 `role=tool` 消息的 `content` 追加进 `state.messages`。
- `rejected`（白名单/schema 校验未通过）和 `error`（工具返回错误）也照样落盘、照样有 `result_id`。

### 5.2 模型怎么知道可以回读

两种提示同时存在：

- **工具声明**：`TOOLS` 里始终包含 `read_tool_result` 的 schema（参数：`result_id`、`start`、`end`、`reason`）；系统提示词明确写了“`compacted=true` 或出现 L2b 摘要块时，需要精确细节就回读原文，不要猜测”。
- **数据里的指针**：L2a 信封里有 `compacted: true`、`result_id`、`preview`、`hint`；L2b 摘要块里有 `summary_id`、`result_ids`、`covered_message_range`、`references`。

### 5.3 关键澄清：不是“组装提示词时自动展开原文”

- 组装 `model_messages` 时，**不会**把所有 `result_id` 对应的原文重新拉进上下文；否则压缩就失去意义。
- `read_tool_result` 是 5 个本地工具之一（其余是 `read_file`、`write_file`、`list_dir`、`bash`）；调用它和调用其他工具一样，要过白名单、schema、`reason` 校验。
- 名字是 `read_tool_result`，不是 `get_result_id` 或 `get_result`。

### 5.4 回读调用本身也会产生新结果

`read_tool_result` 返回的对象包含：`source_result_id`（被回读的旧 id）、`tool`、`step`、`status`、`start`、`end`、`total_chars`、`content`（切片文本）、`truncated`、以及截断时的 `next_start`。

这次回读调用的结果同样会：生成自己的新 `result_id` 落盘、追加成一条新的 `role=tool` 消息到 `state.messages`、进入下一轮 `model_messages`（通常会被“最近 3 条完整保留”覆盖，所以模型下一步能直接读到回读片段）。默认每次 4096 字符、单次最大跨度 8192 字符；未知 id 返回 `NOT_FOUND`，非法参数返回 `INVALID_ARGUMENT`。

## 6. 用一次真实 E2E 数字把闭环串起来

以下数字来自脱敏证据 `specs/003-context-session-summary/evidence/e2e-summary.json`（运行配置：窗口 12000、触发比例 0.5 → 触发线 6000、预留输出 4096、保留最近 2 轮、估算器 `heuristic-v1`）。

| 阶段 | 发生了什么 | 关键数字/字段 |
|---|---|---|
| 第 1 轮 | 模型调用 `read_file`、`bash`、`read_file` 读取 `e2e-report.txt`，产生 3 个 `result_id` | `res_28e0658c1991`、`res_aaee14785815`、`res_aeab7c2e03c4` |
| 第 2 轮 | 模型不调工具，输出约 3755 字符的长回答，把会话 token 推高 | 为第 3 轮触发 L2b 做铺垫 |
| 第 3 轮 | 调用模型前估算 `total_tokens=10185` > 6000 → 触发 L2b；旧段 `[1, 8)` 生成摘要 | `summary_id=sum_e4ff05ec7b06`；identifier 13/13，保留率 100% |
| 第 3 轮注入后 | 摘要块（含引用）替换旧段；预算从 10185 降到 9165 | `saved_tokens=1020`；摘要调用用量 4168 tokens、耗时约 13.4s |
| 第 3 轮回答 | 模型只凭摘要与回查指针回答，并诚实标注“行号只能确定区间，不能确定是第 55 还是第 56 行” | 说明摘要是有损工作索引，不冒充原文 |
| 第 4 轮 | 模型两次调用 `read_tool_result` 回读 `res_28e0658c1991` 与 `res_aeab7c2e03c4`；第 2 步同覆盖区间缓存复用 | `statuses = generated / reused / reused`；`reused_cache` 0ms、0 tokens |
| 第 4 轮回答 | 回读原文后确认第 55 行是 `NEEDLE_7Q9-ORBIT-4821`，第 56 行是 `status=NOT_FOUND critical_number=4821` | 摘要 → 指针 → 本地回读 → 新 tool 消息 → 下一步回答 完成闭环 |

这段数字同时说明两件容易忽略的事：

1. **`saved_tokens=1020` 是“模型输入窗口口径”省下来的**，不是总成本省了 1020；生成摘要本身额外调用了一次模型（该次用量 4168 tokens）。所以 L2b 的收益在长会话后续轮次里摊薄，短任务不该轻易摘要。
2. 摘要丢失了“两行内容没有行号标签”这种细节，模型没有硬猜，而是用 `read_tool_result` 回读原文确认。这正符合“**摘要只是工作索引，不是事实来源**”的设计原则。

## 7. 对照网页“过程追踪”怎么看

网页展示的数据全部来自事件对象，按下面顺序读就能还原一次模型调用：

| 网页显示 | 对应字段/来源 | 含义 |
|---|---|---|
| 输入组装：`system + 历史 N 条 + 工具 5 个共 M 条消息` | `context` 事件 | 本轮开始时从 `history + 当前 user` 重建的底稿规模；此时还没压缩 |
| 历史消息 N 条 | `context.history_count` | 浏览器随请求带来的上一轮 `state.messages[1:]` 条数 |
| 本次发送 M 条 · X 字符 | `model` 事件的 `input_messages` / `input_chars` | **经过 L2a / L2b 后真正发给模型的消息数与字符数** |
| 上下文预算：窗口 / 触发线 / 保留条数 / 预览上限 | `context_policy`、`context_compaction` | 当前配置与 L2a 触发统计（`triggered` / `trigger_reason` / `pinned`） |
| Token 预算：before → after、`saved_tokens` | `context_budget` | 摘要前（L2a 副本）与摘要后（最终副本）的整请求估算 |
| L2b 状态：`generated` / `reused` / `degraded` / `unavailable` / `not_needed` | `l2b.status` | 是否触发摘要、是否复用、是否降级 |
| `summary_id` / 模板 `l2b-summary-v1` / 覆盖消息 `[1, 8)` / 保留最近 2 轮 | `l2b` | 哪个摘要、覆盖哪段底稿、保留策略 |
| 覆盖段 `result_id` 列表 | `l2b.result_ids` | 旧段里所有工具结果的指针，回读入口就在这里 |
| 已校验的结构化摘要与确定性指针 | `l2b.summary`、`l2b.references` | 8 字段摘要 + 消息区间/路径/错误码/关键数字等 |
| identifier 保留率 100% · checked · missing | `l2b.preservation` | 自动断言结果；100% 才允许注入 |
| 摘要模型调用：状态 / 耗时 / 估算 / 用量 | `l2b.summary_call` | `generated` 时记录真实耗时与 usage；`reused` 时为 `reused_cache`、0ms、0 tokens |
| ① 模型判断与下一步说明 | `model.content` | 模型显式返回的文字，不是隐藏思维链 |
| reasoning_content（接口提供时显示） | 模型响应字段 | 模型服务返回的推理字段；未提供时为空 |
| ② 最终决策：调用 xxx + 参数/理由 | `model.tool_calls` | 白名单工具名、完整参数、`reason` |
| ③ 实际发送的消息列表 | `input_preview` | 每行 role / 字符数 / 预览；`summary_injected=true` 标出 L2b 注入位置，`compacted=true` 标出 L2a 信封 |
| 工具结果 `res_xxx` · 已落盘 | `tool` 事件 | `result_id`、`artifact_persisted`、完整结果（网页可展开） |

## 8. 常见误解与边界

- **“L2a 就是摘要吧？”** 不是。L2a 是确定性的类型化预览信封，不调用模型、不做语义改写；只有 L2b 才是 LLM 生成的结构化摘要。
- **“工具结果超过 12000 字符就压缩？”** 不够准确：还要工具结果条数超过 3 条；条数 ≤ 3 时不压缩（`too_few_results`）。
- **“压缩后历史就丢了？”** 不会。`state.messages`、trace、`artifacts.db` 都保留原文；压缩只发生在每次发送给模型的临时副本里。
- **“摘要写得好就可以当原文用？”** 不可以。摘要必然有损，所以必须带 `result_ids` 与覆盖区间；精确内容走 `read_tool_result` 回读。
- **“`result_id` 回读是提示词组装时自动做的？”** 不是。提示词里只有工具声明与指针；模型主动发 `tool_call: read_tool_result` 时才查 SQLite。
- **“回读会污染底稿吗？”** 回读结果是一条普通的新 `role=tool` 消息，追加进底稿；底稿只追加，不改写旧内容。
- **“网页显示的摘要只有前 1000 字符，是不是模型也只看到 1000 字符？”** 不是。网页展示为排版截断了 `summary`/`references` 的显示文本；注入给模型的是完整的摘要块（含 `summary_record` 与 `references`）。
- **“L2b 缓存跨请求也有效吗？”** 目前只在**一次 `run()` 处理过程内**有效（同覆盖区间复用）；网页请求之间不保存服务端会话状态，每次请求重新从 `history` 重建底稿并重新计算。跨请求摘要/状态持久化是候选 005。
- **“摘要后还超阈值怎么办？”** 本轮不会再反复摘要，保留最近轮次与工具结果，事件标 `still_over_threshold=true`；这是有意的边界，避免为了省钱把近期关键信息也压没。
- **“`reasoning_content` 是你们让模型暴露的隐藏思维链吗？”** 不是。这是模型接口自己返回的字段，接口不返回就没有；页面标题已注明“模型显式返回的文字，不是隐藏思维链”。
- **“为什么不用向量库/RAG？”** 当前阶段只解决会话内窗口管理；跨会话长期记忆（L3）是后续候选，有真实需求再做。

## 9. 机制与代码、测试对照

| 机制 | 主要代码位置 | 对应测试 |
|---|---|---|
| 完整底稿、循环、L2a、L2b 编排 | `agent-lab/agentlab/loop.py` | `agent-lab/tests/test_loop.py` |
| L2a 类型化预览与触发统计 | `agent-lab/agentlab/loop.py` -> `compact_messages` | `agent-lab/tests/test_loop.py` |
| Token 估算与阈值 | `agent-lab/agentlab/context_budget.py` | `agent-lab/tests/test_context_budget.py` |
| L2b prompt / 8 字段校验 / identifier 保留 / 摘要块渲染 | `agent-lab/agentlab/summaries.py` | `agent-lab/tests/test_summaries.py` |
| SQLite artifact store、`read_tool_result`、summaries 表 | `agent-lab/agentlab/artifacts.py` | `agent-lab/tests/test_artifacts.py` |
| 网页接口与事件 | `agent-lab/webapp.py`、`agent-lab/agentlab/web/index.html` | `agent-lab/tests/test_webapp.py` |
| 模型协议适配（空 tools 不发送 tools 字段） | `agent-lab/agentlab/llm/openai_compat.py` | `agent-lab/tests/test_openai_compat.py` |

一键验证（仓库根目录）：

```bat
scripts\test.cmd
```

## 10. 相关 canonical 文档

- 整体架构与模块职责：`docs/architecture.md`
- 上下文治理规则、002/003 决议与 004+ 候选：`docs/design/context-management.md`
- 003 阶段阐述（Why）：`specs/003-context-session-summary/rationale.md`
- 003 正式规格（What）：`specs/003-context-session-summary/spec.md`
- 003 计划与验收证据（How）：`specs/003-context-session-summary/plan.md`、`specs/003-context-session-summary/tasks.md`
- 脱敏 E2E 证据：`specs/003-context-session-summary/evidence/e2e-summary.json`
- 阶段进度与宪章台账：`specs/STATUS.md`

