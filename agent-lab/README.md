# agent-lab · 004 审批与治理

用**真实大模型**驱动的多步 Agent：模型自己分析任务、决定调用哪个工具、执行、回填结果并给出回答。
仅用 Python 标准库实现，提供 CLI 与网页对话界面；工具结果完整落盘到 SQLite，可按 `result_id` 分页回读，旧结果在预算触发时转为类型化预览；会话接近 token 阈值时对旧轮次生成 L2b 结构化摘要并保留原文指针；写文件与执行命令受审批关卡与幂等台账治理，全过程在网页端透明展示。

> 当前阶段状态与验收口径以 `specs/STATUS.md` 为唯一来源；本文说明运行方式与当前实现能力。

> 机制图解（对照网页“过程追踪”阅读，含 L2a/L2b 与 `result_id` 回读闭环）：`docs/design/context-flow.md`

## 目录

```
agent-lab/
├─ app.py                 # CLI 入口（单次任务 / 交互模式 + 审批提示）
├─ webapp.py              # 网页服务入口（页面 + /api/config + /api/chat + /api/approvals）
├─ agentlab/
│  ├─ config.py           # 环境变量配置（步数 + L2a 字符策略 + L2b token/摘要配置）
│  ├─ governance.py       # 工具治理声明 / scope 校验 / 幂等键 / ApprovalGovernor
│  ├─ prompts.py          # 系统提示词（含 read_tool_result 回读规则）
│  ├─ state.py            # AgentState（含 progress / summaries 元数据）
│  ├─ messages.py         # system / user / assistant / tool 消息构造
│  ├─ context_budget.py   # 可注入 TokenCounter + 零依赖启发式估算 + 整请求预算/阈值
│  ├─ summaries.py        # L2b 版本化摘要 prompt / 字段校验 / identifier 保留 / 摘要块渲染
│  ├─ loop.py             # 主循环：context → L2a/token/L2b → model → schema/scope/幂等/审批 → tool → final/stopped
│  ├─ artifacts.py        # SQLite ArtifactStore + result_id + 回读 + summaries + approvals + idempotency
│  ├─ trace.py            # 每步一条 JSONL trace
│  ├─ llm/
│  │  ├─ base.py          # Model 协议
│  │  └─ openai_compat.py # OpenAI 兼容 /chat/completions + tools
│  ├─ tools/
│  │  ├─ registry.py      # 5 个工具声明（reason 必填）+ TOOL_SCHEMAS + TOOL_FUNCS
│  │  ├─ validate.py      # 执行前 schema 校验（白名单=TOOL_SCHEMAS）
│  │  └─ builtin.py       # read_file / write_file / list_dir / bash（输出上限）
│  └─ web/index.html      # 对话界面：过程追踪 + 策略/压缩/类型化预览 + token 预算/L2b 摘要/回读
├─ tests/
│  ├─ test_artifacts.py   # SQLite 存储 / 分页 / 参数边界 / 并发
│  ├─ test_context_budget.py # token 估算 / 预算拆分 / 阈值 / 配置钳制
│  ├─ test_summaries.py   # 摘要解析 / 字段校验 / identifier 保留 / 渲染
│  ├─ test_loop.py        # 循环 / 校验 / L2a / L2b 触发 / 回读 / 降级 / trace
│  ├─ test_governance.py  # 治理声明 / 审批模式 / scope / 幂等 / 台账 / Web 审批 / CLI 提示
│  ├─ test_openai_compat.py # 模型响应解析 / 空 tools 请求体
│  └─ test_webapp.py      # 网页接口 / 过程事件 / L2b 返回 / 继续执行
├─ artifacts/             # 运行产物：artifacts.db（自动生成，可 env 改目录）
└─ traces/                # 运行 trace（自动生成）
```

## 配置

