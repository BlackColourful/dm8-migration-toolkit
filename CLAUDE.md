# CLAUDE.md

This file provides guidance to Claude Code / ZCode when working with code in this repository.

## 仓库性质

这是一个**方法论工具包**，不是应用代码仓库。没有编译、构建或测试命令——全部内容是 Markdown 文档、Claude Code / ZCode Skills 定义与只读 Python 脚本。修改即"发布"，通常通过软链被下游工程消费。

- **消费方**：需要把 Java / Spring Boot 应用从 MySQL 迁移到达梦 DM8 的工程
- **消费方式**：把本仓库的 `skills/` 或整个工具包软链进消费方的技能目录（ZCode：`~/.zcode/skills/dm8-migration-toolkit`；Claude Code：`<工程>/.claude/skills/db-migration-*`），工具包一处改动、所有工程立即生效
- **版本管理**：`VERSION` + `CHANGELOG.md`，SemVer。骨架期 `0.x`，首个完整实测闭环后升 `1.0.0`
- **脚本**：`scripts/` 下只读、仅标准库，统一以 `python -I` 调用

## 核心架构

六阶段 SOP 驱动的双层结构：**文档层（`docs/`）定义流程，Skill 层（`skills/`）自动化执行**。两者一一对应，改一边通常要同步另一边。

```
SKILL.md                          ← 总入口：定位、核心原则、A–K 类目字母表、十个子技能
docs/2026-12-03-master-plan.md    ← 母方案，先读这份
├── sop/stage-{0..5}-*.md         ← 每阶段操作手册（与 Skill 对应）
├── checklists/                   ← 阶段出口检查清单
├── references/                   ← MySQL↔DM8 类型/语法/函数/实例参数/错误码/特性边界
├── risks/known-risks-dm8.md      ← R-101 起的风险库
└── templates/                    ← 下游工程产出文档的骨架模板

skills/                           ← 10 个子技能
├── db-migration-baseline        ← Stage 0: 前置调研三件套 + 持久层盘点
├── db-migration-sql-scan        ← Stage 0: 扫描 MySQL 特性，出风险矩阵骨架
├── db-migration-test-gap        ← Stage 1: 覆盖缺口评估与语义绑定
├── db-migration-test-plan       ← Stage 1: 把缺口拆成可执行 Task 计划
├── db-migration-test-execute    ← Stage 1: 按 Task 编号补测、验证、回写进度
├── db-migration-schema-convert  ← Stage 3: DDL 转换、引号策略、索引与统计信息
├── db-migration-dialect-rewrite ← Stage 4: 方言差异分组出 diff（不自动改码）
├── db-migration-self-check      ← Stage 5: 交付前方言遗漏自检
├── db-migration-verify          ← Stage 5: 双轨回归、Schema 对齐、验收报告
└── work-cycle-auto              ← 全程编排，每 Stage 有 GATE；commit/tag/push 需单独授权

fix-issue/                       ← 跨工程共享踩坑库（DM8 错误码级，四要素）
scripts/                         ← 只读脚本：扫描 / Schema 校验 / 语句计数
project-docs/                    ← 工具包自身的元治理记录（plan/decision/fact/domain）
```

**关键耦合点**：Skill 的 `SKILL.md` 会引用 `docs/templates/*.md`、`docs/references/*.md` 与 `docs/sop/*.md`。重命名或移动文档时，必须 grep 所有 Skill 确保引用同步更新。

## 不可动摇的前提假设

改任何文档 / Skill 前先确认仍然成立，否则升级到母方案层面讨论：

1. **目标库是达梦 DM8（8.x，Oracle 兼容系）**，不是 HighGo / GaussDB / PostgreSQL。按 PG 改会踩引号策略、标识符大小写折叠、`IDENTITY`、`MERGE INTO` 一整套错（见 `SKILL.md` 开头对照表）
2. **实例级参数不可变**：`CASE_SENSITIVE`、`LENGTH_IN_CHAR`、`PAGE_SIZE` 建实例时定，之后改不了；拿不到实际值不许开工
3. **不做数据迁移**，只做程序适配——数据搬运由厂家 DTS 或独立脚本负责，本工具包只做迁移后校验
4. **不改架构**：保留 MyBatis / MyBatis-Plus / Hibernate / JdbcTemplate 原结构，不重构分库分表 / 读写分离
5. **实测优先于文档**：每条"必须改 / 不用改"的判断要有可复现证据（错误码原文、语句计数、双轨结果）；未实测的标 `待实测`，不要写成结论
6. **集成测试必须用真实数据库**：禁用 Testcontainers、`@MockBean` 替数据源、H2 / HSQLDB
7. **集成测试必须使用真实 schema 对象**：测试代码、`@Sql`、`@BeforeAll`、fixture、support helper、验证工具不得自行执行 `CREATE DATABASE` / `CREATE SCHEMA` / `CREATE TABLE` / `CREATE TEMPORARY TABLE` / `CREATE TABLE ... LIKE ...` / `ALTER TABLE` / `DROP TABLE` / `DROP TEMPORARY TABLE`；数据准备只允许对真实库中已存在的表做 `INSERT` / `UPDATE` / `DELETE` 并清理
8. **缺失库、表、字段必须早暴露**：Stage 0 / Stage 1 必须对代码引用的库、表、字段与真实 MySQL schema 做差异检查，发现缺失立即记为 blocker；禁止通过临时库、临时表、影子表、fixture 表绕过
9. **Flyway 严禁改历史脚本**：新建 DM8 方言目录（如 `db/migration/dm8/`），历史 MySQL 脚本保持只读
10. **集成测试不写 `@ActiveProfiles`**：数据库 profile 由 Maven Profile 通过 `maven-surefire-plugin` 的 `systemPropertyVariables` 注入 `spring.profiles.active` / `it.db.*`，测试代码完全不感知数据库
11. **`?compatibleMode=mysql` 无害但零效果**：不得把它写成"兼容性保障"；不要为迁移改实例级 `COMPATIBLE_MODE`

