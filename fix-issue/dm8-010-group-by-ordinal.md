# DM8-010 `GROUP BY` 按序号分组

| 项 | 内容 |
|---|---|
| 报错 | `不是 GROUP BY 表达式` |
| 关联风险 | —（风险库无对应条目） |
| 首次发现 | 统计类查询沿用 MySQL 的 `GROUP BY 1,2` 写法 |
| 状态 | 已验证 |

## 现象

```sql
SELECT unit_id, status, COUNT(*)
  FROM work_order
 GROUP BY 1, 2;
```

```
不是 GROUP BY 表达式
```

## 复现条件

- 任意 DM8 实例
- `GROUP BY` 用数字序号引用 SELECT 列位置

## 根因

DM8 **不支持按列序号分组**。MySQL 支持（`GROUP BY 1` = 按第 1 个 SELECT 项分组），PG 也支持，所以这个写法在迁来的代码里很常见。

注意 `ORDER BY 1` 在 DM8 是**可用**的——只有 `GROUP BY` 不支持序号。这种"一半支持"的设计是很容易误判的地方。

## 修复

改成真实表达式：

```diff
 SELECT unit_id, status, COUNT(*)
   FROM work_order
-GROUP BY 1, 2;
+GROUP BY unit_id, status;
```

**不要**机械地把序号替换成对应的 SELECT 表达式文本。若对应项是复杂表达式，替换后可能引入"同一表达式出现多次、优化器不认"的情况（少见但存在），此时用子查询派生列：

```sql
SELECT unit_id, status, cnt
  FROM (SELECT unit_id, status, COUNT(*) AS cnt FROM work_order GROUP BY unit_id, status) t;
```

## 验证

```sql
-- MySQL 与 DM8 逐项数值比对
SELECT unit_id, status, COUNT(*) AS cnt
  FROM work_order
 GROUP BY unit_id, status
 ORDER BY unit_id, status;
```

⚠️ **统计类查询的验收标准是数值逐项相等**。

## 易混淆 —— 本条的第二个坑

`不是 GROUP BY 表达式` 有**两种完全不同的成因**，报同一句错：

| 成因 | 特征 | 处置 |
|---|---|---|
| 按序号分组 | `GROUP BY 1` / `GROUP BY 2,3` | 改真实列名 |
| 非聚合列不在 `GROUP BY` 里 | `SELECT a, b, COUNT(*) ... GROUP BY a` | `b` 加入 `GROUP BY` |

第二种是 DM8 的分组严格性（MySQL 默认宽松，`ONLY_FULL_GROUP_BY` 关闭时可跑）。

**第二种的隐藏危险**：为了让 SQL 通过，很多人会给非聚合列包 `MAX()`：

```sql
-- 危险：能跑，但语义变了
SELECT unit_id, MAX(status) AS status, COUNT(*) FROM work_order GROUP BY unit_id;
```

如果 `status` 在组内不唯一，`MAX()` 会**静默选一个值**，结果"看起来合理但错"。这在统计报表上尤其致命。

**正确做法**：先判定业务上该列是否在组内唯一：

- 唯一（如通过 `unit_id` 能唯一确定 `unit_name`）→ `MAX()` 可接受，但要在报告里写明理由
- 不唯一 → **不能加 `MAX()`**，必须把该列加入 `GROUP BY`（此时分组粒度变了，需要复核业务口径）

## 批量排查

```bash
rg -n '(?i)GROUP\s+BY\s+\d' --glob '*.xml' --glob '*.java' --glob '*.sql'
```

对应 `db-migration-self-check` 规则 **D3**（序号）与 **D5**（非聚合列）；这是**硬报错**（`不是 GROUP BY 表达式`，见上表），不是静默错误，不要按"无报错、要人工翻查数据"的路子去排查。
