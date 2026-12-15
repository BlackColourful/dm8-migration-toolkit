---
name: db-migration-verify
description: Stage 5 回归与交付。跑双轨测试（MySQL 基线 vs DM8）、核对 Schema 三向对齐、验证配置真实生效、生成 DM8 验收报告骨架。核心判据是"与基线逐项比对"，不是"D M8 上测试绿了"。
---

# db-migration-verify

## 触发场景

- Stage 4 所有方言适配完成，准备验收
- 准备提 PR / 交付运维
- 需要出具"这次迁移验收通过"的证据

## 前置条件（任一不满足 → 不前进）

- 风险矩阵无 `未开始` / `已定位` 项（`已修复` 需转 `已验证` 或写明证据不足）
- Stage 1 测试集仍在，且 `stage-1-baseline-mysql-green` tag 存在
- DM8 测试实例可用，且是 **PRIMARY**（STANDBY 只读，跑不了 DDL 与写用例）
- Schema 已按 `db-migration-schema-convert` 落库并完成四项核对
- 测试代码无自建 schema 对象（若存在，退回 Stage 1）

## 执行步骤

### 1. 验证测试没绕过真实 schema

```bash
rg -n "(?i)CREATE\s+(DATABASE|SCHEMA|TABLE|TEMPORARY\s+TABLE)|CREATE\s+TABLE\s+\w+\s+LIKE|ALTER\s+TABLE|DROP\s+(TABLE|TEMPORARY\s+TABLE)" src/test -g '*.java' -g '*.sql'
```

要求零命中。任何命中都是 blocker——包括 `@Sql` 脚本、`@BeforeAll`、support helper、fixture `/` 影子表。

### 2. 跑 MySQL 基线回归

```bash
mvn -P integration-mysql-baseline clean test
```

记录：用例数 / 通过 / 失败 / 跳过 / 耗时。

**必须全绿。** 这一步的目的是证明"基线没被 Stage 4 的改动破坏"——如果为迁 DM8 改了 SQL 导致 MySQL 挂了，说明改错了。

### 3. 跑 DM8 全量回归

```bash
mvn -P integration-dm8 clean test
```

记录同上。失败分类：

| 失败类型 | 处置 |
|---|---|
| 真实 bug（SQL 在 DM8 语义不对） | 回 Stage 4 修 |
| 测试断言写死了 MySQL 语义 | 改测试断言为结构断言 + 基线值 |
| schema 缺列 / 缺表 | blocker，回 Stage 3 |
| 驱动 / 连接问题 | 回 Stage 2 |

**不允许**以"DM8 行为不同"为理由直接改断言而不记录——每一处差异都要进报告 §5.6。

### 4. 用例数对比

| 维度 | MySQL 基线 | DM8 | 差异 | 解释 |
|---|---|---|---|---|
| 用例总数 | | | | |
| 通过 | | | | |
| 失败 | | | | |
| 跳过 | | | | |
| 耗时（秒） | | | | |

- 用例数不同 → 必须逐条解释（R-121）。常见原因：`@Disabled`、条件跳过、动态参数化数量不同
- 耗时 > 2× → 记入报告"未解决问题"

### 5. 启动冒烟

```bash
mvn -P integration-dm8 spring-boot:run
```

观察四项（每项都要留证据，截图或日志片段）：

| 检查 | 期望 |
|---|---|
| 启动成功无 ERROR | ✅ |
| `HHH000400: Using dialect: org.hibernate.dialect.DmDialect` | 若工程用 Hibernate，**必须有** |
| 分页实际 SQL 为 ROWNUM 两层包裹 | 打开 SQL 日志抓一条 |
| 数据源初始化无错 | ✅ |

**"配置写了"不等于"生效了"**（R-108）。方言、`DbType`、驱动这三项都要在日志里看到实证。

### 6. 打包产物核对

对**每个可部署制品**（多模块工程要数清，本工程 12 个）：

```bash
unzip -l target/<artifact>.jar | grep -E 'BOOT-INF/lib/(mysql|Dm|DmDialect)'
```

| 项 | 期望 |
|---|---|
| `mysql-connector-java*.jar` | **0 个** |
| `DmJdbcDriver18*.jar` / `Dm8JdbcDriver18*.jar` | 1 个 |
| `DmDialect-for-hibernate*.jar` | 用 Hibernate 时 1 个 |

漏一个制品，那个服务上线就连不上库。

### 7. Schema 完整性（三向对齐）

在 DM8 上执行：

