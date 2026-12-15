---
updated: 2026-12-03
topic: MySQL → DM8 类型与 DDL 映射
---

# MySQL → DM8 类型与 DDL 映射

## 一、数值类型

| MySQL | DM8 | 判定 | 注意 |
|---|---|---|---|
| `TINYINT` | `TINYINT` | ✅ | — |
| `TINYINT(1)` 作布尔 | `TINYINT` 或 `BIT` | ⚠️ | 看 ORM 映射，不要盲改 |
| `TINYINT UNSIGNED` | `SMALLINT` | ❗ | DM8 无 `UNSIGNED` |
| `SMALLINT` | `SMALLINT` | ✅ | — |
| `SMALLINT UNSIGNED` | `INT` | ❗ | 升类型 |
| `MEDIUMINT` | `INT` | ❗ | DM8 无此类型 |
| `INT` / `INTEGER` | `INT` / `INTEGER` | ✅ | — |
| `INT UNSIGNED` | `BIGINT` | ❗ | 升类型保住范围 |
| `BIGINT` | `BIGINT` | ✅ | — |
| `BIGINT UNSIGNED` | `DECIMAL(20,0)` | ❗ | 无符号范围超出 BIGINT |
| `DECIMAL(M,D)` / `NUMERIC` | `DECIMAL(M,D)` / `NUMERIC` | ✅ | — |
| `FLOAT` | `FLOAT` | ⚠️ | 精度需实测 |
| `DOUBLE(M,D)` | `DECIMAL(M,D)` | ❗ | — |
| `DOUBLE` | `DOUBLE` / `DOUBLE PRECISION` | ⚠️ | — |
| `BIT(n)` | `BIT` | ⚠️ | — |

### 1.1 UNSIGNED 的处理原则

DM8 没有无符号类型。处理顺序：

1. **优先升类型**：`INT UNSIGNED` → `BIGINT`（范围覆盖 MySQL 的 0~4294967295）
2. 若 `BIGINT UNSIGNED` → `DECIMAL(20,0)`（20 位可容纳 18446744073709551615）
3. **不要在 DDL 里保留 `UNSIGNED`**，会直接语法错

副作用提醒：升类型后 Java 实体的 `Long` / `Integer` 映射一般不受影响，但**索引大小与内存占用会变**，宽表要注意单行上限。

### 1.2 TINYINT(1) 的布尔语义

MySQL 里 `TINYINT(1)` 常被当作布尔。DM8 侧：

| 方案 | DDL | 实体 | 适用 |
|---|---|---|---|
| A | `TINYINT` | `Integer` / `Boolean` | 保守，兼容性好 |
| B | `BIT` | `Boolean` | 语义清晰，但驱动/ORM 映射需实测 |

**不要凭"应该用 BIT"就改。** 实测确认驱动与 ORM 对 `BIT` 的映射行为后再定。若原工程用 `Integer` 存 0/1，保持 `TINYINT` + `Integer` 最稳。

## 二、字符类型

| MySQL | DM8 | 判定 | 注意 |
|---|---|---|---|
| `CHAR(n)` | `CHAR(n)` | ✅ | — |
| `VARCHAR(n)` | `VARCHAR(n)` | ✅ | 长度语义见 §2.1 |
| `TINYTEXT` | `VARCHAR(255)` | ❗ | — |
| `TEXT` | `TEXT` / `CLOB` | ⚠️ | 见 §2.2 |
| `MEDIUMTEXT` | `CLOB` | ❗ | — |
| `LONGTEXT` | `CLOB` | ❗ | — |
| `ENUM(...)` | `VARCHAR(n)` + 应用层校验 | ❗ | DM8 无 `ENUM` |
| `SET(...)` | `VARCHAR(n)` | ❗ | 同上 |

### 2.1 VARCHAR 长度语义

取决于实例的 `LENGTH_IN_CHAR`：

| `LENGTH_IN_CHAR` | `VARCHAR(10)` 含义 |
|---|---|
| `0` | 10 **字节**（UTF-8 中文约 3 字节/字 → 约 3 个汉字） |
| `1` | 10 **字符** |

**这是最容易埋雷的参数**：MySQL 的 `VARCHAR(10)` 是字符数，若 DM8 实例 `LENGTH_IN_CHAR=0`，同样的 DDL 从 10 个汉字变成 3 个，超长插入直接报错。

处置：
- 实例 `LENGTH_IN_CHAR=1` → 直接平移
- 实例 `LENGTH_IN_CHAR=0` → **需要把长度乘系数**（中文场景保守按 ×3），或评估业务实际长度

必须先在 Stage 0 拿到该参数，不能默认。

### 2.2 TEXT vs CLOB

两者都能存大文本，差异：

| 项 | `TEXT` | `CLOB` |
|---|---|---|
| 长度上限 | 较大但有限 | 很大（受页大小影响） |
| JDBC 读取 | 通常按 String 读 | 可能返回 LOB 句柄 |
| 驱动行为 | 直接 | 实测驱动对 CLOB 列可能打印 `<<BLOB>>` 占位而非内容 |

