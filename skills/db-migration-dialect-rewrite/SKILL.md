---
name: db-migration-dialect-rewrite
description: 针对风险矩阵中的某一类差异，给出 MySQL → 达梦 DM8 的改写建议 diff。不自动改码。核心纪律：先测后改——实测通过组（LIMIT/隐式转换/NOW）在 DM8 上多数可直接用，禁止照 PG 版"必改"清单动手。Stage 4 按类别调用。
---

# db-migration-dialect-rewrite

## 触发场景

- Stage 4 准备处理风险矩阵的某一类差异
- 需要"改哪里 / 怎么改"的具体建议
- 有人拿着 PG 版迁移经验要改 DM8 代码，需要纠偏

## 前置条件

- `project-docs/facts/YYYY-MM-DD-risk-matrix.md` 已按类别分组
- 已读 `docs/references/mysql-to-dm8-syntax-mapping.md` 与 `mysql-to-dm8-function-mapping.md`
- **能连 DM8 实测**（这是本技能与 PG 版最根本的差别）

## 输入

- 分组名（五组之一：实测通过 / 函数 / 语法与风险模式 / 保留字与引号 / 架构）
- 对应风险矩阵条目子集

## 前置纪律：先测后改

在给出任何改写建议前，先对每个条目问一句：**"这条我在 DM8 上跑过了吗？"**

- 跑过且通过 → 条目标 `实测可用，不改`，只在测试里补覆盖
- 跑过且报错 → 记下**原始错误码**，再改
- 没跑过 → 标 `待实测`，**不给改写建议**

违反此纪律的直接后果：把 `LIMIT m,n` 改成 `LIMIT n OFFSET m` 之类无谓改动，引入边界 bug；或照 PG 加 `::TEXT`，在 DM8 上变成硬报错。

## 差异点分组

五组**按处置方式**划分，与扫描器的类目字母（A/B/C/D/E/K，见工具包根 `SKILL.md`「类目字母表」）
**不是同一坐标轴**。对应关系如下，引用时一律用中文组名，不要用裸字母：

| 本文件分组 | 对应扫描器类目 | 处置 |
|---|---|---|
| 实测通过组 | **C 类**（实测可用） | 不改，只补测试覆盖 |
| 函数组 | **B 类**（函数层） | 必改 |
| 语法与风险模式组 | **A 类**（语法层）+ **D 类**（风险模式） | 必改 |
| 保留字与引号组 | **A14**（加引号的普通列名） | 高风险，需全局一致 |
| 架构组 | **E 类**（存储对象）+ 方案决策 | 不自动改写 |

历史上这五组曾写作「A~E 组」，与扫描器字母正好错位（本文件 A=不改，扫描器 A=必改），
是误改的高发点，故全部改为中文名。

### 实测通过组（对应扫描器 C 类）：不改，只补测试

| 项 | 实测结论 | 动作 |
|---|---|---|
| `LIMIT n` | ✅ 通过 | 不改 |
| `LIMIT m,n` | ✅ 通过（DM8 原生支持 MySQL 形态） | **不改** |
| `LIMIT ?`（绑定参数） | ✅ 通过 | 不改 |
| 子查询内 `LIMIT` | ✅ 通过 | 不改 |
| `CURRENT_TIMESTAMP` | ✅ 10 处已实测通过（`2026-11-24` 报告只记 10 处）、第 11 处 `OrderMgr.java:94` 在 `<commit>^` 上本就是 `NOW()`，是 `<commit>` 把它一并转成 `CURRENT_TIMESTAMP` 的（`git show <commit>` 可见 `NOW() > expected_end_date` → `CURRENT_TIMESTAMP > expected_end_date`），并非该提交新增的代码；未单测仅指它不在 `2026-11-24` §6.2 的 10 处样本内 | 不改 |
| `TO_CHAR` / `TO_DATE` | ✅ 通过 | 不改（但要查格式符） |
| `CONCAT(a,b)` / `a \|\| b` | ✅ 通过 | 不改 |
| 窗口函数 | ✅ 支持 | 不改 |
| 隐式类型转换 | ✅ **宽松**（比 PG 宽得多） | 不改 |
| `NOW()` | ✅ 可用 | 可改可不改，建议统一为 `CURRENT_TIMESTAMP` |

