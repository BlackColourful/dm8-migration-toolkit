# DM8-006 `GATHER_TABLE_STATS` 的 schema 参数不能传 NULL/USER

| 项 | 内容 |
|---|---|
| 错误码 | `[-7019]` |
| 关联风险 | R-115 |
| 首次发现 | 修完 DM8-005 后，统计信息收集仍失败 |
| 状态 | 已验证 |

## 现象

```sql
CALL DBMS_STATS.GATHER_TABLE_STATS(NULL, 'WORK_ORDER', NULL, 1, FALSE, 'FOR ALL COLUMNS SIZE 1');
```

```
[-7019] 无效的表名
```

表 `WORK_ORDER` 明明存在。

## 复现条件

- 任意 DM8 实例
- `GATHER_TABLE_STATS` 第 1 参数（`ownname`）传 `NULL` 或 `USER`

## 根因

`ownname` 参数**必须是一个能解析成真实 schema 名的值**。DM8 不把 `NULL` 解释为"当前 schema"，也不认 `USER` 这个占位符（`USER` 是 MySQL/PG 习惯；在 DM8 里它既不是保留字字面量也不是合法 schema 名）。

**报错文本极具误导性**：它说"无效的**表名**"，实际错的表名完全没问题，错的是 schema 参数。这是本条最值得记的地方。

## 修复

```diff
-CALL DBMS_STATS.GATHER_TABLE_STATS(NULL, 'WORK_ORDER', ...);
+CALL DBMS_STATS.GATHER_TABLE_STATS(
+       SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()), 'WORK_ORDER', ...);
```

`SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())` 返回当前会话的 schema 名（`VARCHAR`），兼容性最好——不硬编码 schema，换环境（`APP_SCHEMA` / `APP_USER`）不用改脚本。

### 备选写法

```sql
-- 硬编码（可读性好，但换 schema 要改脚本）
CALL DBMS_STATS.GATHER_TABLE_STATS('APP_SCHEMA', 'WORK_ORDER', ...);

-- 字面量 USER 不行，但 SYS_CONTEXT 可以
CALL DBMS_STATS.GATHER_TABLE_STATS(SYS_CONTEXT('USERENV', 'CURRENT_SCHEMA'), 'WORK_ORDER', ...);
```

**推荐第一个（`SF_GET_SCHEMA_NAME_BY_ID`）**，因为它是本工程实测通过的写法。

## 验证

```sql
-- 1. 先确认 schema 名解析正确
SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()) FROM DUAL;
-- 期望：APP_SCHEMA（大写）

-- 2. 收集后检查时间戳
SELECT TABLE_NAME, LAST_ANALYZED FROM ALL_TABLES
 WHERE OWNER = 'APP_SCHEMA' AND TABLE_NAME = 'WORK_ORDER';
-- LAST_ANALYZED 非 NULL

-- 3. 全库无遗漏
SELECT COUNT(*) FROM ALL_TABLES WHERE OWNER = 'APP_SCHEMA' AND LAST_ANALYZED IS NULL;
-- 期望 0
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 表名大小写错 | 表名没错；错的是 schema 参数。**判据：报错名（表名）在 `ALL_TABLES` 里查得到** |
| 表不存在 / 建表失败 | 上一层 Stage 3 的四项核对会暴露表缺失；这里表是有的 |
| schema 名大小写 | 若 `SF_GET_SCHEMA_NAME_BY_ID` 返回大写但库里是小写，报的是 `无效的模式名`（DM8-007），不是 `[-7019]` |
| 权限不足 | 权限问题报 `[-5504]` 类，不是 `[-7019]`（⚠️ `[-5504]` 是**按错误码族类推**、**未在本工程复现**，不要当成与本文其余条目同强度实测） |

**最快的判别法**：报错说"表名无效" → 立刻去查那个表在不在。**在 → 就是 schema 参数问题。**

## 批量排查

```bash
rg -n '(?i)GATHER_TABLE_STATS\s*\(\s*(NULL|USER)' --glob '*.sql'
```

本工程索引脚本共 10 条 `GATHER_TABLE_STATS`，全部需要此修法。

对应 `db-migration-self-check` 规则 **B19**（`SF_ANALYZE_TABLE` → `GATHER_TABLE_STATS`）；风险库 R-115；`docs/sop/stage-3-schema-migration.md` §索引与统计。
