---
updated: 2026-12-03
topic: MySQL → DM8 函数映射
---

# MySQL → DM8 函数映射

**图例**：✅ 实测通过　⚠️ 需验证　❗ 必改　🚫 无等价

## 一、字符串函数

| MySQL | DM8 | 判定 | 说明 |
|---|---|---|---|
| `CONCAT(a,b,...)` | `CONCAT(a,b,...)` | ✅ | 也可用 `a \|\| b` |
| `CONCAT_WS(sep, a, b)` | `CONCAT_WS` 需验证；`a \|\| sep \|\| b` | ⚠️ | 手写拼接更稳 |
| `LENGTH(s)` | `LENGTH(s)` | ✅ | 字节/字符语义需按实例 `LENGTH_IN_CHAR` 确认 |
| `CHAR_LENGTH(s)` | `CHAR_LENGTH(s)` | ⚠️ | — |
| `SUBSTRING(s,p,l)` | `SUBSTR(s,p,l)` | ✅ | `SUBSTRING` 也多可用 |
| `SUBSTRING_INDEX(s,sep,n)` | 手写 `SUBSTR`+`INSTR` | ❗ | 见 §1.1 |
| `LEFT(s,n)` / `RIGHT(s,n)` | 同名 | ✅ | — |
| `LOCATE(sub,s)` | `INSTR(s,sub)` | ❗ | **参数顺序相反** |
| `INSTR(s,sub)` | `INSTR(s,sub)` | ✅ | — |
| `TRIM` / `LTRIM` / `RTRIM` | 同名 | ✅ | — |
| `UPPER` / `LOWER` | 同名 | ✅ | — |
| `REPLACE(s,a,b)` | 同名 | ✅ | — |
| `LPAD` / `RPAD` | 同名 | ✅ | — |
| `REPEAT` / `REVERSE` | 同名 | ✅ | — |
| `ASCII` / `CHAR` | 同名 | ⚠️ | — |
| `MD5(s)` | `HASH('MD5', s)` 或 `SF_MD5` | ⚠️ | 需实测本实例可用形式 |
| `FORMAT(x,n)` | `TO_CHAR(x,'FM999999990.00')` | ❗ | — |
| `REGEXP` / `RLIKE` | `REGEXP_LIKE(col,pat)` | ❗ | 实测通过 |
| `FIND_IN_SET(x,list)` | `INSTR(','\|\|list\|\|',', ','\|\|x\|\|',') > 0` | ❗ | 见 §1.2 |

### 1.1 SUBSTRING_INDEX

```sql
-- MySQL：取第一个逗号前的部分
SUBSTRING_INDEX(s, ',', 1)

-- DM8
CASE WHEN INSTR(s, ',') = 0 THEN s
     ELSE SUBSTR(s, 1, INSTR(s, ',') - 1) END
```

必须处理**无分隔符**的边界：`INSTR` 返回 0 时 `SUBSTR(s,1,-1)` 行为不确定。加 `CASE` 或 `DECODE` 保护。

取最后一段（MySQL `SUBSTRING_INDEX(s,',',-1)`）更麻烦，建议上移到 Java 层。

### 1.2 FIND_IN_SET

```sql
-- MySQL
FIND_IN_SET(#{id}, unit_type) > 0

-- DM8：两端包逗号，避免子串误命中
INSTR(',' || unit_type || ',', ',' || #{id} || ',') > 0
```

反例说明必要性：`unit_type='12,3'`，查 `id=2`。不包边时 `INSTR('12,3','2')=2 > 0` 误命中；包边后 `INSTR(',12,3,', ',2,')=0` 正确不命中。

NULL 处理：`unit_type` 为 NULL 时整个表达式为 NULL，`NULL > 0` 是 UNKNOWN → 该行不返回。若 MySQL 版本里 NULL 行的行为不同，需要补 `OR unit_type IS NULL`。

### 1.3 LOCATE 参数顺序

```sql
-- MySQL：LOCATE(子串, 字符串)
LOCATE('abc', col)

-- DM8：INSTR(字符串, 子串)  ← 顺序相反
INSTR(col, 'abc')
```

这是**静默错**的典型：写反了两边都能执行，只是结果错。改写时要逐处核对参数。

## 二、数值函数

