# 002 · 上下文与工具结果治理（L1 完整化 + L2a 升级）· Plan

状态：done（设计与契约在实现前确定；T1–T8 已实现并通过离线测试、编译与真实模型/浏览器验证；2026-12-21）
依赖：spec.md 已 approved；001 已 done

## 1. 方案总览

```text
loop.run(task, model, history, max_steps, artifact_store=None)
  ├─ 读配置：keep_recent / old_max_chars / budget / artifact_db_path
  ├─ 建或复用 ArtifactStore（SQLite：result_id ↔ 完整工具结果 JSON）
  ├─ tools_decl = TOOLS（含 read_tool_result）
  ├─ context 事件（output_policy + context_policy）
  └─ while running:
       1) compact_messages(state.messages, policy)：
            - 统计 tool 结果总字符；≤ budget 或数量 ≤ keep → 不压缩
            - 否则：保留最近 keep 条；钉住最近错误/最近 write；其余按工具类型生成预览信封
            - 仅当信封比原文短才替换；state.messages 原文不改
       2) model.decide(model_messages, TOOLS)
       3) final → 结束
       4) tool → validate（白名单=TOOL_SCHEMAS + schema）
            → 执行（TOOL_FUNCS 4 个 + 绑定 artifact_store.read_tool_result）
            → 生成 result_id，result["result_id"]=id，写 artifact store
            → 回填 tool 消息（含 result_id）→ tool 事件（含 result_id/artifact_persisted）
       5) 达 max_steps → progress（补 artifact 摘要）→ stopped
  每步写 JSONL trace
```

## 2. 设计契约（design-first）

### 2.1 调用方用法（caller inward）

```text
# webapp / CLI（不变）
state = run(task, model, max_steps=..., history=history, trace_path=...)
# 测试或调用方需要隔离存储时：
state = run(task, model, artifact_store=ArtifactStore(tmp_db))

# 模型/工具层（模型看到的新工具）
read_tool_result(result_id="res_ab12cd34ef56", start=0, end=4096, reason="回读被压缩的架构文档")
# → {source_result_id, tool, step, status, start, end, total_chars, content, truncated, next_start?}
# loop 会再为这次 read_tool_result 调用分配自己的 result_id（落盘本调用结果），因此两种 id 不冲突
```

### 2.2 领域模型与所有权

| 概念 | Owner | 规则/状态 |
|---|---|---|
| 工具结果原文 | `ArtifactStore`（`agentlab/artifacts.py`） | 以 `result_id` 为键存完整 tool 消息 JSON（含 result_id）；生成 id；分页读取；一次操作一个 SQLite 连接（适配 ThreadingHTTPServer 并发） |
| 压缩策略与预览 | `loop.compact_messages` | 读 `context_policy`；按预算/保留条数/钉住规则决定候选；按工具类型生成预览信封；只改发给模型的副本 |
| 工具输出 L0 上限 | `tools/builtin.py` | 各工具自身输出上限与分页/hint；不感知 artifact/压缩 |
| 工具声明与白名单 | `tools/registry.py` + `validate.py` | `TOOLS` 声明 5 个工具（含 read_tool_result）；`TOOL_SCHEMAS` 为校验白名单；`TOOL_FUNCS` 只放 4 个无运行时依赖的 workspace 工具 |
| 工具执行绑定 | `loop.run` | 每次运行构造 `executors = dict(TOOL_FUNCS); executors["read_tool_result"] = artifact_store.read_tool_result`；统一 validate → execute → artifact 落盘 → 回填 |
| 配置与默认值 | `config.py` | env 读取与边界钳制；默认 3 / 360 / 12000 / `agent-lab/artifacts` |
| 过程可见性 | `loop` 事件 + `web/index.html` | context_policy、context_compaction、input_preview、tool.result_id/artifact_persisted；UI 只渲染，不含策略逻辑 |

### 2.3 核心接口

```python
# agentlab/artifacts.py
class ArtifactStore:
    def __init__(self, db_path: Path): ...        # 建目录与表（若无）
    def new_result_id(self) -> str: ...            # "res_" + 12 hex（uuid4）
    def save_result(self, result_id, *, tool, step, call_id, status, args, content) -> None
    def get_result_text(self, result_id) -> str | None
    def read_tool_result(self, result_id, start=0, end=None, reason="") -> dict

# agentlab/loop.py
CONTEXT_POLICY 由 config 的当前 env 值构造
compact_messages(messages, *, keep_recent, old_max_chars, tool_result_budget_chars, pin_last_error=True, pin_last_write=True)
    -> (model_messages, stats, flags)
run(..., artifact_store=None)
```

