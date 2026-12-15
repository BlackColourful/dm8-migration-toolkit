---
type: decision
title: 目标库为达梦 DM8（Oracle 兼容系）
created: 2026-12-03
updated: 2026-12-03
status: accepted
supersedes: 无
---

# 目标库为达梦 DM8（Oracle 兼容系）

## 背景

大量"国产数据库改造"资料把达梦（DM8，Oracle 兼容系）和瀚高（HighGo，PostgreSQL 系）混为一谈，按 PG 改 DM8 会踩一整套错：引号策略、标识符大小写折叠、分页、自增列、冲突更新、统计信息函数、字符串拼接语义都不同。本工具包在真实工程（Spring Boot + MyBatis-Plus + Hibernate，DM8 8.1.4.80，`CASE_SENSITIVE=1`）上完成 0→5 闭环后，把结论固化为 DM8 专用口径。

## 关键事实（均来自实测）

1. DM8 裸标识符折叠为**大写**；`CASE_SENSITIVE` 是实例级参数，建库后不可改
2. 推荐引号策略是**一律裸名**，仅保留字（实测仅表名 `user`）加双引号
3. `LIMIT` 原生支持（含 `LIMIT m,n`），不要照 PG 改写
4. 自增列用 `IDENTITY(1,1)`；冲突更新用 `MERGE INTO`
5. 统计信息用 `DBMS_STATS.GATHER_TABLE_STATS`，schema 参数不能传 `NULL`/`USER`
6. 空串等于 `NULL`，`col != ''` 静默返回 0 行
7. `GROUP BY` 不能引用 SELECT 别名、不能按序号、非聚合列必须全进 `GROUP BY`
8. 隐式类型转换比 PG 宽松，照 PG 加 `::TEXT` 反而出错

## 决策

- **目标库统一为达梦 DM8 8.x**，不是 HighGo / GaussDB / PostgreSQL
- 全部方言结论以 DM8 实例实测为准，文档映射表不照抄 PG 系资料
- 新工程开工必须先在 Stage 0 采集目标实例参数，参数不可假设

## 后果

- `docs/references/` 全部映射表按 DM8 重写
- `SKILL.md` 开头给出 DM8 vs HighGo/PostgreSQL 对照表，作为工具包存在的主要理由
- 引用本工具包的工程不得同时套用 PG 系改造手册

## 何时重新评估

- 目标库切换到其他国产数据库（openGauss / KingbaseES / 瀚高 / GaussDB）
- DM8 大版本升级改变了上述任一实测结论
