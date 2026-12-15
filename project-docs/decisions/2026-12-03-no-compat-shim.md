---
type: decision
title: 不依赖兼容脚本，靠实测与改写
created: 2026-12-03
updated: 2026-12-03
status: accepted
supersedes: 无
---

# 不依赖兼容脚本，靠实测与改写

## 背景

PG 系国产数据库（如瀚高）可以用厂家提供的 MySQL 函数兼容脚本一次性抹平函数差异。达梦 DM8 **没有**这一类厂家兼容脚本；同时 DM8 的 JDBC URL 支持 `?compatibleMode=mysql`，纸面资料常把两者当作"不用改 SQL"的理由。

实测结论：同一批 SQL 用三种 URL（无参数 / `?compatibleMode=mysql` / 其他写法）执行，结果**字节一致**，实例级 `COMPATIBLE_MODE` 仍为 `0`。该 URL 参数不改变服务端解析行为。

## 候选方案

### 方案 A：实测驱动、只改报错的 SQL（采纳）

- 先用真实实例跑原写法，得到"实测可用 / 实测报错 / 待实测"三类结论
- 只改实测报错的写法；能用但与标准 SQL 有偏差的（如 `NOW()`）优先按标准写法收敛
- 每条改写留下错误码原文或执行结果作为证据

**优点**：改动量最小，避免无谓改写引入新 bug（如把原生支持的 `LIMIT m,n` 改坏分页边界）。
**代价**：需要能访问真实 DM8 实例，测试基线必须先建好。

### 方案 B：URL 带 `compatibleMode=mysql` 兜底（拒绝）

零效果，且容易让方案误判"不用改 SQL"，导致 Stage 4 工期翻倍。

### 方案 C：改实例级 `COMPATIBLE_MODE`（拒绝）

共享实例上会波及其他库，且属于需重启、难回退的变更；本工具包不授权修改实例级参数。

### 方案 D：自研 JDBC / MyBatis 拦截器做 SQL 改写（拒绝）

需要自研 shim，调试困难、性能损耗大，且隐藏改写点使排障失去依据。

## 决策

采用方案 A。不依赖任何兼容脚本，不把 URL 参数当兼容性保障。

## 约束与后果

- `?compatibleMode=mysql` 可留可删，但不得写进设计文档当"兼容保障"
- 实测边界表（`docs/references/mysql-to-dm8-function-mapping.md` §9 与 `docs/references/mysql-to-dm8-syntax-mapping.md` §11）是"先测后改"依据；未实测项标 `待实测`
- Stage 4 的每组改写必须有双轨（MySQL 基线 / DM8）验证证据

## 何时重新评估

- 达梦官方发布可审计的 MySQL 兼容脚本或兼容模式，且在目标实例上实测有效
- 目标实例确实开启了 `COMPATIBLE_MODE` 且确认不影响其他库（仍需逐条复测，不据此省扫描）
