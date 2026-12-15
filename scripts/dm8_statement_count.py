#!/usr/bin/env python3
"""DDL 脚本语句计数与对象计数（给「到底几个索引」类争议定案）。

为什么需要这个脚本
------------------
DM8 迁移验收里最常吵的一个数字是「索引到底几个」。
真实工程里同时存在三个都"对"的数：

    76  CREATE INDEX 的条数（不含唯一索引）
    78  索引对象数（76 普通 + 2 唯一）
    89  脚本语句数（78 建索引 + 10 统计信息 + 1 结束 SELECT）

三者被混用过，导致"同一份脚本报出三个数"。这个脚本的作用是把三个数
一次算清并分别命名，任何人跑一遍就能定案（对应风险 R-125）。

口径定义
--------
语句数  —— 以分号结束的顶层语句条数（PL/SQL 块按 `/` 结束算一条）
对象数  —— 真正被 CREATE 出来的数据库对象数（表 / 视图 / 索引）
两者不等是正常的，报告里必须分开写。

用法
----
    python -I dm8_statement_count.py Install/db/init_dm.sql Install/db/dameng_indexes.sql
    python -I dm8_statement_count.py Install/db/*.sql -o project-docs/facts
    python -I dm8_statement_count.py x.sql --json-only

设计约束
--------
- 纯标准库，只读输入文件，不修改任何工程文件
- 不连接数据库，不读取凭据
- 注释（-- 行注释、/* */ 块注释）不计入语句，但保留行号对应
- 字面量与引号标识符内的分号不会被误切

已知限制
--------
- PL/SQL 匿名块按"独占一行的 `/`"识别结束。若脚本用其它方式分隔块，
  该块会被拆成多条，报告里会以 OTHER 类型显形，不会静默算错。
- 不支持 DM 的 `DISABLE/ENABLE` 之外的方言语法扩展。
"""

import argparse
import json
import re
import sys
from collections import Counter, OrderedDict
from pathlib import Path

# ---------------------------------------------------------------------------
# 词法：去注释 / 切语句
# ---------------------------------------------------------------------------

def strip_comments(sql):
    """把注释替换为等长空白（保留换行），使行号与原文一一对应。

    字符串字面量 'a--b' 和引号标识符 "a;b" 内的内容原样保留。
    """
    out = []
    i, n = 0, len(sql)
    while i < n:
        c = sql[i]
        if c == "'":
            j = i + 1
            while j < n:
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":   # '' 转义
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            out.append(sql[i:j])
            i = j
        elif c == '"':
            j = sql.find('"', i + 1)
            j = n if j < 0 else j + 1
            out.append(sql[i:j])
            i = j
        elif c == '-' and i + 1 < n and sql[i + 1] == '-':
            j = sql.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
        elif c == '/' and i + 1 < n and sql[i + 1] == '*':
            j = sql.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(''.join(ch if ch == '\n' else ' ' for ch in sql[i:j]))
            i = j
        else:
            out.append(c)
            i += 1
    return ''.join(out)


def _skip_string(sql, i):
    n = len(sql)
    j = i + 1
    while j < n:
        if sql[j] == "'":
            if j + 1 < n and sql[j + 1] == "'":
                j += 2
                continue
            return j + 1
        j += 1
    return n


def _skip_qident(sql, i):
    j = sql.find('"', i + 1)
    return len(sql) if j < 0 else j + 1


_LOOSE_SLASH = re.compile(r'(?m)^[ \t]*/[ \t]*$')
_PLSQL_HEAD = re.compile(r'(?i)^(BEGIN|DECLARE)\b')


def split_statements(sql):
    """切成 [(起始偏移, 语句文本)]，偏移用于算行号。"""
    items = []
    i, n = 0, len(sql)
    while i < n:
        m = re.compile(r'\s*').match(sql, i)
        k = m.end()
        if k >= n:
            break
        # PL/SQL 块：以独占一行的 / 结束，整块算一条
        if _PLSQL_HEAD.match(sql[k:k + 16]):
            sl = _LOOSE_SLASH.search(sql, k)
            if sl:
                text = sql[k:sl.start()].strip()
                if text:
                    items.append((k, text, 'plsql'))
                i = sl.end()
                continue
        j = k
        while j < n:
            c = sql[j]
            if c == "'":
                j = _skip_string(sql, j)
            elif c == '"':
                j = _skip_qident(sql, j)
            elif c == ';':
                break
            else:
                j += 1
        text = sql[k:j].strip()
        if text:
            items.append((k, text, 'plain'))
        i = j + 1
    return items