**实测通过组是本工具包与瀚高版最大的操作差异。** PG 版把 `LIMIT m,n` 列为"必改"，把隐式转换列为"必加 `::TEXT`"——这两条在 DM8 上都是错的。DM8 的隐式转换宽松，加了 `::TEXT` 反而语法报错（`::` 是 PG 语法）。

### 函数组（对应扫描器 B 类）：必须改写

| 原 | 改为 | 陷阱 |
|---|---|---|
| `DATE_FORMAT(d, '%Y-%m-%d')` | `TO_CHAR(d, 'YYYY-MM-DD')` | 格式符整表重映射，`%i`→`MI`（最易错）、`%H`→`HH24`、`%s`→`SS` |
| `STR_TO_DATE(s, '%Y-%m-%d')` | `TO_DATE(s, 'YYYY-MM-DD')` | 同上 |
| `IFNULL(a,b)` | `NVL(a,b)` 或 `COALESCE(a,b)` | `COALESCE` 更通用，多参数 |
| `IF(c,a,b)` | `CASE WHEN c THEN a ELSE b END` | — |
| `GROUP_CONCAT(x)` | `WM_CONCAT(x)` | 分隔符默认 `,`；`WM_CONCAT` 不保证顺序 |
| `GROUP_CONCAT(x ORDER BY y)` | `LISTAGG(x, ',') WITHIN GROUP (ORDER BY y)` | 需要顺序必须用 `LISTAGG` |
| `FIND_IN_SET(x, csv)` | `INSTR(',' \|\| csv \|\| ',', ',' \|\| x \|\| ',') > 0` | **必须两端包逗号**，否则 `12` 会匹配到 `,12,3` 里的 `1` |
| `LOCATE(a, b)` | `INSTR(b, a)` | **参数顺序相反**，静默错，必须逐处核对 |
| `SUBSTRING_INDEX(s, d, n)` | `SUBSTR` + `INSTR` 组合 | `INSTR` 返回 0 时要保护，否则截出空串或错位 |
| `CURDATE()` / `CURTIME()` | `CURRENT_DATE` / `CURRENT_TIME` | — |
| `DATE_ADD(d, INTERVAL n DAY)` | `DATEADD(DAY, n, d)` | 参数顺序变 |
| `DATE_SUB(...)` | `DATEADD(DAY, -n, d)` | — |
| `UNIX_TIMESTAMP(d)` | `DATEDIFF(SS, '1970-01-01 08:00:00', d)` | 时区偏移要算，见下 |
| `FROM_UNIXTIME(n)` | `DATEADD(SS, n, '1970-01-01 08:00:00')` | 同上 |
| `LAST_INSERT_ID()` | Mapper `useGeneratedKeys="true" keyProperty="id"` | 不是 SQL 改写，是配置改写 |
| `REGEXP` / `RLIKE` 中缀 | `REGEXP_LIKE(col, pat)` | 变成函数形态 |
| `DATABASE()` | `SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())` | — |
| `TRUNCATE(x, n)`（数值截断） | `TRUNC(x, n)` | 注意别和 `TRUNCATE TABLE` 混 |
| `LIMIT` 用于 `UPDATE`/`DELETE` | 子查询限定 `WHERE id IN (SELECT id ... WHERE ROWNUM <= n)` | DM8 的 `UPDATE/DELETE ... LIMIT` 不支持 |

### 语法与风险模式组（对应扫描器 A 类 + D 类）：必改

