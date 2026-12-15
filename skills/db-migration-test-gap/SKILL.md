---
name: db-migration-test-gap
description: 对比 Mapper/DAO 方法与现有测试覆盖，输出"测试缺口清单"，并按 DM8 迁移风险（而非通用"用了 MySQL 特性"）给缺口打优先级。Stage 1 测试兜底前使用。核心判定：既不能建库建表，也不能依赖 MySQL 特有语义——因为这套测试要原样打到 DM8 上做双轨对照。
---

# db-migration-test-gap

## 触发场景

- Stage 0 基线三件套已产出
- Stage 1 测试兜底开始前
- 怀疑"这个 Mapper 到底有没有真测过"

## 前置条件

- 已执行 `db-migration-baseline`
- 已有风险矩阵骨架（`db-migration-sql-scan` 产出的分类命中，至少 A/B/E 类 + D11–D14 测试违规）
- 工程源码与测试代码可被扫描

## 执行步骤

### 1. 枚举持久层方法

| 来源 | 识别方式 |
|---|---|
| MyBatis Mapper 接口 | `@Mapper` / `extends BaseMapper<T>` |
| MyBatis 注解 SQL | `@Select` / `@Insert` / `@Update` / `@Delete` / `@Provider` |
| JPA Repository | `interface XxxRepository extends JpaRepository<...>` 及自定义方法 |
| JdbcTemplate / 原生 JDBC | `queryForXxx` / `execute` / `prepareStatement` |
| 自研 Dao | `*Dao` / `*MapperImpl` public 方法 |

产出完整清单 `<类名>#<方法名>`，并标注每个方法的 SQL 形态（XML / 注解 / 派生查询 / 手写 SQL）。

### 2. 枚举测试方法

- `*Test.java`、`*IT.java`、`*IntegrationTest.java` 中的 `@Test` / `@ParameterizedTest`
- 记录每个测试调用的 Mapper/DAO（精确引用优先，方法名相似次之，无法判定标 `需人工确认`）

### 3. 覆盖有效性四问（**任一项不合格则覆盖无效**）

对每个"有覆盖"的方法，逐项判定：

| 问题 | 不合格含义 |
|---|---|
| 集成测试是否连真实库？ | `@MockBean` 替数据源 / Testcontainers / H2 / HSQLDB → **无效覆盖** |
| 是否只用真实 schema 中已存在的对象？ | 测试里建库建表 → **无效覆盖**（并见 §4） |
| 测试是否已可用 DM8 语义执行？ | 依赖 MySQL 特有语义 → 标 **`语义绑定`**，见 §5 |
| profile 注入方式是否合规？ | 写了 `@ActiveProfiles` → 标 `需改造`（应用 Maven profile + surefire） |

**四项判定必须逐项写进文档**：前两项判"无效覆盖"，第三项判 `语义绑定`，第四项判 `需改造`——都不能只算作"已覆盖"。

### 4. 违规 DDL 与影子对象扫描

```bash
rg -n 'CREATE\s+(DATABASE|SCHEMA|TABLE|TEMPORARY\s+TABLE)|ALTER\s+TABLE|DROP\s+TABLE|DROP\s+TEMPORARY\s+TABLE|CREATE\s+TABLE\s+\w+\s+LIKE' <test roots>
```

命中即 🔴 blocker。**特别注意这三类隐蔽形态**：

- `@Sql` 脚本、`@BeforeAll`、`@BeforeEach`、测试 support helper 里执行的 DDL
- fixture 表 / 影子表 / `_tmp_` `_bak_` 前缀表（名字不像临时表，但仍是测试自建的 schema 对象）— 见 R-119
- `spring.sql.init` / `schema.sql` 在测试 profile 下被触发

### 5. 语义绑定识别（DM8 专有维度）

这是本工具包相对通用做法新增的一步。**这类覆盖"能跑通"，但会在 Stage 5 双轨对照时产生假失败或掩盖真失败。**

