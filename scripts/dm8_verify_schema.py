#!/usr/bin/env python3
"""实体字段 ↔ DDL 逐列对齐校验。

为什么需要这个脚本
------------------
DM8 里最常见、也最贵的返工是「建库脚本能跑完，应用一查就报
`[-2111] 无效的列名[X]`」。根因几乎都是同一件事：**实体声明的列名和
DDL 建出来的列名不是同一个东西**，而两边各自都"没写错"：

    DDL:    status INT              → 裸名，达梦折叠为 STATUS
    实体:   @Column(name = "status") → MyBatis-Plus 发射裸名 status → STATUS   ✅

    DDL:    "status" INT            → 带引号，存成小写 status
    实体:   @Column(name = "status") → 发射裸名 status → STATUS               ❌

人眼比对 20 张表 × 每表十几列，几乎必然漏。这个脚本做机械比对。

输出四类问题
------------
1. **实体有、DDL 无** —— 必炸（`-2111`），🔴
2. **DDL 有、实体无** —— 通常无害（多余列），🟡 供确认
3. **同表内仅大小写不同的列** —— 高危：DM8 折叠后撞名 / 引号策略分叉，🔴
4. **列名为驼峰** —— DDL 是裸名则折叠成 WORKERID，实体写 workerId 折叠后
   也是 WORKERID（一致）；但一旦 DDL 该列加了引号就分叉，🟡 提示

用法
----
    python -I dm8_verify_schema.py --ddl Install/db/init_dm.sql \
                                   --src Order --src Core
    python -I dm8_verify_schema.py --ddl Install/db/init_dm.sql --src . \
                                   -o project-docs/facts

    # 只看有问题的表
    python -I dm8_verify_schema.py ... --only-problems

设计约束
--------
- 纯标准库；只读源码与 DDL，不修改任何文件，不连库
- 列名比对**大小写不敏感**（因为 DM8 裸名折叠为大写，这是正确语义）
- 引号包裹的列名单独标记，因为它是引号策略分叉的唯一来源
"""

import argparse
import json
import re
import sys
from collections import OrderedDict
from pathlib import Path

# ---------------------------------------------------------------------------
# DDL 解析
# ---------------------------------------------------------------------------

NAME = r'("[^"]+"|[A-Za-z_][\w$#]*)'
CREATE_TABLE = re.compile(r'(?is)CREATE\s+TABLE\s+' + NAME + r'\s*\(')


def _strip_comments(sql):
    out, i, n = [], 0, len(sql)
    while i < n:
        c = sql[i]
        if c == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(sql[i:j]); i = j
        elif c == '-' and i + 1 < n and sql[i + 1] == '-':
            j = sql.find('\n', i); j = n if j < 0 else j
            out.append(' ' * (j - i)); i = j
        elif c == '/' and i + 1 < n and sql[i + 1] == '*':
            j = sql.find('*/', i + 2); j = n if j < 0 else j + 2
            out.append(''.join(ch if ch == '\n' else ' ' for ch in sql[i:j])); i = j
        else:
            out.append(c); i += 1
    return ''.join(out)


def _split_top_level(body):
    """按顶层逗号切列定义（跳过括号内与字符串内的逗号）。"""
    parts, buf, depth, i, n = [], [], 0, 0, len(body)
    while i < n:
        c = body[i]
        if c == "'":
            j = i + 1
            while j < n:
                if body[j] == "'":
                    if j + 1 < n and body[j + 1] == "'":
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            buf.append(body[i:j]); i = j
            continue
        if c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
        if c == ',' and depth == 0:
            parts.append(''.join(buf)); buf = []
        else:
            buf.append(c)
        i += 1
    if ''.join(buf).strip():
        parts.append(''.join(buf))
    return parts


CONSTRAINT_HEADS = ('PRIMARY', 'UNIQUE', 'KEY', 'INDEX', 'CONSTRAINT',
                    'FOREIGN', 'CHECK', 'FULLTEXT', 'SPATIAL')


