---
name: db-migration-self-check
description: 交付前的 MySQL 方言遗漏自检。扫描 Mapper XML、注解 SQL、内嵌 SQL，按 DM8 实测结论分类输出报告。与瀚高版的关键差别：DM8 没有"厂家兼容脚本白名单"可依赖，因此"实测可用"必须来自本工程实测记录，不能来自函数清单推测。
---

# db-migration-self-check

## 触发场景

- Stage 5 验收通过，交付前最后一遍扫
- 怀疑某轮改造漏了文件或漏了 `<if>` 分支
- 有人 review 时问"你怎么证明没有残留 MySQL 方言"

## 前置条件

- Stage 4 方言适配完成
- 风险矩阵可读（提供"已实测可用"清单）
- `fix-issue/` 可读（提供已知问题关联）

## 扫描范围

| 类型 | 匹配 |
|---|---|
| MyBatis XML | `**/*Mapper.xml`、`**/*mapper.xml`、`**/mapper/**/*.xml` |
| Mapper 接口注解 | `@Select` / `@Insert` / `@Update` / `@Delete` / `@Provider` |
| JPA `@Query` | `**/*Repository.java` |
| 内嵌 SQL | Java 中含 `"SELECT` / `"INSERT` / `"UPDATE` / `"DELETE` 的字面量 |
| DDL / 脚本 | `**/*.sql`（含 `Install/db/`、`db/migration/`） |
| 存储对象（E 类） | 上述 `.sql` 里的 `CREATE TRIGGER` / `PROCEDURE` / `FUNCTION` / `EVENT`、`DELIMITER` |

## 执行步骤

### 1. 文件发现

```bash
rg -l '<mapper' --glob '*.xml'
rg -l '@Select|@Insert|@Update|@Delete|@Query' --glob '*.java'
rg -l '"(SELECT|INSERT|UPDATE|DELETE) ' --glob '*.java'
rg --files -g '*.sql'
```

记录文件清单与总数，写进报告开头（这是"覆盖完整性"的证据）。

### 2. 语法层扫描（A 类，必改残留）

> 本文件的 A/B/C/D/E/K 类与 `scripts/dm8_scan.py`、`self-check-rules.md` 完全一致，
> 是工具包的**唯一类目字母体系**（见根 `SKILL.md`「类目字母表」）。
> `db-migration-sql-scan` 与本文件历史上曾用同一批字母表示别的东西（如 E=保留字、G=测试违规），已统一。

按 `self-check-rules.md` 的 A1–A16 逐条扫描。

每条命中记录：`文件:行 / 上下文 2-3 行 / 规则号 / 建议`。

**注释过滤**（必须做，否则误报淹没真问题）：

- XML `<!-- ... -->`
- Java `//`、`/* ... */`
- SQL `-- ...`

### 3. 函数层扫描（B 类）

按 `self-check-rules.md` B1–B19。命中即"需确认"，附替代写法。

**与瀚高版的关键差异**：DM8 没有厂家提供的 MySQL 兼容函数脚本，所以**不存在"兼容白名单"这一类**。瀚高版把 `IFNULL`/`IF`/`GROUP_CONCAT` 归入"脚本已覆盖，不改"，DM8 必须改。

### 4. 实测通过清单核对（C 类）

这一类是本工具包特有的，**不是扫描结果，是与风险矩阵比对**：

对命中 `LIMIT` / `NOW()` / `CURRENT_TIMESTAMP` / `CONCAT` / 窗口函数 / 隐式转换的每一处，查风险矩阵里是否有对应的实测记录：

| 情况 | 判定 |
|---|---|
| 有实测记录且通过 | 标 🟢 `实测可用`，附实测记录 ID |
| 有实测记录但报错 | 标 🔴 `实测失败未改`——**这是漏改** |
| 无实测记录 | 标 🟡 `待实测` |

第三类不允许在交付报告里留白，必须补测。

### 5. 风险模式扫描（D 类）

按 `self-check-rules.md` 的 D 类规则（**D1–D14**，其中 D11–D14 仅在测试目录内成立），命中后到 `fix-issue/` 找关联条目并附路径。

