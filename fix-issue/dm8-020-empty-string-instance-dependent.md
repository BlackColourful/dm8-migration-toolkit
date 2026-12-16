# DM8-020 空串是否等于 NULL 依实例而定：`'' IS NULL` 实测为 NOTNULL

| 项 | 内容 |
|---|---|
| 错误码 / 现象 | 无报错；与既有 `DM8-016` 结论相反 |
| 关联风险 | R-118（补充/修正） |
| 首次发现 | 2026-12-16，Stage 4 行为探针（验收前复核空串类 SQL） |
| 状态 | 已验证（实例相关） |

## 现象

在某 DM DBMS 8.1.4.80 实例（`COMPATIBLE_MODE=0`、`CASE_SENSITIVE=1`、`LENGTH_IN_CHAR=0`、`MY_STRICT_TABLES=1`）上直接探测：

```sql
SELECT CASE WHEN '' IS NULL THEN 'NULL' ELSE 'NOTNULL' END AS R FROM DUAL;
-- R = NOTNULL

SELECT CASE WHEN '' = '' THEN 'EQ' ELSE 'NE' END AS R FROM DUAL;
-- R = EQ

SELECT LENGTH('') AS L FROM DUAL;
-- L = <NULL>   （注意：LENGTH('') 返回 NULL，但 '' 本身 IS NOT NULL）
```

在真实表（含三行：`deptName IS NULL` / `deptName = ''` / `deptName = 'x'`）上统计：

| 条件 | 计数 |
|---|---|
| `deptName IS NULL` | 1（只有 NULL 行） |
| `deptName = ''` | 1（只有空串行） |
| `deptName != ''` | 1（非空串行；NULL 行与空串行都不命中） |
| `LENGTH(deptName) > 0` | 1 |

即：**本实例上空串与 NULL 可区分**，`col != ''` 并不恒为假；空串行被 `= ''` 命中，NULL 行不被任何 `= ''` / `!= ''` 命中（三值逻辑）。

## 复现条件

- DM DBMS 8.1.4.80，`COMPATIBLE_MODE=0`，`CASE_SENSITIVE=1`，`LENGTH_IN_CHAR=0`
- 列可空，且数据中**同时存在** NULL、空串、非空串三种值

## 根因

- 既有 `fix-issue/dm8-016` 的“空串即 NULL”结论来自另一工程/实例上的现象（`col != ''` 返回 0 行）。
- 该 0 行现象存在另一种同样成立的解释：**当列里没有空串、只有 NULL 或非空串时，`col != ''` 只漏掉了 NULL 行**；若测试表恰好全部为 NULL，也会返回 0 行，被归因为“空串即 NULL”。
- 本次在同一版本、同样 `COMPATIBLE_MODE=0` 的实例上直接验证 `'' IS NULL` 为假，说明“空串即 NULL”**不能作为跨实例的普适结论**；它与具体实例/版本实现有关。

## 修复 / 处置

1. **不要把 `col != ''` 的静默 0 行直接等同于“空串即 NULL”**。先在目标实例执行 `SELECT CASE WHEN '' IS NULL THEN 'NULL' ELSE 'NOTNULL' END FROM DUAL;` 判定。
2. 无论结果如何，**跨库可移植写法**仍是：排除空值用 `col IS NOT NULL AND LENGTH(TRIM(col)) > 0`，找空值用 `(col IS NULL OR LENGTH(col) = 0)`（注意 `LENGTH('')` 可能返回 NULL）。
3. 若 `'' IS NULL` 为真（`dm8-016` 情形），沿用 `dm8-016` 的改写；若为假（本实例），`col != ''` 可用，但迁移到其他实例前仍需重测。

## 来源

- 工程：某 Spring Boot 2.0.3 + MyBatis（XML）工程，2026-12-16 Stage 4 实测
- 实例：DM DBMS 8.1.4.80，`COMPATIBLE_MODE=0`，`CASE_SENSITIVE=1`，`LENGTH_IN_CHAR=0`，`PAGE_SIZE=32768`，PRIMARY
- 方法：JDBC 直连行为探针（`'' IS NULL` / `'' = ''` / `LENGTH('')` / 三行真实表数据条件计数）

## 易混淆

- `LENGTH('')` 返回 `<NULL>` ≠ `'' IS NULL` 为真。二者可能同时出现（本实例即是）。
- 该结论**不推翻** `dm8-016`：`dm8-016` 描述的是“报错没有、数据少了”的排查经验；本条目补充“先判实例，再决定是否改写”。