| 变量 | 说明 | 默认 |
|---|---|---|
| `OPENAI_API_KEY` / `DEEPSEEK_API_KEY` | API key（优先 `OPENAI_API_KEY`） | 必填 |
| `OPENAI_BASE_URL` | OpenAI 兼容端点 | `http://127.0.0.1:57321/v1` |
| `OPENAI_MODEL` | 模型名 | `deepseek-flash` |
| `MAX_STEPS` | 默认步数预算（1–100） | `20` |
| `WORKSPACE_DIR` | 工具可访问的工作区 | 项目根目录 |
| `KEEP_RECENT_TOOL_RESULTS` | 最近多少条工具结果保留完整（0–20） | `3` |
| `OLD_TOOL_RESULT_MAX_CHARS` | 类型化预览字符预算（120–2000） | `360` |
| `TOOL_RESULT_BUDGET_CHARS` | 触发压缩的工具结果总字符阈值（1000–200000） | `12000` |
| `MODEL_CONTEXT_TOKENS` | 模型上下文窗口估算上限（1000–2000000） | `64000` |
| `CONTEXT_TRIGGER_RATIO` | 触发 L2b 的预算比例（0.1–0.99） | `0.75` |
| `RESERVED_OUTPUT_TOKENS` | 预留输出 token（0–32000） | `4096` |
| `L2B_KEEP_RECENT_TURNS` | 保留最近多少轮对话不摘要（1–20） | `4` |
| `SUMMARY_TIMEOUT_SECONDS` | 单次摘要模型调用超时秒数（1–300） | `30` |
| `APPROVAL_MODE` | 审批模式：`ask`（默认，逐次确认 + 会话始终允许）/ `auto`（显式自动放行，仍审计）/ `deny`（只读拒绝写/执行） | `ask` |
| `APPROVAL_TIMEOUT_SECONDS` | 审批等待超时秒数（1–3600），超时按拒绝处理 | `300` |
| `ARTIFACT_DIR` | artifact SQLite 目录（库文件 `artifacts.db`） | `agent-lab/artifacts` |

换任意 OpenAI 兼容端点只需改模型相关环境变量，代码不用动。

## 运行产物与保留策略

- `agent-lab/artifacts/artifacts.db`：完整工具结果存档，`result_id` 回读依赖；属于本地运行数据，**不进入 Git**。不要直接删除，否则旧 trace 引用的 `result_id` 将无法回读；长期保留策略应是归档/压缩，而不是自动清理。
- `agent-lab/traces/*.jsonl`：每次运行的结构化审计证据，可能包含 prompt 与工具输出，**不进入 Git**；需要长期留存时归档/压缩。
- 两者当前都不会自动过期；artifact 存储目录可用 `ARTIFACT_DIR` 修改。仓库内仅保留脱敏证据摘要：`specs/002-context-governance/evidence/e2e-summary.json`、`specs/003-context-session-summary/evidence/e2e-summary.json`。

## 运行

在仓库根目录（本机 `python` 不在 PATH 时用完整路径
`%LOCALAPPDATA%/Programs/Python/Python311/python.exe`；中文输出可先 `set PYTHONUTF8=1`）：

### 网页对话界面（推荐）

```bat
python agent-lab/webapp.py
```

打开 <http://127.0.0.1:8000>，输入任务即可对话。可用 `--port` 改端口，`--host` 改监听地址（默认只监听本机 `127.0.0.1`）。

界面上的关键信息：

- **步数预算**：右上角可设置 1–100（默认 20），每次任务单独生效。
- **过程追踪**：每条回复上方默认展开，包含
  - **策略横幅**：审批模式（默认 ask、超时 300s、无通道 fail closed）、工具输出上限、上下文预算触发条件（工具结果总字符 > 12000）、保留最近 3 条完整、旧结果 ≤360 字符类型感知预览、钉住最近错误/最近 write_file、原文落盘可回读且不修改历史；
  - **Token 预算与会话摘要（L2b）**：估算器（`heuristic-v1`）、上下文窗口/触发线/输出预留、system/tools/消息拆分、触发与否及原因；L2b 状态（不可用/已生成/复用缓存/降级）、`summary_id`、模板版本、覆盖消息区间、与 L2a 预览的区分、被注入的摘要行标记 `summary_injected`、摘要调用耗时/usage、identifier 保留率与降级原因；
  - **① 输入组装**（可展开）：system prompt、历史消息列表（role / 字符数 / 摘要预览）、本次任务、工具集声明（5 个）、步数预算、上下文策略与回读方式；
  - **每步模型的判断与决策**（默认直接可见）：① 模型判断与下一步说明（模型显式返回的文字）；② 最终决策（准备执行哪些工具调用 / 停止调用工具直接回答）；每个工具调用的必填 `reason`（调用理由）与参数；接口返回的 reasoning_content（有则显示，无则明确标注「接口本次未返回」）；③ 上下文压缩与回读指针（是否触发及原因、工具结果总字符/预算、压缩条数、保留条数、压缩前后字符数、钉住的 result_id、被压缩结果的类型化预览）；本次实际发送消息预览与压缩标记；token 用量与决策耗时；
  - **工具执行卡片**：摘要显示调用理由、`result_id` 与是否已落盘；展开可见理由、参数、artifact 位置与按输出策略筛选后的结果、耗时、状态。
