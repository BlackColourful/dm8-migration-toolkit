---
updated: 2026-12-03
topic: MySQL → DM8 语法映射
---

# MySQL → DM8 语法映射

**图例**：✅ 实测通过（不用改）　⚠️ 需验证　❗ 必改　🚫 无等价写法　**行号引用均为写作时快照，见文末「行号锚点的脆性声明」**

## 一、标识符

### 1.1 大小写与引号（核心）

| 项 | MySQL | DM8 |
|---|---|---|
| 裸标识符折叠 | 取决于 `lower_case_table_names`，Linux 默认表名区分大小写 | **折叠为大写** |
| 引号内标识符 | 反引号，保留原样 | 双引号，保留原样 |
| 敏感开关 | — | 实例级 `CASE_SENSITIVE`，**建库后不可改** |

**推荐策略**：❌ 不使用引号，一律裸名 → DM8 折叠为大写 → 代码裸名同样折叠 → 一致。

```sql
-- 推荐
CREATE TABLE work_order (id BIGINT, status INT, ...);
SELECT status FROM work_order;   -- 都折叠成 STATUS，对得上

-- 危险：DDL 加引号，代码不加
CREATE TABLE work_order ("status" INT);   -- 建出小写 status
SELECT status FROM work_order;            -- 折叠成 STATUS → [-2111] 无效的列名[STATUS]
```

### 1.2 实测保留字边界

同一实例上实测（`CASE_SENSITIVE=1`）：

| 写法 | 结果 |
|---|---|
| `status` 裸名 | ✅ |
| `"status"` | ❌ 建库可能"过"，但应用裸名查询报 `[-2111]` |
| `"STATUS"` | ✅ 可用但无必要 |
| `user` 裸名 | ❌ `语法分析出错` |
| `"user"` | ✅ 必要（小写引号，与本工程 `@TableName("\"user\"")` 一致） |
| `option` 裸名 | ✅ 可用 |
| `"option"` | ❌ `[-2111]`，加引号反而失败 |
| `type` / `level` 裸名 | ✅ 可用 |

**结论**：只有裸名撞语法错误时才加引号（本工程唯一例子是表名 `user`），且加引号的清单必须与代码完全一致。**不要按"保留字列表"批量加引号**——那会一次错一片。

实测矩阵（成都实例，`CASE_SENSITIVE=1`，2026-11-25 与 2026-11-26 两轮）：

| 列名 | 裸名 | `"小写引号"` | `"大写引号"` |
|---|---|---|---|
| `status` | ✅ | ❌ `[-2111]` | ✅ 无必要 |
| `type` | ✅ | ❌ `[-2111]` | ✅ 无必要 |
| `option` | ✅ | ❌ `[-2111]` | ✅ 无必要 |
| `level` | ✅ | ❌ `[-2111]` | ✅ 无必要 |
| 表 `user` | ❌ `语法分析出错` | ✅ | ✅（但是另一张表） |

> **`option` 是最容易搞反的一个。** 它在 Oracle 保留字表里，直觉上"该加引号"，但 DM8 实测裸名 `option CLOB NULL` 建表成功、裸名查询正常；反而 `"option"`（小写引号）会在 `CASE_SENSITIVE=1` 实例上建出小写列，随后裸名 SQL 报 `[-2111] 无效的列名`。本工程 `Install/db/init_dm.sql:213` 就是裸写 `option CLOB NULL`，已实测通过。

历史上的错误做法是"把 `status`/`user`/`type`/`option`/`level` 全部加引号"，然后强制要求 `CASE_SENSITIVE=N`——但实例的 `CASE_SENSITIVE` 是 `1` 且不可改，于是建出的库不可用。

### 1.3 反引号

| MySQL | DM8 |
|---|---|
| `` `col` `` | 删掉反引号；仅保留字才改双引号 |

❗ **不要全局替换成双引号。** 见 1.1。

反引号绝大多数是普通列名，删掉即可。**不要预先假设有多少处需要改引号**——用扫描器统计，再逐条确认：

```bash
python -I ~/.zcode/skills/dm8-migration-toolkit/scripts/dm8_scan.py \
    <工程目录> --tracked-only -o <输出目录>
```

