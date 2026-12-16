---
updated: 2026-12-03
topic: DM8 迁移风险库
basis: example-app@feature/db-migration-dm8 实测 + DM8 8.1.4.80 实例
---

# DM8 迁移风险库

编号从 **R-101** 起（工具包约定：`R-1xx` 为已实测风险，`R-9xx` 为待验证假设）。

每条：**触发条件 / 影响 / 概率 / 检测方式 / 处置 / 责任方**。

概率取值：高（不处理必然发生）／中（常见）／低（偶发但代价大）。

## 一、上游依赖类（不由本工程控制）

### R-101 驱动介质获取

| 项 | 内容 |
|---|---|
| 触发 | 开工时以为 `mvn dependency:get` 能拉到 DM 驱动 |
| 影响 | 阻塞整个 Stage 2；无驱动则无法连库，后续阶段全部停摆 |
| 概率 | 高 |
| 检测 | `mvn dependency:get -Dartifact=com.dameng:DmJdbcDriver18:8.1.3.100` 是否失败 |
| 处置 | 从 DM 安装目录（`drivers/jdbc/`）或私服获取 jar，`mvn install:install-file` 装到本地仓；把 jar 与坐标写进工程 `lib/` 或私服 |
| 责任方 | 环境/运维 + 研发 |

**细节**：驱动 artifact 名有两种（`DmJdbcDriver18` / `Dm8JdbcDriver18`），拿到 jar 后先确认 `jar tf` 里的包路径是 `dm/jdbc/driver/DmDriver.class`，再定坐标。不要把两个名字混着用。

### R-102 实例级参数不可改

| 项 | 内容 |
|---|---|
| 触发 | 纸面方案要求 `CASE_SENSITIVE=N`，但实例已建成 `1` |
| 影响 | 方案里"全列加引号"的路线作废；若硬按方案执行，建出的库应用不可用 |
| 概率 | 高（既有实例几乎都是已定型参数） |
| 检测 | Stage 0 执行 `SELECT SF_GET_CASE_SENSITIVE_FLAG();` 与 `V$DM_INI` 六个参数 |
| 处置 | 方案适配实例，不反过来。`CASE_SENSITIVE=1` → 走裸名折叠大写策略；`LENGTH_IN_CHAR=0` → 字符串长度按字节重算 |
| 责任方 | 方案负责人 |

**教训**：这类参数改了要重建实例，属于不可接受的变更。所以 Stage 0 拿不到参数就**不要开工**，不要"先按默认值假设"。

### R-103 主备只读

| 项 | 内容 |
|---|---|
| 触发 | 连接串指向备库，执行 DDL/统计信息 |
| 影响 | 全部 DDL 被拒（`试图在STANDBY模式下，修改用户库`）；若脚本无守卫，前半段已执行、后半段失败，留下半成品 schema |
| 概率 | 中 |
| 检测 | 执行前 `SELECT STATUS$, MODE$ FROM V$DATABASE;` |
| 处置 | 脚本开头加角色守卫；连接串固定主库地址，不依赖 VIP 漂移 |
| 责任方 | 环境/运维 |

### R-104 schema 名大小写由厂商工具决定

| 项 | 内容 |
|---|---|
| 触发 | 研发环境 schema 全大写，交付环境由厂商建库工具建出小写 |
| 影响 | JDBC URL 末段写大写 → `无效的模式名[xxx]`；应用启动即失败 |
| 概率 | 中 |
| 检测 | 目标环境执行 `SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID());` |
| 处置 | URL 末段用查询返回值；交接清单加这一项；不要"按研发环境猜" |
| 责任方 | 环境/运维 |

**注意区分**：登录名大小写**不敏感**，schema 名**敏感**。两者容易混，因为建用户会自动建同名 schema。

## 二、引号与标识符类（最高返工来源）

### R-105 引号策略分裂：DDL 加引号 + 代码裸名

| 项 | 内容 |
|---|---|
| 触发 | 建表脚本给 `status`/`type` 加双引号，Mapper 里写裸名 |
| 影响 | `CASE_SENSITIVE=1` 下建出小写列，代码折叠成大写 → `[-2111] 无效的列名[STATUS]`；**建库脚本本身跑得通**，问题在应用启动后才暴露 |
| 概率 | 高 |
| 检测 | ① `SELECT COLUMN_NAME FROM ALL_TAB_COLUMNS WHERE OWNER=<schema> AND TABLE_NAME='WORK_ORDER'` 看是否出现小写；② 用裸名 `SELECT <每列> FROM <表> WHERE ROWNUM<=1` 全表探测 |
| 处置 | 全部改裸名重建；加引号清单（唯一 `user`）在 DDL、XML、`@TableField` 同一次改完 |
| 责任方 | 研发 |

