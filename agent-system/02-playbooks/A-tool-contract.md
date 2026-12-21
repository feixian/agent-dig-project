# Deep Dive A：工具契约与失败语义（2 小时）

> 定位：不按天打卡，不写 agent loop，不接真实 API，不学 MCP。
> 目标：回答一个问题——**模型犯错时，系统在哪一层兜底？**
> 产出：3 份工具契约 + 1 张 failure matrix + 1 个 ADR。
> 配套模板：`../03-artifacts/tool-schemas.json`、`../03-artifacts/tool-contract-workbench.md`

## 0. 为什么先做 A（3 分钟读一遍）

- 工具是 Agent 与外部世界唯一的接口；工具契约不清楚，上下文治理和状态机都是空中楼阁。
- 生产事故绝大多数来自工具：参数错、超时、部分成功、重复写、越权、返回过大、错误信息误导模型。
- 面试里区分“会搭 demo”和“能上生产”的，往往就是：**你的重试放在哪一层？写操作怎么幂等？越权谁拦？**
- 工具契约同时定义了 B（上下文治理）的输入：返回多大、错误怎么表述、什么该进上下文。

## 1. 时间盒（120 分钟）

| 段 | 时间 | 动作 | 产出 |
|---|---|---|---|
| 0 | 0–10 min | 读 Microsoft L4 README 的 schema 部分 | 划出 schema 要素 |
| 1 | 10–25 min | 读 Anthropic《Writing effective tools for agents》 | 8 条设计原则 |
| 2 | 25–55 min | 回答下面 8 个问题，写初稿 | 8 个答案 |
| 3 | 55–85 min | 设计 3 个工具契约 | `../03-artifacts/tool-contract-workbench.md` |
| 4 | 85–110 min | 填 failure matrix（10 种失败 × 处理层） | failure matrix |
| 5 | 110–120 min | 写 ADR-001（重试/幂等/权限策略） | ADR |

> 只有 90 分钟：跳过段 1，直接做段 2–5。读文章可以留到之后。

## 2. 阅读材料（只读这些，35 分钟）

- Microsoft L4 Tool Use（只看 schema 和 tool loop，不看全部代码）
  https://github.com/microsoft/ai-agents-for-beginners/blob/main/04-tool-use/README.md
- Anthropic《Writing effective tools for agents》（工具粒度、命名、返回值）
  https://www.anthropic.com/engineering/writing-tools-for-agents
- 可选：OpenAI function calling 文档（参数 strict 模式、并行调用）
  https://platform.openai.com/docs/guides/function-calling

> 读的时候带着问题：**这段内容对应到我 failure matrix 的哪一格？**

## 3. 必答的 8 个问题（段 2 输出）

1. **工具选择**：工具名和 description 怎么写，模型才会在正确的时候选它？举一个会被误选的反例。
2. **参数设计**：什么时候用 enum，什么时候用自由文本？什么时候拆成多个工具而不是一个工具多参数？
3. **参数校验**：模型给了非法参数（类型错、越界、缺字段），是在工具内校验、在编排层校验，还是让模型重问？为什么？
4. **返回裁剪**：返回多大算“过大”？裁剪、分页、摘要分别用在什么场景？怎么保证引用可追溯？
5. **错误分类**：把错误分成 transient / permanent / validation / permission / partial / ambiguous 六类，每类是否可重试？
6. **重试层级**：模型重试、工具内部重试、编排层重试、人工兜底，各自的边界在哪？什么时候**不能**重试？
7. **幂等与部分成功**：写操作的 idempotency key 从哪来？重复调用怎么识别？写了一半怎么补偿或标记？
8. **权限与审计**：工具怎么声明权限域？高风险操作谁审批、超时怎么办？trace 里必须记哪 8 个字段才能复盘一次失败？

> 答案不要求长，每个 2–3 句，但必须写“为什么”。

## 4. 建议的 3 个工具（段 3 输出）

