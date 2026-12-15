---
name: db-migration-baseline
description: MySQL → 达梦 DM8 改造的 Stage 0 基线调研子技能。采集目标实例参数（含不可变项）、盘点持久层、清点 SQL 资产、评估测试现状，产出前置调研三件套骨架。任何 DM8 改造工程开工前第一步调用。
---

# db-migration-baseline

## 触发场景

- 接到"把 X 工程从 MySQL 改造到 DM8"任务，进入第一天的摸底
- 已有 DM8 分支但怀疑摸底不实（参数是猜的、schema 缺口未记录）
- 多工程批次改造，准备选 Pilot

## 前置条件

- 当前工作目录是目标工程根目录
- 能访问目标 DM8 实例（或至少能拿到实例参数快照）
- 已读 `docs/2026-12-03-master-plan.md` 与 `docs/sop/stage-0-kickoff.md`

## 执行步骤

### 1. 采集目标实例参数（不可跳过）

按 `docs/references/dm8-instance-parameters.md` 执行以下查询，把**真实返回值**记进基线：

```sql
SELECT SF_GET_CASE_SENSITIVE_FLAG();
SELECT PARA_NAME, PARA_VALUE FROM V$DM_INI
 WHERE PARA_NAME IN ('PAGE_SIZE','UNICODE_FLAG','LENGTH_IN_CHAR',
                     'BLANK_PAD_MODE','COMPATIBLE_MODE','CHARSET');
SELECT * FROM V$INSTANCE;
SELECT STATUS$, MODE$ FROM V$DATABASE;
SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID());
SELECT * FROM DBA_SYS_PRIVS WHERE GRANTEE = '<用户>';
```

**三条判定**（写进基线文档的"结论行"）：

| 参数 | 取值 | 直接决定 |
|---|---|---|
| `CASE_SENSITIVE` | `1` | 引号策略：一律裸名，折叠大写 |
| `LENGTH_IN_CHAR` | `0` | 所有 `VARCHAR(n)` 按字节，中文列长需重算 |
| `STATUS$` | `PRIMARY` | 能否执行 DDL。`STANDBY` → 立即停止 |

拿不到 `CASE_SENSITIVE` 或 `LENGTH_IN_CHAR` → **不许开工**，不要按默认值假设。这两项建库后不可改，猜错只能重建实例。

### 2. 识别工程基本信息

- `pom.xml`：Spring Boot 版本、MyBatis / MyBatis-Plus / Hibernate 版本、连接池、驱动、Flyway/Liquibase
- 可部署制品数（多模块工程要数清，后续每个肥 jar 都要核对驱动）
- `application*.yml` / `bootstrap*.yml`：数据源、字符集、时区、池参数
- 是否存在多个 `bootstrap.yml`（每模块一份）以及它们是否都含 jpa 块

### 3. 识别持久层

| 统计项 | 命令 |
|---|---|
| Mapper 接口数 | `rg -l '@Mapper' --glob '*.java' \| wc -l` |
| Mapper XML 数 | `rg -l '<mapper' --glob '*.xml' \| wc -l` |
| 注解 SQL 数 | `rg -c '@Select\|@Insert\|@Update\|@Delete' --glob '*.java'` |
| 字符串 SQL | `rg -n '"(SELECT\|INSERT\|UPDATE\|DELETE) ' --glob '*.java'` |
| 分页插件与 DbType | `rg -n 'PaginationInnerInterceptor\|DbType\.' --glob '*.java'` |
| 自研 DbType 枚举 | `rg -n 'enum DbType\|resolveDbType' --glob '*.java'` |
| 存储过程调用 | `rg -n 'CallableStatement\|@Procedure\|\\{call' --glob '*.java'` |

### 4. 识别 Schema 来源

- 建表 / 索引 / 视图脚本路径与语句数（语句数与对象数**分别记**，见 `scripts/dm8_statement_count.py`）
- 是否有 `schema.sql` / `data.sql` / `spring.sql.init`
- 是否运行时自动建表（反对，需立项整改）
- **关键**：从 Mapper / 注解 / 字符串 SQL / 实体提取静态表列引用，与目标 DDL 比对
- 代码引用但 DDL 中不存在的表或列 → **立即记 blocker**，不得用临时表补齐

### 5. 测试现状四问

1. 集成测试是否打真实库？
2. 是否用 `@MockBean` 替数据源 / Testcontainers / H2？
3. 是否在测试里建库建表？扫描：`rg -n 'CREATE\s+(DATABASE|SCHEMA|TABLE|TEMPORARY\s+TABLE)|ALTER\s+TABLE|DROP\s+TABLE|CREATE\s+TABLE\s+\w+\s+LIKE' <test roots>`
4. 核心闭环（增删改查 / 分页 / 统计 / 模糊 / 导出）覆盖情况

任一项为"是"（第 1 项除外）→ 现有测试对迁移验证**无效**，Stage 1 需重建。

### 6. 产出三件套骨架

| 文档 | 模板 | 落地位置 |
|---|---|---|
| 实例基线 | `docs/templates/dm8-instance-baseline-template.md` | `project-docs/facts/YYYY-MM-DD-dm8-instance.md` |
| 工程基线（含持久层盘点 / SQL 仓统计 / 测试现状） | `docs/templates/baseline-template.md` | `project-docs/facts/YYYY-MM-DD-baseline.md` |
| 持久层盘点 | 见本文 §3 表格（或并入工程基线 §2） | `project-docs/facts/YYYY-MM-DD-persistence-inventory.md` |
| 测试缺口 | `docs/templates/test-gap-template.md` | `project-docs/facts/YYYY-MM-DD-test-gap.md` |

未知字段写 `<待填>`，**不要填默认值**。

### 7. 跑扫描

```bash
python -I <toolkit>/scripts/dm8_scan.py <工程目录> \
  --tracked-only \
  --baseline Install/db/init.sql \
  -o project-docs/facts
```

产出 `*-dm8-scan.md` 与 `.json`，并据此生成风险矩阵骨架（下一步由 `db-migration-sql-scan` 完成）。

## 输出

- `project-docs/facts/YYYY-MM-DD-dm8-instance.md`
- `project-docs/facts/YYYY-MM-DD-persistence-inventory.md`
- `project-docs/facts/YYYY-MM-DD-test-gap.md`
- `project-docs/facts/YYYY-MM-DD-dm8-scan.md` / `.json`
- 控制台摘要：三条判定结论 + blocker 清单

## 约束

- **不改任何代码**，只产出文档
- **参数不猜**：`CASE_SENSITIVE` / `LENGTH_IN_CHAR` / 主备角色三项无 `<待填>`
- **schema 缺口早暴露**：Stage 0 发现即记录，禁止拖到 Stage 4
- 事实未知留 `<待填>`，不臆测
- 所有产出中文，每份含 `updated:` 字段

## 与瀚高版的关键差异

对照 PG/瀚高版工具包时，以下结论**必须反过来**：

| 项 | 瀚高（PG） | DM8 |
|---|---|---|
| 裸标识符折叠 | 小写 | **大写** |
| 引号策略推荐 | 双引号小写 | **一律裸名** |
| 大小写敏感 | 建库可设 | **实例级不可变** |
| `LENGTH_IN_CHAR` | 无此概念 | **有，且影响所有 VARCHAR** |

## 后续

→ `db-migration-sql-scan` 产出风险矩阵
→ 人工 review 三件套
→ Stage 1 测试兜底