**实测注意**：`DmJdbcDriver18` 对某些大字段列在结果集打印/日志里显示 `<<BLOB>>`，这是驱动的 LOB 表现，**不代表数据丢了**。验证大字段是否完整，要用 `LENGTH(col)` 或取出后比长度，不要看日志打印。

## 三、二进制类型

| MySQL | DM8 | 判定 |
|---|---|---|
| `BINARY(n)` | `BINARY(n)` / `VARBINARY(n)` | ⚠️ |
| `VARBINARY(n)` | `VARBINARY(n)` | ✅ |
| `TINYBLOB` | `BLOB` | ❗ |
| `BLOB` | `BLOB` | ✅ |
| `MEDIUMBLOB` | `IMAGE` | ❗ |
| `LONGBLOB` | `IMAGE` | ❗ |

## 四、日期时间类型

| MySQL | DM8 | 判定 | 注意 |
|---|---|---|---|
| `DATE` | `DATE` | ✅ | — |
| `TIME` | `TIME` | ✅ | — |
| `DATETIME` | `TIMESTAMP` | ❗ | 精度与范围不同 |
| `DATETIME(n)` | `TIMESTAMP(n)` | ⚠️ | 小数秒精度需实测 |
| `TIMESTAMP` | `TIMESTAMP` | ⚠️ | MySQL 的 TIMESTAMP 有 2038 限制与时区语义，DM8 不同 |
| `YEAR` | `INT` / `SMALLINT` | ❗ | DM8 无 `YEAR` |
| `DATETIME DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP` | **不支持**（DM8 无 `ON UPDATE`） | 🚫 | 见 §4.1 |

### 4.1 ON UPDATE CURRENT_TIMESTAMP

DM8 没有这个能力，三种处置：

**方案 A：触发器**

```sql
CREATE OR REPLACE TRIGGER trg_work_order_upd
BEFORE UPDATE ON work_order
FOR EACH ROW
BEGIN
  :NEW.update_time := CURRENT_TIMESTAMP;
END;
/
```

**方案 B：应用层写入**（推荐）

在 `BaseDO` 之类的基类里统一设置更新时间。若工程已有 `@TableField(fill = FieldFill.INSERT_UPDATE)` 之类的机制，直接用它，比触发器可控。

**方案 C：MyBatis-Plus 自动填充**

```java
@TableField(fill = FieldFill.INSERT_UPDATE)
private Date updTime;
```

**选择建议**：已用 MyBatis-Plus → 方案 C；有大量原生 SQL 写入 → 方案 A；两者都有 → 方案 B 在 DAO 层统一。

**不要把三种方案混用**，否则更新时间会互相覆盖。

## 五、其他类型

| MySQL | DM8 | 判定 |
|---|---|---|
| `JSON` | `CLOB` / 原生 JSON（需实测） | ⚠️ |
| `GEOMETRY` / `POINT` | 需实测 | ⚠️ |
| `ENUM` | `VARCHAR` | ❗ |
| `SET` | `VARCHAR` | ❗ |

### 5.1 JSON 的处置

MySQL 5.7+ 的 `JSON` 类型 + `JSON_EXTRACT` / `->` / `->>` 运算符在 DM8 上无直接等价。

三选一：
1. 用 `CLOB` 存字符串，JSON 解析全放应用层（**最稳**）
2. 用 DM8 原生 JSON 函数（需实测版本支持度）
3. 需要查询 JSON 内部字段 → 设计上改为独立列

## 六、DDL 语法

| MySQL | DM8 | 判定 |
|---|---|---|
| `AUTO_INCREMENT` | `IDENTITY(1,1)` | ❗ |
| `PRIMARY KEY` 行内 | `PRIMARY KEY` 行内或独立子句 | ✅ |
| `ENGINE=InnoDB` | 删除 | ❗ |
| `DEFAULT CHARSET=utf8mb4` | 删除 | ❗ |
| `COLLATE=utf8mb4_general_ci` | 删除 | ❗ |
| `COMMENT '...'` 行内 | 需拆 `COMMENT ON COLUMN` | ⚠️ |
| `CREATE TABLE ... LIKE ...` | 🚫 | ❗ |
| `CREATE INDEX ... WHERE ...` | 🚫 部分索引 | ❗ |
| `KEY idx(col(10))` 前缀索引 | 🚫 | ❗ |
| `CREATE INDEX IF NOT EXISTS` | 🚫 | ❗ |
| `ALTER TABLE ... ADD COLUMN IF NOT EXISTS` | 🚫 | ❗ |
| `ADD CONSTRAINT IF NOT EXISTS` | 🚫 | ❗ |
| `CREATE OR REPLACE VIEW` | ✅ | — |
| `DROP TABLE IF EXISTS` | ✅ | — |
| `DROP VIEW IF EXISTS` | ✅ | — |
| `CREATE SEQUENCE` | ✅ | — |

