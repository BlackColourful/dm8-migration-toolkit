---
updated: 2026-12-03
stage: 3-schema-migration
---

# Stage 3 — Schema 迁移

**目标：产出一个"应用真能用"的 schema，而不是一个"脚本跑得完"的 schema。**

本阶段最大的风险不是报错，而是**假成功**：脚本大半跑通、表也建出来了、计数看着对，但应用一查就 `无效的列名`。

## 3.1 建库建用户（谁做）

分工必须写清楚，这是容易扯皮的地方：

| 项 | 责任方 |
|---|---|
| 表结构转换 + 数据灌入 | 厂商迁移工具（DTS 或等价物） |
| 建表空间、建用户/模式、授权 | **本项目 / 运维**（厂商工具不做） |
| 建表、索引、视图、种子数据 | 本项目脚本（本阶段产物） |
| 统计信息收集 | **本项目脚本，且必须在数据灌入完成之后**（见 §3.3.2 末尾） |

**不要假设迁移工具会建用户和表空间。** 实测中这一步被错误归属，导致开工时无人负责。

### 3.1.1 建 schema

```sql
-- 方式一：建用户即建同名 schema
CREATE USER WORKORDER IDENTIFIED BY "********";

-- 方式二：显式建 schema，挂到已有用户下
CREATE SCHEMA WORKORDER AUTHORIZATION SYSDBA;

-- 删除
DROP SCHEMA WORKORDER CASCADE;    -- 连对象一起删
DROP SCHEMA WORKORDER RESTRICT;   -- 非空时拒绝
```

规则：

- **schema 名大小写敏感**。`/app_schema` → `无效的模式名[app_schema]`；必须 `/APP_SCHEMA`。
- **登录名大小写不敏感**，schema 名敏感。两者别当成一回事。
- 裸名 `CREATE USER app_user` 会被折叠为大写 `APP_USER`；加引号 `CREATE USER "app_user"` 才保留小写。**建议一律大写**，与裸名建表策略一致。
- 与贵州/异地环境交接时，必须**重新核对**对方的 schema 名大小写，不能假设与本环境一致。

### 3.1.2 授权（必须分开写）

```sql
-- 正确：角色与系统权限分开，两条语句
GRANT RESOURCE TO WORKORDER;
GRANT CREATE TABLE TO WORKORDER;
GRANT CREATE INDEX TO WORKORDER;
GRANT CREATE VIEW TO WORKORDER;
GRANT CREATE SEQUENCE TO WORKORDER;
```

```sql
-- 错误：混在一条里
GRANT RESOURCE, CREATE TABLE TO WORKORDER;   -- 语法分析出错
```

实测结论：**`GRANT` 的角色与系统权限必须拆成独立语句**，混写报 `语法分析出错`。

需要的最小权限集（覆盖本类工程的建表 + 索引 + 视图 + 序列）：

| 权限 | 用途 |
|---|---|
| `RESOURCE` | 基础对象创建 |
| `CREATE TABLE` | 20 张表 |
| `CREATE INDEX` | 78 个索引 |
| `CREATE VIEW` | 2 个视图 |
| `CREATE SEQUENCE` | 序列（如有） |

TEMP 表空间**不需要配额**。数据文件初始大小受取值范围限制：`取值范围为(128~67108863)M`，小于 128 会报错。

### 3.1.3 表空间

若实例已有通用表空间（如 `MAIN`），**直接复用**，不要为每个业务库新建。实测实例上已有 `MAIN/ROLL/SWT_GATEWAY/SYSTEM/TEMP`，业务库挂在 `MAIN` 下即可。

数据文件目录在实例侧（如 `/home/dmdba/dmdbms/data/DM_01/`），不要在脚本里硬编码，作为部署参数外置。

### 3.1.4 主备

**所有 DDL 只能在主库执行。** 在备库执行报：

```
试图在STANDBY模式下，修改用户库
```

排查顺序：先查 `V$DATABASE` 的 `STATUS$`/`MODE$`，确认连的是主库，再执行脚本。这条踩过一次就是白跑一遍。

## 3.2 DDL 转换

### 3.2.1 类型映射

