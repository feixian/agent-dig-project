# 002 · 上下文与工具结果治理（L1 完整化 + L2a 升级）· Spec

状态：done（用户 2026-12-21 确认按默认方案推进；T1–T8 已完成，AC1–AC8 已通过离线测试、编译与真实模型/浏览器验证，证据见 tasks.md）
最后更新：2026-12-21
依赖：001 已 done；设计输入见 `docs/design/context-management.md`

## 1. 目标

在 001 的工具循环基础上，把「工具结果可找回 + 上下文按预算压缩 + 压缩预览类型感知」做完整：每次工具返回都有 `result_id` 并落盘到 artifact store；被压缩的旧工具结果可按 `result_id` 分页回读原文；压缩由字符预算阈值触发，保留最近 3 条并钉住最近错误/最近写入；前端与事件透明展示策略、预览类型与压缩前后差异。

## 2. 范围

### 要做
- Artifact 存储：每次工具执行结果（完整工具消息 JSON，受 001 L0 输出上限约束）写入本地 SQLite（默认 `agent-lab/artifacts/artifacts.db`，env `ARTIFACT_DIR` 可改），生成 `result_id`；结果与 `tool` 事件都带 `result_id`。
- 新增 `read_tool_result` 工具：按 `result_id` 分页回读原文片段，必填 `reason`；走白名单 + schema + 输出上限；支持 `start` / `end` 字符偏移（默认 4096、单次最多 8192），返回 `total_chars / end / truncated / next_start`。
- 类型感知预览（确定性，不调用 LLM）：按工具分别提取关键字段生成压缩信封 `{"compacted":true,"tool":...,"result_id":...,"original_chars":...,"preview":{...},"hint":"..."}`；`read_file` 保留路径/行号/总数/前几行；`list_dir` 保留路径/总数/条目预览；`bash` 保留 returncode/stdout 头尾/stderr 关键段；`write_file` 保留 path/bytes；错误结果保留 error/message/retryable。
- 预算触发：`tool_result_budget_chars`（默认 12000）判断所有 `role=tool` 消息 content 总字符；未超过预算或工具结果条数 ≤ `keep_recent` 时不压缩；超过时压缩旧结果，且仅在压缩后更短时才替换。
- 保留与钉住：默认保留最近 3 条工具结果完整；钉住最近一条非 ok（错误/拒绝）工具结果与最近一条 `write_file` 结果，不参与淘汰；`state.messages` 与 trace 原文始终完整，不二次压缩。
- 可配置：env `KEEP_RECENT_TOOL_RESULTS`、`TOOL_RESULT_BUDGET_CHARS`、`OLD_TOOL_RESULT_MAX_CHARS`、`ARTIFACT_DIR`；`context_policy` 随 `context` 事件返回并在 UI 展示。
- Prompt 与 UI：SYSTEM_PROMPT 增加 `read_tool_result` 及「compacted 结果不完整，需要细节时按 result_id 回读」规则；UI 策略横幅、模型决策、工具卡片展示预算/钉住规则、类型化预览、result_id、压缩触发原因与前后字符数。
- 测试与实测：更新既有测试以适配工具数 4→5 与预算触发；新增 artifact / read_tool_result / 类型化预览 / 预算触发 / 钉住 / 原文不变 / 事件字段测试；真实模型 + 浏览器端到端验证。

### 不做
- 向量数据库、embedding、RAG、跨会话长期记忆（L3）
- LLM 逐条摘要工具输出；L2b 会话级摘要 compaction（留到 003）
- subagent 子上下文隔离、审批/人工确认、状态落盘恢复、SSE 流式推送
- artifact 自动过期清理（002 只落盘；清理策略在环境/文档中记录，后续再加）
- 不改变 001 既有四个工具的参数语义（工具结果仅新增 `result_id` 字段；工具集新增 read_tool_result）

## 3. 用户故事
- 用户让 Agent 读多份大文件并追问旧文件某段内容：旧工具结果被压缩后，模型能用 `read_tool_result(result_id, start, end)` 读回原文并正确回答，而不是只凭 360 字符前缀猜测。
- 用户查看过程追踪时，能直接看到本次是否触发压缩、为什么触发、保留了哪些完整结果、钉住了哪条错误/写入结果、每条被压缩结果对应哪个 `result_id` 和怎样回读。
- 用户可从网页配置/环境变量调整保留条数与字符预算，短任务不被无谓压缩，长任务按预算控制上下文。
- 开发者新增/修改工具时，artifact 落盘与压缩预览由 loop 统一处理，工具实现仍只关心自身业务与 L0 输出上限。

