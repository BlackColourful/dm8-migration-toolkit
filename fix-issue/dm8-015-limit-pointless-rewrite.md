# DM8-015 把原生支持的 `LIMIT m,n` 改写成 `OFFSET` 引入分页 bug

| 项 | 内容 |
|---|---|
| 现象 | 分页出现**重复行**或**漏行**，**无任何报错** |
| 关联风险 | R-123 |
| 首次发现 | 按 PG 版工具包"高风险必须改写"清单批量改分页 |
| 状态 | 已验证 |

## 现象

分页查询第 1 页与第 2 页出现同一条记录，或某条记录两页都没有。**日志无报错，接口返回 200。**

## 复现条件

- 原 SQL 为 `LIMIT offset, size`（MySQL 形态）
- 被改写成 `LIMIT size OFFSET offset` 或 `ROWNUM` 手工包裹
- 排序字段**不唯一**（如按 `cr_time DESC`，同一秒多条）

## 根因

两层原因叠加：

### 一层：这个改写本来就没必要

DM8 **原生支持** `LIMIT`，含全部形态，实测通过：

| 形态 | 实测结果 |
|---|---|
| `LIMIT 10` | ✅ |
| `LIMIT 10, 20` | ✅ |
| `LIMIT ?`（绑定参数） | ✅ |
| `LIMIT ?, ?` | ✅ |
| 子查询内 `LIMIT` | ✅ |
| `LIMIT` + `ORDER BY` | ✅ |

PG 版工具包把 `LIMIT m,n` 标为"高风险必须改写为 `LIMIT n OFFSET m`"，因为 PG 不支持逗号形态。**DM8 不需要这个改写**——照做是 R-123 性的无谓改写。

### 二层：改写本身容易写错

`LIMIT m,n` 的语义是 `LIMIT <size> OFFSET <m>`，**顺序是反的**：

```sql
LIMIT 10, 20    -- 跳过 10 行，取 20 行
LIMIT 20 OFFSET 10  -- 正确对应
LIMIT 10 OFFSET 20  -- 错误！跳过 20 取 10
```

改错的话，**不报错**，只是数据窗口错位 → 页码与数据不对应 → 相邻页重叠或空洞。

### 三层（真正的隐蔽点）：排序不稳定

即便改写正确，若 `ORDER BY cr_time DESC` 有重复值，MySQL 与 DM8 对"同值行"的内部顺序可能不同 → **同一页的集合不同**。这个问题在改写前后都存在，但改写常伴随"顺手调整 ORDER BY"，于是被误归因为方言差异。

## 修复

### 什么都不改（首选）

```sql
-- MySQL 原文，DM8 直接可用
SELECT * FROM work_order ORDER BY cr_time DESC, id DESC LIMIT 10, 20;
```

### 若已改错，按语义还原

```diff
-LIMIT 10 OFFSET 20
+LIMIT 10, 20
```
或
```diff
-LIMIT 10 OFFSET 20
+LIMIT 20 OFFSET 10
```

### 排序必须唯一化（无论改不改）

```diff
-ORDER BY cr_time DESC
+ORDER BY cr_time DESC, id DESC
```

⚠️ 这一步改变的是**结果确定性**，不是方言适配。但它是分页正确性的前提，必须做，且要在报告里说明"这是缺陷修复，不是迁移改写"（R-122 的边界）。

## 验证

```sql
-- 三页 id 集合检查：无交集、无遗漏
SELECT id FROM work_order ORDER BY cr_time DESC, id DESC LIMIT 0, 10;
SELECT id FROM work_order ORDER BY cr_time DESC, id DESC LIMIT 10, 10;
SELECT id FROM work_order ORDER BY cr_time DESC, id DESC LIMIT 20, 10;
```

```sql
-- 连续翻页总和 == 总数（无重复无遗漏的等价判断）
-- n 页 × size 的并集去重后行数 == min(total, n*size)
```

自动化断言（双轨可复用）：

```java
Set<Long> page1 = idsOf(query(0, 10));
Set<Long> page2 = idsOf(query(10, 10));
assertThat(Collections.disjoint(page1, page2)).isTrue();   // 无交集
```

**不要断言"某条具体数据在第几页"**——那会把排序细节写死，MySQL/DM8 都可能因数据变化而失败。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| DM8 分页方言有问题 | `LIMIT` 原生支持；问题在改写错误或排序不稳 |
| MyBatis-Plus 分页插件生成的是 `LIMIT` | 不是，DM8 上生成的是 `ROWNUM` 两层包裹（正常） |
| 手写 `LIMIT` 与插件分页会冲突 | 可以共存：插件包装的是整条 SQL，内层 `LIMIT` 合法 |
| 重复行是 `DISTINCT` 丢了 | 先查排序唯一性；`DISTINCT` 丢的是列不是行 |

## 为什么这条比报错更危险

- 报错：立刻知道有问题
- 本条：接口 200、数据"看起来正常"、用户偶尔发现某条记录看不到 → **上线后才暴露**

所以 `db-migration-verify` 把"分页无重复无遗漏（相邻页 id 集合无交集）"列为八项功能回归之一。

## MyBatis-Plus 实测形态（供对照，不要改成这个）

DM8 上 `PaginationInnerInterceptor(DbType.DM)` 生成：

```sql
SELECT * FROM (
  SELECT TMP.*, ROWNUM ROW_ID FROM (
    <原SQL>
  ) TMP WHERE ROWNUM <= ?
) WHERE ROW_ID > ?
```

这是**插件负责**的，不要手写模仿，也不要因为看到 `ROWNUM` 就以为 `LIMIT` 不可用。

对应 `db-migration-dialect-rewrite` 实测通过组（不改）；`db-migration-self-check` 规则 **C1/C2**（不得记为残留；若已被改，标"疑似无谓改写"）；风险库 R-123。
