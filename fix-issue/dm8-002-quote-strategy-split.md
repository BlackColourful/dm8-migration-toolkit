# DM8-002 引号策略分裂：建库脚本跑通，应用查询全崩

| 项 | 内容 |
|---|---|
| 错误码 | `[-2111]` |
| 关联风险 | R-105（本工具包最高返工来源） |
| 首次发现 | `init_dm.sql` 落库后首轮启动冒烟 |
| 状态 | 已验证 |

## 现象

建库脚本执行显示成功（49 条语句里 46 条 OK），**应用一启动，所有查询报错**：

```
[-2111] 无效的列名[STATUS]
```

而 DDL 里明明有 `status` 这一列。

## 复现条件

必须同时满足三条，缺一不复现：

1. 实例 `CASE_SENSITIVE = 1`（本工程实测实例为 1）
2. DDL 给列名加了双引号建表：`"status" VARCHAR(20)`
3. 查询用裸名：`SELECT status FROM work_order`

## 根因

DM8 在 `CASE_SENSITIVE=1` 下的标识符解析规则：

| 写法 | 实际存储/解析的标识符 |
|---|---|
| `"status"`（引号内小写） | 字面量 `status`（**小写**） |
| `"STATUS"`（引号内大写） | 字面量 `STATUS`（大写） |
| `status`（裸名） | 折叠为 **`STATUS`**（大写） |

于是：

- 建表时 `"status"` → 库里存 `status`
- 查询时 `status` → 解析为 `STATUS`
- 库里没有 `STATUS` → `[-2111] 无效的列名[STATUS]`

**最危险的地方**：DDL 本身完全合法，建库脚本不报错。错误只在应用查询时才暴露，而那时已经过了 Stage 3 的"脚本执行成功"检查点（这正是 R-124 的由来）。

## 修复

方向只有两个，**必须一侧统一**，不能两边各让一步：

### 方案 A（推荐）：DDL 去引号，全工程裸名

```diff
 CREATE TABLE work_order (
   id BIGINT IDENTITY(1,1) NOT NULL,
-  "status" VARCHAR(20),
+  status VARCHAR(20),
   ...
 );
```

DDL、Mapper XML、`@TableField` 三处同一次改完。

### 方案 B：DDL 与代码都写大写引号

```sql
"STATUS" VARCHAR(20)
```

```xml
SELECT "STATUS" FROM work_order
```

只在**方案 A 实测报错**（该列命中保留字）时才用，且只对报错的那几列用，不做全局。

### 禁止的第三种做法

```diff
-`status`
+"status"
```

反引号批量替换成双引号 —— 这是 R-106 / DM8-014，会把一个坑变成两个。

## 验证

```sql
-- 1. 查列的实际大小写（这是判定的唯一权威）
SELECT COLUMN_NAME FROM ALL_TAB_COLUMNS
 WHERE OWNER = 'APP_SCHEMA' AND TABLE_NAME = 'WORK_ORDER'
 ORDER BY COLUMN_ID;
-- 期望：全部大写（方案 A）或全部与代码一致（方案 B）

-- 2. 小写残留应为 0
SELECT COUNT(*) FROM ALL_TAB_COLUMNS
 WHERE OWNER = 'APP_SCHEMA' AND COLUMN_NAME <> UPPER(COLUMN_NAME);
-- 期望 0（例外需逐条登记）

-- 3. 裸名探测（每张表都过）
SELECT id, status, title FROM work_order WHERE ROWNUM <= 1;
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| DM8 大小写不兼容 / 需要开兼容模式 | 是引号策略分裂，与 `COMPATIBLE_MODE` 无关 |
| 应该改 `CASE_SENSITIVE` | **实例级参数，建库后不可改**（R-102）；改它要重建实例 |
| 只在 DDL 改就够了 | 代码不改，症状从"建库报错"变成"运行期报错"，更难查 |
| 只有 `status` 一列 | 所有加了引号的列都会中招，需全量探测 |

## 批量排查

```bash
# 找出所有带引号建列的 DDL
rg -n '"\w+"\s+(VARCHAR|INT|BIGINT|TIMESTAMP|DECIMAL|CLOB|TEXT)' --glob '*.sql'
```

对应 `db-migration-self-check` 规则 **A14**；风险库 R-105、R-124。
