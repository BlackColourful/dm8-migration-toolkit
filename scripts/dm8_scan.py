#!/usr/bin/env python3
"""MySQL → DM8 改造点扫描（配置 / SQL / DDL / 制品四个面）。

为什么需要这个脚本
------------------
手工 grep 做迁移摸底有三个致命缺陷：

1. **只看得到想到的关键字**。想到 `LIMIT`，就只看 `LIMIT`。反引号、
   `AUTO_INCREMENT`、MySQL 专有 URL 参数全靠记性。
2. **没有覆盖率证明**。说"扫完了"，但没人知道扫了多少条规则。漏掉
   一整个 B 类（函数层）也看不出来。
3. **把实测可用的写法当成错误**。`LIMIT m,n` 在 DM8 是**原生支持**的，
   无资料的人会把它改成 `OFFSET`，白干还引入风险（见 dm8-015）。

所以这里按 `skills/db-migration-self-check/self-check-rules.md` 的
A/B/C/D/E/K 六类规则逐条扫，**每条规则都出现在报告里，无命中写 0**。
这份"全 0 也列出"的表格本身就是覆盖率的自我证明。

关键设计：规则与判定分开
------------------------
`RULES` 里只有"怎么找"，不写"该不该改"。判定来自规则表，理由来自
实测踩坑库。二者分开的好处：换一个 DM8 版本只需要改判定，不用改扫描器。

C 类（🟢 实测可用）的特殊处理
----------------------------
C 类命中**不是问题**，是"应该存在但在别的工程里可能被误删/误改"的形态：

    C2  LIMIT m,n    命中 → 正常；若已被改成 OFFSET → 标"疑似无谓改写"

所以 C 类不产生"待修复项"，只产生"核对项"。报告里单列一节。

用法
----
    python -I dm8_scan.py src/ Install/db/*.sql                     # 源码 + 脚本
    python -I dm8_scan.py . -o project-docs/facts                    # 整个工程
    python -I dm8_scan.py . --include-jars dist/ -o out              # 连制品一起扫
    python -I dm8_scan.py . --fail-on-red                            # CI 门禁

输出
----
    dm8-scan.md    人读报告（按类分节 + 覆盖率表 +  Top 命中文件）
    dm8-scan.json  机器读（供后续脚本/看板消费）

设计约束
--------
- 纯标准库，**只读**，不修改任何工程文件，不输出凭据值
- 不连数据库
- 扫描件包括 .java/.xml/.yml/.yaml/.properties/.sql/.ftl/.vm；
  jar 仅在显式 `--include-jars` 时扫（复用 xinchuang-toolkit 的 FatJar）
- 注释内容不做剔除（会误吃掉 SQL 注释里的示例），而是**降低权重**：
  同一规则在注释里的命中标记为 `[注释内]`，不计入 🔴 计数

已知限制
--------
- D2 / D5 / D6 / D10 / K9 的 `regex` 为 `None`，报告第一节「命中」列直接写"需人工"，不谎称已覆盖；
  A12（建表内联 KEY）另属一类：它有跨行近似正则，会给出命中数，建议列另标"需人工确认"
- jar 扫描只查字符串常量，不反编译；用于找配置与驱动，不用于找 SQL
"""

import argparse
import json
import os
import re
import sys
import zipfile
from collections import Counter, OrderedDict
from pathlib import Path

# ---------------------------------------------------------------------------
# 规则表：编号 → (类, 正则, 判定, 描述, 建议)
# 编号与 self-check-rules.md 严格同名，报告可直接互跳。
# ---------------------------------------------------------------------------

