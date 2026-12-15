---
updated: 2026-12-03
stage: 2-config-switch
---

# Stage 2 — 配置切换

**目标：让应用连上 DM8 并且方言真实生效。** 本阶段改动量最小，但"写了不生效"的比例最高。

## 2.1 驱动

### 2.1.1 坐标与介质

DM 驱动**不在 Maven Central**，必须从 DM 安装介质取：

| 文件 | 说明 |
|---|---|
| `DmJdbcDriver18.jar` | JDK 1.8+，通常可用的就是它 |
| `Dm8JdbcDriver18.jar` | 同一驱动在部分发行包里的命名（肥 jar 内可能出现这个名字） |

两个命名都在真实制品中观察到过，打包后核对时不要只 grep 一个名字。

```bash
mvn install:install-file -Dfile=DmJdbcDriver18.jar \
  -DgroupId=com.dameng -DartifactId=DmJdbcDriver18 \
  -Dversion=8.1.3.100 -Dpackaging=jar
```

**版本策略**：以**实测通过的版本**为准，不要凭报告抄。已知实测矩阵：

| 服务端 | 客户端驱动 | 结果 |
|---|---|---|
| 8.1.4.80 | 8.1.3.100 | ✅ 正常工作（客户端低于服务端一个补丁级可用） |

`8.1.2.192` 与 `8.1.3.140` 见于不同文档，采用前需实测，不要直接写进 POM。

### 2.1.2 移除 MySQL 驱动（含传递依赖）

只删自己写的依赖是不够的。MySQL 驱动常通过**传递依赖**混进来：

```bash
mvn -q dependency:tree -Dincludes=mysql:mysql-connector-java
```

实测案例：`com.example.web:media_base_web_jpa` 以 compile 作用域带进 `mysql:mysql-connector-java:5.1.38`，再被 Spring Boot 2.3.2 的依赖管理升到 `8.0.21`。修法：

```xml
<dependency>
  <groupId>com.example.web</groupId>
  <artifactId>media_base_web_jpa</artifactId>
  <version>1.3.5</version>
  <exclusions>
    <exclusion>
      <groupId>mysql</groupId>
      <artifactId>mysql-connector-java</artifactId>
    </exclusion>
  </exclusions>
</dependency>
```

**验证方式（必做）**：解开每个 fat jar 数驱动：

```bash
# 期望：mysql 0，DmJdbcDriver18 1，DmDialect 1
for j in $(find . -name "*.jar" -path "*/target/*"); do
  echo "== $j"; unzip -l "$j" | grep -Ei "mysql-connector|DmJdbcDriver|Dm8JdbcDriver|DmDialect" || echo "  (none)"
done
```

12 个制品全查一遍，别抽样。漏一个制品意味着那个服务上线后仍连 MySQL 或启动失败。

## 2.2 JDBC URL

```
jdbc:dm://<host>:<port>/<SCHEMA>
```

规则：

| 项 | 规则 |
|---|---|
| 端口 | 默认 5236 |
| 末段 | **schema 名，不是 catalog**。大小写敏感，写大写 |
| query 参数 | 基本不需要。删掉 MySQL 专有参数 |
| 多 schema | 用 `schema=` 参数或改末段，注意大小写 |

必须删除的 MySQL 参数：`serverTimezone`、`useSSL`、`allowPublicKeyRetrieval`、`useUnicode`、`characterEncoding`、`rewriteBatchedStatements`、`zeroDateTimeBehavior`。

必须删除的初始化语句：

```yaml
# 删除：DM8 不支持，启动直接失败
hikari:
  connection-init-sql: SET NAMES utf8mb4
```

### 2.2.1 `compatibleMode=mysql` 的真相

纸面方案常建议：

```
jdbc:dm://host:5236/SCHEMA?compatibleMode=mysql
```

**实测结论：无害，但零效果。**

同一批 SQL 用三种 URL（无参数 / `?compatibleMode=mysql` / 其他写法）跑出来的结果**字节一致**，实例级 `COMPATIBLE_MODE` 仍是 `0`。原因：该 URL 参数不改变服务端解析行为。