| MySQL | DM8 | 注意 |
|---|---|---|
| `BIGINT AUTO_INCREMENT` | `BIGINT IDENTITY(1,1)` | 配合 `PRIMARY KEY (id)` |
| `INT` / `INT UNSIGNED` | `INT` / `BIGINT` | DM8 无 `UNSIGNED`，去掉后升类型 |
| `TINYINT(1)` 作布尔 | `TINYINT` 或 `BIT` | 看 ORM 映射，别想当然 |
| `VARCHAR(n)` | `VARCHAR(n)` | 语义随 `LENGTH_IN_CHAR` 变 |
| `TEXT` / `LONGTEXT` | `TEXT` / `CLOB` | CLOB 的读取行为与 MySQL 不同 |
| `BLOB` / `LONGBLOB` | `BLOB` / `IMAGE` | 驱动侧 LOB 处理差异 |
| `DATETIME` | `TIMESTAMP` | 精度需实测 |
| `DOUBLE(M,D)` | `DECIMAL(M,D)` | — |
| `ENGINE=InnoDB` | 删除 | — |
| `DEFAULT CHARSET` / `COLLATE` | 删除 | 实例级 |
| `ON UPDATE CURRENT_TIMESTAMP` | 无直接等价 | 需触发器或在应用层写 |

### 3.2.2 一个可用的 DDL 片段（实测通过）

```sql
CREATE TABLE work_order (
  id BIGINT IDENTITY(1,1) NOT NULL,
  title VARCHAR(255),
  status INT NULL DEFAULT NULL,
  cr_time TIMESTAMP NULL DEFAULT NULL,
  -- ...
  PRIMARY KEY (id)
);
```

特征：裸名、`IDENTITY(1,1)`、`NULL DEFAULT NULL`、`PRIMARY KEY` 独立子句。**没有引号，没有 `ENGINE`，没有 `CHARSET`。**

### 3.2.3 视图

```sql
CREATE OR REPLACE VIEW v_work_order_stat AS
SELECT ... ;
```

DM8 支持 `CREATE OR REPLACE VIEW`。若视图引用了列名，同样遵守裸名策略。

**顺带核查**：视图建出来了不等于有人用。实测中 2 个视图在代码里引用数为 0，属于死对象。清点时要标注，避免为死对象反复调错。

## 3.3 索引与统计信息

### 3.3.1 部分索引（partial index）不支持

MySQL/PostgreSQL 风格的带 `WHERE` 的索引在 DM8 报：

```
[-2007] [WHERE]附近出现错误: 语法分析出错
```

修法：去掉 `WHERE`，建成完整索引；或改用其他手段（如物化列）。

### 3.3.2 统计信息收集

| 写法 | 结果 |
|---|---|
| `ANALYZE TABLE t` | 不可用 |
| `SF_ANALYZE_TABLE('t')` | `[-2207] 无法解析的成员访问表达式` |
| `DBMS_STATS.GATHER_TABLE_STATS('USER', 't', ...)` | `[-7019] 无效的表名` |
| `DBMS_STATS.GATHER_TABLE_STATS(SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()), 't', ...)` | ✅ |

正确写法：

```sql
CALL DBMS_STATS.GATHER_TABLE_STATS(
  SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID()),
  'WORK_ORDER',
  NULL, 1, FALSE, 'FOR ALL COLUMNS SIZE 1'
);
```

要点：
- 第一个参数**必须是真实 schema 名**，不能用 `NULL`、`USER` 占位。
- 表名参数是**字符串**，且注意大小写与建表时一致（裸名建表 → 大写）。
- 列名是保留字时（如 `user`），传字符串 `'user'`。

不收集统计信息的后果：优化器按默认基数估行，执行计划退化，实测慢 10–60 倍。

**顺序很关键：必须在数据灌入之后收集，不能在建表之后立刻收集。**
`GATHER_TABLE_STATS` 采的是**当时**的表统计；空表收集出来的 `NUM_ROWS=0` 会被优化器当真，
后续灌入千万行也不会自动刷新（DM8 无 MySQL 那样的自动统计更新）。

| 时机 | 结果 |
|---|---|
| 建表后立即收集（表空） | ❌ `NUM_ROWS=0`，等于没收集，且看不出错 |
| 数据灌入后收集 | ✅ 正确 |
| 数据变更超过约 10% 后重收集 | ✅ 大表批量变更后需要 |

所以脚本要分两段：`init_dm.sql`（建表）与 `dameng_indexes.sql`（索引+统计）
之间必须插入"数据灌入"这一步，不能把两个脚本连着跑完就宣布完成。

### 3.3.3 语句数 vs 对象数（必须双写）

统计脚本规模时两个数都要给，否则会吵架：

| 口径 | 含义 |
|---|---|
| **语句数** | 脚本里以 `;` 分隔的可执行语句总数 |
| **对象数** | 实际建出的对象数（索引名去重计数） |

实测一个真实工程的索引脚本：**89 条语句** = 76 `CREATE INDEX` + 2 `CREATE UNIQUE INDEX` + 10 `GATHER_TABLE_STATS` + 1 结束 `SELECT`；对应 **78 个唯一索引对象**（覆盖 **12 张表**，最集中的 `work_order` 有 23 个）。