⚠️ **必须用绝对路径**。这个脚本装在工具包里、不在被改造的工程里；写成相对路径 `scripts/dm8_scan.py` 只在**站在工具包根目录**时才找得到。在本工程根目录下执行会直接失败：实测 `rc=2`，报错原文为 "can't open file '<工程目录>/scripts/dm8_scan.py'"（按这个串能搜到，不是转述）。上式的 `~` 由 shell 展开，所以与 cwd 无关——两个目录下均实测 `rc=0`。

本工程实测分布：`Install/db/init.sql`（MySQL 原件）684 个反引号字符 = **342 对**；改造后带引号的标识符**只剩表名 `"user"`**，全部位置如下（2026-12-04 首次复核，2026-12-07 补入第 9 行）：

| 文件 | 行 | 语句 |
|---|---|---|
| `Install/db/init_dm.sql` | 309 | `DROP TABLE IF EXISTS "user"` |
| `Install/db/init_dm.sql` | 311 | `CREATE TABLE "user"` |
| `Install/db/init_dm.sql` | 463 | `LEFT JOIN "user" u` |
| `Install/db/dameng_indexes.sql` | 272 | `CREATE UNIQUE INDEX ... ON "user"` |
| `Install/db/dameng_indexes.sql` | 274 | `CREATE INDEX ... ON "user"` |
| `Install/db/dameng_indexes.sql` | 277 | `CREATE INDEX ... ON "user"` |
| `Install/db/dameng_index_monitor.sql` | 130 | `SF_ANALYZE_TABLE('"user"', 1)`（此句本身要改，见 dm8-005） |
| `user-center/.../UserDO.java` | 24 | `@TableName("\"user\"")`（MyBatis-Plus 表名映射） |
| `user-center/.../UserMapper.java` | 15 | `" select * from \"user\" t "`（`@Select` 里的 SQL 串，**运行时真的发到数据库**） |

即 **7 个 SQL 可执行位置 + 2 处 Java 代码**（1 处 `@TableName` 注解、1 处 `@Select` 注解内的 SQL 串）。

**复算要两条命令**：SQL 里的引号是裸的，Java 字符串里的引号在源码中是转义写法（`\"`），单条 `rg` 只能抓到其中一种形态：

```bash
# 形式一：SQL 中的双引号标识符 —— 本表前 7 行（再剔掉 3 行注释）
rg -n '"user"' --glob '*.sql' . | grep -v ': *--'
# 形式二：Java 字符串字面量里的转义写法 —— 本表后 2 行
rg -n '\\"user\\"' --glob '*.java' .
```

> **这里历史上只写了形式一那条**，于是 `UserMapper.java` 整行漏掉，“7 个 SQL + 1 处 Java 注解”的总数也跟着少 1。教训是：**一条 `rg` 抓不到两种字面形态时，不能把它的输出当成全集**——先枚举字面形态，逐形态给命令，最后取并集。

另有 3 行**注释**提到 `"user"`（`init_dm.sql:12`、`dameng_indexes.sql:23`、`:335`），不计；`Search/Search-Web/.../SearchController.java:76` 的 `@RequestMapping(value = "user")` 是 **URL 路径、不是表名**，也不计。

单引号形式 `'user'` 属于**另一类，不需要改、也不能改成双引号**：它出现在 `USER_TABLES.TABLE_NAME IN (..., 'user', ...)`（`dameng_index_monitor.sql:24`、`:43`）和 `DBMS_STATS.GATHER_TABLE_STATS(..., 'user', ...)`（`dameng_indexes.sql:344`）里，是**目录视图与存储过程的数据值**，不是 SQL 标识符——必须小写单引号，传 `"user"` 或 `USER` 都会报无效的表名（`dameng_indexes.sql:335` 那条注释讲的正是这件事）。

`mapper` XML 里 **0 处**（XML 不直接写表名，走 `@TableName`）；`@TableField` 传**带引号的标量名** **0 处**（列名全部裸名，这是对的；复算 `rg -n '@TableField\("\\"' --glob '*.java' .` 输出为空）。

## 二、查询与分页

| 项 | MySQL | DM8 | 判定 |
|---|---|---|---|
| `LIMIT n` | 支持 | 支持 | ✅ 不改 |
| `LIMIT offset, count` | 支持 | **支持** | ✅ 不改 |
| `LIMIT ?`（绑定变量） | 支持 | **支持** | ✅ 不改 |
| 子查询内 `LIMIT` | 支持 | **支持** | ✅ 不改 |
| MyBatis-Plus 分页 | `LIMIT` | `ROWNUM` 两层包裹 | 自动，无需手改 |
| `ROWNUM` 手写 | 不适用 | 支持 | 手写分页可用 |

