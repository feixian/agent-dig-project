# 001 · 最小可用 Agent（真实大模型 + 工具调用）· Spec

状态：done（AC1–AC13 已验证，用户 2026-12-21 确认收口）
最后更新：2026-12-21

## 1. 目标
接入真实大模型（OpenAI 兼容 API），让模型自己分析用户任务、决定是否调用工具、调用哪个工具去完成最基础的操作，并给出回答；整条链由 CLI 与网页对话界面跑通，并在网页端透明展示输入组装、模型决策、工具执行与停止/继续过程。

## 2. 范围

### 要做
- 真实大模型接入（OpenAI 兼容 `/chat/completions` + `tools` / function calling；默认按当前 DeepSeek 网关环境，可换任意兼容端点）
- 系统提示词（角色、工具使用规则、避免重复调用与编造）
- 完整消息历史（system / user / assistant tool_calls / tool 结果），支持多轮对话
- 工具注册表 + 白名单 + 执行前参数校验
- 4 个基础工具：read_file / write_file / list_dir / bash；每次调用必须带必填 `reason` 参数说明调用目的
- 工具输出策略：read_file 默认 ≤120 行 / 4096 字符并支持 start_line/end_line 分页；list_dir 只返回紧凑名称列表（≤100 项）；bash 输出 ≤2048 字符（保留头 1200 + 尾 600，中间标注省略）
- 循环内上下文压缩：每次调用模型前保留最近 3 条工具结果完整，更早的工具结果压缩为 360 字符预览（仅在更省字符时压缩，state.messages 原文不变）
- bash 有超时、输出上限，cwd 固定在工作区
- 循环：组装上下文 → 模型决策 → 校验 → 执行 → 回填 → 直到 final 或达到步数预算
- 每步结构化 trace（JSONL）：context / model / tool / final / stopped
- CLI 入口（单次任务 + 无参数进入交互）
- 网页对话界面：对话气泡、过程追踪面板、工具调用卡片、多轮历史、清空对话
- 过程追踪：展示每次请求的输入组装（system prompt、历史消息预览、工具集声明、步数预算、输出与压缩策略）与每步模型决策（模型判断与下一步说明、结构化最终决策、工具名/调用理由/参数、接口返回的 reasoning 字段、本次实际发送消息预览、压缩前后字符数、token 用量、决策耗时）及工具执行结果
- 步数预算：默认 20（env `MAX_STEPS` 可改，范围 1–100）；网页可按任务设置 1–100 的预算；达到上限时输出结构化进度汇总并保留历史，可点击「继续执行」追加预算接着做

### 不做（本阶段）
- 跨轮摘要式记忆压缩、精确 token 预算（本阶段只做工具输出上限与循环内旧工具结果预览压缩；state.messages 原文全量保留，过程追踪展示压缩前后字符数）
- 状态落盘 / checkpoint / 杀进程恢复
- 审批、HITL、幂等 / 重试
- eval 平台、RAG、multi-agent
- 实时流式推送（当前为一次请求完成后返回完整过程事件；SSE 流式留到下一阶段）

## 3. 用户故事
- 用户输入一句任务（如「看看 README.md 讲了什么」「列一下目录」），Agent 自己调工具完成并回答。
- 用户在浏览器里以对话方式查看每步工具调用、模型决策、耗时与 token 消耗，判断是否跑偏或浪费。
- 用户能直接看到模型在每步调用前的判断文字、最终决策以及每个工具调用的理由/参数；工具输出按上限筛选，旧结果进入模型前被压缩为预览，过程追踪里标明压缩前后差异，便于排查跑偏与 token 浪费。
- 用户可按任务复杂度调整步数预算；达到预算时能看到已完成进度并继续执行，而不是只收到一句强制停止。
- 开发者只改环境变量即可切换模型（BASE_URL / MODEL / KEY）。
- 开发者新增工具只需：写声明 + 写实现，其余代码不动。

