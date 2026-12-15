---
updated: 2026-12-03
stage: 1-test-baseline
---

# Stage 1 — 测试兜底

**目标：在改任何配置之前，先让一套打真实库的测试变绿。** 这套测试是后续所有改动的唯一判据。

## 1.1 为什么必须真实库

| 做法 | 为什么不行 |
|---|---|
| H2 / HSQLDB | 方言不同。测的是 H2 的 MySQL 兼容模式，不是 DM8 |
| Testcontainers | 容器不是目标实例：`CASE_SENSITIVE`、`PAGE_SIZE`、DBMS 版本都不同，且镜像可能与生产不一致 |
| `@MockBean` 替数据源 / Mock Mapper | 测的是 Mock 返回值，SQL 根本没发到库 |
| 只测 Service 层逻辑 | 方言问题全在 SQL 层，逻辑测试发现不了 |
| 测试自建表 | 掩盖真实 schema 缺口；且建表用的 DDL 是测试自己写的，无法证明生产脚本正确 |

**只有一种测试形态对迁移有价值**：Java 代码 → 真实 ORM → 真实驱动 → 真实 DM8 实例 → 真实 schema。

## 1.2 测试的硬性规则

1. 连接**真实实例**，用**既有真实 schema**。
2. **不创建任何数据库对象**。禁止清单：
   `CREATE DATABASE` / `CREATE SCHEMA` / `CREATE TABLE` / `CREATE TEMPORARY TABLE` /
   `CREATE TABLE ... LIKE ...` / `ALTER TABLE` / `DROP TABLE` / `DROP TEMPORARY TABLE`
3. 数据准备只允许对已存在表做 `INSERT/UPDATE/DELETE`，且**必须可清理**。
4. 需要的对象不存在 → **上报 blocker**，不绕过。
5. 不在测试类里写 `@ActiveProfiles`——profile 由 Maven 注入（见 1.3）。
6. 每条测试要能独立运行，不依赖执行顺序，不依赖上一条留下的数据。

### 1.2.1 标记行模式（数据准备的标准做法）

不要用"清空整表再插"的方式准备数据——真实库上会毁掉别人的数据。

```java
// 用一个专属标记值圈定本测试套的数据
private static final String MARK = "__IT_DM8__";

@BeforeEach
void seed() {
    jdbc.update("INSERT INTO work_order (id, title, cr_user) VALUES (?,?,?)",
                900001L, "it-case", MARK);
}

@AfterEach
void clean() {
    jdbc.update("DELETE FROM work_order WHERE cr_user = ?", MARK);
}
```

原则：**只删自己插的行**。`DELETE FROM t` 一律禁止。

### 1.2.2 清理必须放在 `finally` / `@AfterEach`

如果测试中途 `System.exit` 或抛异常导致清理被跳过，标记行会残留，下次跑测试时数据翻倍，断言开始随机失败。这类"测试自己污染自己"的问题排查成本极高。

## 1.3 双轨 profile：同一份测试切换两个库

目标：**测试代码零改动**，通过 Maven Profile 注入连接参数。

### 1.3.1 根 pom 增加 profiles

```xml
<profiles>
  <profile>
    <id>integration-mysql-baseline</id>
    <properties>
      <it.db.url>jdbc:mysql://127.0.0.1:3306/workorder?useSSL=false&amp;serverTimezone=Asia/Shanghai</it.db.url>
      <it.db.driver>com.mysql.cj.jdbc.Driver</it.db.driver>
      <it.db.user>root</it.db.user>
      <it.db.password>root</it.db.password>
    </properties>
    <build>
      <plugins>
        <plugin>
          <groupId>org.apache.maven.plugins</groupId>
          <artifactId>maven-surefire-plugin</artifactId>
          <configuration>
            <systemPropertyVariables>
              <it.db.url>${it.db.url}</it.db.url>
              <it.db.driver>${it.db.driver}</it.db.driver>
              <it.db.user>${it.db.user}</it.db.user>
              <it.db.password>${it.db.password}</it.db.password>
            </systemPropertyVariables>
          </configuration>
        </plugin>
      </plugins>
    </build>
  </profile>

  <profile>
    <id>integration-dm8</id>
    <properties>
      <it.db.url>jdbc:dm://127.0.0.1:5236/WORKORDER</it.db.url>
      <it.db.driver>dm.jdbc.driver.DmDriver</it.db.driver>
      <it.db.user>WORKORDER</it.db.user>
      <it.db.password>******</it.db.password>
    </properties>
    <build>
      <plugins>
        <plugin>
          <groupId>org.apache.maven.plugins</groupId>
          <artifactId>maven-surefire-plugin</artifactId>
          <configuration>
            <systemPropertyVariables>
              <it.db.url>${it.db.url}</it.db.url>
              <it.db.driver>${it.db.driver}</it.db.driver>
              <it.db.user>${it.db.user}</it.db.user>
              <it.db.password>${it.db.password}</it.db.password>
            </systemPropertyVariables>
          </configuration>
        </plugin>
      </plugins>
    </build>
  </profile>
</profiles>
```