```sql
-- 表 / 视图 / 索引
SELECT COUNT(*) FROM ALL_TABLES   WHERE OWNER = 'APP_SCHEMA';
SELECT COUNT(*) FROM ALL_VIEWS    WHERE OWNER = 'APP_SCHEMA';
SELECT COUNT(*) FROM ALL_INDEXES  WHERE OWNER = 'APP_SCHEMA';
-- 列（防"建了表没建列"）
SELECT COUNT(*) FROM ALL_TAB_COLUMNS WHERE OWNER = 'APP_SCHEMA';
-- 统计信息
SELECT COUNT(*) FROM ALL_TABLES WHERE OWNER = 'APP_SCHEMA' AND LAST_ANALYZED IS NULL;
-- 小写列名残留（引号策略是否分裂）
SELECT COUNT(*) FROM ALL_TAB_COLUMNS
 WHERE OWNER = 'APP_SCHEMA' AND COLUMN_NAME <> UPPER(COLUMN_NAME);
```

三向 = **DDL 声明 / 库内实况 / 实体定义**，三者要逐列对齐，不是只比数量。

然后把 DDL 声明的语句数与库内对象数并列写进报告（本工程实测：索引 89 语句 / 78 对象）。两个数都要有，缺一个会被质疑（R-125）。

**每张表裸名探测**（这是抓 `[-2111]` 最有效的手段）：

```sql
SELECT <各列> FROM <表> WHERE ROWNUM <= 1;
```

所有表都要过，包括非主键、易漂移的业务列。

### 8. 功能回归八项

逐项在 DM8 上手工或脚本验证，留证据：

- [ ] 新增（自增主键回填非空且递增）
- [ ] 详情查询
- [ ] 条件分页（总数正确）
- [ ] 分页无重复无遗漏（相邻页 id 集合**无交集**）
- [ ] 模糊查询（中文 + `%` + `_`）
- [ ] 统计聚合（数值与 MySQL **逐项相等**）
- [ ] 导出（记录数与查询一致，非 0 行）
- [ ] 事务回滚

统计聚合要特别警惕：改 `GROUP BY` 时顺手加了 `MAX()` 会让数值变"合理但错"。

### 9. 生成验收报告

用 `docs/templates/migration-report-template.md`，写 `project-docs/reports/YYYY-MM-DD-dm8-migration-report.md`。

必填要点：

- §1 元信息含**实例参数快照**（`CASE_SENSITIVE` / `LENGTH_IN_CHAR` / `PAGE_SIZE` / `UNICODE_FLAG` / `COMPATIBLE_MODE` / DBMS 版本）
- §3 改造范围用 `git diff --stat stage-1-baseline-mysql-green..HEAD`，按母方案 §5 的**成本分层**分类
  （配置 / 依赖 / 函数 / 语法 / 类型保留字 / 验证；不用裸字母），**范围外改动单列**
- §4 风险矩阵关闭情况，未决必须为 0
- §5 双轨对照（上两步结果）
- **§5.6「与预案的差异」不可省**——这是最有价值的一节，写"原计划怎样 / 实际怎样 / 为什么"
- §6 配置摘要 + 四项生效检查
- §7 未解决问题（无则写"无"，不要留空）
- §8 回滚（**必须回答"切换后写入 DM8 的增量数据怎么办"**）

### 10. 踩坑回灌

扫 `project-docs/fix-issue/` 本次新增条目，按四要素判断是否够通用：

| 落到哪 | 条件 |
|---|---|
| 工具包 `docs/risks/` | 仅现象 + 根因，无操作步骤 |
| 工具包 `docs/sop/` | 是操作指引型（"遇到 X 先做 Y"） |
| 工程 `project-docs/decisions/` | 是方案选型 |
| 工具包 `fix-issue/` | 有完整错误码 + 复现 + 解法 |

只建议，不自动改工具包。

### 11. 打 tag（需授权）

```bash
git tag stage-5-dm8-migration-done-v<版本>
```

**tag 与 push 需明确授权后再执行，不要自动做。**

## 输出

- `project-docs/reports/YYYY-MM-DD-dm8-migration-report.md`
- 控制台：双轨对比表、关键发现、blocker 清单、建议 tag 命令、建议回灌清单

## 约束

- **不自动打 tag、不自动 push**
- 测试失败 → 不前进，报阻塞
- 测试自建 schema 对象 → 不前进，报阻塞
- schema 缺失 → 不前进，报阻塞
- 报告骨架可生成，**结论必须人工签字**
- 任何"DM8 行为不同"的差异都必须写进 §5.6，不允许静默改断言

## 人工复核清单

1. 双轨用例数差异是否逐条解释
2. §5.6 是否写了（很多报告漏这节）
3. 统计数值是否真的逐项比对，还是只看"测试绿"
4. 回滚方案是否回答了增量数据问题
5. 有没有制品漏核对驱动
6. 小写列名残留是否为 0
7. `LAST_ANALYZED` 是否都非空（统计信息收集了没）
8. 报告结论是否只是"测试通过"，还是有可复核的证据链

## 后续

→ PR review（附 `docs/checklists/migration-pr-checklist.md` 勾选结果）
→ 验收签字（`docs/checklists/acceptance-checklist.md`）
→ 回灌工具包
→ 下一个工程从 Stage 0 重来
