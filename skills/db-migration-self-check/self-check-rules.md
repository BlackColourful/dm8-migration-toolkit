# DM8 方言自检规则表

供 `skills/db-migration-self-check/SKILL.md` 使用。每条规则给：编号 / 描述 / 检测正则 / 判定 / 建议。

> 判定符号：🔴 必须处理 · 🟡 需确认 · 🟢 实测可用（不改） · ⚠️ 风险模式（不一定是语法错）

> **检测列怎么读（约定）**：
> 1. 本列由 `scripts/dm8_scan.py` 的 `RULES` 表**逐条对应**——**脚本才是唯一权威实现**，本表是它的可读投影。具体分两类：**带正则的 67 条与 `RULES` 逐字一致**（要改得先改 `RULES`，再同步本表）；**D2 / D5 / D6 / D10 / K9 五条是人工判据**，`RULES` 里 regex 为 `None`，**不由脚本生成**，本表写的判据文字就是它们的唯一表述（见后文「使用方式」第 5 条）。
> 2. 表格单元格里，反斜杠 + 竖线是**表格转义**：源码写 `\|`，渲染出来是一个 `|`，正好对应正则里的「或」。要表示正则里的**字面管道符**（本身是反斜杠 + 竖线），源码写 `\\|`，渲染出来才是 `\|`；**只多一个反斜杠**，别多写。这条映射是本轮用 `pandoc -f gfm` 实测出来的（Github 实现同为 GFM，但本环境取不到规范原文逐字核对，故此处只声明实测结论、不引规范原文）。
> 3. **不要用 HTML 实体 `&#124;` 代替竖线**：代码跨度内**实体不解码**（CommonMark 规定代码跨度里既不处理反斜杠转义、也不解析实体），`a&#124;b` 会**原样渲染成 `a&#124;b`**，读者复制到的命令与正则都是坏的。本表此前通篇用实体，第 9 轮全仓改掉——**这是渲染缺陷，不是风格问题**。（`&#124;` 只该出现在「讨论这个实体本身」的句子里，那时它渲染成字面 `&#124;` 正是想要的。）
> 4. 表格**外**的代码跨度没有表格转义这回事：要正则的「或」直接写 `|` 即可；写成 `\|` 会**多出一个反斜杠**（代码跨度不处理反斜杠转义），正则就从「或」变成了「字面管道符」。
> 5. 大小写与多行标志（`(?i)` / `(?is)` / `(?im)`）**写在正则里**，不靠调用方补——C 类能命中 `limit #{size}` 这种小写写法全靠它。
> 6. 一致性校验：`python -I -c "import importlib.util as u;s=u.spec_from_file_location('s','scripts/dm8_scan.py');m=u.module_from_spec(s);s.loader.exec_module(m);print(len(m.RULES))"` 应输出 `72`。

---

## A 类 · 语法层（必改残留）

| 编号 | 描述 | 检测 | 判定 | 建议 |
|---|---|---|---|---|
| A1 | 反引号标识符 | `` `[A-Za-z_]\w*` `` | 🔴 | 删除反引号；**不要**替换成双引号 |
| A2 | 双引号字符串字面量 | `(?<![<>=!])=(?!=)\s*"[^"\n]{0,60}"` | 🔴 | 改单引号 |
| A3 | `AUTO_INCREMENT` | `\bAUTO_INCREMENT\b` | 🔴 | `IDENTITY(1,1)` |
| A4 | 表选项残留 | `\bENGINE\s*=\|DEFAULT\s+CHARSET\|\bCOLLATE\s*=\|ROW_FORMAT\s*=` | 🔴 | 删除 |
| A5 | `UNSIGNED` | `\bUNSIGNED\b` | 🔴 | 删并升类型 |
| A6 | `ON DUPLICATE KEY UPDATE` | `ON\s+DUPLICATE\s+KEY` | 🔴 | `MERGE INTO` |
| A7 | `REPLACE INTO` | `(?im)^\s*REPLACE\s+INTO\b` | 🔴 | `MERGE INTO` 或 DELETE+INSERT |
| A8 | `INSERT IGNORE` | `\bINSERT\s+IGNORE\b` | 🔴 | `MERGE INTO ... WHEN NOT MATCHED` |
| A9 | 部分索引 | `CREATE\s+(?:UNIQUE\s+)?INDEX[^;\n]*\bWHERE\b` | 🔴 | 去 `WHERE`（`[-2007]`） |
| A10 | 前缀索引 | `\b(?:KEY\|INDEX)\s+\w+\s*\(\s*\w+\s*\(\s*\d+\s*\)\s*\)` | 🔴 | 完整列索引 |
| A11 | `CREATE ... IF NOT EXISTS` | `CREATE\s+(?:TABLE\|INDEX\|VIEW)\s+IF\s+NOT\s+EXISTS` | 🔴 | 删除，改脚本头声明前提 |
| A12 | 建表内联 `KEY` | `CREATE\s+TABLE[\s\S]{0,3000}?\b(?:KEY\|INDEX)\s+\w+\s*\(` | 🔴 | 抽成独立 `CREATE INDEX` |
| A13 | `USING BTREE` | `\bUSING\s+BTREE\b` | 🔴 | 删除 |
| A14 | 双引号包裹普通列名 | `"[A-Za-z_]\w*"\s+(?:VARCHAR\|INT\|BIGINT\|TIMESTAMP\|DATETIME\|TEXT\|DECIMAL)` | 🔴 | 去引号（除非实测报错） |
| A15 | PG 类型转换 | `::\s*(?:TEXT\|INT\|INTEGER\|VARCHAR\|NUMERIC\|BIGINT\|DATE)\b` | 🔴 | 删除（DM8 无 `::`） |
| A16 | `LIMIT` 于 UPDATE/DELETE | `(?is)\b(UPDATE\|DELETE)\b[^;]{0,400}?\bLIMIT\b` | 🔴 | 子查询 + `ROWNUM` |

