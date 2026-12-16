# DM8 踩坑库（错误码级，跨工程复用）

存放**已完整定位并验证修复**的 DM8 问题。与 `docs/references/dm8-error-codes.md` 的分工：

| | `docs/references/dm8-error-codes.md` | `fix-issue/` |
|---|---|---|
| 定位 | 速查索引 | 完整案例 |
| 内容 | 报错 → 根因 → 一句话处置 | 复现步骤 + 修复 diff + 验证方法 |
| 读者 | 正在被报错卡住的人 | 要判断"我这情况是不是同一个坑"的人 |
| 长度 | 每条约 10 行 | 每条约 40–80 行 |

## 收录标准

四要素齐全才收录（缺一不录，避免变成"听说"）：

1. **现象**：原始报错文本，一字不改（含错误码与中文原文）
2. **根因**：定位到具体机制，不是"不支持"三个字
3. **修复**：可粘贴的 diff 或 SQL
4. **来源**：哪个工程、哪个文件、什么条件下复现

## 索引

| 编号 | 报错 / 现象 | 一句话根因 | 关联风险 |
|---|---|---|---|
| [DM8-001](dm8-001-partial-index.md) | `[-2007] [WHERE]附近出现错误` | 部分索引不支持 | R-114 |
| [DM8-002](dm8-002-quote-strategy-split.md) | `[-2111] 无效的列名[STATUS]` 但建库脚本跑通 | DDL 加引号建小写列，代码裸名折大写 | R-105 |
| [DM8-003](dm8-003-group-by-alias.md) | `[-2111] 无效的列名[TIME_STR]` | `GROUP BY` 引用 SELECT 别名 | — |
| [DM8-004](dm8-004-entity-ddl-drift.md) | 详情/保存接口全崩，`无效的列名[TITLE]` | 实体 36 列 / DDL 35 列 | R-113 |
| [DM8-005](dm8-005-sf-analyze-table.md) | `[-2207] 无法解析的成员访问表达式` | 调了不存在的 `SF_ANALYZE_TABLE` | R-115 |
| [DM8-006](dm8-006-dbms-stats-schema-null.md) | `[-7019] 无效的表名` | `GATHER_TABLE_STATS` 第一参数传 NULL/USER | R-115 |
| [DM8-007](dm8-007-invalid-schema-name.md) | `无效的模式名[app_schema]` | schema 名大小写敏感，登录名不敏感 | R-104 |
| [DM8-008](dm8-008-standby-readonly.md) | `试图在STANDBY模式下，修改用户库` | 连到备库跑 DDL | R-103 |
| [DM8-009](dm8-009-identity-insert.md) | `仅当指定列列表，且SET IDENTITY_INSERT为ON时…` | 显式列名 + 开关，两条件缺一不可 | R-116 |
| [DM8-010](dm8-010-group-by-ordinal.md) | `不是 GROUP BY 表达式` | `GROUP BY 1` 按序号分组 | — |
| [DM8-011](dm8-011-distinct-order-by.md) | `ORDER BY项不在DISTINCT查询项中` | `GROUP BY` 改 `DISTINCT` 后排序列没进投影 | — |
| [DM8-012](dm8-012-grant-mixed.md) | `语法分析出错`，语句是 `GRANT` | 角色与系统权限写进同一条 | — |
| [DM8-013](dm8-013-reserved-word-user.md) | `语法分析出错`，表名 `user` | `user` 裸名不可用；加引号有大小写三态 | R-107 |
| [DM8-014](dm8-014-backtick-to-doublequote.md) | 建库成功但查询全崩 | 反引号批量替换成双引号 | R-106 |
| [DM8-015](dm8-015-limit-pointless-rewrite.md) | 分页出现重复行/漏行，无报错 | 把原生支持的 `LIMIT m,n` 改写成 `OFFSET` | R-123 |
| [DM8-016](dm8-016-empty-string-null.md) | 导出 0 行、筛选无结果，**无报错** | `col != ''` 在 DM8 恒不成立 | R-118 |
| [DM8-017](dm8-017-hibernate-dialect-dead-config.md) | 启动无 `HHH000400`，运行期才报错 | 配置块未被加载 / 被覆盖 | R-108 |
| [DM8-018](dm8-018-compatible-mode-noop.md) | 加了 `compatibleMode=mysql` 但行为没变 | 该参数对 SQL 行为零效果 | — |
| [DM8-019](dm8-019-create-if-not-exists.md) | `语法分析出错`，语句是 `CREATE TABLE IF NOT EXISTS` | DM8 无此语法；重复执行报 `-2124` | — |
| [DM8-020](dm8-020-empty-string-instance-dependent.md) | 空串是否等于 NULL：`'' IS NULL` 在某实例为 NOTNULL | 空串/NULL 语义依实例而定，`col != ''` 不一定静默 0 行（与 `dm8-016` 互补） | R-118 / R-912 |
| [DM8-021](dm8-021-implicit-conversion-invalid-number.md) | `无效的数字`（隐式转换） | `varchar` 列含非数字时与数值比较、`int` 列与非数字字符串比较报错；非全双向 | R-904 |
| [DM8-022](dm8-022-charset-unicode-flag-misleading.md) | 列宽估算偏差 / `列[XXX]长度超出定义` | `UNICODE_FLAG=0` 不等于 UTF-8：某实例 `RAWTOHEX('中')=D6D0`、`LENGTHB('中')=2`（GBK/GB18030 2 字节/汉字），字符集须以编码级实测为准 | R-117 / R-913 |

## 使用方式

1. **先按报错原文搜本表**（中文原文即可，不用记错误码）
2. 命中后读该条的「复现条件」——**不满足复现条件的，可能不是同一个坑**
3. 特别读「易混淆」节：本库多数条目都有"看着像 A 其实是 B"的记录

## 维护约定

- 新增条目必须先在工程侧 `project-docs/fix-issue/` 验证过（先工程后工具包）
- 禁止收录"网上看到""文档说"类信息
- 修复方案若依赖实例参数（`CASE_SENSITIVE` / `LENGTH_IN_CHAR`），必须写明适用实例特征
- 条目一旦被后续实测推翻，**不删除**，改标题加 `[已推翻]` 并保留，避免同一个坑被重新"发现"

## 与工具包其他部分的关系

- `docs/references/dm8-error-codes.md` — 本库的速查版
- `docs/risks/known-risks-dm8.md` — 本库条目对应的风险编号与概率评估
- `docs/sop/stage-4-dialect-adapt.md` — 修复动作落在哪个阶段
