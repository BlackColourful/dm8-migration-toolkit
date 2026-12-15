---
updated: 2026-12-03
stage: 4-dialect-adapt
---

# Stage 4 — 方言适配

**目标：把 MySQL 专有写法逐条改成 DM8 认可的形式，每条都有实测证据。**

## 4.1 先验证，再改写

纸面预案的通病是"看见 `LIMIT` 就改"，结果改出边界 bug。本阶段的规则：

> **`should` 级条目必须先在真实 DM8 上跑一遍原写法。跑通 → 不改，并在风险矩阵标注"实测通过"。跑不通 → 改写。**

实测推翻纸面结论的例子（真实工程）：

| 条目 | 纸面预案 | 实测结果 | 结论 |
|---|---|---|---|
| `LIMIT offset,count` | 必须改成 `LIMIT count OFFSET offset` | 全部形态通过（含绑定变量、子查询内） | **不改** |
| `REGEXP` | 必须改成 `REGEXP_LIKE` | `REGEXP_LIKE` 直接可用 | 改（这是一处真实必需） |
| `NOW()` | DM8 可用 | 在目标实例（`COMPATIBLE_MODE=0`）实测可用 | 改 `CURRENT_TIMESTAMP` 只是标准 SQL 偏好，**不是**兼容性要求 |
| `TO_DATE('9999-12-31','YYYY-MM-DD')` | 需改 | 通过 | **不改** |
| `CURRENT_TIMESTAMP` | 需验证 | 11 处可执行位置中 10 处已实测通过（`2026-11-24` 报告只记 10 处）、第 11 处 `OrderMgr.java:94` 在 `<commit>^` 上本就是 `NOW()`，是 `<commit>` 把它一并转成 `CURRENT_TIMESTAMP` 的（`git show <commit>` 可见 `NOW() > expected_end_date` → `CURRENT_TIMESTAMP > expected_end_date`），并非该提交新增的代码；未单测仅指它不在 `2026-11-24` §6.2 的 10 处样本内；其中 `StatisticsMapper.xml` 9 + `StatisticsMgr.java` 1 属已测的 10 处。原始命中 12 处，另 1 处 `Install/db/init_dm.sql:17` 是注释行不计 | **不改** |

一条原则：**能不改就不改**。每多改一处，就多一处引入 bug 的机会。

## 4.2 五组分类

改写建议按五组输出，每条标注证据状态。

> **五组按处置方式划分，不用裸字母命名。** 它们与扫描器的类目字母
> （A/B/C/D/E/K，见工具包根 `SKILL.md`「类目字母表」）不是同一坐标轴：
> 本节的「语法组」兼含扫描器 A 类与 D 类，「架构组」对应 E 类加方案决策。
> 早期版本写作「A 组~E 组」，字母与扫描器正好错位，已全部改为中文名。

### 配置组 — 驱动/URL/池/方言（Stage 2 已完成）

驱动、URL、池、方言。若 Stage 2 出口检查全过，本组无遗留。

### 函数组（必改）

