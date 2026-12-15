---
name: db-migration-sql-scan
description: 扫描工程中所有 SQL 片段（Mapper XML、注解 SQL、字符串拼接 SQL、DDL 脚本），按 DM8 实测结论（而非 PG/瀚高的资料）标注命中项、类别与严重度，产出风险矩阵。注意：DM8 下 LIMIT、隐式转换、NOW() 属"先测后改"，不得默认标为必改。
---

# db-migration-sql-scan

## 触发场景

- Stage 0 基线已产出，需要风险矩阵
- Stage 4 改造前做最终风险确认
- 返工核查：怀疑某轮改造漏了扫描项

## 前置条件

- 已执行 `db-migration-baseline`
- **目标工程**的 `project-docs/facts/` 已有实例基线与持久层盘点（不是工具包目录）
- 已确认目标实例 `CASE_SENSITIVE` 值（决定保留字与引号类的判定）

## 扫描范围

1. `src/main/resources/mapper/**/*.xml`、`**/*Mapper.xml`
2. `@Select` / `@Insert` / `@Update` / `@Delete` / `@Query` 注解
3. Java 字符串字面量 SQL（`"SELECT ..."` 等）
4. `.sql` 文件（建表 / 索引 / 视图 / 种子数据 / Flyway 目录）
5. 测试代码与测试 SQL（只用于检测 DDL 违规，不改）

> **存储对象要单独过一遍**：`CREATE TRIGGER` / `PROCEDURE` / `FUNCTION` / `EVENT`
> 不是"语句里的某个函数名"，而是整段对象定义，归**扫描器 E 类**（E1–E6）。
> 其中 `CREATE EVENT` 在 DM8 **没有对应物**（无事件调度器），属于方案决策。
> 这类对象漏扫不会报错，只会静默消失，务必单列清单核对。

## 检测清单（按 DM8 判定）

### A 类：必改，且高返工风险

| 检测项 | 正则/特征 | DM8 事实 | 处置 |
|---|---|---|---|
| 反引号标识符 | `` `\w+` `` | 不支持 | **删除反引号**；仅保留字改双引号 |
| `AUTO_INCREMENT` | — | 不支持 | `IDENTITY(1,1)` |
| `ENGINE=` / `DEFAULT CHARSET=` / `COLLATE=` | — | 不支持 | 删除 |
| `UNSIGNED` | — | 不支持 | 删除并升类型 |
| 部分索引 | `CREATE\s+(UNIQUE\s+)?INDEX[^;]*\bWHERE\b` | 不支持 → `[-2007]` | 去 `WHERE` |
| 前缀索引 | `\(\w+\(\d+\)\)` in `KEY`/`CREATE INDEX` | 不支持 | 完整列索引 |
| `CREATE ... IF NOT EXISTS` | `CREATE\s+(TABLE\|INDEX\|VIEW)\s+IF\s+NOT\s+EXISTS` | 不支持（`DROP ... IF EXISTS` 支持） | 改 `DROP IF EXISTS` + 无条件 `CREATE`；视图用 `CREATE OR REPLACE VIEW` |
| `ON DUPLICATE KEY UPDATE` / `REPLACE INTO` / `INSERT IGNORE` | — | 不支持 | `MERGE INTO` |
| `GROUP BY` 别名 | 需与 SELECT 别名表比对 | `[-2111] 无效的列名[别名]` | 改真实表达式 |
| `GROUP BY` 序号 | `GROUP\s+BY\s+\d` | `不是 GROUP BY 表达式` | 改真实表达式 |
| `SELECT t.* ... GROUP BY t.pk` | 语义匹配 | 语法非法 | `DISTINCT` / `EXISTS` |
| 双引号字符串字面量 | `=\s*"[^"]*"` | 双引号是标识符 | 改单引号 |
| `col != ''` / `col = ''` | — | 空串即 NULL，**静默 0 行** | `LENGTH()` / `IS NULL` |
| `--` 行注释后紧跟特殊字符 | `--[^\s]` | 部分场景需空格 | 统一 `-- ` |

### B 类：函数差异

| 检测项 | DM8 | 处置 |
|---|---|---|
| `DATE_FORMAT(` | `TO_CHAR` | 改，并逐项核对格式符（`%i`→`MI`、`%H`→`HH24`） |
| `STR_TO_DATE(` | `TO_DATE` | 改 |
| `IFNULL(` | `NVL` / `COALESCE` | 改 |
| `IF(` | `CASE WHEN` | 改 |
| `GROUP_CONCAT(` | `WM_CONCAT` / `LISTAGG` | 改；需顺序用 `LISTAGG ... WITHIN GROUP` |
| `FIND_IN_SET(` | `INSTR` + **逗号包边** | 改 |
| `LOCATE(a, b)` | `INSTR(b, a)` **顺序反** | 改，逐处核对参数 |
| `SUBSTRING_INDEX(` | `SUBSTR` + `INSTR` + 无分隔符保护 | 改 |
| `CURDATE()` / `CURTIME()` | `CURRENT_DATE` / `CURRENT_TIME` | 改 |
| `DATE_ADD(` / `DATE_SUB(` | `DATEADD` | 改 |
| `UNIX_TIMESTAMP(` / `FROM_UNIXTIME(` | `DATEDIFF` / `DATEADD` | 改 |
| `LAST_INSERT_ID()` | `useGeneratedKeys` | 改（Mapper 层） |
| `REGEXP` / `RLIKE` 中缀 | `REGEXP_LIKE(col, pat)` | 改 |
| `DATABASE()` | `SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())` | 改 |
| `TRUNCATE(x, n)` | `TRUNC(x, n)` | 改 |
| `::` 类型转换（本表归 B 类；自检表编号 **A15**） | **不存在**（PG 语法） | 删掉，不要照 PG 加 |