历史文档里出现过 76 / 78 / 89 三个数字互相"矛盾"的情况，实际是口不同。用 `scripts/dm8_statement_count.py` 定案，不要人工数。

## 3.4 种子数据与自增列

> **灌数后必须核验 IDENTITY 计数器**：迁移工具带 `id` 值灌入时，若未同步推进
> 计数器，下一条应用侧插入会撞 `[-6602] 违反唯一性约束`（主键重复）。
> 核验方法见本节末尾的 §3.4.1。

MySQL 允许直接 `INSERT INTO t (id, ...) VALUES (1, ...)`。DM8 对 `IDENTITY` 列显式赋值报：

```
仅当指定列列表，且SET IDENTITY_INSERT为ON时，才能对自增列赋值
```

修法：

```sql
SET IDENTITY_INSERT work_order_type ON;
INSERT INTO work_order_type (id, name, level) VALUES (1, '投诉', '1');
SET IDENTITY_INSERT work_order_type OFF;
```

两个条件必须同时满足：
1. **显式列出列名**（不能 `INSERT INTO t VALUES (...)`）
2. **`SET IDENTITY_INSERT <表> ON`** 已执行，且用完 `OFF`

注意表名大小写：裸名建表时表名是大写，`SET IDENTITY_INSERT` 里的表名同样按裸名折叠。

### 3.4.1 灌数后核验 IDENTITY 计数器

`SET IDENTITY_INSERT ON` 只放开"允许显式赋值"，**不会推进种子值**。
带 `id` 灌入 1 万行后，计数器可能还停在 1，下一条应用侧 `INSERT`（不带 id）立刻主键冲突：

```
[-6602] 违反唯一性约束
```

核验用**行为探针**，不要查数据字典的某个具体列名——DM8 各版本的
`USER_TAB_COLUMNS` 里存种子值的列名不一致，查错列会得到空结果并被误读成"计数器正常"。
探针的做法不依赖任何字典列，任何版本都成立：

```sql
-- 1) 记录当前最大 id
SELECT MAX(id) FROM WORK_ORDER;

-- 2) 空插入一条，看它分配到的 id（这是计数器真实值）
INSERT INTO WORK_ORDER (title, cr_user) VALUES ('IDENTITY-PROBE', '__probe__');
SELECT MAX(id) FROM WORK_ORDER;          -- 记为 probe_id
DELETE FROM WORK_ORDER WHERE cr_user = '__probe__';
```

判定：`probe_id` 必须 **大于** 第 1 步的 `MAX(id)`。
若 `probe_id` 落到一个已被占用的旧 id 上，第 2 步会直接报 `[-6602]`——这也是同一个问题。

用探针而非字典查询，还有个好处：它同时验证了"应用侧不带 id 的插入真的能成功"，
这才是要保的能力。

重设方式：DM8 无 `DBCC CHECKIDENT`，走重建列属性。

```sql
-- 起始值取实测 MAX(id)+1，不要照抄这里的 10001
ALTER TABLE WORK_ORDER MODIFY id BIGINT IDENTITY(10001, 1);
```

> 执行前先确认该表**没有视图或外键依赖**这个列的 IDENTITY 属性；
> 生产库上改列属性要单独走变更窗口，不要在迁移窗口里顺带做。

**验收口径**：每张带 IDENTITY 的表，灌数后把 `MAX(id)` 与 `probe_id` 两个数记进报告。
只验"能插进去"不够——用不冲突的 id 手插也能成功，恰好掩盖了计数器没推进。

## 3.5 判定"库到底能不能用"（最重要的检查）

脚本跑完 + 计数对，**不足以证明库可用**。按以下三步判定：

### 第一步：裸名探测每张表

```sql
SELECT COUNT(*) FROM WORK_ORDER;
SELECT COUNT(*) FROM WORK_ORDER_TYPE;
-- 对全部 20 张表逐条执行
```

任何一张报 `无效的表或视图名` 或 `无效的列名` → 库不可用。

### 第二步：裸名探测关键列

对每张表的每个业务列执行一次（脚本化）：

```sql
SELECT status FROM WORK_ORDER WHERE 1=0;
SELECT title  FROM WORK_ORDER WHERE 1=0;
-- 关键：曾经被加过引号的列 status / type / level / option 必须逐个验证（裸名应全部通过；报 [-2111] 说明 DDL 里还留着引号）
```

这里就是识别"假成功"的地方。若 DDL 里写了 `"status"`，探测会报 `[-2111] 无效的列名[STATUS]`。

### 第三步：三向计数对齐

