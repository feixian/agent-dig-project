# 003 · 会话级摘要与上下文窗口预算（L2b）· Plan

状态：approved（实现前定稿；Q1–Q6 按 spec 默认建议确认，2026-12-22）
依赖：spec.md 已 approved；002 已 done

## 1. 方案总览

```text
loop.run(task, model, history, max_steps, artifact_store, token_counter, summary_model)
  ├─ 读 valid context_policy（002 字符策略 + 003 token/摘要策略）
  ├─ 构造完整原始 state.messages：system + history + 本次 task + 后续工具轮次（永不改原文）
  └─ while running:
       0) 步数上限 → stopped + progress（保持 002 行为）
       1) L2a：compact_messages(state.messages) 生成模型输入副本（确定性、无模型调用）
       2) Token 预算：估算 system + tools schema + 全部消息 + reserved_output
            - total_tokens <= trigger_tokens → 不触发 L2b、不调用摘要模型
            - 超阈值 → 求旧段边界（保留最近 N 轮 user-turn 与当前任务）
       3) L2b（仅超阈值时）：
            - 无旧段 → 记录 unavailable；继续使用 L2a
            - 校验旧段全部 tool 结果已有 result_id 且可从 artifact store 回读
            - 同覆盖区间命中本进程缓存 → 复用结果；不重复摘要
            - 未命中 → 用 L2a 后的旧段副本 + 版本化摘要 prompt 调摘要模型（无 tools、可超时）
            - 解析/校验 JSON；合并确定性指针（message_range / result_ids / source_identifiers）
            - 先持久化 summaries 表（summary_id + 摘要 + 旧段原文快照）
            - 只把摘要块插入 model_messages：system + summary_block + 最近段
            - 失败任意一步 → 记录 degraded + 原因，回退 L2a，不中断任务
       4) model.decide(model_messages, TOOLS)；事件带 L2a / context_budget / l2b / input_preview
       5) 校验 → 执行工具 → 落 artifact → 回填 state.messages → 写 trace
```

## 2. 文件清单

| 文件 | 职责 |
|---|---|
| `agent-lab/agentlab/context_budget.py` | 新增：`TokenCounter` 协议、`HeuristicTokenCounter`（零依赖保守估算）、整请求 token 拆分估算与阈值判定 |
| `agent-lab/agentlab/summaries.py` | 新增：版本化摘要 prompt、摘要请求构造、JSON 解析/字段校验、identifier 提取与保留率校验、摘要块渲染 |
| `agent-lab/agentlab/config.py` | 新增 token/窗口/摘要 env 读取、默认值、边界钳制；`context_policy()` 暴露有效值 |
| `agent-lab/agentlab/artifacts.py` | 新增 `summaries` 表、`new_summary_id`、`save_summary`、`get_summary`；保持 artifacts 表与回读契约不变 |
| `agent-lab/agentlab/llm/openai_compat.py` | tools 为空时省略 `tools`/`tool_choice`，支持单次无工具摘要调用 |
| `agent-lab/agentlab/prompts.py` | SYSTEM_PROMPT 增加摘要块是概览、精确内容需 `read_tool_result` 回读的规则 |
| `agent-lab/agentlab/state.py` | `AgentState` 增加 `summaries` 元数据列表（不含替换后的输入副本） |
| `agent-lab/agentlab/loop.py` | 编排 L2a → token 预算 → L2b → 摘要落盘/注入/缓存/降级；扩展 model 事件与 input_preview |
| `agent-lab/agentlab/web/index.html` | 展示 token 预算、L2b 状态、覆盖区间、summary_id、保留项、降级原因、摘要注入行 |
| `agent-lab/tests/test_context_budget.py` | 新增 token 估算、拆分口径、阈值、可注入 stub 与配置钳制测试 |
| `agent-lab/tests/test_summaries.py` | 新增摘要解析/校验、identifier 保留率、指针/原文快照、非法输出测试 |
| `agent-lab/tests/test_artifacts.py` | 扩展 summaries 表保存/回读与 summary_id 格式测试 |
| `agent-lab/tests/test_loop.py` | 扩展触发/不触发、原文不变、回读前置、缓存、降级、input_preview/事件测试 |
| `agent-lab/tests/test_openai_compat.py` | 扩展无 tools 请求体不发送 `tools`/`tool_choice` 的断言 |
| `agent-lab/tests/test_webapp.py` | 扩展 API 返回 L2b 事件与网页字段测试 |
| `specs/003-context-session-summary/` | 回写 spec/plan/tasks/rationale 与脱敏端到端证据 |
| 文档 | `specs/STATUS.md`、`docs/architecture.md`、`docs/design/context-management.md`、根/子目录 README |

## 3. 接口与数据结构

### 3.1 TokenCounter 与预算估算

