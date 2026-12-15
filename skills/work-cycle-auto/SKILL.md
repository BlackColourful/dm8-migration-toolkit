---
name: work-cycle-auto
description: MySQL → 达梦 DM8 改造的全流程自治编排。覆盖 Preflight → 基线 → 测试兜底 → 配置切换 → Schema 迁移 → 方言适配 → 回归交付 → Closeout，每个 Stage 有 STAGE GATE，未通过不得推进。仅由用户显式触发，不自动运行。
argument-hint: <工程名> [profile] [一句话范围]，例如 example-app standard "工单系统库迁移"
---

# `/work-cycle-auto` DM8 改造自治闭环

> 执行本命令表示用户已显式授权长流程作业。**但 git commit / tag / push 仍需单独授权**——每个涉及提交的 Stage 出口都要停下来问。

## 目标

`Preflight → 基线 → 测试兜底 → 配置切换 → Schema 迁移 → 方言适配 → 回归交付 → Closeout`，全过程由下面三个不可妥协的不变量约束：

1. **实测优先**：任何"DM8 不支持/支持"的结论必须有实测记录，否则标 `待实测` 并停止
2. **先测后改**：先跑再改，不允许凭 PG 经验批量改
3. **门禁不放行**：STAGE GATE 未通过时，不得进入下一 Stage，不得用"先往下做回头补"绕过

## 核心变量

Preflight 解析后写入 `OPS_LOG`，后续只引用变量：

| 变量 | 含义 | 示例 |
|---|---|---|
| `PROJECT_NAME` | 工程名 | `example-app` |
| `PROJECT_PATH` | 工程绝对路径 | `C:/path/to/your-project` |
| `MIGRATION_PROFILE` | 策略 | `standard` / `minimal` / `test-heavy` |
| `TITLE` | 中文范围标题 | `工单系统库迁移` |
| `TOOLKIT_PATH` | 本工具包路径 | `<user>/.zcode/skills/dm8-migration-toolkit` |
| `ORM_TYPE` | 持久层 | `mybatis-plus` / `jpa` / `jdbctemplate` / `mixed` |
| `CONNECTION_POOL` | 连接池 | `druid` / `hikari` |
| `PAGINATION_PLUGIN` | 分页 | `mybatis-plus` / `pagehelper` / `none` |
| `HAS_FLYWAY` | Flyway | `true` / `false` |
| `HAS_STORED_PROCEDURES` | 存储过程/触发器 | `true` / `false` |
| `ARTIFACT_COUNT` | 可部署制品数 | `12` |
| `BRANCH_NAME` | 改造分支 | `feature/db-migration-dm8` |
| `DM_VERSION` | 目标 DBMS 版本 | `8.1.4.80` |
| `DM_CASE_SENSITIVE` | 实例大小写 | `1` |
| `DM_LENGTH_IN_CHAR` | 字符长度语义 | `0` |
| `DM_CHARSET` | `UNICODE_FLAG` | `0` |
| `JDBC_DRIVER` | 驱动 artifact | `DmJdbcDriver18` |
| `JDBC_DRIVER_VER` | 驱动版本 | `8.1.3.100` |
| `OPS_LOG` | 决策日志 | `project-docs/ops-log/migration-<name>-<日期>.md` |
| `BASELINE_PATH` | 实例基线 | `project-docs/facts/<日期>-dm8-instance.md` |
| `RISK_MATRIX_PATH` | 风险矩阵 | `project-docs/facts/<日期>-risk-matrix.md` |
| `TEST_GAP_PATH` | 测试缺口 | `project-docs/facts/<日期>-test-gap.md` |

`DM_CASE_SENSITIVE` / `DM_LENGTH_IN_CHAR` **未知 → STOP**，不许用默认值假设。

---

## Stage 0 · Preflight 与工程解析

### 0.1 解析参数

`$ARGUMENTS` 第一个 token → `PROJECT_NAME`；第二个若命中 profile 集合 → `MIGRATION_PROFILE`；其余 → `TITLE`。无法高置信补齐则 STOP。

Profile：

| Profile | 适用 |
|---|---|
| `standard` | 有自定义 SQL 的常规 Spring Boot 工程 |
| `minimal` | 纯框架 CRUD，无 Mapper XML、无 `@Query` |
| `test-heavy` | 测试覆盖极低（Mapper > 50 且覆盖 < 10%），Stage 1 工期主导 |

### 0.2 扫描工程

