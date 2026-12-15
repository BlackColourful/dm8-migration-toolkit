---
updated: 2026-12-03
stage: 0-kickoff
---

# Stage 0 — 立项与摸底

**目标：产出事实，不产出方案。** 本阶段的输出如果混进了"建议"，后面的估算全部失真。

## 0.1 目标库确认

必须拿到并在 `project-docs/facts/YYYY-MM-DD-dm8-instance.md` 记录以下值。**拿不到的项标 `未知`，不要填默认值。**

```sql
-- 大小写敏感（建库后不可改，决定整个引号策略）
SELECT SF_GET_CASE_SENSITIVE_FLAG();

-- 实例参数
SELECT PARA_NAME, PARA_VALUE FROM V$DM_INI
 WHERE PARA_NAME IN ('PAGE_SIZE','UNICODE_FLAG','LENGTH_IN_CHAR',
                     'BLANK_PAD_MODE','COMPATIBLE_MODE','PWD_POLICY');

-- 版本与角色
SELECT * FROM V$INSTANCE;
SELECT STATUS$, MODE$ FROM V$DATABASE;       -- PRIMARY / STANDBY
```

| 参数 | 为什么必须先拿到 | 典型取值 |
|---|---|---|
| `CASE_SENSITIVE` | 决定裸标识符是否折叠为大写，进而决定引号策略 | `1`（敏感）/ `0`（不敏感） |
| `PAGE_SIZE` | 决定单行上限与大字段性能，**不可改** | 8 / 16 / 32（KB） |
| `UNICODE_FLAG` | 字符集，四字节字符可存性 | 0 = UTF-8 |
| `LENGTH_IN_CHAR` | `VARCHAR(n)` 按字符还是字节计长 | 0 / 1 |
| `BLANK_PAD_MODE` | 字符串比较与索引行为 | 0 / 1 |
| `COMPATIBLE_MODE` | 是否开了 MySQL 兼容 | `0` 常见；**不要在共享实例上改** |
| 角色 | 备库拒绝所有 DDL | PRIMARY / STANDBY |

**硬门禁**：`CASE_SENSITIVE`、`PAGE_SIZE`、角色三项必须已知。缺 `CASE_SENSITIVE` 就不可能有正确的引号策略；缺角色就可能把 DDL 打在备库上白跑。

### 0.1.1 同实例其他 schema 的现状（易漏）

如果目标实例上已有别的库（尤其是厂家迁移工具产出的库），必须抽样检查它们的标识符大小写分布，因为这决定了本次是否必须沿用同一风格：

```sql
-- 列名大小写分布，判断实例上的既有风格
SELECT CASE WHEN COLUMN_NAME = UPPER(COLUMN_NAME) THEN 'UPPER'
            WHEN COLUMN_NAME = LOWER(COLUMN_NAME) THEN 'LOWER'
            ELSE 'MIXED' END AS STYLE, COUNT(*)
  FROM ALL_TAB_COLUMNS
 WHERE OWNER = '<SCHEMA>'
 GROUP BY 1;

-- 当前 schema 名（注意返回的是大写）
SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID());
```

实测要点：
- DM8 的 **schema 名大小写敏感**。`jdbc:dm://host:5236/app_schema` 会报 `无效的模式名[app_schema]`，必须写成 `/APP_SCHEMA`。**登录名不敏感，schema 名敏感**，两者别混。
- 厂家工具产出的库常常是**小写 + 加引号**，此时裸名访问会失败（`无效的列名[AGE]`、`无效的表或视图名[...]`），必须带引号访问。
- 若既有库是小写风格而本次工程用裸名折叠大写，**两者不能共存于同一 schema 的同一张表**，必须选边。选裸名（大写）的理由见 0.3。

## 0.2 持久层盘点

产出一张表，逐项填实：

| 项 | 取值 | 影响 |
|---|---|---|
| ORM 框架与版本 | 例：MyBatis-Plus 3.4.x / Hibernate 5.4.18 | 决定方言配置点 |
| BaseMapper 数量 | | 自动 CRUD 不用改，但列名必须与 DDL 对齐 |
| XML Mapper 数量 / 语句数 | | 方言改写主战场 |
| 注解 SQL 数量 | | 易漏，需单独 grep |
| `JdbcTemplate` / 原生 SQL | | 参数绑定类型差异 |
| 手写分页 | 有无 | 有则需要验证 `LIMIT` / `ROWNUM` |
| 自研 `DbType` 枚举 | 有无 | 有则必须加 `DM` 分支 |
| 存储过程 / 触发器 / EVENT | 有无 | 需独立决策，不自动翻译 |
| 多数据源 | 有无 | 方言配置要逐数据源 |
| 初始化 SQL / Flyway / Liquibase | 有无 | 建库脚本归属 |

扫描命令（示例）：

```bash
# 注解 SQL
rg -n "@(Select|Insert|Update|Delete)\s*\(" --type java
# 自研 DbType 分支
rg -n "DbType\.(MYSQL|POSTGRE_SQL|ORACLE)" --type java
# XML 语句数
rg -c "<(select|insert|update|delete)\b" -g "*.xml"
```

## 0.3 MySQL 特性依赖扫描

运行扫描脚本，产出风险矩阵骨架：

```bash
python -I <toolkit>/scripts/dm8_scan.py <工程目录> \
  --tracked-only \
  --baseline Install/db/init.sql \
  -o project-docs/facts
```

两个参数都必须给，否则数字不可比：

> `--tracked-only` 只扫纳入版本库的文件（避免把临时脚本、构建产物算进来）；
> `--baseline` 指向**迁移前的原始 SQL**，把它单列成"基线"，否则历史 MySQL 脚本
> 会被算成本次迁移的待改点，红色数字虚高数十倍。

