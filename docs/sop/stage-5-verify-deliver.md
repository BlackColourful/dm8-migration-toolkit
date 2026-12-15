---
updated: 2026-12-03
stage: 5-verify-deliver
---

# Stage 5 — 验收交付

**目标：出一份可以签字的验收报告，并把踩坑回灌。**

## 5.1 验收前的四项前置检查

任何一项不过，不要开始跑验收：

### 5.1.1 测试未绕过真实 schema

```bash
rg -n "(?i)CREATE\s+(DATABASE|SCHEMA|TABLE|TEMPORARY\s+TABLE)|CREATE\s+TABLE\s+.*\s+LIKE|ALTER\s+TABLE|DROP\s+(TABLE|TEMPORARY\s+TABLE)" src/test -g "*.java" -g "*.sql"
```

要求零命中。有任何命中都是 blocker。

### 5.1.2 无 Mock 数据源

```bash
rg -n "@MockBean|@Mock\b" src/test -g "*.java" | rg -i "dataSource|jdbc|mapper|repository"
```

### 5.1.3 无 `@ActiveProfiles`

```bash
rg -n "@ActiveProfiles" src/test -g "*.java"
```

profile 必须由 Maven 注入，否则双轨切换就失效了。

### 5.1.4 风险矩阵无未决项

矩阵中不允许出现"待定"、"需验证"、"TODO"。

**状态列只有一套词表**（与 `../templates/risk-matrix-template.md`、
`risks/known-risks-dm8.md` 完全一致，不要另造）：

`未开始 / 已定位 / 已修复 / 已验证 / 不适用`

验收要求：

- 允许的终态是 **`已验证`** 或 **`不适用`**。`已验证` 必须填证据列（错误码原文 / 测试用例名 / 执行结果），
  没有证据就退回 `已修复`，等于没关闭。
- `未开始` / `已定位` / `已修复` 都算未决，**必须为 0**。
- "已决策延后"和"明确阻塞"不占状态列，写在**处置列**并注明决策记录路径 / 报告章节，
  状态仍填 `未开始` 或 `已定位`——这样未决计数才不会把"我们决定先不做"和"已经做完"混在一起。

## 5.2 双轨全量回归

```bash
mvn -P integration-mysql-baseline clean test
mvn -P integration-dm8 clean test
```

记录四个数：用例总数、通过、失败、跳过，以及耗时。

填表：

| 维度 | MySQL 基线 | DM8 | 差异 | 解释 |
|---|---|---|---|---|
| 用例总数 | | | | |
| 通过 | | | | |
| 失败 | | | | |
| 跳过 | | | | |
| 耗时（s） | | | | |

**用例数不同要逐个解释**：
- 新增（DM8 特有）
- 删除（MySQL 特有，已下线）
- 调整（断言变化）

耗时爆炸（> 2×）进报告 §7，不要略过。方言改写导致的执行计划退化只能靠这个发现。

## 5.3 功能回归（超出单测范围）

集成测试覆盖不到的功能要单独走：

| 维度 | 检查点 |
|---|---|
| 核心闭环 | 建单 → 派单 → 处理 → 归档，每步的读写 |
| 分页 | 首页、末页、越界页、总数、翻页不重不漏 |
| 排序 | 含 NULL 的排序、多列排序、中文排序 |
| 统计报表 | 按日/月/单位/类型的聚合，数值与 MySQL 版一致 |
| 模糊查询 | 中文关键词、特殊字符（`%`、`_`）、空关键词 |
| 导出 | 大结果集、空结果集、含大字段 |
| 时间边界 | 跨零点、跨月末、跨年、闰日 |
| 大字段 | CLOB/BLOB 读写不截断 |

分页的"翻页不重不漏"要专门测：取第 1、2、3 页，检查三页 id 集合两两不相交且并集等于全量前 N 条。

## 5.4 Schema 完整性核对

```sql
-- 表
SELECT COUNT(*) FROM ALL_TABLES WHERE OWNER='<SCHEMA>';
-- 视图
SELECT COUNT(*) FROM ALL_VIEWS WHERE OWNER='<SCHEMA>';
-- 索引
SELECT COUNT(*) FROM ALL_INDEXES WHERE TABLE_OWNER='<SCHEMA>';
-- 统计信息是否已收集
SELECT TABLE_NAME, NUM_ROWS, LAST_ANALYZED FROM ALL_TABLES WHERE OWNER='<SCHEMA>';
```

与 Stage 3 记录的期望值对比，双口径（语句数 / 对象数）都填。

`LAST_ANALYZED` 为空的表 → 统计信息没收集，按 Stage 3 §3.3.2 补。

## 5.5 配置复核

逐项确认（不信配置，看运行结果）：

