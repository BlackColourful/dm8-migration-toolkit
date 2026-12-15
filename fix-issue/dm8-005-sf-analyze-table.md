# DM8-005 `SF_ANALYZE_TABLE` 不存在 · `[-2207]`

| 项 | 内容 |
|---|---|
| 错误码 | `[-2207]` |
| 关联风险 | R-115 |
| 首次发现 | 索引脚本里的统计信息收集语句 |
| 状态 | 已验证 |

## 现象

```sql
CALL SF_ANALYZE_TABLE('work_order');
```

```
[-2207] 无法解析的成员访问表达式
```

## 复现条件

- 任意 DM8 实例
- 调用了 DM8 不存在的系统函数（`SF_ANALYZE_TABLE` 在 DM8 里没有）

## 根因

DM8 收集表统计信息的入口是 `DBMS_STATS` 包，**没有** `SF_ANALYZE_TABLE` 这类单函数封装。

`SF_ANALYZE_TABLE` 这个名字在达梦文档/社区里偶有出现（多与旧版本或第三方脚本有关），但 8.1.4.80 实例上实测不存在。这正是"实测优先于文档"的典型例子。

`[-2207]` 是通用成员访问错误，**报错文本不含函数名**——这是它最难用的地方。

## 修复

```diff
-CALL SF_ANALYZE_TABLE('work_order');
+CALL DBMS_STATS.GATHER_TABLE_STATS(
+       SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()),
+       'WORK_ORDER',
+       NULL, 1, FALSE, 'FOR ALL COLUMNS SIZE 1');
```

⚠️ **换成 `DBMS_STATS` 后马上会遇到第二个坑**：第一参数写法。见 DM8-006。

## 验证

```sql
-- 收集后应立即有收集时间戳（不是 NULL）
SELECT TABLE_NAME, LAST_ANALYZED, NUM_ROWS
  FROM ALL_TABLES
 WHERE OWNER = 'APP_SCHEMA'
 ORDER BY TABLE_NAME;
-- LAST_ANALYZED 全部非 NULL 才算成功
```

批量核对：

```sql
SELECT COUNT(*) FROM ALL_TABLES
 WHERE OWNER = 'APP_SCHEMA' AND LAST_ANALYZED IS NULL;
-- 期望 0
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 权限不足 | 权限不足报的是权限类错误码，不是 `[-2207]` |
| 表名写错 | 表名错报 `[-7019]`；`[-2207]` 是**函数/成员**解析失败 |
| 语句里没法定位是哪个函数 | 只要语句里出现 `SF_` 前缀调用，先怀疑它 |

## 定位技巧

`[-2207]` 不报函数名，所以排查顺序：

1. 语句里搜 `SF_` / `DBMS_` / 自定义包前缀
2. 逐个 `SELECT <函数>(...) FROM DUAL` 试，报错的那个就是
3. 确认替代函数名（查 `ALL_OBJECTS` 或 `docs/references/`）

```sql
-- 确认某函数是否真的存在
SELECT OBJECT_NAME, OBJECT_TYPE FROM ALL_OBJECTS
 WHERE OBJECT_NAME = 'SF_ANALYZE_TABLE';
-- 0 行 → 确实不存在，不用怀疑写法
```

## 批量排查

```bash
rg -n '(?i)\bSF_[A-Z_]+|(?i)CALL\s+\w+\s*\(' --glob '*.sql'
```

对应 `db-migration-self-check` 规则 **B19**（`SF_ANALYZE_TABLE(`，实测 `[-2207]`）；风险库 R-115。