**这是本工具包记录的最大返工来源。** 反过来（代码加引号、DDL 裸名）同样错，只是报错位置不同。

### R-106 全局替换反引号为双引号

| 项 | 内容 |
|---|---|
| 触发 | 用脚本把 `` `col` `` 批量替换成 `"col"` |
| 影响 | 绝大多数反引号包的是普通列名，替换后全部变成小写敏感标识符；数量级等于整库不可用。**数量以扫描器为准**：本工程 `Install/db/init.sql`（MySQL 原件）实测 **342 处**，复算 `grep -o '`' Install/db/init.sql \| wc -l` → 684 个字符 / 2 = 342 对 |
| 概率 | 中（是很自然的"省事"做法） |
| 检测 | 改后跑裸名探测；`rg '"' --glob "*.xml"` 看引号密度是否异常 |
| 处置 | 反引号**直接删**；只有裸名撞语法错时才改双引号，逐处判断 |
| 责任方 | 研发 |

### R-107 保留字清单凭想象

| 项 | 内容 |
|---|---|
| 触发 | 按"常见保留字列表"把 `status`/`type`/`level`/`option`/`user` 全加引号 |
| 影响 | 实测 `status` 裸名可用、`"status"` 反而有害；过度加引号制造 R-105 |
| 概率 | 中 |
| 检测 | 逐个裸名跑一次；报 `语法分析出错` 的才纳入引号清单 |
| 处置 | 引号清单由实测产生，不抄列表。实测结论：只有表名 `user` 必须加；`option`/`status`/`type`/`level` 裸名都可用，加小写引号反报 `[-2111]` |
| 责任方 | 研发 |

## 三、配置类

### R-108 Hibernate 方言配置写了但没生效

| 项 | 内容 |
|---|---|
| 触发 | 在 `bootstrap.yml` 写 `database-platform: org.hibernate.dialect.DmDialect`，但该文件未被加载；或模块有自己的 `bootstrap.yml` 缺 jpa 块；或 `media_base_web_jpa` 把 JPA autoconfig 拉进全部制品 |
| 影响 | 启动不报错，直到某条 DDL/查询走错方言才爆；也可能静默用默认方言 |
| 概率 | 高 |
| 检测 | 启动日志必须有 `HHH000400: Using dialect: org.hibernate.dialect.DmDialect`；没有就是没生效 |
| 处置 | 按 `sop/stage-2-config-switch.md` §2.4.2 三种死配置逐个排查；补 jpa 块到真正被加载的文件 |
| 责任方 | 研发 |

### R-109 MySQL 驱动通过传递依赖残留

| 项 | 内容 |
|---|---|
| 触发 | 内部 BOM（如 `media_base_web_jpa` 1.3.5）传递引入 `mysql:mysql-connector-java:5.1.38`，主 POM 已排除但子模块没继承到 |
| 影响 | 运行时类路径上两个驱动并存；某些情况下连接走错驱动，报难以理解的错 |
| 概率 | 中高 |
| 检测 | 解包 12 个肥 jar，逐个查 `BOOT-INF/lib/`：mysql 应为 0，`DmJdbcDriver18` 应为 1，`DmDialect` 应为 1 |
| 处置 | 在依赖树源头 `<exclusions>`；对每个可部署制品单独核对，不要只查一个 |
| 责任方 | 研发 |

### R-110 MyBatis-Plus DbType 硬编码

| 项 | 内容 |
|---|---|
| 触发 | 工程有自研 `TrsMybatisPlusConfig`，分页插件 `DbType` 写死 `MYSQL` |
| 影响 | 分页 SQL 生成 MySQL 方言（`LIMIT`），虽然 DM8 也能跑，但若后续换库或走别的分支会错；更常见的是自研 `resolveDbType` 读不到配置回落默认值 |
| 概率 | 中 |
| 检测 | 打开分页 SQL 日志，看是否生成 `ROWNUM` 包裹形态 |
| 处置 | 显式设 `DbType.DM`；核对 `resolveDbType` 的取值来源是否真的读到了配置 |
| 责任方 | 研发 |

