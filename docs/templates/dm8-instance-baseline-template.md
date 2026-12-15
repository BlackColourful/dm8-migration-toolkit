---
模板: 目标实例基线
用法: 复制到 <project>/project-docs/facts/YYYY-MM-DD-dm8-instance.md 并逐项回填
铁律: 拿不到的项写「未知」，不要填默认值
---

# DM8 目标实例基线（YYYY-MM-DD）

## 1. 环境标识

| 项 | 值 | 采集方式 |
|---|---|---|
| 环境名（研发/测试/预生产） | | 人工 |
| 主机 / 端口 | | 连接串 |
| 采集人 / 时间 | | 人工 |
| 连接账号 | | — |
| 账号所属 schema | | `SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID());` |

## 2. 版本与角色

| 项 | 值 | 采集方式 |
|---|---|---|
| DBMS 版本 | | `SELECT * FROM V$INSTANCE;` |
| 实例名 | | 同上 |
| 主备角色 | PRIMARY / STANDBY | `SELECT STATUS$, MODE$ FROM V$DATABASE;` |
| 是否可执行 DDL | 是 / 否 | 角色为 PRIMARY 才可 |

> 若为 STANDBY：**停止本流程**，改连主库。备库拒绝一切 DDL（`试图在STANDBY模式下，修改用户库`）。

## 3. 不可变参数（决定方案走向）

| 参数 | 值 | 查询 | 对方案的影响 |
|---|---|---|---|
| `CASE_SENSITIVE` | | `SELECT SF_GET_CASE_SENSITIVE_FLAG();` | `1` → 裸名折叠大写；`0` → 另评估 |
| `PAGE_SIZE` | | `V$DM_INI` | 行上限、大字段表现 |
| `UNICODE_FLAG` | | `V$DM_INI` | 字符集 |
| `LENGTH_IN_CHAR` | | `V$DM_INI` | `0` → `VARCHAR(n)` 按字节，中文需重新核长度 |
| `BLANK_PAD_MODE` | | `V$DM_INI` | 比较与索引行为 |
| `COMPATIBLE_MODE` | | `V$DM_INI` | 记录即可，**不据此省改写** |

采集 SQL：

```sql
SELECT PARA_NAME, PARA_VALUE FROM V$DM_INI
 WHERE PARA_NAME IN ('PAGE_SIZE','UNICODE_FLAG','LENGTH_IN_CHAR',
                     'BLANK_PAD_MODE','COMPATIBLE_MODE','CHARSET');
```

**结论行（必填）**：

- 引号策略：☐ 一律裸名（`CASE_SENSITIVE=1`）　☐ 其他：______
- 字符串长度：☐ 直接平移（`LENGTH_IN_CHAR=1`）　☐ 需按字节重算（`LENGTH_IN_CHAR=0`）

## 4. 权限与表空间

| 项 | 值 | 采集方式 |
|---|---|---|
| 已授权限 | | `SELECT * FROM DBA_SYS_PRIVS WHERE GRANTEE='<用户>';` |
| 已有角色 | | `SELECT * FROM DBA_ROLE_PRIVS WHERE GRANTEE='<用户>';` |
| 目标表空间 | | `SELECT NAME FROM V$TABLESPACE;` |
| 数据文件目录 | | `SELECT PATH FROM V$DATAFILE;` |

**最小权限核对**：`RESOURCE`、`CREATE TABLE`、`CREATE INDEX`、`CREATE VIEW`、`CREATE SEQUENCE`。
缺哪项 → 写进「待办」并指派责任方，**不要靠试错发现**。

## 5. 驱动

| 项 | 值 |
|---|---|
| 驱动 jar 文件路径 | |
| jar 内驱动类 | `dm.jdbc.driver.DmDriver`（核对 `jar tf`） |
| artifact 名 | `DmJdbcDriver18` / `Dm8JdbcDriver18` |
| 版本 | |
| 获取方式 | 安装介质 / 私服 / 本地仓 |
| 与服务端版本差 | 是否已实测 |

> 驱动不在 Maven Central（R-101）。未拿到 jar 前不要进入 Stage 2。

## 6. 结论

| 问题 | 回答 |
|---|---|
| 该实例能否支撑本方案？ | |
| 有哪些必须先解决的环境阻塞？ | |
| 与纸面预案的参数假设是否一致？ | |
| 不一致项如何调整方案？ | |

## 7. 签字

| 角色 | 姓名 | 日期 |
|---|---|---|
| 采集人 | | |
| 方案负责人 | | |
| 环境负责人 | | |
