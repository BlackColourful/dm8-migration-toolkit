---
updated: 2026-12-03
topic: DM8 错误码与报错信息索引
basis: DM8 8.1.4.80 实例实测 + 工程改造记录
---

# DM8 错误码 → 根因 → 处置

DM8 的报错信息是中文，且多数直接指出问题对象。**把它当第一定位入口，比读代码快。**

本表只收录实测遇到并定位过的错误。每条给出：原始报错、真实根因、处置、易混淆点。

## 按错误码

### `[-2007] [WHERE]附近出现错误: 语法分析出错`

**完整形态**：
```
[-2007] [WHERE]附近出现错误: 语法分析出错
```

**根因**：DM8 不支持部分索引（partial index），即 `CREATE INDEX ... WHERE ...`。

**处置**：去掉 `WHERE` 子句建成完整索引；若确实需要部分索引语义，改用物化列或应用层过滤。

**易混淆**：这个错误信息看起来像"SQL 写错了"，实际是功能不支持。看到 `[WHERE]附近` 且语句是 `CREATE INDEX`，直接判定为部分索引。

**来源**：索引脚本实测，4 处被移除。

---

### `[-2111] 无效的列名[XXX]`

**完整形态**：
```
[-2111] 无效的列名[STATUS]
[-2111] 无效的列名[TIME_STR]
[-2111] 无效的列名[TITLE]
```

**根因有四种，必须分清**：

| 形态 | 根因 | 判别方法 |
|---|---|---|
| 报错列名是**大写**，但 DDL 里该列是**小写**（因为加了双引号建表） | 引号策略不一致 | 查 `ALL_TAB_COLUMNS` 里列的实际大小写 |
| 报错列名是**SELECT 的别名** | `GROUP BY` 引用了别名 | 看语句里是否有 `GROUP BY <别名>` |
| 报错列名**在 DDL 中根本不存在** | 实体与 DDL 漂移 | 对比实体字段列表与 DDL 列列表 |
| 报错列名存在但**表不对** | Mapper 写错表或 join 别名错 | 看语句的表引用 |

**处置按根因**：
1. 引号不一致 → 改 DDL 为裸名，或代码同步加引号（**不要只改一边**）
2. 别名 → `GROUP BY` 改真实表达式
3. 漂移 → 补 DDL 列，MySQL 版与 DM8 版都补
4. 表/别名错 → 改 SQL

**实测案例 A（引号）**：`init_dm.sql` 给 `status` 加了双引号，在 `CASE_SENSITIVE=1` 实例上建出小写列 `status`；代码裸名 `status` 折叠为 `STATUS`，报 `无效的列名[STATUS]`。最危险的是建库脚本本身跑得通（引号只影响列名大小写，DDL 语法照样合法），只有应用查询才报错。

**实测案例 B（别名）**：7 处统计查询 `GROUP BY time_str` / `GROUP BY unit_id` / `GROUP BY "type"`，全部报此错误。

**实测案例 C（漂移）**：实体 36 列，DDL 35 列，缺 `title`，详情与保存接口全崩。

---

### `[-2207] 无法解析的成员访问表达式`

**完整形态**：
```
[-2207] 无法解析的成员访问表达式
```

**根因**：调用了 DM8 不存在的函数/方法，实测为 `SF_ANALYZE_TABLE('table')`。

**处置**：改用 `DBMS_STATS.GATHER_TABLE_STATS(...)`。

**易混淆**：错误信息不含函数名，只说"成员访问表达式"。看到它且语句里有个 `SF_` 前缀的函数调用，基本就是这个问题。

---

### `[-7019] 无效的表名`

**完整形态**：
```
[-7019] 无效的表名
```

**根因**：`DBMS_STATS.GATHER_TABLE_STATS` 的第一个参数（schema 名）传了 `NULL` 或 `USER` 这类占位符，DM8 无法解析成真实 schema。

**处置**：

```sql
-- 错误
CALL DBMS_STATS.GATHER_TABLE_STATS(NULL, 'WORK_ORDER', ...);
CALL DBMS_STATS.GATHER_TABLE_STATS(USER, 'WORK_ORDER', ...);

-- 正确
CALL DBMS_STATS.GATHER_TABLE_STATS(
  SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()), 'WORK_ORDER', ...);
```

**注意**：这个错误报的是"表名无效"，实际错在 schema 参数，容易往表名上找。

---

### `无效的模式名[xxx]`

**完整形态**：
```
无效的模式名[app_schema]
```

**根因**：schema 名**大小写敏感**，JDBC URL 末段或 SQL 里的 schema 名大小写不匹配。

**处置**：改成与实际 schema 相同的大小写，通常是全大写（`APP_SCHEMA`）。

**关键区分**：
- **登录名**大小写**不敏感**（`app_user` 与 `APP_USER` 都能登录）
- **schema 名**大小写**敏感**

这两个容易混为一谈，因为建用户时会自动建同名 schema。

---

### `试图在STANDBY模式下，修改用户库`