因此：

- 可以留着（不影响功能），但**不要在任何设计文档里把它写成"兼容性保障"**。
- **绝对不要**为了兼容去改实例级 `COMPATIBLE_MODE`——共享实例上会波及其他库，且属于不可轻易回退的变更。
- 真正的对标做法是：**改 SQL**，见 Stage 4。

## 2.3 连接池

| 项 | 建议 | 说明 |
|---|---|---|
| 池实现 | Hikari（Spring Boot 默认） | Druid 也能用，但要确认 `db-type` 与 `wall` 过滤器 |
| `db-type`（Druid） | `dm`（若版本支持），否则不设 | 设成 `mysql` 会让 SQL 解析走错分支 |
| `wall` 过滤器 | **移除** | MySQL 语法白名单会拦 DM8 SQL |
| `connection-init-sql` | 删除 | 见 2.2 |
| `validation-query` | `SELECT 1` 或留空不设 | 不要用 MySQL 专有形式 |
| `driver-class-name` | `dm.jdbc.driver.DmDriver` | 必须显式写，自动推断可能失败 |

池大小按原 MySQL 值平移，不要在这个阶段调优（调优与迁移混在一起就无法归因）。

## 2.4 ORM 方言（最容易"写了不生效"）

### 2.4.1 Hibernate

```yaml
spring:
  jpa:
    database-platform: org.hibernate.dialect.DmDialect
    properties:
      hibernate:
        dialect: org.hibernate.dialect.DmDialect
```

**类名只有一个正确答案**：`org.hibernate.dialect.DmDialect`，来自 `DmDialect-for-hibernate5.3-8.1.1.49.jar`。

实测坑：曾写成 `com.dameng.hibernate.dialect.DmDialect`——**此类不存在**，启动报方言无法确定：

```
Unable to determine Dialect to use [name=DM DBMS]
```

### 2.4.2 方言配置"写了但没生效"的三种情形

这是本阶段最大的坑，必须逐一排除：

**情形 1：配置文件没被加载。**
配置写在 `Configuration/src/main/resources/bootstrap.yml`，但各服务自己的 `bootstrap.yml` 不引用它，于是 `spring.jpa.*` 从未进入上下文。

排查：

```bash
# 找出所有 bootstrap.yml / application.yml 里是否真有 jpa 块
rg -n "jpa|dialect" --glob "**/bootstrap.y*ml" --glob "**/application.y*ml"
```

**情形 2：某个模块有自己的 bootstrap.yml 且没有 jpa 块。**
实测案例：网关模块自带一份 `bootstrap.yml`，不含 jpa 配置，导致该模块没有方言。**每个可部署模块都要单独核对**，不能看公共配置就认为全覆盖。

**情形 3：JPA 自动配置被传递依赖带进来，但没人配方言。**
`media_base_web_jpa` 把 JPA 自动配置带进了全部 12 个制品；Hibernate 5.4.18 本身没有 DM 方言，于是所有服务都有"需要方言但没配"的风险。

**验证方法（必做）**：不要靠读配置判断，要跑起来看。启动日志里查：

```
HHH000412: Hibernate ORM core version
HHH000400: Using dialect: org.hibernate.dialect.DmDialect
```

没有 `Using dialect` 这一行，就等于没配。多模块工程要逐个可部署制品启动核对——本工程根 pom 有 **14 个 `<module>`**，其中 **12 个**带 `spring-boot-maven-plugin`（即可部署制品），逐个启动看日志。

### 2.4.3 MyBatis-Plus

```yaml
mybatis-plus:
  global-config:
    db-config:
      db-type: dm
```

或 Java 配置：

```java
@Bean
public MybatisPlusInterceptor mybatisPlusInterceptor() {
    MybatisPlusInterceptor i = new MybatisPlusInterceptor();
    i.addInnerInterceptor(new PaginationInnerInterceptor(DbType.DM));
    return i;
}
```

**两个坑**：