| MySQL | DM8 | 判定 |
|---|---|---|
| `ABS` / `CEIL` / `CEILING` / `FLOOR` | 同名 | ✅ |
| `ROUND(x,n)` | `ROUND(x,n)` | ✅ 注意返回类型（见 §2.1） |
| `TRUNCATE(x,n)` | `TRUNC(x,n)` | ❗ |
| `MOD(a,b)` | `MOD(a,b)` | ✅ |
| `POWER` / `SQRT` | 同名 | ✅ |
| `RAND()` | `RAND()` | ⚠️ 语义需确认 |
| `GREATEST` / `LEAST` | 同名 | ✅ |
| `SIGN` | 同名 | ✅ |
| `DIV` 整除运算符 | `FLOOR(a/b)` 或 `TRUNC(a/b)` | ❗ |

### 2.1 ROUND 的返回类型

`ROUND(x, n)` 在不同实参类型下返回类型可能不同，实测过 `ROUND` 与整数运算组合时出现类型不匹配。改写时若参与后续计算，显式 `CAST`：

```sql
CAST(ROUND(a * 1.0 / b, 2) AS DECIMAL(18,2))
```

### 2.2 除零

MySQL 除零返回 `NULL`（宽松模式）。DM8 同样返回 NULL，但若语句里有 `ROUND(SUM(a)/SUM(b), 2)` 且 `SUM(b)=0`，结果 NULL 会传染整个表达式。

改写建议：

```sql
CASE WHEN SUM(b) = 0 THEN 0 ELSE ROUND(SUM(a)/SUM(b), 2) END
```

## 三、日期时间函数

| MySQL | DM8 | 判定 | 说明 |
|---|---|---|---|
| `NOW()` | `CURRENT_TIMESTAMP` | ❗ | DM8 的 `NOW()` 可用但建议改标准形式 |
| `SYSDATE` | ✅ | — | 可用 |
| `CURRENT_TIMESTAMP` | ✅ | 10 处已实测通过（`2026-11-24` 报告只记 10 处）、第 11 处 `OrderMgr.java:94` 在 `<commit>^` 上本就是 `NOW()`，是 `<commit>` 把它一并转成 `CURRENT_TIMESTAMP` 的（`git show <commit>` 可见 `NOW() > expected_end_date` → `CURRENT_TIMESTAMP > expected_end_date`），并非该提交新增的代码；未单测仅指它不在 `2026-11-24` §6.2 的 10 处样本内（原始命中 12，1 处为注释） | 不改 |
| `CURDATE()` | `CURRENT_DATE` | ❗ | — |
| `CURTIME()` | `CURRENT_TIME` | ❗ | — |
| `DATE_FORMAT(d,fmt)` | `TO_CHAR(d,fmt)` | ❗ | 格式符不同，见 §3.1 |
| `STR_TO_DATE(s,fmt)` | `TO_DATE(s,fmt)` | ❗ | 同上 |
| `TO_DATE('9999-12-31','YYYY-MM-DD')` | ✅ | 实测通过 | — |
| `DATE(d)` | `TRUNC(d)` | ❗ | — |
| `TIME(d)` | `TO_CHAR(d,'HH24:MI:SS')` | ❗ | — |
| `YEAR(d)` / `MONTH(d)` / `DAY(d)` | `EXTRACT(YEAR FROM d)` 等 | ❗ | — |
| `EXTRACT(YEAR FROM d)` | ✅ | — | 可用 |
| `DATEDIFF(d1,d2)` | `DATEDIFF(day, d1, d2)` | ⚠️ | 参数形式需实测 |
| `TIMESTAMPDIFF(unit,a,b)` | `DATEDIFF(unit, a, b)` | ❗ | — |
| `DATE_ADD(d, INTERVAL n DAY)` | `DATEADD(DAY, n, d)` | ❗ | — |
| `DATE_SUB(d, INTERVAL n DAY)` | `DATEADD(DAY, -n, d)` | ❗ | — |
| `LAST_DAY(d)` | `LAST_DAY(d)` | ⚠️ | — |
| `UNIX_TIMESTAMP(d)` | `DATEDIFF(SECOND,'1970-01-01 08:00:00',d)` | ❗ | 起点必须是本地时区的 UTC 零点，写 `'1970-01-01'` 静默少 8 小时，见 syntax-mapping §6.1.1 |
| `FROM_UNIXTIME(n)` | `DATEADD(SECOND,n,'1970-01-01 08:00:00')` | ❗ | 同上，两者起点必须一致 |
| `WEEK(d)` | `WEEK(d)` 语义不同（周起始日） | ⚠️ | 需实测 |
| `DAYOFWEEK(d)` | `TO_CHAR(d,'D')` 语义不同 | ⚠️ | 需实测 |

### 3.1 日期格式符对照表（写错不报错，只是结果错）