def parse_ddl(path):
    """返回 OrderedDict{表名: {'columns': [...], 'quoted': set, 'line': n}}"""
    raw = Path(path).read_text(encoding='utf-8', errors='replace')
    sql = _strip_comments(raw)
    tables = OrderedDict()

    for m in CREATE_TABLE.finditer(sql):
        tbl = m.group(1)
        tbl_name = tbl.strip('"')
        line = sql.count('\n', 0, m.start()) + 1
        # 找到匹配的右括号
        i = m.end()
        depth, n = 1, len(sql)
        while i < n and depth:
            if sql[i] == '(':
                depth += 1
            elif sql[i] == ')':
                depth -= 1
            i += 1
        body = sql[m.end():i - 1]

        cols, quoted = [], set()
        for part in _split_top_level(body):
            seg = part.strip()
            if not seg:
                continue
            head = seg.split(None, 1)[0].upper().rstrip('(')
            if head in CONSTRAINT_HEADS:
                continue
            cm = re.match(r'^' + NAME, seg)
            if not cm:
                continue
            raw_col = cm.group(1)
            col = raw_col.strip('"')
            cols.append(col)
            if raw_col.startswith('"'):
                quoted.add(col)

        tables[tbl_name.lower()] = {
            'name': tbl_name,
            'quoted_table': tbl.startswith('"'),
            'columns': cols,
            'quoted': sorted(quoted),
            'line': line,
        }
    return tables


# ---------------------------------------------------------------------------
# Java 实体解析
# ---------------------------------------------------------------------------
# 只依赖注解字面量，不做完整 Java 语法分析（够用且不会误报）

TABLE_NAME = re.compile(r'@TableName\s*\(\s*(?:value\s*=\s*)?"((?:[^"\\]|\\.)*)"')
TABLE_JPA = re.compile(r'@Table\s*\(\s*name\s*=\s*"((?:[^"\\]|\\.)*)"')
CLASS_DECL = re.compile(
    r'(?m)^\s*(?:public\s+)?(?:abstract\s+)?class\s+(\w+)(?:\s+extends\s+([\w.]+))?')

# 字段上方的注解区：从前一个成员结束到 `private` 之前
FIELD_BLOCK = re.compile(
    r'((?:@[\w.]+(?:\s*\([^)]*\))?\s*)+)\s*'
    r'(?:private|protected|public)\s+(?!class\b)[\w<>\[\],.\s?]+\s+(\w+)\s*[;=]',
    re.S)

COLUMN_NAME = re.compile(
    r'@(?:Column|TableField)\s*\(\s*(?:name\s*=\s*|value\s*=\s*)?"((?:[^"\\]|\\.)*)"')
COLUMN_BARE = re.compile(r'@TableField\s*\(\s*"((?:[^"\\]|\\.)*)"')
COLUMN_JPA_DEFAULT = re.compile(r'@Column\s*\(\s*\)')
# 主键列常写成 @TableId(type = IdType.AUTO) 或裸 @Id —— 两者都**不带列名**，
# 列名由字段名推导。只认 @Column/@TableField 会把 BaseDO.id 整个漏掉，
# 于是每张表都多报一条"DDL 多余列：id"（20 条噪声）。
COLUMN_ID = re.compile(r'@TableId\s*\(\s*(?:value\s*=\s*)?"((?:[^"\\]|\\.)*)"')
ID_MARK = re.compile(r'@(?:TableId|Id)\b')
# @Version 也是持久化列（乐观锁），列名由字段名推导
VERSION_MARK = re.compile(r'@Version\b')

CAMEL = re.compile(r'[a-z][A-Z]')


def unescape_java(s):
    """把 Java 字符串字面量里的 \\" 还原成 "，即 @TableName("\\"user\\"") → "user"。"""
    return s.replace('\\"', '"').replace("\\\\", "\\")


def normalize_table(name):
    """表名归一：去掉 Java 转义、去掉引号，返回 (逻辑名, 是否带引号)。"""
    raw = unescape_java(name)
    if raw.startswith('"') and raw.endswith('"') and len(raw) >= 2:
        return raw[1:-1], True
    return raw, False


def camel_to_snake(name):
    s = re.sub(r'([a-z0-9])([A-Z])', r'\1_\2', name)
    return s.lower()


