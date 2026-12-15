# DM8-017 Hibernate 方言配置写了但没生效（三种死配置）

| 项 | 内容 |
|---|---|
| 现象 | 启动日志无 `HHH000400`；或启动成功但查询报方言相关错 |
| 关联风险 | R-108 |
| 首次发现 | 配置了 `DmDialect`，12 个制品里部分不生效 |
| 状态 | 已验证 |

## 现象

`application.yml` 里明明写了：

```yaml
spring:
  jpa:
    database-platform: org.hibernate.dialect.DmDialect
```

但启动日志里搜不到：

```
HHH000400: Using dialect: org.hibernate.dialect.DmDialect
```

更糟的情况：启动**完全正常**，直到某条查询用了方言相关的 SQL 生成才报错。

## 复现条件

三种独立成因，可能同时存在：

### 死配置 1：`bootstrap.yml` 从未被加载

工程有 `bootstrap.yml`（Spring Cloud 风格），把 `spring.jpa` 写在了 `bootstrap.yml` 里。但没引 `spring-cloud-starter-bootstrap`，或 Spring Boot 版本 ≥ 2.4 且未设 `spring.cloud.bootstrap.enabled=true` → **`bootstrap.yml` 完全不加载**。

### 死配置 2：模块自己的 `bootstrap.yml` 缺 jpa 块

多模块工程：根 `bootstrap.yml` 有 jpa 配置，但某个子模块有自己的 `bootstrap.yml`（覆盖了父级），且那份里没有 jpa 块 → 该模块用默认方言。

### 死配置 3：内部 BOM 引入的 JPA 自动配置抢了方向盘

本工程实测：`media_base_web_jpa:1.3.5` 把 JPA 自动配置传递到**全部 12 个制品**，而它锁定的 Hibernate 5.4.18 **没有内置 DM 方言** → 即使配置写了类名，Hibernate 也不认（类不存在于其注册表）。

## 根因

配置生效需要三件事同时成立：

1. **配置文件被加载**（路径、文件名、profile、加载顺序）
2. **配置项没被覆盖**（后面的文件覆盖前面的）
3. **值本身可用**（类在 classpath 上、Hibernate 版本认识它）

任何一环断裂，表现都是"配置写了但没生效"，且**启动不报错**。

## 修复

### 定位（按顺序做，不要跳）

```bash
# 1. 确认配置块是否真的被加载（不是看文件有没有写）
mvn -P integration-dm8 spring-boot:run 2>&1 | grep -i 'HHH000400'
```

```bash
# 2. 列出所有 bootstrap.yml / application.yml，检查是否重复配置
find . -name 'bootstrap.y*ml' -o -name 'application.y*ml' | sort
```

⚠️ `find .` **必须在被改造的工程根目录执行**。它在工具包根目录下会返回 **0 行**（实测），看起来像"工程里没有配置文件"，实际是站错了目录；同一个命令在工程根目录返回 **7 行**。命令本身没错，错的是 cwd。

```bash
# 3. 检查 bootstrap 加载是否启用
rg -n 'spring-cloud-starter-bootstrap|bootstrap.enabled' pom.xml
```

```bash
# 4. 确认方言类真的在 classpath
unzip -l target/<artifact>.jar | grep -i 'DmDialect'
```

### 修复按成因

| 成因 | 修复 |
|---|---|
| `bootstrap.yml` 未加载 | 把 jpa 配置移到 `application.yml`；或加 `spring-cloud-starter-bootstrap` 依赖 |
| 子模块缺 jpa 块 | 在每个子模块的 `bootstrap.yml` 补 jpa 块，或用 `spring.config.import` 统一 |
| 内部 BOM 抢方向盘 | 显式排除其 JPA 自动配置，或显式声明 `DmDialect` 依赖并锁定 Hibernate 版本 |

### 配置写法（本工程实测可用）

```yaml
spring:
  jpa:
    database-platform: org.hibernate.dialect.DmDialect
    hibernate:
      ddl-auto: none
```

```xml
<!-- 方言实现包，与 Hibernate 5.3.x 配套 -->
<dependency>
  <groupId>com.dameng</groupId>
  <artifactId>DmDialect-for-hibernate5.3</artifactId>
  <version>8.1.1.49</version>
</dependency>
```

⚠️ 类名是 **`org.hibernate.dialect.DmDialect`**，不是 `com.dameng...DmDialect`。写错包名时 Hibernate 会 fallback 到默认方言，日志里没有 `HHH000400` 或者显示的是别的方言——**这正是"写了没生效"最常见的形态**。

## 验证（三条证据缺一不可）

### 证据 1：方言生效

```bash
grep 'HHH000400: Using dialect' <启动日志>
# 期望：Using dialect: org.hibernate.dialect.DmDialect
```

### 证据 2：分页 SQL 形态正确

打开 SQL 日志，抓一条分页查询：

```sql
-- 期望（DM8 方言生成的形态）
SELECT * FROM (
  SELECT TMP.*, ROWNUM ROW_ID FROM ( ... ) TMP WHERE ROWNUM <= ?
) WHERE ROW_ID > ?
```

若看到 `LIMIT ? OFFSET ?` → 用的是 MySQL 方言；若看到 `offset ? rows fetch next ? rows only` → 用错了方言（PG/Oracle12c 风格）。

### 证据 3：每个制品都验证（多模块工程必做）

```bash
# ⚠️ 同样须站在工程根目录；在别处跑会得到空列表，循环体一次都不执行，
#    于是"每个制品都验过"变成"一个都没验"，且不报错。
for f in $(find . -name '*SERVICE*.jar' -o -name '*Web*.jar'); do
  echo "== $f"
  echo -n "  mysql: "; unzip -l "$f" | grep -c 'BOOT-INF/lib/mysql-connector' || true
  echo -n "  dm:    "; unzip -l "$f" | grep -c 'BOOT-INF/lib/DmJdbcDriver' || true
  echo -n "  dialect: "; unzip -l "$f" | grep -c 'BOOT-INF/lib/DmDialect' || true
done
```

期望：每个制品 `mysql: 0`、`dm: 1`、`dialect: 1`。**漏一个制品，那个服务上线就连不上库。**

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 方言类名写错 | 可能对；先看 `HHH000400` 有没有出现。**出现即类名对** |
| 只要启动成功就说明配置生效 | 方言不生效时启动通常也成功（`ddl-auto: none` 下尤其） |
| 改 `ddl-auto: update` 能自动建表 | **禁止**：迁移阶段让 Hibernate 建表会绕开 DDL 脚本，schema 变成"框架生成"而非"脚本声明"，破坏三向对齐 |
| MyBatis-Plus 工程不需要管这个 | 若同时有 JPA 依赖（如内部 BOM 带入），仍需处理；`DbType.DM` 是另一套（见 R-110） |

## 为什么这条容易漏

`HHH000400` 只在**日志级别合适时**输出。若日志级别是 `INFO` 以上且被过滤，看不到不代表没生效。反之，看到了就一定是生效了。

所以验证方向是**单向可信**：

- 看到 `HHH000400: Using dialect: org.hibernate.dialect.DmDialect` → **确实生效**
- 没看到 → **不能断定未生效**，要抬高日志级别再查

```yaml
logging:
  level:
    org.hibernate: DEBUG
```

对应 `db-migration-schema-convert` 不涉及；`db-migration-verify` §5 启动冒烟；风险库 R-108、R-109、R-110。