扫描规则分三级：`must`（必改）/ `should`（需验证）/ `info`（仅提示）。**扫描结果只是候选，不是结论**——Stage 2 与 Stage 4 要用真实库把 `should` 逐条判掉。

### 0.3.1 标识符引号策略的预决策

这一条必须在 Stage 0 定，否则 Stage 3 会返工。判断流程：

```
实例 CASE_SENSITIVE = 0 ?
├─ 是 → 裸名即可，引号策略影响小
└─ 否（=1，敏感）
   ├─ 全裸名 → DM8 折叠为大写，代码裸名同样折叠为大写 → 一致 ✅
   └─ 加引号 → 建出小写/混合列，代码裸名折叠大写 → 不一致 ❌
```

**结论：一律裸名建表，由 DM8 折叠为大写。** 仅在裸名撞保留字导致语法错误时才加引号，且加引号的列必须在代码里同步加引号。

实测的保留字边界（同一实例上跑出来的）：

| 写法 | 结果 |
|---|---|
| `status`（裸名） | ✅ 正常，折叠为 `STATUS` |
| `"status"` | ❌ 建库阶段可能"成功"，但后续裸名 SQL 报 `[-2111] 无效的列名[STATUS]` |
| `"STATUS"` | ✅ 可用，但没必要 |
| `user`（裸名） | ❌ `语法分析出错` |
| `"user"` | ✅ 唯一必要的加引号项 |

**最危险的中间态**：原脚本给 `status`/`type`/`level`/`option` 加了引号，建库脚本跑完看起来"成功"（49 条里绝大多数不报错），实际产出的库应用完全不能用。判定方法见 `sop/stage-3-schema-migration.md` §3.5。

### 0.3.2 需要人工确认的高风险特性

扫描只能发现"用了"，不能判断"DM8 到底认不认"。以下必须进 Stage 4 的验证清单：

- `LIMIT` 的三种形态（`LIMIT ?`、`LIMIT m,n`、子查询内）
- `REGEXP` / `RLIKE`
- 隐式类型转换（字符串参数与数值列比较）
- `NOW()` / `SYSDATE` / `CURRENT_TIMESTAMP` 的精度与语义
- `GROUP BY` 别名、`GROUP BY` 序号、`SELECT *` + `GROUP BY 主键`
- 双引号字符串字面量（`WHERE x = "abc"`，MySQL 宽容，DM8 视为标识符）

## 0.4 测试基线评估

回答四个问题：

1. 现有集成测试是否打真实库？（否 → Stage 1 要新建）
2. 现有测试是否用 `@MockBean` 替数据源、Testcontainers、H2/HSQLDB？（是 → 这些测试对迁移无价值，需替换或标注为无效覆盖）
3. 现有测试是否自建库表？（是 → blocker，Stage 1 必须先清理）
4. 核心业务闭环（增删改查 + 分页 + 统计 + 模糊查询 + 导出）是否有覆盖？缺口列进 `test-gap`。

产出：`project-docs/facts/YYYY-MM-DD-test-gap.md`（模板 `../templates/test-gap-template.md`）。

## 0.5 SQL 仓清点

| 位置 | 数量 | 备注 |
|---|---|---|
| 建表脚本 | | 是否幂等（有无 `DROP ... IF EXISTS`） |
| 索引脚本 | | 语句数 / 对象数分别记 |
| 视图脚本 | | 是否 `CREATE OR REPLACE` |
| 种子数据 | | 是否涉及自增列显式赋值（`IDENTITY_INSERT`） |
| Flyway / Liquibase 迁移目录 | | 是否需要分方言目录 |
| 初始化 SQL（`spring.sql.init` / `schema.sql`） | | 应用启动时是否自动执行 |

**注意脚本幂等性与"目标 schema 必须为空"的矛盾**：若建表脚本以 `DROP TABLE IF EXISTS` 开头，它只能打在空 schema 上。要在事实文件里写明这条使用前提，否则运维在已有数据的库上执行会清库。

## 0.6 出口检查

- [ ] 实例参数六项已知，`CASE_SENSITIVE` / `PAGE_SIZE` / 角色三项无未知
- [ ] 同实例既有 schema 的标识符风格已抽样记录
- [ ] 持久层盘点表填满，无空行
- [ ] 扫描脚本已跑，风险矩阵骨架已生成
- [ ] 引号策略已预决策，并写明理由
- [ ] 测试基线四问已答，缺口已记录
- [ ] SQL 仓已清点，脚本使用前提已写明
- [ ] **不存在未记录的 schema 缺口**（缺表、缺列、缺视图）

最后一条是硬门禁：发现 Mapper 引用的表/列在目标 DDL 中不存在，**停下来补齐，不要带病进 Stage 1**。后续所有验证都建立在这张 schema 上。

## 输出

- `project-docs/facts/YYYY-MM-DD-dm8-instance.md`
- `project-docs/facts/YYYY-MM-DD-persistence-inventory.md`
- `project-docs/facts/YYYY-MM-DD-dm8-scan.md` / `.json`
- `project-docs/facts/YYYY-MM-DD-risk-matrix.md`（初版，仅有候选条目）
- `project-docs/facts/YYYY-MM-DD-test-gap.md`

## 相关文档

- DM8 特性边界总览（迁入视角，含框架层与测试基础设施）：`../references/dm8-compatibility.md`
- 实例参数查询命令：`../references/dm8-instance-parameters.md`
- 工程基线模板：`../templates/baseline-template.md`

## 后续

→ Stage 1：`sop/stage-1-test-baseline.md`