def parse_entities(src_dirs):
    """返回 [{'file','class','table','columns':[(col, how, quoted)],'line'}]"""
    out = []
    files = []
    decls = {}          # 类名 → (继承的父类简单名, 字段列表)

    for d in src_dirs:
        p = Path(d)
        if p.is_file() and p.suffix == '.java':
            files.append(p)
        elif p.is_dir():
            files.extend(x for x in p.rglob('*.java')
                         if '/test/' not in str(x).replace('\\', '/'))
    for f in sorted(set(files)):
        try:
            text = f.read_text(encoding='utf-8', errors='replace')
        except OSError:
            continue
        cls_m = CLASS_DECL.search(text)
        cls_name = cls_m.group(1) if cls_m else f.stem
        parent = (cls_m.group(2).split('.')[-1] if cls_m and cls_m.group(2) else None)

        cols = _fields_of(text)
        decls[cls_name] = (parent, cols)

        tm = TABLE_NAME.search(text) or TABLE_JPA.search(text)
        if not tm:
            continue                      # 不是实体，但已登记，供父类字段展开
        table, table_quoted = normalize_table(tm.group(1))
        out.append({
            'file': str(f),
            'class': cls_name,
            'parent': parent,
            'table': table,
            'table_quoted': table_quoted,
            'columns': cols,
        })

    # 展开继承链的字段（BaseDO 是 @MappedSuperclass，字段落在每张表上）。
    # 不做这一步，每张表都会把 id/cr_time/cr_user/status/export_from_other
    # 误报成"DDL 多余列"，噪声把真问题埋掉。
    for e in out:
        inherited, seen = [], {e['class']}
        p = e.get('parent')
        while p and p not in seen and p in decls:
            seen.add(p)
            inherited.extend(decls[p][1])
            p = decls[p][0]
        if inherited:
            have = {c[0].lower() for c in e['columns']}
            e['columns'] = e['columns'] + [c for c in inherited
                                           if c[0].lower() not in have]
            e['inherited'] = sorted({c[0] for c in inherited})
        elif p and p not in decls:
            # 父类没被 --src 扫到（如 Core 模块没传进来）。这时继承字段
            # 全部缺失，每张表都会平白多报几条"DDL 多余列"。
            # 宁可显式警告，也不要让这种噪声冒充真问题。
            e['unresolved_parent'] = p
    return out


def _fields_of(text):
    """抽一个类自身声明的持久化列。"""
    cols = []
    for fm in FIELD_BLOCK.finditer(text):
        anns, field = fm.group(1), fm.group(2)
        cm = COLUMN_NAME.search(anns) or COLUMN_BARE.search(anns) or COLUMN_ID.search(anns)
        if cm:
            col, col_quoted = normalize_table(cm.group(1))
            cols.append((col, 'explicit', col_quoted))
        elif COLUMN_JPA_DEFAULT.search(anns):
            cols.append((camel_to_snake(field), 'jpa-default', False))
        elif ID_MARK.search(anns):
            cols.append((camel_to_snake(field), 'id-default', False))
        elif VERSION_MARK.search(anns):
            cols.append((camel_to_snake(field), 'version-default', False))
        elif '@TableField' in anns or '@Column' in anns:
            if 'exist' in anns and 'false' in anns:
                continue
            cols.append((camel_to_snake(field), 'implicit', False))
        # 没有任何列注解的字段不参与比对（可能是非持久化字段，
        # 误报代价高于漏报）
    return cols


# ---------------------------------------------------------------------------
# 比对
# ---------------------------------------------------------------------------