| 项 | 方法 |
|---|---|
| ORM | `pom.xml` 找 `mybatis-plus` / `spring-boot-starter-data-jpa` / `spring-jdbc` |
| 连接池 | `spring.datasource.type` 或 druid/hikari 关键字 |
| 分页 | `pagehelper` / `mybatis-plus` 分页依赖；**是否硬编码 `DbType`** |
| Flyway | `flyway-core` + `db/migration/` |
| 存储过程 | Mapper XML 中 `CALL` / `EXECUTE`；`CREATE PROCEDURE\|TRIGGER` |
| **制品数** | 数清可部署模块数（后续逐个核对肥 jar 驱动） |
| **bootstrap.yml 份数** | 多份时逐份检查是否含 jpa 块（R-108） |

### 0.3 Preflight 硬门禁

- [ ] `git status` 干净（脏则列出并 STOP，除非用户明确允许）
- [ ] 当前分支是预期改造分支（不是 master）
- [ ] **目标 DM8 实例可达，且 `STATUS$=PRIMARY`**
- [ ] `CASE_SENSITIVE` / `LENGTH_IN_CHAR` / `PAGE_SIZE` / `UNICODE_FLAG` / `COMPATIBLE_MODE` 已取得实际值
- [ ] schema 名已照抄（大小写不"统一转大写"）
- [ ] 账号有 `RESOURCE` / `CREATE TABLE` / `CREATE INDEX` / `CREATE VIEW`
- [ ] DM JDBC 驱动 jar 在本地或私服可用，`jar tf` 确认含 `dm/jdbc/driver/DmDriver.class`
- [ ] MySQL 基线实例可达（Stage 1 与 Stage 5 对照需要）

任一项否 → STOP。

### 0.4 强制 fact 注入

在 `OPS_LOG` 写"必读清单"：

1. `docs/risks/known-risks-dm8.md` 中与 `ORM_TYPE` / `CONNECTION_POOL` / `ARTIFACT_COUNT` 相关的 R-1xx 条目
2. `fix-issue/` 下与本次特征匹配的条目
3. `docs/references/dm8-instance-parameters.md` 的"三条判定"

每个文件必须**实际 Read 一次**，在 `OPS_LOG` 写"已读 + 一句话 takeaway"。未完成不得进 Stage 1。

### 0.5 变量确认

向用户展示全部变量，等确认后继续。

**STAGE GATE 0**：0.3 全过 + 0.4 已读记录齐 + 变量已确认。

---

## Stage 1 · 立项基线（对应 SOP Stage 0）

调用：`db-migration-baseline` → `db-migration-sql-scan` → `db-migration-test-gap`

### 1.1 产出三件套

- `BASELINE_PATH`（模板 `docs/templates/dm8-instance-baseline-template.md`）
- 持久层盘点
- `TEST_GAP_PATH`（模板 `docs/templates/test-gap-template.md`）

### 1.2 生成风险矩阵

按 `docs/templates/risk-matrix-template.md`。要点：

- A/B/C/D/E/K 六类都要扫
- **C 类（LIMIT / 隐式转换 / NOW）标"待实测"，不标"必改"**
- 保留字按实测，不抄清单
- schema 缺口 → blocker

### 1.3 出口检查

- [ ] 实例基线无 `<待填>`（三项关键参数必须有真实值）
- [ ] 风险矩阵 C 类全部有"待实测"标记（不是"必改"，也不是"已通过"）
- [ ] schema 缺口已列 blocker
- [ ] 测试缺口含"语义绑定"清单一节
- [ ] `dm8_scan.py` 已跑

**STAGE GATE 1**：以上全过。**此阶段不改任何代码、不跑 DDL。**

---

## Stage 2 · 测试兜底（SOP Stage 1）

调用：`db-migration-test-plan` → `db-migration-test-execute`

### 2.1 确定关键路径

按风险矩阵 A/B 类 + 空串类 + 对外接口直达 + 统计聚合，取"高"优先级。

### 2.2 补测

严格执行 `db-migration-test-execute` 的硬约束：

- 真库、无 `@MockBean` 替数据源、无 Testcontainers、无 H2
- **无 DDL**（含 `@Sql`、helper、fixture、影子表）
- 数据用标记行模式（`__IT__`），`@AfterEach` 清理
- 无 `@ActiveProfiles`，Maven profile + surefire 注入
- 断言按 §4.3 双轨可复用写法

