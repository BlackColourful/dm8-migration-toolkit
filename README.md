# dm8-migration-toolkit

面向 Java / Spring Boot + MyBatis(-Plus) / Hibernate 工程的 **MySQL → 达梦 DM8（国产数据库）** 迁移工具箱。
与同类工具包最大的区别：**所有结论来自可复现的实测与错误码，而不是厂商兼容性宣传。**

> **先读这一条：DM8 不是 PostgreSQL。** 大量"国产数据库改造"资料把达梦（DM8，Oracle 兼容系）和瀚高（HighGo，PG 系）混为一谈；按 PG 改 DM8 会踩引号策略、标识符大小写折叠、`IDENTITY`、`MERGE` 等一整套错。详见 [SKILL.md](SKILL.md) 开头的对照表。

## 目标

为多个项目复用同一套 MySQL → DM8 迁移方法论：

- **六阶段 SOP**：摸底 → 测试兜底 → 配置切换 → Schema 迁移 → 方言适配 → 验收交付
- **10 个子技能**（`skills/`）：每个阶段有对应的可调用子技能，全流程编排见 `work-cycle-auto`
- **错误码级踩坑库**（`fix-issue/`）：22 条 DM8 实测坑，按现象 / 根因 / 修复 / 来源四要素记录
- **参考映射表**（`docs/references/`）：语法 / 函数 / 类型 / 实例参数 / 错误码
- **只读校验脚本**（`scripts/`）：扫描、Schema 校验、DDL 语句计数

## 当前版本

`0.3.1`（见 [VERSION](VERSION)）—— 在 0.2.2 基础上，0.3.0 回灌空串语义依实例（dm8-020）、隐式转换非全双向（dm8-021）、R-912/R-904 改判/R-911；0.3.1 回灌字符集实测（dm8-022：`UNICODE_FLAG=0` 不等于 UTF-8，须以 `RAWTOHEX`/`LENGTHB` 为准）、R-913 与 R-117 备注。工具包内容在实测项目（MySQL → DM8 8.1.4.80，`CASE_SENSITIVE=1`）上完成闭环并通过独立文档审核。

## 目录结构

```
dm8-migration-toolkit/
├── SKILL.md                        总入口：定位、核心原则、类目字母表、十个子技能、速查
├── CLAUDE.md                       仓库维护约定（给 AI 协作者看的工具包自身说明）
├── docs/
│   ├── 2026-12-03-master-plan.md   母方案（范围、阶段、工期、命名约定）
│   ├── sop/                        stage-0..5 六份作业指导书
│   ├── checklists/                 前置调研 / 迁移 PR / 验收 三张清单
│   ├── references/                 语法 / 函数 / 类型 / 实例参数 / 错误码映射 + 特性边界总览
│   ├── risks/known-risks-dm8.md    R-101 起编号的风险库
│   └── templates/                  实例基线 / 工程基线 / 风险矩阵 / 测试缺口 / 补测计划 / 迁移报告模板
├── skills/                         十个子技能（每个含独立 SKILL.md）
├── fix-issue/                      跨工程可复用踩坑库（DM8 错误码级，22 条）
├── scripts/                        只读脚本（仅标准库，含发布前自检 toolkit_selfcheck.py）
├── project-docs/                   工具包自身的计划 / 决策 / 领域流程（元治理）
├── .github/workflows/              CI：push / PR 时运行 toolkit_selfcheck.py
└── VERSION / README.md / CHANGELOG.md
```

## 在项目中使用

把本工具包的 `skills/` 目录软链接进目标工程的技能目录（ZCode/Claude Code 均可），使工具包更新一次、所有项目生效：

```bash
# 以 ZCode 为例：
mkdir -p ~/.zcode/skills
ln -s /path/to/dm8-migration-toolkit ~/.zcode/skills/dm8-migration-toolkit
```

也可以只把单个子技能链接进去，例如 `ln -s .../skills/db-migration-baseline <项目>/.claude/skills/`。
工具包自身占位路径在文档里写作 `<user>/.zcode/skills/dm8-migration-toolkit` 或 `~/.zcode/skills/dm8-migration-toolkit`，按本机实际安装位置替换即可。

## 技能清单