RULES = [
    # ---------------- A 类 · 语法层（必改残留） ----------------
    ('A1',  'A', r'`[A-Za-z_]\w*`', '🔴', '反引号标识符', '删除反引号；不要替换成双引号'),
    ('A2',  'A', r'(?<![<>=!])=(?!=)\s*"[^"\n]{0,60}"', '🔴', '双引号字符串字面量', '改单引号'),
    ('A3',  'A', r'\bAUTO_INCREMENT\b', '🔴', 'AUTO_INCREMENT', 'IDENTITY(1,1)'),
    ('A4',  'A', r'\bENGINE\s*=|DEFAULT\s+CHARSET|\bCOLLATE\s*=|ROW_FORMAT\s*=', '🔴', '表选项残留', '删除'),
    ('A5',  'A', r'\bUNSIGNED\b', '🔴', 'UNSIGNED', '删并升类型'),
    ('A6',  'A', r'ON\s+DUPLICATE\s+KEY', '🔴', 'ON DUPLICATE KEY UPDATE', 'MERGE INTO'),
    ('A7',  'A', r'(?im)^\s*REPLACE\s+INTO\b', '🔴', 'REPLACE INTO', 'MERGE INTO 或 DELETE+INSERT'),
    ('A8',  'A', r'\bINSERT\s+IGNORE\b', '🔴', 'INSERT IGNORE', 'MERGE INTO ... WHEN NOT MATCHED'),
    ('A9',  'A', r'CREATE\s+(?:UNIQUE\s+)?INDEX[^;\n]*\bWHERE\b', '🔴', '部分索引', '去 WHERE（[-2007]）'),
    ('A10', 'A', r'\b(?:KEY|INDEX)\s+\w+\s*\(\s*\w+\s*\(\s*\d+\s*\)\s*\)', '🔴', '前缀索引', '完整列索引'),
    ('A11', 'A', r'CREATE\s+(?:TABLE|INDEX|VIEW)\s+IF\s+NOT\s+EXISTS', '🔴',
     'CREATE ... IF NOT EXISTS', '删除；改 DROP IF EXISTS + 无条件 CREATE'),
    ('A12', 'A', r'CREATE\s+TABLE[\s\S]{0,3000}?\b(?:KEY|INDEX)\s+\w+\s*\(', '🔴',
     '建表内联 KEY', '抽成独立 CREATE INDEX（需人工确认是否跨表误匹配）'),
    ('A13', 'A', r'\bUSING\s+BTREE\b', '🔴', 'USING BTREE', '删除'),
    ('A14', 'A', r'"[A-Za-z_]\w*"\s+(?:VARCHAR|INT|BIGINT|TIMESTAMP|DATETIME|TEXT|DECIMAL)', '🔴',
     '双引号包裹普通列名', '去引号（除非实测报错）'),
    ('A15', 'A', r'::\s*(?:TEXT|INT|INTEGER|VARCHAR|NUMERIC|BIGINT|DATE)\b', '🔴',
     'PG 类型转换 ::', '删除（DM8 无 ::）'),
    ('A16', 'A', r'(?is)\b(UPDATE|DELETE)\b[^;]{0,400}?\bLIMIT\b', '🔴', 'LIMIT 于 UPDATE/DELETE', '子查询 + ROWNUM'),

    # ---------------- B 类 · 函数层（需改写） ----------------
    ('B1',  'B', r'\bDATE_FORMAT\s*\(', '🟡', 'DATE_FORMAT', 'TO_CHAR（格式符重映射）'),
    ('B2',  'B', r'\bSTR_TO_DATE\s*\(', '🟡', 'STR_TO_DATE', 'TO_DATE'),
    ('B3',  'B', r'\bIFNULL\s*\(', '🟡', 'IFNULL', 'NVL / COALESCE'),
    ('B4',  'B', r'\bIF\s*\(', '🟡', 'IF()', 'CASE WHEN'),
    ('B5',  'B', r'\bGROUP_CONCAT\s*\(', '🟡', 'GROUP_CONCAT', 'WM_CONCAT / LISTAGG'),
    ('B6',  'B', r'\bFIND_IN_SET\s*\(', '🔴', 'FIND_IN_SET', 'INSTR + 两端包逗号'),
    ('B7',  'B', r'\bLOCATE\s*\(', '🔴', 'LOCATE', 'INSTR(b,a) 参数序反'),
    ('B8',  'B', r'\bSUBSTRING_INDEX\s*\(', '🟡', 'SUBSTRING_INDEX', 'SUBSTR+INSTR+零值保护'),
    ('B9',  'B', r'\b(?:CURDATE|CURTIME)\s*\(', '🟡', 'CURDATE / CURTIME', 'CURRENT_DATE / CURRENT_TIME'),
    ('B10', 'B', r'\bDATE_(?:ADD|SUB)\s*\(', '🟡', 'DATE_ADD / DATE_SUB', 'DATEADD'),
    ('B11', 'B', r'\b(?:UNIX_TIMESTAMP|FROM_UNIXTIME)\s*\(', '🟡', 'UNIX_TIMESTAMP / FROM_UNIXTIME', 'DATEDIFF / DATEADD'),
    ('B12', 'B', r'\bLAST_INSERT_ID\s*\(', '🟡', 'LAST_INSERT_ID', 'useGeneratedKeys'),
    ('B13', 'B', r'\b(?:REGEXP|RLIKE)\b', '🟡', 'REGEXP / RLIKE 中缀', 'REGEXP_LIKE(col,pat)'),
    ('B14', 'B', r'\bDATABASE\s*\(\s*\)', '🟡', 'DATABASE()', 'SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())'),
    ('B15', 'B', r'\bTRUNCATE\s*\(\s*[\w.]+\s*,', '🟡', 'TRUNCATE(x,n)', 'TRUNC(x,n)'),
    ('B16', 'B', r'\bJSON_(?:EXTRACT|CONTAINS|UNQUOTE)\s*\(', '🟡', 'JSON_*', 'DM8 无原生 JSON，方案决策'),
    ('B17', 'B', r'\bMATCH\s*\([^)]*\)\s*AGAINST', '🟡', 'MATCH ... AGAINST', 'CONTAINS 或应用层'),
    ('B18', 'B', r'\bSTRING_AGG\s*\(|\bON\s+CONFLICT\b', '🔴', 'STRING_AGG / ON CONFLICT（PG 误植）', 'LISTAGG / MERGE INTO'),
    ('B19', 'B', r'(?i)\bSF_ANALYZE_TABLE\s*\(', '🔴', 'SF_ANALYZE_TABLE',
     'DBMS_STATS.GATHER_TABLE_STATS（实测 [-2207]；dm8-005）'),

    # ---------------- E 类 · 存储对象（整段改写，不是语句内替换） ----------------
    # 这一类漏扫的后果与 A/B/D 不同：脚本执行成功、对象没建出来，功能静默消失。
    # 所以即使命中数为 0 也要在报告里出现（规则表 E1–E6）。
    ('E1', 'E', r'(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?TRIGGER\b', '🔴', 'CREATE TRIGGER',
     '整段重写：BEGIN...END 内不能用 MySQL 的 DECLARE 游标+HANDLER，需逐条实测'),
    ('E2', 'E', r'(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?PROCEDURE\b', '🔴', 'CREATE PROCEDURE',
     '整段重写：去掉 DELIMITER，形参列表需实测'),
    ('E3', 'E', r'(?i)\bCREATE\s+(?:OR\s+REPLACE\s+)?FUNCTION\b', '🔴', 'CREATE FUNCTION',
     '整段重写：须声明 RETURN 类型与返回路径，去掉 DETERMINISTIC 等特性子句'),
    ('E4', 'E', r'(?i)\bCREATE\s+EVENT\b', '🔴', 'CREATE EVENT',
     'DM8 无事件调度器，无对应物 → 改 DBMS_SCHEDULER 或应用侧定时任务（方案决策）'),
    ('E5', 'E', r'(?im)^\s*DELIMITER\b', '🔴', 'DELIMITER 指令',
     'MySQL 客户端指令非 SQL，disql 不支持，删除并改单语句执行'),
    ('E6', 'E', r'(?i)\bDECLARE\s+(?:CONTINUE|EXIT)\s+HANDLER\b', '🔴', 'DECLARE ... HANDLER',
     '改 EXCEPTION WHEN OTHERS THEN，语义不完全等价，需逐条改写'),

    # ---------------- C 类 · 实测可用（只核对，不算问题） ----------------
    # C 类一律 (?i)：SQL 关键字在 mapper 里常写小写（`limit #{size}`），
    # 大写限定会让 C 类整表 0 命中，于是"实测可用"这一节永远是空的——
    # 等于把最该被反查的一项静默丢掉（本工程 12 处 LIMIT 曾全部漏报）。
    ('C1', 'C', r'(?i)\bLIMIT\s+\d+\b(?!\s*,)', '🟢', 'LIMIT n', '可用'),
    ('C2', 'C', r'(?i)\bLIMIT\s+\d+\s*,\s*\d+', '🟢', 'LIMIT m,n', '可用（被改成 OFFSET 才是问题）'),
    ('C3', 'C', r'(?i)\bLIMIT\s+(?:[?#]|\$\{|:\w)', '🟢', 'LIMIT 绑定参数', '可用'),
    ('C4', 'C', r'(?i)\bCURRENT_TIMESTAMP\b', '🟢', 'CURRENT_TIMESTAMP', '可用'),
    ('C5', 'C', r'(?i)\bNOW\s*\(\s*\)', '🟢', 'NOW()', '可用（建议统一为 CURRENT_TIMESTAMP）'),
    ('C6', 'C', r'(?i)\bCONCAT\s*\(|\|\|\s*\'', '🟢', 'CONCAT / ||', '可用'),
    ('C7', 'C', r'(?i)\bOVER\s*\(\s*(?:PARTITION|ORDER)', '🟢', '窗口函数', '可用'),
    ('C8', 'C', r'(?i)\w+_id\s+LIKE\s+\'|\bLEFT\s*\(\s*\w+_id', '🟢', '隐式类型转换', '宽松，不用加 ::'),

    # ---------------- D 类 · 风险模式（不报错但结果错） ----------------
    ('D1',  'D', r'(?:!=|<>)\s*\'\'|\b\w+\s*=\s*\'\'', '🔴', '空串比较', 'DM8 空串即 NULL → 静默 0 行'),
    ('D2',  'D', None, '🔴', 'GROUP BY 别名', '需人工核对（[-2111] 无效的列名）'),
    ('D3',  'D', r'GROUP\s+BY\s+\d', '🔴', 'GROUP BY 序号', '不是 GROUP BY 表达式'),
    ('D4',  'D', r'(?is)SELECT\s+\w+\.\*\s+FROM.{0,200}GROUP\s+BY\s+\w+\.\w+', '🔴',
     'SELECT t.* ... GROUP BY t.pk', '改 DISTINCT / EXISTS'),
    ('D5',  'D', None, '🟡', '非聚合列未入 GROUP BY', '需人工核对（DM8 严格）'),
    ('D6',  'D', None, '🟡', 'DISTINCT + ORDER BY 非投影列', '需人工核对'),
    ('D7',  'D', r'(?is)\bLIMIT\s*[^;]*\bORDER\s+BY\b(?!.*\bid\b)', '🔴', 'ORDER BY 无唯一列', '分页重复/漏行'),
    ('D8',  'D', r'ORDER\s+BY\s+\w*(?:flag|enabled|deleted|is_\w+)', '🟡', '布尔排序', '改 CASE WHEN'),
    ('D9',  'D', r'--[^\s\-]', '🟡', '-- 注释无空格', '改 "-- "'),
    ('D10', 'D', None, '🟡', '中文字符串长度', '需人工核对（LENGTH_IN_CHAR=0 时按字节）'),
    ('D11', 'D', r'CREATE\s+(?:DATABASE|SCHEMA|TABLE|TEMPORARY)', '🔴', '测试代码 DDL', '测试基线 blocker'),
    ('D12', 'D', r'_tmp_|_bak_|_fixture_|_shadow_', '🔴', '影子表 / fixture 表', 'R-119'),
    ('D13', 'D', r'@MockBean[\s\S]{0,80}?(?:DataSource|Mapper|JdbcTemplate)', '🔴', '@MockBean 替数据源', '覆盖无效'),
    ('D14', 'D', r'@ActiveProfiles', '🟡', '@ActiveProfiles 于测试', '应由 Maven profile 注入'),

    # ---------------- K 类 · 配置层 ----------------
    ('K1', 'K', r'jdbc:mysql://', '🔴', 'MySQL JDBC URL', 'jdbc:dm://host:5236/SCHEMA'),
    ('K2', 'K', r'com\.mysql\.(?:cj\.)?jdbc\.Driver', '🔴', 'MySQL 驱动类', 'dm.jdbc.driver.DmDriver'),
    ('K3', 'K', r'serverTimezone|useSSL|allowPublicKeyRetrieval|useUnicode|characterEncoding|zeroDateTimeBehavior',
     '🔴', 'MySQL 专有 URL 参数', '全部删除'),
    ('K4', 'K', r'\bSET\s+NAMES\s+\w+', '🔴', 'SET NAMES', '删除，DM8 无此语句'),
    ('K5', 'K', r'MySQL5|MySQL8|MySQLDialect|MariaDB', '🔴', 'MySQL 方言', 'org.hibernate.dialect.DmDialect'),
    ('K6', 'K', r'DbType\.MYSQL|db-type:\s*mysql', '🔴', 'MyBatis-Plus DbType.MYSQL', 'DbType.DM'),
    ('K7', 'K', r'compatibleMode=', '🟡', '?compatibleMode=', '无害但零效果（dm8-018）'),
    ('K8', 'K', r'mysql-connector-java|mysql-connector-j', '🔴', 'MySQL 依赖坐标', 'DmJdbcDriver18'),    ('K9', 'K', None, '🔴', '制品内驱动缺失/残留', '需扫 jar（--include-jars）'),
]

