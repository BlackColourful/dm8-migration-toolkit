---
type: plan
title: 发布前工具包自检清单
created: 2026-12-15
updated: 2026-12-15
owner: maintainer
status: active
---

# 发布前工具包自检清单

> 用途：每次修改工具包准备提交 / 发布前，逐项执行，确认交付物本身可用。不替代下游工程的六阶段 SOP。
>
> **已脚本化**：S1–S5 由 `python -I scripts/toolkit_selfcheck.py` 自动检查（退出码 0 = 全过），
> 并在 `.github/workflows/selfcheck.yml` 中于 push / PR 时自动运行；下表保留为人工核对口径。

## S1 结构完整性

- [ ] `README.md` / `VERSION` / `CHANGELOG.md` / `SKILL.md` 存在
- [ ] `docs/` 下 sop / checklists / references / risks / templates 齐备
- [ ] `skills/` 下每个子技能都有 `SKILL.md`，frontmatter 含 `name` + `description`
- [ ] 每个 `skills/<name>/SKILL.md` 的 `name` 与目录名一致
- [ ] `scripts/` 下无 `__pycache__` / `*.pyc`

## S2 引用可达

- [ ] 文档内相对路径引用（`docs/templates/x.md`、`../templates/x.md`、`sop/*.md`）指向的文件都存在
- [ ] 模板引用方向与 `SKILL.md`「文档内相对路径的两种写法」一致（docs 下用 `../`，skills 下从工具包根写全路径）
- [ ] 无关外部占位引用（如 `<project>/project-docs/...` 产出路径）被识别为约定路径，不算断链

## S3 脱敏与占位

- [ ] 无内部工程名、内部单号、组织包名、真实账号口令、本机绝对路径
- [ ] 路径占位符统一为 `<toolkit>` / `<project>` / `<user>` / `C:/path/to/your-project`
- [ ] 示例 schema 名统一为 `APP_SCHEMA`，示例表/模块名统一为通用名
- [ ] `git log` 中作者邮箱为公开占位（`<user>@users.noreply.github.com`）

## S4 脚本一致性

- [ ] `python -I scripts/dm8_scan.py --help` 可运行
- [ ] `self-check-rules.md` 的规则数与 `scripts/dm8_scan.py` 的 `RULES` 一致（72 条）
- [ ] 脚本只读、仅标准库、不输出凭据值

## S5 版本与变更记录

- [ ] `VERSION` 已按 SemVer 更新
- [ ] `CHANGELOG.md` 顶部记录本次变更（Added / Changed / Fixed 分类）
- [ ] 若新增 `project-docs/` 文档，已登记进 `_meta/doc-catalog.yaml`

## S6 远端同步（发布时）

- [ ] 本地工作区干净，无未跟踪临时文件
- [ ] `git tag` 与远端一致（若已发版）
- [ ] 远端默认分支与本地一致，逐文件哈希比对一致
