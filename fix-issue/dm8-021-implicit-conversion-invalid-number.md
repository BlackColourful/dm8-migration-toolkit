# DM8-021 隐式类型转换不是全双向：`varchar` 列与数值比较会报 `无效的数字`

| 项 | 内容 |
|---|---|
| 错误码 | `无效的数字`（DMException，无 `[-xxxx]` 前缀） |
| 关联风险 | R-904（补充/改判：由“双向宽松”改为“有条件”） |
| 首次发现 | 2026-12-16，Stage 4 行为探针 |
| 状态 | 已验证 |

## 现象

表 `pspapp` 的 `classifyId` 为 `VARCHAR(100)`，列中存有 `'c1'` 等非数字字符串：

```sql
-- 参数绑定：setInt(1) 到 VARCHAR 列
SELECT COUNT(*) FROM pspapp WHERE classifyId = ?;   -- ? 绑定为整型 1
-- 报错：无效的数字

-- 列中含非数字时，字面量也一样
SELECT COUNT(*) FROM pspapp WHERE classifyId = 1;
-- 报错：无效的数字
```

同时：

| 场景 | 结果 |
|---|---|
| `int` 列 = `setString("1")` | 通过（2 行） |
| `varchar` 列 = `setString("c1")` | 通过（3 行） |
| `int` 列 = `setString("abc")`（非数字） | 报错 `无效的数字` |
| `varchar` 列 = `setInt(1)`（列含 `'c1'`） | 报错 `无效的数字` |

## 复现条件

- 列类型 `VARCHAR`，列中**存在非数字字符串**，比较右侧传数值参数/字面量 → 报 `无效的数字`
- 或列类型 `INT`，比较右侧传非数字字符串 → 报 `无效的数字`
- 实例：DM DBMS 8.1.4.80，`COMPATIBLE_MODE=0`，`CASE_SENSITIVE=1`

## 根因

DM8 的隐式转换是“**尝试把字符串转成数字**”的方向在起作用，而不是双向无损：

- 数字列与数字字符串（`'1'`）比较：字符串可转数字 → 通过；
- 字符串列与数字比较：DM8 会把列值按数字解析（或对比较两侧做数值化），列中一旦出现非数字内容即 `无效的数字`。

因此“int/varchar 双向可用”只在**待比较的字符串全是数字**时成立；工程里 `*Id` 类列若实际是 VARCHAR 却按 `jdbcType=INTEGER` 绑定，只是恰好传了数字才没炸。

## 修复 / 处置

1. **让参数类型与列类型一致**：`VARCHAR` 列用 `jdbcType=VARCHAR` 绑定 String；`INT` 列用 `jdbcType=INTEGER` 绑定 Integer。
2. 排查 MyBatis XML 中 `jdbcType=INTEGER` 但对应列在 DDL 中是 `VARCHAR` 的绑定（如 `a = #{x,jdbcType=INTEGER}`），改成 `jdbcType=VARCHAR`。
3. 不要照 PG 加 `CAST(col AS INT)` 之类强制转换（会放大报错面）；也不要依赖“宽松”把数值参数绑到字符串列。
4. 确实需要按数字比较 VARCHAR 列 → 业务上应先存数字或 `CAST(col AS ...)`，并评估非数字数据。

## 来源

- 工程：某 Spring Boot 2.0.3 + MyBatis（XML）工程，2026-12-16 Stage 4 行为探针
- 实例：DM DBMS 8.1.4.80，`COMPATIBLE_MODE=0`，`CASE_SENSITIVE=1`，`LENGTH_IN_CHAR=0`
- 方法：`PreparedStatement` 分别 `setInt` / `setString` 绑定，对比 `VARCHAR` 列与 `INT` 列

## 易混淆

- `无效的数字` 不是列名错误（`[-2111]`），也不是表不存在；先从“参数类型与列类型是否一致”查。
- 既有 R-904“隐式转换宽松到 int/varchar 双向可用”来自另一工程抽查，需限定为“字符串内容全为数字时成立”。