def compare(ddl_tables, entities):
    results = []
    out_of_scope = []

    # 同一表可能被多个实体声明（如多个模块各自的 DO），按表聚合并集
    by_table = OrderedDict()
    for e in entities:
        by_table.setdefault(e['table'].lower(), []).append(e)

    for tl, ents in by_table.items():
        ddl = ddl_tables.get(tl)
        ent_cols = OrderedDict()
        quoted_ents = []
        for e in ents:
            if e.get('table_quoted'):
                quoted_ents.append(e['class'])
            for col, how, cq in e['columns']:
                ent_cols.setdefault(col.lower(), (col, how, e['class']))
                if cq:
                    key = col.lower()
                    prev = ent_cols[key]
                    if not prev[1].endswith('+quoted'):
                        ent_cols[key] = (prev[0], prev[1] + '+quoted', prev[2])

        if ddl is None:
            # 整张表不在本 DDL 内：这类多半是另一个库/遗留库的表，
            # 与"列漂移"是两种问题，必须分开报，否则一个外部表能刷出几十条红。
            out_of_scope.append({
                'table': ents[0]['table'],
                'entities': [e['class'] for e in ents],
                'ent_cols': len(ent_cols),
                'sample_cols': sorted(ent_cols.keys())[:8],
            })
            continue

        ddl_cols = {c.lower(): c for c in ddl['columns']}
        missing = sorted(k for k in ent_cols if k not in ddl_cols)
        only_ddl = sorted(k for k in ddl_cols if k not in ent_cols)

        # 仅大小写不同的列（DDL 内部）
        seen = {}
        case_conf = []
        for c in ddl['columns']:
            if c.lower() in seen and seen[c.lower()] != c:
                case_conf.append((seen[c.lower()], c))
            seen.setdefault(c.lower(), c)

        camel = sorted(v[0] for v in ent_cols.values() if CAMEL.search(v[0]))
        ent_quoted_cols = sorted(v[0] for v in ent_cols.values()
                                 if v[1].endswith('+quoted'))

        results.append({
            'table': ddl['name'],
            'status': 'ok' if not missing and not case_conf else 'drift',
            'line': ddl['line'],
            'entities': [e['class'] for e in ents],
            'ent_cols': len(ent_cols),
            'ddl_cols': len(ddl['columns']),
            'missing_in_ddl': missing,
            'only_in_ddl': only_ddl,
            'case_conflicts': case_conf,
            'camel_cols': camel,
            'quoted_in_ddl': ddl['quoted'],
            'ent_quoted_cols': ent_quoted_cols,
            'ent_quoted_table': quoted_ents,
            'ddl_quoted_table': ddl.get('quoted_table', False),
            'unresolved': sorted({e['unresolved_parent'] for e in ents
                                  if e.get('unresolved_parent')}),
        })

    # DDL 里有、但没有任何实体的表
    orphan = [t for t in ddl_tables if t not in by_table]
    return results, orphan, out_of_scope


def score(results):
    """🔴 = 一定会炸的（-2111 / 引号策略分叉）；🟡 = 需人工确认的。"""
    red = sum(len(r['missing_in_ddl']) for r in results)
    red += sum(len(r['case_conflicts']) for r in results)
    yellow = sum(len(r['only_in_ddl']) for r in results)
    yellow += sum(len(r['camel_cols']) for r in results)
    yellow += sum(len(r['quoted_in_ddl']) for r in results)
    # 实体列带引号但 DDL 同名列不带（或反过来）——引号策略分叉，必炸
    for r in results:
        for c in r['ent_quoted_cols']:
            if c not in r['quoted_in_ddl']:
                red += 1
    return red, yellow


