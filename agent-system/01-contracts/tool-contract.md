---
id: C-TC
title: Tool Contract
status: draft
version: 0.1
last_reviewed: 2026-12-08
related: [F-WHY, P-A, A-SCHEMA]
---

# 工具契约：条款与不变量

> 一句话：工具契约是概率决策者与确定执行者之间的接缝宪法，不是函数的 API 文档。
> 为什么存在：见 `../00-foundations/why-tool-contract.md`。
> 怎么练：见 `../02-playbooks/A-tool-contract.md`。
> 示例：见 `../03-artifacts/tool-schemas.json`。

## 1. 三个视角

| 视角 | 给谁看 | 内容 |
|---|---|---|
| 语义 | 模型 | name、description、when_to_use、when_not_to_use、schema、示例 |
| 执行 | 系统 | 类型、超时、幂等、错误码、部分成功、重试 |
| 治理 | 组织 | scope、审批、配额、审计、数据分级 |

只设计一个视角，另外两个视角一定会出事故。

## 2. 条款表

| 条款 | 补的缺口 | 必须为真 | 缺了会怎样 |
|---|---|---|---|
| name/description/when_not_to_use | 选择 | 模型能仅凭文本选对/排除 | 选错工具或永不选 |
| input_schema | 形态 | 非法参数在执行前被拒绝 | 类型错、缺字段、注入 |
| precondition/postcondition | 语义 | 工具只在合法状态调用 | 语义漂移、脏写 |
| error_codes | 失败 | 错误可分类、可判断是否重试 | 乱重试或直接放弃 |
| retry policy | 失败 | 重试层级明确、有上限 | 卡死、烧钱、重复副作用 |
| idempotency key | 重复 | 同一意图重复执行结果相同 | 重复写、重复通知 |
| output_policy | 体量 | 返回有上限、可引用、有时效 | 上下文溢出、丢引用 |
| permission_scope | 权力 | 执行层校验，不依赖 prompt | 越权、横向移动 |
| approval_required | 权力 | 不可逆动作有人签字 | 高风险动作被自动执行 |
| audit_fields | 追责 | 每次调用可复盘 | 无法回滚、无法定责 |
| version/deprecation | 变化 | schema 变更可回归 | 静默崩溃、评测失效 |

## 3. 十条不变量

1. **边界校验**：模型输入进入执行层前必须 schema 校验；不合法不执行。
2. **默认只读**：写操作必须显式声明；不可逆操作默认需要审批。
3. **写必幂等**：所有写操作带 idempotency key；重试不得产生第二次副作用。
4. **处处有界**：每个工具必须有 timeout、输出上限、重试上限。
5. **错误类型化**：返回稳定 error_code + retryable + user_message；不把 stack trace 给模型。
6. **最小权限**：每个工具声明 scope；执行层校验，不依赖 prompt。
7. **可审计**：记录 actor、args hash、tool version、latency、retry_count、approval_id、result status。
8. **可补偿**：不可逆操作必须有补偿或人工接管路径。
9. **版本化**：schema 变更必须版本化并跑回归。
10. **观察裁剪**：返回给模型的内容必须经过 output_policy（裁剪/引用/时效/去重）。

## 4. 与上下文治理的接口

- `output_policy` 决定上下文预算：返回多大、是否引用、是否去重、时效多久。
- `error_codes` 决定失败话术：哪些错误可以重试，哪些要转人工。
- `audit_fields` 决定可观测：trace 里必须有什么，才能复盘一次失败。

## 5. 与评测的接口

每个工具至少要能构造三类用例：

1. 正常路径：参数合法、返回正常。
2. 可恢复失败：超时、限流、5xx，验证重试与幂等。
3. 不可恢复失败：非法参数、越权、冲突，验证停止、转人工、审计。

## 6. 待验证的问题

- 哪些错误在编排层重试，哪些在工具内重试？边界是否稳定？
- 审批超时后是 abort、降级，还是转人工队列？
- 部分成功如何表达？`applied=false` 是否足够？
- 工具版本升级后，prompt 与 eval 如何同步？

## 7. 变更记录

- 2026-12-08 v0.1：初始条款与不变量，来自工具契约深挖。
