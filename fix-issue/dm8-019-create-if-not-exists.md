# DM8-019 `CREATE ... IF NOT EXISTS` 不支持（但 `DROP ... IF EXISTS` 支持）

| 项 | 内容 |
|---|---|
| 报错 | `语法分析出错`；去掉后重跑报 `[-2124]` |
| 关联风险 | —（建模脚本类） |
| 首次发现 | 建库脚本沿用 MySQL 的 `CREATE TABLE IF NOT EXISTS` 幂等写法 |
| 状态 | 已验证 |

## 现象

```sql
CREATE TABLE IF NOT EXISTS work_order (...);
```

```
语法分析出错
```

去掉 `IF NOT EXISTS` 后第一次成功，第二次重跑：

```
[-2124] 表已存在
```

## 复现条件

- 任意 DM8 实例
- `CREATE TABLE` / `CREATE INDEX` / `CREATE VIEW` 带 `IF NOT EXISTS`

## 根因

DM8 对 `IF EXISTS` / `IF NOT EXISTS` 的支持是**不对称**的，这是最容易搞错的地方：

| 语法 | DM8 支持 | 实测证据 |
|---|---|---|
| `DROP TABLE IF EXISTS t` | **✅ 支持** | `init_dm.sql` 中 20 条全部执行成功 |
| `DROP VIEW IF EXISTS v` | **✅ 支持** | 同上，2 条成功 |
| `CREATE TABLE IF NOT EXISTS t` | ❌ 不支持 | `语法分析出错` |
| `CREATE INDEX IF NOT EXISTS i` | ❌ 不支持 | 同上 |
| `CREATE VIEW IF NOT EXISTS v` | ❌ 不支持 | 同上（但 `CREATE OR REPLACE VIEW` 支持，见下） |

**所以"DM8 没有 `IF NOT EXISTS`"这个说法是错的**，准确说法是：**DROP 侧有，CREATE 侧没有**。

这个不对称恰好使得幂等脚本很容易写——先 `DROP IF EXISTS` 再无条件 `CREATE`：

```sql
DROP TABLE IF EXISTS work_order;
CREATE TABLE work_order (...);
```

重跑即可。**不需要** `CREATE TABLE IF NOT EXISTS`。

带来两个后果：

1. `CREATE ... IF NOT EXISTS` 不能直接迁移（语法错）
2. 去掉后若没有配套的 `DROP IF EXISTS`，重跑报 `-2124`（表已存在）

## 修复

### 方案 1：`DROP IF EXISTS` + 无条件 `CREATE`（推荐，本工程实测）

DM8 支持 `DROP ... IF EXISTS`，所以幂等性由这里获得：

```sql
DROP TABLE IF EXISTS work_order;
CREATE TABLE work_order (...);
```

本工程 `init_dm.sql` 实测结构（49 条语句，全部执行成功）：

| 语句类型 | 条数 |
|---|---|
| `DROP TABLE IF EXISTS` | 20 |
| `DROP VIEW IF EXISTS` | 2 |
| `CREATE TABLE` | 20 |
| `CREATE OR REPLACE VIEW` | 2 |
| `INSERT`（种子数据） | 3 |
| `SET IDENTITY_INSERT` | 2 |
| **合计** | **49** |

注意视图用的是 **`CREATE OR REPLACE VIEW`**，这本身也是幂等的（重复执行直接替换定义），所以视图侧连 `DROP` 都可以省。

⚠️ **执行前提必须写进脚本头**：这套脚本会**删表**。在非空库上误跑 = 数据全丢。本工程脚本头已写明"脚本开头会 DROP TABLE IF EXISTS，导入前请确认目标模式为空"。

### 方案 2：PL/SQL 块捕获 `-2124`

若必须支持"存在则跳过"：

```sql
BEGIN
  EXECUTE IMMEDIATE 'CREATE TABLE work_order (
    id BIGINT IDENTITY(1,1) NOT NULL,
    title VARCHAR(200),
    PRIMARY KEY (id)
  )';
EXCEPTION
  WHEN OTHERS THEN
    IF SQLCODE != -2124 THEN
      RAISE;
    END IF;
END;
/
```