MyBatis-Plus 在 DM8 上生成的分页 SQL（实测）：

```sql
SELECT * FROM (
  SELECT TMP.*, ROWNUM ROW_ID FROM (
    <原查询>
  ) TMP WHERE ROWNUM <= ?
) WHERE ROW_ID > ?
```

**注意**：分页走 `ROWNUM` 而非 `LIMIT`。所以"手写 SQL 里的 `LIMIT`"和"插件分页"互不干扰，可以共存。

⚠️ 这是本工具包与多数纸面资料冲突最明显的一处。纸面资料普遍要求改 `LIMIT offset,count` 为 `LIMIT count OFFSET offset`，实测**不需要**。

### 2.1 其他查询语法

| MySQL | DM8 | 判定 |
|---|---|---|
| `SELECT ... FROM DUAL` | 支持 | ✅ |
| `SELECT 1`（无 FROM） | ⚠️ 需验证，建议写 `FROM DUAL` | — |
| `UNION` / `UNION ALL` | 支持 | ✅ |
| 窗口函数 `ROW_NUMBER() OVER` | 支持 | ✅ |
| `WITH` CTE | 支持 | ✅ |
| `EXISTS` / `IN` 子查询 | 支持 | ✅ |

## 三、GROUP BY 与聚合

### 3.1 GROUP BY 严格化（必改）

| MySQL 宽容写法 | DM8 |
|---|---|
| `GROUP BY <SELECT 别名>` | ❗ 报 `[-2111] 无效的列名[别名]` |
| `GROUP BY <列序号>` | ❗ 报 `不是 GROUP BY 表达式` |
| 非聚合列不在 `GROUP BY` | ❗ 报 `不是 GROUP BY 表达式` |
| `SELECT t.* ... GROUP BY t.id` | ❗ 非法 |
| `ORDER BY <别名>` | ✅ 允许 |

改写方式：

```sql
-- 别名 → 真实表达式
SELECT TO_CHAR(cr_time,'YYYY-MM') AS time_str, COUNT(*)
  FROM work_order
 GROUP BY TO_CHAR(cr_time,'YYYY-MM')
 ORDER BY time_str;                       -- ORDER BY 别名可以

-- 严格分组：加列
SELECT unit_id, unit_name, COUNT(*)
  FROM work_order GROUP BY unit_id, unit_name;

-- 严格分组：聚合包裹（组内唯一时）
SELECT unit_id, MAX(unit_name) AS unit_name, COUNT(*)
  FROM work_order GROUP BY unit_id;

-- SELECT t.* + GROUP BY 主键
-- 改法一：DISTINCT（推荐）
SELECT DISTINCT wo.* FROM work_order wo JOIN ... ;
-- 改法二：EXISTS
SELECT wo.* FROM work_order wo
 WHERE EXISTS (SELECT 1 FROM ... WHERE ... = wo.id);
```

`DISTINCT` 的约束：`ORDER BY` 项必须在 `DISTINCT` 投影里，否则报 `ORDER BY项不在DISTINCT查询项中`。

### 3.2 聚合函数

| MySQL | DM8 | 判定 |
|---|---|---|
| `COUNT(*)` / `COUNT(1)` / `COUNT(col)` | 支持 | ✅ |
| `SUM` / `AVG` / `MAX` / `MIN` | 支持 | ✅ |
| `GROUP_CONCAT(x)` | `WM_CONCAT(x)` 或 `LISTAGG(x,',') WITHIN GROUP (ORDER BY ...)` | ❗ |
| `GROUP_CONCAT(DISTINCT x)` | `LISTAGG(DISTINCT x, ',') WITHIN GROUP (ORDER BY x)` | ❗ |
| `STDDEV` / `VARIANCE` | 支持 | ⚠️ 需验证 |

选 `WM_CONCAT` 还是 `LISTAGG`：默认逗号分隔、无排序需求 → `WM_CONCAT`；需要自定义分隔符或排序 → `LISTAGG`。

### 3.3 HAVING

| MySQL | DM8 |
|---|---|
| `HAVING <聚合条件>` | ✅ |
| `HAVING <别名>` | ⚠️ 实测视版本，建议改用聚合表达式 |