---

## B 类 · 函数层（需改写）

| 编号 | 描述 | 检测 | 判定 | 替代 |
|---|---|---|---|---|
| B1 | `DATE_FORMAT` | `\bDATE_FORMAT\s*\(` | 🟡 | `TO_CHAR`（格式符重映射） |
| B2 | `STR_TO_DATE` | `\bSTR_TO_DATE\s*\(` | 🟡 | `TO_DATE` |
| B3 | `IFNULL` | `\bIFNULL\s*\(` | 🟡 | `NVL` / `COALESCE` |
| B4 | `IF(` | `\bIF\s*\(` | 🟡 | `CASE WHEN` |
| B5 | `GROUP_CONCAT` | `\bGROUP_CONCAT\s*\(` | 🟡 | `WM_CONCAT` / `LISTAGG` |
| B6 | `FIND_IN_SET` | `\bFIND_IN_SET\s*\(` | 🔴 | `INSTR` + **两端包逗号** |
| B7 | `LOCATE` | `\bLOCATE\s*\(` | 🔴 | `INSTR(b,a)` **参数序反** |
| B8 | `SUBSTRING_INDEX` | `\bSUBSTRING_INDEX\s*\(` | 🟡 | `SUBSTR`+`INSTR`+零值保护 |
| B9 | `CURDATE`/`CURTIME` | `\b(?:CURDATE\|CURTIME)\s*\(` | 🟡 | `CURRENT_DATE` / `CURRENT_TIME` |
| B10 | `DATE_ADD`/`DATE_SUB` | `\bDATE_(?:ADD\|SUB)\s*\(` | 🟡 | `DATEADD` |
| B11 | `UNIX_TIMESTAMP`/`FROM_UNIXTIME` | `\b(?:UNIX_TIMESTAMP\|FROM_UNIXTIME)\s*\(` | 🟡 | `DATEDIFF` / `DATEADD` |
| B12 | `LAST_INSERT_ID` | `\bLAST_INSERT_ID\s*\(` | 🟡 | `useGeneratedKeys` |
| B13 | `REGEXP`/`RLIKE` 中缀 | `\b(?:REGEXP\|RLIKE)\b` | 🟡 | `REGEXP_LIKE(col,pat)` |
| B14 | `DATABASE()` | `\bDATABASE\s*\(\s*\)` | 🟡 | `SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())` |
| B15 | `TRUNCATE(x,n)` | `\bTRUNCATE\s*\(\s*[\w.]+\s*,` | 🟡 | `TRUNC(x,n)` |
| B16 | `JSON_EXTRACT` 等 | `\bJSON_(?:EXTRACT\|CONTAINS\|UNQUOTE)\s*\(` | 🟡 | DM8 无原生 JSON，方案决策 |
| B17 | `MATCH ... AGAINST` | `\bMATCH\s*\([^)]*\)\s*AGAINST` | 🟡 | `CONTAINS` 或应用层 |
| B18 | `STRING_AGG` / `ON CONFLICT`（PG 误植） | `\bSTRING_AGG\s*\(\|\bON\s+CONFLICT\b` | 🔴 | `LISTAGG` / `MERGE INTO` |
| B19 | `SF_ANALYZE_TABLE(` | `(?i)\bSF_ANALYZE_TABLE\s*\(` | 🔴 | `DBMS_STATS.GATHER_TABLE_STATS`（实测 `[-2207]`，见 dm8-005） |

---

## E 类 · 存储对象（不是语句内形态，整段改写）

A/B/D 三类都是"一条语句里的某个写法"。但 MySQL 里还有一整类**独立对象**：
触发器、存储过程、函数、事件调度。它们的改写不是替换函数名，而是整段重写，
且漏掉的后果是"脚本执行成功、对象没建出来"——不报错，功能静默消失。