### 6.1 自增列

```sql
-- MySQL
id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY

-- DM8
id BIGINT IDENTITY(1,1) NOT NULL,
PRIMARY KEY (id)
```

要点：
- `IDENTITY(1,1)` = 起始 1、步长 1
- 通常把 `PRIMARY KEY` 写成独立子句，可读性更好
- **显式插入自增列**需要 `SET IDENTITY_INSERT`（见 `stage-3` §3.4）

### 6.2 注释

MySQL 行内注释：

```sql
CREATE TABLE t (
  id BIGINT COMMENT '主键'
);
```

DM8 需拆开：

```sql
CREATE TABLE t (id BIGINT);
COMMENT ON COLUMN t.id IS '主键';
COMMENT ON TABLE t IS '表说明';
```

⚠️ 部分 DM8 版本支持行内 `COMMENT`，需实测。批量转换时若不确定，统一拆成 `COMMENT ON`——两种都支持的写法比赌一种安全。

### 6.3 幂等脚本

DM8 对 `IF EXISTS` 的支持是**不对称**的：`CREATE ... IF NOT EXISTS` 不支持；`DROP TABLE IF EXISTS` / `DROP VIEW IF EXISTS` 支持；视图另有 `CREATE OR REPLACE VIEW`。详见 `fix-issue/dm8-019-create-if-not-exists.md`，幂等写法见 `references/mysql-to-dm8-syntax-mapping.md` §9.1。

**最省事的做法**：建表脚本以 `DROP TABLE IF EXISTS` 开头，但**必须明确它只能运行在空 schema 上**，并在脚本头注释里写清。

## 七、完整 DDL 转换示例

### MySQL 原版

```sql
CREATE TABLE `work_order` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT COMMENT '主键',
  `title` varchar(255) DEFAULT NULL COMMENT '标题',
  `status` int(11) DEFAULT NULL,
  `content` longtext,
  `amount` double(10,2) DEFAULT NULL,
  `action_time` datetime DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  `cr_time` datetime DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  KEY `idx_status` (`status`),
  KEY `idx_title_prefix` (`title`(10))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_general_ci;
```

### DM8 转换版

```sql
CREATE TABLE work_order (
  id BIGINT IDENTITY(1,1) NOT NULL,
  title VARCHAR(255) NULL DEFAULT NULL,
  status INT NULL DEFAULT NULL,
  content CLOB,
  amount DECIMAL(10,2) NULL DEFAULT NULL,
  action_time TIMESTAMP NULL DEFAULT NULL,
  cr_time TIMESTAMP NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (id)
);

CREATE INDEX idx_status ON work_order(status);
-- 前缀索引改为完整列索引
CREATE INDEX idx_title_prefix ON work_order(title);

COMMENT ON COLUMN work_order.id IS '主键';
COMMENT ON COLUMN work_order.title IS '标题';

-- ON UPDATE 去掉，由应用层或触发器负责
```

逐项说明：

| 变更 | 原因 |
|---|---|
| 反引号全删 | 裸名折叠大写，避免引号策略分裂 |
| `bigint(20)` → `BIGINT` | DM8 无显示宽度 |
| `AUTO_INCREMENT` → `IDENTITY(1,1)` | 语法差异 |
| `longtext` → `CLOB` | 类型映射 |
| `double(10,2)` → `DECIMAL(10,2)` | 精度确定性 |
| `datetime` → `TIMESTAMP` | 类型映射 |
| `ON UPDATE CURRENT_TIMESTAMP` 删除 | 无等价，改应用层 |
| `KEY` 行内 → 独立 `CREATE INDEX` | DM8 的索引通常独立建 |
| `title(10)` 前缀索引 → 完整索引 | 前缀索引不支持 |
| `COMMENT` 行内 → `COMMENT ON` | 语法差异 |
| `ENGINE` / `CHARSET` / `COLLATE` 删除 | 实例级或不存在 |

## 八、类型映射的验收检查

| 检查 | 方法 |
|---|---|
| 列数一致 | 实体字段数 == DDL 列数 |
| 列名一致 | **逐名比对**，不只看数量 |
| 类型兼容 | 抽查每类的极值写入（大数、长文本、微秒时间） |
| 自增可用 | 插入后主键回填非空且递增 |
| 大字段完整 | `LENGTH(col)` 与写入长度一致 |
| 时间精度 | 写入带微秒的值，读回比对 |
| NULL 语义 | 写入 NULL 与空串，查询行为符合预期 |

## 参考

- `references/mysql-to-dm8-syntax-mapping.md`
- `references/mysql-to-dm8-function-mapping.md`
- `references/dm8-instance-parameters.md`（`LENGTH_IN_CHAR` / `PAGE_SIZE` 的影响）
- `sop/stage-3-schema-migration.md`
