# DM8-012 `GRANT` 混合角色与系统权限

| 项 | 内容 |
|---|---|
| 报错 | `语法分析出错`（无错误码，或 `[-2007]`） |
| 关联风险 | —（属建库脚本类，风险库未单列） |
| 首次发现 | 建库脚本授权语句 |
| 状态 | 已验证 |

## 现象

```sql
GRANT RESOURCE, CREATE SESSION, CREATE TABLE, UNLIMITED TABLESPACE TO APP_SCHEMA;
```

```
语法分析出错
```

**报错文本完全没提"权限类型"**，只说语法错。这是本条最耗时的部分——会让人去查逗号、拼写、引号。

## 复现条件

- 一条 `GRANT` 里同时出现**角色**（`RESOURCE`、`DBA`、`CONNECT`）和**系统权限**（`CREATE SESSION`、`CREATE TABLE`、`UNLIMITED TABLESPACE`）
- 任意 DM8 实例

## 根因

DM8 的 `GRANT` 语法要求角色与系统权限**分开授予**。Oracle 也允许混合，DM8 不允许——这是它与 Oracle 兼容性的一处缺口。

因为报错不含任何"权限"字样，实测时最先怀疑的是语法笔误，白花时间。

## 修复

拆成独立语句：

```diff
-GRANT RESOURCE, CREATE SESSION, CREATE TABLE, UNLIMITED TABLESPACE TO APP_SCHEMA;
+GRANT RESOURCE TO APP_SCHEMA;
+GRANT CREATE SESSION TO APP_SCHEMA;
+GRANT CREATE TABLE TO APP_SCHEMA;
+GRANT CREATE INDEX TO APP_SCHEMA;
+GRANT CREATE VIEW TO APP_SCHEMA;
+GRANT UNLIMITED TABLESPACE TO APP_SCHEMA;
```

一条一句最安全。若全部是角色（如 `GRANT RESOURCE, DBA TO u`）可以合并；全部是系统权限（如 `GRANT CREATE TABLE, CREATE VIEW TO u`）也可以合并——**只有混在一起不行**。

## 验证

```sql
-- 1. 查系统权限
SELECT PRIVILEGE FROM DBA_SYS_PRIVS WHERE GRANTEE = 'APP_SCHEMA';

-- 2. 查角色
SELECT GRANTED_ROLE FROM DBA_ROLE_PRIVS WHERE GRANTEE = 'APP_SCHEMA';

-- 3. 实际能力验证（比查表更可信）
CREATE TABLE __priv_probe (id INT);
CREATE INDEX __priv_probe_idx ON __priv_probe (id);
CREATE VIEW __priv_probe_v AS SELECT id FROM __priv_probe;
DROP VIEW __priv_probe_v;
DROP TABLE __priv_probe;
```

第 3 步才是真证据——权限视图可能有缓存或继承关系，实际建对象才说明真的能用。

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 逗号写错 / 权限名拼错 | 权限名都对；是"角色+权限不能混"这个语法约束 |
| 账号不存在 | 账号不存在报 `无效的用户名` 类错误 |
| `语法分析出错` → 先怀疑保留字 | 本语句里没有保留字；**看到 `GRANT` 就先想混合授权** |
| 拆开后某条失败 = 拆错了 | 可能某权限名本身不存在（如 `UNLIMITED TABLESPACE` 在不同版本可用性不同），逐条排查即可 |

## 定位技巧

`语法分析出错` 有四种独立成因（见 `docs/references/dm8-error-codes.md`）：

| 语句形态 | 先查 |
|---|---|
| `GRANT ...` | **混合授权（本条）** |
| `SELECT ... FROM user` | `user` 保留字（DM8-013） |
| `CREATE INDEX ... WHERE` | 部分索引（DM8-001） |
| 含 `''` 的多条件表达式 | 空串语义失衡（DM8-016） |

按语句首词分流，比逐字符查语法快得多。

## 批量排查

```bash
# 找一条 GRANT 里有多个被授权项的
rg -n '(?i)^\s*GRANT\s+[^;]*,.*\bTO\b' --glob '*.sql'
```

风险库未单列；建议回灌为 `docs/risks/` 新条目。
