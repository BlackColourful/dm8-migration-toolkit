# DM8-018 `?compatibleMode=mysql` 无害但零效果

| 项 | 内容 |
|---|---|
| 现象 | 加了兼容参数，SQL 行为**没有任何变化** |
| 关联风险 | —（认识论类，风险库未单列） |
| 首次发现 | 尝试用 URL 参数"兜底" MySQL 语法 |
| 状态 | 已验证 |

## 现象

JDBC URL 加参数：

```
jdbc:dm://host:5236/APP_SCHEMA?compatibleMode=mysql
```

期望 `GROUP BY` 别名、`LIMIT m,n`、反引号之类能"自动兼容"。**实际行为与不加参数完全一致**——同一批 SQL 该报错还是报错。

## 复现条件

- 任意 DM8 实例
- 期望通过 URL 参数改变 SQL 解析行为

## 根因

`compatibleMode` 是 **JDBC 驱动的连接参数**，不是**实例的 SQL 兼容级别**。

两者完全不同：

| 参数 | 层级 | 作用 |
|---|---|---|
| URL `?compatibleMode=mysql` | 驱动层 | 影响驱动的元数据处理/类型映射等，**不改 SQL 解析器** |
| 实例 `COMPATIBLE_MODE` | 实例层（`dminit` 时定） | 影响 SQL 语法兼容级别 |

实测结论：三种写法（无参数 / `compatibleMode=mysql` / `compatibleMode=oracle`）在同一批 SQL 上**执行结果字节一致**。所以：

- 加它**不会有害**（可以留着）
- 但**不能指望它兜底**任何语法差异

## 修复

### 不要依赖它

```yaml
# 留着无害，但注释必须写明"零效果"，否则后人会误以为它是保障
url: jdbc:dm://host:5236/APP_SCHEMA?compatibleMode=mysql   # 零效果，仅保留兼容书写
```

更好的做法是**删掉**，避免误导：

```diff
-url: jdbc:dm://host:5236/APP_SCHEMA?compatibleMode=mysql
+url: jdbc:dm://host:5236/APP_SCHEMA
```

### 真正的兼容级别（不建议动）

```sql
-- 查看实例兼容模式（0=Oracle 兼容，1=MySQL 兼容，具体取值随版本）
SELECT PARA_NAME, PARA_VALUE FROM V$DM_INI WHERE PARA_NAME = 'COMPATIBLE_MODE';
```

⚠️ **实例级参数，建库时 `dminit` 定，之后不可改**（R-102）。在共享实例上想改它会波及其他库，且实际需要重建实例。

本工程实测实例：`COMPATIBLE_MODE = 0`（Oracle 兼容）。所有实测结论都在这个前提下得出。

## 验证

```sql
-- 在带参数与不带参数的连接上跑同一条"应当报错"的 SQL
SELECT TO_CHAR(cr_time,'YYYY-MM') m, COUNT(*) FROM work_order GROUP BY m;
-- 两种连接都报 [-2111] → 证明参数零效果
```

建议把这个验证留档到风险矩阵的"已实测推翻"区，避免后来人重复尝试。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 参数生效了所以某些 SQL 能跑 | 那些 SQL 本来就能跑（`LIMIT` 原生支持） |
| 参数没写对（大小写/拼写） | 三种写法结果一致，不是写法问题 |
| 应该开实例级 `COMPATIBLE_MODE=1` | 实例级不可改；共享实例会影响他人；且会引入未知的新差异 |
| 用了兼容模式就不用改 SQL | 恰恰相反：**兼容模式不是迁移方案**，逐条实测改写才是 |

## 为什么这条值得单独记

它代表一类思维陷阱：**期望一个开关解决问题**。

DM8 迁移的真实工作量和风险都在"逐条 SQL 实测 + 逐列对齐"，没有任何开关能替代。把这条写进踩坑库，是为了让下一个人不再花半天验证同一个假设。

类似的"以为有魔法开关"的想法还有：

- 改 `CASE_SENSITIVE=0` 让大小写不敏感 → 实例级不可改，且会引入新问题（R-102）
- 加 `useUnicode=true&characterEncoding=utf8` 解决中文 → DM8 用 `UNICODE_FLAG`，这些参数无效（R-112）
- 用 `SET NAMES utf8mb4` → DM8 无此语句

## 关联

`docs/references/dm8-instance-parameters.md`「三条判定」；`db-migration-dialect-rewrite` 前置纪律；`db-migration-baseline` §1 实例参数采集。