`ArtifactStore` 表结构（SQLite）：

```sql
CREATE TABLE IF NOT EXISTS artifacts (
  result_id TEXT PRIMARY KEY,
  created_at TEXT NOT NULL,
  step INTEGER,
  tool TEXT,
  call_id TEXT,
  status TEXT,
  args_json TEXT,
  content TEXT NOT NULL,
  original_chars INTEGER NOT NULL
);
```

### 2.4 模块边界与依赖方向

- `artifacts.py` 只依赖标准库（sqlite3 / json / uuid / datetime / pathlib），不依赖 loop、tools、web；可被 loop 与未来 L3 复用。
- `loop.py` 依赖 config / artifacts / tools.registry / tools.builtin.OUTPUT_POLICY / tools.validate；负责编排与策略，不直接写 SQL。
- `tools/registry.py` 只声明 TOOLS/TOOL_SCHEMAS/TOOL_FUNCS；`validate.py` 用 TOOL_SCHEMAS 做白名单，不再用 TOOL_FUNCS 判断存在性。
- `builtin.py` 保持无状态、无存储依赖；`read_tool_result` 的存储实现归 `ArtifactStore`，通过 loop 绑定进执行器，避免工具函数持有全局可变状态。
- `web/index.html` 仅消费事件字段；不读 SQLite。

### 2.5 备选方案对比

| 决策点 | 方案 A（采用） | 方案 B（落选） | 理由 |
|---|---|---|---|
| Artifact 存储介质 | SQLite 单库 `artifacts.db`（stdlib sqlite3） | 每个 result 一个 JSON 文件 | A 原子写入、按 id 查询、便于后续 L3 事实/摘要表；B 可读性好但文件碎片、清理与并发更麻烦 |
| result_id 位置 | 写入工具结果 JSON 内部（模型可见）+ tool 事件冗余 | 只放 tool 事件 | 跨轮 history 只传 messages；若 id 不在消息里，下一轮压缩旧历史时无法给出可回读指针 |
| 压缩触发 | 字符预算（总 tool 字符 > 阈值） + 最近 N + 钉住 | 固定"工具条数 > 3 就压缩"（001 做法） | 按预算更贴近上下文实际占用；短任务不压缩；可配置；保留 001 的 keep=3 语义 |
| 预览策略 | 类型感知字段（bash 保留 stderr/头尾等） | 原始字符串前 360 字符（001 做法） | 原前缀可能丢掉 stderr；类型感知确定性提取关键字段，无需额外 LLM 调用 |
| read_tool_result 实现归属 | ArtifactStore 方法，loop 绑定为执行器 | 写成无状态 builtin 函数 / 全局单例 | 避免全局可变状态；存储所有权单一；builtin 保持无状态可测 |

### 2.6 真实场景走查

1. **正常短任务**：读 1–3 个文件 → 工具结果数 ≤ keep 或总字符 ≤ budget → 不压缩；tool 结果含 result_id，可按需回读。
2. **长任务压缩与回读**：5 个 read_file 各约 4KB（总 ~20KB > 12000）→ 保留最近 3 条完整，最旧 2 条转类型化预览（带 result_id + hint）；模型若追问被压缩文件的具体行，调用 `read_tool_result(id, start, end)` 取回完整原文。
3. **bash stderr**：`returncode != 0` 且 `stderr` 较长 → 预览包含 returncode、stdout 头尾与 stderr 片段；错误原文可用 result_id 回读。
4. **最近错误/写入钉住**：第 1 步 write_file、第 2 步 bash 报错、其后又读多个大文件 → 即使写入/错误结果已在最近 3 条之外，仍保持完整，不被压缩。
5. **小结果**：list_dir 返回 114 字符 → 即使触发预算，信封比原文长则不替换，`compacted_tool_results` 不计。
6. **无 result_id 的旧历史**：旧版本 history 中的 tool 消息无 result_id → 预览降级为原始前缀 + hint「请重新调用对应工具」；不报错。
7. **非法回读**：未知 id → NOT_FOUND；缺 reason / 非法 start/end / 跨度 > 8192 / result_id 格式不符 → validate 或函数返回 INVALID_ARGUMENT，不崩溃。
8. **跨轮历史**：上一轮的 tool 消息参与总字符统计与最近窗口；result_id 在历史消息 JSON 中保留，下一轮仍可回读。
9. **并发 web 请求**：两个请求同时写 artifact store → 每次操作独立 sqlite 连接 + 主键 id 随机，不共享连接/游标。
10. **`state.messages` 不变性**：每步压缩只改副本；最终 history 中 tool 消息始终完整原文，trace 中 result 完整。

