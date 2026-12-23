# 002 · 上下文与工具结果治理（L1 完整化 + L2a 升级）· Tasks

状态：done（T1–T8 全部完成；AC1–AC8 已验证；2026-12-21）
图例：[ ] todo   [~] doing   [x] done   [!] blocked

| # | 任务 | 依赖 | 验收（怎么算做完） | 状态 |
|---|---|---|---|---|
| T1 | ArtifactStore：SQLite 表、result_id、保存/读取完整 JSON、分页回读与参数校验 | spec/plan approved | 每次操作独立连接；默认 4096 / 最大跨度 8192；未知 id NOT_FOUND；非法参数 INVALID_ARGUMENT；并发读写通过 | [x] |
| T2 | 工具注册与执行绑定：read_tool_result schema、白名单改 TOOL_SCHEMAS、loop 绑定 ArtifactStore | T1 | TOOLS/TOOL_SCHEMAS 5 个、TOOL_FUNCS 4 个；缺 reason / 格式错被拒；read_tool_result 可回读原文并自身落盘 | [x] |
| T3 | 压缩策略升级：字符预算触发、保留最近 N 条、钉住最近错误/最近 write_file、类型感知预览、旧历史降级 | T1 | 预算内/条数不足不压缩；超预算才压缩；仅信封更短才替换；bash/read_file/list_dir/write_file/error 预览字段完整；原文不变 | [x] |
| T4 | 主循环接线：所有 ok/error/rejected 结果落盘、tool 事件 result_id/artifact_persisted、model 事件新 stats 与 input_preview | T2,T3 | result_id 可取回与 tool 消息完全一致的 JSON；state.messages 与 trace result 始终完整；context_policy 与 compaction 字段齐全 | [x] |
| T5 | 配置、Prompt 与回读规则 | T2 | KEEP_RECENT_TOOL_RESULTS / OLD_TOOL_RESULT_MAX_CHARS / TOOL_RESULT_BUDGET_CHARS / ARTIFACT_DIR 可配并有边界钳制；SYSTEM_PROMPT 说明 compacted 需用 read_tool_result 回读 | [x] |
| T6 | 网页过程追踪升级与接口测试 | T4 | 策略横幅、输入组装、模型压缩触发原因/预算/钉住/类型化预览、工具 result_id 与落盘状态可见；控制台 0 错误 | [x] |
| T7 | 文档与 SDD 状态回写 | T1–T6 | spec/plan/tasks/STATUS、architecture、README、context-management 与实现一致 | [x] |
| T8 | 全量离线测试 + 编译检查 + 真实模型与浏览器端到端验证 | T1–T7 | 38 个离线测试通过；全部 Python 文件编译通过；5 文件长任务触发压缩并由模型调用 read_tool_result 正确回答 | [x] |

## 验证证据（2026-12-21）

### 离线测试与编译

- 一键命令（推荐，2026-12-21 实际运行）：`scripts\test.cmd`
- 等价手动命令：`chcp 65001>nul & set PYTHONUTF8=1& "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" -B -m unittest discover -s agent-lab\tests -v`
- 结果：**Ran 38 tests in 7.795s — OK**（`test_artifacts.py` 6 项 + `test_loop.py` 22 项 + `test_openai_compat.py` 2 项 + `test_webapp.py` 8 项）。
- 编译检查：`python -B -m py_compile` 覆盖 `agent-lab/agentlab/*.py`、`tools/*.py`、`llm/*.py`、`agent-lab/app.py`、`agent-lab/webapp.py`、`agent-lab/tests/*.py`，全部通过。
- JS 语法检查：提取 `agent-lab/agentlab/web/index.html` 内联脚本并用 `node:vm` 编译，`JS syntax OK`。

### 按任务核对

