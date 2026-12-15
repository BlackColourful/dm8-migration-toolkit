# DM8-008 `试图在STANDBY模式下，修改用户库`

| 项 | 内容 |
|---|---|
| 报错 | `试图在STANDBY模式下，修改用户库` |
| 关联风险 | R-103 |
| 首次发现 | 主备环境下执行建库脚本 |
| 状态 | 已验证 |

## 现象

建库脚本任何 `CREATE` / `ALTER` / `DROP` / `INSERT` 都被拒：

```
试图在STANDBY模式下，修改用户库
```

`SELECT` 完全正常——这让人误以为"库是通的，只是某条 SQL 语法不对"。

## 复现条件

- DM8 主备（DM_DATA_WATCH / 数据守护）架构
- 连接串指向**备库**（或指向漂移后的 VIP / 负载均衡把请求分到了备库）

## 根因

备库（STANDBY）**只读**。DM8 报错说得很直白，但容易被当成"某条语句的语法问题"去逐条排查，白费时间。

危险场景：连接串用了负载均衡地址，**有时连主库有时连备库**——于是脚本"跑一半成功、跑一半失败"，看起来像脚本有随机 bug。

## 修复

连主库执行：

```sql
-- 执行任何 DDL 前必查
SELECT STATUS$, MODE$ FROM V$DATABASE;
```

| 返回 | 含义 |
|---|---|
| `PRIMARY` | 主库，可写 |
| `STANDBY` | 备库，只读 → **换地址** |

## 验证

```bash
# 1. 三条语句都验，不要只看一条
```

```sql
SELECT STATUS$, MODE$ FROM V$DATABASE;
SELECT NAME, OPEN_MODE FROM V$INSTANCE;
```

```sql
-- 2. 小写入验证（唯一可信的"可写"证据）
CREATE TABLE __rw_probe (id INT);
DROP TABLE __rw_probe;
```

⚠️ 这个探针表只在**确认是主库之后**跑，且立即删除。它不是测试代码里的建表（那是被禁止的，见 R-119），是运维前置检查。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 脚本语法错 | 所有 DDL 都失败 = 权限/模式问题；**只有个别语句失败**才是语法 |
| 账号权限不足 | 权限错误码不同（`[-5504]` 类）（⚠️ **未在本工程复现**，仅为错误码族推断） |
| 网络抖动 / 脚本随机失败 | 负载均衡漂移，`STATUS$` 会时而 PRIMARY 时而 STANDBY |
| 建表失败但 SELECT 正常 → 表不存在 | 不是表不存在，是建表没成功；先查 `STATUS$` |

## 预防

Stage 0 Preflight 硬门禁里已有这一条（`work-cycle-auto` §0.3）：

> 目标 DM8 实例可达，且 `STATUS$=PRIMARY`

但**只在开头查一次不够**——长流程（几小时）中途可能发生主备切换。建议：

- 每次跑 DDL 脚本前重查
- 脚本头部加断言（DM8 不支持 `RAISE` 在普通 SQL 里，所以放运维步骤而非脚本内）

## 实测背景

本工程目标实例是 PRIMARY/STANDBY 一对。厂商给的连接信息里有一个地址是备库，首次执行脚本即命中此错。

对应风险库 **R-103**；见 `docs/sop/stage-3-schema-migration.md` §3.1.4（主备）与 `skills/db-migration-schema-convert/SKILL.md`「前置条件」一节。