| 语义绑定形态 | 为什么必须标记 |
|---|---|
| 断言依赖 `WHERE col != ''` 返回 0 行 | DM8 空串即 NULL，两边结果**本就该不同**；若被测代码未改，这是真 bug |
| 断言依赖 `ORDER BY` 的隐式稳定顺序 | DM8 执行计划不同 → 分页重复/漏行 |
| 断言依赖 `GROUP BY` 宽松取非聚合列 | DM8 严格，SQL 直接报错 |
| 断言依赖字符串比较的大小写/尾空格 | 受 `CASE_SENSITIVE`、`BLANK_PAD_MODE` 影响 |
| 断言依赖 `LIMIT` 越界返回空集的行为 | DM8 支持但边界语义需实测 |
| 断言写死了 MySQL 报错信息 | DM8 错误码完全不同 |

标记为 `语义绑定` 的方法：**测试要保留，但断言要改成"结构断言 + 基线值存证"**——即把 MySQL 实测值记录为基线数据，DM8 侧对照同一基线，而不是把 MySQL 行为当成正确性定义。

### 6. 打优先级标签（对齐 DM8 风险，而非按"用了 MySQL 特性"泛判）

| 维度 | 加分 |
|---|---|
| 命中风险矩阵 A 类（必改：反引号/`GROUP BY` 别名/部分索引等） | +3 |
| 命中 B 类静默错类（`FIND_IN_SET` / `LOCATE` 参数序 / `SUBSTRING_INDEX`） | +3 |
| 命中 C 类先测后改（`LIMIT` 多形态 / 隐式转换 / `NOW()`） | +2（**要测，但基线是"实测"不是"改写"**） |
| 命中 `col != ''` / 空串 | +3 |
| 被多个 Service 调用 | +2 |
| 事务 / 批量 / 自增主键回填 | +2 |
| 对外接口直达（Controller 单一路径） | +2 |
| 统计聚合 / 时间分组（格式符风险） | +2 |

- ≥5 → 高
- 3~4 → 中
- ≤2 → 低

### 7. 产出 test-gap 文档

按 `docs/templates/test-gap-template.md` 写入 `project-docs/facts/YYYY-MM-DD-test-gap.md`，必备章节：

- 总体统计（方法数 / 零覆盖 / 无效覆盖 / 语义绑定数）
- 关键路径缺口清单（高优先级逐条）
- 无效覆盖与需改造清单（含违规 DDL 位置）
- 语义绑定清单（Stage 5 双轨对照时必须逐条解释）
- schema 缺口 blocker（代码引用了 DDL 中不存在的表/列）
- 工作量估算（单测 ~30 分钟/方法，集测 ~45 分钟/方法）

### 8. 补测批次建议

- 第 1 批：高优先级 + A/B 类 + 空串类（**这批漏了，Stage 4 必然返工**）
- 第 2 批：高优先级 + C 类（这批的产出是"实测记录"，不是"改写结论"）
- 第 3 批：中优先级
- 低优先级：Stage 1 不强制，但要在文档写明"未覆盖，Stage 5 靠功能回归兜底"

## 输出

- `project-docs/facts/YYYY-MM-DD-test-gap.md`
- 控制台摘要：方法总数、零覆盖数、**无效覆盖数**、语义绑定数、blocker 数、预估工时

## 约束

- **不生成测试代码**，只出清单
- **自行建库建表的测试一律不计入有效覆盖**（R-119）
- 代码引用了不存在的表/列 → **必须记 blocker**，不允许"加个临时表让测试过"
- 静态分析有误差，结果必须人工 review
- 不评价测试质量（断言够不够），那是 test-execute 与 review 的事

## 人工复核清单

1. 关键路径有没有漏（尤其只被一个 Service 调、但该 Service 是主流程入口的方法）
2. 优先级是否把 C 类误判为"低"——C 类要看，只是结论可能是不改
3. 有没有影子表 / fixture 表冒充真实 schema
4. 语义绑定清单是否完整（这是 Stage 5 争议的主要来源）
5. schema 缺口是否全部进了 blocker
6. 有没有早已失效、应该删除的测试被算作覆盖

## 后续

→ `db-migration-test-plan` 拆任务
→ `db-migration-test-execute` 逐条补
→ 全绿后打 tag `stage-1-baseline-mysql-green`
