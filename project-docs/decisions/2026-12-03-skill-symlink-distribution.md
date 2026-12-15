---
type: decision
title: 用软链而非复制分发 Skills
created: 2026-12-03
updated: 2026-12-03
status: accepted
supersedes: 无
---

# 用软链而非复制分发 Skills

## 背景

使用本工具包的工程需要把 Skills 放进客户端能识别的目录（ZCode：`~/.zcode/skills/`；Claude Code：`<工程>/.claude/skills/`）。分发方式决定"工具包升级"与"工程端感知"之间的耦合形态。

## 候选方案

### 方案 A：软链（symlink）（采纳）

```bash
# ZCode：整包软链
ln -s /path/to/dm8-migration-toolkit ~/.zcode/skills/dm8-migration-toolkit

# Claude Code：单个子技能软链到工程
mkdir -p .claude/skills
cd .claude/skills
ln -s ../../../dm8-migration-toolkit/skills/db-migration-baseline .
```

**优点**：工具包一处修改，所有消费方立即同步；零工具链依赖；Git 层面消费方只提交一条指针。
**代价**：Windows 普通用户创建符号链接需要管理员权限或开发者模式；工程被独立 clone 到别处时相对路径会失效。

### 方案 B：Git submodule（拒绝）

跨平台好，但每个工程各维护指针，升级需逐个 PR，实质上造成版本漂移。

### 方案 C：复制 + 同步脚本（拒绝）

多份拷贝极易漂移，Skill 修改不能立即生效。

### 方案 D：发布为包（拒绝）

Skills 目前没有标准包管理通路，对"Markdown 即产品"的工具包是过度工程。

## 决策

采用方案 A。说明文档放在 `README.md`「在项目中使用」，提供 ZCode 与 Claude Code 两种接入方式。

## 约束与后果

- 工具包内文档凡提到安装路径，一律用占位符 `<toolkit>` / `~/.zcode/skills/dm8-migration-toolkit`，不写具体机器的绝对路径
- 工具包内文档凡提到下游工程路径，一律用 `<project>` 占位符
- 支持 Windows 时必须注明"需管理员权限或开发者模式，或用目录联接 `mklink /J` 替代"

## 何时重新评估

- 客户端官方提供标准 Skill 包管理机制
- 工具包稳定到 v1.0.0 之后改为版本锁定发布节奏