## Skill 写作约定

每个 `skills/<name>/SKILL.md` 顶部是 YAML frontmatter（`name` + `description`），被客户端解析用于分发触发。**`description` 字段决定 Skill 能否被正确触发**，修改时务必保留"触发场景 + 关键动词"。

Skill 统一结构：触发场景 → 前置条件 → 输入 → 执行步骤 → 输出 → 约束 → 后续步骤。大多数 Skill 产出**只写文档、不改代码**：`db-migration-dialect-rewrite` 只给 diff 建议，`db-migration-test-execute` 会写测试代码但不改业务代码，`work-cycle-auto` 的 commit / tag / push 必须单独授权。

类目字母体系（A/B/C/D/E/K）以根 `SKILL.md`「类目字母表」为唯一权威，与 `scripts/dm8_scan.py`、`skills/db-migration-self-check/self-check-rules.md` 逐条对应。两套分层（改造量成本分层 / Stage 4 改写工作分组）不是字母类目，引用时必须写中文全称。

## 文档命名与落盘

- 本仓库内文档：`YYYY-MM-DD-<slug>.md` 日期前缀
- Skill 产出到下游工程时，落到 `<project>/project-docs/` 下按语义分目录：
  - `facts/`：扫描输出、实例基线、持久层盘点、风险矩阵、测试缺口
  - `plans/`：补测执行计划、Stage 4 改写清单
  - `decisions/`：方案选型记录
  - `reports/`：测试基线、迁移报告、方言自检报告
  - `fix-issue/`：本工程遇到的坑（通用的再回灌本工具包 `fix-issue/`）
- `fix-issue/` 准入四要素：**现象 + 根因 + 修复/规避 + 来源**（来源须是可核对的工程文件/条件，不收录"网上看到""文档说"）

## 迭代机制

- **实测工程**：首个完成 0→5 闭环的 MySQL → DM8 工程（DM8 8.1.4.80，`CASE_SENSITIVE=1`）
- 实测中发现的问题 → 回灌到 `fix-issue/` 和对应 `references/` / `risks/`，同步更新 `CHANGELOG.md`
- 框架非必要不在新工程加入后大改，优先让下游工程按既有版本执行

## 工具包自身的元治理：`project-docs/`

与交付给下游的 `docs/` 区分，本仓库**自身**的计划、决策、事实、领域流程落在 `project-docs/`：

- `project-docs/plans/` — 路线图、发布自检清单
- `project-docs/decisions/` — 架构/设计决策记录（目标库 DM8、无兼容脚本路线、软链分发）
- `project-docs/facts/` — 会过期的事实（按需建立）
- `project-docs/domain/` — 标准业务流程（六阶段角色与状态流转）
- `project-docs/_meta/doc-catalog.yaml` — 索引，新增文档需同步登记

**判别口径**：修改是"交付给下游"的内容 → 改 `docs/`；是"工具包维护者自己的记录" → 改 `project-docs/`。

## 常见操作

- 查总方案与阶段分工：`docs/2026-12-03-master-plan.md`
- 查 DM8 特性边界总览：`docs/references/dm8-compatibility.md`
- 查错误码：`docs/references/dm8-error-codes.md`
- 查当前路线图：`project-docs/plans/2026-12-03-v1.0.0-roadmap.md`
- 修改某阶段 SOP：同步检查对应 Skill 的步骤列表是否需要调整
- 新增一条踩坑：先判断是否通用（其他 MySQL→DM8 工程也会遇到）再放入根目录 `fix-issue/`，否则留工程本地
- 新增对照表条目：同步在相关 Skill 的"后续步骤"里建立引用
- 新增 `project-docs/` 下的文档：同步更新 `project-docs/_meta/doc-catalog.yaml`
- 发布前自检：`python -I scripts/toolkit_selfcheck.py`（退出码 0 = 通过；口径见 `project-docs/plans/2026-12-15-toolkit-smoke-test.md`）