### 2.3 跑绿 MySQL 基线

```bash
mvn -P integration-mysql-baseline clean test
```

全绿才继续。

### 2.4 快照

记录：测试类数 / 方法数 / 耗时 / 覆盖清单 → `project-docs/reports/<日期>-test-baseline-mysql.md`

### 2.5 出口检查

- [ ] MySQL 全绿
- [ ] 测试内无 DDL（已 grep）
- [ ] 两轮可复现（连跑两次不冲突）
- [ ] 关键路径清单逐条有对应用例

**STAGE GATE 2**：全过 → 建议打 tag `stage-1-baseline-mysql-green`（**需授权**）。

---

## Stage 3 · 配置切换（SOP Stage 2）

调用：`docs/sop/stage-2-config-switch.md`

### 3.1 驱动

```bash
mvn install:install-file -Dfile=DmJdbcDriver18.jar \
  -DgroupId=com.dameng -DartifactId=DmJdbcDriver18 -Dversion=8.1.3.100 -Dpackaging=jar
```

同时**排除传递进来的 MySQL 驱动**（内部 BOM 常见路径：`media_base_web_jpa` → `mysql:mysql-connector-java:5.1.38`）。

### 3.2 配置

- 驱动类 `dm.jdbc.driver.DmDriver`
- URL `jdbc:dm://host:5236/SCHEMA`（末段是**大小写敏感的 schema 名**）
- 删除 `serverTimezone` / `useSSL` / `allowPublicKeyRetrieval` / `useUnicode` / `characterEncoding` / `SET NAMES utf8mb4`
- `?compatibleMode=mysql` 可留但**零效果**，不要写成"兼容性保障"
- Hibernate 方言 `org.hibernate.dialect.DmDialect`
- MyBatis-Plus `DbType.DM`（**含自研 Config 里的硬编码分支**）
- 环境值外置（`${DATABASE_URL}`）

### 3.3 方言"真生效"验证（**本 Stage 的核心**）

三种死配置（R-108）：

| 现象 | 根因 |
|---|---|
| 方言写了但启动日志无 `HHH000400` | `bootstrap.yml` 未被加载 |
| 某模块方言不生效 | 该模块自己的 `bootstrap.yml` 缺 jpa 块 |
| 全部模块都不生效 | 内部 JPA 自动配置 + Hibernate 5.4.18 无 DM 方言 |

验证证据（缺一不可）：

```bash
# 1. 方言生效
grep 'HHH000400: Using dialect' <启动日志>
# 期望：Using dialect: org.hibernate.dialect.DmDialect

# 2. 分页方言生效（抓一条实际 SQL）
# 期望：SELECT * FROM ( SELECT TMP.*, ROWNUM ROW_ID FROM ( ... ) TMP WHERE ROWNUM <= ? ) WHERE ROW_ID > ?

# 3. 每个制品驱动
for f in $(find . -name '*SERVICE*.jar' -o -name '*Web*.jar'); do
  echo "== $f"; unzip -l "$f" | grep -cE 'BOOT-INF/lib/mysql-connector'
done
# 期望：每个都是 0
```

### 3.4 出口检查

- [ ] 每个制品肥 jar：MySQL 驱动 0 / DM 驱动 1 / 方言 jar 1
- [ ] 启动日志见 `DmDialect`
- [ ] 分页 SQL 为 ROWNUM 形态
- [ ] 无残留 `com.mysql` 坐标（测试 profile 除外）
- [ ] 配置中心无残留 MySQL 指向

**STAGE GATE 3**：全过。**此时 Schema 还没迁，应用可能起不来——这是预期的，不要以为失败。**

---

## Stage 4 · Schema 迁移（SOP Stage 3）

调用：`db-migration-schema-convert`

### 4.1 转换 DDL

按 `docs/references/mysql-to-dm8-type-mapping.md`。

**DM8 专属红线：**

- 不用 `GENERATED BY DEFAULT AS IDENTITY` → 用 `IDENTITY(1,1)`
- 不用 `CREATE TABLE IF NOT EXISTS` → 脚本头声明"仅空 schema"
- 不默认加双引号 → 裸名，实测报错才加
- `GRANT` 逐条，不混合
- 统计信息用 `DBMS_STATS.GATHER_TABLE_STATS(SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()), '<表>', NULL, 1, FALSE, 'FOR ALL COLUMNS SIZE 1')`，**schema 参数不能 `NULL`/`USER`**
- 索引无 `WHERE`、无 `col(10)` 前缀