```python
class TokenCounter(Protocol):
    def count_text(self, text: str) -> int: ...

class HeuristicTokenCounter:
    name = 'heuristic-v1'
    # CJK/全角按 1 字符≈1 token；其余按 ceil(字符数/4)
    def count_text(self, text: str) -> int: ...

def estimate_request_tokens(
    messages: list,
    tools: list,
    *,
    token_counter=None,
    reserved_output_tokens: int = 0,
) -> dict:
    # 返回 system_tokens / tool_schema_tokens / conversation_tokens /
    # input_tokens / reserved_output_tokens / total_tokens
```

口径：
- 每条消息固定开销 4 tokens，内容按 `count_text`，`tool_calls` 序列化后另计；
- 每个工具声明固定开销 8 tokens，schema JSON 另计；
- `input_tokens = system_tokens + tool_schema_tokens + conversation_tokens`；
- `total_tokens = input_tokens + reserved_output_tokens`；
- `context_trigger_tokens = floor(model_context_tokens * context_trigger_ratio)`（默认 48000）；
- 触发条件：`total_tokens > context_trigger_tokens`。阈值与预留都完整回显在事件里，避免口径黑箱。

### 3.2 配置（env 可配并钳制）

| env | 默认 | 范围 | 说明 |
|---|---:|---:|---|
| `MODEL_CONTEXT_TOKENS` | 64000 | 1024–2000000 | 模型上下文窗口（估算口径） |
| `CONTEXT_TRIGGER_RATIO` | 0.75 | 0.10–0.95 | 触发比例，默认阈值 48000 |
| `RESERVED_OUTPUT_TOKENS` | 4096 | 128–32768 且 ≤ 窗口 1/2 | 为回答预留的输出空间 |
| `L2B_KEEP_RECENT_TURNS` | 4 | 1–50 | 保留最近 N 个 user 起始的完整轮次（至少含当前任务） |
| `SUMMARY_TIMEOUT_SECONDS` | 30 | 1–300 | 单次摘要模型调用硬超时 |
| `L2B_KEEP_RECENT_TOOL_RESULTS` | — | — | 复用 002 `KEEP_RECENT_TOOL_RESULTS`，不新增重复配置 |
| `L2B_OLD_TOOL_RESULT_MAX_CHARS` | — | — | 复用 002 `OLD_TOOL_RESULT_MAX_CHARS`，确保 L2a 降级语义唯一 |

`context_policy()` 在原 6 个 002 字段外追加：`model_context_tokens`、`context_trigger_ratio`、`context_trigger_tokens`、`reserved_output_tokens`、`l2b_keep_recent_turns`、`summary_timeout_seconds`、`token_counter`。

### 3.3 摘要数据结构与存储

摘要模型输出仅包含 8 个业务字段（全部可校验）：

```json
{
  "goal": "string（必填、非空）",
  "constraints": ["string"],
  "confirmed_facts": ["string"],
  "files": ["path:line-range — 说明"],
  "decisions": ["string"],
  "todos": ["string"],
  "open_questions": ["string"],
  "recent_errors": ["error_code: message"]
}
```

校验通过后，确定性生成摘要记录：

```json
{
  "template_version": "l2b-summary-v1",
  "summary": { "...8 fields..." },
  "references": {
    "message_range": {"start": 1, "end": 8, "message_count": 7},
    "result_ids": ["res_..."],
    "source_identifiers": {
      "paths": ["src/a.py"],
      "error_codes": ["NOT_FOUND"],
      "key_numbers": ["55"],
      "key_literals": ["NEEDLE_7Q9-ORBIT-4821"]
    }
  },
  "preservation": {
    "rate": 1.0,
    "missing": [],
    "via_source_pointers": ["..."]
  }
}
```

SQLite `summaries` 表：

```sql
CREATE TABLE IF NOT EXISTS summaries (
  summary_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  template_version TEXT NOT NULL,
  message_start INTEGER NOT NULL,
  message_end INTEGER NOT NULL,
  result_ids_json TEXT NOT NULL,
  summary_json TEXT NOT NULL,
  original_messages_json TEXT NOT NULL,
  original_chars INTEGER NOT NULL,
  token_estimate INTEGER,
  model TEXT
);
```

`ArtifactStore.new_summary_id()` 生成 `sum_<12 hex>`；`save_summary(...)` 先落库；`get_summary(summary_id)` 可取回摘要与覆盖段原文快照。摘要不允许二次摘要：缓存与更新都以 `state.messages` 原始旧段为输入。

### 3.4 事件字段

- `context.context_policy`：002 字段 + 003 有效预算配置。
- 每次 `model` 事件（成功/错误都带上下文信息）：
  - `context_compaction`：002 L2a stats（保持兼容）；
  - `context_budget`：`token_counter`、窗口/阈值/预留、before/after 的拆分与总量、`triggered`、`trigger_reason`、`saved_tokens`；
  - `l2b`：`attempted`、`status`（`not_needed|unavailable|generated|reused|degraded`）、`trigger_reason`、`summary_id`、`template_version`、`covered_start/end`、`kept_recent_turns`、`result_ids`、`degraded`、`degrade_reason`、`summary_call`（摘要调用耗时/usage/估算 token，不计入工具步数）；
  - `input_preview`：新增可选 `summary_injected`、`summary_id`、`summary_range` 行，区别于 L2a 的 `compacted/preview_type`。