COMPILED = OrderedDict()
for num, cls, pat, level, desc, advice in RULES:
    COMPILED[num] = {
        'num': num, 'cls': cls, 'level': level, 'desc': desc, 'advice': advice,
        're': re.compile(pat) if pat else None,
    }

# 哪些规则只在 SQL 语义下成立。
# A2（双引号当字符串）在 Java 里 `String s = "x"` 是完全正常的字面量，
# 在 XML 里 `name="x"` 是属性——把它们当成 SQL 问题会刷出两千条假阳性，
# 真问题被埋掉。所以 SQL 方言规则必须先通过"这段文本像不像 SQL"的门。
SQL_ONLY = {
    'A2', 'A4', 'A6', 'A7', 'A8', 'A9', 'A10', 'A11', 'A12', 'A13', 'A14',
    'A15', 'A16',
    'B1', 'B2', 'B3', 'B4', 'B5', 'B6', 'B7', 'B8', 'B9', 'B10', 'B11',
    'B12', 'B13', 'B14', 'B15', 'B16', 'B17', 'B18', 'B19',
    'C1', 'C2', 'C3', 'C6', 'C8',
    'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'D8', 'D9',
    'E1', 'E2', 'E3', 'E4', 'E5', 'E6',
}

# 判定"这段片段像不像 SQL"：必须带 **SQL 子句骨架**，而不是随便一个关键字。
SQL_SHAPE = re.compile(
    r'(?i)\b(SELECT\s+.+\bFROM\b|INSERT\s+INTO\b|UPDATE\s+\w+\s+SET\b|'
    r'DELETE\s+FROM\b|MERGE\s+INTO\b|\bWHERE\b|GROUP\s+BY\b|ORDER\s+BY\b|'
    r'\bHAVING\b|\bJOIN\b|\bVALUES\s*\(|CREATE\s+(?:TABLE|INDEX|VIEW)\b|'
    r'ALTER\s+TABLE\b|DROP\s+(?:TABLE|VIEW|INDEX)\b)')