### R-111 配置中心覆盖本地配置

| 项 | 内容 |
|---|---|
| 触发 | Nacos 等配置中心里存在 `spring.datasource.*`，优先级高于本地文件 |
| 影响 | 本地全改对了，启动仍连 MySQL；排查方向会被误导很久 |
| 概率 | 中 |
| 检测 | 启动日志的数据源 URL；或直接查配置中心同名 key |
| 处置 | 迁移时同步改配置中心；把"配置来源优先级"写进交付文档 |
| 责任方 | 研发 + 运维 |

### R-112 URL 参数照抄 MySQL

| 项 | 内容 |
|---|---|
| 触发 | 保留 `serverTimezone` / `useSSL` / `allowPublicKeyRetrieval` / `useUnicode` / `characterEncoding` |
| 影响 | 多数被驱动忽略，但 `useUnicode=false` 之类可能真的改变行为；排障时会怀疑错方向 |
| 概率 | 高 |
| 检测 | `rg 'serverTimezone\|useSSL\|allowPublicKeyRetrieval\|useUnicode\|characterEncoding'` |
| 处置 | 全部删除，只留 `jdbc:dm://host:5236/SCHEMA` + 必要参数 |
| 责任方 | 研发 |

## 四、Schema 与数据类

### R-113 实体与 DDL 字段漂移

| 项 | 内容 |
|---|---|
| 触发 | 实体 36 列，DDL 35 列（实测缺 `title`） |
| 影响 | 详情/保存接口全崩；且这是**历史缺陷**，MySQL 上也许因为某条 SQL 没查该列而没暴露 |
| 概率 | 中高 |
| 检测 | 逐列比对（不是只比数量）；`scripts/dm8_verify_schema.py` |
| 处置 | 补 DDL 列，MySQL 版与 DM8 版都补；**单独 commit**，不混进迁移 commit（P 原则 §1.4） |
| 责任方 | 研发 |

**只比数量不够**：35 == 35 也可能列名不同。必须逐名比对。

### R-114 部分索引与前缀索引

| 项 | 内容 |
|---|---|
| 触发 | 索引脚本含 `CREATE INDEX ... WHERE ...` 或 `KEY idx(col(10))` |
| 影响 | `[-2007] [WHERE]附近出现错误`；脚本中途失败 |
| 概率 | 中 |
| 检测 | `rg 'CREATE\s+(UNIQUE\s+)?INDEX[^;]*WHERE'`；`rg '\(\w+\(\d+\)\)'` |
| 处置 | 去 `WHERE` 建完整索引；前缀索引改完整列索引或函数索引 |
| 责任方 | 研发 |

### R-115 统计信息收集函数不存在

| 项 | 内容 |
|---|---|
| 触发 | 沿用 `SF_ANALYZE_TABLE('t')`；或 `DBMS_STATS` 第一个参数传 `NULL`/`USER` |
| 影响 | `[-2207]` / `[-7019]`，统计信息缺失导致执行计划劣化 |
| 概率 | 中 |
| 检测 | 执行索引脚本末尾的统计信息段 |
| 处置 | `CALL DBMS_STATS.GATHER_TABLE_STATS(SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()), 'T', NULL, 1, FALSE, 'FOR ALL COLUMNS SIZE 1')` |
| 责任方 | 研发 |

### R-116 IDENTITY 列显式插入

| 项 | 内容 |
|---|---|
| 触发 | 种子数据 `INSERT INTO t VALUES (1, ...)` |
| 影响 | `仅当指定列列表，且SET IDENTITY_INSERT为ON时，才能对自增列赋值` |
| 概率 | 高（有种子数据就必踩） |
| 检测 | 跑建库脚本看 INSERT 段 |
| 处置 | 三件套：`SET IDENTITY_INSERT t ON` + 显式列名 + `OFF` |
| 责任方 | 研发 |

### R-117 字符串长度按字节截断

| 项 | 内容 |
|---|---|
| 触发 | 实例 `LENGTH_IN_CHAR=0`，`VARCHAR(10)` 从 10 字符变 10 字节 |
| 影响 | 中文超长插入报错；或数据迁移时截断 |
| 概率 | 视实例参数 |
| 检测 | Stage 0 查 `LENGTH_IN_CHAR`；对含中文的列做边界插入测试；**并用 `RAWTOHEX('中')` / `LENGTHB('中')` 实测字符集字节宽**（见 R-913 / fix-issue/dm8-022） |
| 处置 | `LENGTH_IN_CHAR=0` 时长度按实测字节宽重算（既有实测实例为 2 字节/汉字，非固定 ×3），或改 `VARCHAR(n CHAR)` 语法（需实测本版本支持） |
| 责任方 | 研发 + 方案负责人 |