### 4.2 落库

```bash
disql SYSDBA/<pwd>@<host>:5236 -e "START Install/db/init_dm.sql"
disql SYSDBA/<pwd>@<host>:5236 -e "START Install/db/dameng_indexes.sql"
```

### 4.3 四项核对（**脚本跑完不算完**，R-124）

```sql
SELECT COUNT(*) FROM ALL_TABLES       WHERE OWNER='APP_SCHEMA';
SELECT COUNT(*) FROM ALL_VIEWS        WHERE OWNER='APP_SCHEMA';
SELECT COUNT(*) FROM ALL_INDEXES      WHERE OWNER='APP_SCHEMA';
SELECT COUNT(*) FROM ALL_TAB_COLUMNS  WHERE OWNER='APP_SCHEMA';
SELECT COUNT(*) FROM ALL_TABLES WHERE OWNER='APP_SCHEMA' AND LAST_ANALYZED IS NULL;  -- 期望 0
```

### 4.4 裸名探测（抓 `[-2111]`）

```sql
-- 每张表都要过
SELECT <各列> FROM <表> WHERE ROWNUM <= 1;
```

报错的列 → 加引号 → **同步 Mapper XML / `@TableField` / 实体三处**。

### 4.5 双计数

`CREATE INDEX` + `CREATE UNIQUE INDEX` 的**语句数**与实际**对象数**分别记录（本工程 89 / 78）。两个数都要进报告。

### 4.6 出口检查

- [ ] 表/视图/索引/列四项与 DDL 声明一致
- [ ] `LAST_ANALYZED` 无 NULL
- [ ] 每表裸名探测通过
- [ ] 小写列名残留为 0（或已确认为有意加引号）
- [ ] 语句数/对象数双计数已记
- [ ] 脚本头已写明执行前提

**STAGE GATE 4**：全过。

---

## Stage 5 · 方言适配（SOP Stage 4）

调用：`db-migration-dialect-rewrite`（按类别）

### 5.1 先测后改（不可跳过）

对风险矩阵每个 C 类条目，先跑最小复现 SQL：

```sql
SELECT * FROM work_order ORDER BY id LIMIT 10, 20;              -- 期望通过
SELECT COUNT(*) FROM work_order WHERE title != '';               -- 期望 0 行（语义差异）
SELECT TO_CHAR(cr_time,'YYYY-MM') m, COUNT(*) FROM work_order GROUP BY m;  -- 期望 [-2111]
-- 列名用工程实际列（work_order.cr_time）；换工程请照抄该工程 DDL，别沿用这张表的列
```

结论三类：`实测可用` / `实测报错` / `待实测`。**`待实测` 不许改代码。**

### 5.2 按 Stage 4 五组处理（实测通过 / 函数 / 语法与风险模式 / 保留字与引号 / 架构）

| 组 | 内容 | 动作 |
|---|---|---|
| A | `LIMIT` 全形态、`CURRENT_TIMESTAMP`、`CONCAT`、窗口函数、隐式转换 | **不改**，补测试 |
| B | 函数差异（`DATE_FORMAT`/`GROUP_CONCAT`/`FIND_IN_SET`/`LOCATE`…） | 改写 |
| C | 语法（反引号、`AUTO_INCREMENT`、`MERGE`、`GROUP BY` 严格化、空串、双引号字面量） | 改写 |
| D | 保留字与引号一致 | 三处同步 |
| E | 存储过程/触发器/EVENT/全文检索 | 方案决策 |

### 5.3 反引号三步（禁止一刀切替换成双引号）

1. 只删反引号，保留大小写
2. 编译 + 跑测试，收集所有 `[-2111]`
3. 只对报错列/表加双引号，**引号内大小写照抄 DDL**（本工程表名 `user` → `"user"`，小写），三处同步

### 5.4 每类改完立刻验证

```bash
mvn -P integration-dm8 test -Dtest=<相关测试类>
mvn -P integration-mysql-baseline test -Dtest=<同一批>   # 确认没改坏 MySQL
```

**两条都要绿。** 只绿 DM8 说明改出了 MySQL 不兼容的写法。

### 5.5 出口检查

