# 术语表

> 只收容易混、且会影响架构决策的词。每条给“一句话定义 + 常见混淆”。

## Agent vs Workflow

- **Agent**：由模型决定下一步动作，包含工具调用、观察、再决策的循环。
- **Workflow**：步骤由代码/图预先定义，模型只负责某些节点内的生成或判断。
- **常见混淆**：有 LLM 不等于 Agent；关键看“谁决定下一步、失败谁负责”。

## Context vs State vs Memory

- **Context**：这一轮模型能看到的 token 集合，受预算限制，随轮次变化。
- **State**：跨轮持久化的事实，可恢复、可审计，是 source of truth。
- **Memory**：把 State/Context 中值得长期保留的内容提升到长期存储的策略。
- **常见混淆**：把聊天历史当 State；把向量库当 Memory；把摘要当 Context 治理的全部。

## Observability vs Evaluation

- **Observability**：trace、span、token、成本、延迟、错误码；回答“发生了什么”。
- **Evaluation**：数据集、评分器、指标、回归门禁；回答“好不好、有没有退步”。
- **常见混淆**：有日志就等于有评测；有 dashboard 就等于有反馈闭环。

## Permission vs Guardrail vs Approval vs Audit

- **Permission**：谁能调用哪个工具（authz / scope）。
- **Guardrail**：运行时什么输入/输出/动作允许（注入防护、内容策略、参数边界）。
- **Approval**：高风险或不可逆动作的人工签字。
- **Audit**：记录谁在何时依据什么做了什么，能否回滚。
- **常见混淆**：把四件事都叫“权限”。

## Tool vs Tool Contract

- **Tool**：一个可执行的能力（函数/API/命令）。
- **Tool Contract**：模型与执行者之间的全部约定：描述、schema、错误语义、返回裁剪、权限、幂等、审计。
- **常见混淆**：把 API 文档当工具契约；只写 schema，不写失败与权限。

## MCP vs Function Calling

- **Function Calling**：模型输出“我要调用某个函数 + 参数”的机制。
- **MCP**：工具/资源如何被发现、连接、授权、调用的协议层。
- **常见混淆**：以为 MCP 是模型；以为有了 MCP 就不需要工具契约。

## Deterministic Boundary

- **定义**：在概率模型与确定系统之间，用校验、schema、幂等、权限、审批等机制提供确定性保证的接口层。
- **常见混淆**：试图让模型本身确定；忽略边界上的确定性设计。

## Trajectory Evaluation

- **定义**：评的不只是最终答案，还评中间步骤、工具选择、参数、顺序、是否越权。
- **常见混淆**：只评最终答案；忽略“答对了但过程危险”。

## HITL（Human-in-the-loop）

- **定义**：在关键节点让人审批、纠正、接管；包括中断、恢复、超时、升级。
- **常见混淆**：以为 HITL 就是加一个“确认”按钮；没有状态持久化和超时策略。

## Durable Execution

- **定义**：长任务在进程崩溃、重启、超时后能从 checkpoint 恢复，不重复副作用。
- **常见混淆**：把重试当恢复；没有 checkpoint 和幂等，重试会放大问题。

## Idempotency

- **定义**：同一业务意图重复执行，结果与执行一次相同；写操作靠 idempotency key 实现。
- **常见混淆**：以为“接口成功返回”就等于幂等；忽略部分成功和重复通知。

## Blast Radius

- **定义**：一次错误动作最多能影响多大范围（数据、用户、资金、系统）。
- **常见混淆**：只做权限校验，不做范围限制、配额、审批和回滚设计。