要点：
- URL 末段是 **schema 名且大小写敏感**（`/WORKORDER` 不是 `/workorder`）。
- DM8 URL **不带 query 参数**。`serverTimezone`、`useSSL`、`allowPublicKeyRetrieval`、`useUnicode`、`characterEncoding` 全部删除，留着不报错但无意义，且会误导后来人。
- 凭据不写进仓库：用 `-Dit.db.password=$DM_PWD` 在命令行覆盖，或在本地 `settings.xml` 的 profile properties 里放。

### 1.3.2 测试侧读系统属性

> 这是**测试脚手架**专用机制（`it.db.*`）。生产运行时用 `spring.datasource.*` +
> `${DATABASE_URL}`，两套并存、各司其职，不要合并成一套——
> 见 `skills/db-migration-test-execute/SKILL.md` 的对照表。

```java
@BeforeAll
static void init() {
    String url = System.getProperty("it.db.url");
    String driver = System.getProperty("it.db.driver");
    if (url == null) {
        throw new IllegalStateException(
            "必须用 -P integration-mysql-baseline 或 -P integration-dm8 运行");
    }
    // 用 UnpooledDataSource / DriverManager 建连接，不依赖 Spring 上下文
}
```

**故意 fail-fast**：没带 profile 就跑测试应当直接报错，而不是悄悄连到某个默认库上产生假绿。

### 1.3.3 基线固化

```bash
mvn -P integration-mysql-baseline clean test
# 全绿后
git tag stage-1-baseline-mysql-green
```

tag 的作用：Stage 5 要对比"改了哪些"，需要这个时间点。

## 1.4 不依赖 Spring 上下文的做法（可选但推荐）

如果 Spring Boot 启动依赖 Nacos / Redis / ES 等外部组件，测试环境未必齐全。可以绕过 Spring，直接用手工装配的 ORM：

```java
// MyBatis-Plus 手工装配（不启动 Spring Boot）
UnpooledDataSource ds = new UnpooledDataSource(driver, url, user, pwd);
MybatisConfiguration cfg = new MybatisConfiguration();
cfg.addMapper(OrderMapper.class);
cfg.addInterceptor(new PaginationInnerInterceptor(DbType.DM));
SqlSessionFactory f = new MybatisSqlSessionFactoryBuilder().build(cfg, ds);
```

这样测的是 **ORM + 驱动 + 真实库** 这一段，恰好是方言的作用范围，且不受中间件可用性影响。

**本工程实测（勿照搬数字）**：`extends BaseMapper<` 的接口 **27 个**，XML 里 `<select|insert|update|delete` 语句 **48 条**。
BaseMapper 自带的 CRUD 由 MyBatis-Plus 动态生成——它们同样会拼出 SQL，因此**分页与条件构造器也是方言作用面**，不能只测手写 XML。
复算：`rg -c "extends BaseMapper<" --glob '*.java' .` 与 `rg -o "<(select|insert|update|delete) " --glob '*.xml' . | wc -l`。

## 1.5 测试清单（最小可用集）

按"最容易暴露方言问题"的顺序建：

| # | 用例 | 为什么 |
|---|---|---|
| 1 | `selectById` | 验证 36 个列名裸名可解析（列名对齐的第一道关） |
| 2 | `selectCount` + 分页首页 | 验证分页方言与总数 |
| 3 | 分页末页 + 越界页 | 边界最容易错 |
| 4 | `insert` 后取回自增主键 | 验证 `IDENTITY` + `selectKey` 行为 |
| 5 | `updateById` 含 null 字段 | 验证 `FieldStrategy` 语义 |
| 6 | `QueryWrapper` 组合（like / in / isNull / orderBy / 条件分支） | 验证拼 SQL 逻辑 |
| 7 | 事务回滚 | 验证 DDL/DML 事务语义 |
| 8 | 统计类聚合（GROUP BY + 别名 + 严格分组） | 方言雷区最集中 |
| 9 | 模糊查询 + 空串判断 | `col != ''` 在 DM8 语义不同 |
| 10 | 导出类查询（大结果集、排序含 NULL） | `ORDER BY ... IS NULL DESC` 不成立 |

## 1.6 出口检查

- [ ] 基线库测试全绿并已打 tag
- [ ] 测试代码中 `CREATE TABLE` / `CREATE TEMPORARY TABLE` / `ALTER TABLE` / `DROP TABLE` 零命中
- [ ] 测试代码中无 `@ActiveProfiles`
- [ ] 测试代码中无 `@MockBean` 作用于数据源/Mapper
- [ ] 测试数据准备全部使用标记行模式，清理可验证
- [ ] 未带 profile 运行会 fail-fast
- [ ] 所有断言的期望值来自 MySQL 实测结果，不是猜的

## 1.7 常见失败

| 现象 | 原因 | 处置 |
|---|---|---|
| 连不上 | schema 名大小写 | URL 末段改大写 |
| 驱动类找不到 | 驱动 jar 未装入 | `mvn install:install-file` |
| 测试全绿但迁移后全崩 | 测试用了 H2/Mock | 回到 §1.1 重做 |
| 数据越跑越多 | 清理未执行 | 清理移入 `finally` |
| 偶发失败 | 测试间共享数据 | 标记行改为每用例独立标记 |

## 后续

→ Stage 2：`sop/stage-2-config-switch.md`