def render_md(results, orphan, out_of_scope, ddl_path, red, yellow):
    L = ['# 实体 ↔ DDL 列对齐报告', '',
         f'- DDL：`{ddl_path}`',
         f'- 在本 DDL 内找到的实体表：**{len(results)}** 个',
         f'- 🔴 必炸问题：**{red}** 处（实体声明了 DDL 里没有的列 / 同表仅大小写不同 / 引号策略分叉）',
         f'- 🟡 待确认：**{yellow}** 处（DDL 多余列 / 驼峰列 / DDL 带引号列）',
         f'- ⚪ 不在本 DDL 内的实体表：**{len(out_of_scope)}** 个（另一个库或未纳管，见第三节）', '']

    bad = [r for r in results if r['status'] != 'ok']
    unresolved = sorted({p for r in results for p in r.get('unresolved', [])})
    if unresolved:
        L.append('> ⚠️ **父类未解析：`' + '`, `'.join(unresolved) + '`**')
        L.append('> 这些父类不在 `--src` 扫描范围内，它们的继承字段没被算进实体。')
        L.append('> 因此下面的「DDL 多余列」里可能有大量假阳性。')
        L.append('> 修法：把父类所在模块也加进 `--src`，例如 `--src Core/src/main/java`。')
        L.append('')
    if bad:
        L.append('## 一、有漂移的表')
        L.append('')
        L.append('| 表 | 实体 | 实体列 | DDL 列 | 实体有 DDL 无 |')
        L.append('|---|---|---|---|---|')
        for r in bad:
            L.append(f"| `{r['table']}` | {', '.join(r.get('entities', []))} "
                     f"| {r.get('ent_cols', '-')} | {r.get('ddl_cols', '-')} "
                     f"| {', '.join(r['missing_in_ddl']) or '—'} |")
        L.append('')

    for r in bad:
        L.append(f"### `{r['table']}`")
        L.append('')
        if r['missing_in_ddl']:
            L.append(f"🔴 **实体有、DDL 无（{len(r['missing_in_ddl'])}）**："
                     f"`{'`, `'.join(r['missing_in_ddl'])}`")
            L.append('')
            L.append('> 处置：先确认实体与 DDL 谁是准。历史缺陷就单独修（不与迁移混提交）；')
            L.append('> DDL 漏列则补列。**不要**靠 `@TableField(exist = false)` 掩盖。')
            L.append('')
        if r['case_conflicts']:
            L.append(f"🔴 **同表仅大小写不同的列**：{r['case_conflicts']}")
            L.append('')
            L.append('> DM8 裸名折叠为大写后可能撞名；带引号的列存成小写，与裸名 SQL 分叉。')
            L.append('')
        if r['quoted_in_ddl']:
            L.append(f"🟡 **DDL 中带引号的列**：`{'`, `'.join(r['quoted_in_ddl'])}`")
            L.append('')
            L.append('> 带引号 → 按字面大小写存储。仅在实测报错（保留字）时才允许，')
            L.append('> 且实体侧必须同名同大小写。')
            L.append('')
        if r['camel_cols']:
            L.append(f"🟡 **实体列名为驼峰**：`{'`, `'.join(r['camel_cols'])}`")
            L.append('')
            L.append('> 裸名引用时 DM8 折叠为大写，与 DDL 一致即可用；但一旦该列在 DDL')
            L.append('> 里带引号就会分叉。建议统一 snake_case。')
            L.append('')
        if r['ent_quoted_cols']:
            L.append(f"🔴 **实体列带引号**：`{'`, `'.join(r['ent_quoted_cols'])}`")
            L.append('')
            L.append('> 实体把列名写成 `\\"col\\"` 会按字面大小写匹配；DDL 若是裸名（折叠为大写）')
            L.append('> 就分叉 → `-2111`。仅在实测报错（保留字）时才加引号，且两边同一写法。')
            L.append('')
        if r['only_in_ddl']:
            L.append(f"🟡 **DDL 有、实体无（{len(r['only_in_ddl'])}）**："
                     f"`{'`, `'.join(r['only_in_ddl'])}`")
            L.append('')
            L.append('> 通常无害（多余列）。若是实体漏字段导致功能缺失，需单独确认。')
            L.append('')

    # 对齐通过、但仍带 🟡 待确认项的表。这些不列出来会让 97 处告警
    # 只出现在汇总数字里、无从追踪，等于报告说了"有 97 处"却不告诉你哪 97 处。
    yellow_ok = [r for r in results
                 if r['status'] == 'ok'
                 and (r['only_in_ddl'] or r['camel_cols'] or r['quoted_in_ddl'])]
    if yellow_ok:
        L.append('## 一（续）、对齐通过但有待确认项的表')
        L.append('')
        L.append('| 表 | DDL 多余列 | 驼峰列 | DDL 带引号列 |')
        L.append('|---|---|---|---|')
        for r in yellow_ok:
            L.append(f"| `{r['table']}` | {len(r['only_in_ddl'])} "
                     f"| {len(r['camel_cols'])} | {len(r['quoted_in_ddl'])} |")
        L.append('')
        for r in yellow_ok:
            bits = []
            if r['only_in_ddl']:
                bits.append('DDL 多余列：`' + '`, `'.join(r['only_in_ddl']) + '`')
            if r['camel_cols']:
                bits.append('驼峰列：`' + '`, `'.join(r['camel_cols']) + '`')
            if r['quoted_in_ddl']:
                bits.append('DDL 带引号列：`' + '`, `'.join(r['quoted_in_ddl']) + '`')
            L.append(f"- **`{r['table']}`** — " + '；'.join(bits))
        L.append('')
        L.append('> **「DDL 多余列」不是错误，默认无害**（多一列不影响读写）。')
        L.append('> 要判它是不是**死列**，用这条命令确认没有任何代码引用：')
        L.append('>')
        L.append('> ```bash')
        cols = sorted({c for r in yellow_ok for c in r['only_in_ddl']})
        L.append('> rg -n \'(?i)\\b(' + '|'.join(cols) + ')\\b\' --glob \'*.java\' --glob \'*.xml\'')
        L.append('> ```')
        L.append('>')
        L.append('> 命中 0 处 = 死列（可留可删）；有命中 = 有功能在读，**保留**。')
        L.append('> 反过来「实体有、DDL 没有」才是 🔴，那种会在运行期报 `[-2111] 无效的列名`。')
        L.append('')

    if out_of_scope:
        L.append('## 二、不在本 DDL 内的实体表')
        L.append('')
        L.append('这些实体指向的表在本 DDL 里根本不存在。**它们不是"列漂移"，是另一类问题**：')
        L.append('要么属于另一个库/另一个部署包，要么是本库漏建。**先查清归属再动**，')
        L.append('不要一看到"表不存在"就去补 DDL——补错了会造出一张没人用的表。')
        L.append('')
        L.append('| 表 | 实体 | 实体列数 | 列名样本 |')
        L.append('|---|---|---|---|')
        for o in out_of_scope:
            sample = ', '.join(o['sample_cols']) + ('…' if o['ent_cols'] > len(o['sample_cols']) else '')
            L.append(f"| `{o['table']}` | {', '.join(o['entities'])} | {o['ent_cols']} | {sample} |")
        L.append('')

    if orphan:
        L.append('## 三、DDL 中有、没有实体对应的表')
        L.append('')
        L.append(f'{len(orphan)} 张：`{"`, `".join(orphan)}`')
        L.append('')
        L.append('> 多为中间表 / 视图支撑表 / 历史遗留表，确认无人使用即可。')
        L.append('')

    ok = [r for r in results if r['status'] == 'ok']
    if ok:
        L.append('## 四、对齐通过的表')
        L.append('')
        L.append('| 表 | 实体 | 列数 |')
        L.append('|---|---|---|')
        for r in ok:
            L.append(f"| `{r['table']}` | {', '.join(r.get('entities', []))} | {r.get('ddl_cols', '-')} |")
        L.append('')

    return '\n'.join(L)


