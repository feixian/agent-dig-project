# 001 · 最小可用 Agent · Tasks

状态：done（T1–T13 全部完成，AC1–AC13 已有证据，用户 2026-12-21 验收收口）
图例：[ ] todo   [~] doing   [x] done   [!] blocked

| # | 任务 | 依赖 | 验收（怎么算做完） | 状态 |
|---|---|---|---|---|
| T1 | 搭骨架：agentlab 包 + config + state + messages + prompts | spec approved | `import agentlab` 成功；config 能读 env | [x] |
| T2 | llm/openai_compat.py：真实模型 decide() | T1 | 设 key 后能拿到 tool_calls 或 content 并转成 Decision | [x] |
| T3 | tools/registry + validate + builtin：read_file / write_file / list_dir / bash | T1 | 4 个工具合法调用返回结果；非法工具名 / 参数被拒；越界路径 FORBIDDEN；bash 超时有界 | [x] |
| T4 | loop.py：主循环 + MAX_STEPS + 结果回填 | T2,T3 | 离线 stub Model 测试通过（多步、final、越界、步数上限） | [x] |
| T5 | trace JSONL | T4 | 跑一次生成 jsonl，含 step/type/tool/args/latency_ms/status | [x] |
| T6 | app.py CLI（单次 + 交互） | T4,T5 | `python agent-lab/app.py "任务"` 走通 AC1 | [x] |
| T7 | 离线测试 tests/test_loop.py（AC2/3/4） | T4 | 测试通过 | [x] |
| T8 | live 验收：真实模型跑 AC1 + 记录输出 | T2,T6 | 把真实输出贴进 tasks.md 作证据 | [x] |
| T9 | 网页对话界面：webapp.py + agentlab/web/index.html + tests/test_webapp.py | T6 | GET / 返回页面；POST /api/chat 返回 events+answer+history；多轮历史可用；离线测试通过 | [x] |
| T10 | 过程追踪：context/model 事件（content/reasoning/usage/latency）+ 网页时间线面板 | T4,T9 | 每轮事件含 context + 每步 model + tool；网页可查看输入组装、模型决策、token/耗时、工具结果；测试通过 | [x] |
| T11 | 步数预算可调 + 达上限进度汇总 + 网页继续执行 | T4,T9 | 网页可设 1–100 预算（默认 20）；达上限输出 progress 并保留历史；「继续执行」可追加预算继续；测试通过 | [x] |
| T12 | 决策可见性：判断说明 / 最终决策 / 必填 reason / 实际发送消息预览 + 网页可见展示 | T10 | 工具 schema 的 reason 必填且缺失被拒；model 事件含 content/reasoning/tool_calls[].reason/input_preview；tool 事件含 reason；网页直接显示判断、决策、调用理由与「未返回 reasoning」标注；测试与真实模型/浏览器实测通过 | [x] |
| T13 | 工具输出筛选 + 循环内旧工具结果压缩 + 策略展示 | T3,T10 | read_file 分页截断、list_dir 紧凑、bash 头尾保留；compact_messages 仅压缩更早工具结果（保留最近 3 条、360 字符预览、仅更省时压缩、不改原文）；context/model 事件与网页展示策略与压缩前后字符数；测试与真实模型实测通过 | [x] |

## 验证证据（做完一条贴一条）