| 任务 | 命令 / 输出摘要 |
|---|---|
| T1 | `test_artifacts.py`：`test_save_get_roundtrip_exact`（保存与取回完全一致）、`test_read_pagination_default_max_and_clamping`（4096 默认 / 8192 最大跨度 / 尾部截断与 next_start）、`test_invalid_arguments_and_not_found`、`test_concurrent_saves_and_reads`（8 线程 24 次并发读写）、`test_new_result_id_format_and_unique`、`test_registry_and_validation` 全部通过。 |
| T2 | `test_artifacts.py::test_registry_and_validation` 验证 `TOOLS=5 / TOOL_SCHEMAS=5 / TOOL_FUNCS=4`、缺 reason / result_id 格式错 / 多余参数均拒绝；`test_loop.py::test_read_tool_result_returns_original_slice_and_persists` 验证 `source_result_id` 指向目标结果、本身 result_id 独立落盘。 |
| T3 | `test_loop.py::test_typed_previews_pins_and_legacy_fallback`：合成 6 条工具结果，确认 read_file/bash/list_dir 类型化预览字段、错误与 write_file 被钉住、最近 1 条完整、其余压缩、原文未变；`test_budget_below_does_not_compact` 验证 4 条小结果 total≤12000 时 `triggered=false` 且 `trigger_reason=below_budget`；小型结果不膨胀与无 result_id 旧历史降级同测通过。 |
| T4 | `test_loop.py::test_artifacts_persisted_for_ok_error_and_rejected` 验证 ok/error/rejected 三类结果均落盘，事件含 result_id/artifact_persisted 且 DB 内容与 tool 消息完全一致；`test_run_budget_trigger_readback_and_state_unmodified` 验证预算触发、模型输入含类型化信封、state.messages 原文不变、trace 结果一致；`test_budget_below_does_not_compact` 与 `test_old_tool_results_compacted_only_for_model_input` 覆盖新 stats。 |
| T5 | `test_loop.py::test_context_and_model_events` 与 `test_run_budget_trigger_readback_and_state_unmodified` 验证 `context_policy` 六个字段与 system_prompt 新增规则；`test_webapp.py` 验证默认 12000 与钉住/类型感知标志；环境变量通过 `ARTIFACT_DIR` 隔离到临时目录。 |
| T6 | `test_webapp.py` 8 项通过；浏览器实测页面显示策略横幅、每步压缩触发/预算/节省字符、类型化预览（`typed` + result_id）、工具卡片 `res_xxx · 已落盘`，控制台 error 日志 0 条。 |
| T7 | 已更新 `specs/002-context-governance/{spec,plan,tasks}.md`、`specs/STATUS.md`、`docs/architecture.md`、`docs/design/context-management.md`、根 `README.md`、`agent-lab/README.md`。 |
| T8 | 见下方真实模型端到端记录；全量测试与编译检查均通过。 |

### 真实模型 + 浏览器端到端记录（AC7）

- 环境：`deepseek-flash`（`http://127.0.0.1:57321/v1`），临时工作区含 `file1.txt`–`file5.txt`，每个 130 行、单页约 4.3k 字符；`file1.txt` 第 55 行含唯一标记 `NEEDLE_7Q9-ORBIT-4821`。
- 用户任务：依次读取 5 个文件第一页；若 file1 结果变成 compacted，必须调用 `read_tool_result(result_id, ...)` 回读后回答第 55 行标记。
- 结果（trace：`agent-lab/traces/web-20261221-140500-627522.jsonl`）：
  - 7 步完成（`status=done`）；6 次工具调用：5 × read_file + 1 × read_tool_result，全部 `artifact_persisted=true`。
  - 第 5 步起触发压缩：正常恢复后第 5/6/7 步 `tool_result_chars=17498 / 21870 / 26558`，预算 `12000`，压缩 `1 / 2 / 3` 条，节省 `3792 / 7574 / 11356` 字符；`keep_recent=3 / old_max=360 / type_aware_preview=true`。
  - 第 6 步模型调用 `read_tool_result(result_id="res_138b25b0aa25", start=0, end=4382)`；该调用自身 result_id=`res_06000a5f011a`，`source_result_id=res_138b25b0aa25`，状态 ok。
  - 浏览器答案：`NEEDLE_7Q9-ORBIT-4821`，并说明通过 `read_tool_result` 回读 `res_138b25b0aa25`；界面显示「7/20 步 · 工具 6 次 · 旧结果压缩省 11.4k 字符」、类型化预览与钉住策略；控制台 errors=[]。
  - SQLite 校验（`agent-lab/artifacts/artifacts.db`）：`DB_MATCH_FIRST=True`、`ORIGINAL_CHARS=4382`、`READBACK_SLICE_MATCH=True`、`READBACK_TOTAL=4382`、`TRUNCATED=False`、6 条 artifact 记录全部落盘。
- 证据归档：完整 trace 与 SQLite 属于本地运行产物（已由 `.gitignore` 排除）；仓库内保留脱敏摘要与哈希 `specs/002-context-governance/evidence/e2e-summary.json`（trace sha256 `a282dc30...`，artifact DB 快照 sha256 `f715999d...`），长期策略见 `docs/design/context-management.md` 候选 007。

### 实现落地说明（相对 plan 草案的细化）

- **result_id 归属统一**：为避免 `read_tool_result` 自身结果与目标结果冲突，loop 为每次工具调用（含 read_tool_result）分配自己的 `result_id` 并落盘；`read_tool_result` 返回中用 `source_result_id` 标明被回读的目标 artifact。这样 AC1 的「任一 tool 结果的 result_id 都能取回该消息自身完整 JSON」对所有工具一致成立。
- **白名单与执行绑定**：`validate.py` 用 `TOOL_SCHEMAS`（5 个）做白名单；`TOOL_FUNCS` 仍仅含 4 个无状态工作区工具，`read_tool_result` 在 `loop.run` 内绑定到 `ArtifactStore`。
- **SQLite 连接生命周期**：每次操作通过上下文管理器关闭连接（提交/回滚后 close），避免 Windows 上并发请求或测试临时目录清理时文件句柄占用。
