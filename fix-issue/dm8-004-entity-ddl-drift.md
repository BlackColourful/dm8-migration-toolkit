# DM8-004 实体与 DDL 字段漂移

| 项 | 内容 |
|---|---|
| 错误码 | `[-2111]` |
| 关联风险 | R-113 |
| 首次发现 | 迁移后详情页与保存接口全崩 |
| 状态 | 已验证 |

## 现象

```
[-2111] 无效的列名[TITLE]
```

但 `title` 既不在任何 `GROUP BY` 里，DDL 也没加引号。查 `ALL_TAB_COLUMNS` 确认：**这一列压根不存在**。

```
实体 Order：36 个字段（含 title）
DDL work_order：35 列（无 title）
```

## 复现条件

- 实体类（`@TableName` / `@Entity`）字段列表与建库脚本 DDL **曾经**一致，后来某一侧单边改动
- MySQL 时期之所以没暴露：MySQL 的宽松模式 + 实际库里那列存在（说明真实 MySQL 库与 MySQL 版 DDL 脚本已经不一致）
- 迁移时用 **DDL 脚本**建 DM8 库，于是把漂移固化下来了

## 根因

**这不是 DM8 的问题，是迁移暴露的历史缺陷。**

典型链路：

1. 开发改了实体加 `title`
2. 生产 MySQL 库手工 `ALTER TABLE` 加了列
3. 建库脚本 `init.sql` **没同步**
4. 老环境一切正常（库里有列）
5. 迁 DM8 → 按脚本建库 → 没有 `title` → 崩溃

母方案 §1.4 的硬约束「迁移 commit 不夹带历史缺陷修复」正是为此：这个缺陷要**单独记录、单独修**，不和迁移混在一个 commit（R-122）。

## 修复

### 第一步：判定以谁为准

| 情况 | 以谁为准 |
|---|---|
| 生产 MySQL 库确认有该列且有数据 | 以**生产库**为准，补进 DDL |
| 实体是误加 / 已废弃 | 以 **DDL** 为准，删实体字段 |

**不要凭代码猜。** 必须拿生产 MySQL 库的 `information_schema.COLUMNS` 对照：

```sql
-- 在 MySQL 生产库执行
SELECT COLUMN_NAME, COLUMN_TYPE, IS_NULLABLE, COLUMN_DEFAULT, COLUMN_COMMENT
  FROM information_schema.COLUMNS
 WHERE TABLE_SCHEMA = '<db>' AND TABLE_NAME = 'work_order'
 ORDER BY ORDINAL_POSITION;
```

### 第二步：补 DDL（以生产库为准的情况）

```diff
 CREATE TABLE work_order (
   ...
   content CLOB,
+  title <按目标库实际宽度，如 VARCHAR(255)>,
   ...
 );
```

**MySQL 版与 DM8 版两个脚本都要补**，否则下次从 MySQL 重建环境又漂移。

### 第三步：单独 commit

```
fix(TASK-XXXXX): 补齐 work_order.title 字段（实体/DDL 漂移）
```

与迁移 commit 分开。回滚粒度才不会丢失。

## 验证

```sql
-- 逐列比对（不是只比数量）
SELECT COLUMN_NAME, DATA_TYPE, DATA_LENGTH, NULLABLE
  FROM ALL_TAB_COLUMNS
 WHERE OWNER = 'APP_SCHEMA' AND TABLE_NAME = 'WORK_ORDER'
 ORDER BY COLUMN_ID;
```

与实体字段列表**逐列**对，不只看总数相等。总数相等而列不同的情况真实存在（改了一个列名）。

自动化工具：

```bash
python -I <toolkit>/scripts/dm8_verify_schema.py \
  --ddl Install/db/init_dm.sql \
  --src order-service/src/main/java/com/example/app/DO
```

本工程没有单一 `entity` 目录：实体分布在 **13 个 `DO` 目录**（`git ls-files -- '*.java' | grep 'DO/'` 去重目录名共 13 个、51 个 `.java`）。`--src`/`--entity` 是 `action='append'`，**逐目录重复传**才能覆盖全部模块；只传一个只会核到那一个模块的表。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 引号策略问题（DM8-002） | 那个列**存在**只是大小写不符；这个列**不存在** |
| `GROUP BY` 别名（DM8-003） | 那个报错名等于 SELECT 别名；这个报错名在实体里有、库里没有 |
| 补个列就行，不用管 MySQL 版脚本 | 不管的话，MySQL 重建环境还会崩；而且掩盖了"生产库与脚本不一致"这个更严重的问题 |
| 顺手把这个补列放进迁移 commit | 违反 §1.4，回滚时无法只回滚迁移 |

## 预防

- Stage 3 出口必须做**逐列**对齐（`docs/sop/stage-3-schema-migration.md` §3.5 第三步「三向计数对齐」，用 `scripts/dm8_verify_schema.py` 比对）
- 移库前在 MySQL 侧跑一次 `information_schema` 导出，与 DDL 脚本 diff 一遍——**这一步能提前发现全部漂移**
- Flyway / Liquibase 工程相对安全（脚本即事实源），自维护脚本的工程高风险

这条**没有对应的自检规则编号**：实体/DDL 漂移靠 `scripts/dm8_verify_schema.py` 做集合差，不是单条正则能扫出来的——D 类规则（D1–D14）匹配的都是 SQL 文本形态，而漂移是"两份清单对不上"。风险库 R-113、R-122、R-124。