| MySQL | DM8 | 含义 | 易错 |
|---|---|---|---|
| `%Y` | `YYYY` | 4 位年 | — |
| `%y` | `YY` | 2 位年 | — |
| `%m` | `MM` | 月 | — |
| `%c` | `MM` | 月（无前导零） | DM8 用 `FM` 前缀控制前导零 |
| `%d` | `DD` | 日 | — |
| `%e` | `DD` | 日（无前导零） | 同上 |
| `%H` | `HH24` | 24 小时 | 写成 `HH` 变 12 小时 |
| `%h` / `%I` | `HH12` | 12 小时 | — |
| `%i` | `MI` | 分 | **最易错**：不是 `MM` |
| `%s` / `%S` | `SS` | 秒 | `%s` 在 MySQL 里是秒，不是"秒数统计" |
| `%f` | `FF` | 微秒 | — |
| `%p` | `AM` / `PM` | 上下午 | — |
| `%W` | `DAY` | 星期全名 | — |
| `%a` | `DY` | 星期缩写 | — |
| `%M` | `MONTH` | 月全名 | — |
| `%b` | `MON` | 月缩写 | — |
| `%j` | `DDD` | 年内第几天 | — |
| `%T` | `HH24:MI:SS` | 时分秒 | — |

**去掉前导零**：DM8 用 `FM` 前缀，如 `FMMM` 得到 `3` 而不是 `03`。

### 3.2 完整改写示例

```sql
-- MySQL
DATE_FORMAT(cr_time, '%Y-%m-%d %H:%i:%s')

-- DM8
TO_CHAR(cr_time, 'YYYY-MM-DD HH24:MI:SS')
```

```sql
-- MySQL：按天分组
DATE_FORMAT(cr_time, '%Y-%m-%d') AS day

-- DM8
TO_CHAR(cr_time, 'YYYY-MM-DD') AS day
```

### 3.3 布尔表达式排序

```sql
-- MySQL
ORDER BY action_time IS NULL DESC

-- DM8
ORDER BY CASE WHEN action_time IS NULL THEN 1 ELSE 0 END DESC
```

DM8 不接受裸布尔表达式作为排序键。

## 四、NULL 与条件函数

| MySQL | DM8 | 判定 |
|---|---|---|
| `IFNULL(a,b)` | `NVL(a,b)` / `COALESCE(a,b)` | ❗ |
| `NULLIF(a,b)` | ✅ | — |
| `COALESCE(...)` | ✅ | — |
| `IF(c,a,b)` | `CASE WHEN c THEN a ELSE b END` | ❗ |
| `ISNULL(a)` | `a IS NULL` | ❗ |
| `CASE WHEN` | ✅ | — |

### 4.1 IF 的两种改写选择

```sql
-- 选择一：SQL 层改写
CASE WHEN status = 1 THEN '已处理' ELSE '未处理' END

-- 选择二：MyBatis 层拆语句（推荐，SQL 更清晰）
<choose>
  <when test="status != null">AND status = #{status}</when>
  <otherwise>AND status IS NULL</otherwise>
</choose>
```

第二个选择在动态 SQL 里更好，因为它把条件放在构建期而不是执行期。

## 五、类型转换

| MySQL | DM8 | 判定 |
|---|---|---|
| `CAST(x AS type)` | `CAST(x AS type)` | ✅ |
| `CONVERT(x, type)` | `CAST(x AS type)` | ❗ |
| 隐式 `'1' + 1` | 隐式转换 | ⚠️ 宽松，但不要依赖 |
| `x::TEXT`（PG 写法） | 🚫 不适用 | **DM8 无 `::` 转换** |
| `CONVERT(x USING utf8)` | 🚫 | 无等价 |

**重要**：`::TEXT` 是 PostgreSQL 语法，DM8 **不支持**。照抄瀚高/PG 资料会直接报语法错。

### 5.1 隐式转换的实测边界

实测结论：DM8 的隐式转换**比 PostgreSQL 宽松**，接近 MySQL。

| 场景 | 结果 |
|---|---|
| `varchar` 列存 `'1'`，`MAX(level)` → `getInt()` | ✅ 返回 1 |
| `setInt(1)` 写入 `varchar(32)` 列 | ✅ 命中 3 行 |
| `setString("1")` 写入同一列 | ✅ 命中相同 3 行 |
| `CAST('1' AS INT)` | ✅ |
| 字符串参数与 `int` 列比较 | ⚠️ 通常可用，需实测 |

**结论**：不要为了"类型匹配"去改实体字段类型或加 `CAST`。照 PG 的做法加 `::TEXT` 在 DM8 上是语法错误。

