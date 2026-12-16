---
updated: 2026-12-03
topic: DM8 实例级参数、建库建用户与权限
---

# DM8 实例级参数与建库

## 一、不可变参数（建实例时定，之后改不了）

这组参数定错只能**重建实例**。开工前必须逐个查到实际值。

| 参数 | 查询方式 | 取值 | 影响 |
|---|---|---|---|
| `CASE_SENSITIVE` | `SELECT SF_GET_CASE_SENSITIVE_FLAG();` | `1` 敏感 / `0` 不敏感 | 决定整个引号策略 |
| `PAGE_SIZE` | `SELECT PARA_VALUE FROM V$DM_INI WHERE PARA_NAME='PAGE_SIZE';` | **字节**：8192 / 16384 / 32768（即 8/16/32 KB） | 单行上限、大字段性能。查询返回值是字节数，别当 KB 读 |
| `UNICODE_FLAG` | 同上 | `0`=UTF-8, `1`=GB18030, `2`=EUC-KR | 字符集；**不可仅凭此值判定**，须用 `RAWTOHEX('中')` / `LENGTHB('中')` 实测（见下） |
| `LENGTH_IN_CHAR` | 同上 | `0`=字节, `1`=字符 | `VARCHAR(n)` 语义 |
| `BLANK_PAD_MODE` | 同上 | `0`/`1` | 字符串比较与索引 |
| `CHARSET` | 同上 | `0`=GB18030, `1`=UTF-8, `2`=EUC-KR | 老参数，与 `UNICODE_FLAG` 关联 |

**字符集判定必须以编码级实测为准（2026-12-16 实测回灌，见 `fix-issue/dm8-022`）**：

```sql
SELECT SF_GET_UNICODE_FLAG() FROM DUAL;
SELECT RAWTOHEX('中') FROM DUAL;   -- E4B8AD=UTF-8；D6D0=GBK/GB18030
SELECT LENGTHB('中') FROM DUAL;    -- 3=UTF-8；2=GBK/GB18030
```

某 DM DBMS 8.1.4.80 实例实测 `UNICODE_FLAG=0`、`GLOBAL_CHARSET=0`，但 `RAWTOHEX('中')=D6D0`、`LENGTHB('中')=2`（GBK/GB18030 2 字节/汉字）——即 `UNICODE_FLAG=0` 不等于 UTF-8 3 字节/汉字。列宽估算（`LENGTH_IN_CHAR=0`）应按实测字节数计算：2 字节/汉字 → `VARCHAR(n)` 约 `n/2` 汉字；3 字节/汉字 → 约 `n/3` 汉字。

### 1.1 实测实例快照（可作为参照）

某生产实例（成都环境）：

```
DM DBMS 版本      : 8.1.4.80
CASE_SENSITIVE    : 1
COMPATIBLE_MODE   : 0
PAGE_SIZE         : 32768
UNICODE_FLAG      : 0
主备              : PRIMARY / STANDBY 各一
PWD_POLICY        : 15
SEC_PRIV_MODE     : 0
ENABLE_DDL_ANY_PRIV : 0
```

**关键推论**：`CASE_SENSITIVE=1` 且不可改 → 必须走"裸名折叠大写"策略。任何要求 `CASE_SENSITIVE=N` 的方案在这个实例上都不可能落地。

这也是本工具包反复强调的一点：**纸面方案里"建库设 `CASE_SENSITIVE=N`"这类要求，遇到既有实例时一律作废，方案必须适配实例，而不是反过来。**

### 1.2 查询命令汇总

```sql
-- 大小写敏感
SELECT SF_GET_CASE_SENSITIVE_FLAG();

-- 全部实例参数
SELECT PARA_NAME, PARA_VALUE FROM V$DM_INI
 WHERE PARA_NAME IN ('PAGE_SIZE','UNICODE_FLAG','LENGTH_IN_CHAR',
                     'BLANK_PAD_MODE','COMPATIBLE_MODE','CHARSET','PWD_POLICY',
                     'SEC_PRIV_MODE','ENABLE_DDL_ANY_PRIV');

-- 版本
SELECT * FROM V$INSTANCE;

-- 主备角色
SELECT STATUS$, MODE$ FROM V$DATABASE;
-- 或
SELECT ARCH_STATUS FROM V$ARCH_STATUS;

-- 数据文件目录
SELECT PATH FROM V$DATAFILE;
```

## 二、`COMPATIBLE_MODE`