| MySQL | DM8 | 改写要点 |
|---|---|---|
| `DATE_FORMAT(d,'%Y-%m-%d %H:%i:%s')` | `TO_CHAR(d,'YYYY-MM-DD HH24:MI:SS')` | 格式符完全不同，**不能照抄**：`%i`→`MI`、`%H`→`HH24`、`%s`→`SS`、`%Y`→`YYYY`、`%m`→`MM`、`%d`→`DD` |
| `STR_TO_DATE(s,'%Y-%m-%d')` | `TO_DATE(s,'YYYY-MM-DD')` | 同上 |
| `IFNULL(a,b)` | `NVL(a,b)` 或 `COALESCE(a,b)` | `COALESCE` 更标准 |
| `IF(c,a,b)` | `CASE WHEN c THEN a ELSE b END` | 或在 MyBatis 里用 `<if>` 拆语句 |
| `GROUP_CONCAT(x)` | `WM_CONCAT(x)`（逗号分隔）或 `LISTAGG(x,',') WITHIN GROUP (ORDER BY ...)` | 需要自定义分隔符/排序时用 `LISTAGG` |
| `FIND_IN_SET(x, list)` | `INSTR(','\|\|list\|\|',', ','\|\|x\|\|',') > 0` | 拼接逗号包边避免子串误匹配 |
| `SUBSTRING_INDEX(s,',',1)` | `SUBSTR(s,1,INSTR(s,',')-1)` | 无分隔符时 `INSTR` 返回 0，需处理边界 |
| `UNIX_TIMESTAMP(d)` | `DATEDIFF(SECOND,'1970-01-01 08:00:00',d)` | 起点须为本地时区 UTC 零点，否则静默差 8 小时 |
| `FROM_UNIXTIME(n)` | `DATEADD(SECOND,n,'1970-01-01 08:00:00')` | 同上，与上行起点一致 |
| `REGEXP` | `REGEXP_LIKE(col, pattern)` | DM8 无中缀 `REGEXP` 运算符形式 |
| `CONCAT(a,b)` | `a \|\| b` 或 `CONCAT(a,b)` | 两者通常可用，`\|\|` 更稳 |

**双引号字符串字面量（最隐蔽的一个）**：

```sql
-- MySQL：宽容，双引号当字符串
WHERE old_table = "workorderinfos"

-- DM8：双引号是标识符引用 → 报列不存在
WHERE old_table = 'workorderinfos'
```

**口径要写实，不要写"十几处"**：在被测工程上按下面的命令限定 `**/mapper/*.xml` 并排除 XML 属性行，
双引号字符串字面量为 **0 处**；若直接扫全部 `*.xml` 的 `=\s*"[^"]*"`，会命中 **417 行**，
但那是 `pom.xml` 的 `version=`/`namespace=` 等 XML 属性，不是 SQL。
同一个文件里 `tmp.old_table =` 折行到下一行的 `'manager_dept'` 是**单引号**，属正常写法，
不要误判成双引号问题（`old_table` 全部 16 处均为单引号或绑定参数）。

这类问题不会在 DDL 阶段暴露，只在上线后某条查询里报错——所以命中为 0 也要跑一遍留证。

扫描命令：

```bash
# 找 SQL 里的双引号字符串字面量（排除 XML 属性与 Java 字符串边界）
rg -n '=\s*"[^"]*"' --glob "*.xml" | rg -v '="[^"]*"\s' 
rg -n "concat\([^)]*\"%\"|'\s*\"[^\"]{1,20}\"\s*'" --glob "*.xml"
```

### 语法组（必改）

| MySQL | DM8 | 改写要点 |
|---|---|---|
| `` `col` `` 反引号 | 裸名（推荐）或 `"col"` | **见 4.3，不要全局替换成双引号** |
| `SELECT t.* ... GROUP BY t.id` | `SELECT DISTINCT t.*`（去掉 GROUP BY）或 `EXISTS` | 见 4.4 |
| `GROUP BY <别名>` | `GROUP BY <真实表达式>` | 见 4.4 |
| `GROUP BY <序号>` | `GROUP BY <真实表达式>` | 见 4.4 |
| 非聚合列不在 `GROUP BY` | 加入 `GROUP BY` 或用 `MAX()/MIN()` 包裹 | 见 4.4 |
| `col != ''` | `LENGTH(col) > 0` | DM8 中空串与 NULL 语义不同，`!= ''` 会静默漏行 |
| `ORDER BY col IS NULL DESC` | `ORDER BY CASE WHEN col IS NULL THEN 1 ELSE 0 END DESC` | 布尔表达式不能直接排序 |
| `ON DUPLICATE KEY UPDATE` | `MERGE INTO ... USING ... WHEN MATCHED THEN UPDATE ... WHEN NOT MATCHED THEN INSERT ...` | 无直接等价 |
| `REPLACE INTO` | `MERGE INTO` 或先 `DELETE` 再 `INSERT` | — |
| `INSERT IGNORE` | `MERGE INTO`（`WHEN NOT MATCHED THEN INSERT`） | — |
| 多表 `UPDATE t1 JOIN t2 SET` | `MERGE INTO` 或 `UPDATE ... WHERE EXISTS` | — |
| `UPDATE/DELETE ... LIMIT n` | 子查询限定主键集合 | DM8 的 DML 不带 `LIMIT` |
| `STRAIGHT_JOIN` / `USE INDEX` / `FORCE INDEX` | 删除 | 优化器提示机制不同 |