## 六、聚合函数

| MySQL | DM8 | 判定 |
|---|---|---|
| `COUNT` / `SUM` / `AVG` / `MAX` / `MIN` | 同名 | ✅ |
| `GROUP_CONCAT(x)` | `WM_CONCAT(x)` | ❗ |
| `GROUP_CONCAT(x SEPARATOR ';')` | `LISTAGG(x,';') WITHIN GROUP (ORDER BY x)` | ❗ |
| `GROUP_CONCAT(DISTINCT x)` | `LISTAGG(DISTINCT x,',') WITHIN GROUP (ORDER BY x)` | ❗ |
| `STD` / `STDDEV` / `VARIANCE` | 需实测 | ⚠️ |
| `BIT_AND` / `BIT_OR` | 需实测 | ⚠️ |

### 6.1 GROUP_CONCAT 的两个坑

1. **默认分隔符**：MySQL 默认 `,`，`WM_CONCAT` 默认也是 `,`，但 `LISTAGG` 必须显式给分隔符。
2. **顺序**：MySQL 的 `GROUP_CONCAT` 顺序不确定；`WM_CONCAT` 同样不确定；`LISTAGG` 用 `WITHIN GROUP (ORDER BY ...)` 可确定。**若业务依赖顺序，必须用 `LISTAGG` 并显式排序。**

## 七、窗口函数

| 项 | MySQL 8 | DM8 |
|---|---|---|
| `ROW_NUMBER()` | ✅ | ✅ |
| `RANK()` / `DENSE_RANK()` | ✅ | ✅ |
| `LAG` / `LEAD` | ✅ | ✅ |
| `SUM() OVER (...)` | ✅ | ✅ |
| `NTILE` / `PERCENT_RANK` | ✅ | ⚠️ 需验证 |
| 帧子句 `ROWS BETWEEN` | ✅ | ⚠️ 需验证 |

DM8 支持窗口函数，但帧子句语法细节需实测。窗口函数是 `GROUP BY` 严格化的常用替代方案：

```sql
-- 用 ROW_NUMBER 替代 DISTINCT ON（PG 场景）
SELECT * FROM (
  SELECT t.*, ROW_NUMBER() OVER (PARTITION BY k ORDER BY cr_time DESC) rn
    FROM t
) WHERE rn = 1;
```

## 八、系统函数

| MySQL | DM8 | 判定 |
|---|---|---|
| `DATABASE()` | `SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())` | ❗ |
| `USER()` | `USER` / `CURRENT_USER` | ⚠️ |
| `VERSION()` | 查 `V$INSTANCE` | ❗ |
| `LAST_INSERT_ID()` | 用 `getGeneratedKeys` / `IDENTITY` 回填 | ❗ |
| `UUID()` | `SYS_GUID()` 或应用层生成 | ⚠️ |
| `SLEEP(n)` | 需实测 | ⚠️ |
| `CONNECTION_ID()` | 需实测 | ⚠️ |

### 8.1 LAST_INSERT_ID 的处置

MyBatis 里若用：

```xml
<selectKey keyProperty="id" order="AFTER" resultType="long">
  SELECT LAST_INSERT_ID()
</selectKey>
```

必须移除，改用 `useGeneratedKeys="true" keyProperty="id"`：

```xml
<insert id="insert" useGeneratedKeys="true" keyProperty="id">
```

实测：DM8 驱动支持 `getGeneratedKeys`，插入后能正确回填 `IDENTITY` 值。

## 九、函数层的"先测后改"清单

| 函数 | 纸面判断 | 实测 | 最终 |
|---|---|---|---|
| `LIMIT` 系列 | ❗ 需改 | ✅ 全形态通过 | 不改 |
| `REGEXP` | ❗ | `REGEXP_LIKE` 可用 | 改 |
| `NOW()` | ✅ 可用 | 在 `COMPATIBLE_MODE=0` 实例实测可用 | 改 `CURRENT_TIMESTAMP` 仅为标准 SQL 偏好 |
| `TO_DATE` | ⚠️ | ✅ | 不改 |
| `CURRENT_TIMESTAMP` | ⚠️ | ✅ | 不改 |
| `CONCAT` | ⚠️ | ✅ | 不改 |
| 隐式转换 | ❗（照 PG） | ✅ 宽松 | 不改 |

**这张表是本工具包最有价值的部分**：它省掉了下一个工程重复试错的时间。

## 参考

- `references/mysql-to-dm8-syntax-mapping.md`
- `references/mysql-to-dm8-type-mapping.md`
- `references/dm8-error-codes.md`