| 值 | 含义 |
|---|---|
| `0` | 不启用任何兼容模式（DM 原生） |
| 其他 | Oracle / MySQL 等兼容（视版本） |

### 2.1 三条硬规则

1. **不要为了迁移去改实例级 `COMPATIBLE_MODE`。** 共享实例上会影响其他库，且属于需要重启/审慎评估的变更。
2. **URL 上的 `?compatibleMode=mysql` 无害但零效果。** 实测三种 URL 写法跑同一批 SQL，结果字节一致，实例参数仍是 `0`。
3. **不要在设计文档里把兼容模式写成"兼容性保障"。** 真正的保障是改 SQL。

### 2.2 为什么这条值得单列

纸面方案里 `compatibleMode=mysql` 出现频率极高，且被当作"不用改 SQL"的理由。实测证明它没有作用。若团队按这个前提排期（"不用改 SQL，工作量 0.5 天"），进入 Stage 4 就会发现要做大量改写，工期直接翻倍。

**正确的判断顺序**：先在真实实例上跑原 SQL → 确认哪些真的报错 → 只改报错的。

## 三、建库与建 schema

### 3.1 两种方式

```sql
-- 方式一：建用户，DM8 自动建同名 schema
CREATE USER WORKORDER IDENTIFIED BY "********";

-- 方式二：只建 schema，挂到已有用户
CREATE SCHEMA WORKORDER AUTHORIZATION SYSDBA;
```

### 3.2 大小写规则（易错）

| 对象 | 大小写敏感 | 说明 |
|---|---|---|
| schema 名 | **敏感** | `/app_schema` → `无效的模式名[app_schema]`，必须 `/APP_SCHEMA` |
| 登录名 | 不敏感 | `app_user` 与 `APP_USER` 都能登录 |
| 表名 | 裸名折叠大写 | — |
| 列名 | 裸名折叠大写 | — |

裸名 `CREATE USER app_user` 折叠为 `APP_USER`；`CREATE USER "app_user"` 保留小写。

**建议一律用大写裸名**，与裸名建表策略一致：写 `CREATE USER APP_USER`，不要写 `CREATE USER app_user` 再指望它折叠成大写。

### 3.3 交接时必须重新核对

不同环境（不同省份/不同批次部署）的 schema 名大小写可能不同。实测中就存在"研发环境用大写、交付环境由厂商工具建出小写"的情况。

交接清单里加一条：**登录目标环境，执行 `SELECT SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID());`，把返回值写进配置。**

### 3.4 删除

```sql
DROP SCHEMA WORKORDER CASCADE;    -- 连同对象一起删
DROP SCHEMA WORKORDER RESTRICT;   -- 有对象则拒绝
```

`CASCADE` 会删掉全部对象，**生产环境慎用**。

## 四、授权

### 4.1 必须拆成独立语句

```sql
-- 正确
GRANT RESOURCE TO WORKORDER;
GRANT CREATE TABLE TO WORKORDER;
GRANT CREATE INDEX TO WORKORDER;
GRANT CREATE VIEW TO WORKORDER;
GRANT CREATE SEQUENCE TO WORKORDER;
```

```sql
-- 错误：报 语法分析出错
GRANT RESOURCE, CREATE TABLE TO WORKORDER;
```

实测结论：**角色与系统权限混在一条 `GRANT` 里会报语法错**，且错误信息不提示原因。

### 4.2 本类工程的最小权限集

| 权限 | 用途 | 实测需求 |
|---|---|---|
| `RESOURCE` | 基础对象创建 | 必需 |
| `CREATE TABLE` | 建表 | 20 张 |
| `CREATE INDEX` | 建索引 | 78 个 |
| `CREATE VIEW` | 建视图 | 2 个 |
| `CREATE SEQUENCE` | 建序列 | 视工程 |

### 4.3 权限核查

```sql
-- 当前用户的系统权限
SELECT * FROM DBA_SYS_PRIVS WHERE GRANTEE = 'WORKORDER';
-- 或（无 DBA 权限时）
SELECT * FROM USER_SYS_PRIVS;

-- 角色
SELECT * FROM DBA_ROLE_PRIVS WHERE GRANTEE = 'WORKORDER';
```

交接给运维时，把这张查询结果作为"环境就绪"的证据。

## 五、表空间

### 5.1 优先复用

若实例已有通用表空间（实测实例上有 `MAIN` / `ROLL` / `SWT_GATEWAY` / `SYSTEM` / `TEMP`），**业务库直接挂在 `MAIN`**，不要为每个库新建。