| 子技能 | 阶段 | 作用 |
|---|---|---|
| `db-migration-baseline` | 0 | 目标库参数采集与前置调研三件套 |
| `db-migration-sql-scan` | 0 | MySQL 特性依赖扫描，产出风险矩阵骨架（A–K 六类规则） |
| `db-migration-test-gap` | 1 | 测试覆盖缺口评估；识别**语义绑定**（MySQL 能过但 DM8 会假失败的断言） |
| `db-migration-test-plan` | 1 | 缺口拆成原子任务；验收标准含 DM8 专项 |
| `db-migration-test-execute` | 1 | 逐条补测；含无 Spring 容器装配、标记行数据、双轨可复用断言写法 |
| `db-migration-schema-convert` | 3 | DDL 转换、引号策略、索引与统计信息、语句数/对象数双计数 |
| `db-migration-dialect-rewrite` | 4 | 按处置方式分组出 diff（只给建议，不自动改代码） |
| `db-migration-self-check` | 5 | 交付前方言遗漏自检 |
| `db-migration-verify` | 5 | 双轨回归、Schema 三向对齐、配置生效验证、验收报告 |
| `work-cycle-auto` | 全程 | 全流程编排，每 Stage 有 GATE；commit/tag/push 需单独授权 |

## 假设与边界

- **目标库**：达梦 DM8（8.x，Oracle 兼容系），不是 HighGo / GaussDB / PostgreSQL。
- **改造对象**：Java / Spring Boot 应用，持久层为 MyBatis、MyBatis-Plus、Hibernate 或 JdbcTemplate。
- **不改架构**：不换 ORM、不拆服务、不重排表结构；迁移 commit 不夹带历史缺陷修复。
- **不做数据迁移执行**：只做迁移前的结构 / 字段 / 行数校验（数据搬运由厂家 DTS 或独立脚本负责）。
- **测试硬门禁**：不允许在测试里建库建表；真实 schema 缺口是 blocker；禁止用 `@MockBean` 或 Testcontainers 替代真实数据库。
- **中间件改造**（Tomcat → BES、Redis/Nacos 等 → 宝兰德、ARM64 麒麟）不在本工具包内。

## 脚本

| 脚本 | 作用 |
|---|---|
| `scripts/dm8_scan.py` | MySQL → DM8 改造点扫描（配置 / SQL / DDL / 制品），输出 md + json |
| `scripts/dm8_verify_schema.py` | 实体字段 ↔ DDL 逐列对齐校验，报漂移列 |
| `scripts/dm8_statement_count.py` | DDL 语句计数与对象计数 |
| `scripts/toolkit_selfcheck.py` | 发布前工具包自检（结构 / 链接 / 脱敏 / 脚本一致性 / 版本），CI 门禁 |

脚本**只读**，不改工程文件，不输出凭据值，仅依赖 Python 标准库。全部以 `python -I` 调用，避免与工程内同名模块冲突：

```bash
python -I <toolkit>/scripts/dm8_scan.py <工程目录> --tracked-only -o <输出目录>
python -I <toolkit>/scripts/dm8_verify_schema.py --ddl <init_dm.sql> --src <实体源码目录>
python -I <toolkit>/scripts/dm8_statement_count.py <文件.sql>
python -I <toolkit>/scripts/toolkit_selfcheck.py        # 修改工具包后自检，退出码 0 = 通过
```

`.github/workflows/selfcheck.yml` 在 push / PR 时自动执行上述自检与脚本 `--help` 冒烟。

## 迭代约定

- 在实测工程中发现的坑，按四要素写进 `fix-issue/dm8-NNN-*.md` 并回灌 `fix-issue/README.md` 索引。
- 版本遵循 SemVer：骨架期 `0.x`，首个完整实测闭环后升 `1.0.0`。
- 每轮修订记录进 [CHANGELOG.md](CHANGELOG.md)。

## 参考

- [SKILL.md](SKILL.md) —— 总入口（**建议先读**）
- [docs/2026-12-03-master-plan.md](docs/2026-12-03-master-plan.md) —— 母方案
- [docs/references/dm8-compatibility.md](docs/references/dm8-compatibility.md) —— DM8 特性边界总览（迁入视角）
- [docs/references/dm8-error-codes.md](docs/references/dm8-error-codes.md) —— 错误码 → 根因 → 处置
- [docs/risks/known-risks-dm8.md](docs/risks/known-risks-dm8.md) —— 风险库
- [fix-issue/README.md](fix-issue/README.md) —— 踩坑库索引
- [project-docs/README.md](project-docs/README.md) —— 工具包自身的元治理记录

## 许可证

[MIT License](LICENSE)。