# ---------------------------------------------------------------------------
# 分类：语句 → 类型 + 对象名
# ---------------------------------------------------------------------------
# 标识符 token：带引号标识符 或 裸名。必须停在这一层，
# 否则 `ON work_order(status)` 会把表名吞成 `work_order(status)`。
NAME = r'("[^"]+"|[A-Za-z_][\w$#]*)'

# 顺序重要：CREATE UNIQUE INDEX 必须排在 CREATE INDEX 之前
PATTERNS = [
    ('DROP TABLE',      re.compile(r'(?is)^DROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?' + NAME)),
    ('DROP VIEW',       re.compile(r'(?is)^DROP\s+VIEW\s+(?:IF\s+EXISTS\s+)?' + NAME)),
    ('DROP INDEX',      re.compile(r'(?is)^DROP\s+INDEX\s+(?:IF\s+EXISTS\s+)?' + NAME)),
    ('CREATE UNIQUE INDEX', re.compile(r'(?is)^CREATE\s+UNIQUE\s+INDEX\s+' + NAME
                                       + r'\s+ON\s+' + NAME)),
    ('CREATE INDEX',    re.compile(r'(?is)^CREATE\s+INDEX\s+' + NAME + r'\s+ON\s+' + NAME)),
    ('CREATE OR REPLACE VIEW', re.compile(r'(?is)^CREATE\s+OR\s+REPLACE\s+VIEW\s+' + NAME)),
    ('CREATE VIEW',     re.compile(r'(?is)^CREATE\s+VIEW\s+' + NAME)),
    ('CREATE TABLE',    re.compile(r'(?is)^CREATE\s+TABLE\s+' + NAME)),
    ('CREATE SEQUENCE', re.compile(r'(?is)^CREATE\s+SEQUENCE\s+' + NAME)),
    ('ALTER TABLE',     re.compile(r'(?is)^ALTER\s+TABLE\s+' + NAME)),
    ('CREATE USER',     re.compile(r'(?is)^CREATE\s+USER\s+' + NAME)),
    ('CREATE SCHEMA',   re.compile(r'(?is)^CREATE\s+SCHEMA\s+' + NAME)),
    ('COMMENT ON',      re.compile(r'(?is)^COMMENT\s+ON\s+\w+\s+' + NAME)),
    ('SET IDENTITY_INSERT', re.compile(r'(?is)^SET\s+IDENTITY_INSERT\s+' + NAME)),
    ('INSERT',          re.compile(r'(?is)^INSERT\s+INTO\s+' + NAME)),
    ('UPDATE',          re.compile(r'(?is)^UPDATE\s+' + NAME)),
    ('DELETE',          re.compile(r'(?is)^DELETE\s+FROM\s+' + NAME)),
    ('CALL',            re.compile(r'(?is)^CALL\s+([\w.$]+)')),
    ('EXEC',            re.compile(r'(?is)^EXEC(?:UTE)?\s+([\w.$]+)')),
    ('SELECT',          re.compile(r'(?is)^SELECT\b')),
    ('GRANT',           re.compile(r'(?is)^GRANT\b')),
    ('COMMIT',          re.compile(r'(?is)^COMMIT\b')),
]

# 真正产生对象、可拿去和 ALL_* 视图对账的类型
OBJECT_KINDS = {
    'CREATE TABLE': 'TABLE',
    'CREATE VIEW': 'VIEW',
    'CREATE OR REPLACE VIEW': 'VIEW',
    'CREATE INDEX': 'INDEX',
    'CREATE UNIQUE INDEX': 'INDEX',
    'CREATE SEQUENCE': 'SEQUENCE',
}


def unquote(name):
    if name.startswith('"') and name.endswith('"') and len(name) >= 2:
        return name[1:-1]
    return name


