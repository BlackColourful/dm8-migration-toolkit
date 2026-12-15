---
name: db-migration-test-execute
description: 按补测执行计划逐条编写并验证测试用例，通过后回写计划进度与缺口覆盖状态。含无 Spring 容器装配方案（UnpooledDataSource + MybatisSqlSessionFactoryBuilder + PaginationInnerInterceptor(DbType.DM)），用于在没有完整 Spring 上下文的模块里也能打真实库。
---

# db-migration-test-execute

## 触发场景

- `db-migration-test-plan` 已产出执行计划
- 要执行其中某个具体 Task（`T-01` 或模块名）
- 需要补一个"能同时跑 MySQL 与 DM8"的集成测试

## 输入

- Task 编号 / 模块名 / 方法名
- 未指定时：列出未完成任务供选择

## 前置条件

- `project-docs/plans/YYYY-MM-DD-test-gap-plan.md` 存在
- `project-docs/facts/YYYY-MM-DD-test-gap.md` 存在
- 能连到真实数据库（Stage 1 是 MySQL；Stage 5 是 DM8）

## 执行步骤

### 1. 读计划与缺口

定位最新计划与对应缺口文档，取出目标 Task 的：方法清单、源文件、已有测试、风险类别、验收标准。

### 2. 解析 Task 并查依赖

- Task 已勾选 → 确认是否重做
- 同模块单元测试应先于集成测试完成
- blocker Task 未解决 → **不要开始写通过性测试**，先暴露 blocker

### 3. 采集源码上下文

- Mapper/Dao 源码与 XML
- 被调用的 Service（理解业务语义，决定断言什么）
- 同模块已有测试类（**必须读一遍**，跟随其风格、基类、命名、断言库）
- 现有测试基类里是否已有数据源装配（优先复用，不要另建一套）

### 4. 写测试

#### 4.1 单元测试

- 类名 `<Target>Test.java`，方法名 `test<Method><Scenario>()`
- JUnit 5 + Mockito；**不 mock 被测类本身**
- 正常 / 边界 / 异常 各至少一条
- 断言消息中文
- 涉及方言风险的，注释标注 `// DM8 risk: <类别>` 并链接风险矩阵 ID

#### 4.2 集成测试

命名 `<Target>IntegrationTest.java`（或跟随工程既有 `*IT.java`）。

**硬性写法约束：**

- 不写 `@ActiveProfiles`；profile 由 Maven profile + surefire `systemPropertyVariables` 注入
- 连真实库，**禁止** `@MockBean` 替数据源 / Testcontainers / H2
- **禁止任何 DDL**，包括 `@Sql` 脚本内容、support helper 内部
- 数据准备只用 DML，用**标记行**模式，`@AfterEach` 清理

标记行模式（沿用工程实测）：

```java
private static final String MARK = "__IT_DM8__";

@BeforeEach
void setUp() {
    // 只 INSERT，不建表；标记列用于精确清理
    jdbc.update("INSERT INTO work_order (id, title, cr_user) VALUES (?, ?, ?)",
            900001L, "IT-用例标题", MARK);
}

@AfterEach
void tearDown() {
    // 按标记精确删除，不 TRUNCATE 全表
    jdbc.update("DELETE FROM work_order WHERE cr_user = ?", MARK);
}
```

**无 Spring 容器时的装配方案**（模块没有可启动的 Spring 上下文，或上下文太重）：

```java
// 只装持久层，不启 Spring；这样能测 SQL 方言，又不依赖整条链路。
//
// 连接参数走**测试脚手架**这套机制：Maven profile 的
// surefire <systemPropertyVariables> 注入 it.db.*，
// 于是同一份测试代码靠 -P integration-dm8 / -P integration-mysql-baseline
// 零改动切换。这是双轨回归的前提，不要改成读环境变量。
String url  = requireProp("it.db.url");
String user = requireProp("it.db.username");
String pass = System.getProperty("it.db.password", "");

static String requireProp(String k) {
    String v = System.getProperty(k);
    if (v == null || v.isEmpty()) {
        throw new IllegalStateException(
            "缺少 -D" + k + "：必须用 -P integration-dm8 运行");
    }
    return v;
}

UnpooledDataSource ds = new UnpooledDataSource();
ds.setDriverClassName("dm.jdbc.driver.DmDriver");
ds.setUrl(url);
ds.setUsername(user);
ds.setPassword(pass);

MybatisSqlSessionFactoryBean f = new MybatisSqlSessionFactoryBean();
f.setDataSource(ds);
f.setMapperLocations(new PathMatchingResourcePatternResolver()
        .getResources("classpath*:mapper/**/*.xml"));
MybatisConfiguration cfg = new MybatisConfiguration();
cfg.addInterceptor(new PaginationInnerInterceptor(DbType.DM));  // 分页方言必须显式设
f.setConfiguration(cfg);

// 必须收尾取 factory：getObject() 才会真正 build，并抛 IOException
SqlSessionFactory sf = f.getObject();
try (SqlSession session = sf.openSession(true);
     Connection conn = session.getConnection()) {
    // 到这里才有一条真实可用的 DM8 连接
}
```

