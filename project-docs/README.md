# project-docs

本目录存放**本工具包自身**的元治理文档，与 `docs/` 区分：

| 目录 | 对象 | 读者 |
|---|---|---|
| `../docs/` | **交付给下游消费方**的产品文档（SOP、模板、对照表、风险库） | 使用本工具包做 MySQL → DM8 改造的工程 |
| `project-docs/`（本目录） | **工具包自身**的计划、决策、领域流程、发布自检 | 工具包维护者（含未来 Claude Code 实例） |

## 子目录

- `plans/` — 路线图、发布自检清单
- `decisions/` — 架构 / 设计决策记录（为什么选 A 不选 B）
- `facts/` — 当前真实状态，含 `updated:` 字段，会过期（按需建立）
- `domain/` — 标准业务流程（角色、阶段、状态流转、异常路径）
- `_meta/doc-catalog.yaml` — 文档索引，新增文档需同步登记

> 跨工程通用的 MySQL → DM8 踩坑仍放根目录 `fix-issue/`（那是产品侧踩坑库），不放这里。

## 文档命名

`YYYY-MM-DD-<slug>.md`，日期为首次创建日期。中文文件名在跨平台工具链上易出问题，建议 slug 用英文。

## 新增文档流程

1. 判断语义类型（`plan` / `decision` / `fact` / `domain`）并落到对应子目录
2. 按 frontmatter 约定填 `type` / `title` / `created` / `updated` / `status` 等字段
3. 同步更新 `project-docs/_meta/doc-catalog.yaml`
4. 若结论推翻了 `docs/` 里的既有前提，必须在对应 `docs/` 文件留痕并记 `CHANGELOG.md`