### 3.5 运行入口与依赖方向

```python
run(task, model, *, max_steps=..., verbose=False, trace_path=None, history=None,
    artifact_store=None, token_counter=None, summary_model=None) -> AgentState
```

- 未传 `token_counter` 使用 `HeuristicTokenCounter()`；未传 `summary_model` 复用 `model`。
- `context_budget.py` 仅依赖标准库；`summaries.py` 依赖 messages/artifacts/context_budget；`loop.py` 编排；web 只渲染事件，不含策略逻辑。
- 002 的 5 个工具声明/schema/执行契约、`result_id` 语义、L2a 行为保持不回退。

## 4. 关键流程

### 4.1 旧段边界（保留最近 N 轮与当前任务）

1. system 消息固定保留，不参与摘要。
2. 非 system 消息按 `role == user` 切轮：每个 user 开启一轮，直到下一个 user 前。
3. 保留最后 `L2B_KEEP_RECENT_TURNS` 轮（至少 1 轮，因此当前任务永不被摘要）。
4. 若总轮数 ≤ N，无旧段：超阈值时记录 `status=unavailable / reason=only_recent_turns`，继续 L2a，不调用摘要模型。
5. 旧段为连续前缀 `[旧段起点, 保留段起点)`；边界绝不在一个 user 轮次中间或 assistant/tool 对之间切开。

### 4.2 原文前置与失败降级

按顺序检查：
1. 旧段所有 tool 消息可解析且带合法 `result_id`；
2. `artifact_store.get_result_text(result_id)` 非空且与该 tool 消息原文一致；
3. 摘要模型调用未超时、未报错、未返回 tool_call；
4. 模型返回内容可解析为 JSON 对象并通过 8 字段/非空校验；
5. 摘要记录与原文快照已成功写入 `summaries` 表。

任一项失败都：记录 `l2b.status=degraded` 与稳定原因（如 `no_old_turns`、`missing_result_id`、`artifact_unavailable:res_xxx`、`summary_timeout`、`summary_model_error`、`invalid_summary_output`、`summary_persist_failed`），对当前覆盖区间缓存失败状态，继续使用 L2a；不抛未处理异常、不影响 final/stopped。

### 4.3 同覆盖区间缓存

- 仅在超阈值时检查缓存，键为 `(start, end)`（本阶段内旧段来自原始 `state.messages`，索引稳定）。
- 成功：复用同 `summary_id` 与摘要块，不再调用摘要模型；事件 `status=reused`。
- 失败：复用失败结果，不重复尝试；事件仍标降级。
- 不在摘要结果再摘要；如果边界变化则对原始旧段重新生成。

## 5. 依赖与配置

- 无新增第三方 Python 依赖；摘要模型调用复用 `OpenAIModel`，离线测试用可注入 stub。
- 不新增外部服务/数据库；复用 `ARTIFACT_DIR/artifacts.db`，旧数据库启动时自动 `CREATE TABLE IF NOT EXISTS summaries`。
- 所有 env 读取集中在 `config.py`，非法值回退默认并钳制到合法范围。

## 6. 风险与取舍

| 风险 | 取舍 / 缓解 |
|---|---|
| 启发式 token 估算与真实 tokenizer 偏差 | 默认口径保守且可注入精确适配器；事件明确标注 `heuristic-v1`，不宣称精确计量 |
| 摘要模型遗忘 identifier | prompt 强制保留 + 服务端确定性提取并挂入 `references/source_identifiers` + 自动计算保留率；缺失不注入 |
| 摘要调用本身消耗 token/耗时 | 仅超阈值触发；按覆盖区间缓存；事件单独记录摘要调用估算 token/耗时 |
| 浏览器传入的历史 artifact 缺失 | 使用前逐条校验回读；缺失则安全降级 L2a，而不是生成无法回查的摘要 |
| 摘要改写导致受保护内容丢失 | 只替换模型输入副本；`state.messages`/trace/artifact/旧段原文快照不改；精确内容走 `read_tool_result` |
| 摘要模型无响应 | 摘要调用用守护线程 + 队列实现硬超时；超时记录降级原因，不拖住主流程 |
| 单轮超长任务无旧轮次可摘要 | 不破坏最近轮次原则，交由 L2a 处理旧工具结果；事件说明 `only_recent_turns` |

## 7. 留给下一阶段的缝

- 004：在摘要/工具/状态入口上加审批关卡与幂等键，本阶段不引入。
- 005：`state.summaries` 与 `summaries` 表已可序列化/回读，后续可做跨请求会话持久化与刷新恢复，避免每个 web 请求重算同一摘要。
- 006：事件已结构化，后续可直接映射为 SSE 推送。
- 007：`summaries` 与 `artifacts` 同库，后续归档策略需同时处理原文快照与摘要记录（归档/压缩，不自动删除）。
- 008：L3 跨会话检索可复用 `summary_id/result_id` 指针与原文快照，不在本阶段引入向量库。