| 任务 | 命令 / 输出摘要 |
|---|---|
| T1 | `agent-lab/agentlab/` 包与 CLI/Web/测试均可正常导入；`config.load_config()` 读取 env 由 `test_missing_key_raises_config_error` 覆盖。 |
| T2 | 真实模型调用成功：`[step 1] tool read_file {"path": "README.md"} -> ok (0ms)` → `[step 2] final -> ...`；OpenAI 适配解析 content / reasoning_content / usage 由 `test_openai_compat.py` 2 个测试覆盖。 |
| T3 | `test_multistep_list_and_read_then_final`、`test_unknown_tool_rejected`（UNKNOWN_TOOL）、`test_invalid_argument_rejected`（INVALID_ARGUMENT）、`test_missing_reason_rejected`（reason 必填）、`test_path_traversal_forbidden`（FORBIDDEN）、`test_write_then_read_roundtrip`、`test_bash_timeout`（TIMEOUT）、`test_bash_output_truncated`（头尾保留 + 省略标注）、`test_read_file_pagination_and_truncation`、`test_list_dir_compact_entries` 全部通过。 |
| T4 | `test_multistep_list_and_read_then_final`（3 步完成）、`test_max_steps_stops_with_progress`（max_steps=2 → stopped，progress.tool_call_count=2）通过。 |
| T5 | `test_trace_jsonl_fields` 通过；实际运行生成 `agent-lab/traces/run-*.jsonl` 与 `web-*.jsonl`，事件类型含 `context/model/tool/final/stopped`，每行含 `ts/step/type/tool/args/latency_ms/status`。 |
| T6 | 真实 CLI 单次任务输出：`[step 1] tool read_file {"path": "README.md"} -> ok (0ms)`、`[step 2] final -> ...`、`状态：done  步数：2`；无参数交互模式支持 `/reset` 与 `q`。 |
| T7 | `python -m unittest discover -s agent-lab\tests -v` → **Ran 26 tests — OK**（test_loop 16 个 + test_openai_compat 2 个 + test_webapp 8 个）。 |
| T8 | ① CLI 读 README：done/2 步；② 临时工作区写读 `note.txt`：`write_file -> ok`、`read_file -> ok`、`final`，done/3 步；③ Web 真实模型：「看一下当前目录，读 README.md 和 specs/STATUS.md，然后用 3 条要点总结项目现状」→ done/2 步，1 步内批量 3 个工具调用（list_dir + read_file ×2）并给出总结。 |
| T9 | `GET /` 200；`POST /api/chat` 200；浏览器实测多轮对话与历史保留；`test_webapp.py` 覆盖页面、配置、chat、多轮历史、预算进度与继续、非法请求、health。 |
| T10 | 真实模型响应事件：`context`（model=deepseek-flash、history_count=0、tool_count=4、system_prompt、tools、messages_count、total_chars）→ `model:tool`（content="我先看一下当前目录结构..."、reasoning="Let me list the directory and read the files."、usage={prompt:815, completion:122, total:937}、latency_ms=2320、input_messages=2）→ 3×`tool` → `model:final` → `final`；浏览器实测：显示「过程追踪 2/20 步 · 工具 1 次 · 累计 5159ms · tokens 2466」、「① 输入组装 system + 历史 0 条 + 工具 4 个 共 2 条消息」、每步「模型决定调用 / 模型决定给出最终回答」与耗时 token，控制台无错误。 |
| T11 | ① 真实 API `max_steps=1`：status=stopped，progress={steps_used:1, max_steps:1, tool_call_count:2, tool_counts:{list_dir:1, bash:1}, last_tool:"bash"}，answer 输出进度汇总，history 末尾保留 assistant 进度消息；继续请求 `max_steps=5`：状态 stopped 5/5、16 次工具调用、已读 8 个文件，证明基于历史继续推进；② 浏览器实测：预算改 1 后显示进度框与「继续执行（追加 1 步）」按钮；改预算 3 点击继续，新回复显示「输入组装 system + 历史 5 条 + 工具 4 个 共 7 条消息」「3/3 步 · 工具 6 次 · tokens 6882」，控制台无错误；③ `test_max_steps_stops_with_progress`、`test_chat_max_steps_progress_and_continue` 通过。 |
| T12 | ① 真实 API：「请读取 docs/architecture.md、agent-lab/README.md、agent-lab/agentlab/loop.py、agent-lab/tests/test_loop.py、specs/001-minimal-agent/spec.md 的前 120 行…」→ model step1 content="我先并行读取这 5 个文件的前 120 行。"，5 个 tool_calls 的 reason 分别为「读取架构文档前 120 行」等，5 个 tool 事件均带 reason；② 浏览器实测：每步直接显示「① 模型判断与下一步说明」「② 最终决策：准备执行 5 个工具调用」、各调用「调用理由」与参数；接口未返回 reasoning_content 时显示「接口本次未返回 reasoning_content」；工具卡片摘要显示理由；运行 4 步任务显示 4 个分析块与 7 次工具调用，控制台错误 0；③ `test_model_and_tool_events_expose_judgement_and_reason`、`test_missing_reason_rejected`、`test_context_and_model_events` 通过。 |
| T13 | ① 真实 API 5 文件任务：第 1 步 5 个 read_file 结果各约 3.4–4.4KB，第 2 步 `context_compaction`={compacted_tool_results:2, original_chars:21567, effective_chars:14517, saved_chars:7050}，input_preview 中 2 条标记 compacted；② 浏览器继续推进到 4/20 步，界面显示 3 次压缩（7050 / 10750 / 14701 字符，均保留最近 3 条完整）及策略横幅「工具输出上限：read_file ≤ 120 行 / 4096 字符；list_dir ≤ 100 项；bash ≤ 2048 字符（头 1200 + 尾 600）；上下文压缩：保留最近 3 条…」，工具结果含 truncated/hint/next_start_line；③ 真实 `max_steps=1` 停止进度包含 `decision_notes`（「第 1 步：我先查看工作区结构，然后读取这两个文件。」）；④ `test_old_tool_results_compacted_only_for_model_input`（验证 state.messages 原文未改、仅传入模型副本压缩且小结果不膨胀）、`test_read_file_pagination_and_truncation`、`test_list_dir_compact_entries`、`test_chat_exposes_compaction_after_old_tool_results` 通过；全量 26 tests OK。 |