## 4. 验收标准（可验证）
- [x] AC1：每次工具调用结果（ok / error / rejected）都写入 artifact store，tool 结果与 tool 事件含 `result_id`；用 `result_id` 能取回与 tool 消息完全一致的完整结果 JSON（受 L0 上限约束）。（test_artifacts_persisted_for_ok_error_and_rejected + 真实 trace DB 对账）
- [x] AC2：`read_tool_result(result_id, start=0, end=None, reason=...)` 可回读任意片段；默认 ≤4096 字符、单次最大跨度 8192；超出末尾时返回实际 end 与 `truncated/next_start`；未知 id → `NOT_FOUND`；缺少 reason / 非法 start/end / 跨度超限 / 格式不符 → `INVALID_ARGUMENT`。（test_artifacts.py 全组 + test_read_tool_result_unknown_id_and_missing_reason）
- [x] AC3：被压缩工具结果信封含 `compacted=true / tool / result_id / original_chars / preview / hint`；`bash` 预览包含 returncode、stdout 头尾与 stderr（若存在）；`read_file` 含 path/行范围/total_lines/前几行；`list_dir` 含 total 与条目预览；错误结果含 error/message；只有压缩后更短才替换；无 result_id 的历史消息可降级为前缀预览。（test_typed_previews_pins_and_legacy_fallback）
- [x] AC4：工具结果总字符 ≤ `TOOL_RESULT_BUDGET_CHARS` 时不触发压缩；> 预算时保留最后 `KEEP_RECENT_TOOL_RESULTS`（默认 3）条完整，更早的结果被压缩；最近错误与最近 write_file 结果被钉住保持完整；小结果不被包装膨胀。（test_budget_below_does_not_compact、test_typed_previews_pins_and_legacy_fallback）
- [x] AC5：每次模型调用的压缩基于 `state.messages` 原文重新计算，不对压缩结果二次压缩；`state.messages` 与 trace 中 `result` 始终完整（含 result_id），仅传给模型的副本被替换；`input_preview` 正确标记 `compacted`。（test_old_tool_results_compacted_only_for_model_input、test_run_budget_trigger_readback_and_state_unmodified）
- [x] AC6：`context` 事件包含 `context_policy`（keep_recent / old_max_chars / tool_result_budget_chars / pin_last_error / pin_last_write / type_aware_preview）；`model` 事件 `context_compaction` 含 `triggered / trigger_reason / tool_result_chars / tool_result_budget_chars / compacted_tool_results / saved_chars / pinned`；`tool` 事件含 `result_id` 与 `artifact_persisted`；网页策略横幅、模型决策、工具卡片展示这些信息，浏览器控制台 0 错误。（test_context_and_model_events、test_webapp.py、真实浏览器实测）
- [x] AC7：SYSTEM_PROMPT 包含 read_tool_result 与「compacted 不完整需回读」规则；真实模型（deepseek-flash）长任务验证：读取 5 个大文件后追问被压缩旧文件的具体内容，模型能使用 `read_tool_result` 回读并正确回答；真实 API 与浏览器实测均通过。（trace web-20261221-140500-627522.jsonl + 浏览器答案 NEEDLE_7Q9-ORBIT-4821）
- [x] AC8：全量离线测试通过（001 原有测试适配更新 + 002 新增测试；无第三方依赖）；所有 Python 文件编译检查通过；旧功能（cli/web、步数预算/继续执行、可见决策链、输出上限）无回归。（Ran 38 tests — OK + py_compile 全通过）

## 5. 决议记录（原 Open Questions）
| # | 问题 | 结论（用户 2026-12-21 确认按默认执行） |
|---|---|---|
| Q1 | 预算估算方式与阈值 | 字符启发式（不引入 tokenizer）：`TOOL_RESULT_BUDGET_CHARS=12000`、`KEEP_RECENT_TOOL_RESULTS=3`、`OLD_TOOL_RESULT_MAX_CHARS=360`，均可 env 配置 |
| Q2 | Artifact 存储介质 | 标准库 `sqlite3`，单库 `ARTIFACT_DIR/artifacts.db`，默认 `agent-lab/artifacts/`；002 不做自动清理 |
| Q3 | 回读工具接口 | `read_tool_result(result_id, start=0, end=None, reason)`；按字符偏移分页，默认 4096 / 最大跨度 8192；`result_id` 格式 `^res_[0-9a-f]{12}$` |
| Q4 | 钉住规则 | 钉住最近一条非 ok 工具结果 + 最近一条 `write_file` 结果；不做显式 pin 参数 |
| Q5 | 配置是否暴露 | env 配置；有效策略通过 `context_policy` 随事件返回并在 UI 显示 |
| Q6 | 验收评估 | 单测 + 长任务真实模型（5 文件追问被压缩内容）+ 浏览器实测；对比压缩字符数/回答正确性 |

## 6. 变更记录
- 2026-12-21 初稿并 approved：基于 `docs/design/context-management.md` 第 7 节候选 002 与第 8 节待确认项，用户确认按默认方案推进、要求完成必须经测试验证达到预设要求
- 2026-12-21 实现与验证完成并标 done：T1–T8 全部完成；离线 38 测试、全量 py_compile、JS 语法检查、真实模型 5 文件长任务与浏览器端到端验证全部通过；实现细化见 tasks.md（read_tool_result 自身 result_id 与 source_result_id 分离）