## 四、DML

| MySQL | DM8 | 改写 |
|---|---|---|
| `INSERT INTO t VALUES (...)` | 支持，但 ❗ `IDENTITY` 列不可省略列名 | 显式列名 |
| `INSERT ... ON DUPLICATE KEY UPDATE` | 🚫 | `MERGE INTO` |
| `REPLACE INTO` | 🚫 | `MERGE INTO` 或 `DELETE`+`INSERT` |
| `INSERT IGNORE` | 🚫 | `MERGE INTO ... WHEN NOT MATCHED THEN INSERT` |
| `UPDATE t1 JOIN t2 SET ...` | 🚫 | `MERGE INTO` 或 `UPDATE ... WHERE EXISTS (...)` |
| `UPDATE ... LIMIT n` | 🚫 | 子查询限定主键 |
| `DELETE ... LIMIT n` | 🚫 | 子查询限定主键 |
| `TRUNCATE TABLE` | ✅ | — |
| 多行 `INSERT ... VALUES (...),(...)` | ✅ | — |

### 4.1 MERGE INTO 模板

```sql
MERGE INTO work_order_type t
USING (SELECT #{id} AS id, #{name} AS name FROM DUAL) s
ON (t.id = s.id)
WHEN MATCHED THEN UPDATE SET t.name = s.name
WHEN NOT MATCHED THEN INSERT (id, name) VALUES (s.id, s.name);
```

注意：`USING` 后需要有结果集，单行常量用 `FROM DUAL`。

### 4.2 DELETE/UPDATE 带 LIMIT 的改写

```sql
-- MySQL
DELETE FROM opr_record WHERE cr_time < '2020-01-01' LIMIT 1000;

-- DM8
DELETE FROM opr_record
 WHERE id IN (SELECT id FROM opr_record WHERE cr_time < '2020-01-01' AND ROWNUM <= 1000);
```

## 五、字符串与比较

| MySQL | DM8 | 判定 |
|---|---|---|
| `'a' \|\| 'b'` | 支持 | ✅ |
| `CONCAT(a,b,c)` | 支持 | ✅ |
| `col != ''` | ❗ 空串即 NULL，恒为 UNKNOWN | 改 `LENGTH(col) > 0` |
| `col = ''` | ❗ 同上 | 改 `col IS NULL` 或加 `LENGTH` 判断 |
| `LIKE '%中文%'` | 支持 | ✅ |
| `LIKE` 转义 `\%` | ⚠️ 需验证 `ESCAPE` 子句 | — |
| `INSTR(s, sub)` | 支持 | ✅ |
| `SUBSTRING(s, pos, len)` | 支持（`SUBSTR` 同义） | ✅ |
| `LEFT(s,n)` / `RIGHT(s,n)` | 支持 | ✅ |
| `TRIM` / `LTRIM` / `RTRIM` | 支持 | ✅ |
| `UPPER` / `LOWER` | 支持 | ✅ |
| `LENGTH(s)` | 支持（字符数语义需确认） | ⚠️ |
| `CHAR_LENGTH` | 支持 | ⚠️ |
| `REPLACE` | 支持 | ✅ |
| `REGEXP` 中缀 | ❗ | `REGEXP_LIKE(col, pat)` |
| `RLIKE` | ❗ | `REGEXP_LIKE` |

### 5.1 双引号字符串字面量（必查）

```sql
-- MySQL 宽容：双引号当字符串
WHERE table_name = "workorderinfos"

-- DM8：双引号是标识符
WHERE table_name = 'workorderinfos'
```

扫描：

```bash
# 只看 mapper 目录，且排除 XML 属性行（行首是 < 的）
rg -n '=\s*"[^"]*"' --glob '**/mapper/*.xml' \
  | rg -v ':\s*<' | rg -v '="[^"]*"\s*[a-zA-Z:-]+=' 
```

