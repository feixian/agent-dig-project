# agent-lab · 002 上下文治理与工具结果回读

用**真实大模型**驱动的多步 Agent：模型自己分析任务、决定调用哪个工具、执行、回填结果并给出回答。
仅用 Python 标准库实现，提供 CLI 与网页对话界面；工具结果完整落盘到 SQLite，可按 `result_id` 分页回读，旧结果在预算触发时转为类型化预览，并在网页端透明展示全过程。

## 目录

```
agent-lab/
├─ app.py                 # CLI 入口（单次任务 / 交互模式）
├─ webapp.py              # 网页服务入口（页面 + /api/config + /api/chat）
├─ agentlab/
│  ├─ config.py           # 环境变量配置（步数预算 + 上下文治理 4 项）
│  ├─ prompts.py          # 系统提示词（含 read_tool_result 回读规则）
│  ├─ state.py            # AgentState（含 progress）
│  ├─ messages.py         # system / user / assistant / tool 消息构造
│  ├─ loop.py             # 主循环：context → compact → model → tool/落盘 → final/stopped
│  ├─ artifacts.py        # SQLite ArtifactStore + result_id + 分页回读
│  ├─ trace.py            # 每步一条 JSONL trace
│  ├─ llm/
│  │  ├─ base.py          # Model 协议
│  │  └─ openai_compat.py # OpenAI 兼容 /chat/completions + tools
│  ├─ tools/
│  │  ├─ registry.py      # 5 个工具声明（reason 必填）+ TOOL_SCHEMAS + TOOL_FUNCS
│  │  ├─ validate.py      # 执行前 schema 校验（白名单=TOOL_SCHEMAS）
│  │  └─ builtin.py       # read_file / write_file / list_dir / bash（输出上限）
│  └─ web/index.html      # 对话界面：过程追踪 + 策略/压缩/类型化预览 + result_id
├─ tests/
│  ├─ test_artifacts.py   # SQLite 存储 / 分页 / 参数边界 / 并发
│  ├─ test_loop.py        # 循环 / 校验 / 预算压缩 / 钉住 / 回读 / trace
│  ├─ test_openai_compat.py # 模型响应解析
│  └─ test_webapp.py      # 网页接口 / 过程事件 / 预算 / 继续执行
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
| `ARTIFACT_DIR` | artifact SQLite 目录（库文件 `artifacts.db`） | `agent-lab/artifacts` |

换任意 OpenAI 兼容端点只需改模型相关环境变量，代码不用动。

## 运行产物与保留策略

- `agent-lab/artifacts/artifacts.db`：完整工具结果存档，`result_id` 回读依赖；属于本地运行数据，**不进入 Git**。不要直接删除，否则旧 trace 引用的 `result_id` 将无法回读；长期保留策略应是归档/压缩，而不是自动清理。
- `agent-lab/traces/*.jsonl`：每次运行的结构化审计证据，可能包含 prompt 与工具输出，**不进入 Git**；需要长期留存时归档/压缩。
- 两者当前都不会自动过期；artifact 存储目录可用 `ARTIFACT_DIR` 修改。仓库内仅保留脱敏证据摘要：`specs/002-context-governance/evidence/e2e-summary.json`。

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
  - **策略横幅**：工具输出上限、上下文预算触发条件（工具结果总字符 > 12000）、保留最近 3 条完整、旧结果 ≤360 字符类型感知预览、钉住最近错误/最近 write_file、原文落盘可回读且不修改历史；
  - **① 输入组装**（可展开）：system prompt、历史消息列表（role / 字符数 / 摘要预览）、本次任务、工具集声明（5 个）、步数预算、上下文策略与回读方式；
  - **每步模型的判断与决策**（默认直接可见）：① 模型判断与下一步说明（模型显式返回的文字）；② 最终决策（准备执行哪些工具调用 / 停止调用工具直接回答）；每个工具调用的必填 `reason`（调用理由）与参数；接口返回的 reasoning_content（有则显示，无则明确标注「接口本次未返回」）；③ 上下文压缩与回读指针（是否触发及原因、工具结果总字符/预算、压缩条数、保留条数、压缩前后字符数、钉住的 result_id、被压缩结果的类型化预览）；本次实际发送消息预览与压缩标记；token 用量与决策耗时；
  - **工具执行卡片**：摘要显示调用理由、`result_id` 与是否已落盘；展开可见理由、参数、artifact 位置与按输出策略筛选后的结果、耗时、状态。
- **步数耗尽**：达到预算不会只报「强制停止」，而是输出已完成进度（已用步数、各工具次数、已读/写文件、最近调用与结果摘要），历史保留这段进度，并可点击「继续执行（追加 N 步）」接着做。
- 说明：模型内部隐藏思维链不会被伪造；面板展示的是可观测的输入组装、模型显式返回的判断说明与结构化决策、必填调用理由、接口提供的 reasoning 字段（如有）与工具执行事实。

### CLI

```bat
:: 单次任务，打印每步工具调用与最终回答
python agent-lab/app.py "读一下 README.md，用一句话告诉我它写了什么"

:: 无参数进入交互模式：/reset 清空历史，q 退出
python agent-lab/app.py
```

## 已实现能力

- 真实模型接入：OpenAI 兼容 `/chat/completions` + function calling，支持一次返回多个工具调用（按顺序执行）
- 系统提示词：角色、工具使用规则、避免无目的重复调用、禁止编造；明确 compacted 结果不完整时用 `read_tool_result` 回读
- 历史消息：system / user / assistant(tool_calls) / tool 全量保留；网页与 CLI 交互均支持多轮
- 工具（5 个）：`read_file` / `write_file` / `list_dir` / `bash` / `read_tool_result`
- 边界校验：工具名白名单（`TOOL_SCHEMAS`）+ 执行前 JSON Schema 校验；路径必须落在工作区内，越界返回 `FORBIDDEN`；所有工具 reason 必填
- 调用理由：缺失会被执行前校验以 `INVALID_ARGUMENT` 拒绝并回填给模型修正
- 工具输出上限：`read_file` 默认 ≤120 行 / 4096 字符，支持 `start_line` / `end_line` 分段读取，截断返回 `next_start_line` 与 `hint`；`list_dir` 返回紧凑名称列表（目录名以 `/` 结尾，最多 100 项）；`bash` stdout/stderr 各 ≤2048 字符（保留头 1200 + 尾 600，中间标注省略），cwd 固定在工作区根，`timeout_sec` 最大 20 秒
- Artifact 存储与回读：每次工具调用（ok / error / rejected）生成 `result_id`（`res_ + 12 hex`）并把完整 tool 消息 JSON 写入 SQLite；`read_tool_result(result_id, start=0, end=None, reason)` 支持字符偏移分页，默认 4096、单次最大 8192，未知 id → `NOT_FOUND`，非法参数 → `INVALID_ARGUMENT`；`read_tool_result` 自身结果也有自己的 result_id，并用 `source_result_id` 指向被回读目标
- 预算触发压缩：统计所有 `role=tool` 消息 content 总字符；≤ `TOOL_RESULT_BUDGET_CHARS` 或条数 ≤ `KEEP_RECENT_TOOL_RESULTS` 时不压缩；超预算时保留最近 N 条完整，钉住最近一条错误/拒绝结果与最近一条 `write_file` 结果，更早结果替换为类型感知信封（`compacted=true / tool / result_id / original_chars / preview / hint`）；仅在信封更短时替换；无 result_id 旧历史降级为前缀预览
- 类型感知预览：`read_file` 保留路径/行范围/总行数/截断/前几行；`list_dir` 保留路径/总数/条目预览；`bash` 保留 returncode/stdout 头尾/stderr；`write_file` 保留 path/bytes；错误保留 error/message/retryable
- 原文保护：只修改发给模型的副本；`state.messages` 与 trace 中工具结果始终完整；每次模型调用都从原文重算，不二次压缩
- 停止条件：模型给出 final，或达到步数预算后输出进度并等待继续
- 过程事件：`context`（含 `output_policy / context_policy`）/ `model`（含 content / reasoning / tool_calls[].reason / context_compaction / input_preview）/ `tool`（含 reason / result_id / artifact_persisted）/ `final` / `stopped`；每步写一条 JSONL
- 网页服务：`GET /`、`GET /api/config`、`POST /api/chat`（接受 `message, history, max_steps?`）、`GET /api/health`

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

离线测试用脚本化 stub Model，不联网、不消耗额度；覆盖 artifact 存储/分页/并发、预算触发、钉住、类型化预览、回读、原文不变、事件字段与网页接口。2026-12-21 验证结果：`scripts\test.cmd` 实测 **Ran 38 tests in 7.795s — OK**；全部 Python 编译检查通过；真实 `deepseek-flash` 5 文件长任务 7 步完成，模型调用 `read_tool_result` 回读被压缩结果并正确回答第 55 行标记，浏览器控制台 0 错误。完整 trace/数据库仅本地保存，脱敏摘要见 `specs/002-context-governance/evidence/e2e-summary.json`。

## 本阶段故意不做

- LLM 逐条摘要、L2b 会话级摘要、精确 token 预算（留到 003）
- 向量数据库 / embedding / RAG / 跨会话长期记忆（L3）
- Artifact 自动过期清理（当前只落盘；清理策略后续再加）
- 审批 / 人工确认（`write_file` 与 `bash` 目前仅靠工作区限制、超时、输出上限兜底；按用户确认延后到 004，并已登记在 `specs/STATUS.md` 宪章条款台账；豁免边界：仅本机单用户实验用途，禁止生产/远程/无人值守）
- 状态落盘 / 进程恢复
- SSE 流式推送（当前请求完成后一次性返回过程事件）
- 幂等 / 重试（延后到 004，已登记）、评测平台、multi-agent

后续路线与阶段任务草案见 `docs/context-management.md`；002 正式规格与证据见 `specs/002-context-governance/`。
