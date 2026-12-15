---
updated: 2026-12-03
用途: 迁移改动提交（PR）前自检
门禁: 全项通过才允许提交
---

# 迁移 PR 自检清单

## 一、提交范围卫生

- [ ] `git diff` 逐文件看过，改动都在"方言适配"范围内
- [ ] 没有夹带历史缺陷修复（实体/DDL 漂移、死代码删除等）— 见 R-122
- [ ] 没有夹带格式化、import 重排、无关重构
- [ ] 若确有历史缺陷修复，已拆成独立 commit 并说明
- [ ] 没有提交密码、密钥、真实连接串
- [ ] 没有提交本地路径、IDE 配置、`.idea/`、`*.iml`
- [ ] 新增/修改的 DDL 脚本变更已包含在本 PR

## 二、配置层（扫描器 K 类）

- [ ] 数据源驱动类为 `dm.jdbc.driver.DmDriver`
- [ ] 驱动依赖已加入（`system` scope 或私服坐标）
- [ ] MySQL 驱动已从**所有**相关模块排除（含内部 BOM 传递路径）
- [ ] 已 grep 确认无残留 `com.mysql` / `mysql-connector` 坐标（除测试用 MySQL 基线 profile）
- [ ] JDBC URL 为 `jdbc:dm://host:5236/SCHEMA`，末段 schema 大小写与实例一致
- [ ] URL 中已删除 `serverTimezone` / `useSSL` / `allowPublicKeyRetrieval` / `useUnicode` / `characterEncoding`

> **两类 URL 参数，处置相反，别混成一类：**
>
> | 类别 | 例子 | 处置 |
> |---|---|---|
> | MySQL 驱动专有 | `serverTimezone`、`useSSL`、`allowPublicKeyRetrieval`、`useUnicode`、`characterEncoding` | **必须删**。DM 驱动不认，轻则忽略、重则连接报错 |
> | DM 驱动接受但零效果 | `?compatibleMode=mysql` | **可留可删**。实测字节一致（dm8-018）。留着无害，但**不得**在文档里写成"兼容性保障" |
>
> 有些安装说明写"URL 照抄原样"，指的是**连接串结构**（host/port/schema）别改，
> 不是指 MySQL 那串参数要留着。见 `Install/Install.md` 的部署说明与
> `docs/sop/stage-2-config-switch.md` §2.2.1。
- [ ] 已删除 `SET NAMES utf8mb4`
- [ ] 连接池参数与 MySQL 时期对齐（或已说明变更理由）
- [ ] Hibernate 方言为 `org.hibernate.dialect.DmDialect`
- [ ] 方言配置写在**确实被加载**的配置文件里（见 R-108）
- [ ] MyBatis-Plus `DbType` 已设 `DM`（含自研 Config 中的硬编码分支）
- [ ] 环境相关值已外置（`DATABASE_URL` 等）

## 三、Schema 层（DDL 残留，扫描器 A 类为主）

- [ ] 建表脚本使用**裸名**，无双引号包裹普通列名
- [ ] 需加引号的保留字清单已定，且 DDL / XML / `@TableField` **三处一致**
- [ ] 自增列用 `IDENTITY(1,1)`，`PRIMARY KEY` 独立子句
- [ ] `ENGINE` / `DEFAULT CHARSET` / `COLLATE` 已删除
- [ ] `UNSIGNED` 已删除，必要时升类型
- [ ] `LONGTEXT`→`CLOB`、`DOUBLE(M,D)`→`DECIMAL(M,D)` 已映射
- [ ] `ON UPDATE CURRENT_TIMESTAMP` 已处理（三选一，未混用）
- [ ] 行内 `COMMENT` 已拆为 `COMMENT ON`
- [ ] 索引脚本无 `WHERE`（部分索引）、无 `col(10)` 前缀索引、无 `IF NOT EXISTS`
- [ ] 统计信息用 `DBMS_STATS.GATHER_TABLE_STATS`，schema 参数不是 `NULL`/`USER`
- [ ] 种子数据若显式插 `IDENTITY` 列，`SET IDENTITY_INSERT ON/OFF` + 显式列名齐备
- [ ] 脚本使用前提（"仅空 schema"）已写在脚本头注释

## 四、SQL 层（扫描器 A/B/C/D 类）