| 原 | 改为 | 说明 |
|---|---|---|
| 反引号 `` `col` `` | 去反引号写成 `col` | **不要**改成双引号（PG 做法）；只有保留字才加双引号 |
| `AUTO_INCREMENT` | `IDENTITY(1,1)` | 见 schema-convert |
| `ON DUPLICATE KEY UPDATE` | `MERGE INTO` | 见下方模板 |
| `REPLACE INTO` | `MERGE INTO` 或 `DELETE`+`INSERT` | — |
| `INSERT IGNORE` | `MERGE INTO ... WHEN NOT MATCHED THEN INSERT` | — |
| `UPDATE t1 JOIN t2 SET ...` | `MERGE INTO` 或 `UPDATE t1 SET ... WHERE EXISTS (...)` | DM8 支持部分多表 UPDATE，先实测 |
| `STRAIGHT_JOIN` / `USE INDEX` / `FORCE INDEX` | 删除 | 优化器提示无效 |
| 双引号字符串字面量 `"%"` | `'%'` | 双引号在 DM8 是标识符 |
| `GROUP BY` 引用 SELECT 别名 | 改真实表达式 | `[-2111] 无效的列名[别名]` |
| `GROUP BY 1`（序号） | 改真实表达式 | `不是 GROUP BY 表达式` |
| `SELECT t.* ... GROUP BY t.id` | `DISTINCT` 或 `EXISTS` | 语法非法 |
| 非聚合列不在 `GROUP BY` | 补进 `GROUP BY` 或用聚合函数 | DM8 严格，同 PG |
| `DISTINCT` + `ORDER BY` 非投影列 | 把排序列加进 `SELECT` | `ORDER BY项不在DISTINCT查询项中` |
| `col != ''` / `col = ''` | `LENGTH(col) > 0` / `col IS NULL` | **静默 0 行**，最危险 |
| 布尔表达式排序 `ORDER BY flag` | `ORDER BY CASE WHEN flag THEN 0 ELSE 1 END` | — |
| `CREATE TABLE IF NOT EXISTS` | 删除，改脚本头声明前提 | 不支持 |
| `CREATE INDEX ... WHERE ...` | 删 `WHERE` | `[-2007]` |
| `--` 注释后紧跟字符 | 统一 `-- ` 加空格 | 部分场景解析失败 |

`MERGE INTO` 模板：

```sql
MERGE INTO work_order t
USING (SELECT #{id} AS id FROM DUAL) s
ON (t.id = s.id)
WHEN MATCHED THEN
  UPDATE SET t.title = #{title}, t.update_time = CURRENT_TIMESTAMP
WHEN NOT MATCHED THEN
  INSERT (id, title, cr_time) VALUES (#{id}, #{title}, CURRENT_TIMESTAMP);
```

### 保留字与引号组（对应扫描器 A14）：高风险，需全局一致

见 schema-convert §5。要点重复一次，因为这里最容易出问题：

- 默认**不加引号**
- 只对实测报错的列加引号
- 加引号的列必须在 **DDL / Mapper XML / `@TableField`** 三处完全一致
- 反引号批量替换时**禁止** `\`(\w+)\`` → `"$1"` 一刀切；正确是 → `$1`，然后对报错的单独加引号

批量替换的正确三步：

```bash
# 1. 先只删反引号，保留原大小写
#    人工或脚本把 `xxx` 替换为 xxx
# 2. 编译 + 跑集成测试，收集所有 [-2111] 报错
# 3. 只对实测报错的表名/列名加双引号；引号内大小写必须与 DDL 完全一致
#    （本工程是表名 user，小写："user"）。加"USER" 会建出另一张表。三处同步
```

### 架构组（对应扫描器 E 类 + 方案决策）：不自动改写

| 项 | 处理 |
|---|---|
| 存储过程 / 函数 | 不自动翻译，单独立项；DM8 语法接近 Oracle，不能套 PG |
| 触发器 | 同上 |
| `EVENT`（MySQL 定时任务） | DM8 用 `JOB`（`DBMS_JOB` / `DBMS_SCHEDULER`），需方案 |
| `SELECT ... FOR UPDATE` | DM8 支持，实测确认锁行为 |
| `LOCK IN SHARE MODE` | 改 `FOR UPDATE` 或去掉，实测 |
| 显式隔离级别 | DM8 支持 `SET TRANSACTION ISOLATION LEVEL`，确认语义 |
| 全文检索 `MATCH ... AGAINST` | 改用 `CONTAINS`（需全文索引）或应用层 |

## 执行步骤

### 1. 定位条目并分组

从风险矩阵筛出指定类别，归入上述五组。**实测通过组条目不是"无风险"，是"实测通过但需要测试覆盖"**，不能直接关闭。

### 2. 逐条实测（语法与风险模式组、实测通过组必须）

对每个待定条目，在 DM8 上执行最小可复现 SQL：

```sql
-- 注：示例列名取自被测工程 DDL（work_order.cr_time）；换工程按自己 DDL 改
-- 例：验证 LIMIT m,n
SELECT * FROM work_order ORDER BY id LIMIT 10, 20;
-- 例：验证空串语义
SELECT COUNT(*) FROM work_order WHERE title != '';
-- 例：验证 GROUP BY 别名
SELECT TO_CHAR(cr_time,'YYYY-MM') m, COUNT(*) FROM work_order GROUP BY m;
```