**实测口径（勿照抄"十几处"这类模糊数）**：在被测工程上用上面这条命令跑，
`**/mapper/*.xml` 内得到 **4 行**，全部是 MyBatis 标签属性而不是 SQL 字符串字面量：
`OrderMapper.xml:29`（`<include refid="queryOrderId">`）与
`OprRecordMapper.xml:14` / `:29` / `:31`（`<if test="...">`）。这两类之所以没被
`rg -v ':\s*<'` 摘掉，是因为标签不在行首、而在行中间，行首仍是普通 SQL 文本。
直接对所有 `*.xml` 跑 `=\s*"[^"]*"` 会得到 **417 行**，但其中绝大多数是 `pom.xml` 的
`version="..."` 与 `namespace="..."` 这类 **XML 属性**。两类数差异极大，所以必须限定目录，
再人工确认剩下的 4 行是不是 SQL——**"零命中"不能直接写，得把 4 行逐个点名**。

这类字面量的一些变体（`LIKE "%x%"`、`CONCAT('%', "x")`）需第二、三条命令补扫。

### 5.2 FIND_IN_SET 改写

```sql
-- MySQL
WHERE FIND_IN_SET(#{id}, unit_type)

-- DM8：逗号包边避免子串误匹配
WHERE INSTR(',' || unit_type || ',', ',' || #{id} || ',') > 0
```

包边的必要性：`unit_type = '12,3'` 查 `2` 时，`INSTR('12,3','2')` 会误中；包边后 `,12,3,` 查 `,2,` 正确不中。

## 六、日期时间

| MySQL | DM8 | 判定 |
|---|---|---|
| `NOW()` | 可用，但 ❗ 建议改 `CURRENT_TIMESTAMP` | 标准 SQL，不依赖兼容参数 |
| `SYSDATE` | 支持 | ✅ |
| `CURRENT_TIMESTAMP` | ✅ 10 处已实测通过（`2026-11-24` 报告只记 10 处）、第 11 处 `OrderMgr.java:94` 在 `<commit>^` 上本就是 `NOW()`，是 `<commit>` 把它一并转成 `CURRENT_TIMESTAMP` 的（`git show <commit>` 可见 `NOW() > expected_end_date` → `CURRENT_TIMESTAMP > expected_end_date`），并非该提交新增的代码；未单测仅指它不在 `2026-11-24` §6.2 的 10 处样本内（原始命中 12，1 处为注释） | 不改 |
| `CURDATE()` | `CURRENT_DATE` | ❗ |
| `DATE_FORMAT(d,'%Y-%m-%d')` | `TO_CHAR(d,'YYYY-MM-DD')` | ❗ 格式符不同 |
| `STR_TO_DATE(s,'%Y-%m-%d')` | `TO_DATE(s,'YYYY-MM-DD')` | ❗ |
| `TO_DATE('9999-12-31','YYYY-MM-DD')` | ✅ 实测通过 | 不改 |
| `DATEDIFF(a,b)` | `DATEDIFF(day, a, b)` 需确认参数形式 | ⚠️ |
| `DATE_ADD(d, INTERVAL 1 DAY)` | `DATEADD(DAY, 1, d)` | ❗ |
| `DATE_SUB` | `DATEADD(DAY, -1, d)` | ❗ |
| `UNIX_TIMESTAMP(d)` | `DATEDIFF(SECOND, <epoch>, d)`，`<epoch>` 见 **§6.1.1** | ❗ |
| `UNIX_TIMESTAMP()`（**零参**） | 没有等价写法，改 `DATEDIFF(SECOND, <epoch>, CURRENT_TIMESTAMP)`；`<epoch>` 同上。❗ **别把单参形态照抄过来**：`DATEDIFF(SECOND,<epoch>)` 少一个参数会直接报错 | ❗ |
| `FROM_UNIXTIME(n)` | `DATEADD(SECOND,n,'1970-01-01 08:00:00')` | ❗ |
| `FROM_UNIXTIME(n, fmt)`（**两参**） | `TO_CHAR(DATEADD(SECOND, n, <epoch>), <fmt>)`，`<epoch>` 见 **§6.1.1**；`<fmt>` 必须按 **§6.1** 换算成 DM8 格式串 | ❗ |
| `EXTRACT(YEAR FROM d)` | 支持 | ✅ |
| `ORDER BY col IS NULL DESC` | ❗ 布尔不可排序 | 改 `CASE WHEN` |

### 6.1 格式符对照（必背，写错不报错只是结果错）

