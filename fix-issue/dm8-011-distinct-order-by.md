# DM8-011 `ORDER BY项不在DISTINCT查询项中`

| 项 | 内容 |
|---|---|
| 报错 | `ORDER BY项不在DISTINCT查询项中` |
| 关联风险 | —（风险库无对应条目） |
| 首次发现 | 修 `SELECT t.* ... GROUP BY t.id` 时改成了 `DISTINCT` |
| 状态 | 已验证 |

## 现象

把非法的 `SELECT t.* ... GROUP BY t.id` 改成 `SELECT DISTINCT t.*` 后：

```sql
SELECT DISTINCT t.*
  FROM work_order t
  JOIN cr_user u ON u.id = t.cr_user_id
 ORDER BY u.name;
```

```
ORDER BY项不在DISTINCT查询项中
```

## 复现条件

- 用了 `SELECT DISTINCT`
- `ORDER BY` 的列不在 `SELECT` 投影里

## 根因

`DISTINCT` 对结果集去重，而 `ORDER BY` 的列若不在投影里，同一个输出行可能对应多个排序列值——**排序结果不确定**。DM8 选择直接报错而不是随机排序。

这是从"用 `GROUP BY` 消重"改成"用 `DISTINCT` 消重"时的高频副作用：原查询里 `ORDER BY u.name` 之所以能跑，是因为 `GROUP BY` 允许引用非投影列（配合聚合）。

## 修复

三条路，按推荐顺序：

### 方案 1：排序列加进投影（最简单）

```diff
-SELECT DISTINCT t.*
+SELECT DISTINCT t.*, u.name AS order_name
   FROM work_order t
   JOIN cr_user u ON u.id = t.cr_user_id
- ORDER BY u.name;
+ ORDER BY order_name;
```

代价：结果集多一列。Mapper 若用 `resultType="map"` 或 `SELECT *` 无影响；用实体映射则要确认多出的列不会引发映射错误（一般会忽略）。

### 方案 2：改 `EXISTS`，彻底不用 `DISTINCT`（推荐）

原查询的意图通常是"工单列表，附带创建人姓名"，用 `GROUP BY` 只是为了防止 `JOIN` 产生重复。改写成：

```sql
SELECT t.*, (SELECT u.name FROM cr_user u WHERE u.id = t.cr_user_id) AS order_name
  FROM work_order t
 ORDER BY order_name;
```

或：

```sql
SELECT t.*, u.name AS order_name
  FROM work_order t
  LEFT JOIN cr_user u ON u.id = t.cr_user_id
 WHERE EXISTS (SELECT 1 FROM cr_user u2 WHERE u2.id = t.cr_user_id)
 ORDER BY order_name;
```

**为什么推荐**：`DISTINCT t.*` 在 `CLOB` 列上会失效（DM8 不允许对 `CLOB` 做 `DISTINCT`）——这是本工程实测的额外收获。`EXISTS` 方案不受列类型限制。

### 方案 3：子查询先消重

```sql
SELECT * FROM (
  SELECT DISTINCT t.*, u.name AS order_name
    FROM work_order t JOIN cr_user u ON u.id = t.cr_user_id
) x
ORDER BY x.order_name;
```

内层 `DISTINCT` 已包含 `order_name`，外层排序合法。

## 验证

```sql
-- 1. 行数与原意图一致（不因 DISTINCT 多算/少算）
-- 2. 排序列确实生效（取前 10 行看顺序）
-- 3. 分页无重复（相邻页 id 交集为空）
```

**第 3 条最重要**：`DISTINCT` + 不稳定排序是分页重复/漏行的经典组合。若排序列不唯一（如按 `name` 排序有重名），必须补一个唯一列兜底：

```sql
ORDER BY order_name, t.id
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| `ORDER BY` 别名不能用 | 别名可以用；问题是列不在**投影**里 |
| 报错说 `ORDER BY` 项 → 排序列写错了 | 列本身没问题，是它在不在 SELECT 里 |
| `DISTINCT` 一定比 `GROUP BY` 好 | `DISTINCT t.*` 遇 `CLOB` 在 DM8 不可用；`GROUP BY` 消重更可控 |
| 加 `MAX()` 包一下排序列就行 | 那会改变排序语义，是静默错 |

## 批量排查

```bash
# 找 DISTINCT + ORDER BY 组合，人工核对投影
rg -n '(?is)SELECT\s+DISTINCT[\s\S]{0,400}?ORDER\s+BY' --glob '*.xml' --glob '*.java'
```

对应 `db-migration-self-check` 规则 **D6**；`db-migration-dialect-rewrite` 语法与风险模式组。