### 类型与保留字组（必改，牵连代码）

| 项 | 处置 |
|---|---|
| `AUTO_INCREMENT` | DDL 已改为 `IDENTITY(1,1)`（Stage 3） |
| 保留字列名 | **裸名优先**；撞语法错误才加引号，且代码同步加 |
| `TINYINT(1)` 布尔 | 实体侧确认映射类型 |
| 隐式转换 | **DM8 比 PG 宽松**，`int` 列与字符串参数比较通常可用；不要照 PG 加 `CAST`/`::TEXT` |
| 实体类型与列类型不匹配（如 `Integer` 对 `varchar(32)`） | 实测**双向隐式转换可用**（`MAX(varchar)` → `getInt()` 正常；`setInt(1)` 与 `setString("1")` 命中相同行）→ 不需改 |

类型与保留字组的关键判断：**DM8 的隐式转换是宽松的**。这一点与 PostgreSQL 相反，是照抄 PG 资料最容易造成无谓改动的地方。

### 架构组（需决策）

| 项 | 处置 |
|---|---|
| 存储过程 / 触发器 / EVENT | 不自动翻译。三选一：改写 / 逻辑上移到 Java / 放弃该功能。写入 `project-docs/decisions/` |
| 显式隔离级别 | 实测确认 DM8 下的行为，不要假设与 MySQL 一致 |
| `SELECT ... FOR UPDATE` | DM8 支持，确认锁粒度 |
| `LOCK IN SHARE MODE` | 需改写 |
| 全文检索 `MATCH ... AGAINST` | DM8 语法不同；搜索类建议迁到独立检索引擎 |

## 4.3 反引号处理（本阶段最容易造成返工的一条）

**错误做法**：全局把 `` `col` `` 替换为 `"col"`。

为什么错：在 `CASE_SENSITIVE=1` 的实例上，`"col"` 建出的是小写列，而代码裸名折叠为大写，两边对不上。实测这类"建库成功但库不可用"是最贵的返工。

**正确做法**，分三步：

```bash
# 1. 统计反引号分布
rg -c '`' --glob "*.xml" --glob "*.sql" --glob "*.java"

# 2. 找出反引号包的是不是保留了字
rg -o '`[A-Za-z_][A-Za-z0-9_]*`' --glob "*.xml" --glob "*.sql" | sort | uniq -c | sort -rn