- [ ] `DATE_FORMAT` → `TO_CHAR`，格式符逐个核对（`%i`→`MI`，`%H`→`HH24`）
- [ ] `STR_TO_DATE` → `TO_DATE`
- [ ] `IFNULL` → `NVL`/`COALESCE`
- [ ] `IF(...)` → `CASE WHEN`
- [ ] `FIND_IN_SET` → `INSTR` 且**逗号两端包边**
- [ ] `LOCATE(a,b)` → `INSTR(b,a)`，参数顺序已核对
- [ ] `SUBSTRING_INDEX` 已处理无分隔符边界
- [ ] `GROUP_CONCAT` → `WM_CONCAT` / `LISTAGG`（需要顺序时用 `LISTAGG` + `WITHIN GROUP`）
- [ ] 双引号字符串字面量已改单引号
- [ ] `GROUP BY` 无别名引用
- [ ] `GROUP BY` 无列序号
- [ ] 非聚合列全部进 `GROUP BY`（或用 `MAX()` 且语义正确）
- [ ] `SELECT t.* ... GROUP BY t.id` 已改 `DISTINCT` 或 `EXISTS`
- [ ] `DISTINCT` 场景下 `ORDER BY` 项都在投影里
- [ ] `col != ''` / `col = ''` 已改 `LENGTH`/`IS NULL`
- [ ] 布尔排序已改 `CASE WHEN`
- [ ] `ON DUPLICATE KEY UPDATE` / `REPLACE INTO` 已改 `MERGE INTO`
- [ ] 带 `LIMIT` 的 `UPDATE`/`DELETE` 已改子查询限定
- [ ] `LAST_INSERT_ID()` 已改 `useGeneratedKeys`
- [ ] **没有**使用 `::TEXT` 等 PG 语法
- [ ] **没有**无谓改写 `LIMIT`（若改了，说明实测依据）

## 五、验证层（母方案 §5 的"先测后改"层，旧称 F 层）

对每个"改了"的项，确认是先测后改：

- [ ] `LIMIT` 各形态已在 DM8 实测（未改则注明"实测可用"）
- [ ] `REGEXP` / `RLIKE` 已实测
- [ ] 隐式转换场景已实测
- [ ] `NOW()` / `CURRENT_TIMESTAMP` 已实测
- [ ] 每处改写的依据已记入风险矩阵证据列

## 六、测试

- [ ] 新增/修改的集成测试打真实 DM8
- [ ] 无 `@MockBean` 替数据源、无 Testcontainers、无 H2
- [ ] 测试内**无 DDL**（`CREATE TABLE` / `ALTER TABLE` / `DROP TABLE` / `CREATE TEMPORARY TABLE` / `CREATE SCHEMA` / `CREATE DATABASE`）
- [ ] 测试数据用标记行模式，`@AfterEach` 能清理干净
- [ ] 测试内无 `@ActiveProfiles`（profile 由 Maven + surefire 注入）
- [ ] 本地跑过 `mvn -Pintegration-dm8 test`，绿
- [ ] 跑过 `mvn -Pintegration-mysql-baseline test`，绿
- [ ] 若两轮用例数不同，已逐条解释

## 七、打包

- [ ] 每个可部署制品单独核对肥 jar
- [ ] `BOOT-INF/lib/` 内 MySQL 驱动数量 = 0
- [ ] `BOOT-INF/lib/` 内 DM 驱动数量 = 1
- [ ] `BOOT-INF/lib/` 内 DM 方言 jar 数量 = 1
- [ ] 无 aarch64 不兼容的原生库（若目标为 ARM）

## 八、文档

- [ ] 风险矩阵已更新（新增项已记录，关闭项有证据）
- [ ] 踩坑已按四要素记录
- [ ] 建库脚本使用前提已文档化
- [ ] 若推翻了预案结论，已在报告中留痕

## 九、最后三问

1. **这些改动里，有没有哪条是我"觉得应该改"但没在 DM8 上跑过的？** → 有则先跑
2. **如果这个 PR 上线后应用全崩，最可能的原因是哪个改动？** → 定位到具体文件，再复核一次
3. **有没有哪个改动是我为了让测试过而做的，不是业务需要的？** → 有则撤销

## 签字

| 项 | 结论 |
|---|---|
| 自检人 | |
| 日期 | |
| 遗留项（若有） | |