## 3. 文件清单

| 文件 | 职责 / 变更 |
|---|---|
| `agent-lab/agentlab/artifacts.py`（新增） | `ArtifactStore`：SQLite 落盘、result_id、分页回读 |
| `agent-lab/agentlab/config.py` | 新增 env 读取与默认值/边界：keep_recent / old_max_chars / tool_result_budget_chars / artifact_dir / artifact_db_path |
| `agent-lab/agentlab/loop.py` | 接入 ArtifactStore、result_id、预算触发、类型化预览、钉住、新 stats/context_policy、执行器绑定 read_tool_result |
| `agent-lab/agentlab/prompts.py` | SYSTEM_PROMPT 增加 read_tool_result 与压缩回读规则 |
| `agent-lab/agentlab/tools/registry.py` | 新增 read_tool_result 声明；TOOL_SCHEMAS 含 5 个工具；TOOL_FUNCS 仍 4 个 workspace 工具 |
| `agent-lab/agentlab/tools/validate.py` | 白名单判断改用 TOOL_SCHEMAS |
| `agent-lab/agentlab/web/index.html` | 策略横幅/上下文面板显示预算与钉住；模型事件显示触发原因/类型化预览/result_id；工具卡片显示 result_id/落盘状态 |
| `agent-lab/tests/test_artifacts.py`（新增） | ArtifactStore 存取/分页/未知 id/参数边界 |
| `agent-lab/tests/test_loop.py` / `test_webapp.py` | 适配工具数 5 与新策略；新增压缩预算/钉住/类型预览/回读/原文不变/事件字段测试 |
| `agent-lab/README.md`、`docs/architecture.md`、`docs/design/context-management.md`、`specs/STATUS.md`、`specs/002-...` | 同步实现、验收证据与状态 |

## 4. 工具清单（002：5 个）

| 工具 | 参数 | 行为 | 边界 |
|---|---|---|---|
| read_file / write_file / list_dir / bash | 同 001（含必填 reason） | 同 001 | 同 001 L0 上限 |
| read_tool_result | result_id, start=0, end=None, reason | 从 artifact store 按字符偏移读取旧工具结果片段 | result_id 格式 `^res_[0-9a-f]{12}$`；默认 4096 字符、最大跨度 8192；未知 id → NOT_FOUND；走 reason 必填与 schema 校验 |

## 5. 压缩信封与策略字段

压缩信封（写入模型输入副本的 tool message content 字符串）：

```json
{
  "compacted": true,
  "tool": "bash",
  "result_id": "res_ab12cd34ef56",
  "original_chars": 2210,
  "preview": {
    "returncode": 1,
    "stdout_head": "...",
    "stdout_tail": "...",
    "stderr": "...",
    "truncated": true
  },
  "hint": "已压缩；需要完整原文请调用 read_tool_result(result_id=\"res_ab12cd34ef56\", start=0)"
}
```

`context_policy`（context 事件 + UI）：`keep_recent_tool_results`、`old_tool_result_max_chars`、`tool_result_budget_chars`、`pin_last_error`、`pin_last_write`、`type_aware_preview`。

`context_compaction` stats（model 事件）：`original_chars`、`effective_chars`、`saved_chars`、`compacted_tool_results`、`keep_recent_tool_results`、`old_tool_result_max_chars`、`tool_result_budget_chars`、`tool_result_chars`、`triggered`、`trigger_reason`（`too_few_results` / `below_budget` / `budget_exceeded`）、`pinned`（[{tool, result_id, reason}]）。

## 6. 配置默认值

