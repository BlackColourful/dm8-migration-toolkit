---
updated: 2026-12-03
scope: MySQL → 达梦 DM8 迁移通用母方案
based-on: example-app@feature/db-migration-dm8 实测
---

# MySQL → 达梦 DM8 迁移母方案

## 1. 目标与边界

### 1.1 目标

把一个在 MySQL 上运行的 Java 应用，在**不改架构、不改业务逻辑**的前提下，切换到达梦 DM8，并使功能、测试、性能三项可验收。

### 1.2 范围内

| 项 | 内容 |
|---|---|
| 配置层 | JDBC 驱动、URL、连接池、ORM 方言、分页方言、字符集/时区 |
| Schema 层 | 建库建用户、表、索引、视图、种子数据、统计信息 |
| SQL 层 | Mapper XML、注解 SQL、原生 SQL 字符串中的方言差异 |
| 依赖层 | 驱动替换、MySQL 驱动排除、架构相关原生库排除 |
| 测试层 | 真实库集成测试基线与双轨回归 |

### 1.3 范围外

- **数据迁移执行**：由厂家 DTS 工具或独立迁移脚本负责。本方案只做迁移**后的**结构/字段/行数校验。
- **架构重构**：不换 ORM、不拆服务、不改分库分表策略。
- **性能调优专项**：只做"是否退化"的对比，不做优化。
- **灰度切换与回滚演练**：本方案给出回滚步骤，演练由运维执行。

### 1.4 一条硬约束

**迁移 commit 不夹带历史缺陷修复。** 迁移过程中发现的历史缺陷（实体与 DDL 漂移、死 SQL、类型不当）单独记录、单独提交。理由：迁移出问题时要能整段回滚，混在一起就没法切。

## 2. 六条核心原则

**P1 实测兜底。** 每条"必须改/不用改"的判断都要有证据：错误码原文、语句执行计数、两次结果对比。本方案中的数字都标了出处。

**P2 只做方言适配。** 改写范围限定在"DM8 不认的写法"，不做语义重构。等价改写优先于重写。

**P3 Schema 单一事实源。** 建表脚本是列名的唯一权威。实体、Mapper、`@TableField` 全部向它对齐。发现漂移先修脚本或先修实体，**不要两边各改一半**。

**P4 测试打真实库。** 集成测试连真实 DM8，禁 Testcontainers、禁 `@MockBean` 替数据源、禁测试自建库表。理由见 §4。

**P5 引号策略一次定死。** DDL 与代码的标识符引号策略必须在同一次改造里统一，不允许"先建库，代码后面再说"。

**P6 踩坑即回灌。** 每个坑按四要素入库，通用的进 `fix-issue/`。

## 3. 阶段划分

| 阶段 | 名称 | 工期 | 关键产出 | 出口门禁 |
|---|---|---|---|---|
| 0 | 立项与摸底 | 0.5d | 目标库参数事实、持久层清单、风险矩阵骨架 | 三件套齐全，无未知 schema 缺口 |
| 1 | 测试兜底 | 1–3d | MySQL 基线绿、测试 profile 可切换 | 真实库绿、零 DDL、零 Mock |
| 2 | 配置切换 | 0.5d | 驱动/URL/池/方言就位 | 方言真实生效、MySQL 驱动零残留 |
| 3 | Schema 迁移 | 1–2d | 建库脚本可重复执行、对象计数对齐 | 引号策略统一、实体列对齐 |
| 4 | 方言适配 | 按扫描报告 | 风险矩阵逐条闭合 | 双轨绿、每条有证据 |
| 5 | 验收交付 | 0.5–1d | 验收报告、回滚方案、回灌条目 | 两轮对比无未解释差异 |
| **合计** | 阶段 0–3 + 5（**不含阶段 4**） | **3.5–7d** | — | — |

**阶段 4 的工期不可预估，因为它取决于扫描报告的实际命中数。** 上表合计刻意不含阶段 4：
把它折成一个天数会掩盖"这个工程到底有多少 SQL 要改"这个真正决定工作量的变量。
正确做法是先跑完 Stage 0 的扫描，用 🔴 命中数与文件分布（`db-migration-sql-scan`）另出估算，
再与上表 3.5–7d 相加。本文档 §11 的量化基线只覆盖 DDL 规模（49 条建表语句 / 89 条索引语句），
**不含扫描命中数**——命中数随工程差异极大（同一套模板下，一个工程可能只有几十处，
另一个可能有上千处），所以本方案不给它一个通用天数。

**阶段 1 与阶段 2 的顺序不能换。** 先有可回归的测试，再换配置；否则配置一换，失败原因无法归因到"改错了"还是"本来就有问题"。

## 4. 测试硬门禁（不可协商）

