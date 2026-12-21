# 工具契约工作台

> 配套：`../02-playbooks/A-tool-contract.md` · 示例：`tool-schemas.json`
> 用法：先把示例改到能自洽，再填 failure matrix，最后写 ADR。

## 一、工具契约（3 个）

### 1. search_docs

| 字段 | 内容 |
|---|---|
| name | search_docs |
| description | |
| when_to_use | |
| when_not_to_use | |
| input_schema | |
| required | |
| output_shape | |
| output_policy（max_bytes/裁剪/去重/引用/时效） | |
| side_effect | read |
| idempotency | not_applicable |
| permission_scope | docs:read |
| timeout_ms | |
| retry（次数/退避/可重试/不可重试） | |
| approval_required | false |
| error_codes | |
| audit_fields | |
| fallback | |

### 2. get_ticket

| 字段 | 内容 |
|---|---|
| name | get_ticket |
| description | |
| when_to_use | |
| when_not_to_use | |
| input_schema | |
| required | |
| output_shape | |
| output_policy | |
| side_effect | read |
| idempotency | not_applicable |
| permission_scope | tickets:read |
| timeout_ms | |
| retry | |
| approval_required | false |
| error_codes | |
| audit_fields | |
| fallback | |

### 3. update_ticket（最危险，重点设计）

| 字段 | 内容 |
|---|---|
| name | update_ticket |
| description | |
| when_to_use | |
| when_not_to_use | |
| input_schema | |
| required | |
| output_shape | |
| output_policy | |
| side_effect | write |
| idempotency（key 来源/TTL/重复返回） | |
| permission_scope | tickets:write |
| timeout_ms | |
| retry（明确 never_retry_on） | |
| approval_required（哪些状态/谁/超时） | |
| error_codes | |
| audit_fields | |
| fallback | |

## 二、Failure Matrix

| 失败模式 | 怎么发现 | 处理层 | 是否重试 | 是否需审批 | 对用户怎么说 | trace 记什么 |
|---|---|---|---|---|---|---|
| 模型编造参数 | | | | | | |
| 参数类型/枚举错误 | | | | | | |
| 工具超时 | | | | | | |
| 上游 5xx / 限流 | | | | | | |
| 返回空结果 | | | | | | |
| 返回脏数据/缺字段 | | | | | | |
| 返回超长 | | | | | | |
| 部分成功（写一半） | | | | | | |
| 重复调用（模型循环） | | | | | | |
| 越权调用 | | | | | | |
| 工具输出中带注入指令 | | | | | | |
| 审批超时 | | | | | | |

## 三、ADR-001：工具失败与重试策略

- 状态：Proposed
- 背景：
- 决策：
- 备选方案：
- 不选的理由：
- 后果：
- 验证方法：

## 四、自查

- [ ] 每个工具的 when_not_to_use 都写了
- [ ] 写操作有 idempotency key，重试路径不会重复写
- [ ] INVALID_ARGUMENT / FORBIDDEN 明确不重试
- [ ] 高风险状态变更有审批与超时行为
- [ ] 每个工具都有 output_policy，避免把大 JSON 灌进上下文
- [ ] trace 字段足以复盘：args、错误码、retry_count、latency、审批 id