⚠️ 注意：

- `IF SQLCODE != -2124 THEN RAISE` 这个判断**不能省**——省了会把真实错误（如列类型写错）也吞掉，变成静默失败
- `CREATE TABLE` 里如果有 `IDENTITY`，`EXECUTE IMMEDIATE` 的引号转义会很痛苦，建议方案 1

### 方案 3：先查后建（不推荐）

```sql
-- 需要 PL/SQL 条件判断，纯 SQL 做不到
DECLARE v_cnt INT;
BEGIN
  SELECT COUNT(*) INTO v_cnt FROM ALL_TABLES
   WHERE OWNER = SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()) AND TABLE_NAME = 'WORK_ORDER';
  IF v_cnt = 0 THEN
    EXECUTE IMMEDIATE 'CREATE TABLE ...';
  END IF;
END;
/
```

比方案 2 啰嗦且同样要处理动态 SQL 转义，没有优势。

## 索引脚本的处理

`dameng_indexes.sql` 同理。索引脚本的幂等靠 `DROP TABLE IF EXISTS` 间接实现——**drop 表时索引随表一起删掉**，所以先跑 `init_dm.sql` 再跑索引脚本，天然不会撞 `-2124`。

本工程索引脚本实测结构（89 条语句）：

| 语句类型 | 条数 |
|---|---|
| `CREATE INDEX` | 76 |
| `CREATE UNIQUE INDEX` | 2 |
| `CALL DBMS_STATS.GATHER_TABLE_STATS` | 10 |
| 收尾 `SELECT ... FROM DUAL`（自检提示） | 1 |
| **合计** | **89** |

⚠️ **89 是语句数，不是索引对象数**。索引对象 **78 个**（76 + 2），分布在 **12 张表**上。这两个数必须分开报（R-125），历史上曾被混为一谈。

⚠️ **索引脚本不能单独幂等**：单独重跑索引脚本仍会撞 `-2124`（因为表还在，索引也在）。正确姿势是先跑 `init_dm.sql`（它会 drop 表），再跑索引脚本。

## 验证

```sql
-- 1. 首次执行成功
-- 2. 直接重跑同一份脚本（含 DROP IF EXISTS）也应成功 —— 这是幂等性的真验证
--    若第二步报 -2124，说明某处缺了 DROP IF EXISTS
-- 3. 对象计数与声明一致
SELECT COUNT(*) FROM ALL_TABLES  WHERE OWNER = 'APP_SCHEMA';   -- 20
SELECT COUNT(*) FROM ALL_VIEWS   WHERE OWNER = 'APP_SCHEMA';   -- 2
SELECT COUNT(*) FROM ALL_INDEXES WHERE OWNER = 'APP_SCHEMA';   -- 78
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| `IF NOT EXISTS` 写错（位置/拼写） | `CREATE` 侧语法本身不存在，不是写法问题 |
| DM8 完全不支持 `IF EXISTS` | **支持 `DROP ... IF EXISTS`**，只不支持 `CREATE ... IF NOT EXISTS` |
| `-2124` 说明是权限或锁 | `-2124` 就是"对象已存在"，语义明确 |
| 加 `CREATE IF NOT EXISTS` 就幂等了 | 不需要；`DROP IF EXISTS` + 无条件 `CREATE` 已经是幂等的 |
| `CREATE INDEX IF NOT EXISTS` 也一样 | 一样不支持，且更隐蔽（常在索引脚本深处） |
| 视图也得 `DROP` | 不必，`CREATE OR REPLACE VIEW` 本身幂等 |

## 批量排查

```bash
rg -n '(?i)CREATE\s+(TABLE|INDEX|VIEW)\s+IF\s+NOT\s+EXISTS' --glob '*.sql'
```

对应 `db-migration-self-check` 规则 **A11**；`db-migration-schema-convert` §3；`docs/references/mysql-to-dm8-syntax-mapping.md`。
