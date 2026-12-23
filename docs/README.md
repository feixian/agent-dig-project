# 文档地图与维护约定（Docs Guide）

> 状态：current（文档索引与约定）
> 日期：2026-12-23
> 关联：`specs/README.md`、`specs/STATUS.md`、`agent-system/README.md`、`agent-lab/README.md`、`docs/architecture.md`
> 定位：先看这页，再决定读什么、写哪里、怎么保持文档不混乱。本文只规定文档组织与维护方式，不替代正式 spec / STATUS。

## 1. 为什么这样分层

文档变多后，最容易出现的不是“文件太多”，而是同一件事有三份说法、旧结论跟着新代码走。这里按**职责**分层，再在 `docs/design/` 内按稳定领域命名：

| 位置 | 放什么 | 性质 | 典型内容 |
|---|---|---|---|
| `specs/<阶段>/` | 本阶段的 What / How / Why / 验收证据 | 正式、唯一来源 | `spec.md`、`plan.md`、`rationale.md`、`tasks.md`、`evidence/` |
| `docs/` | 跨阶段理解、架构地图、设计笔记、市场调研 | 设计与解释，非正式输入 | 本文、`architecture.md`、`design/`、`research/` |
| `agent-system/` | 通用理论、工具契约、学习框架 | canonical 概念与契约 | 五层栈、工具契约、学习计划 |
| `agent-lab/README.md` | 当前可运行代码的用法与配置 | 操作入口 | 安装、运行、测试、环境变量、当前能力 |

边界规则：

- 阶段内要验收什么、边界是什么、证据是什么：只写 `specs/<阶段>/`；不要复制到 `docs/`。
- 阶段讨论中形成的 Why、取舍、豁免边界：回写 `specs/<阶段>/rationale.md`（见 `specs/README.md` 规则 8）。
- 跨阶段的探索、市场调研、机制推导、未来方案：写 `docs/design/` 或 `docs/research/`，明确非正式，不替代 spec / STATUS。
- 一个概念只保留一个 canonical 文档；其他地方只链接，不抄写结论。

## 2. 目录结构

当前采用轻量结构：

```text
docs/
├─ README.md                         # 本文：地图、阅读路径、维护规则
├─ architecture.md                   # 系统总图（canonical）
├─ design/                           # 跨阶段设计笔记（非正式）
│  ├─ context-management.md          # 上下文与工具输出治理
│  ├─ context-flow.md                # 上下文流转与压缩机制图解
│  ├─ state-and-memory.md            # 会话持久化与长期记忆分层
│  └─ autonomy-and-safety.md         # 自主执行、隔离边界与验收节奏
├─ research/                         # 市场调研 / 对标 / 技术评估
│  └─ agent-landscape.md             # 001–004 与市场编码 Agent 对标
├─ operations/                       # 以后有启动/排障/验证手册再建
├─ decisions/                        # 以后有跨阶段 ADR 再建
└─ archive/                          # superseded 文档再建；保留 Git 历史
```

扩展阈值：

- 某个领域在 `docs/design/` 下超过 3 篇，再拆领域子目录（如 `design/context/`、`design/governance/`）；现在不预造空目录。
- 阶段相关的决策写回 `specs/<阶段>/rationale.md`；只有跨阶段、长期有效的不可逆决策才考虑 `docs/decisions/` ADR。
- 运行排障、环境搭建、验证命令等操作手册成熟后放 `docs/operations/`；代码用法更新仍以 `agent-lab/README.md` 为准。

## 3. 文档索引（新增或移动文档必须同步本表）

| 文档 | 类型 | 状态 | 回答的问题 | 关联 |
|---|---|---|---|---|
| `architecture.md` | 架构 | current | 东西在哪、模块怎么连、运行时怎么走 | 全项目 |
| `design/context-management.md` | 设计笔记 | current | 上下文/工具输出为什么分层、市场做法与候选 | 002–004，005+ |
| `design/context-flow.md` | 设计笔记 | current | 一次调用如何从底稿经过 L2a/Token/L2b 发给模型 | 002/003 |
| `design/state-and-memory.md` | 设计笔记 | current | 状态持久化（005）与长期记忆（008）边界 | 005/008 |
| `design/autonomy-and-safety.md` | 设计笔记 | current | 审批/策略/沙箱/审计、分支隔离、无人值守与验收节奏 | 004，后续增强 |
| `research/agent-landscape.md` | 调研 | current | 001–004 与市场编码 Agent 的差距 | 004–008 |