| 编号 | 形态 | 检测 | 判定 | 说明与处置 |
|---|---|---|---|---|
| E1 | `CREATE TRIGGER` | `(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\b` | 🔴 | DM8 支持触发器，但 `BEGIN...END` 里不能用 `DECLARE` 声明游标+处理器的 MySQL 写法；`NEW`/`OLD` 可用，需逐条实测 |
| E2 | `CREATE PROCEDURE` | `(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?PROCEDURE\b` | 🔴 | 参数分隔用 `,` 在 DM8 会与形参列表冲突的场景需实测；`DELIMITER` 不支持，必须去掉 |
| E3 | `CREATE FUNCTION` | `(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\b` | 🔴 | DM8 函数须声明 `RETURN` 类型且有 `RETURN` 路径；MySQL 的 `DETERMINISTIC` 等特性子句不支持 |
| E4 | `CREATE EVENT` | `(?i)\bCREATE\s+EVENT\b` | 🔴 | **DM8 无事件调度器**，`EVENT` 无对应物。必须改为外部调度（数据库作业 `DBMS_SCHEDULER` 或应用侧定时任务），属**方案决策**不是语法改写 |
| E5 | `DELIMITER` | `(?im)^\s*DELIMITER\b` | 🔴 | MySQL 客户端指令，不是 SQL。DM8 的 `disql` 不支持，必须删除并改用单语句执行 |
| E6 | 触发器/过程内 `DECLARE ... HANDLER` | `(?i)\bDECLARE\s+(?:CONTINUE\|EXIT)\s+HANDLER\b` | 🔴 | DM8 用 `EXCEPTION WHEN OTHERS THEN`，语义不完全等价，需逐条改写 |

> 这类对象**扫到就必须人工读全文**，不能靠正则改。命中数只用于"知道有几处要读"。
> 本工程实测 6 条规则**全部 0 命中**（工程内无存储对象），属事实判断而非规则失效；
> 规则可达性用一份含 6 种对象的探针 SQL 验证过（E1–E6 各命中 1 处），见
> 同类工程实测记录（E 类正例验证）。

---

## C 类 · 实测可用核对（**不是扫描结果，是与风险矩阵比对**）

这些形态**出现在代码里是正常的**。要检查的是"有没有对应的实测记录"，以及"有没有被无谓改写"。

| 编号 | 形态 | 检测 | 判定 |
|---|---|---|---|
| C1 | `LIMIT n` | `(?i)\bLIMIT\s+\d+\b(?!\s*,)` | 🟢 有实测记录 → 可用；无记录 → 🟡 待实测 |
| C2 | `LIMIT m,n` | `(?i)\bLIMIT\s+\d+\s*,\s*\d+` | 🟢 同上；**若已被改成 `OFFSET`，标"疑似无谓改写"** |
| C3 | `LIMIT ?` | `(?i)\bLIMIT\s+(?:[?#]\|\$\{\|:\w)` | 🟢 同上 |
| C4 | `CURRENT_TIMESTAMP` | `(?i)\bCURRENT_TIMESTAMP\b` | 🟢 可用 |
| C5 | `NOW()` | `(?i)\bNOW\s*\(\s*\)` | 🟢 可用（建议统一为 `CURRENT_TIMESTAMP`） |
| C6 | `CONCAT` / `\|\|` | `(?i)\bCONCAT\s*\(\|\\|\\|\s*\'` | 🟢 可用 |
| C7 | 窗口函数 | `(?i)\bOVER\s*\(\s*(?:PARTITION\|ORDER)` | 🟢 可用 |
| C8 | 隐式类型转换 | `(?i)\w+_id\s+LIKE\s+\'\|\bLEFT\s*\(\s*\w+_id` | 🟢 宽松，不用加 `::` |

---

## D 类 · 风险模式（可能不报错但结果错）