这组规则的作用是让测试**只测方言差异**，不测测试脚手架：

1. 集成测试连**真实 DM8**（以及并行维护的 MySQL 基线库）。
2. **禁用 Testcontainers**：容器里的不是目标实例，参数（`CASE_SENSITIVE`、`PAGE_SIZE`、版本）不一致。
3. **禁用 `@MockBean` 替数据源**：Mock 掉数据源等于没测 SQL。
4. **测试不得创建数据库对象**。明确禁止：
   - `CREATE DATABASE` / `CREATE SCHEMA`
   - `CREATE TABLE` / `CREATE TEMPORARY TABLE`
   - `CREATE TABLE ... LIKE ...`
   - `ALTER TABLE`
   - `DROP TABLE` / `DROP TEMPORARY TABLE`
5. 测试数据准备只允许对**已存在的真实表**做 `INSERT/UPDATE/DELETE`，并且必须能清理。推荐**标记行模式**：所有测试数据打一个专属标记列值（如 `cr_user='__IT__'`），`@AfterEach` 按标记删除。
6. 需要的表/列在真实 schema 中不存在 → **上报 blocker**，不许用临时表绕过。绕过一次，后面所有验证都失去意义。
7. **测试里不写 `@ActiveProfiles`**。数据库 profile 由 Maven Profile + surefire `systemPropertyVariables` 注入 `it.db.*`，从而同一份测试代码在基线库与目标库之间**零改动切换**。见 `sop/stage-1-test-baseline.md`。
   注意这里是**测试脚手架**的注入机制，与生产运行时的 `spring.datasource.*` + `${DATABASE_URL}` 是两套、不冲突（见 `skills/db-migration-test-execute/SKILL.md`）。测试若改成读环境变量，就没法用 `-P` 切库，双轨回归失效。

## 5. 改造量分层

按"改动成本"而不是按"语法分类"分层，便于估工：

> **这一层是成本口径，不是扫描器的类目字母。** 扫描器（`scripts/dm8_scan.py`）用
> A/B/C/D/E/K 表示规则类目，两套字母含义不同（例如本表的"语法层"含 `GROUP BY` 严格化这类高成本项，
> 扫描器 A 类还含反引号这种极低成本项）。为避免混用，本表**不使用字母前缀**。
> 唯一保留的别名是"验证层"，它在其他文档里常被称作"F 层：先测后改"，指同一件事。
> **但 F 并不是扫描器字母**：扫描器只有 A/B/C/D/E/K 六类（权威表在 `SKILL.md`），没有 F。在风险矩阵、清单里把 F 当成一个类目字母去填，就是错的；说"验证层（旧称 F 层）"可以，写成"F 类"不可以。

| 层 | 典型内容 | 是否必改 | 成本 |
|---|---|---|---|
| 配置层 | 驱动坐标、URL、池参数、方言类名 | 必改 | 极低，但**必须验证生效** |
| 依赖层 | MySQL 驱动排除、aarch64 原生库排除 | 必改 | 低，需重打包 |
| 函数层 | `DATE_FORMAT`→`TO_CHAR`、`FIND_IN_SET`→`INSTR`、双引号字面量→单引号 | 必改 | 中，逐个查调用点 |
| 语法层 | `GROUP BY` 严格化、`DISTINCT` 替代 `GROUP BY id`、反引号 | 必改 | 高，易连带 |
| 类型/保留字层 | `IDENTITY(1,1)`、保留字列名、`TEXT/CLOB` | 必改 | 中高，**牵连代码** |
| 验证层（"先测后改"，旧称 F 层） | `LIMIT`、`REGEXP_LIKE`、隐式转换、`NOW()` | **先测后改** | 低，但漏了会白改 |

**验证层（先测后改）的存在是本方案与纸面预案的最大区别。** 纸面预案倾向"全部改写保险"，实测发现多数不用改；无谓改写会引入新 bug（例如把可用的 `LIMIT m,n` 改错边界）。

## 6. 命名约定

| 对象 | 约定 |
|---|---|
| 文档 | `YYYY-MM-DD-<主题>.md` |
| 事实清单 | `<project>/project-docs/facts/YYYY-MM-DD-*.md` |
| 风险矩阵 | `<project>/project-docs/facts/YYYY-MM-DD-risk-matrix.md` |
| 改写清单 | `<project>/project-docs/plans/YYYY-MM-DD-stage4-<类别>-rewrite.md` |
| 决策记录 | `<project>/project-docs/decisions/YYYY-MM-DD-*.md` |
| 验收报告 | `<project>/project-docs/reports/YYYY-MM-DD-dm8-migration-report.md` |
| 工程内踩坑 | `<project>/project-docs/fix-issue/YYYY-MM-DD-*.md` |
| 分支 | `feature/db-migration-dm8`（若已有专项分支如 `feature/db-migration-*-dm8` 则沿用） |
| Maven profile | `integration-mysql-baseline` / `integration-dm8` |
| 基线 tag | `stage-1-baseline-mysql-green` |
| 完成 tag | `stage-5-dm8-migration-done-v<版本>` |