索引字段固定为：**文档、类型、状态、回答的问题、关联**。状态只用：`current`（当前有效）、`draft`（草稿）、`superseded`（已被替代）、`archived`（归档）。

## 4. 阅读路径

- **第一次进入项目**：`docs/README.md` → `docs/architecture.md` → `specs/STATUS.md` → 当前阶段 `spec.md`。
- **做设计 / 评估方案**：`architecture.md` → `design/` → `research/agent-landscape.md`；涉及当前阶段时再链接对应 `specs/<阶段>/rationale.md`。
- **运行 / 调试**：`agent-lab/README.md` → `architecture.md` 的接口与配置 → 当前阶段 `tasks.md` 的验证记录。
- **查术语 / 学习基础**：`agent-system/README.md` 与 `agent-system/00-foundations/glossary.md`。

## 5. 新增、移动、归档流程

新增文档前先回答：

1. 它回答的是**当前阶段验收**，还是**跨阶段理解**？前者放 `specs/<阶段>/`，后者放 `docs/`。
2. 是否已有 canonical 文档？有则修改原文档，不新建平行版本。
3. 属于 design、research、operations 还是 decisions？放进对应目录。
4. 是否有稳定的领域名？文件名用 kebab-case（小写连字符），不带日期、版本号、阶段号，例如 `state-and-memory.md`，不用 `state-v2-20261223.md`。

每篇文档顶部至少写清：

```md
> 状态：design-note / architecture / research / runbook / adr（current / draft）
> 日期：YYYY-MM-DD
> 关联：相关 docs / specs / 代码入口
> 定位：这篇回答什么、不负责什么
```

变更流程：

1. 新建或移动前先搜全仓旧路径引用（`rg`）。
2. 修改内容或移动文件后，同步 `docs/README.md` 索引与相关文档链接。
3. 决定被新结论替代时：旧文档标 `superseded` 并在顶部写替代链接，不直接删除；历史留在 Git。
4. 文档中的实现结论要链接代码或 `specs/<阶段>/` 证据；不要把临时运行产物、密钥、本机绝对路径写进仓库文档。

## 6. 日常执行与检查机制

原则要落地成“每次改文档都能查”，不靠记忆：

1. **提交前**：运行 `scripts\check_docs.cmd`。它检查：
   - `docs/` 下每篇 Markdown（除本文）都已出现在本页索引；
   - `docs/` 文档内出现的 `docs/...md` 引用路径都存在；
   - `docs/` 文件名不带日期/版本快照（如 `20261223`、`-v2`）且使用 kebab-case。
2. **每次新增/移动文档的提交**：同一提交内包含索引更新、链接修复、旧路径清理，保证没有悬空引用。
3. **每个阶段收尾**：对照该阶段 `rationale.md` / `tasks.md` 检查新增设计笔记是否有重复结论；需提升为正式规则的，只写入对应阶段 spec/rationale，并在文档索引里标注关联。
4. **每个阶段开始时**：先读 `docs/README.md` 与 `specs/STATUS.md`，再决定是否需要新建或更新设计笔记。
5. **定期轻量清理**：当 `docs/design/` 某领域超过 3 篇或出现多份旧口径时，按提示拆分子目录、标 `superseded` 或归档；不为了目录整齐做无意义搬运。

## 7. 常见反模式

- 不按代码模块建文档（不要为 `loop.py`、`webapp.py` 各建一篇，除非有稳定对外接口）；模块职责集中在 `architecture.md`。
- 不按日期/阶段建扁平文件（不要 `2026-12-23-xxx.md`、`004-notes.md`）；阶段信息放在正文关联与索引里。
- 不写并行版本（不要 `xxx-v2.md`、`xxx-new.md`）；直接更新 canonical 文档，旧内容用 `superseded` 保留。
- 不在 `docs/` 里复制 `specs/` 的验收标准或测试证据。
- 不让文档索引落后于文件移动；新增/移动必须同步本页。
