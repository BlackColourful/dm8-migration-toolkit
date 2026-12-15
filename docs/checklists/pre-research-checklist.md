---
updated: 2026-12-03
用途: Stage 0 开工前材料齐全度自检
门禁: 全项通过才允许进入 Stage 1
---

# 前置调研清单

在开工前逐项确认。任何一项为「否」或「未知」，先补齐，不要带病推进。

## 一、目标实例（硬门禁）

- [ ] `SF_GET_CASE_SENSITIVE_FLAG()` 已取得实际值（不是"应该是 1"）
- [ ] `PAGE_SIZE` 已取得
- [ ] `UNICODE_FLAG` 已取得
- [ ] `LENGTH_IN_CHAR` 已取得
- [ ] `BLANK_PAD_MODE` 已取得
- [ ] `COMPATIBLE_MODE` 已取得（仅记录，不作为省改写的依据）
- [ ] DBMS 版本已取得（`V$INSTANCE`）
- [ ] 主备角色已确认，且确认连的是主库（`V$DATABASE` 的 `STATUS$`/`MODE$`）
- [ ] schema 名已确认（`SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())`），**大小写已照抄，没有"统一转大写"**
- [ ] 账号已有 `RESOURCE` / `CREATE TABLE` / `CREATE INDEX` / `CREATE VIEW` / `CREATE SEQUENCE`
- [ ] 表空间已确定（复用 `MAIN` 还是新建）
- [ ] 数据文件目录已确定且可写

**判定**：`CASE_SENSITIVE` 与 `LENGTH_IN_CHAR` 两项未知 → **不许开工**。前者决定引号策略，后者决定所有字符串列长度。

## 二、驱动（硬门禁）

- [ ] DM JDBC jar 已拿到实体文件（安装介质 `drivers/jdbc/` 或私服）
- [ ] `jar tf` 确认内含 `dm/jdbc/driver/DmDriver.class`
- [ ] jar 文件名与 artifact 名已记录（`DmJdbcDriver18` / `Dm8JdbcDriver18`）
- [ ] 版本号已记录，且与服务端版本的兼容性已实测或已列入 R-901 待验证
- [ ] `mvn install:install-file` 已执行，或私服坐标可用
- [ ] 用该驱动能成功连上目标实例（做过一次 `SELECT 1 FROM DUAL`）

> 驱动不在 Maven Central（R-101）。此步不完成，Stage 2 必然停摆。

## 三、持久层盘点

- [ ] ORM 框架与版本已记录（MyBatis / MyBatis-Plus / Hibernate / JPA / JdbcTemplate）
- [ ] Mapper 总数已统计（XML / 注解 / BaseMapper 派生，分别计数）
- [ ] 是否使用 MyBatis-Plus 分页插件已确认
- [ ] 分页 `DbType` 的配置来源已定位（配置项 / 自研 Config 硬编码 / 自动探测）
- [ ] 是否有手写分页 SQL 已确认
- [ ] 是否有存储过程 / 函数 / 触发器 / EVENT 已确认
- [ ] 是否有原生 JDBC / `JdbcTemplate` SQL 已确认
- [ ] 是否有自研 `DbType` 枚举或方言探测逻辑已确认
- [ ] 是否有多个可部署制品（需逐个核对打包产物）
- [ ] 是否有内部 BOM 传递引入 MySQL 驱动已确认

## 四、SQL 资产清点

- [ ] 建表脚本路径 / 语句数
- [ ] 索引脚本路径 / **语句数 + 对象数（分别记）**
- [ ] 视图脚本路径 / 是否 `CREATE OR REPLACE`
- [ ] 种子数据脚本 / 是否涉及 `IDENTITY` 列显式赋值
- [ ] Flyway / Liquibase 目录（是否需要分方言目录）
- [ ] `spring.sql.init` / `schema.sql` 是否应用启动时自动执行
- [ ] 建表脚本是否以 `DROP TABLE IF EXISTS` 开头（若是，已写明"只能打在空 schema 上"）

## 五、配置面

- [ ] 数据源配置文件路径（`application*.yml` / `bootstrap*.yml`）
- [ ] 是否存在多份 `bootstrap.yml`（每模块一份的情况）
- [ ] 是否使用 Nacos 等配置中心，且其中是否有 `spring.datasource.*`
- [ ] 是否有环境变量 / 启动参数覆盖
- [ ] 连接池类型与版本
- [ ] 是否已识别 `${...}` 占位符的默认值与注入方式

## 六、测试现状（四问）

- [ ] 现有集成测试是否打真实库？
- [ ] 是否用 `@MockBean` 替数据源 / Testcontainers / H2？
- [ ] 是否在测试里建库建表？
- [ ] 核心业务闭环覆盖情况（增删改查 / 分页 / 统计 / 模糊 / 导出）

## 七、扫描与产出

- [ ] `scripts/dm8_scan.py` 已跑，输出 `project-docs/facts/*-dm8-scan.md` 与 `.json`
- [ ] 风险矩阵骨架已生成（`../templates/risk-matrix-template.md`）
- [ ] 实例基线已填（`../templates/dm8-instance-baseline-template.md`）
- [ ] 工程基线已填（`../templates/baseline-template.md`，落 `project-docs/facts/YYYY-MM-DD-baseline.md`）
- [ ] 测试缺口已填（`../templates/test-gap-template.md`）
- [ ] 引号策略已预决策并写明理由

## 八、不可带入下一阶段的缺口

以下任一项存在 → **停下补齐**，不得进入 Stage 1：

- [ ] 无（若有，列出）：

| 缺口 | 影响 | 补齐计划 | 责任方 |
|---|---|---|---|
| | | | |

**特别是**：Mapper 引用的表或列在目标 DDL 中不存在。这类缺口会让 Stage 3/4 的所有验证失去基准。

## 签字

| 角色 | 姓名 | 日期 | 结论 |
|---|---|---|---|
| 调研人 | | | 通过 / 不通过 |
| 方案负责人 | | | 通过 / 不通过 |