# 3. 逐个判断：裸名可用的 → 直接删反引号；只有撞保留字的 → 加双引号
```

反引号绝大多数是普通列名（`status`、`type`、`create_time`），删掉即可；真正需要加引号的**只有表名 `user`**。`option` 不要加——实测裸名可用、加小写引号报 `[-2111]`。

同一份工程的引号清单必须与 DDL 的引号清单**完全一致**。若 DDL 里 `user` 加引号，代码侧凡是"裸写表名"的位置都要跟着加 `"user"`。

**本工程实测（勿照搬数字到别的工程）**：

| 位置 | 实测 |
|---|---|
| mapper XML 里 `"user"` | **0 处**（XML 没有直接写表名，走 `@TableName`） |
| 注解 | **1 处**：`user-center/src/main/java/com/example/app/DO/UserDO.java:24` 的 `@TableName("\"user\"")` |
| `@TableField` 带引号 | **0 处**（列名全部裸名，这是对的） |

所以核对方式不是"数到 18 处"，而是：

```bash
# 1) 列出 DDL 里所有带引号的标识符
rg -o '"[A-Za-z_]+"' Install/db/init_dm.sql | sort -u
# 2) 列出代码里所有带引号标识符，两边必须一一对应
rg -n '\\"' --glob '*.java' --glob '*.xml' .
```

**不要给字段加引号**：`option`/`status`/`type`/`level` 裸名可用，加了小写引号反而 `[-2111]`（见 `references/mysql-to-dm8-syntax-mapping.md` §2）。

**一致性核查脚本思路**：

```bash
# DDL 里的加引号列
rg -o '"[a-zA-Z_]+"' Install/db/init_dm.sql | sort -u
# 代码里的加引号列
rg -o '"[a-zA-Z_]+"' --glob "*.xml" | sort -u
```

两个集合必须相等。不相等就有对不上的风险。

## 4.4 GROUP BY 严格化（DM8 最集中的报错源）

DM8 的 `GROUP BY` 规则比 MySQL 严格得多。三类报错：

### 4.4.1 不能引用 SELECT 别名

```sql
-- 报：[-2111] 无效的列名[TIME_STR]
SELECT TO_CHAR(cr_time,'YYYY-MM') AS time_str, COUNT(*)
  FROM work_order GROUP BY time_str;

-- 正确：GROUP BY 真实表达式（ORDER BY 别名仍允许）
SELECT TO_CHAR(cr_time,'YYYY-MM') AS time_str, COUNT(*)
  FROM work_order GROUP BY TO_CHAR(cr_time,'YYYY-MM')
 ORDER BY time_str;
```

实测报错形式：`无效的列名[TIME_STR]`、`无效的列名[UNIT_ID]`、`无效的列名[DISTINCTFIELD]`。

### 4.4.2 不能按序号

```sql
GROUP BY 1   -- 报：不是 GROUP BY 表达式
```

### 4.4.3 非聚合列必须全部进 GROUP BY

```sql
-- 报：不是 GROUP BY 表达式
SELECT unit_id, unit_name, COUNT(*) FROM work_order GROUP BY unit_id;

-- 正确 A：把列加进 GROUP BY
SELECT unit_id, unit_name, COUNT(*) FROM work_order GROUP BY unit_id, unit_name;

-- 正确 B：若该列在组内唯一，用聚合包裹
SELECT unit_id, MAX(unit_name) AS unit_name, COUNT(*) FROM work_order GROUP BY unit_id;
```

选 A 还是 B：若 `unit_name` 与 `unit_id` 一对一则 A 更清晰且无额外开销；若不确定则 B 更安全（不会因数据异常报错）。

### 4.4.4 `SELECT t.* ... GROUP BY t.id`

```sql
-- 报错：非聚合列不在 GROUP BY
SELECT wo.* FROM work_order wo
  JOIN ... GROUP BY wo.id;

-- 正确 A：DISTINCT（推荐，语义等价于去重）
SELECT DISTINCT wo.* FROM work_order wo JOIN ...;

-- 正确 B：EXISTS（无 JOIN 膨胀时更清晰）
SELECT wo.* FROM work_order wo
 WHERE EXISTS (SELECT 1 FROM ... WHERE ... = wo.id);
```

**`DISTINCT` 的注意点**：`ORDER BY` 项必须在 `DISTINCT` 的结果列里，否则报 `ORDER BY项不在DISTINCT查询项中`。若排序列不在 `SELECT` 列表，需要把它加进 `SELECT` 或用 `EXISTS` 方案。

实测验证：`SELECT DISTINCT wo.*` 返回 2 行，与预期去重结果一致。

## 4.5 空串语义

MySQL 中 `''` 与 `NULL` 在某些比较下等价。DM8 / Oracle 语义里 `''` 就是 `NULL`，因此：

```sql
-- MySQL：能选出非空字符串行
WHERE remark != ''

