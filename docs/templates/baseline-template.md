---
updated: YYYY-MM-DD
project: <工程名>
stage: 0-kickoff
---

# <工程名> 数据库改造基线

> 复制到 `<project>/project-docs/facts/YYYY-MM-DD-baseline.md` 并逐项回填。
> **铁律**：拿不到的项写「未知」，不要填默认值。

## 1. 目标库信息

- **目标数据库**：达梦 DM8（8.x，Oracle 兼容系）
- **DBMS 版本**：<`SELECT * FROM V$INSTANCE;` 返回值>
- **部署形态**：单机 / 主备（主库 / 备库）
- **JDBC 驱动**：<`DmJdbcDriver18` / `Dm8JdbcDriver18` 的实际文件名与版本>
- **JDBC URL**：`jdbc:dm://<host>:5236/<SCHEMA>`
- **测试环境连接**：<填写，不含口令>
- **与生产区别**：<如有>

实例级不可变参数（决定方案走向，详见 `docs/templates/dm8-instance-baseline-template.md`）：

| 参数 | 值 | 影响 |
|---|---|---|
| `CASE_SENSITIVE` | | `1` → 裸名折叠大写 |
| `PAGE_SIZE` | | 单行上限 |
| `UNICODE_FLAG` | | 字符集 |
| `LENGTH_IN_CHAR` | | `0` → `VARCHAR(n)` 按字节 |
| `BLANK_PAD_MODE` | | 比较与索引行为 |
| `COMPATIBLE_MODE` | | 仅记录，不据此省改写 |
| 主备角色 | PRIMARY / STANDBY | STANDBY 不可执行 DDL |

## 2. 持久层盘点

| 项 | 当前值 |
|---|---|
| ORM 框架 | MyBatis / MyBatis-Plus / Hibernate / JdbcTemplate（可多选） |
| ORM 版本 | |
| 分页插件 | PageHelper / MP `PaginationInnerInterceptor` / 自研 |
| 分页方言（改造后目标） | `DbType.DM` |
| 连接池 | Druid / HikariCP |
| 连接池版本 | |
| Flyway / Liquibase | 启用 / 未启用 |
| 当前迁移脚本数 | |
| 存储过程 | 有 / 无，数量 |
| 触发器 | 有 / 无，数量 |
| 事件（EVENT） | 有 / 无 |
| 可部署制品数 | |

## 3. 当前 MySQL 运行信息

- **版本**：MySQL x.x.x
- **字符集**：utf8mb4 / ...
- **排序规则**：utf8mb4_general_ci / ...
- **时区**：`+08:00` / `Asia/Shanghai`
- **`sql_mode`**：<填写>

## 4. 数据源配置现状

- 数据源数量：<填写>
- 是否多数据源 / 读写分离：<填写>
- 是否分库分表（ShardingSphere / MyCat）：<填写>
- 是否涉及跨库事务：<填写>

## 5. SQL 仓统计

| 指标 | 数值 |
|---|---|
| 建表脚本语句数 | |
| 索引脚本语句数 / 对象数 | 两个数分别记 |
| 视图脚本数 | |
| Mapper XML 文件数 | |
| Mapper XML 语句数 | |
| 动态 SQL 片段数 | |
| `@Query` / `@Select` 等注解 SQL 数 | |
| Native Query 方法数 | |
| 代码中字符串拼接 SQL 位置数 | |
| BaseMapper 派生接口数 | |

## 6. 真实 schema 对齐检查

| 指标 | 数值 / 结论 |
|---|---|
| 真实 MySQL schema 来源 | DDL 导出 / 只读连接 / `<待填>` |
| 代码引用的表数 / 列数 | |
| 真实 schema 缺失库数 | |
| 真实 schema 缺失表数 | |
| 真实 schema 缺失字段数 | |
| 测试自行创建数据库对象位置数 | |

| 类型 | 位置 | 对象 | 证据 | 处理状态 |
|---|---|---|---|---|
| 缺库 / 缺表 / 缺字段 / 测试 DDL | | | | blocker / 需人工确认 / 已确认 |

## 7. 关键业务模块

列出本工程中**与数据库交互密度最高**的模块，作为 Stage 1 测试优先补的对象：

| 模块 | 入口 | DAO / Mapper 类数 | 备注 |
|---|---|---|---|
| | | | |

## 8. 测试现状

| 项 | 数值 |
|---|---|
| 单元测试类数 | |
| 集成测试类数 | |
| 覆盖率（若有） | |
| 是否连真实 DB 的集成测试 | 是 / 否 |
| `@MockBean` 替代 DB 情况 | |
| Testcontainers 使用 | 是 / 否 |
| 测试自行创建数据库对象情况 | |
| 是否写 `@ActiveProfiles` 切库 | 是 / 否 |

## 9. 其他事实

- 是否有跨工程共享 Schema
- 是否有外部系统直接访问本库
- 是否有报表 / BI 工具连本库

## 10. 填写人 / 日期

- 填写人：
- 日期：YYYY-MM-DD