- **审批卡片**：写文件 / 执行命令前出现审批卡片，展示工具、参数摘要、理由、`approval_id`、超时提示与「允许一次 / 本会话始终允许 / 拒绝」；本会话允许在同一次任务内对该工具生效，重复提交返回首次决定，不重复执行。
- **步数耗尽**：达到预算不会只报「强制停止」，而是输出已完成进度（已用步数、各工具次数、已读/写文件、最近调用与结果摘要），历史保留这段进度，并可点击「继续执行（追加 N 步）」接着做。
- 说明：模型内部隐藏思维链不会被伪造；面板展示的是可观测的输入组装、模型显式返回的判断说明与结构化决策、必填调用理由、接口提供的 reasoning 字段（如有）与工具执行事实。

### CLI

```bat
:: 单次任务，打印每步工具调用与最终回答
python agent-lab/app.py "读一下 README.md，用一句话告诉我它写了什么"

:: 无参数进入交互模式：/reset 清空历史，q 退出
python agent-lab/app.py
```

**审批模式与 CLI 提示（004）**

- `APPROVAL_MODE=ask`（默认）：`write_file` / `bash` 执行前在 CLI 提示「允许一次[y] / 本会话始终允许[a] / 拒绝[N]」；EOF / Ctrl+C 按拒绝处理。读工具（`read_file` / `list_dir` / `read_tool_result`）免审批。
- `APPROVAL_MODE=auto`（显式受信开关）：写 / 执行自动放行，但仍写审批事件、审批台账与工具结果，不静默跳过审计。
- `APPROVAL_MODE=deny`（只读）：拒绝 `write_file` / `bash`，返回类型化 `APPROVAL_DENIED`。
- 审批等待默认 300 秒（`APPROVAL_TIMEOUT_SECONDS` 1–3600），超时返回 `APPROVAL_TIMEOUT`；无交互 approver 时 fail closed 返回 `APPROVAL_REQUIRED`。
- `write_file` / `bash` 可选 `idempotency_key`；执行前用 SQLite `BEGIN IMMEDIATE` 原子 claim 占位并写入 `pending` 租约，同 key 并行请求仅一个继续，其余返回 `IDEMPOTENCY_IN_PROGRESS`（完成后 replay）；同 key 同参数重放返回首次结果（`replayed=true` + `original_result_id`），不二次执行 / 不二次审批；同 key 不同参数返回 `IDEMPOTENCY_CONFLICT`；拒绝 / 超时释放占位，不占工具幂等终态。
- 幂等状态机为 `pending / completed / unknown`：claim 或审批台账在执行前落盘失败会 fail closed（零副作用、释放占位并返回类型化错误）；执行后结果台账落盘失败转 `unknown`，返回 `IDEMPOTENCY_UNCERTAIN`（`retryable=false`），禁止同 key 自动重试。
- 审批与幂等台账在 `ARTIFACT_DIR/artifacts.db` 的 `approvals` / `idempotency` 表；审批记录带 `result_id` 与真实 `created_at / decided_at`，旧库启动时增量迁移；幂等记录含 `state / replay_count / lease_expires_at` 可对账。
- 风险边界：审批作用于工具入口；`bash` 仍是工作区 cwd 下的 shell，无 OS 级沙箱 / 网络隔离；`auto` 仅作本机受信任务的显式开关，不宣称生产或无人值守默认安全。