def classify(text):
    for kind, pat in PATTERNS:
        m = pat.match(text)
        if m:
            groups = tuple(unquote(g) for g in m.groups() if g)
            return kind, groups
    if _PLSQL_HEAD.match(text):
        return 'PLSQL BLOCK', ()
    return 'OTHER', ()


# ---------------------------------------------------------------------------
# 主分析
# ---------------------------------------------------------------------------

def analyse(path):
    raw = Path(path).read_text(encoding='utf-8', errors='replace')
    clean = strip_comments(raw)
    items = split_statements(clean)

    stmts = []
    for offset, text, form in items:
        line = clean.count('\n', 0, offset) + 1
        kind, groups = classify(text)
        stmts.append({
            'line': line,
            'kind': kind,
            'grp': list(groups),
            'form': form,
            'head': re.sub(r'\s+', ' ', text)[:70],
        })

    kind_count = Counter(s['kind'] for s in stmts)
    obj_count = Counter(OBJECT_KINDS[s['kind']] for s in stmts if s['kind'] in OBJECT_KINDS)

    # 索引分布（按表）
    index_by_table = OrderedDict()
    index_names = []
    for s in stmts:
        if s['kind'] in ('CREATE INDEX', 'CREATE UNIQUE INDEX'):
            idx_name, table = s['grp'][0], s['grp'][1]
            index_names.append(idx_name)
            index_by_table.setdefault(table.lower(), []).append(idx_name)

    # 表与视图对象名
    tables = [s['grp'][0] for s in stmts if s['kind'] == 'CREATE TABLE']
    views = [s['grp'][0] for s in stmts
             if s['kind'] in ('CREATE VIEW', 'CREATE OR REPLACE VIEW')]

    # 告警
    warns = []
    if re.search(r'(?i)CREATE\s+(TABLE|INDEX|VIEW)\s+IF\s+NOT\s+EXISTS', clean):
        warns.append('出现 `CREATE ... IF NOT EXISTS`：DM8 不支持（见 fix-issue/dm8-019）')
    dup_idx = [n for n, c in Counter(index_names).items() if c > 1]
    if dup_idx:
        warns.append(f'索引名重复 {len(dup_idx)} 个：{", ".join(sorted(dup_idx)[:5])}'
                     '（同模式内会撞 [-2124]）')
    dup_tbl = [n for n, c in Counter(tables).items() if c > 1]
    if dup_tbl:
        warns.append(f'表名重复 {len(dup_tbl)} 个：{", ".join(sorted(dup_tbl)[:5])}')
    if any(s['form'] == 'plsql' for s in stmts):
        warns.append('含 PL/SQL 匿名块：按独占行的 `/` 计为一条，请人工复核块数')
    if kind_count.get('OTHER'):
        others = [s for s in stmts if s['kind'] == 'OTHER']
        warns.append(f'{len(others)} 条未识别语句（首条在第 {others[0]["line"]} 行）')
    for kw in ('LIMIT', 'IFNULL', 'DATE_FORMAT', 'GROUP_CONCAT', 'ON DUPLICATE KEY'):
        if re.search(r'(?i)\b' + kw.replace(' ', r'\s+') + r'\b', clean):
            warns.append(f'DDL/脚本中出现 MySQL 专有写法 `{kw}`，需人工确认')

    created_no_drop = []
    dropped = {s['grp'][0].lower() for s in stmts if s['kind'] == 'DROP TABLE'}
    for t in tables:
        if t.lower() not in dropped:
            created_no_drop.append(t)
    if created_no_drop:
        warns.append(f'{len(created_no_drop)} 张表建表前没有 `DROP TABLE IF EXISTS`'
                     f'（重跑会撞 -2124）：{", ".join(created_no_drop[:5])}')

    return {
        'file': str(path),
        'bytes': len(raw.encode('utf-8', 'replace')),
        'statement_count': len(stmts),
        'object_count': sum(obj_count.values()),
        'objects': dict(obj_count),
        'kinds': dict(kind_count),
        'tables': tables,
        'views': views,
        'index_count': len(index_names),
        'index_unique_names': len(set(index_names)),
        'index_tables': {t: len(v) for t, v in index_by_table.items()},
        'statements': stmts,
        'warnings': warns,
    }


