# SDD 进度看板

> 唯一进度来源。开工 / 收工 / 验收时更新。

| 阶段 | 名称 | 状态 | spec | plan | tasks | 备注 |
|---|---|---|---|---|---|---|
| 000 | 脏环骨架（walking skeleton） | done | — | — | — | 初版假模型骨架已被 001 取代并清理 |
| 001 | 最小可用 Agent（真实大模型 + 工具 + 过程追踪 + 输出/上下文控制） | done | done | done | done（T1–T13 全 [x]） | 用户 2026-12-21 确认收口；CLI + 网页对话 + 过程追踪 + 可调预算/继续执行 + 可见决策链 + 工具输出上限 + 旧结果压缩；26 个离线测试通过 |
| 002 | 上下文与工具结果治理（L1 完整化 + L2a 升级） | done | done | done | done（T1–T8 全 [x]） | SQLite artifact 落盘 + result_id + read_tool_result 分页回读 + 预算触发压缩 + 钉住最近错误/写入 + 类型感知预览 + 网页透明展示；38 个离线测试 + 真实模型/浏览器 E2E 通过 |

## 001 交付物

- 代码：`agent-lab/app.py`（CLI）、`agent-lab/webapp.py`（网页服务）、`agent-lab/agentlab/`（核心包）、`agent-lab/agentlab/web/index.html`（对话界面）
- 可观测性：`loop.run` 产出 `context / model / tool / final / stopped` 事件；网页端「过程追踪」展示输入组装与策略横幅、每步模型判断与最终决策、每个工具调用的必填 reason 与参数、接口 reasoning（无则标注）、本次实际发送消息预览与压缩信息、token/耗时、工具输出（含截断/分页提示）
- 预算与继续：默认步数 20（1–100 可调，网页可按任务设置）；达到预算输出结构化进度、保留历史，可点击「继续执行」追加预算
- 输出与上下文控制：read_file ≤120 行/4096 字符可续读（next_start_line）；list_dir ≤100 项紧凑名称；bash 2048 字符头 1200 + 尾 600；`reason` 为工具必填参数；旧结果压缩在 002 中升级为预算触发与类型化预览
- 真实模型验收：CLI 读 README / 写读 note.txt；Web 多步任务；5 文件读取触发旧结果压缩；预算 1 触发 stopped + 进度汇总；继续执行完成；浏览器实测判断说明/最终决策/调用理由/策略横幅/压缩信息，控制台 0 错误
- 文档：`agent-lab/README.md`、`docs/architecture.md`、`specs/001-minimal-agent/{spec,plan,tasks}.md`

## 002 交付物

- 代码：`agent-lab/agentlab/artifacts.py`（SQLite ArtifactStore + 分页回读）、`loop.py`（预算压缩/钉住/类型预览/落盘接线）、`config.py`（4 个新 env + context_policy）、`prompts.py`（回读规则）、`tools/registry.py + validate.py`（第 5 个工具与白名单）、`web/index.html`（策略/压缩/预览/result_id 展示）、`tests/test_artifacts.py` 与更新后的循环/网页测试
- Artifact 存储：默认 `agent-lab/artifacts/artifacts.db`（`ARTIFACT_DIR` 可改）；每次工具调用（ok/error/rejected）都生成 `result_id` 并保存完整 tool 消息 JSON；`read_tool_result(result_id, start, end, reason)` 默认 4096 / 最大跨度 8192，响应含 `source_result_id` / `truncated` / `next_start`
- 压缩策略：工具结果总字符 > `TOOL_RESULT_BUDGET_CHARS`（默认 12000）且条数 > `KEEP_RECENT_TOOL_RESULTS`（默认 3）才触发；保留最近 N 条完整；钉住最近一条错误/拒绝结果与最近一条 write_file 结果；旧结果生成类型感知预览（≤`OLD_TOOL_RESULT_MAX_CHARS`=360），仅当信封更短才替换；无 result_id 旧历史降级为前缀预览
- 原文保护：`state.messages` 与 trace 始终保存完整结果；只替换发给模型的副本；`input_preview` 标注压缩与类型化预览字段
- 测试与真实验收：全量 **38 tests — OK**；全部 Python 编译通过；真实 `deepseek-flash` 5 文件长任务 7 步完成，预算 12000 下第 5 步起压缩，模型调用 `read_tool_result` 回读 `res_138b25b0aa25` 后正确回答 `NEEDLE_7Q9-ORBIT-4821`；trace `agent-lab/traces/web-20261221-140500-627522.jsonl` 与 SQLite 对账一致；浏览器控制台 0 错误
- 文档：`specs/002-context-governance/{spec,plan,tasks}.md`、`docs/architecture.md`、`docs/context-management.md`、根 `README.md`、`agent-lab/README.md`

## 下一步

- [x] 001 验收并标 done（用户 2026-12-21 确认）
- [x] 002 按默认方案实现、测试验证并标 done（2026-12-21）
- [ ] 003 spec：L2b 会话级摘要 + token/窗口预算（候选，见 `docs/context-management.md` 第 7 节）
- [ ] 其他候选：审批与治理、状态持久化与恢复、SSE 流式推送过程事件、artifact 自动清理策略

## 设计输入（非正式 spec）

- `docs/context-management.md`：上下文与工具输出治理分析（协议层/运行层区别、L0–L3 主流做法、001 完成度、002 决议与落地结果、候选 003/004 任务草案）