D2 / D5 / D6 / D10 无法用单条正则判定，**扫不出来不代表没有**，必须人工核对（`scripts/dm8_scan.py` 会把它们单列在报告第六节）。K 类的 `K9`（制品内驱动缺失/残留）同理，且更隐蔽——它要读 jar 内部的 `BOOT-INF/lib`，扫源码时**一条也看不到**，必须带 `--include-jars` 跑，否则漏扫会被读成“0 命中”。

DM8 专有的 D 类（比瀚高版多，因为这些是实测踩过的）：

- `col != ''` / `col = ''` → 静默 0 行（D1）
- `GROUP BY` 别名 / 序号（D2 / D3）
- `SELECT t.* ... GROUP BY`（D4）
- 非聚合列未入 `GROUP BY`（D5）
- `DISTINCT` + `ORDER BY` 非投影列（D6）
- `ORDER BY` 无唯一列（分页不稳，D7）
- 布尔排序（D8）
- `--` 注释无空格（D9）
- 中文字符串长度（`LENGTH_IN_CHAR=0` 时按字节，D10）
- 测试代码内 DDL / 影子表 / `@MockBean` 替数据源 / `@ActiveProfiles`（D11–D14）

> 注：`::`（PG 语法混入）、`CREATE INDEX ... WHERE`、`CREATE ... IF NOT EXISTS`、
> 双引号字符串字面量这四条属于 **A 类语法层**（A15 / A9 / A11 / A2），不在 D 类里。
> 早期版本把它们混写在 D 类下，容易造成"按 D 类扫就能覆盖"的误解。


### 6. 汇总去重

- 同文件同行多次匹配合并
- 剔除注释内命中
- 按分类计数
- **反向核对**：把 `self-check-rules.md` 每条规则都列出，标注"命中 N / 无命中"，证明扫描覆盖完整（这是防"漏扫"的自我证明）

### 7. 生成报告

写入 `project-docs/reports/YYYY-MM-DD-dm8-dialect-self-check.md`：

```markdown
# DM8 方言自检报告

项目：<名>
扫描时间：<ts>
实例：<DM8 版本> / CASE_SENSITIVE=<v> / LENGTH_IN_CHAR=<v>
扫描文件数：N（XML a 个 / Java b 个 / SQL c 个）

## 一、摘要

| 分类 | 命中 | 说明 |
|---|---|---|
| 🔴 语法层残留（必改） | n | |
| 🟡 函数层（需确认） | n | |
| 🟢 实测可用（已核对） | n | 附实测记录 |
| 🟡 待实测 | n | 交付前必须清零 |
| ⚠️ 风险模式 | n | 附 fix-issue |
| 🔴 测试违规 DDL | n | blocker |

## 二、详细发现
（按分类逐条）

## 三、规则覆盖自查
| 规则 | 描述 | 命中 |
|---|---|---|
| A1 | 反引号标识符 | 0 |
| A2 | 双引号字符串字面量 | 3 |
| ... | | |
（全部规则列出，无命中写 0）

## 四、结论
- 交付前必须清零项：<清单>
- 可接受的残留：<清单 + 理由>
```

## 输出

- `project-docs/reports/YYYY-MM-DD-dm8-dialect-self-check.md`
- 控制台摘要：命中分布、🔴 数量、待实测数量、高风险 Top 10

## 约束

- **仅出报告**，不改代码
- **不阻断交付流程**，但报告里"待实测"与"🔴 残留"必须为零才能签字（这是人工门禁，不是脚本门禁）
- 必须扫描 `<if>` / `<foreach>` / `<choose>` 内部 SQL
- 假阳性标"需人工复核"
- **不得把 `LIMIT` 记为残留**（DM8 原生支持）；若前一轮改造把 `LIMIT` 改了，这里要标"疑似无谓改写"提醒复核
- 规则表必须完整列出，无命中也要写 0

## 人工复核清单

1. 有没有文件根本没被扫到（新加的模块、`resources` 之外的目录）
2. `LIMIT` 是否被误报为残留
3. 前一轮是否把反引号替换成了双引号（这是要抓的重点回归）
4. 是否有 `::` 混入（照 PG 改的痕迹）
5. 测试代码 DDL 是否清零
6. 待实测项是否真的都测了，还是被标成"可接受残留"糊过去

## 后续

→ 人工 review
→ 🔴 项回 Stage 4
→ 清零后进入 `db-migration-verify`