def render_md(reports):
    L = ['# DDL 语句计数报告', '',
         '> 口径：**语句数** = 以分号结束的顶层语句；**对象数** = CREATE 出来的库对象。',
         '> 两者不等是正常的，报告必须分开写（R-125）。', '']

    L.append('## 一、总览')
    L.append('')
    L.append('| 文件 | 语句数 | 对象数 | 表 | 视图 | 索引对象 | 索引覆盖表数 |')
    L.append('|---|---|---|---|---|---|---|')
    for r in reports:
        L.append(f"| `{Path(r['file']).name}` | {r['statement_count']} | {r['object_count']} "
                 f"| {len(r['tables'])} | {len(r['views'])} | {r['index_count']} "
                 f"| {len(r['index_tables'])} |")
    L.append('')

    for n, r in enumerate(reports, start=2):
        L.append(f"## {n}、`{Path(r['file']).name}` 明细")
        L.append('')
        if r['kinds']:
            L.append('| 语句类型 | 条数 |')
            L.append('|---|---|')
            for k, v in sorted(r['kinds'].items(), key=lambda x: (-x[1], x[0])):
                L.append(f'| {k} | {v} |')
            L.append(f"| **合计** | **{r['statement_count']}** |")
            L.append('')

        if r['index_count']:
            L.append(f"**索引对象 {r['index_count']} 个，唯一名 {r['index_unique_names']} 个，"
                     f"分布在 {len(r['index_tables'])} 张表上：**")
            L.append('')
            L.append('| 表 | 索引数 |')
            L.append('|---|---|')
            for t, c in sorted(r['index_tables'].items(), key=lambda x: (-x[1], x[0])):
                L.append(f'| `{t}` | {c} |')
            L.append('')
            mixed = r['statement_count'] - r['index_count']
            if mixed:
                non_idx = {k: v for k, v in r['kinds'].items()
                           if k not in ('CREATE INDEX', 'CREATE UNIQUE INDEX')}
                detail = '、'.join(f'{k} {v}' for k, v in
                                   sorted(non_idx.items(), key=lambda x: -x[1]))
                L.append(f'> 语句数 {r["statement_count"]} ≠ 索引对象数 {r["index_count"]}，'
                         f'差额 {mixed} 条不是建索引语句：{detail}。')
                L.append('')

        if r['warnings']:
            L.append('**告警：**')
            L.append('')
            for w in r['warnings']:
                L.append(f'- ⚠️ {w}')
            L.append('')
        else:
            L.append('**告警：** 无')
            L.append('')

    return '\n'.join(L)


def main():
    ap = argparse.ArgumentParser(
        description='DDL 脚本语句计数与对象计数（只读，不连库）')
    ap.add_argument('files', nargs='+', help='一个或多个 .sql 文件')
    ap.add_argument('-o', '--out', default=None,
                    help='输出目录；不给则打印到标准输出')
    ap.add_argument('--json-only', action='store_true', help='只输出 JSON')
    ap.add_argument('--fail-on-warn', action='store_true',
                    help='有告警时以退出码 1 结束（用于 CI 门禁）')
    args = ap.parse_args()

    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

    reports = []
    for f in args.files:
        p = Path(f)
        if not p.is_file():
            print(f'[skip] 不是文件：{f}', file=sys.stderr)
            continue
        reports.append(analyse(p))

    if not reports:
        print('没有可分析的文件', file=sys.stderr)
        return 2

    payload = {'reports': reports}
    if args.json_only:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    elif args.out:
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        (out / 'dm8-statement-count.json').write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')
        (out / 'dm8-statement-count.md').write_text(
            render_md(reports), encoding='utf-8')
        for r in reports:
            print(f"{Path(r['file']).name}: 语句 {r['statement_count']} / "
                  f"对象 {r['object_count']} / 索引 {r['index_count']}"
                  f"（{len(r['index_tables'])} 表）")
        print(f'-> {out}')
    else:
        print(render_md(reports))

    if args.fail_on_warn and any(r['warnings'] for r in reports):
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