| 编号 | 形态 | 检测 | 判定 | 说明 |
|---|---|---|---|---|
| D1 | 空串比较 | `(?:!=\|<>)\s*\'\'\|\b\w+\s*=\s*\'\'` | 🔴 | DM8 空串即 NULL → **静默 0 行** |
| D2 | `GROUP BY` 别名 | 需与 SELECT 别名比对 | 🔴 | `[-2111] 无效的列名[别名]` |
| D3 | `GROUP BY` 序号 | `GROUP\s+BY\s+\d` | 🔴 | `不是 GROUP BY 表达式` |
| D4 | `SELECT t.* ... GROUP BY t.pk` | `(?is)SELECT\s+\w+\.\*\s+FROM.{0,200}GROUP\s+BY\s+\w+\.\w+` | 🔴 | 改 `DISTINCT` / `EXISTS` |
| D5 | 非聚合列未入 `GROUP BY` | 需人工比对 | 🟡 | DM8 严格 |
| D6 | `DISTINCT` + `ORDER BY` 非投影列 | 需人工比对 | 🟡 | `ORDER BY项不在DISTINCT查询项中` |
| D7 | `ORDER BY` 无唯一列 | `(?is)\bLIMIT\s*[^;]*\bORDER\s+BY\b(?!.*\bid\b)` | 🔴 | 分页重复/漏行 |
| D8 | 布尔排序 | `ORDER\s+BY\s+\w*(?:flag\|enabled\|deleted\|is_\w+)` | 🟡 | 改 `CASE WHEN` |
| D9 | `--` 注释无空格 | `--[^\s\-]` | 🟡 | 改 `-- ` |
| D10 | 中文字符串长度 | `VARCHAR\s*\(\s*(\d+)\s*\)` 且列名含中文语义 | 🟡 | `LENGTH_IN_CHAR=0` 时按字节 |
| D11 | 测试代码 DDL | `CREATE\s+(?:DATABASE\|SCHEMA\|TABLE\|TEMPORARY)` | 🔴 | 测试基线 blocker |
| D12 | 影子表 / fixture 表 | `_tmp_\|_bak_\|_fixture_\|_shadow_` | 🔴 | R-119 |
| D13 | `@MockBean` 替数据源 | `@MockBean[\s\S]{0,80}?(?:DataSource\|Mapper\|JdbcTemplate)` | 🔴 | 覆盖无效 |
| D14 | `@ActiveProfiles` 于测试 | `@ActiveProfiles` | 🟡 | 应由 Maven profile 注入 |

---

## K 类 · 配置层（JDBC / 依赖 / 制品）

MySQL 残留最隐蔽的地方不在 SQL 里，而在配置文件和依赖坐标里——它们不报错，
只在某个服务上线时才炸。扫描器必须覆盖这一层（`scripts/dm8_scan.py`）。

| 编号 | 形态 | 检测 | 判定 | 改为 |
|---|---|---|---|---|
| K1 | MySQL JDBC URL | `jdbc:mysql://` | 🔴 | `jdbc:dm://host:5236/SCHEMA`（末段是**区分大小写**的模式名） |
| K2 | MySQL 驱动类 | `com\.mysql\.(?:cj\.)?jdbc\.Driver` | 🔴 | `dm.jdbc.driver.DmDriver` |
| K3 | MySQL 专有 URL 参数 | `serverTimezone\|useSSL\|allowPublicKeyRetrieval\|useUnicode\|characterEncoding\|zeroDateTimeBehavior` | 🔴 | 全部删除；中文由实例 `UNICODE_FLAG` 决定（R-112） |
| K4 | `SET NAMES utf8mb4` | `\bSET\s+NAMES\s+\w+` | 🔴 | 删除，DM8 无此语句 |
| K5 | MySQL 方言 | `MySQL5\|MySQL8\|MySQLDialect\|MariaDB` | 🔴 | `org.hibernate.dialect.DmDialect`（见 dm8-017） |
| K6 | MyBatis-Plus 数据库类型 | `DbType\.MYSQL\|db-type:\s*mysql` | 🔴 | `DbType.DM` |
| K7 | `?compatibleMode=` | `compatibleMode=` | 🟡 | 无害但**零效果**（dm8-018）；删除或在注释写明零效果 |
| K8 | MySQL 依赖坐标残留 | `mysql-connector-java\|mysql-connector-j` | 🔴 | 换 `DmJdbcDriver18` |
| K9 | 制品内驱动缺失/残留 | jar 的 `BOOT-INF/lib` | 🔴 | 每个制品 `mysql:0 / DmJdbcDriver:1 / DmDialect:1`（dm8-017 证据 3） |

---

## 使用方式

1. 按 A → B → C → D → K 顺序扫，每类扫完统计命中数
2. **C 类必须先查风险矩阵**，不能只看代码
3. 报告里把本表**每条规则都列出来**，无命中写 `0`——这是"覆盖完整性"的自我证明
4. 命中在注释内的，人工确认后剔除（XML `<!-- -->`、Java `//` `/* */`、SQL `--`）
5. D2 / D5 / D6 / D10 与 K9 无法用单条正则判定，扫不出来**不代表没有**，必须人工核对（K9 需要读 jar 内的 `BOOT-INF/lib`，传 `--include-jars` 才会扫；漏传时不是“0 条命中”，是“没扫”）

## 维护约定

- 新增规则必须给"实测依据"（错误码或执行结果），不接受"纸面上不支持"
- 判定为 🟢 的规则，一旦某工程实测失败，立即降级为 🔴 并在此记录反例
- 本表的 🟢 结论**只对 `CASE_SENSITIVE=1` + `COMPATIBLE_MODE=0` 的实例成立**，换实例需重测关键项