| MySQL | DM8 | 含义 |
|---|---|---|
| `%Y` | `YYYY` | 四位年 |
| `%y` | `YY` | 两位年 |
| `%m` | `MM` | 月 |
| `%d` | `DD` | 日 |
| `%H` | `HH24` | 24 小时 |
| `%h` | `HH12` / `HH` | 12 小时 |
| `%i` | `MI` | 分 |
| `%s` | `SS` | 秒 |
| `%f` | `FF` | 微秒 |
| `%W` | `DAY` | 星期名 |
| `%w` | `D` | 星期数字 |
| `%M` | `MONTH` | 月名 |
| `%j` | `DDD` | 年内第几天 |

**格式符写错是"不报错但结果错"的典型**：`%i` 写成 `%I` 之类不会报错，只会输出错误的时间串。

### 6.1.1 `UNIX_TIMESTAMP` 的 epoch 起点（静默差 8 小时）

`UNIX_TIMESTAMP(d)` 返回的是 **UTC 纪元秒**（1970-01-01 00:00:00 UTC）。
DM8 的 `DATEDIFF` 按**本地时区**解释两个日期串，所以起点必须写成本地时区对应的
那一刻，否则结果整体偏移。东八区（Asia/Shanghai）下有两种正确写法：

```sql
-- 写法一：起点写成本地 08:00（= UTC 00:00）
DATEDIFF(SECOND, '1970-01-01 08:00:00', d)

-- 写法二：起点用 UTC 再按会话时区校正（可移植，不写死 8 小时）
DATEDIFF(SECOND, '1970-01-01 00:00:00', d) + 8 * 3600
-- 注意：写法二整体仍是 8 小时偏移，不是"漏掉偏移"；两者结果相同。
```

**这两种在东八区等价；写 `'1970-01-01'` 而不加偏移会少 8 小时**，且不报错。

> 本节编号 §6.1.1 而非 §6.2.x，是因为它属于"函数/格式符"这一组，而 §6.2 是布尔排序，
> 编号必须单调递增，不能让 6.2.1 排在 6.2 前面。

**全包统一口径**：`UNIX_TIMESTAMP` / `FROM_UNIXTIME` 一律以东八区 `'1970-01-01 08:00:00'` 为起点。
涉及 `docs/references/mysql-to-dm8-function-mapping.md`、`docs/sop/stage-4-dialect-adapt.md`、
`skills/db-migration-dialect-rewrite/SKILL.md` 与本文件（本文件有 §6.1.1 说明与 「六、日期时间」对照表里的 `FROM_UNIXTIME(n)` 映射行），
**实测共 9 条映射表达式，其中 8 条以 `08:00:00` 为起点**（function-mapping `:128`–`:129`、本文件「六、日期时间」对照表里的 `FROM_UNIXTIME(n)` 映射行与 本节下方的「写法一」代码块、stage-4 `:52`–`:53`、dialect-rewrite `:84`–`:85`）；**第 9 条是本节标注的等价变体** `DATEDIFF(SECOND,'1970-01-01 00:00:00', d) + 8 * 3600`（东八区下与 `08:00:00` 等价）。该变体在本文件里**物理出现 2 次**——本节「写法二」那行代码、以及**本句**对它的引述，所以按行数 grep 会得到 **10**（多出的那行就是这句话自己）。数数的时候认“条”不认“行”。

复算命令（**限定映射表达式，且不排除任何文件**）：

```bash
# 只抓 DATEDIFF/DATEADD 起点的式子；第二个 grep 剔掉 8 条 08:00:00 正确写法，第三个剔掉 2 行 +8h 等价变体（本节「写法二」代码行 + 本节说明句的引述）；剩下的就是真漏网
grep -rn '1970-01-01' --include='*.md' . \
  | grep -E 'DATEDIFF|DATEADD' \
  | grep -v '1970-01-01 08:00:00' \
  | grep -v '+ 8 \* 3600'
```

期望：输出为空（实测为空；命中 8 行 `08:00:00` 被第二个 `grep -v` 排除，另 2 行 `+ 8 * 3600` 被第三个 `grep -v` 排除；这 10 行对应 **9 条**表达式，差的 1 条是同一变体在代码块与正文各出现 1 次）。

