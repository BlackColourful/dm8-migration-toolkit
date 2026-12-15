# DM8-009 自增列显式插入：两个条件缺一不可

| 项 | 内容 |
|---|---|
| 报错 | `仅当指定列列表，且SET IDENTITY_INSERT为ON时，才能对自增列赋值` |
| 关联风险 | R-116 |
| 首次发现 | 种子数据 3 条 `INSERT` |
| 状态 | 已验证 |

## 现象

```sql
SET IDENTITY_INSERT work_order_type ON;
INSERT INTO work_order_type VALUES (1, '投诉', '1');
```

```
仅当指定列列表，且SET IDENTITY_INSERT为ON时，才能对自增列赋值
```

已经开了 `IDENTITY_INSERT`，还是报错。

## 复现条件

- 表有 `IDENTITY(1,1)` 自增列
- `INSERT` 想给自增列显式赋值
- **同时**满足：未显式列列名（或未开 `IDENTITY_INSERT`）

## 根因

报错文本已经把两个条件都说了，但要读清楚它是**且**关系：

1. `INSERT` 必须**显式列出列名**（`INSERT INTO t (id, name) VALUES (...)`）
2. 会话必须 `SET IDENTITY_INSERT <表> ON`

缺任何一个都报同一句错。这就是为什么"我明明开了开关"还是失败——漏了条件 1。

DM8 的 `SET IDENTITY_INSERT` 是**会话级 + 单表**的，不是全局开关，所以多表批量插入要逐表开关。

## 修复

```diff
 SET IDENTITY_INSERT work_order_type ON;
-INSERT INTO work_order_type VALUES (1, '投诉', '1');
+INSERT INTO work_order_type (id, name, level) VALUES (1, '投诉', '1');
 SET IDENTITY_INSERT work_order_type OFF;
```

三条语句一个都不能少：

| 语句 | 作用 |
|---|---|
| `SET IDENTITY_INSERT <t> ON` | 打开当前会话对该表的自增列写入许可 |
| `INSERT INTO <t> (<显式列名>) VALUES (...)` | 显式列名是硬要求 |
| `SET IDENTITY_INSERT <t> OFF` | **必须关**，否则同表后续正常插入也会走这条路径 |

## 验证

```sql
-- 1. 数据进去了且 id 就是指定的值
SELECT id, name, level FROM work_order_type WHERE id = 1;

-- 2. 关掉开关后自增仍然工作
INSERT INTO work_order_type (name, level) VALUES ('咨询', '2');
SELECT MAX(id) FROM work_order_type;   -- 应为 1 + 1 = 2

-- 3. 确认开关已关（会话级，重新连库也会复位）
```

若第 2 步失败，说明 `OFF` 没执行或没生效——**这是个很容易漏的收尾**。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 开关没开（已开还是报错） | 漏了"显式列名"这个条件 |
| 应该改成 `IDENTITY_INSERT` 会话参数 | DM8 是按表的 `SET IDENTITY_INSERT <表名>` |
| 报错说"才能对自增列赋值" → 是不是不该赋 | 种子数据/数据迁移场景**必须**赋指定值，所以要按上面做 |
| 关掉开关不影响后续 | 不关的话同表后续插入会要求显式列名，可能引发新报错 |

## 适用范围

仅在**需要保留原 ID** 时使用：

- 种子数据/字典表（业务上 ID 有含义）
- 从 MySQL 平移数据（外键引用要求 ID 不变）

正常业务新增**不要**用这套——让 `IDENTITY` 自己生成（`useGeneratedKeys` 回填）。

## 批量排查

```bash
# 找显式插入自增列的地方（无列名列表的 INSERT + 种子数据）
rg -n '(?i)SET\s+IDENTITY_INSERT|INSERT\s+INTO\s+\w+\s+VALUES' --glob '*.sql'
```

本工程实测：49 条建库语句中有 **3 条 `INSERT` + 2 次 `SET IDENTITY_INSERT`**（一对 ON/OFF）。对应风险库 **R-116**。
