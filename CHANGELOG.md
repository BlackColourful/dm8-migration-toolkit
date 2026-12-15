# Changelog

All notable changes to this toolkit are documented here.
格式参考 [Keep a Changelog](https://keepachangelog.com/zh-CN/1.1.0/)，版本号遵循 SemVer。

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
