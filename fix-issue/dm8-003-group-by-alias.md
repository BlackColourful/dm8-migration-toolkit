# DM8-003 `GROUP BY` 引用 SELECT 别名

| 项 | 内容 |
|---|---|
| 错误码 | `[-2111]` |
| 关联风险 | —（风险库无对应条目） |
| 首次发现 | 统计报表接口，7 处统计查询 |
| 状态 | 已验证 |

> 本文示例用 `work_order.cr_time`——这是被测工程的真实列名。换工程时**照着该工程 DDL 抄列名**，不要把 `cr_time` 当通用列名（很多工程叫 `created_at`/`create_time`）。

## 现象

```sql
SELECT TO_CHAR(cr_time, 'YYYY-MM') AS time_str, COUNT(*)
  FROM work_order
 GROUP BY time_str;
```

```
[-2111] 无效的列名[TIME_STR]
```

报错列名 `TIME_STR` 是**大写形式**，而这正好是 SELECT 里那个别名。

## 复现条件

- 任意 DM8 实例
- `GROUP BY` 引用的是 `SELECT` 列表里定义的别名（而非表里真实列）

## 根因

DM8 的 `GROUP BY` 解析发生在 SELECT 别名注册**之前**——`GROUP BY` 里的标识符只按表列解析，找不到就报 `无效的列名`。

MySQL 在这一点上宽松：允许 `GROUP BY` / `HAVING` 引用 SELECT 别名。所以从 MySQL 搬过来的统计 SQL 会成片报错。

**注意与 `ORDER BY` 的区别**：`ORDER BY <别名>` 在 DM8 是**允许**的。所以同一个查询里 `GROUP BY` 报错而 `ORDER BY` 不报错是正常现象，不要因此怀疑判断。

## 修复

`GROUP BY` 改真实表达式，别名只留在 SELECT 里：

```diff
 SELECT TO_CHAR(cr_time, 'YYYY-MM') AS time_str, COUNT(*)
   FROM work_order
-GROUP BY time_str;
+GROUP BY TO_CHAR(cr_time, 'YYYY-MM');
```

表达式重复写两遍很丑但正确。若表达式很长，用子查询先算出列再分组：

```sql
SELECT time_str, COUNT(*)
  FROM (SELECT TO_CHAR(cr_time, 'YYYY-MM') AS time_str FROM work_order) t
 GROUP BY time_str;
```

⚠️ 子查询方案里 `GROUP BY time_str` 之所以能用，是因为内层已经把 `time_str` 变成了真实的派生列——**不是**因为别名规则变了。这个区别在写优化时容易搞混。

## 实测案例

本工程 7 处统计查询全部命中，形态：

| GROUP BY 别名 | 别名来源 |
|---|---|
| `time_str` | `TO_CHAR(cr_time, ...)` |
| `unit_id` | 关联表的 `unit_id` |
| `type` | 普通列（**裸名可用**，加引号反而报错） |

第三种 `GROUP BY type` 顺带说明：`type`/`status`/`option`/`level` 在 DM8 上裸名可用，**不要**按 Oracle 保留字直觉加引号——加了会变成小写列，裸名查询报 `[-2111]`。

## 验证

```sql
-- MySQL 与 DM8 结果逐项比对（不只是"能跑"）
SELECT TO_CHAR(cr_time, 'YYYY-MM') AS time_str, COUNT(*)
  FROM work_order
 GROUP BY TO_CHAR(cr_time, 'YYYY-MM')
 ORDER BY time_str;
```

统计类查询的验收标准是**数值逐项相等**，不是"查询不报错"。DM8 上 `GROUP BY` 严格化可能迫使你用 `MAX()` 包裹非聚合列，那会静默改变语义（见 DM8-010 易混淆节）。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 列名不存在 / 实体漂移 | 列存在，是别名解析顺序问题；看报错名是否**恰好等于 SELECT 别名** |
| 引号策略问题（DM8-002） | 那个是曲线小写/裸名不一致，这个是别名，判别看报错名在 DDL 里是否存在 |
| `ORDER BY` 也报错 | `ORDER BY` 别名合法；若它也报错，说明别名本身写错或列不存在 |

## 批量排查

```bash
# 先把所有 "AS <alias>" 抽出来，再查 GROUP BY 是否引用了它们
rg -n '(?i)GROUP\s+BY\s+\w+\s*(;|$|\))' --glob '*.xml' --glob '*.java'
```

人工比对 SELECT 别名列表。对应 `db-migration-self-check` 规则 **D2**。
