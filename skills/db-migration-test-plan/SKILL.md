---
name: db-migration-test-plan
description: 读取 test-gap 缺口清单，按模块 × 测试类型 × 优先级拆成可逐条执行的补测任务，并为每个任务写明验收标准。关键约束：Stage 1 只要求在 MySQL 上全绿，但测试写法必须是"DM8 也能跑"的写法，否则 Stage 5 双轨对照没有同一把尺子。
---

# db-migration-test-plan

## 触发场景

- `db-migration-test-gap` 已产出缺口清单
- 准备按批次补测，需要把清单拆成原子任务
- 需要向他人交接"这批测试要测什么、算不算过"

## 前置条件

- 存在 `project-docs/facts/YYYY-MM-DD-test-gap.md`
- 工程源码可扫描

## 输入

无需参数，自动定位最新的 `*-test-gap.md`。

## 执行步骤

### 1. 读取缺口清单

重点读：关键路径缺口、无效覆盖清单、语义绑定清单、blocker、工作量估算。

**blocker 优先**：凡标记"需人工确认"或"schema 缺失"的条目，一律单独成 Task 并排在最前，不允许被合并进正常补测任务。

### 2. 聚合任务

| 规则 | 内容 |
|---|---|
| 第一分组键 | 模块（Mapper / Dao 类） |
| 第二分组键 | 优先级（高 > 中；**高低不混编**） |
| 第三分组键 | 测试类型（单元 / 集成） |
| 粒度 | 一个 Task = 一个模块 × 一种测试类型，**≤10 个方法** |
| 排序 | ① blocker ② 高优先级 + A/B 类 + 空串类 ③ 高优先级 + C 类 ④ 中优先级 |

### 3. 为每个 Task 采集上下文

- 目标类全路径 + 方法签名清单
- 对应 Mapper XML 路径与 SQL 片段
- 已有测试文件路径（含现有测试方法名，作为风格参照）
- 调用方 Service（理解业务语义，用于构造有意义的断言）
- 命中的风险类别（A/B/C/D/E/K）与风险矩阵 ID

### 4. 写验收标准（**这是本技能最关键的部分**）

每个 Task 必须写全下面两组。第一组是通用硬门禁，第二组是 DM8 专项。

#### 4.1 通用硬门禁（缺一不可）

- [ ] 每个方法至少 3 条用例：正常 / 边界 / 异常
- [ ] 断言消息中文
- [ ] 单元测试不 mock 被测类本身，只 mock 外部依赖
- [ ] 集成测试连真实库，**禁止** `@MockBean` 替数据源 / Testcontainers / H2 / HSQLDB
- [ ] 集成测试**禁止建库建表**：`CREATE DATABASE|SCHEMA|TABLE|TEMPORARY TABLE`、`CREATE TABLE ... LIKE`、`ALTER TABLE`、`DROP TABLE|TEMPORARY TABLE`
- [ ] 数据准备只用 DML（`INSERT`/`UPDATE`/`DELETE`），且有清理机制
- [ ] 集成测试**不写 `@ActiveProfiles`**，profile 由 Maven profile + surefire `systemPropertyVariables` 注入
- [ ] schema 缺失 → 标 blocker，不准用临时表/影子表绕过

#### 4.2 DM8 专项（Stage 5 能否复用的前提）

- [ ] 断言不写死 MySQL 报错文案（改判异常类型 + 关键标识）
- [ ] 涉及分页的用例，断言**id 集合不重叠不遗漏**，而不是只断言 `size()`
- [ ] 涉及排序的用例，`ORDER BY` 必须显式包含唯一列（否则 DM8 上分页不稳）
- [ ] 涉及统计聚合的用例，把 MySQL 实测值以**基线常量**形式写在断言里并在注释标注 `// baseline: <日期> <实例>`
- [ ] 涉及空串语义的用例，明确写"本用例验证 `!= ''` 行为"，并在缺口文档标注为语义绑定
- [ ] 测试数据用**标记行**（如 `cr_user='__IT__'`），断言与清理都基于标记，避免全表扫描
- [ ] 不依赖数据库默认排序、默认字符集、默认时区
- [ ] 涉及 `LIMIT` 的用例，为 Stage 5 保留"实测记录"位置（断言旁写 `// DM8: 待实测` 或已实测结论）

### 5. 产出执行计划

写到 `project-docs/plans/YYYY-MM-DD-test-gap-plan.md`，复制 `docs/templates/test-gap-plan-template.md` 回填，结构如下：

```markdown
---
updated: YYYY-MM-DD
来源: project-docs/facts/YYYY-MM-DD-test-gap.md
---

# Stage 1 补测执行计划

## 一、总览
- Task 总数 / 高优先级 / 中优先级 / blocker
- 预估总工时
- 已完成：0 / N

## 二、并行化策略
- 无依赖可并行：<Task 列表>
- 必须先完成：<blocker Task>

## 三、Task 清单

### T-01 <模块> · <单元/集成> · <优先级>
- [ ] 状态
- 涉及方法：`XxxMapper#a`、`#b`
- 源文件：`path:line`
- 已有测试：`path`（或 无）
- 风险类别：A / B / 空串（风险矩阵 M-003）
- 验收标准：见 §4.1 + §4.2（逐项抄入，不要写"同上"）
- 阻塞原因（仅 blocker Task）

## 四、进度追踪
| Task | 模块 | 类型 | 优先级 | 状态 | 完成日期 | 备注 |
|---|---|---|---|---|---|---|
```

**验收标准必须逐条抄进每个 Task**，不允许"同 T-01"。原因：Task 常被分给不同人并行做，写"同上"等于没写。

## 输出

- `project-docs/plans/YYYY-MM-DD-test-gap-plan.md`
- 控制台摘要：Task 总数、优先级分布、blocker 数、预估工时、可并行数

## 约束

- **不生成测试代码**，只出计划
- **验收标准不含 DM8 环境通过**：Stage 1 的目标是建立基线，方言改造在 Stage 4，DM8 验证在 Stage 5
- **但测试写法必须 DM8 可跑**：允许的差异只有数据内容，不允许结构性依赖 MySQL 语义
- 单 Task ≤10 方法
- 高优先级方法不可遗漏；中优先级允许标"按需"
- 命名：单测 `*Test.java`，集测 `*IntegrationTest.java` 或 `*IT.java`（跟随工程既有约定）
- 文件名日期用当天，不要复用旧日期

## 人工复核清单

1. Task 粒度是否合适（>10 方法要拆）
2. 并行策略里有没有隐藏依赖（同一张表的写入用例并行会互相干扰）
3. 验收标准是不是被简化成"测试通过即可"
4. 有没有把 C 类（先测后改）写成"必须改写后才算过"
5. blocker 是否排在最前且单独成 Task
6. 中优先级 Task 的验收标准质量是否与高优先级一致

## 后续

→ `db-migration-test-execute <Task编号>` 逐条执行
→ 全部完成后回刷 `test-gap.md` 覆盖状态
→ 产出 `project-docs/reports/YYYY-MM-DD-test-baseline-mysql.md`
→ 打 tag `stage-1-baseline-mysql-green`（Stage 5 的对照基准）