- [ ] 每个制品 fat jar 内 mysql 驱动 0 个
- [ ] 每个模块启动日志有 `Using dialect: org.hibernate.dialect.DmDialect`
- [ ] `DbType.DM` 覆盖所有分页插件
- [ ] URL 无 MySQL 专有参数
- [ ] 无 `SET NAMES utf8mb4`
- [ ] 配置外置的键（`DATABASE_URL` 等）在目标环境的注入值已核对

**配置外置场景的特别注意**：若用 `${DATABASE_URL:默认值}` 形式，Maven 构建期**不会**展开 `${...}`，所以 Dockerfile 不需要改；但这也意味着**构建产物里带的是占位符**，必须靠运行环境注入真实值。要验证一次"注入缺失时行为如何"（通常是连默认值或启动失败），并写进交付文档。

## 5.6 回滚方案

必须写清楚并能实际执行：

| 项 | 内容 |
|---|---|
| 回滚触发条件 | 如核心功能不可用、P1 故障 |
| 回滚步骤 | 切配置 → 重启 → 验证（具体到命令） |
| 回滚风险点 | 回 DM8 之后写入的数据在 MySQL 侧不存在 → 数据丢失 |
| 是否演练过 | 是 / 否 |

**最难的部分不是切回去，而是数据**：切换后 DM8 上的增量数据没有回流到 MySQL。回滚方案必须回答"这段数据怎么办"，否则回滚等于数据丢失。

## 5.7 踩坑回灌

扫描工程内新增的踩坑记录：

```bash
ls <project>/project-docs/fix-issue/
```

每条按四要素检查完整性：

1. **问题现象** — 可复现、可观察
2. **根因分析** — 为什么发生
3. **修复动作 / 规避准则** — 怎么解、下次怎么避
4. **真实来源** — 哪个工程、哪个 commit

不满足四要素的，按性质分流：

| 性质 | 去处 |
|---|---|
| 仅现象无根因 | 进 `docs/risks/` 作为风险条目 |
| 操作指引型 | 进 `docs/sop/` 或 playbook |
| 方案选型型 | 留工程 `project-docs/decisions/` |
| 经验答疑型 | 进 FAQ（暂并入 risks 备注） |

通用的（其他 MySQL 工程也可能遇到）→ 复制到本工具包 `fix-issue/`，保留 `source:` 指向原工程，并更新 `fix-issue/README.md` 索引。

## 5.8 生成验收报告

用 `../templates/migration-report-template.md`，写入：

```
<project>/project-docs/reports/YYYY-MM-DD-dm8-migration-report.md
```

必填章节：

- §1 工程基本信息（含目标库版本、实例参数快照）
- §2 各阶段耗时（预计 vs 实际）
- §3 改造范围（`git diff --stat <基线tag>..HEAD`）
- §4 风险矩阵关闭情况
- §5 测试对比（双轨）
- §6 配置变更摘要
- §7 未解决问题
- §8 回滚方案
- §9 附录（决策索引、踩坑索引、关键 commit）
- §10 验收结论（人工签字）

### 5.8.1 报告里必须体现的"实测纠正"

如果工程在改造中推翻了纸面预案的结论（本类工程几乎必然发生），报告要单独列一节"与预案的差异"，逐条写：

| 预案结论 | 实测结果 | 最终处置 |
|---|---|---|
| 例：3 处 SQL 残留需重写 | 三种形态全部通过 | 撤销该判断，不改 |

这一节的价值：**下一个工程不必重复验证同一件事。**

## 5.9 打 tag 与交付

```bash
git tag stage-5-dm8-migration-done-v<版本>
```

**tag 与 push 需明确授权后再执行**，不要自动做。

交付物清单：

- [ ] 验收报告
- [ ] 风险矩阵（全闭环）
- [ ] 建库脚本 + 索引脚本 + 使用前提说明
- [ ] 回滚方案
- [ ] 决策记录
- [ ] 回灌到工具包的 fix-issue 条目
- [ ] 配置变更清单（供运维）

## 5.10 完成标记

只有下面全部为真才算完成：

- [ ] 双轨测试全绿，用例数差异全部有解释
- [ ] 功能回归八项通过
- [ ] Schema 三向对齐：**DDL 声明 / 库内实况 / 实体定义**逐列一致（裸名探测是"库内实况"的取证手段之一，不是第三向本身）
- [ ] 配置复核六项通过
- [ ] 回滚方案已写且数据问题有答案
- [ ] 风险矩阵无未决项
- [ ] 验收报告已生成
- [ ] 踩坑已回灌

## 后续

→ 交付 review
→ 下一个工程从 Stage 0 重来（**不要跳过 Stage 0**，实例参数可能不同）