1. **自研配置类硬编码 MySQL**。项目内常有 `TrsMybatisPlusConfig` 之类把 `DbType.MYSQL` 写死的类，配置文件的 `db-type: dm` 被它覆盖。必须找到并改。
2. **按 URL 推断方言的自研逻辑**。若有 `resolveDbType(url)` 之类方法，需加 `jdbc:dm:` 分支，否则推断失败退回默认值。

排查：

```bash
rg -n "DbType\.(MYSQL|POSTGRE_SQL|ORACLE|DM)" --type java
rg -n "resolveDbType|dbType" --type java
```

### 2.4.4 分页 SQL 会长成什么样（实测）

配置正确时，MyBatis-Plus 在 DM8 上生成的分页 SQL 是 `ROWNUM` 两层包裹：

```sql
SELECT * FROM (
  SELECT TMP.*, ROWNUM ROW_ID FROM (
    <原查询>
  ) TMP WHERE ROWNUM <= ?
) WHERE ROW_ID > ?
```

**这很重要**：分页走 `ROWNUM`，不走 `LIMIT`。因此：

- 手写 SQL 里的 `LIMIT` 不会被分页插件改写，两者互不冲突。
- 若分页结果不对，先看是不是插件没生效（退化成无分页或 `LIMIT` 拼接），而不是去改 SQL 的 `LIMIT`。

## 2.5 字符集与时区

| 项 | 处置 |
|---|---|
| 字符集 | 实例级 `UNICODE_FLAG=0` 即 UTF-8，应用侧不需要 `characterEncoding` |
| 时区 | DM8 无 MySQL 的 `serverTimezone` 概念。确认 JVM `-Duser.timezone` 与库内时间语义一致 |
| `TIMESTAMP` vs `DATETIME` | 建表统一用 `TIMESTAMP`，映射到 `java.util.Date` / `LocalDateTime` 需实测确认精度 |

时间字段的验收必须在**跨零点、跨月末**的场景下测（见 Stage 5），因为 `TO_CHAR` 格式化串改写错误在这类边界才暴露。

## 2.6 启动冒烟（7 条 SQL）

配置改完后，先手工跑 7 条 SQL 确认链路，再启动应用：

```sql
-- 正例 4 条
SELECT 1;                                                -- 连通
SELECT COUNT(*) FROM WORK_ORDER;                          -- schema 可见（裸表名）
SELECT CURRENT_TIMESTAMP;                                 -- 时间函数
SELECT TO_CHAR(CURRENT_TIMESTAMP,'YYYY-MM-DD HH24:MI:SS') FROM DUAL;  -- 格式化
```

```sql
-- 反例 3 条：确认错误信息形态，便于后续对照
SELECT * FROM "status";             -- 期望报错，理解引号语义
SELECT SF_ANALYZE_TABLE('WORK_ORDER');  -- 期望 [-2207]，DM8 无此函数
SELECT * FROM NOT_EXIST_TABLE;      -- 期望 无效的表或视图名
```

反例不是浪费时间：**知道错误长什么样，才能在日志里一眼认出**。

## 2.7 出口检查

- [ ] `mvn dependency:tree` 中无 `mysql:mysql-connector-java`
- [ ] 每个可部署制品的 fat jar 内：mysql 0 / DmJdbcDriver(18) 1 / DmDialect 1
- [ ] URL 无 query 参数，末段 schema 名大写
- [ ] `connection-init-sql` 已删除
- [ ] 每个模块启动日志有 `Using dialect: org.hibernate.dialect.DmDialect`
- [ ] `DbType.MYSQL` 零命中，`DbType.DM` 出现在所有分页插件配置处
- [ ] 自研 `resolveDbType` 已支持 `jdbc:dm:`
- [ ] 7 条冒烟 SQL 全部符合预期
- [ ] 应用能启动且无 ERROR 堆栈

**任一项未过不要进 Stage 3。** 配置没通就去改 schema 与 SQL，出问题无法归因。

## 后续

→ Stage 3：`sop/stage-3-schema-migration.md`