## 已实现能力

- 真实模型接入：OpenAI 兼容 `/chat/completions` + function calling，支持一次返回多个工具调用（按顺序执行）
- 系统提示词：角色、工具使用规则、避免无目的重复调用、禁止编造；明确 compacted 结果不完整时用 `read_tool_result` 回读
- 历史消息：system / user / assistant(tool_calls) / tool 全量保留；网页与 CLI 交互均支持多轮
- 工具（5 个）：`read_file` / `write_file` / `list_dir` / `bash` / `read_tool_result`
- 边界校验：工具名白名单（`TOOL_SCHEMAS`）+ 执行前 JSON Schema 校验；路径必须落在工作区内，越界返回 `FORBIDDEN`；所有工具 reason 必填
- 审批与治理（004）：`governance.py` 统一声明 5 个工具的 access / scope / approval / timeout / 输出上限 / `max_retries=0`；schema 后、审批前执行 scope 校验；默认 `ask` 逐次审批 + 任务内会话授权，显式 `auto` / `deny`；审批事件、`approvals` 台账（含 `result_id` 与真实起止时间）、`idempotency` 原子 claim（`pending / completed / unknown`）与 replay / `IDEMPOTENCY_CONFLICT` / `IDEMPOTENCY_UNCERTAIN` 可审计
- 调用理由：缺失会被执行前校验以 `INVALID_ARGUMENT` 拒绝并回填给模型修正
- 工具输出上限：`read_file` 默认 ≤120 行 / 4096 字符，支持 `start_line` / `end_line` 分段读取，截断返回 `next_start_line` 与 `hint`；`list_dir` 返回紧凑名称列表（目录名以 `/` 结尾，最多 100 项）；`bash` stdout/stderr 各 ≤2048 字符（保留头 1200 + 尾 600，中间标注省略），cwd 固定在工作区根，`timeout_sec` 最大 20 秒
- Artifact 存储与回读：每次工具调用（ok / error / rejected）生成 `result_id`（`res_ + 12 hex`）并把完整 tool 消息 JSON 写入 SQLite；`read_tool_result(result_id, start=0, end=None, reason)` 支持字符偏移分页，默认 4096、单次最大 8192，未知 id → `NOT_FOUND`，非法参数 → `INVALID_ARGUMENT`；`read_tool_result` 自身结果也有自己的 result_id，并用 `source_result_id` 指向被回读目标
- 预算触发压缩：统计所有 `role=tool` 消息 content 总字符；≤ `TOOL_RESULT_BUDGET_CHARS` 或条数 ≤ `KEEP_RECENT_TOOL_RESULTS` 时不压缩；超预算时保留最近 N 条完整，钉住最近一条错误/拒绝结果与最近一条 `write_file` 结果，更早结果替换为类型感知信封（`compacted=true / tool / result_id / original_chars / preview / hint`）；仅在信封更短时替换；无 result_id 旧历史降级为前缀预览
- 类型感知预览：`read_file` 保留路径/行范围/总行数/截断/前几行；`list_dir` 保留路径/总数/条目预览；`bash` 保留 returncode/stdout 头尾/stderr；`write_file` 保留 path/bytes；错误保留 error/message/retryable
- 原文保护：只修改发给模型的副本；`state.messages` 与 trace 中工具结果始终完整；每次模型调用都从原文重算，不二次压缩
- 停止条件：模型给出 final，或达到步数预算后输出进度并等待继续
- 过程事件：`context`（含 `output_policy / context_policy / approval_policy / tool_policies / run_id`）/ `model`（content / reasoning / tool_calls[].reason / context_compaction / context_budget / l2b / input_preview）/ `approval`（approval_id / tool / params_summary / decision / decision_source / allowed / latency_ms / status）/ `tool`（含 reason / result_id / artifact_persisted / approval / idempotency）/ `final` / `stopped`；每步写一条 JSONL
- Token 预算与 L2b：`context_budget` 估算全请求（system + tools schema + 消息 + 预留输出）；严格超过阈值才触发摘要，仅摘要旧轮次、保留最近 N 轮与当前任务；摘要只替换发给模型的副本，原文、trace 与 `result_id` 回读链路不变
- L2b 摘要与恢复：版本化 8 字段 JSON 摘要 + 确定性 references（消息区间 / `result_id` / 路径 / 错误码 / 关键数字与标记）；identifier 100% 校验；`summaries` 表保存摘要、旧段原文快照、token 估算与模型名；同覆盖区间缓存复用；失败/超时/非法格式/摘要不更短自动降级 L2a
- 网页服务：`GET /`、`GET /api/config`（含 approval_mode / approval_modes / approval_timeout_seconds）、`GET /api/approvals`、`POST /api/approvals/<approval_id>`（allow_once / allow_session / deny，重复提交幂等）、`POST /api/chat`（接受 `message, history, max_steps?`）、`GET /api/health`；审批超时由外层统一归一为 `APPROVAL_TIMEOUT`，取消时清理 broker pending，`_decisions` 有界（保留最近 256 条）