-- DM8：'' 被当作 NULL，!= NULL 恒为 UNKNOWN → 静默返回 0 行
WHERE LENGTH(remark) > 0
```

**这是最危险的 bug 类型：不报错，只是结果少了。** 实测症状是"导出功能返回 0 条"，没有任何错误日志。

扫描：

```bash
rg -n "!=\s*''|<>\s*''|=\s*''" --glob "*.xml" --glob "*.java"
```

每一处都要改成 `LENGTH(col) > 0`（非空）或 `(col IS NULL OR LENGTH(col) = 0)`（空）。

## 4.6 布尔表达式排序

```sql
-- MySQL：布尔值可排序
ORDER BY action_time IS NULL DESC

-- DM8：报错
ORDER BY CASE WHEN action_time IS NULL THEN 1 ELSE 0 END DESC
```

两点容易写错：

1. **`ASC`/`DESC` 只能放在 `END` 之后**，不能写进 `THEN` 分支里——
   `CASE WHEN c THEN 1 DESC ELSE 0 END` 是语法错误。
2. 语义：`... THEN 1 ELSE 0 END DESC` 把 NULL 行排**前面**。若原意是 NULL 排后面，改 `ASC`。
   改之前先确认原 MySQL 语句到底要哪一种，别只看"能跑"。

## 4.7 双轨验证

每条改写后必须两轨都跑：

```bash
mvn -P integration-mysql-baseline test    # 确认没改坏语义
mvn -P integration-dm8 test               # 确认 DM8 上通过
```

**只跑目标库是不够的**：改写可能"DM8 通过但语义变了"，只有基线库对比才能发现。

对统计类 SQL，还要做**数值对比**：同一组输入下，MySQL 与 DM8 的返回行数、聚合值必须一致。差异要么是改写错误，要么是数据差异，两者都必须查清。

## 4.8 改写工作循环

每个改造点走一遍小闭环（用 `skills/work-cycle-auto`）：

1. 改码（一次只改一个类别，便于回滚）
2. 跑双轨测试
3. 通过 → commit（消息里带风险矩阵条目 ID）
4. 更新风险矩阵状态
5. 失败 → 回到 1，**不要连带改别的类别**

commit 消息模板：

```
fix(dm8): <类别> - <简短描述>

风险矩阵: R-1xx
改写: <原写法> → <新写法>
验证: integration-mysql-baseline ✅ / integration-dm8 ✅
```

## 4.9 出口检查

- [ ] 风险矩阵里没有 `未开始` / `已定位` 的条目（状态词表见 `../templates/risk-matrix-template.md`）
- [ ] 每条 `should` 条目都有"实测通过/失败"的证据记录
- [ ] 反引号已清零或全部转为有理由的引号，且与 DDL 引号清单一致
- [ ] `col != ''` 零命中
- [ ] `GROUP BY` 别名/序号零命中
- [ ] 双引号字符串字面量零命中
- [ ] 双轨测试全绿
- [ ] 统计类 SQL 有 MySQL vs DM8 的数值对比记录
- [ ] 每条 commit 可对应到风险矩阵条目

## 相关文档

- DM8 特性边界总览（标识符 / 分页 / DML / DDL / 字符串 / 日期 / 存储对象 / 框架层）：`../references/dm8-compatibility.md`
- 语法 / 函数 / 类型映射：`../references/mysql-to-dm8-syntax-mapping.md`、`../references/mysql-to-dm8-function-mapping.md`、`../references/mysql-to-dm8-type-mapping.md`
- 错误码速查：`../references/dm8-error-codes.md`

## 后续

→ Stage 5：`sop/stage-5-verify-deliver.md`
