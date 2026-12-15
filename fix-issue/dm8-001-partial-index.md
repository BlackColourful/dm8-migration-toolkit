# DM8-001 部分索引 `CREATE INDEX ... WHERE` 报 `[-2007]`

| 项 | 内容 |
|---|---|
| 错误码 | `[-2007]` |
| 关联风险 | R-114 |
| 首次发现 | 索引脚本 `dameng_indexes.sql` 落库 |
| 状态 | 已验证 |

## 现象

```
[-2007] [WHERE]附近出现错误: 语法分析出错
```

完整语句形如：

```sql
CREATE INDEX idx_order_active ON work_order (status) WHERE status = 1;
```

关键特征：**报错位置是 `[WHERE]`**，而 `WHERE` 在 `CREATE INDEX` 里语法上完全"正常"。

## 复现条件

- 任意 DM8 实例（与 `CASE_SENSITIVE` / `COMPATIBLE_MODE` 无关）
- 语句为 `CREATE INDEX` / `CREATE UNIQUE INDEX` 且带 `WHERE` 子句

## 根因

DM8 **不支持部分索引（partial index）**。这是功能缺失，不是语法笔误。MySQL 也没有部分索引（MySQL 用 `WHERE` 是 PostgreSQL 语法），所以这类语句通常是从 PG 系资料抄来的，或者是 MySQL 里写成 `(status)` 加应用层过滤后被"优化"成部分索引。

`[-2007]` 是通用语法错误码，所以报错文本完全不提"不支持部分索引"——它只是解析到 `WHERE` 时发现此处不该有 `WHERE`。

## 修复

去掉 `WHERE`，建完整索引：

```diff
-CREATE INDEX idx_order_active ON work_order (status) WHERE status = 1;
+CREATE INDEX idx_order_active ON work_order (status);
```

若确实需要"只索引活跃行"以减少索引体积：

| 方案 | 做法 | 代价 |
|---|---|---|
| 物化列 | 加一列 `is_active`，只在该列建索引 | 需维护冗余列 |
| 复合索引 | 建 `(is_active, status)`，让 `is_active` 打头 | 索引变大但可用 |
| 应用层 | 查询里始终带 `is_active = 1`，接受完整索引 | 索引体积换简单性 |

**默认选第三个**：迁移阶段不做 schema 结构创新（母方案 P5"只改方言，不改架构"）。

## 验证

```sql
-- 1. 脚本重跑无报错
-- 2. 索引确实存在
SELECT INDEX_NAME, STATUS FROM ALL_INDEXES
 WHERE OWNER = 'APP_SCHEMA' AND TABLE_NAME = 'WORK_ORDER';
-- STATUS 期望 VALID

-- 3. 执行计划确实用到
EXPLAIN SELECT * FROM work_order WHERE status = 1;
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| SQL 语法写错了 | `WHERE` 位置正确，是功能不支持 |
| `[-2007]` 说明连接/权限问题 | `[-2007]` 纯粹是解析错误 |
| 只影响一条索引 | 本工程实测 **4 处**，批量扫描 `CREATE INDEX[^;]*WHERE` 一次找全 |

## 批量排查

```bash
rg -n '(?is)CREATE\s+(UNIQUE\s+)?INDEX[^;]*\bWHERE\b' --glob '*.sql'
```

`db-migration-self-check` 规则 **A9** 对应本条。