## 4. 验收标准（可验证）
- [x] AC1：配置好模型环境变量后，CLI 与网页对话均能完成需要调工具的多步任务，并打印/展示完整轨迹和最终回答。（tasks T6/T8/T9）
- [x] AC2：模型给出白名单外工具名 → `UNKNOWN_TOOL`，不执行。（test_unknown_tool_rejected）
- [x] AC3：参数不合法（缺必填 / 类型错 / pattern 不符 / 多余字段）→ 执行前拒绝 `INVALID_ARGUMENT`。（test_invalid_argument_rejected）
- [x] AC4：步数预算硬上限生效，失控模型会被 `stopped` 并给出进度汇总。（test_max_steps_stops_with_progress）
- [x] AC5：trace jsonl 每步一条，至少含 step、type、tool、args、latency_ms、status。（test_trace_jsonl_fields + 实际运行生成文件）
- [x] AC6：缺 key 时清晰报错，不裸崩。（test_missing_key_raises_config_error；CLI/Web 捕获并输出中文提示）
- [x] AC7：离线测试（stub Model）覆盖 AC2 / AC3 / AC4 并通过。（20 tests OK）
- [x] AC8：4 个工具都能被模型调通：read_file / write_file / list_dir / bash。（真实模型 + 离线测试，见 T8）
- [x] AC9：越界路径（工作区外）被拒绝；bash 超时 / 输出超限被截断并正常返回。（test_path_traversal_forbidden / test_bash_timeout / test_bash_output_truncated）
- [x] AC10：网页端每轮回复显示过程追踪：可展开查看输入组装（系统提示词、历史消息预览、工具集与预算）与每步模型决策（工具调用、模型返回说明、接口提供的 reasoning、token 用量、耗时）及工具执行结果；真实模型与浏览器实测通过。（T10）
- [x] AC11：步数预算可在网页按任务设置（1–100，默认 20）；达到上限时输出结构化进度（已用步数、工具统计、已读/写文件、最近调用与结果摘要），历史中保留进度，并可通过「继续执行」追加预算继续，不直接终止任务。（T11）
- [x] AC12：网页端每步模型决策直接可见模型显式返回的「判断与下一步说明」、结构化「最终决策」、每个工具调用的理由（reason）与参数；无 reasoning_content 时明确标注；可展开查看本次实际发送给模型的消息列表（含已压缩标记）与压缩前后字符数。（test_model_and_tool_events_expose_judgement_and_reason / test_missing_reason_rejected + T12）
- [x] AC13：工具输出按上限筛选（read_file 分页/截断、list_dir 紧凑名称列表、bash 头尾保留）；每次调用模型前的输入中仅保留最近 3 条工具结果完整、更早的压缩为 360 字符预览（且仅在更省字符时压缩），不修改 state.messages 历史原文；过程追踪展示输出策略、压缩策略与压缩前后字符数。（test_read_file_pagination_and_truncation / test_list_dir_compact_entries / test_old_tool_results_compacted_only_for_model_input / test_chat_exposes_compaction_after_old_tool_results + T13）

## 5. 决议记录（原 Open Questions）
| # | 问题 | 结论 |
|---|---|---|
| Q1 | 用哪家模型 / 端点？ | 跟当前用的这套一致：DeepSeek 本地网关（`http://127.0.0.1:57321/v1`，模型 `deepseek-flash`，环境已有 `DEEPSEEK_API_KEY`）；同时支持改 env 接任意 OpenAI 兼容端点 |
| Q2 | 第一版「基础操作」做哪几个工具？ | `read_file / write_file / list_dir / bash` |
| Q3 | 写文件是否需要审批 / 限制范围？ | 审批本阶段不做，后续再加；路径与 cwd 限制在工作区内 |
| Q4 | 输出方式？ | 网页对话界面为主（过程追踪 + 工具调用卡片 + 回答），保留 CLI 便于脚本和调试 |
| Q5 | 过程可见性做到什么程度？ | 完整展示可观测过程：输入组装（system/历史/工具/预算）、模型每步决策与显式返回内容、接口返回的 reasoning 字段（如提供）、工具参数与结果、耗时与 token；不伪造、不强行展示模型内部隐藏思维链 |
| Q6 | 循环次数如何设置？达到上限怎么办？ | 默认 20、范围 1–100（env 与网页可按任务设置）；达到上限不直接丢弃，输出结构化进度汇总、保留历史，并支持一键继续执行追加预算 |
| Q7 | 模型思考 / 决策如何在网页端可见？ | 展示可观测决策链：模型显式返回的文字说明（prompt 要求每次调用前用 1–3 句说明当前判断、下一步与原因）、接口返回的 reasoning_content（有则展示、无则明确标注）、结构化最终决策、每个工具调用的必填 reason 与参数、本次实际发送消息预览；不伪造隐藏思维链。工具 schema 将 reason 设为必填，缺失则执行前被 INVALID_ARGUMENT 拒绝并回填给模型修正。 |
| Q8 | 工具输出与历史如何筛选以控制 token？ | 两道闸门：① 工具输出端上限（read_file 120 行/4096 字符可续读；list_dir 100 项紧凑名称；bash 2048 字符，头 1200 + 尾 600）；② 循环内压缩（保留最近 3 条工具结果完整，更早压缩为 360 字符预览；只在更省字符时压缩；仅作用于发给模型的副本，state.messages 原文不变）。 |

## 6. 变更记录
- 2026-12-19 初稿
- 2026-12-19 Q1–Q3 确认；补 bash；状态 → approved
- 2026-12-19 增加网页对话界面（Q4）；实现完成，AC1–AC9 全部有证据
- 2026-12-19 变更请求：新增过程追踪（Q5）与可调步数预算、上限进度汇总及继续执行（Q6）；新增 AC10/AC11；默认步数 8 → 20
- 2026-12-19 变更请求：新增决策可见性（Q7 / AC12）与工具输出/旧结果压缩策略（Q8 / AC13）；工具调用 reason 改必填；进度汇总增加模型阶段判断；旧工具结果压缩与输出上限加入测试（26 tests）
- 2026-12-21 将上下文与工具输出治理分析（L0–L3、001 现状、候选 002/003/004 任务）落盘至 `docs/design/context-management.md`，作为后续阶段设计输入；本阶段 AC 不变
- 2026-12-21 用户验收确认：001 收口为 done；后续上下文与工具输出治理进入 002

