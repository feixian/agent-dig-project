# 项目宪章（Constitution）

> 跨阶段不变的硬约束。spec 与代码冲突时，以本文件为准；要改先改这里并写明理由。

## 一、边界不变量（来自 agent-system/01-contracts/tool-contract.md）

1. 边界校验：模型输出进执行层前必须 schema 校验；不合法不执行。
2. 默认只读：写操作显式声明；不可逆操作默认需要审批。
3. 写必幂等：写操作带 idempotency key，重试不得产生第二次副作用。
4. 处处有界：每个工具有 timeout、输出上限、重试上限。
5. 错误类型化：稳定 error_code + retryable + message；不把 stack trace 给模型。
6. 最小权限：工具声明 scope，执行层校验，不依赖 prompt。
7. 可审计：每步有 trace（step、tool、args、latency、status…）。
8. 观察裁剪：返回给模型的内容受预算约束（裁剪/引用/时效/去重）。
9. 停止条件显式：不能只靠模型说「完成了」；必须有步数/预算硬上限。
10. 状态可序列化：state 能 dump / load，为恢复留缝。

> 第一阶段落地：1、4（timeout + 步数上限）、5、7、9、10 的缝；2、3、6、8 留到后续阶段。
>
> 条款落地台账（状态、证据、目标阶段与豁免边界）见 `specs/STATUS.md` 的「宪章条款落地台账」。当前按用户确认：第 8 条已由 002 落地；第 2、3、6 条继续延后，由 004「审批与治理」收敛；豁免边界为仅本机单用户实验用途，禁止生产/远程/无人值守使用。

## 二、工程原则

- 先 spec 后代码；spec 未 approved 不动实现。
- 第一阶段不引重型框架：手写 loop，标准库优先；要引依赖先写进 plan。
- 模型可替换：loop 只依赖 `decide(messages, tools) -> Decision`。
- 离线可测：循环/校验测试用 stub Model，不联网也能跑；真实模型走 live 验收。
- 一个概念一个 canonical 文档：只链接，不复制。
- 没有验证证据不算 done。