### R-118 空串等于 NULL 导致静默 0 行

| 项 | 内容 |
|---|---|
| 触发 | `WHERE col != ''` 或 `col = ''` |
| 影响 | **不报错**，返回 0 行。导出/查询功能"看起来正常但没数据" |
| 概率 | 高 |
| 检测 | `rg "!=\s*''"` / `rg "=\s*''"`；双轨行数对比 |
| 处置 | `LENGTH(col) > 0` / `col IS NULL`；改完必须做行数对比验证 |
| 责任方 | 研发 |

## 五、测试类

### R-119 测试用临时表掩盖 schema 缺口

| 项 | 内容 |
|---|---|
| 触发 | 需要的表/列不存在，测试里 `CREATE TEMPORARY TABLE` 补上 |
| 影响 | 测试全绿但真实 schema 仍缺；上线才暴露；且测试从此只验证测试自己建的表 |
| 概率 | 中（是很自然的"绕过"） |
| 检测 | `rg 'CREATE\s+(TEMPORARY\s+)?TABLE\|CREATE\s+DATABASE\|CREATE\s+SCHEMA\|ALTER\s+TABLE\|DROP\s+TABLE' <test roots>` |
| 处置 | 缺口 = blocker，上报；测试只做 DML + 标记行清理 |
| 责任方 | 研发 |

### R-120 测试用 Mock 替数据源

| 项 | 内容 |
|---|---|
| 触发 | 为了"跑得快"用 `@MockBean` 或 H2 |
| 影响 | 测的是 Mock/H2，不是 DM8 方言；所有方言问题都测不出来 |
| 概率 | 中 |
| 检测 | `rg '@MockBean\|@DataJpaTest\|H2\|testcontainers'` |
| 处置 | 打真实库；慢是必然代价 |
| 责任方 | 研发 |

### R-121 双轨用例数不同却不解释

| 项 | 内容 |
|---|---|
| 触发 | MySQL 基线 128 绿、DM8 125 绿，直接写"基本通过" |
| 影响 | 少跑/跳过/被 `@Disabled` 的用例就是没验证的方言点 |
| 概率 | 中 |
| 检测 | 两轮报告的用例清单逐个 diff |
| 处置 | 少一个都要写清原因；不允许"数量接近视为通过" |
| 责任方 | 研发 + 验收人 |

## 六、流程类

### R-122 迁移 commit 夹带历史缺陷修复

| 项 | 内容 |
|---|---|
| 触发 | 迁移过程中顺手补了字段漂移、删了死代码，一起 commit |
| 影响 | 迁移出问题时无法整段回滚；code review 无法区分"方言适配"与"业务改动" |
| 概率 | 中高（很自然） |
| 检测 | 提交前逐文件看 diff 是否都在"方言适配"范围内 |
| 处置 | 拆 commit；历史缺陷单独走 `fix-issue/` 记录 + 单独提交 |
| 责任方 | 研发 |

### R-123 无谓改写引入新 bug

| 项 | 内容 |
|---|---|
| 触发 | 按纸面资料把 `LIMIT m,n` 改成 `LIMIT count OFFSET offset`、给比较加 `CAST` |
| 影响 | 本来能跑的写法被改坏；边界/类型语义变化；新增 bug 归因困难 |
| 概率 | 高（纸面资料普遍这么要求） |
| 检测 | 改写前先跑原写法；只有报错的才改 |
| 处置 | 严格执行"验证层：先测后改"清单（`sop/stage-4` §4.1） |
| 责任方 | 研发 |

### R-124 只看建库脚本执行成功就认为库可用

| 项 | 内容 |
|---|---|
| 触发 | 建库脚本跑完（无论报了几条错），报告写"建库成功" |
| 影响 | 引号策略错误时脚本能跑通，应用全崩。这是"假成功" |
| 概率 | 高 |
| 检测 | 裸名逐表逐列探测 + 实体↔DDL 逐列对齐 + 三路计数对齐 |
| 处置 | 把"裸名探测"设为 Stage 3 出口门禁，见 `sop/stage-3` §3.5 |
| 责任方 | 研发 + 验收人 |

