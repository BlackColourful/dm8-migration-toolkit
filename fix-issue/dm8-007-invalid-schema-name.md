# DM8-007 `无效的模式名[app_schema]`：schema 名大小写敏感，登录名不敏感

| 项 | 内容 |
|---|---|
| 报错 | `无效的模式名[app_schema]` |
| 关联风险 | R-104 |
| 首次发现 | 换环境连库，`app_user` 账号连 `app_schema` schema |
| 状态 | 已验证 |

## 现象

JDBC URL：

```
jdbc:dm://192.168.x.x:5236/app_schema
```

```
无效的模式名[app_schema]
```

但用同一个账号 `app_user` 通过 `disql` 登录是成功的。

## 复现条件

- 实例 `CASE_SENSITIVE = 1`
- schema 实际名是全大写 `APP_SCHEMA`
- JDBC URL 末段或 SQL 里写了小写 `app_schema`

## 根因

DM8 里两个名字的敏感度**不一样**：

| 对象 | 大小写敏感 | 证据 |
|---|---|---|
| **登录用户名** | **不敏感** | `app_user` / `APP_USER` / `App_User` 都能登录 |
| **schema 名** | **敏感** | `app_schema` ≠ `APP_SCHEMA` |

混为一谈的根源：建用户时 DM8 会自动建同名 schema，于是"用户名"和"schema 名"看起来是同一个东西。但校验规则不同。

`CASE_SENSITIVE=1` 时，裸名 identifier 折叠为大写，所以 SQL 里写 `app_schema` 会被折叠成 `APP_SCHEMA` 而**恰好能用**；但 JDBC URL 的末段 schema 参数**不经过折叠**，按字面量比对。

这就解释了一个反直觉现象：**同样是写小写，SQL 里能跑，URL 里不能跑。**

## 修复

URL 末段改成实际 schema 名（通常全大写）：

```diff
-jdbc:dm://192.168.x.x:5236/app_schema
+jdbc:dm://192.168.x.x:5236/APP_SCHEMA
```

**照抄，不要"统一转大写"**——如果厂商给你的 schema 本来就是 `Trs_Ids` 这种混合形式，转大写反而错。判定依据永远是：

```sql
SELECT USERNAME FROM DBA_USERS;
-- 或（无 DBA 权限时）
SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()) FROM DUAL;
```

## 验证

```bash
# 1. 用目标 URL 直连（disql 不一定走同一套 schema 解析）
# 能连上 = URL 正确
```

```sql
-- 2. 确认当前 schema
SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()) FROM DUAL;

-- 3. 确认表可见（schema 对了，表才可见）
SELECT COUNT(*) FROM ALL_TABLES WHERE OWNER = 'APP_SCHEMA';
```

## 易混淆

| 看着像 | 实际是 |
|---|---|
| 账号没权限 / 账号不存在 | 账号能登录（登录名不敏感），是 schema 解析失败 |
| 应该开兼容模式 | 与 `COMPATIBLE_MODE` 无关 |
| 把 `CASE_SENSITIVE` 改成 0 | 实例级不可改（R-102）；且改它会引入全新的引号问题 |
| SQL 里也写小写所以肯定没问题 | SQL 裸名会折叠；URL 参数不折叠。**两者的规则不同** |

## 实测背景

本工程实测两个库：

| schema | 用途 | 大小写 |
|---|---|---|
| `APP_SCHEMA` | 主库 | 全大写 |
| `APP_USER` | 另一环境 | 全大写 |

都是全大写，但**不要把这个当成规律**——它是厂商建库工具的习惯，不是 DM8 的规则。

## 批量排查

```bash
# 找所有 URL 与 SQL 里的 schema 名
rg -n 'jdbc:dm://[^"\s]+' --glob '*.yml' --glob '*.yaml' --glob '*.properties'
rg -n '(?i)OWNER\s*=\s*['\''"]?\w+' --glob '*.sql' --glob '*.xml'
```

对应风险库 **R-104**；`docs/references/dm8-instance-parameters.md`「三条判定」。
