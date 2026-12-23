# 003 · 会话级摘要与上下文窗口预算（L2b）· Tasks

状态：done（2026-12-22 实现、测试、真实模型 E2E 与浏览器验证完成）
图例：[ ] todo   [~] doing   [x] done   [!] blocked

| # | 任务 | 依赖 | 验收（怎么算做完） | 状态 |
|---|---|---|---|---|
| T1 | TokenCounter 与预算模块：`context_budget.py` 协议、默认启发式、stub 注入、请求拆分与阈值判定 | spec/plan approved | 估算覆盖 system/tools/消息/预留输出；同输入确定性；改变任一组成都改变结果；事件/配置口径一致 | [x] |
| T2 | 配置钳制：新增 5 个 env 与 `context_policy` 扩展 | T1 | 默认 64000 / 0.75 / 4096 / 4 / 30；非法值回退、越界钳制；002 六字段保留 | [x] |
| T3 | 摘要模块：版本化 prompt、JSON 解析/字段校验、identifier 提取与 100% 保留率、摘要块渲染 | T1 | 空/缺字段/非 JSON/空列表被拒；路径、result_id、关键数字/字面量、错误码进入摘要正文或确定性指针；保留率自动断言 | [x] |
| T4 | ArtifactStore summaries 表：`sum_<hex>`、保存/回读摘要与旧段原文快照 | T3 | 保存后可经 summary_id 取回完整摘要与原文快照；非法 id 拒绝；旧 artifact 表与回读不受影响 | [x] |
| T5 | 无工具模型调用支持：OpenAIModel 空 tools 时不发送 tools/tool_choice | T3 | 请求体断言无 tools/tool_choice；普通工具调用与 final 解析无回归 | [x] |
| T6 | 主循环接线：L2a → token 预算 → 旧段校验 → 摘要/缓存/降级 → 仅替换 model_messages；state/trace 原文不变 | T1–T5 | 未超阈值不调摘要模型；超阈值只摘要旧段并保留最近轮次/工具结果；覆盖段 artifact 可回读；成功/缓存/失败降级均不中断；state.messages 与 trace 原文未变 | [x] |
| T7 | 事件与网页过程追踪：budget/L2b/摘要注入预览/降级原因，UI 可区分 L2a 与 L2b | T6 | `context_policy`、`context_budget`、`l2b`、`input_preview.summary_injected` 字段齐全；网页控制台 0 错误 | [x] |
| T8 | 全量测试与编译/JS 语法检查 | T1–T7 | `scripts\test.cmd` 全绿（002 原 38 项 + 003 新增）；全 Python py_compile 通过；内联 JS 语法通过 | [x] |
| T9 | 真实模型长会话/长工具任务 E2E + 文档与 SDD 收口 | T8 | 真实模型触发 L2b、摘要后旧信息仍正确并可 result_id 回读、记录 token 前后与准确率；docs/STATUS/spec/rationale/evidence 一致；无敏感信息 | [x] |

## 验证证据（实现后填写）

- 离线全量测试：`scripts\test.cmd` → **Ran 55 tests in 8.457s — OK**（002 原有 38 项无回归 + 003 新增 17 项；新增/扩展文件：`test_context_budget.py` 4 项、`test_summaries.py` 4 项、`test_artifacts.py` +1、`test_loop.py` +6、`test_openai_compat.py` +1、`test_webapp.py` +1）。
- 2026-12-23 回归修复（Windows 反斜杠路径）：`validate_summary_preservation` 原先用 `json.dumps` 后的摘要/指针文本匹配未转义的 identifier，导致 `agent-lab\README.md`、`scripts\test.cmd` 等路径被误判丢失并触发 L2b 降级；改为两侧统一使用 JSON 转义后的文本匹配。新增 `test_windows_backslash_paths_preserved_in_body_and_source_pointers`（先红后绿，覆盖摘要正文与 source pointers 两条路径）；`scripts\test.cmd` → **Ran 80 tests in 12.936s — OK**（原 79 项无回退 + 1 项回归测试）。
- 编译与前端语法：`py_compile` 覆盖 `context_budget.py`、`summaries.py`、`loop.py`、`artifacts.py`、`config.py`、`prompts.py`、`state.py`、`llm/openai_compat.py`、`webapp.py` → `PY_COMPILE_OK`；提取 `index.html` 内联脚本执行 `node --check` → `JS_SYNTAX_OK`。
- 真实模型 E2E（`deepseek-flash`，8001 隔离服务；配置 `MODEL_CONTEXT_TOKENS=12000`、`CONTEXT_TRIGGER_RATIO=0.5`（触发线 6000）、`RESERVED_OUTPUT_TOKENS=4096`、`L2B_KEEP_RECENT_TURNS=2`）：
  - 第 1 轮：模型调用 `read_file` 读取 `e2e-report.txt`（130 行），产生 artifact `result_id`；
  - 第 2 轮：长回答构造 token 压力（3755 字符）；
  - 第 3 轮：触发 L2b —— `status=generated`、`summary_id=sum_e4ff05ec7b06`、`template_version=l2b-summary-v1`、覆盖消息 `[1, 8)`、3 个 `result_id` 全部进入摘要；identifier 保留率 **100%（checked=13, in_summary_body=13, missing=[]）**；预算 before `10185` → after `9165`（**saved_tokens=1020**）；模型仅凭摘要与指针答出 `NEEDLE_7Q9-ORBIT-4821`、`NOT_FOUND`、`4821`（行号归属标注为不确定，体现有损摘要边界）；`state.messages` 历史中无摘要注入文本；
  - 第 4 轮：模型两次调用 `read_tool_result`（均 `ok`）按 `result_id` 回读原文并确认第 55 行 `NEEDLE_7Q9-ORBIT-4821`、第 56 行 `status=NOT_FOUND critical_number=4821`；同覆盖区间摘要缓存命中（`status=reused`，第 2/3 步 `summary_call.status=reused_cache`，未重复调用摘要模型）；`summaries` 表两条记录（`sum_e4ff05ec7b06`、`sum_8436cb6283ca`）与事件对账一致；
  - 脱敏证据：`specs/003-context-session-summary/evidence/e2e-summary.json`（不含本机路径、API key、内网地址；完整响应仅留本地 `agent-lab/artifacts/e2e003/`，已被 `.gitignore` 忽略）。
- 浏览器验证（`http://127.0.0.1:8001/`，通过真实页面完成 3 轮对话）：页面显示 Token 预算/触发线 6000/输出预留 4096、L2b 状态、`summary_id`（`sum_0ded0dadd801`）、覆盖消息区间、`L2b 摘要注入` 标记、`identifier 保留率：100%`、回读提示；`tab.dev.logs({levels:['error']})` 返回空数组（控制台 0 错误）。