### C 类：实测可用 / 先测后改（母方案称"F 层"，**禁止默认标为必改**）

| 检测项 | 纸面说法 | DM8 实测 | 处理 |
|---|---|---|---|
| `LIMIT n` / `LIMIT m,n` / `LIMIT ?` / 子查询 `LIMIT` | 必改 | **全部通过** | **标"待实测"，不标必改** |
| `NOW()` | 不可用 | 可用 | 标"可改可不改"，建议改 `CURRENT_TIMESTAMP` |
| `CURRENT_TIMESTAMP` | 需改 | 10 处已实测通过（`2026-11-24` 报告只记 10 处）、第 11 处 `OrderMgr.java:94` 在 `<commit>^` 上本就是 `NOW()`，是 `<commit>` 把它一并转成 `CURRENT_TIMESTAMP` 的（`git show <commit>` 可见 `NOW() > expected_end_date` → `CURRENT_TIMESTAMP > expected_end_date`），并非该提交新增的代码；未单测仅指它不在 `2026-11-24` §6.2 的 10 处样本内（原始命中 12，1 处为注释） | 不改 |
| `TO_DATE` / `TO_CHAR` | 需改 | 通过 | 不改（但格式符要查） |
| 隐式类型转换 | 严格（照 PG） | **宽松** | 不标风险 |
| `CONCAT` / `\|\|` | 需改 | 通过 | 不改 |
| 窗口函数 | 需改 | 支持 | 不改 |
| `BIT` 类型映射 | — | 需实测 | 标"待实测" |

**C 类的存在是本工具包与瀚高版最大的操作差异。** 瀚高版把 `LIMIT m,n` 标为"高风险必须改写"，在 DM8 上照做会引入边界 bug。

### 类型与 DDL 形态（**注意：这些不是扫描器的 D 类**）

> 扫描器的 **D 类是风险模式**（`self-check-rules.md` D1–D14）。下表这些类型映射项在扫描器里
> 没有独立字母，分别落在 **A 类**（`AUTO_INCREMENT`、表选项）与 **Stage 3 schema-convert** 的
> 类型映射表里。引用时写"类型映射"，不要写"D 类"，否则会和风险模式混淆。

| 检测项 | 处置 |
|---|---|
| `TINYINT(1)` | 确认 ORM 映射后再定（`TINYINT`+`Integer` 最稳） |
| `ENUM(` / `SET(` | `VARCHAR(n)` + 应用层校验 |
| `LONGTEXT` / `MEDIUMTEXT` | `CLOB` |
| `LONGBLOB` / `MEDIUMBLOB` | `IMAGE` |
| `DOUBLE(M,D)` | `DECIMAL(M,D)` |
| `DATETIME` | `TIMESTAMP` |
| `ON UPDATE CURRENT_TIMESTAMP` | 三选一，不许混用 |
| 行内 `COMMENT '...'` | 拆 `COMMENT ON`（用目标实例实测支持度） |
| 注释含中文 | 确认脚本文件编码为 UTF-8 |

### 保留字与引号（**注意：这些不是扫描器的 E 类**）

> 扫描器的 **E 类是存储对象**（E1–E6）。保留字与引号在扫描器里是 **A14**（"已有加引号的普通列名"）
> 加人工核对，没有独立字母。早期版本把本节叫"E 类"，与存储对象撞名，已改。

实测结论（`CASE_SENSITIVE=1`）：

| 列名 | 裸名 | 加引号 | 结论 |
|---|---|---|---|
| `status` | ✅ | ❌ 有害 | **不加** |
| `type` / `level` | ✅ | ❌ `[-2111]` | 不加 |
| `option` | ✅ | ❌ `[-2111]` | **不加**（最易搞反） |
| 表 `user` | ❌ `语法分析出错` | ✅ 必要 | **加**（小写引号） |

**扫描器的正确行为**：把候选列名列出，标注"需实测确认"，**不要直接判为必加引号**。反过来：把"已有加引号的普通列名"标为高风险（R-105/R-107）。

### schema 对齐（**注意：这不是母方案的 F 层**）

> 母方案 §5 的 **"F 层"指"先测后改"**（对应扫描器 C 类），是成本分层；
> 本节是表列引用与 DDL 的集合比对，属 **Stage 3 的 `dm8_verify_schema.py`**，不是扫描规则类目。
> 引用时写"schema 对齐"。