**完整形态**：
```
试图在STANDBY模式下，修改用户库
```

**根因**：连到了备库（STANDBY）执行 DDL。DM8 主备架构下备库只读。

**处置**：改连主库。

**预防**：执行任何 DDL 脚本前先查：

```sql
SELECT STATUS$, MODE$ FROM V$DATABASE;
```

---

### `[-2723] 仅当指定列列表，且SET IDENTITY_INSERT为ON时，才能对自增列赋值`

**完整形态**：
```
仅当指定列列表，且SET IDENTITY_INSERT为ON时，才能对自增列赋值
```

**根因**：`INSERT` 给 `IDENTITY` 列显式赋值，但未同时满足两个条件（显式列名 + `SET IDENTITY_INSERT ON`）。

**处置**：

```sql
SET IDENTITY_INSERT work_order_type ON;
INSERT INTO work_order_type (id, name, level) VALUES (1, '投诉', '1');
SET IDENTITY_INSERT work_order_type OFF;
```

**注意**：光加 `SET IDENTITY_INSERT ON` 不够，`INSERT` 还必须显式列出列名（不能 `INSERT INTO t VALUES (...)`）。两个条件缺一不可，而错误信息里已经把两个条件都说了。

**来源**：种子数据 3 条 INSERT 实测。

---

### `不是 GROUP BY 表达式`

**完整形态**：
```
不是 GROUP BY 表达式
```

**根因有两种**：

| 触发 | 说明 |
|---|---|
| `GROUP BY <数字序号>` | DM8 不支持按列序号分组 |
| 非聚合列不在 `GROUP BY` 中 | 严格分组要求 |

**处置**：
- 序号 → 改成真实表达式
- 非聚合列 → 加入 `GROUP BY`，或用 `MAX()/MIN()` 包裹（当该列在组内唯一时）

---

### `ORDER BY项不在DISTINCT查询项中`

**完整形态**：
```
ORDER BY项不在DISTINCT查询项中
```

**根因**：用了 `SELECT DISTINCT ...` 但 `ORDER BY` 的列不在 `SELECT` 列表里。

**处置**：把排序列加进 `SELECT`，或改用 `EXISTS` 方案（不需要 `DISTINCT`）。

**背景**：这个错误常出现在把 `SELECT t.* ... GROUP BY t.id` 改成 `SELECT DISTINCT t.*` 的场景里——原来是靠 `GROUP BY` 消重，改 `DISTINCT` 后排序列必须显式出现在投影里。

---

### `语法分析出错` 的几种独立成因

`语法分析出错` 是通用报错，需按语句形态判断：

| 语句形态 | 根因 | 处置 |
|---|---|---|
| `GRANT A, B TO u` | 角色与系统权限混在一条 `GRANT` | 拆成独立语句 |
| `SELECT ... FROM user` | `user` 是保留字，裸名不可用 | 加引号 `"user"` |
| `CREATE INDEX ... WHERE ...` | 见 `[-2007]` | 去掉 `WHERE` |
| 语句里有 `''` 拼在多条件里 | 空串被当 NULL 导致表达式失衡 | 检查空串比较 |

`GRANT` 那条实测特别值得记：错误信息完全没提"权限类型"，只说语法错。

---

## 按症状反查

| 你看到的现象 | 先查这条 |
|---|---|
| 应用查询全崩，但建库脚本跑通了 | `[-2111] 无效的列名` + 引号策略 |
| 某个详情页打不开、报列名错 | 实体与 DDL 漂移（`[-2111]` 第三种成因） |
| 统计报表报错 | `不是 GROUP BY 表达式` / `[-2111]` 别名 |
| 导出功能返回 0 条且无报错 | `col != ''` 空串语义（**不是错误码问题**） |
| 建库时半数语句失败 | 引号 + 保留字 + `IDENTITY_INSERT` |
| 索引脚本失败 | `[-2007]` 部分索引 |
| 收集统计信息失败 | `[-2207]` / `[-7019]` |
| 连不上库 | `无效的模式名`（schema 大小写） |
| DDL 全部被拒 | STANDBY 模式 |

## 不报错但结果错的三类（比报错更危险）

| 现象 | 根因 | 检测方式 |
|---|---|---|
| 查询返回 0 行 | `col != ''` → 空串即 NULL | 双轨对比行数 |
| 分页总数对但数据重复/缺失 | 排序不稳定或 SQL 改写错 | 三页 id 集合交集检查 |
| 统计数值偏小 | `GROUP BY` 严格化时误用 `MAX()` 改变了语义 | MySQL vs DM8 数值逐项对比 |

**原则**：报错好修，静默错难查。所以双轨测试与数值对比是必须项，不是加分项。

## 参考

- `references/mysql-to-dm8-syntax-mapping.md`
- `references/mysql-to-dm8-function-mapping.md`
- `references/mysql-to-dm8-type-mapping.md`
- `references/dm8-instance-parameters.md`
- `fix-issue/` 各条目的「现象」节含原始日志