# 反向排除：Java/XML 里的常量赋值、i18n key、包名之类。
# 例如 `private static final String X = "workorder.add.create";` 里有
# `create` 字样，会被 SQL_SHAPE 误判成 SQL；这类形态必须先剔掉。
NOT_SQL = re.compile(
    r'(?m)^\s*(?:@|private|public|protected|static|final|return|import|package|'
    r'<[a-zA-Z/!?]|[\w.]+\.(?:xml|java|properties)\b)|'
    r'=\s*"(?:[a-zA-Z0-9_.\-]*)";?\s*$')

# 这些后缀的文件本身就是 SQL / 模板，不需要再过 SQL_SHAPE 门
SQL_NATIVE = {'.sql', '.ftl', '.vm'}


def looks_like_sql(snippet, lang, path, hit_line=None):
    """片段是否处于 SQL 上下文中。

    .sql / .ftl / .vm 整体按 SQL 处理。

    Java / XML 里的字符串常量可能是 SQL，也可能只是普通字符串，所以要过
    两道门，而且两道门看的**不是一个范围**：

    * NOT_SQL 看命中那一行——它是"排除"规则，用来剔掉
      `private static final String X = "..."`、`name="x"` 这种宿主语法。
      拿放大后的窗口去跑它，窗口里必然有 `<if test=...>`、`static final`
      之类的行，于是真 SQL 被误杀（本工程 12 处 `limit #{size}` 就是这么漏的）。
    * SQL_SHAPE 看窗口——它是"包含"规则，SQL 骨架可能在命中行之外
      （`limit #{size};` 上一行是 FROM，再几行才是 SELECT）。

    两道门方向相反，范围也必须相反：窄的排他、宽的包容。
    """
    if Path(path).suffix.lower() in SQL_NATIVE:
        return True
    line = hit_line if hit_line is not None else snippet
    if NOT_SQL.search(line):
        return False
    return bool(SQL_SHAPE.search(snippet))


# 在 pom 里"排除" MySQL 驱动是**正确做法**，不是残留。
# `<exclusion><artifactId>mysql-connector-java</artifactId></exclusion>`
# 与 `<dependency>` 引入是相反语义，扫到前者不该报红。
POM_EXCLUSION = re.compile(
    r'(?is)<exclusion>[\s\S]{0,300}?mysql-connector-j[\s\S]{0,80}?</exclusion>')


def in_pom_exclusion(text, start):
    """命中位置是否落在 <exclusion> 块内。"""
    for m in POM_EXCLUSION.finditer(text):
        if m.start() <= start < m.end():
            return True
    return False


# A2 的假阳性来源：Java 里 `String sql = "select ... where a='"`——这对双引号
# 是 Java 字符串字面量的定界符，内层 SQL 用的是单引号，完全正确。
# 判据：如果被双引号包住的内容**自身**就是一条 SQL（含子句骨架），
# 那外层引号是宿主语言的字符串定界符，不是 SQL 的双引号字符串。
HOST_STR_SQL = re.compile(
    r'(?i)\b(SELECT\b[\s\S]*\bFROM\b|INSERT\s+INTO\b|UPDATE\s+\w+\s+SET\b|'
    r'DELETE\s+FROM\b|MERGE\s+INTO\b|ALTER\s+TABLE\b|CREATE\s+(?:TABLE|INDEX|VIEW)\b)')

A2_DQ = re.compile(r'"(?P<body>[^"\n]{0,200})"')


def a2_is_host_string(text, start):
    """A2 命中处的双引号对，是否其实是宿主语言字符串定界符。

    注意 A2 的正则匹配从 `=` 开始，而引号在其后，所以不能用"位置落在引号对内"
    来判。改成：找 start 之后（允许少量空白）最近的一对双引号。
    """
    best = None
    for m in A2_DQ.finditer(text):
        if m.start() >= start and m.start() - start <= 8:
            best = m
            break
    if best is None:
        return False
    return bool(HOST_STR_SQL.search(best.group('body')))


COMMENT_LINE = {
    'java': re.compile(r'^\s*(?://|\*|/\*)'),
    'sql': re.compile(r'^\s*--'),
    'xml': re.compile(r'^\s*<!--'),
    'yml': re.compile(r'^\s*#'),
}

SUFFIX_LANG = {
    '.java': 'java', '.xml': 'xml', '.yml': 'yml', '.yaml': 'yml',
    '.properties': 'yml', '.sql': 'sql', '.ftl': 'sql', '.vm': 'sql',
    '.js': 'java', '.ts': 'java',
}
SUFFIXES = set(SUFFIX_LANG)
SKIP_DIRS = {'.git', 'target', 'build', 'node_modules', '.idea', 'dist', 'out'}
TEST_HINT = re.compile(r'[/\\](?:test|tests)[/\\]', re.I)


def lang_of(path):
    return SUFFIX_LANG.get(Path(path).suffix.lower())


def is_test_path(path):
    return bool(TEST_HINT.search(str(path).replace('\\', '/')))


def is_comment_line(line, lang):
    pat = COMMENT_LINE.get(lang)
    return bool(pat and pat.match(line))


def comment_flags(lines, lang):
    """逐行判定是否处于注释内，跟踪跨行块注释。

    为什么不能只看"本行以 // 或 * 开头"：XML/Java 的块注释是
    `<!-- ... -->` / `/* ... */`，中间几行既不以 `<!--` 也不以 `*`
    开头（pom.xml 里的 exclusion 说明就是这种）。只做行首匹配会把
    注释深处的命中当成真问题，反过来把"已经处理好"误报成"没处理"。
    """
    flags = []
    in_block = False
    block_open = block_close = None
    if lang == 'xml':
        block_open, block_close = '<!--', '-->'
    elif lang == 'java':
        block_open, block_close = '/*', '*/'
    for ln in lines:
        s = ln.strip()
        if in_block:
            flags.append(True)
            if block_close and block_close in s:
                in_block = False
            continue
        if block_open and block_open in s:
            flags.append(True)
            if block_close not in s.split(block_open, 1)[1]:
                in_block = True
            continue
        flags.append(is_comment_line(ln, lang))
    return flags


def iter_files(roots, include_jars):
    """产出 (kind, path_or_jar, entry)。kind = src | jar。"""
    for root in roots:
        p = Path(root)
        if p.is_file():
            if p.suffix.lower() in SUFFIXES:
                yield 'src', p, None
            continue
        for f in sorted(p.rglob('*')):
            if f.is_dir() or f.suffix.lower() not in SUFFIXES:
                continue
            parts = {x.lower() for x in f.parts}
            if parts & SKIP_DIRS:
                continue
            yield 'src', f, None
    if include_jars:
        for root in include_jars:
            for jar in _iter_jars(root):
                try:
                    with zipfile.ZipFile(jar) as z:
                        for n in z.namelist():
                            if not n.startswith('BOOT-INF/classes/'):
                                continue
                            if n.endswith('/') or not n.lower().endswith(tuple(SUFFIXES)):
                                continue
                            yield 'jar', jar, n
                except (zipfile.BadZipFile, OSError):
                    continue