- 提取 Mapper / 注解 / 字符串 SQL / 实体中的表列引用
- 与目标 DDL 比对，缺失表/列 → 🔴 blocker
- 动态表名、动态库名、外部 schema → 标"需人工确认"，不默认存在

### 测试违规（扫描器中编号为 **D11–D14**）

> 早期版本把这一节叫"G 类"，但扫描器 `dm8_scan.py` 与 `self-check-rules.md` 里
> 这批规则是 **D11（测试代码 DDL）/ D12（影子表）/ D13（`@MockBean`）/ D14（`@ActiveProfiles`）**。
> 只有这一套编号，不再使用"G 类"。

- 测试代码内 `CREATE DATABASE` / `CREATE SCHEMA` / `CREATE TABLE` / `CREATE TEMPORARY TABLE` / `CREATE TABLE ... LIKE` / `ALTER TABLE` / `DROP TABLE` / `DROP TEMPORARY TABLE`
- `@MockBean` 替数据源、`@Testcontainers`、H2/HSQLDB
- `@ActiveProfiles`（应改用 Maven profile + surefire）
- 命中 → 🔴 测试基线 blocker

## 严重度判定

| 类别 | 默认严重度 |
|---|---|
| **A 类** 语法层 | 🔴 高 |
| **B 类** 函数层 | 🟡 中（`FIND_IN_SET`/`LOCATE` 为 🔴，因静默错） |
| **C 类** 实测可用 | 🟢 待实测（**不是通过，也不是必改**） |
| **D 类** 风险模式 | 🔴（含 D11–D14 测试违规，均为 blocker） |
| **E 类** 存储对象 | 🔴 高（整段改写；`CREATE EVENT` 需方案决策） |
| **K 类** 配置层 | 🔴 高（不报错，上线才炸） |
| schema 对齐缺口 | 🔴 blocker（不是扫描类目，见上） |

## 执行步骤

1. 按扫描范围遍历，逐行匹配
2. 每条命中记录：`文件:行 / 上下文 / 命中项 / 类别 / 严重度 / 处置 / evidence`
3. schema 对齐比对，缺口单列（不进类目字母）
4. 测试违规扫描写入 D11–D14
5. 去重（同文件同行合并）
6. 按类别分块写入风险矩阵（`docs/templates/risk-matrix-template.md`）
7. 输出命中统计摘要

## 输出

- `project-docs/facts/YYYY-MM-DD-risk-matrix.md`
- 控制台摘要：命中总数、按类别分布、🔴 数量、C 类待实测数量、schema 缺口数、测试违规位置数

### 扫描器命令行参数（`scripts/dm8_scan.py`）

| 参数 | 作用 | 不给时 |
|---|---|---|
| `路径`（位置参数） | 要扫的根目录，可多个 | 当前目录 |
| `-o DIR` / `--out DIR` | 同时写 `dm8-scan.json` 与 `dm8-scan.md` 到 DIR | 不写文件 |
| `--json-only` | 只向 stdout 打 JSON，供机器读（可管道给 `python -I -c`） | 打印 Markdown |
| `--baseline FILE` | 把 FILE（如 MySQL 原件 `Install/db/init.sql`）单列，不计入待改 | 全部计入待改 |
| `--tracked-only` | 只扫受版控文件，剔除 gitignored 目录（如 `target-dmprobe/`） | 按工作区扫 |
| `--fail-on-red` | 有 🔴 命中时退出码 1，用于 CI 门禁 | 退出码 0 |

> **`--json-only` 与 `-o` 同时给时以 `-o` 为准**（仍会写文件）。
> 两个口径不能混算：同一工程在“不含基线”与“`--baseline`”下报出不同数字是**正常**的，引用时必须写明哪个口径。
>
> 报告头会逐项标出口径：🔴/🟡 用**需改命中**（剔除注释），🟢 用**全部命中**（含注释）——两者分母不同，不要相加当总数。
> 另有 N 条“无法自动判定、必须人工核对”的规则，命中数恒为 0，**不在**“规则覆盖”那个数字里。

## 约束

- **不自动改码**，只出清单
- **C 类不得标为必改**：这是本工具包的核心纪律（母方案称"F 层：先测后改"，同一件事）
- 扫描要覆盖 `<if>` / `<foreach>` 内部的 SQL 片段
- 正则假阳性标"需人工复核"
- 引用 `docs/references/` 的判定状态（✅ / ⚠️ / ❗ / 🚫），不自己发明状态

## 人工复核清单

1. 🔴 条目有没有漏（尤其 `GROUP BY` 别名，需人工比对 SELECT 列表）
2. 保留字误报：业务词本身叫 `type` 但不是列名位置
3. 动态拼接产生的隐式方言（如拼接出 `LIMIT m,n`）
4. C 类（先测后改）是否被误升为必改
5. schema 缺口是否全部进 blocker
6. 是否有测试通过临时表绕过缺口

## 后续

→ 人工 review 矩阵
→ Stage 1（`db-migration-test-gap` / `db-migration-test-plan`）