| env | 默认 | 范围/说明 |
|---|---|---|
| `KEEP_RECENT_TOOL_RESULTS` | 3 | 0–20；最近多少条 tool 消息保留完整 |
| `OLD_TOOL_RESULT_MAX_CHARS` | 360 | 120–2000；预览文本的字符预算 |
| `TOOL_RESULT_BUDGET_CHARS` | 12000 | 1000–200000；所有 tool 消息 content 总字符超过该值才压缩 |
| `ARTIFACT_DIR` | `agent-lab/artifacts`（仓库根下） | artifact sqlite 目录；测试/用户可用 env 改到临时目录 |

## 7. 影响面与安全事实（change-impact 预分析）

进入实现前识别的受影响契约（实现后复核并补证据）：
- 工具数量 4 → 5：`context.tool_count`、`model` 收到的 tools 声明、`test_context_and_model_events` / `test_webapp` 断言需更新；`TOOL_FUNCS` 仍 4 个，但白名单改按 `TOOL_SCHEMAS` 判断。
- 压缩触发条件变化（固定 >3 条 → 预算 >12000 且 >3 条）：已有测试 `test_old_tool_results_compacted_only_for_model_input` 与 `test_chat_exposes_compaction_after_old_tool_results` 使用 4 次大文件 read_file（总字符 >12k）仍触发；需确认断言仍成立并补小结果不压缩测试。
- tool 结果 JSON 新增 `result_id` 字段：检查所有对 result 精确相等的断言；现有断言均为字段级（`entries`/`content`/`truncated` 等），应兼容；需要新增 result_id 断言。
- `compact_messages` stats 新增字段/信封结构变化：已有测试只断言 `compacted_tool_results`/`saved_chars` 等旧字段，保留旧字段名；新增断言覆盖新字段。
- `state.messages` 仍保持完整原文（新增 result_id 但内容不变）：`history` 回传与 `test_chat_keeps_history_across_turns` 不破坏。
- 环境变量新增：默认值保持无配置时行为可预测；测试必须设置 `ARTIFACT_DIR` 到临时目录避免污染仓库；`config.load_config()` 既有必填 key 行为不变。
- 默认 artifact 路径在仓库下（`agent-lab/artifacts/`）：会新增 sqlite 文件；这是运行产物，README/文档写明，测试不写入真实路径。

## 8. 风险与取舍
- SQLite 每次操作新连接：并发安全、实现简单；高频场景可再优化连接池（本阶段不需要）。
- 字符预算阈值是启发式而非精确 token：零依赖、可解释；后续 003 再做 token 估算与 LLM 会话摘要。
- artifact 不做自动清理：长期运行会累积；本阶段先保证可追溯，清理策略列为后续项。
- 类型化预览仍是确定性提取，不调用 LLM；不会丢 stderr/路径等关键字段，但极长多段内容仍只预览片段，完整细节靠 result_id 回读。
- 模型若忽略 hint 不主动回读：通过 prompt 明示 + 预览 hint 指向 result_id + 真实模型长任务验证来降低风险。

## 9. 留给下一阶段的缝
- `ArtifactStore` 表结构可扩展 summary / facts / session_id / expires_at → 003/004 的会话摘要与长期记忆。
- `context_policy` / `context_compaction` 字段为后续 token 预算、按模型窗口动态阈值提供接口。
- `read_tool_result` 可按 result_id 回读，为后续摘要与原文对照、审计与评测提供基础。
- 事件结构不变 → 后续 SSE 流式推送与 UI 复用。

## 10. 实现落地与验证记录（2026-12-21）

- T1–T8 全部完成；详见 `tasks.md`。
- 与草案的细化：每次工具调用（含 `read_tool_result`）都由 loop 分配自身 `result_id` 并落盘；`read_tool_result` 响应使用 `source_result_id` 指向被回读的目标 artifact，从而同时满足「自身可追溯」与「目标可回读」。
- 离线测试：`Ran 38 tests — OK`（新增 6 项 artifact 测试 + 6 项循环/压缩/回读测试，既有测试适配工具数 4→5 与预算触发）；全部 Python 文件 `py_compile` 通过。
- 真实模型 + 浏览器：5 文件长任务 7 步完成；预算 12000 下第 5 步起触发压缩，模型调用 `read_tool_result` 回读 `res_138b25b0aa25` 后正确回答 `NEEDLE_7Q9-ORBIT-4821`；trace `agent-lab/traces/web-20261221-140500-627522.jsonl` 与 SQLite 原文/回读片段对账一致；浏览器控制台 0 错误。