def _iter_jars(root):
    """复用 xinchuang-toolkit 的 iter_jars；不可用时退化为本地实现。"""
    try:
        sys.path.insert(0, str(Path.home() / '.zcode' / 'skills'
                                / 'xinchuang-toolkit' / 'scripts'))
        from fatjar import iter_jars as _ij          # noqa: F401
        return _ij(root)
    except Exception:
        out = []
        for p in sorted(Path(root).rglob('*.jar')):
            if p.name.startswith('._'):
                continue
            try:
                with zipfile.ZipFile(p) as z:
                    if any(n.startswith('BOOT-INF/classes/') for n in z.namelist()):
                        out.append(p)
            except (zipfile.BadZipFile, OSError):
                continue
        return out


def _norm(p):
    """路径归一化：git ls-files 给的是相对路径，rglob 给的是绝对/带 . 的路径。"""
    try:
        return Path(os.path.abspath(str(p))).resolve().as_posix().lower()
    except OSError:
        return str(p).replace('\\', '/').lower()


def _git_tracked(roots):
    """git ls-files 白名单；不在 git 仓库内时返回 None（退化为全扫）。"""
    import subprocess
    anchor = None
    for r in roots:
        p = Path(r)
        anchor = p if p.is_dir() else p.parent
        break
    try:
        out = subprocess.run(['git', 'ls-files'], cwd=str(anchor or '.'),
                             capture_output=True, text=True,
                             encoding='utf-8', errors='replace', timeout=120)
        if out.returncode != 0:
            print('  [--tracked-only] git ls-files 失败，退化为全扫', file=sys.stderr)
            return None
    except (OSError, subprocess.SubprocessError):
        return None
    base = Path(anchor or '.')
    return {_norm(base / ln.strip()) for ln in out.stdout.splitlines() if ln.strip()}


SQL_WINDOW = 20          # 判定 SQL 上下文时，命中行上下各取多少行

# 这些规则的语义**必须落在命中行自身**，不能靠上下文窗口兜。
# A2 的含义是"SQL 里 `= "字符串"`"，而 MyBatis 的
# `<if test="dto.assignType == 1">` 和 Java 的 `_sSeparator = ","`
# 只隔几行就是真 SQL，用窗口一放大就全被算成命中——那 7 处假阳性
# 会让人去改根本不该改的地方。
HIT_LINE_ONLY = {'A2'}


def _window(lines, line_no, span):
    """取命中行上下 span 行拼成一段，用于判"这段文本像不像 SQL"。"""
    lo = max(0, line_no - 1 - span)
    hi = min(len(lines), line_no + span)
    return '\n'.join(lines[lo:hi])


def scan_text(text, lang, rel, is_test):
    """返回 {规则编号: [命中 dict]}。"""
    hits = OrderedDict()
    lines = text.splitlines()
    flags = comment_flags(lines, lang)

    # A12/D4/D7/D13/D2 等跨行规则一次性在全文上匹配，避免逐行漏
    for num, rule in COMPILED.items():
        pat = rule['re']
        if pat is None:
            continue
        for m in pat.finditer(text):
            line_no = text.count('\n', 0, m.start()) + 1
            snippet = m.group(0).replace('\n', ' ')[:80]
            if not snippet.strip():
                continue
            # D11/D12/D13/D14 仅在测试目录内算命中
            if num in ('D11', 'D12', 'D13', 'D14') and not is_test:
                continue
            # SQL 方言规则必须落在 SQL 上下文里，否则 Java/XML 的普通字符串
            # 会成片假阳性（实测：不过这道门 A2 报 2191 处，全是 pom.xml 属性）
            # 只看"命中那一行"是不够的：mapper 里 `limit #{size};` 单独一行，
            # 行内没有任何 SQL 骨架（SELECT/FROM/WHERE），于是整条 C 类规则
            # 静默归零——本工程 12 处 LIMIT 曾因此全部漏报。
            # 改成看命中行前后各 WINDOW 行，SQL 语句通常不会跨得比这更远。
            ln = lines[line_no - 1] if 0 < line_no <= len(lines) else ''
            if num in SQL_ONLY:
                if num in HIT_LINE_ONLY:
                    ctx = ln or snippet
                else:
                    ctx = _window(lines, line_no, SQL_WINDOW) or snippet
                if not looks_like_sql(ctx, lang, rel, hit_line=ln):
                    continue
            # K8：pom 里 <exclusion> 排除 MySQL 驱动是正确做法，不算残留
            if num == 'K8' and in_pom_exclusion(text, m.start()):
                continue
            # A2：Java 字符串赋值 `String sql = "select ... where a='"` 里，
            # 双引号是 Java 的定界符，内层 SQL 用单引号，本身没问题
            if num == 'A2' and a2_is_host_string(text, m.start()):
                continue
            in_comment = flags[line_no - 1] if 0 < line_no <= len(flags) else False
            hits.setdefault(num, []).append({
                'file': rel, 'line': line_no,
                'text': snippet, 'comment': in_comment,
            })
    return hits