## 7. 前置调研三件套（不可省）

1. **目标实例参数**：`SF_GET_CASE_SENSITIVE_FLAG()`、`PAGE_SIZE`、`UNICODE_FLAG`、`LENGTH_IN_CHAR`、`BLANK_PAD_MODE`、`COMPATIBLE_MODE`、DBMS 版本、主备角色。命令见 `references/dm8-instance-parameters.md`。
2. **持久层盘点**：ORM 框架与版本、Mapper 数量与类型（BaseMapper / XML / 注解 / JdbcTemplate）、是否有手写分页、是否有存储过程、自研 `DbType` 枚举。
3. **特性依赖扫描**：`scripts/dm8_scan.py` 输出，产风险矩阵骨架。

缺任何一项不要开工。**特别是第 1 项：`CASE_SENSITIVE` 与 `PAGE_SIZE` 建库后不可改，拿不到就是赌。**

## 8. Pilot 流程

多工程批次改造时，先选一个**持久层最复杂**的工程做 Pilot：

1. 完整走完 0→5，记录每阶段实际耗时
2. 把与预判不符的点全部回灌本工具包（映射表纠正、风险库新增、脚本规则调整）
3. Pilot 通过后才批量复制到其余工程

选最复杂的做 Pilot，是因为简单工程的顺利会掩盖方言问题。

## 9. 配套清单

- [checklists/pre-research-checklist.md](checklists/pre-research-checklist.md)：开工前材料齐全度
- [checklists/migration-pr-checklist.md](checklists/migration-pr-checklist.md)：提交前自检
- [checklists/acceptance-checklist.md](checklists/acceptance-checklist.md)：验收签字前自检

## 10. 风险与依赖

见 [risks/known-risks-dm8.md](risks/known-risks-dm8.md)。其中三条属于"上游依赖"，不由本工程控制：

- **R-101 驱动介质获取**：DM 驱动不在 Maven Central，必须从安装介质或私服获取。
- **R-102 实例级参数不可改**：`CASE_SENSITIVE` 等已定，改造只能在既定参数下进行。
- **R-103 主备只读**：备库拒绝 DDL（`试图在STANDBY模式下，修改用户库`），所有 DDL 只能在主库执行。

## 11. 本方案的证据基础

本方案的结论来自一个真实工程（Spring Boot 2.3.x + MyBatis-Plus + Hibernate 5.4.18，12 个可部署制品，20 张业务表 + 2 视图）在 DM8 8.1.4.80 实例上的完整改造。可直接复用的量化基线：

| 指标 | 实测值 |
|---|---|
| 建表脚本语句数 | 49（20 DROP TABLE + 2 DROP VIEW + 20 CREATE TABLE + 2 CREATE OR REPLACE VIEW + 3 INSERT + 2 SET IDENTITY_INSERT） |
| 索引脚本语句数 | 89（76 CREATE INDEX + 2 CREATE UNIQUE INDEX + 10 GATHER_TABLE_STATS + 1 结束 SELECT） |
| 索引对象数 | 78 个唯一索引名，覆盖 **12 张表**（`work_order` 23 个、`cc` 8、`notice` 8、`grade` 6、`notice_read` 6、`opr_record` 5、`unit` 5、`user_unit_mapping` 4、`work_time` 4、`unit_group_relation` 3、`user` 3、`work_order_type` 3） |
| 表 / 视图 | 20 / 2 |
| 实例 | DM DBMS 8.1.4.80，`CASE_SENSITIVE=1`，`COMPATIBLE_MODE=0`，`PAGE_SIZE=32768` |
| 驱动 | `DmJdbcDriver18` 8.1.3.100（服务端 8.1.4.80，客户端低于服务端可正常工作） |
| Hibernate 方言 | `org.hibernate.dialect.DmDialect`，来自 `DmDialect-for-hibernate5.3-8.1.1.49.jar` |
| MyBatis-Plus 分页 SQL | `SELECT * FROM (SELECT TMP.*, ROWNUM ROW_ID FROM (...) TMP WHERE ROWNUM <= ?) WHERE ROW_ID > ?` |

**引用这些数字时注意**：索引"78 个"是**对象数**，"89 条"是**语句数**。两者不等，因为一个语句建一个索引但索引脚本还含 10 条统计信息语句和 1 条结束 SELECT。历史上这两个数被混用导致争议，本方案统一按"语句数 + 对象数"双写。