记录：通过 / 报错码 / 结果是否与 MySQL 一致。

### 3. 产出改写建议

每条格式：

```
条目 ID：M-012
文件：StatisticsCenter/StatisticsCenter-Web/src/main/resources/mapper/StatisticsMapper.xml
位置：第 7 行
分组：函数组
实测：DM8 8.1.4.80 执行原 SQL → 报错 [-2007]？/ 通过但结果不同？
原 SQL（MySQL 阶段）：
    SELECT DATE_FORMAT(work_order.cr_time,'%Y-%m-%d') AS time_str,
           COUNT(*) FROM work_order GROUP BY DATE_FORMAT(work_order.cr_time,'%Y-%m-%d')
建议（DM8）：
    - SELECT DATE_FORMAT(work_order.cr_time,'%Y-%m-%d') AS time_str, COUNT(*) ... GROUP BY DATE_FORMAT(...)
    + SELECT TO_CHAR(work_order.cr_time,'YYYY-MM-DD') AS time_str, COUNT(*) ... GROUP BY TO_CHAR(work_order.cr_time,'YYYY-MM-DD')
风险：%m/%i/%s 易混，需全工程 grep 同类调用
影响面：6 处同类 `TO_CHAR(...cr_time...)`，均在 `StatisticsMapper.xml`（:7、:28、:187、:210、:404、:418）；另有 2 处 `TO_CHAR(MAX(operatedate),...)` 在 `KnowledgeBrowseRecordMapper.xml:7` / `KnowledgeDownloadRecordMapper.xml:7`
参考：docs/references/mysql-to-dm8-function-mapping.md
```

实测通过组条目格式改为：

```
条目 ID：M-020
分组：实测通过组（不改）
实测：DM8 8.1.4.80 执行 `... LIMIT 10,20` → 通过，返回 20 行
建议动作：不改 SQL；在 <你的 Mapper 对应测试类>IT 补一条分页用例
证据：<执行时间> <实例> 返回行数 20
```

### 4. 影响面评估

- 单文件改动量
- 跨文件连带（改函数要 grep 全部同类调用）
- 是否影响导出/统计等下游（数值必须与 MySQL 逐项相等）
- 测试影响范围

### 5. 产出清单

写入 `project-docs/plans/YYYY-MM-DD-stage4-<category>-rewrite.md`：

```markdown
# Stage 4 - <类别> 改写清单

## 概览
- 条目数 N / 实测通过不改 M / 需改写 K / 待决策 J
- 预估工时

## 逐条建议
（按上面格式）

## 执行顺序
先改影响面大的（函数类），再改点状的（单处语法）

## 测试策略
- 每条改写都要有对应集成用例
- 数值类改写必须与 MySQL 基线逐项对比

## Commit 建议
按类别拆 commit，不要和无关改动混在一起（R-122）
```

## 输出

- `project-docs/plans/YYYY-MM-DD-stage4-<category>-rewrite.md`
- 控制台摘要：条目数、实测通过数、需改数、待决策数

## 约束

- **绝对不直接改代码**
- **实测通过组不得写"无需处理"**，要写"实测通过 + 需补测试"
- **语法与风险模式组不得照抄 PG 结论**：反引号不加双引号、`LIMIT` 不改、隐式转换不加 `::`
- 所有建议必须引用 `references/` 或实测记录作为依据
- diff 用 unified 格式
- 不确定的标 `待实测` / `需决策`，不要猜

## 人工复核清单

1. 实测通过组有没有被误当"无风险"直接关闭
2. 有没有"觉得应该改"但没实测就改了的条目（最危险）
3. `LOCATE`/`INSTR` 参数序是否逐处核对
4. `FIND_IN_SET` 是否两端包了逗号
5. 日期格式符是否逐字符对照（`%i` vs `MI`）
6. 空串改写是否真的语义等价（`LENGTH(x) > 0` vs `x != ''`，注意 `x` 为 NULL 时差异）
7. 加引号是否三处一致
8. 改 `GROUP BY` 时是否顺手把 `MAX()` 用错（会导致统计数值变化）

## 后续

→ 人工 review 后按清单执行
→ 每条改动配套集成测试
→ 全类别闭环后进入 Stage 5 `db-migration-verify`