def aggregate(all_hits, scanned_files):
    by_rule = OrderedDict()
    for num, rule in COMPILED.items():
        items = all_hits.get(num, [])
        real = [h for h in items if not h['comment']]
        by_rule[num] = {
            'num': num, 'cls': rule['cls'], 'level': rule['level'],
            'desc': rule['desc'], 'advice': rule['advice'],
            'manual': rule['re'] is None,
            'count': len(items), 'real_count': len(real),
            'files': len({h['file'] for h in items}),
            # 与 files 同一问题：注释命中会把文件数抬高，
            # 于是出现「12 处（13 个文件）」这种自相矛盾的抬头。
            # 报哪个数就用对应口径的文件数。
            'real_files': len({h['file'] for h in real}),
            # by_file / samples 都是截断视图，不是全量清单。
            # 早期版本没标出这一点，消费方（含本文件的 Markdown 渲染）
            # 会把"命中数之和 < count"误读成"还有未知来源的命中"。
            # 要全量就自己遍历 hits，别用这两个字段。
            'by_file': dict(Counter(h['file'] for h in items).most_common(10)),
            'by_file_truncated': len({h['file'] for h in items}) > 10,
            'by_file_top_n': 10,
            'samples': items[:5],
            'samples_truncated': len(items) > 5,
        }

    # 口径差异（故意保留，但必须写明）：
    #   🔴/🟡 用 real_count（剔除注释命中）——它们是“要改的活”，
    #   注释里的旧写法不需要改，算进去会虚高。
    #   🟢 用 count（含注释）——它是“核对项”，读者要知道这些写法在源码里
    #   出现了多少次（含被注释掉的），才能判断自己改完没。
    # 两套口径并存是有意的；报告头里已逐项标出。
    red = sum(v['real_count'] for v in by_rule.values() if v['level'] == '🔴' and v['cls'] != 'C')
    yellow = sum(v['real_count'] for v in by_rule.values() if v['level'] == '🟡' and v['cls'] != 'C')
    green = sum(v['count'] for v in by_rule.values() if v['cls'] == 'C')

    # 按文件汇总：区分"迁移残留"和"刻意保留的原件"。
    # 一个工程里同时存在 init.sql（MySQL 原件，正对照）和 init_dm.sql
    # 是正常的。若报告只给总数，读者会以为迁移没做完。
    #
    # 注意三点，早期版本都踩过：
    # 1. 必须直接遍历原始命中而不是 by_file——by_file 被截断到前 10 个文件，
    #    文件多的工程会漏算，导致 per_file 合计 ≠ 表头 red+yellow。
    # 2. 必须跳过注释命中，否则合计虚高（注释里的旧写法不计入 🔴/🟡）。
    # 3. 必须排除 C 类，C 类是"本来就该这样写"，不是残留。
    per_file = Counter()
    per_file_red = Counter()
    for num, items in all_hits.items():
        rule = COMPILED.get(num)
        if rule is None or rule['cls'] == 'C':
            continue
        if rule['level'] not in ('🔴', '🟡'):
            continue
        for h in items:
            if h['comment']:
                continue
            per_file[h['file']] += 1
            if rule['level'] == '🔴':
                per_file_red[h['file']] += 1

    return {
        'scanned_files': scanned_files,
        'rules': {k: v for k, v in by_rule.items()},
        'per_file': dict(per_file.most_common(20)),
        'per_file_red': dict(per_file_red.most_common(20)),
        'summary': {
            'scanned_files': scanned_files,
            'red': red, 'yellow': yellow, 'green': green,
            'rules_total': len(by_rule),
            'rules_hit': sum(1 for v in by_rule.values() if v['count']),
            'manual_rules': sum(1 for v in by_rule.values() if v['manual']),
            'files_with_red': len(per_file_red),
            'files_with_red_or_yellow': len(per_file),
        },
    }


CLS_TITLE = {
    'A': 'A 类 · 语法层（必改残留）',
    'B': 'B 类 · 函数层（需改写）',
    'C': 'C 类 · 实测可用（核对项，不是问题）',
    'D': 'D 类 · 风险模式（不报错但结果错）',
    'E': 'E 类 · 存储对象（整段改写，不是语句内替换）',
    'K': 'K 类 · 配置层（JDBC / 依赖 / 制品）',
}


def _cell(x):
    """表格单元格。GFM 在任何 `|` 处断格，代码跨度里的也一样断，
    所以 `CONCAT / ||`、`|| '` 这类片段会把整行拆成多余的列。"""
    return str(x if x is not None else '').replace('|', '\\|')


def _pick(count, real, cls):
    """该报哪个数。两套并存是 :512-:517 的有意设计，不是笔误：
      🔴/🟡（含非 C 的 K/A/B/D/E）报 real_count —— 那是「要改的活」，
              注释里的旧写法不用改，算进去会虚高；
      🟢（C）报 count —— 那是「核对项」，读者要知道含被注释掉的一共几处，
              才判断得出自己改完没。"""
    return count if cls == 'C' else real


def _cell_n(v):
    """表格单元格里的命中数。报该报的那个，另一个仅在不等时括注。"""
    n, r, cls = v['count'], v['real_count'], v['cls']
    shown = _pick(n, r, cls)
    if n == r:
        return str(shown)
    if cls == 'C':
        return str(shown) + '（其中注释内 ' + str(n - r) + ' 处）'
    return str(shown) + '（另有 ' + str(n - r) + ' 处仅在注释内）'


def _title_n(v):
    """规则抬头的「N 处（M 个文件）」。

    数与文件数必须同一口径，否则会印出「12 处（13 个文件）」——
    12 处命中不可能来自 13 个文件（:500 的 files 含注释命中）。
    非 C 规则全部命中都在注释里时不印「0 处」，改印「0 处需改」，
    因为这条规则能出现在报告里，恰恰是因为它有命中（:656）。
    """
    n, r, cls = v['count'], v['real_count'], v['cls']
    shown = _pick(n, r, cls)
    nf = v['files'] if cls == 'C' else v.get('real_files', v['files'])
    if n == r:
        return str(shown) + ' 处（' + str(nf) + ' 个文件）'
    note = ('其中注释内 ' + str(n - r) + ' 处' if cls == 'C'
            else '另有 ' + str(n - r) + ' 处仅在注释内，不计入需改')
    if cls != 'C' and shown == 0:
        # real_files 此时是 0，「同 0 个文件」自相矛盾，干脆不报价文件数。
        return ('0 处需改（' + str(n) + ' 处命中全在注释内，'
                '注释掉的旧写法不用改）')
    return str(shown) + ' 处（' + note + '；' + str(nf) + ' 个文件）'