| 工具 | 类型 | 难点 | 要练的契约点 |
|---|---|---|---|
| `search_docs` | 只读、高频 | 返回大、可能不相关 | 裁剪 + 引用 + 空结果处理 |
| `get_ticket` | 只读、结构化 | 字段多、PII、时效 | 字段过滤 + NOT_FOUND 语义 |
| `update_ticket` | 写、高风险 | 幂等、越权、部分成功 | 审批 + idempotency key + 审计 |

`../03-artifacts/tool-schemas.json` 里已经给了这 3 个工具的**示例契约**，直接改，不要从空白开始。

## 5. 工具契约模板（每个工具填一张）

| 字段 | 说明 | tool 1 | tool 2 | tool 3 |
|---|---|---|---|---|
| name | 动词开头、语义唯一 | | | |
| description | 什么时候用/不用；模型读的就是它 | | | |
| when_to_use | 2–3 条 | | | |
| when_not_to_use | 2–3 条，防误选 | | | |
| input_schema | 类型、枚举、默认值、additionalProperties | | | |
| required | 必填字段 | | | |
| output_shape | 返回结构 | | | |
| output_policy | max_bytes、裁剪、去重、引用、时效 | | | |
| side_effect | read / write / external | | | |
| idempotency | 是否需要 key、key 来源、TTL | | | |
| permission_scope | 例如 docs:read / tickets:write | | | |
| timeout_ms | 超时时间 | | | |
| retry | 次数、退避、可重试错误、不可重试错误 | | | |
| approval_required | 哪些动作、谁审批、超时行为 | | | |
| error_codes | 结构化错误码 | | | |
| audit_fields | 复盘必须记录的字段 | | | |
| fallback | 失败时的降级话术/动作 | | | |

## 6. Failure Matrix（段 4 输出，≥10 行）

已给你行名，你只需要填后面的列。

| 失败模式 | 怎么发现 | 处理层（工具/编排/模型/人工） | 是否重试 | 是否需审批 | 对用户怎么说 | trace 记什么 |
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

> 判断标准：同一格不能既写“重试”又写“不重试”。不确定就写“需要实验验证”。

## 7. ADR 模板（段 5 输出）

标题：ADR-001 工具失败与重试策略

- 状态：Proposed
- 背景：Agent 调用工具时会出现 X/Y/Z 类失败
- 决策：transient 错误在编排层重试 N 次；validation 不重试，回给模型修正；write 操作必须带 idempotency key；closed/escalated 状态变更需人工审批
- 备选方案：全部在工具内重试 / 让模型自己重试 / 直接失败转人工
- 不选的理由：模型重试不可控且烧 token；工具内重试无法感知业务意图
- 后果：编排层复杂度上升，需要 state 记录 retry_count 和 idempotency_key
- 验证方法：构造 10 条失败注入用例，统计恢复率和重复写次数

## 8. 怎么算完成

- [ ] 3 个工具契约全部填满，`update_ticket` 有明确的审批与幂等设计
- [ ] failure matrix ≥10 行，每行能说出处理层和理由
- [ ] 能回答四种情况：参数错、超时、重复写、越权，分别在哪层兜底
- [ ] 能指出 3 个工具里最危险的是哪个，为什么
- [ ] ADR 里有一条“可实验验证”的假设
- [ ] 能说出工具的 `output_policy` 和 `error_codes` 会怎么影响 B（上下文治理）

## 9. 常见错误（自查）

- 工具太细或太粗：一个工具干太多，或每个字段一个工具。
- description 写成给人看的，而不是给模型看的选择依据。
- 返回整个上游 JSON，不做裁剪和去重。
- 错误直接把 stack trace 丢给模型。
- 所有错误都重试，包括 INVALID_ARGUMENT 和 FORBIDDEN。
- 写操作没有幂等键，重试造成重复写。
- 权限只在前端或 prompt 里控制，没有服务端 scope 校验。
- trace 只记最终答案，不记 args / 错误码 / retry_count，事后无法复盘。

## 10. 完成后接 B

A 的产出是 B 的输入：`output_policy` 决定上下文预算，`error_codes` 决定失败话术，`audit_fields` 决定可观测。
做完 A，告诉我，我给你 B：上下文治理（预算、检索触发、结果准入、压缩、防污染）。