> **早期版本这条命令写错过，两个缺陷都值得记住**：
> 1. 末尾 `| grep -v 'syntax-mapping'` 把**定义规则的这个文件整个排除**，而它自己就含要查的映射行（本文件「六、日期时间」对照表的 `FROM_UNIXTIME` 映射行与本节「写法一」代码块）——映射表退化成裸写法时这条自检**抓不到**。
> 2. 那时写"共 6 行"，实际是 **9 条**（8 条 `08:00:00` + 1 条 `+8*3600` 等价变体），少数了本文件内的 3 条。（本轮收口时曾误数为 10——把本节说明句自己引述的变体也算成了 1 行；数“条”不数“行”就不会错。）
> 自检命令不能排除"规则所在文件"，否则等于给自己开豁免。

> 判断依据不是"哪个看起来对"，而是拿一个已知时刻核对：
> `UNIX_TIMESTAMP('2020-01-01 00:00:00')`（**东八区本地时间**）应为 `1577808000`。
> 改完必须用这个数校验，不能只看 SQL 跑通。
>
> ⚠️ **这个常量很容易写错，写错了比不写更糟**：`1577836800` 是同一时刻的 **UTC** 值，两者差整整 **28800** 秒（8 小时）。若把它当成东八区基准去校验，会把**正确的** `'1970-01-01 08:00:00'` 实现判成错，进而被调成差 8 小时的错值。
> 三行都能复算（`python -I`）：
>
> ```python
> import datetime as dt
> tz8 = dt.timezone(dt.timedelta(hours=8))
> int(dt.datetime(2020, 1, 1, tzinfo=tz8).timestamp())          # 1577808000  ← 正确基准
> int(dt.datetime(2020, 1, 1, tzinfo=dt.timezone.utc).timestamp())  # 1577836800  ← UTC，别当基准
> int((dt.datetime(2020, 1, 1) - dt.datetime(1970, 1, 1, 8)).total_seconds())  # 1577808000  ← DATEDIFF 口径
> ```

### 6.2 布尔排序改写

```sql
-- MySQL
ORDER BY action_time IS NULL DESC

-- DM8
ORDER BY CASE WHEN action_time IS NULL THEN 1 ELSE 0 END DESC
```

语义确认：这个写法把 NULL 行排在**前面**（1 排在前，DESC）。若原意是 NULL 排后面，用 `ASC`。

## 七、NULL 处理

| MySQL | DM8 |
|---|---|
| `IFNULL(a,b)` | `NVL(a,b)` / `COALESCE(a,b)` |
| `NULLIF(a,b)` | ✅ 支持 |
| `COALESCE` | ✅ 支持 |
| `ISNULL(a)` | `a IS NULL` |
| 空串与 NULL 等价 | **等价**（Oracle 语义），与 MySQL 不同 |

## 八、条件表达式

| MySQL | DM8 |
|---|---|
| `IF(c,a,b)` | `CASE WHEN c THEN a ELSE b END` |
| `CASE WHEN ... THEN ... END` | ✅ 支持 |
| `IF(cond, 1, 0)` 在 `SELECT` 里 | 同 `CASE` |

MyBatis 里更好的做法：用 `<if>` 把 SQL 整段拆开，避免在 SQL 里写条件函数。

## 九、DDL

| MySQL | DM8 | 判定 |
|---|---|---|
| `AUTO_INCREMENT` | `IDENTITY(1,1)` | ❗ |
| `ENGINE=InnoDB` | 删除 | ❗ |
| `DEFAULT CHARSET=utf8mb4` | 删除 | ❗ |
| `COLLATE=utf8mb4_general_ci` | 删除 | ❗ |
| `UNSIGNED` | 删除，必要时升类型 | ❗ |
| `TINYINT(1)` 布尔 | `TINYINT` / `BIT` 需确认 ORM | ⚠️ |
| `DOUBLE(M,D)` | `DECIMAL(M,D)` | ❗ |
| `LONGBLOB` | `IMAGE` | ❗ |
| `LONGTEXT` | `CLOB` | ❗ |
| `ON UPDATE CURRENT_TIMESTAMP` | 🚫 需触发器 | ❗ |
| `CREATE TABLE ... LIKE ...` | 🚫 不支持 | ❗ |
| `CREATE INDEX ... WHERE ...` | 🚫 部分索引不支持 | ❗ |
| `CREATE INDEX IF NOT EXISTS` | 🚫 不支持 | ❗ |
| `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` | 🚫 不支持 | ❗ |
| `ADD CONSTRAINT IF NOT EXISTS` | 🚫 不支持 | ❗ |
| `CREATE OR REPLACE VIEW` | ✅ 支持 | — |
| `DROP TABLE IF EXISTS` | ✅ 支持 | — |
| `DROP VIEW IF EXISTS` | ✅ 支持 | — |
| `COMMENT ON COLUMN` | ✅ 支持（MySQL 的行内 `COMMENT` 需拆分） | ⚠️ |
| `CREATE SEQUENCE` | ✅ 支持 | — |