def render_md(rep, roots):
    s = rep['summary']
    L = ['# MySQL → DM8 改造点扫描报告', '',
         f"- 扫描范围：{'、'.join('`' + str(r) + '`' for r in roots)}",
         f"- 扫描文件：**{s['scanned_files']}** 个",
         f"- 🔴 必改：**{s['red']}** 处 · 🟡 需确认：**{s['yellow']}** 处 "
         f"（两者均**不含注释命中**）· "
         f"🟢 实测可用命中：**{s['green']}** 处（**含注释命中**）",
         f"- 规则覆盖：**{s['rules_total']}** 条规则中 **{s['rules_hit']}** 条有命中；"
         f"另有 **{s['manual_rules']}** 条**无法自动判定、必须人工核对**"
         f"（这 {s['manual_rules']} 条的命中数恒为 0，**不在**上面 {s['rules_hit']} 条之内）",
         '',
         '> **这份报告的价值在于「全 0 的规则也逐条列出」**——它证明扫过，',
         '> 而不是证明没问题。只有一列 `0` 的规则表才能让你相信没有漏项。', '']

    # 覆盖率总表
    L.append('## 一、覆盖率总表')
    L.append('')
    L.append('| 编号 | 类 | 判定 | 形态 | 命中 | 文件数 | 建议 |')
    L.append('|---|---|---|---|---|---|---|')
    for num, v in rep['rules'].items():
        cnt = ('需人工' if v['manual']
               else _cell_n(v))
        # 文件数必须与命中数同口径，否则又印出「12 处（13 个文件）」。
        nf = v['files'] if v['cls'] == 'C' else v.get('real_files', v['files'])
        L.append(f"| {num} | {v['cls']} | {v['level']} | {_cell(v['desc'])} | {cnt} "
                 f"| {nf or '—'} | {_cell(v['advice'])} |")
    L.append('')
    L.append('> **本表「命中」列两套口径，与表头一致**：🔴/🟡 等非 C 规则报 **real_count**（不含注释命中，即「要改的活」）；🟢 C 类报 **count**（含注释命中，即「核对项数」）。两者不等时括注另一个数。故本列非 C 部分之和 = 表头 🔴+🟡，C 部分之和 = 表头 🟢。')
    L.append('')

    # 按文件 Top N —— 迁移漏项最先在这里显形
    if rep.get('per_file'):
        L.append('## 二、按文件汇总（问题最集中的文件）')
        L.append('')
        L.append('| 文件 | 🔴+🟡 命中 | 其中 🔴 |')
        L.append('|---|---|---|')
        red_by_file = rep.get('per_file_red') or {}
        for f, c in list(rep['per_file'].items())[:15]:
            L.append(f"| `{f}` | {c} | {red_by_file.get(f, 0)} |")
        L.append('')
        L.append(f"> 合计 🔴 {rep['summary']['red']} + 🟡 {rep['summary']['yellow']} = "
                 f"{rep['summary']['red'] + rep['summary']['yellow']} 处，"
                 f"分布在 {rep['summary'].get('files_with_red_or_yellow', '—')} 个文件"
                 f"（其中含 🔴 的文件 {rep['summary'].get('files_with_red', '—')} 个）。"
                 f"本表只列命中数最多的前 15 个，**表内数字之和小于合计是正常的**，")
        L.append('> 不要拿表内求和去核对表头。')
        L.append('')
        L.append('> **先看这一节再看规则细节。** 若某文件独占绝大多数命中，')
        L.append('> 通常不是"很多小问题"，而是"这个文件整体还没迁移"。')
        L.append('> 特别检查：工程里是否**同时存在** MySQL 原件（如 `init.sql`）')
        L.append('> 与 DM8 版本（如 `init_dm.sql`）。同时存在是正常的——原件留着')
        L.append('> 做对照与回滚基线；但报告必须点明，否则会被误读为漏改。')
        L.append('')

    # 分类明细
    for cls in ('K', 'A', 'B', 'D', 'E', 'C'):
        rows = [(n, v) for n, v in rep['rules'].items() if v['cls'] == cls]
        if not any(v['count'] for _, v in rows):
            continue
        L.append(f"## {cls} 节 · {CLS_TITLE[cls]}")
        L.append('')
        for num, v in rows:
            if not v['count']:
                continue
            tag = '（需人工核对）' if v['manual'] else ''
            L.append(f"### {num} {v['desc']}{tag} — {_title_n(v)}")
            L.append('')
            L.append(f"> {v['level']} · {v['advice']}")
            L.append('')
            L.append('| 文件 | 行 | 片段 |')
            L.append('|---|---|---|')
            for h in v['samples']:
                mark = ' `[注释内]`' if h['comment'] else ''
                L.append(f"| `{h['file']}` | {h['line']} | `{_cell(h['text'])}`{mark} |")
            if v['count'] > len(v['samples']):
                # 本表列的是全部命中（samples 取自 items），含注释命中，
                # 故合计等于 count。抬头报的可能是 real_count，两者不等时
                # 必须在这里点名合计，否则读者把列加起来会以为抬头少算了。
                rest = v['count'] - len(v['samples'])
                picked = _pick(v['count'], v['real_count'], v['cls'])
                tail_note = ''
                if picked != v['count']:
                    tail_note = (f"，本表合计 {v['count']} 处命中"
                                 f"（其中 {v['count'] - picked} 处在注释内）")
                L.append(f"| … | | 另有 {rest} 处{tail_note} |")
            L.append('')

    # C 类核对节
    crows = [(n, v) for n, v in rep['rules'].items() if v['cls'] == 'C' and v['count']]
    if crows:
        L.append('## 五、C 类核对：这些命中**是正常的**')
        L.append('')
        L.append('> C 类形态在 DM8 上**实测可用**，命中不代表要改。')
        L.append('> 要查的是另一个方向：**有没有被无谓改写**。')
        L.append('>')
        L.append('> 最容易白干的一条：`LIMIT m,n` 在 DM8 是**原生语法**，')
        L.append('> 被改成 `LIMIT n OFFSET m` 也能跑，但属于无收益改动，')
        L.append('> 且引入"改了没测"的风险（见 `fix-issue/dm8-015`）。')
        L.append('')
        L.append('| 编号 | 形态 | 命中 | 待确认 |')
        L.append('|---|---|---|---|')
        for n, v in crows:
            L.append(f"| {n} | {_cell(v['desc'])} | {_cell_n(v)} "
                     f"| 有无对应实测记录？ |")
        L.append('')
        L.append('> 本表「命中」列用 **count**（含注释命中），与表头 🟢 同一口径；若某行括注了「注释内 N 处」，说明该形态有 N 处只出现在被注释掉的代码里，改代码时不必管它，但统计时不能少算。')
        L.append('')
        L.append('**动作**：在风险矩阵的「已实测可用」区找到对应条目。')
        L.append('找不到就补一条实测，不要直接改写。')
        L.append('')

    # 人工核对节
    manual = [(n, v) for n, v in rep['rules'].items() if v['manual']]
    if manual:
        L.append('## 六、正则扫不出来、必须人工核对的规则')
        L.append('')
        L.append('> **不要把这一节当成"没问题"**。这几条是整张表里最容易漏、')
        L.append('> 后果又最重的（静默错误，不报错）。')
        L.append('')
        L.append('| 编号 | 形态 | 为什么要人工 |')
        L.append('|---|---|---|')
        why = {
            'D2': '要解析 SELECT 别名列表再和 GROUP BY 比对，跨子查询时正则不可靠',
            'D5': '要判断哪一列是非聚合列，涉及聚合函数识别与嵌套',
            'D6': '要拿 ORDER BY 项和 DISTINCT 投影列表求差集',
            'D10': '要知道实例 `LENGTH_IN_CHAR` 取值，且要判断列名中文语义',
            'K9': '要打开每个制品看 `BOOT-INF/lib`，不是文本扫描',
        }
        for n, v in manual:
            L.append(f"| {n} | {v['desc']} | {why.get(n, '—')} |")
        L.append('')

    # 已知限制：写清"哪些命中不该按字面读"，避免报告被误用
    L.append('## 七、已知限制（读报告前必看）')
    L.append('')
    L.append('1. **MySQL 原件与 DM8 版本同时存在是正常的。**')
    L.append('   `Install/db/init.sql`（MySQL 原件）留着做对照与回滚基线，')
    L.append('   `init_dm.sql` 才是上线脚本。判据看文件名与文件头，不看命中数。')
    L.append('2. **`[注释内]` 不计入 🔴/🟡**。注释里提到旧写法（解释"已修什么"）')
    L.append('   是正当的，报告仅罗列不计数。')
    L.append('3. **C 类（🟢）命中不是问题**，是"这里本来就该这样写"，')
    L.append('   用来反查有没有被无谓改写。')
    L.append('4. **正则只能扫"形态"，扫不出"语义"**。D2/D5/D6/D10/K9 必须人工，')
    L.append('   扫不出来不代表没有。')
    L.append('5. **本报告不连库**。任何"实测可用/不可用"的结论来自风险矩阵，')
    L.append('   换实例（`CASE_SENSITIVE`、`COMPATIBLE_MODE`、`LENGTH_IN_CHAR` 不同）')
    L.append('   必须重测关键项。')
    L.append('')

    return '\n'.join(L)