def _utf8_streams():
    """终端保留原编码（GBK 控制台下强写 UTF-8 会乱码），
    重定向/管道时输出 UTF-8（否则下游按 UTF-8 解析 JSON 会失败）。"""
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors='replace')
            else:
                stream.reconfigure(encoding='utf-8', errors='replace')
        except Exception:
            pass


def main():
    # 必须在 parse_args() 之前，否则 --help 打印中文时就会崩
    _utf8_streams()

    ap = argparse.ArgumentParser(
        description='实体字段 ↔ DDL 逐列对齐校验（只读，不连库）')
    ap.add_argument('--ddl', required=True, help='建表脚本路径')
    ap.add_argument('--src', '--entity', action='append', default=[],
                    dest='src', metavar='PATH',
                    help='实体源码目录或 .java 文件，可重复（--entity 同义）')
    ap.add_argument('-o', '--out', default=None, help='输出目录')
    ap.add_argument('--only-problems', action='store_true',
                    help='只列出有问题的表（不打印对齐通过的）')
    ap.add_argument('--fail-on-red', action='store_true',
                    help='存在 🔴 问题时以退出码 1 结束（CI 门禁）')
    args = ap.parse_args()

    if not args.src:
        print('至少给一个 --src', file=sys.stderr)
        return 2

    ddl_tables = parse_ddl(args.ddl)
    if not ddl_tables:
        print(f'DDL 中没解析出 CREATE TABLE：{args.ddl}', file=sys.stderr)
        return 2
    entities = parse_entities(args.src)
    if not entities:
        print(f'源码中没解析出实体（需要 @TableName 或 @Table）：{args.src}',
              file=sys.stderr)
        return 2

    results, orphan, out_of_scope = compare(ddl_tables, entities)
    red, yellow = score(results)
    md = render_md(results, orphan, out_of_scope, args.ddl, red, yellow)

    payload = {
        'ddl': args.ddl,
        'ddl_tables': len(ddl_tables),
        'entity_tables_in_ddl': len(results),
        'red': red,
        'yellow': yellow,
        'tables': results,
        'ddl_only_tables': orphan,
        'out_of_scope_tables': out_of_scope,
    }

    if args.only_problems:
        md = '\n'.join(
            ln for ln in md.splitlines()
            if not ln.startswith('## 四、'))

    if args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'dm8-schema-drift.json').write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        (out / 'dm8-schema-drift.md').write_text(md, encoding='utf-8')
        print(f'DDL 表 {len(ddl_tables)} / 命中的实体表 {len(results)} / '
              f'不在本 DDL 内 {len(out_of_scope)} / 🔴 {red} / 🟡 {yellow} -> {out}')
    else:
        print(md)

    if args.fail_on_red and red:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
