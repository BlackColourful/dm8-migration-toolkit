# DM8-022 `UNICODE_FLAG=0` 不等于 UTF-8：以 `RAWTOHEX` / `LENGTHB` 实测字符集与字节宽

| 项 | 内容 |
|---|---|
| 错误码 / 现象 | 无报错；字符集判定错误导致的列宽估算偏差（可能超长报错或过度放大） |
| 关联风险 | R-117（长度按字节）、R-913（字符集判定依实测） |
| 首次发现 | 2026-12-16，某 Spring Boot 2.0.3 + MyBatis（XML）工程收尾复测 |
| 状态 | 已验证（实例相关） |

## 现象

在某 DM DBMS 8.1.4.80 实例（`CASE_SENSITIVE=1`、`LENGTH_IN_CHAR=0`、`COMPATIBLE_MODE=0`、PRIMARY）上直接探测：

```sql
SELECT SF_GET_UNICODE_FLAG() FROM DUAL;
-- 0（参考表通常解释为 UTF-8）

SELECT PARA_NAME, PARA_VALUE FROM V$DM_INI
 WHERE PARA_NAME IN ('UNICODE_FLAG','CHARSET','GLOBAL_CHARSET','LENGTH_IN_CHAR','NVARCHAR_LENGTH_IN_CHAR');
-- GLOBAL_CHARSET = 0
-- LENGTH_IN_CHAR = 0
-- NVARCHAR_LENGTH_IN_CHAR = 1
-- （V$DM_INI 中没有 UNICODE_FLAG / CHARSET 行）

SELECT RAWTOHEX('中') FROM DUAL;   -- D6D0
SELECT LENGTHB('中') FROM DUAL;    -- 2
```

`RAWTOHEX('中')=D6D0`、`LENGTHB('中')=2` 说明该实例的字符串按 **GBK/GB18030 系 2 字节/汉字** 存储，而不是 UTF-8 的 3 字节/汉字 —— 与参考表“`UNICODE_FLAG=0` = UTF-8”的直觉不一致。

实测边界（`LENGTH_IN_CHAR=0`，按字节）：

| 列定义 | 写入 | 结果 |
|---|---|---|
| `VARCHAR(200)`（表 `pspapp.appName`） | 100 个 `中`（200 字节） | 成功，往返一致 |
| `VARCHAR(200)` | 101 个 `中`（202 字节） | 报 `列[APPNAME]长度超出定义` |
| `VARCHAR(6000)`（表 `pspuser.description`） | 3000 个 `字`（6000 字节） | 成功，往返一致 |
| `VARCHAR(6000)` | 3001 个 `字`（6002 字节） | 报 `列[DESCRIPTION]长度超出定义` |

## 复现条件

- DM DBMS 8.1.4.80（或同系版本），`LENGTH_IN_CHAR=0`，`CASE_SENSITIVE=1`
- 客户端以 UTF-8 发送中文字面量（JDBC `setString` 或 SQL 字面量）
- 需要估算含中文列的 `VARCHAR(n)` 宽度时

## 根因

- 工具包参考表把 `UNICODE_FLAG` 取值写作 `0=UTF-8 / 1=GB18030 / 2=EUC-KR`，但实例实际字符集不能只凭这一个参数判定；`V$DM_INI` 中该实例还存在 `GLOBAL_CHARSET=0`、`NVARCHAR_LENGTH_IN_CHAR=1` 等参数。
- `RAWTOHEX('中')=D6D0` 是 GBK 编码的 `中`（UTF-8 应为 `E4B8AD`），`LENGTHB('中')=2` 与之一致。
- 因此：**字符集判定必须做编码级实测**（`RAWTOHEX` / `LENGTHB`），不能只读 `UNICODE_FLAG` 数值。

## 修复 / 处置

1. **Stage 0 判定字符集**：至少执行
   ```sql
   SELECT SF_GET_UNICODE_FLAG() FROM DUAL;
   SELECT RAWTOHEX('中') FROM DUAL;   -- E4B8AD=UTF-8；D6D0=GBK/GB18030
   SELECT LENGTHB('中') FROM DUAL;    -- 3=UTF-8；2=GBK/GB18030
   ```
2. **列宽估算按实测字节数**：
   - 2 字节/汉字：`VARCHAR(n)` 约可存 `n/2` 个汉字；
   - 3 字节/汉字：`VARCHAR(n)` 约可存 `n/3` 个汉字；
   - 或改 `VARCHAR(n CHAR)`（需在目标版本实测支持）。
3. **验证方式**：对关键中文字段做边界插入（恰好占满、超 1 个字节）并断言超长报错，不要只做短文本往返。
4. **跨实例迁移前重测**：本结论是实例相关，换实例必须重新执行第 1 步。

## 来源

- 工程：某 Spring Boot 2.0.3 + MyBatis（XML）工程，2026-12-16 收尾复测
- 实例：DM DBMS 8.1.4.80，`CASE_SENSITIVE=1`，`LENGTH_IN_CHAR=0`，`COMPATIBLE_MODE=0`，PRIMARY
- 方法：JDBC 直连 `SYSDBA` + `RAWTOHEX`/`LENGTHB` 探测 + 真实表边界插入

## 易混淆

- `UNICODE_FLAG=0` 并不必然代表 UTF-8 的 3 字节/汉字；不要用“×3”或“×2”的固定系数套所有实例。
- `LENGTH_IN_CHAR=0` 只说明按“字节”计长，**每汉字占几个字节由实际字符集决定**（本实例为 2）。
- 本条目与 `dm8-016`/`dm8-020` 无关：那条讲空串与 NULL，本条讲字符集与字节宽度。
