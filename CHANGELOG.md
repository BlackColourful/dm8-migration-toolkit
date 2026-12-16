# Changelog

All notable changes to this toolkit are documented here.
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 SemVer。

## [0.3.1] - 2026-12-16

由实测回灌：`UNICODE_FLAG=0` 不等于 UTF-8，字符集须以编码级实测为准。

### Added

- `fix-issue/dm8-022-charset-unicode-flag-misleading.md`：某 DM DBMS 8.1.4.80 实例 `UNICODE_FLAG=0`、`GLOBAL_CHARSET=0`，但 `RAWTOHEX('中')=D6D0`、`LENGTHB('中')=2`（GBK/GB18030 2 字节/汉字）；`LENGTH_IN_CHAR=0` 下 `VARCHAR(200)` 可存 100 汉字、101 超长报错
- `docs/risks/known-risks-dm8.md`：新增 R-913（`UNICODE_FLAG=0` 是否等于 UTF-8 字符集）；R-117 检测/处置补充“按实测字节宽重算（非固定 ×3）”

### Changed

- `docs/references/dm8-instance-parameters.md`：`UNICODE_FLAG` 行补充“不可仅凭此值判定”，新增编码级实测 SQL 与列宽估算说明
- `docs/references/dm8-compatibility.md`：字符集行改为“须以 `RAWTOHEX`/`LENGTHB` 实测为准”，补 R-913 / dm8-022
- `fix-issue/README.md`：索引新增 DM8-022
- `VERSION`：`0.3.0` → `0.3.1`

## [0.3.0] - 2026-12-16

由某 Spring Boot 2.0.3 + MyBatis（XML）工程实测回灌：空串语义实例相关、隐式转换非全双向。

### Added

- `fix-issue/dm8-020-empty-string-instance-dependent.md`：空串是否等于 NULL 依实例而定（`'' IS NULL` 实测为 NOTNULL；与 dm8-016 互补）
- `fix-issue/dm8-021-implicit-conversion-invalid-number.md`：`varchar` 列与数值比较 / `int` 列与非数字字符串比较报 `无效的数字`
- `docs/risks/known-risks-dm8.md`：新增 R-912（空串语义依实例）；R-904 改判为“仅字符串内容全为数字时成立”；R-911 标记已实测通过

### Changed

- `docs/references/dm8-compatibility.md`：空串语义行改为“依实例而定（🧪 需在目标实例实测）”，补 `dm8-020`
- `fix-issue/README.md`：索引新增 DM8-020 / DM8-021
- `VERSION`：`0.2.2` → `0.3.0`

## [0.2.2] - 2026-12-15

把发布前自检清单脚本化并接入 CI。

### Added

- `scripts/toolkit_selfcheck.py`：只读、仅标准库的发布前自检（S1 结构完整性 / S2 引用可达 / S3 脱敏与占位 / S4 脚本一致性（`RULES`=72）/ S5 版本与 CHANGELOG 小节），退出码 0 = 通过
- `.github/workflows/selfcheck.yml`：push / PR / 手动触发时运行 `toolkit_selfcheck.py` 与三个脚本 `--help` 冒烟
- `README.md`、`SKILL.md`、`project-docs/plans/2026-12-15-toolkit-smoke-test.md` 补充自检脚本与 CI 的说明

### Changed

- `VERSION`：`0.2.1` → `0.2.2`

## [0.2.1] - 2026-12-15

发布收尾：补许可证、文档互链与版本号。

### Added

- `LICENSE`（MIT License）
- `docs/sop/stage-0-kickoff.md`、`docs/sop/stage-4-dialect-adapt.md`、`docs/checklists/acceptance-checklist.md` 增加指向 `docs/references/dm8-compatibility.md` 等相关文档的互链小节
- `README.md` 增加许可证说明

### Changed

- `VERSION`：`0.2.0` → `0.2.1`

## [0.2.0] - 2026-12-15

对照同类 PG 系迁移工具包（瀚高 HighGo 版）结构，补齐工具包自身的治理文档、特性边界总览与两份下游模板；不改变已有的 DM8 实测结论与映射表口径。

### Added

- `CLAUDE.md`：仓库性质、核心架构、不可动摇的前提假设、Skill 写作约定、元治理目录说明
- `docs/references/dm8-compatibility.md`：DM8 特性边界总览（标识符 / 分页 / DML / DDL / 字符串 / 日期 / 存储对象 / 驱动 / 事务执行计划 / 框架层与测试基础设施）
- `docs/templates/baseline-template.md`：工程基线模板（目标库信息、持久层盘点、SQL 仓统计、真实 schema 对齐、测试现状）
- `docs/templates/test-gap-plan-template.md`：Stage 1 补测执行计划模板（Task 结构、通用硬门禁、DM8 专项验收、进度追踪）
- `project-docs/`：工具包自身元治理——`README.md`、`_meta/doc-catalog.yaml`、`decisions/` 三条（目标库 DM8 / 无兼容脚本路线 / 软链分发）、`plans/` 两条（v1.0.0 路线图 / 发布前自检清单）、`domain/` 标准业务流程
- `docs/risks/known-risks-dm8.md` 新增 R-126～R-129（连接池自动推断、`<foreach separator=";">`、测试 DataSource 硬编码、`GeneratedKeyHolder`）与 R-907～R-911 待验证假设（均标 🧪 待实测）

### Changed

- `README.md` / `SKILL.md`：目录导航与参考入口补入 `CLAUDE.md`、`dm8-compatibility.md`、`project-docs/`、新模板
- `docs/checklists/pre-research-checklist.md`：新增"工程基线已填"检查项
- `skills/db-migration-baseline/SKILL.md`：产出表补入工程基线模板
- `skills/db-migration-test-plan/SKILL.md`：指向 `docs/templates/test-gap-plan-template.md`
- `VERSION`：`0.1.0` → `0.2.0`

## [0.1.0] - 2026-12-15

首个公开整理版。

### Added

- 总入口 `SKILL.md`：DM8 与 PG/HighGo 对照表、核心原则、A–K 六类规则字母表、十个子技能导航、速查结论
- `docs/`：母方案、六阶段 SOP、三张清单、五份参考映射表（语法 / 函数 / 类型 / 实例参数 / 错误码）、风险库、四份模板
- `skills/`：10 个子技能（baseline / sql-scan / test-gap / test-plan / test-execute / schema-convert / dialect-rewrite / self-check / verify / work-cycle-auto）
- `fix-issue/`：19 条 DM8 错误码级踩坑条目 + 索引
- `scripts/`：`dm8_scan.py`、`dm8_verify_schema.py`、`dm8_statement_count.py`（只读、仅标准库）
- `README.md`、`VERSION`、`CHANGELOG.md`、`.gitignore`

### Changed

- 对外发布版做了脱敏：内部工程名 / 模块名 / 组织包名 / schema 与账号示例 / 本机绝对路径均泛化为通用占位符
- 移除了 `scripts/__pycache__` 构建产物