| 口径 | 期望 |
|---|---|
| 实体字段数 | == DDL 列数（逐列名，不只看数量） |
| DDL 列数 | == 裸名探测通过的列数 |
| Mapper 引用列 | ⊆ DDL 列集合 |

用 `scripts/dm8_verify_schema.py` 自动比对，输出漂移列清单。

**只比数量不比列名是不够的**：实测曾有表数量一致但字母顺序错位，掩盖了一处真实缺失。

## 3.6 实体与 DDL 漂移（独立于迁移的历史缺陷）

这是本阶段最常见的"意外发现"，必须与迁移解耦处理。

实测案例：实体有 `title` 字段，`init.sql` 与 `init_dm.sql` 都没有该列。原因是 2023 年某次需求给实体加了字段、并在 `version.md` 里记了 `ALTER TABLE work_order ADD COLUMN title ...`，但两份建表脚本都漏更新。迁移一跑，详情与保存接口全报 `[-2111] 无效的列名[TITLE]`。

处置原则：

1. 先确认**实体是对的**还是**DDL 是对的**（看业务是否需要该字段）。
2. 修 DDL 时**同时修 MySQL 版与 DM8 版**，保持两套脚本一致。
3. 单独 commit，commit message 说明是历史漂移而非迁移引入。
4. 补一条校验到 CI 或 Stage 5 检查里，防止再次漂移。

对齐后的验收数字（真实工程）：实体 36 列 == DDL 36 列，建表脚本 49/49 条通过，索引脚本 89/89 条通过，20 表 / 2 视图 / 78 索引，7/7 条 MyBatis-Plus 形态语句通过。

### 3.6.1 反向核查：XML 里有、DDL 里没有的列

有些列只存在于 XML 或 ES 实体，DDL 里从来没有，属于**死代码**。典型：某 XML 语句里 `SELECT wo.keywords`，该语句无 Java 调用方、`keywords` 不在 DDL 中、只在 ES 实体里出现。

处置：
- 标记为死代码，记录到事实文件。
- **不要在迁移中顺手删**（超出范围，且可能有外部调用）。
- 也不要为此在 DDL 里加列（会给不存在的功能造一个假字段）。

## 3.7 脚本幂等性与执行前提

若脚本以 `DROP TABLE IF EXISTS` 开头：

- 它**只能打在空 schema 上**。
- 必须在脚本头部写明这条前提，并写进交付文档。
- 运维在已有数据的库上执行会清库——这是上线事故的常见成因。

对策（三选一，写进决策记录）：
1. 建表脚本只用于**首次建库**，改名区分（`init_dm.sql` 一类），不进自动执行链路。
2. 增加守卫：脚本开头检查 `ALL_TABLES` 是否有数据，有则中止。
3. 拆分：`schema-create`（幂等）与 `data-seed`（一次性）分开。

## 3.8 逐表核对行数/主键/索引/约束

迁移工具灌完数据后，逐表核对：

```sql
SELECT COUNT(*) FROM <每张表>;
SELECT COUNT(*) FROM ALL_INDEXES WHERE TABLE_OWNER='<SCHEMA>' AND TABLE_NAME='<T>';
SELECT COUNT(*) FROM ALL_CONSTRAINTS WHERE OWNER='<SCHEMA>' AND TABLE_NAME='<T>';
```

记录原库值、目标值、差异、差异原因。**差异非零必须有解释**（如原库有软删数据、目标库只导了有效数据）。

抽样核对：大字段（CLOB 首尾是否截断）、时间字段（精度与时区）、浮点字段（精度）。

## 3.9 出口检查

- [ ] 建库建用户/授权脚本可重复执行，`GRANT` 已拆成独立语句
- [ ] DDL 全部裸名，加引号的列已列入清单且有理由
- [ ] 建表脚本在**主库**执行通过，语句计数与预期一致（实测 49/49）
- [ ] 索引脚本执行通过，语句数 + 对象数双写（实测 89/89，78 对象）
- [ ] 统计信息已收集，`GATHER_TABLE_STATS` 首参用 `SF_GET_SCHEMA_NAME_BY_ID(CURRENT_SCHID())`
- [ ] 种子数据的 `IDENTITY_INSERT` 已配对 ON/OFF，且 INSERT 显式列出列名
- [ ] **裸名探测**：20 张表 + 全部业务列均通过（这是判定"库可用"的唯一标准）
- [ ] 实体列数 == DDL 列数，且**列名逐一相等**
- [ ] 视图 2 个已建，且在代码中的引用情况已记录
- [ ] 脚本使用前提（目标 schema 必须为空）已写入交付文档
- [ ] 逐表行数/索引/约束核对完成，差异有解释

## 后续

→ Stage 4：`sop/stage-4-dialect-adapt.md`