### R-125 索引数量口径不一

| 项 | 内容 |
|---|---|
| 触发 | 一方说 76，一方说 78，一方 grep 出 77+2+11 |
| 影响 | 验收时无法确认索引是否建全；反复争议消耗工时 |
| 概率 | 中 |
| 检测 | 按语句数与对象数分别统计 |
| 处置 | 统一"语句数 89 + 对象数 78"双写；用 `scripts/dm8_statement_count.py` 定案 |
| 责任方 | 研发 + 验收人 |

**根因**：索引脚本里混了 10 条 `GATHER_TABLE_STATS` 和 1 条结束 `SELECT`，所以"语句数 > 索引数"。不同人数的是不同东西。

### R-126 连接池对非主流 URL 的自动推断失败

| 项 | 内容 |
|---|---|
| 触发 | 自定义 `DruidDataSource` Bean（如 `DruidDBConfig`）未显式 `setDriverClassName()`，或 `filters` 含 `wall`，Druid 从 `jdbc:dm://` 推断驱动类 / dbType 失败 |
| 影响 | 启动即报驱动未知 / `dbType not support : null`，所有数据库操作不可用 |
| 概率 | 中（用 Druid 且自定义 Bean 时） |
| 检测 | 全项目搜 `DruidDataSource` Bean 配置是否调用 `setDriverClassName()`；搜 `filters.*wall`；搜 `connection-init-sql` 是否有方言相关语句 |
| 处置 | 显式 `setDriverClassName("dm.jdbc.driver.DmDriver")`；移除 `wall` 过滤器或编程式设置 dbType；`connection-init-sql: SET NAMES utf8mb4` 直接删除；详见 `references/dm8-compatibility.md` §7.1（DM8 下上述组合为 🧪 待实测，先在目标实例验证） |
| 责任方 | 研发 |

### R-127 MyBatis `<foreach separator=";">` 拼多条 SQL

| 项 | 内容 |
|---|---|
| 触发 | Mapper 用 `<foreach separator=";">` 生成多条 UPDATE/INSERT/DELETE，MySQL 下靠 `allowMultiQueries=true` 能跑 |
| 影响 | DM8 驱动不执行多语句 batch，语法报错或只执行第一条（静默少更新） |
| 概率 | 中 |
| 检测 | `rg 'separator\s*=\s*";"' --glob '*.xml'` |
| 处置 | 改单条 SQL + Service 层循环，或逐条执行；纳入 `db-migration-self-check` 的 A 类扩展检查（先在目标 DM8 实测确认行为） |
| 责任方 | 研发 |

### R-128 测试 DataSource 硬编码导致 Profile 切换失效

| 项 | 内容 |
|---|---|
| 触发 | 集成测试里硬编码连接串 / 自建 `DataSource` 没读 `System.getProperty("it.db.*")`，或两套库共用同一份测试 profile |
| 影响 | `-P integration-dm8` 切换不生效，双轨回归测的仍是库 A（假绿）；或测试数据串入另一套库 |
| 概率 | 中 |
| 检测 | `rg 'jdbc:(dm|mysql)://' src/test` 应只在配置文件中出现；核对测试读属性处是否 fail-fast |
| 处置 | 测试统一从 `it.db.*` 系统属性读取并 fail-fast；每套库独立 profile，命名与 `maven-surefire-plugin` 的 `systemPropertyVariables` 一一对应（见 `sop/stage-1-test-baseline.md` §1.3） |
| 责任方 | 研发 |

### R-129 JdbcTemplate `GeneratedKeyHolder` 返回列不一致

| 项 | 内容 |
|---|---|
| 触发 | 用 `Statement.RETURN_GENERATED_KEYS` 取自增主键，不同驱动返回的生成列数量 / 名称不一致 |
| 影响 | `getKey()` 取到非预期列或抛多键异常 |
| 概率 | 低（用 JdbcTemplate 手写 insert 时） |
| 检测 | `rg 'RETURN_GENERATED_KEYS' --glob '*.java'` |
| 处置 | 指定具体列名数组 `new String[]{"id"}`；MyBatis 侧优先 `useGeneratedKeys="true" keyProperty="id"`（DM8 已实测支持 `getGeneratedKeys`，见 function-mapping §8.1） |
| 责任方 | 研发 |

## 七、待验证假设（R-9xx）

以下结论来自单一工程，**换工程需重新验证**，不要直接当定论：