## 测试

推荐一键运行（自动查找 Python、设置 UTF-8、禁止写入 pyc）：

```bat
scripts\test.cmd
```

等价手动命令（本机 `python` 不在 PATH 时使用完整路径）：

```bat
chcp 65001>nul
set "PYTHONUTF8=1"
set "PYTHONDONTWRITEBYTECODE=1"
"%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -B -m unittest discover -s agent-lab/tests -v
```

离线测试用脚本化 stub Model，不联网、不消耗额度；覆盖 artifact 存储/分页/并发、L2a 字符预算、token 预算/阈值/钳制、L2b 摘要解析/保留率/缓存/降级/原文不变、003 摘要 Windows 反斜杠路径回归、治理声明/审批模式/scope/幂等（原子 claim、并发、unknown、冲突、拒绝重试）、审批与幂等台账迁移/追溯/落盘失败、Web 审批超时/CLI 提示、事件字段与网页接口。2026-12-23 治理加固后最近一次离线验证：`scripts\test.cmd` 实测 **Ran 88 tests in 15.454s — OK**（001–003 原 56 项无回退 + `test_governance.py` 32 项，新增 8 项并发 / 故障注入 / 迁移 / Web 超时回归）；5 个改动 Python 文件内存编译通过；既有真实 `deepseek-flash` CLI 编码闭环（`APPROVAL_MODE=ask`，4 步完成 `list_dir → bash → write_file → write_file → bash`，审批记录含 `allow_once` / `allow_session` / `session_grant`，产物 `calc.py` / `test_calc.py`，`unittest` 2 tests OK）与真实浏览器审批闭环（审批卡片、本会话始终允许、工作区文件 `WEB_OK`、SQLite approvals/idempotency 对账一致、控制台 0 错误）为治理加固前留档证据，本轮治理加固未重跑真实模型 / 浏览器 E2E。脱敏摘要见 `specs/004-approval-governance/evidence/e2e-summary.json`，历史证据见 `specs/002-context-governance/evidence/e2e-summary.json` 与 `specs/003-context-session-summary/evidence/e2e-summary.json`。

## 本阶段故意不做

- OS 级沙箱 / 进程与网络隔离（`bash` 仍为工作区 cwd 下的 shell；生产 / 远程 / 无人值守需后续安全增强）
- 多用户身份 / RBAC / 无人值守 allowlist 策略体系（本阶段只保证无交互 fail closed，`auto` 仅本机受信开关）
- 状态落盘 / 刷新恢复 / 跨进程会话（005；边界见 `docs/design/state-and-memory.md`）
- SSE 流式推送（006；当前请求完成后一次性返回过程事件，审批用短轮询）
- Artifact / trace 自动过期清理与归档策略（007；当前只落盘，不自动删除）
- 向量数据库 / embedding / RAG / 跨会话长期记忆（008，有真实需求再立项）
- 增量编辑 / `apply_patch` / 搜索 / repo 索引 / subagent 等 coding 工具面扩展（backlog）
- 评测平台、multi-agent（后续按真实需求再立项）

后续路线见 `docs/design/context-management.md`；004 规格与证据见 `specs/004-approval-governance/`；003 见 `specs/003-context-session-summary/`；002 归档于 `specs/002-context-governance/`。