### 9.1 幂等 DDL 的写法（DM8 无 `IF NOT EXISTS`）

```sql
-- 不支持
CREATE INDEX IF NOT EXISTS idx_x ON t(c);
ALTER TABLE t ADD COLUMN IF NOT EXISTS c INT;

-- 变通：先查再建（PL/SQL 块），或"先 DROP IF EXISTS 再 ADD"
DROP INDEX IF EXISTS idx_x;
CREATE INDEX idx_x ON t(c);
-- ⚠️ `DROP INDEX IF EXISTS` 本工程**未单独实测**。已实测的是
-- `DROP TABLE IF EXISTS` / `DROP VIEW IF EXISTS` 通过（见 §9 上表），
-- 索引这一条属于"同族推断"。用之前先跑一次；不通就走下面的 PL/SQL 判断。

ALTER TABLE t DROP COLUMN c;   -- 危险：会丢数据
ALTER TABLE t ADD COLUMN c INT;
```

`ALTER TABLE DROP COLUMN` 会丢数据，**不要**用它做幂等。生产脚本里应改用 PL/SQL 判断：

```sql
DECLARE v INT;
BEGIN
  SELECT COUNT(*) INTO v FROM ALL_TAB_COLUMNS
   WHERE OWNER = SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())
     AND TABLE_NAME = 'T' AND COLUMN_NAME = 'C';
  IF v = 0 THEN
    EXECUTE IMMEDIATE 'ALTER TABLE t ADD COLUMN c INT';
  END IF;
END;
/
```

## 十、不支持 / 需方案

| 特性 | 状态 | 方案 |
|---|---|---|
| 部分索引 | 🚫 | 完整索引 / 物化列 |
| 前缀索引（`KEY(col(10))`） | 🚫 | 完整列索引，或函数索引 |
| `MATCH ... AGAINST` 全文 | 语法不同 | 迁独立检索引擎 |
| 存储过程（MySQL 方言） | 需重写 | 三选一：改 PL/SQL / 上移 Java / 放弃 |
| `EVENT` 定时任务 | 🚫 | 迁外部调度（如 XXL-Job） |
| `JSON_EXTRACT` / `->>` | 部分支持 | 需实测；复杂场景用应用层 |
| `GROUP_CONCAT` 的 `SEPARATOR` | 🚫 | `LISTAGG(x, 'sep')` |

## 十一、需要"先测后改"的完整清单

这些**不要**凭资料改，先跑原写法：

- `LIMIT` 全部形态
- `REGEXP_LIKE`
- `CURRENT_TIMESTAMP` / `NOW()`
- `TO_DATE` / `TO_CHAR`
- 隐式类型转换（`int` 列 vs 字符串参数）
- `GROUP BY` 带 `HAVING` 别名
- `CONCAT` / `||`
- `LENGTH` 的字符/字节语义
- 窗口函数
- `MERGE INTO` 的 `USING` 子句形态

实测表明这批条目里**多数不用改**。无谓改写会引入新 bug。

## 参考

- `references/mysql-to-dm8-function-mapping.md`
- `references/mysql-to-dm8-type-mapping.md`
- `references/dm8-error-codes.md`
- `references/dm8-instance-parameters.md`

> **行号锚点的脆性声明**：本文凡写成 `init_dm.sql:213`、`OrderMgr.java:94` 这种 `文件:行号` 的引用，**只对应本文写作时的源文件版本**，是便于定位的快照，**不是可跨版本依靠的稳定坐标**。源文件一改（哪怕只在上面插一行），后面的行号就整体漂移，这是行号引用的固有脆性，不是文档出错。复核时请**按行号旁边那句描述的内容去匹配**（如「`option CLOB NULL`」「建索引那段 `CREATE INDEX`」），而不是直接 `sed -n` 那一行；万一对不上，先用 `grep -n` 按那句描述重新定位，再判断是“行号漂移”还是“内容真变了”。同一道理在《达梦DM8迁移实施计划》§3.5 已经论过“跨版本对行号必错”，此处同样适用。