| 编号 | 假设 | 验证方式 |
|---|---|---|
| R-901 | 驱动 8.1.3.100 对服务端 8.1.4.80 完全兼容 | 换工程重跑全量集成测试 |
| R-902 | `?compatibleMode=mysql` 对 DM8 零效果 | 三种 URL 跑同一批 SQL 比对结果 |
| R-903 | `LIMIT m,n` 全形态可用 | 含绑定变量、子查询场景各测一次 |
| R-904 | 隐式转换宽松到 `int`/`varchar` 双向可用 | **已改判（2026-12-16 实测，见 fix-issue/dm8-021）**：仅在字符串内容全为数字时成立；`varchar` 列与数值比较（列含非数字）或 `int` 列与非数字字符串比较报 `无效的数字` |
| R-905 | `BIT` 类型与 ORM 的映射 | 若工程用布尔列需实测 `TINYINT` vs `BIT` |
| R-906 | 行内 `COMMENT` 支持度 | 用目标实例实测，不支持则统一拆 `COMMENT ON` |
| R-907 | Druid 自定义 DataSource 对 `jdbc:dm://` 的驱动推断 / `wall` 过滤器 / `db-type` 行为 | 在目标实例上分别用默认配置、显式 `setDriverClassName`、去 `wall` 三种组合启动验证 |
| R-908 | MyBatis `<foreach separator=";">` 多语句在 DM8 驱动的实际行为 | 单条 Mapper 复现：多语句是报错还是只执行第一条 |
| R-909 | `GeneratedKeyHolder` + `RETURN_GENERATED_KEYS` 在 DM 驱动下返回列 | 单条 JdbcTemplate insert 打印 `keyHolder.getKeys()` 列集合 |
| R-910 | `TINYINT(1)` 布尔列在 DM8 + 各 ORM 下的映射（`BIT` / `TINYINT`） | 若有布尔列，双轨各测一次读写与排序 |
| R-911 | 字符串参数绑定到时间列（MyBatis / JdbcTemplate）在 DM8 是否宽松通过 | **已实测通过（2026-12-16）**：`setString("2000-01-01 00:00:00")` 与 `setTimestamp` 对 `TIMESTAMP` 列比较均命中；`TO_CHAR` 往返 `2026-01-02 03:04:05` 正确；双轨（String / Timestamp 两种绑定）单独测了 DM8 侧，建议仍用 `Timestamp` 绑定 |
| R-912 | 空串是否等于 NULL（`'' IS NULL`）依实例而定 | 在某 DM DBMS 8.1.4.80 / `COMPATIBLE_MODE=0` / `CASE_SENSITIVE=1` / `LENGTH_IN_CHAR=0` 实例上 `'' IS NULL` 为 NOTNULL、`'' = ''` 为 EQ、`col != ''` 可选出非空行（见 fix-issue/dm8-020）；与 dm8-016 的“空串即 NULL”不一致 → 跨实例前须在目标实例实测此项 |
| R-913 | `UNICODE_FLAG=0` 是否等于 UTF-8 字符集 | **已实测不一致（2026-12-16，见 fix-issue/dm8-022）**：某 DM DBMS 8.1.4.80 实例 `UNICODE_FLAG=0`、`GLOBAL_CHARSET=0`，但 `RAWTOHEX('中')=D6D0`、`LENGTHB('中')=2`（GBK/GB18030 2 字节/汉字，非 UTF-8 3 字节）；`LENGTH_IN_CHAR=0` 下 `VARCHAR(200)` 可存 100 汉字、101 超长报错 → 字符集必须以 `RAWTOHEX`/`LENGTHB` 编码级实测为准 |

**R-9xx 的处理原则**：不写进方案当定论，只在"已实测工程"里引用；新工程进入 Stage 0 时逐条验证并升级为 R-1xx 或改判。

## 风险矩阵填法

工程内落地为 `project-docs/facts/YYYY-MM-DD-risk-matrix.md`，模板见 `../templates/risk-matrix-template.md`。每条风险的"状态"只能取：`未开始 / 已定位 / 已修复 / 已验证 / 不适用`。**"已验证"必须有证据列**（错误码原文、执行结果、测试用例名），否则退回"已修复"。

## 参考

- `sop/stage-0-kickoff.md`
- `sop/stage-5-verify-deliver.md`
- `../templates/risk-matrix-template.md`
- `references/dm8-error-codes.md`
