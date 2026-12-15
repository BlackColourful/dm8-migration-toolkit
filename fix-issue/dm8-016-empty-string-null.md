# DM8-016 空串等于 NULL：`col != ''` 静默返回 0 行

| 项 | 内容 |
|---|---|
| 现象 | 查询/导出返回 **0 行**，筛选条件无效果，**无任何报错** |
| 关联风险 | R-118 |
| 首次发现 | 导出功能返回 0 条；列表筛选"非空"条件无效 |
| 状态 | 已验证 |

## 现象

```sql
SELECT COUNT(*) FROM work_order WHERE title != '';
```

MySQL 返回 `1523`（有标题的工单数），DM8 返回 **`0`**。

没有任何报错、没有警告，接口正常返回 200，只是数据空了。

## 复现条件

- 列可空
- 表中该列**实际没有空串值**（全是正常字符串或 `NULL`）
- 任意 DM8 实例

## 根因

DM8 在 `COMPATIBLE_MODE=0` 下把**空字符串视为 `NULL`**（Oracle 语义）。

于是 `title != ''` 等价于 `title != NULL`，而 SQL 三值逻辑里**任何值与 `NULL` 比较都返回 `UNKNOWN`**，`WHERE` 只保留 `TRUE` → **一行都不返回**。

这不是 bug，是 Oracle 兼容语义。MySQL 里空串是独立值（`'' != NULL` 为真），所以 MySQL 能跑。

### 受影响的写法（全部静默失效）

| 写法 | DM8 行为 |
|---|---|
| `col != ''` | 恒不成立 → 0 行 |
| `col <> ''` | 同上 |
| `col = ''` | 恒不成立 → 0 行（若真有 `NULL` 行，也不返回，因为 `NULL = NULL` 是 `UNKNOWN`） |
| `LENGTH(col) = 0` | 只匹配 `NULL`？——不，`LENGTH(NULL)` 是 `NULL`，也不成立 → 0 行 |
| `col IS NOT NULL` | 可用，但语义是"非 NULL"，包含了原本的空串场景 |

## 修复

按**业务意图**选，不是机械替换：

### 意图 1：排除空值（最常见）

```diff
-WHERE title != ''
+WHERE title IS NOT NULL AND LENGTH(TRIM(title)) > 0
```

`LENGTH(TRIM(...)) > 0` 同时排除 `NULL`、空串、纯空格。若业务只关心"非 NULL"，用 `IS NOT NULL` 就够。

### 意图 2：找出空值

```diff
-WHERE title = ''
+WHERE title IS NULL
```

因为 DM8 里空串与 `NULL` 已无法区分，`IS NULL` 就是全部"空"。

### 意图 3：空值当成占位符展示

不要改 SQL，改应用层：查询后在 Java 里 `StringUtils.defaultIfBlank(title, "-")`。这样 MySQL 与 DM8 行为一致。

## 验证

```sql
-- 1. 先看该列到底有没有空串（DM8 里应为 0，因为都变 NULL 了）
SELECT COUNT(*) FROM work_order WHERE title = '';
-- 期望 0（这是语义，不是数据问题）

SELECT COUNT(*) FROM work_order WHERE title IS NULL;
-- 这个数 = MySQL 里 (title = '' OR title IS NULL) 的合计数

-- 2. 双轨对比：MySQL 与 DM8 的行数必须能对上账
--    MySQL: COUNT(*) WHERE title != ''
--    DM8:   COUNT(*) WHERE title IS NOT NULL
--    两者应相等（前提：MySQL 里没有空串数据）
```

若 MySQL 里**有**空串数据，则两个数不等，差值 = 空串行数。这个差值必须在报告里解释，不能当"数据不一致"记。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 数据没迁过来 / 迁移丢数据 | 数据都在，是查询条件失效。**先跑 `SELECT COUNT(*)` 无条件** |
| 索引没生效 / 性能问题 | 是语义问题，不是性能 |
| 应该开 `COMPATIBLE_MODE` 让它像 MySQL | 实例级不可改（R-102）；且会波及同实例其他库 |
| 改成 `!= NULL` 就行 | `!= NULL` 同样恒不成立，错得更明显 |
| 只有导出功能受影响 | 所有用空串比较的查询都受影响，需全量扫描 |

## 为什么这是最危险的一类

三条特征叠加：

1. **不报错** — 测试如果不比对行数就发现不了
2. **结果合法** — 0 行是合法结果，业务侧可能解读为"确实没有数据"
3. **易被误诊** — 会先怀疑数据迁移、索引、权限，最后才想到语义

`db-migration-verify` 八项回归里"导出（记录数与查询一致，**非 0 行**）"就是针对这条。

## 测试侧必须做的事（语义绑定）

这类断言在 MySQL 能过、在 DM8 必然失败，属于**语义绑定**（`db-migration-test-gap` §5）：

```java
// ❌ 绑定了 MySQL 语义
@Test void 导出应包含有标题的工单() {
    assertThat(export("title != ''")).hasSize(1523);   // DM8 上会是 0
}

// ✅ 结构断言 + 基线值存证
@Test void 导出应包含有标题的工单() {
    long expected = jdbc.queryForObject(
        "SELECT COUNT(*) FROM work_order WHERE title IS NOT NULL", Long.class);
    assertThat(export(/* 同等语义条件 */)).hasSize((int) expected);
    // baseline: 2026-12-03 DM8 8.1.4.80
}
```

## 批量排查

```bash
rg -n "(!=|<>)\s*''|=\s*''" --glob '*.xml' --glob '*.java' --glob '*.sql'
```

对应 `db-migration-self-check` 规则 **D1**；`db-migration-dialect-rewrite` 语法与风险模式组；风险库 R-118。