def main():
    # 必须在 parse_args() 之前：argparse 打印中文 help/错误信息时就会写 stdout，
    # 放到后面会让 `--help` 在 GBK 控制台上以 exit 1 崩掉（而不是 exit 0）。
    _utf8_streams()

    ap = argparse.ArgumentParser(
        description='MySQL → DM8 改造点扫描（只读，不连库，不改文件）')
    _add_args(ap)
    args = ap.parse_args()
    return _run(args)


def _utf8_streams():
    """让输出既不崩、又能被别的程序正确读走。

    两种场景要分开处理：

    * stdout **被重定向/接管道**（`> scan.json`、`| jq`）时，接收方按字节读，
      必须输出 UTF-8。若保留 Windows 默认 GBK，`--json-only` 出来的
      JSON 里中文是 GBK 字节，任何 UTF-8 解析器都会 UnicodeDecodeError。
    * stdout **是终端**时，Windows 控制台代码页多半是 GBK。这时候强写
      UTF-8 字节会显示成乱码，所以保留原编码，只把编不出来的字符
      （🔴🟡🟢 这类 GBK 没有的）替换掉。

    落盘文件在 write_text 处一律显式 encoding='utf-8'，不受这里影响。
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors='replace')
            else:
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def _add_args(ap):
    ap.add_argument('roots', nargs='+', help='源码目录或文件')
    ap.add_argument('--include-jars', nargs='*', default=None, metavar='DIR',
                    help='额外扫描这些目录下的 Spring Boot 制品（K9）')
    ap.add_argument('-o', '--out', default=None,
                    help='输出目录：同时写 dm8-scan.json 与 dm8-scan.md；不给则打印 Markdown')
    ap.add_argument('--json-only', action='store_true',
                    help='只向 stdout 打 JSON（供机器读）；与 -o 同时给时以 -o 为准')
    ap.add_argument('--max-bytes', type=int, default=8 * 1024 * 1024,
                    help='单文件上限，超过跳过（默认 8MB）')
    ap.add_argument('--fail-on-red', action='store_true',
                    help='有 🔴 命中时退出码 1（CI 门禁）')
    ap.add_argument('--tracked-only', action='store_true',
                    help='只扫 git 跟踪的文件（口径可复现；排除 build 产物与本地草稿）')
    ap.add_argument('--baseline', nargs='*', default=None, metavar='PATH',
                    help='已知正对照原件（如 Install/db/init.sql），命中单列统计、不计入合计')


def _run(args):

    all_hits = OrderedDict()
    scanned = 0
    skipped_big = 0
    skipped_untracked = 0

    base_hits = OrderedDict()
    tracked = _git_tracked(args.roots) if args.tracked_only else None
    baseline = {_norm(b) for b in (args.baseline or [])}

    for kind, path, entry in iter_files(args.roots, args.include_jars):
        rel = f'{Path(path).name}!{entry}' if kind == 'jar' else str(path)
        if tracked is not None and kind == 'src' and _norm(path) not in tracked:
            skipped_untracked += 1
            continue
        try:
            if kind == 'jar':
                with zipfile.ZipFile(path) as z:
                    raw = z.read(entry)
            else:
                if path.stat().st_size > args.max_bytes:
                    skipped_big += 1
                    continue
                raw = path.read_bytes()
        except (OSError, zipfile.BadZipFile, KeyError):
            continue
        text = raw.decode('utf-8', 'replace')
        lang = lang_of(entry or path)
        hs = scan_text(text, lang, rel, is_test_path(path))
        key = _norm(path)
        if key in baseline:
            for num, items in hs.items():
                for h in items:
                    h['baseline'] = True
                base_hits.setdefault(num, []).extend(items)
        else:
            for num, items in hs.items():
                all_hits.setdefault(num, []).extend(items)
        scanned += 1

    rep = aggregate(all_hits, scanned)
    if skipped_big:
        rep['skipped_big'] = skipped_big
    if skipped_untracked:
        rep['skipped_untracked'] = skipped_untracked
    if baseline:
        rep['baseline'] = {
            'files': sorted(baseline),
            'red': sum(len([h for h in v if not h['comment']])
                       for n, v in base_hits.items()
                       if COMPILED[n]['level'] == '🔴' and COMPILED[n]['cls'] != 'C'),
            'by_rule': {n: {
                'desc': COMPILED[n]['desc'], 'level': COMPILED[n]['level'],
                'count': len(v), 'real_count': len([h for h in v if not h['comment']]),
            } for n, v in base_hits.items()},
        }

    payload = {'roots': args.roots, **rep}
    if args.json_only:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'dm8-scan.json').write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        (out / 'dm8-scan.md').write_text(
            render_md(rep, args.roots), encoding='utf-8')
        s = rep['summary']
        print(f"扫描 {s['scanned_files']} 个文件 · 🔴 {s['red']} · "
              f"🟡 {s['yellow']} · 🟢 {s['green']} · "
              f"规则 {s['rules_hit']}/{s['rules_total']} 有命中 -> {out}")
    else:
        print(render_md(rep, args.roots))

    if args.fail_on_red and rep['summary']['red']:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