- [ ] 实测通过组每条有实测记录
- [ ] 函数组 / 语法与风险模式组 / 类型与保留字组每条有 diff + 对应测试
- [ ] 无 `::`、无 `IF NOT EXISTS`、无反引号残留
- [ ] 无 `LIMIT` 被无谓改写（若改了，有实测依据）
- [ ] 加引号列三处一致
- [ ] 无 `col != ''` 残留
- [ ] `GROUP BY` 无别名/序号/`t.*`

**STAGE GATE 5**：全过。

---

## Stage 5A · 执行歧义自愈

仅当遇到**歧义**时启动（不是遇到报错就启动）：

| 情形 | 处理 |
|---|---|
| 报错信息不足以定位 | 查 `docs/references/dm8-error-codes.md`；仍不明确 → 派 analyst |
| 两种写法都"能过"但结果不同 | **不许猜**，STOP 问用户 |
| 需要判断业务语义是否正确 | 派 analyst 读代码 + 测试 |
| 涉及数据正确性 / 金额 / 统计口径 | **硬 STOP**，必须人工确认 |

派 analyst 时给它：错误码原文、SQL 片段、表结构、相关测试。要求给"最可能根因 + 验证方法"，不给"建议改 XXX"。

---

## Stage 6 · 回归与交付（SOP Stage 5）

调用：`db-migration-verify`

### 6.1 双轨回归

```bash
mvn -P integration-mysql-baseline clean test
mvn -P integration-dm8 clean test
```

两条都全绿。差异逐条解释（用例数不同 → R-121）。

### 6.2 启动冒烟 + 功能回归八项

- `DmDialect` 日志、ROWNUM 分页 SQL、无 ERROR
- 新增/详情/分页/分页无重叠/模糊/统计/导出/事务

### 6.3 方言遗漏自检

调用 `db-migration-self-check`。**🔴 残留与"待实测"必须清零**才能签字。

### 6.4 验收报告

模板 `docs/templates/migration-report-template.md` → `project-docs/reports/<日期>-dm8-migration-report.md`。

**§5.6「与预案的差异」不可省。** §8 回滚必须回答"DM8 增量数据怎么办"。

### 6.5 回灌

按四要素判断落点（`docs/risks/` / `docs/sop/` / 工程 `decisions/` / `fix-issue/`）。只建议。

### 6.6 出口检查

- [ ] 双轨全绿
- [ ] 用例数差异逐条解释
- [ ] 自检报告 🔴=0、待实测=0
- [ ] 报告全节填满（含 §5.6）
- [ ] 回滚含增量数据处理

**STAGE GATE 6**：全过 → 验收签字（`docs/checklists/acceptance-checklist.md`）。

---

## Stage 7 · Closeout

### 7.1 交付物

| 项 | 位置 |
|---|---|
| 建库脚本 | `Install/db/init_dm.sql` |
| 索引脚本 | `Install/db/dameng_indexes.sql` |
| 验收报告 | `project-docs/reports/<日期>-dm8-migration-report.md` |
| 风险矩阵（闭环） | `project-docs/facts/<日期>-risk-matrix.md` |
| 决策记录 | `project-docs/decisions/` |
| 实例参数快照 | `project-docs/facts/<日期>-dm8-instance.md` |
| 配置变更清单 | 报告 §6 |
| 踩坑记录 | 工程 + 工具包 `fix-issue/` |

### 7.2 提交与 tag（**必须明确授权**）

按 `docs/checklists/migration-pr-checklist.md` 逐项自检后，向用户请示：

```
拟执行：
  git add <files>
  git commit -m "fix(TASK-XXXXX): MySQL → DM8 方言适配"
  git tag stage-5-dm8-migration-done-v<版本>
是否授权？（commit / tag / push 可分别授权）
```

**没有得到明确"是"，什么都不做。** 不要因为"流程走完了"就自动提交。

### 7.3 Closeout 后

- 更新 `OPS_LOG` 收尾记录
- 建议下一个工程从 Stage 0 重来（经验已回灌工具包）

---

## 非负义务

本编排过程中，以下行为在任何 Stage 都禁止：

1. 用 PG/瀚高结论替代 DM8 实测
2. 把"配置写了"当成"配置生效"
3. 把"脚本跑完没报错"当成"库可用"
4. 用临时表 / 影子表 / `@MockBean` 让测试通过
5. 改业务代码让测试绿
6. 未授权 commit / tag / push
7. 在 STANDBY 上跑 DDL
8. 把 `LIMIT` 当高风险改写
9. 给反引号列批量加双引号
10. 报告里省掉「与预案的差异」