片段里 `f` 只是 Builder，`getObject()` 之前**没有任何连接被建立**。
不加这一步的写法会编译通过却什么也没测——这是"测试看起来跑了"的典型来源。

> **两套参数不要混：**
>
> | 用途 | 机制 | 谁用 |
> |---|---|---|
> | **生产运行时** | `spring.datasource.*`（写在 `bootstrap.properties`），部署时用 `${DATABASE_URL}` 等环境变量覆盖 | 应用本体 |
> | **集成测试（双轨回归）** | Maven profile + surefire `systemPropertyVariables` 注入 `it.db.*` | 测试代码 |
>
> 测试读 `it.db.*` 是为了能用 `-P` 一键切库；生产读环境变量是为了容器化部署。
> 两者服务不同目的，**不是二选一**。但不要在测试里另造 `jdbc.url` 这类第三套名字——
> 本工程没有 `jdbc.*` 系统属性，照抄别的模板只会拿到 null。

分页拦截器**必须显式指定 `DbType`**，不要依赖自动探测——自动探测在 DM8 上可能拿到 `OTHER` 而静默不生效（R-110）。

#### 4.3 双轨可复用的断言写法

这是本技能与通用做法最大的区别。断言要"同一份代码，两个库都跑，差异能解释"：

| 场景 | 错误写法 | 正确写法 |
|---|---|---|
| 分页 | 只断言 `list.size() == 10` | 断言相邻页 id 集合**无交集**，且首页 id 顺序与基线一致 |
| 统计 | 断言 `== 42`（无出处） | `// baseline: 2026-12-03 MySQL 8.0 实测 = 42` + `assertEquals(42, ...)` |
| 排序 | 依赖默认顺序 | SQL 显式 `ORDER BY id DESC`，断言首元素 id |
| 空串 | `assertEquals(0, list.size())` | 写清"验证 `!= ''` 语义"，Stage 5 时该用例差异属预期 |
| 报错 | 断言 message 含 `Unknown column` | 断言抛出异常 + 记录两侧错误码（`[-2111]`） |
| 自增 | 断言 id `== 1` | 断言 id 非空且 `> 0`，且第二次插入 > 第一次 |
| 模糊查询 | 只测中文 | 中文 + `%` + `_` 三类，`%`/`_` 需转义验证 |

### 5. 跑测试

```bash
# Stage 1（MySQL 基线）
mvn -Pintegration-mysql-baseline test -Dtest=<TestClass>

# Stage 5（DM8）
mvn -Pintegration-dm8 test -Dtest=<TestClass>
```

必须全部通过才算完成。失败时：

- 测试代码问题 → 改测试
- 环境/数据问题 → 修数据后重跑
- **业务代码 bug** → 标注后跳过，不要为了让测试过而改业务代码
- **schema 缺失** → 标 blocker，不要建临时表

### 6. 回写计划

- 勾选 `- [x]`，进度表状态 `✅ 完成`，填日期
- 更新 `已完成：X / N`
- 失败无法解决 → `❌ 阻塞` + 原因

### 7. 回写缺口文档

- 对应方法的单测/集测列 `❌` → `✅`
- 刷新总体统计
- 刷新 `updated:` 日期
- **语义绑定项**：若本用例确认了某种语义差异，把结论补进语义绑定清单（这是 Stage 5 的解释依据）

## 输出

- 新增/修改的测试文件
- 更新后的计划与缺口文档
- 摘要：Task 号、测试类名、用例数、通过/失败、是否产生语义绑定记录

## 约束

- **不改被测业务代码**，只改测试
- 集成测试必须真库，禁止 `@MockBean` 替数据源 / Testcontainers / H2
- **禁止 DDL**（含 `@Sql`、helper 内部、fixture、影子表）
- 数据准备只允许 DML + 清理
- 每次只做一个 Task
- 测试风格必须与工程既有测试一致（先读再写）
- 单测每方法 ≥3 条用例

## 人工复核清单

1. 是否只测了 happy path
2. Mock 范围是否合理（被测类没被 mock、数据库没被 mock）
3. 数据清理是否彻底（跑两遍不冲突）
4. 是否只用了真实 schema 已有对象
5. 有没有隐蔽 DDL（`@Sql`、helper、影子表）
6. 断言是否可被 DM8 复用（有没有写死 MySQL 文案 / 默认顺序 / 无出处数值）
7. 分页用例是否断言了 id 集合而非仅 size
8. 中文断言消息是否到位

## 后续

→ `db-migration-test-execute <下一个 Task>`
→ 全部完成：缺口文档出口标准全达成
→ 产出 `project-docs/reports/YYYY-MM-DD-test-baseline-mysql.md`
→ 打 tag `stage-1-baseline-mysql-green`（**Stage 5 双轨对照的唯一基准**）