新建表空间只有在以下情况才必要：
- 需要独立的数据文件放置策略（不同磁盘）
- 需要独立配额或备份策略

### 5.2 新建表空间的约束

| 项 | 约束 | 报错 |
|---|---|---|
| 数据文件初始大小 | `取值范围为(128~67108863)M` | 小于 128 报错 |
| `AUTO_EXTEND` | 通常设 `1` | — |
| `MAX_SIZE` | 上限，实测常见 `67108863` | — |
| TEMP 表空间配额 | **不需要** | — |

```sql
CREATE TABLESPACE WORKORDER_TS
  DATAFILE '/home/dmdba/dmdbms/data/DM_01/workorder_ts.dbf'
  SIZE 256 AUTOEXTEND ON NEXT 64 MAXSIZE 67108863;
```

数据文件路径**不要硬编码在脚本里**，作为部署参数外置。

## 六、主备

### 6.1 只读约束

备库拒绝所有 DDL：

```
试图在STANDBY模式下，修改用户库
```

### 6.2 执行前必查

```sql
SELECT STATUS$, MODE$ FROM V$DATABASE;
```

在脚本开头加这道守卫，比事后排查便宜。

### 6.3 主备与统计信息

`DBMS_STATS` 也属于写操作，同样只能在主库执行。

## 七、驱动版本矩阵

| 服务端 | 客户端驱动 | 结果 | 备注 |
|---|---|---|---|
| 8.1.4.80 | 8.1.3.100 | ✅ | 实测；客户端低于服务端可用 |
| 8.1.4.80 | 8.1.2.192 | ⚠️ 未实测 | 见于旧文档，采用前需验证 |
| 8.1.4.80 | 8.1.3.140 | ⚠️ 未实测 | 见于旧 skill，采用前需验证 |

**原则**：以实测通过的版本为准写进 POM。文档里的版本号互相矛盾时，不要"取最新"，要"取实测过的"。

驱动文件命名也有两种，打包核对时都要查：

- `DmJdbcDriver18.jar`（安装介质里常见）
- `Dm8JdbcDriver18.jar`（部分发行包/肥 jar 内）

## 八、外部化清单

迁移涉及的环境相关值，应全部外置，不要写死在制品里：

| 项 | 建议键名 | 默认值策略 |
|---|---|---|
| JDBC URL | `DATABASE_URL` | 保留原字面值作默认，便于本地启动 |
| 用户名 | `DATABASE_USERNAME` | 同上 |
| 密码 | `DATABASE_PASSWORD` | **不留默认值**，缺失即启动失败 |
| 数据文件目录 | 部署参数 | 无默认 |
| schema 名 | 含在 URL 末段 | 大写 |

### 8.1 `${...}` 占位符的构建期行为

Spring 的 `${DATABASE_URL:默认值}` 在 **Maven 构建期不会展开**（`${}` 只在 Spring 运行时解析）。因此：

- **Dockerfile 不需要改**（实测 11 个 Dockerfile 零改动）
- 构建产物里带的是占位符字面量
- 真实值必须由运行环境注入（环境变量 / 配置中心）

**要验证一次"注入缺失时行为"**，并写进交付文档：连着默认值（本地开发可用）还是直接启动失败（生产更安全）。

### 8.2 配置中心

若使用 Nacos 等配置中心，需要确认：

- 配置中心里**是否有** `spring.datasource.*` 条目（有则会覆盖本地配置）
- 若有，迁移时**必须同步改**，否则本地改了不生效

实测中曾出现"本地配置全对但启动仍连 MySQL"，原因是配置中心的优先级更高。

## 九、实例侧交接清单

给运维/环境的清单，逐项要回填：

- [ ] DBMS 版本
- [ ] `SF_GET_CASE_SENSITIVE_FLAG()` 返回值
- [ ] `PAGE_SIZE`
- [ ] `UNICODE_FLAG`
- [ ] `LENGTH_IN_CHAR`
- [ ] `BLANK_PAD_MODE`
- [ ] `COMPATIBLE_MODE`
- [ ] 主备角色与主库地址
- [ ] schema 名（`SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())`）
- [ ] 账号与已授权限（`DBA_SYS_PRIVS` 结果）
- [ ] 表空间与数据文件目录
- [ ] 驱动版本与文件路径

## 参考

- `sop/stage-0-kickoff.md`
- `sop/stage-3-schema-migration.md`
- `references/dm8-error-codes.md`
