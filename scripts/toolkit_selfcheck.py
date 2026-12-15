#!/usr/bin/env python3
"""工具包发布前自检（只读、仅标准库）。

把 `project-docs/plans/2026-12-15-toolkit-smoke-test.md` 的 S1–S5 固化为可执行门禁：

    S1 结构完整性   元文件 / 目录 / Skill frontmatter / 无 `__pycache__`
    S2 引用可达     Markdown 相对链接（跳过 YYYY-MM-DD 与 project-docs/ 占位约定）
    S3 脱敏与占位   内部工程名 / 内部单号 / 组织包名 / 本机路径零命中
    S4 脚本一致性   RULES 条数、三个脚本可被 ast 解析
    S5 版本          VERSION 为 SemVer 三段，CHANGELOG 顶部有对应版本小节

用法
----
    python -I scripts/toolkit_selfcheck.py
    python -I scripts/toolkit_selfcheck.py --root .
    python -I scripts/toolkit_selfcheck.py --json

退出码
------
    0  全部通过
    1  存在 FAIL
    2  工具包根目录定位失败
"""

import argparse
import ast
import json
import os
import re
import sys

# S1 必备元文件与目录（相对工具包根）
REQUIRED_FILES = [
    "README.md", "SKILL.md", "VERSION", "CHANGELOG.md", "CLAUDE.md", "LICENSE", ".gitignore",
]
REQUIRED_DIRS = [
    "docs", "docs/sop", "docs/checklists", "docs/references", "docs/risks", "docs/templates",
    "skills", "fix-issue", "scripts", "project-docs",
]
REQUIRED_SKILLS = [
    "db-migration-baseline", "db-migration-sql-scan", "db-migration-test-gap",
    "db-migration-test-plan", "db-migration-test-execute", "db-migration-schema-convert",
    "db-migration-dialect-rewrite", "db-migration-self-check", "db-migration-verify",
    "work-cycle-auto",
]

# S3 脱敏词表：内部工程 / 单号 / 包名 / 本机路径（命中即 FAIL）
FORBIDDEN_TERMS = [
    "workordersystem", "xmkfb", "XMKFB", "TRS_IDS", "trs_ids", "com.trs", "com/trs",
    "Users/trs", "worksheet2", "WORKSHEET2", "Worksheet2", "WorkOrderMgr", "WorkOrderMapper",
    "UserCenter", "b1274951", "Desktop/gz",
]
SCAN_SUFFIXES = (".md", ".py", ".yaml", ".yml", ".txt", ".sql", ".properties")
# 占位约定：这些目标按约定写到下游工程，不要求本仓库存在
LINK_SKIP_FRAGMENTS = ("YYYY-MM-DD", "project-docs/", "docs/templates/x.md")
EXPECTED_RULES = 72
SEMVER_RE = re.compile(r"^\d+\.\d+\.\d+$")
LINK_RE = re.compile(r"\[[^\]]*\]\(([^)]+)\)")


def find_root(explicit=None):
    if explicit:
        root = os.path.abspath(explicit)
        if os.path.isfile(os.path.join(root, "SKILL.md")):
            return root
        return None
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(here)


def walk_files(root):
    """遍历根下所有文件（跳过 .git），返回相对路径（/ 分隔）。"""
    out = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git",))
        for fn in sorted(filenames):
            full = os.path.join(dirpath, fn)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            out.append(rel)
    return out


def check_s1(root, files):
    problems = []
    for f in REQUIRED_FILES:
        if not os.path.isfile(os.path.join(root, f)):
            problems.append(f"缺少文件: {f}")
    for d in REQUIRED_DIRS:
        if not os.path.isdir(os.path.join(root, d.replace("/", os.sep))):
            problems.append(f"缺少目录: {d}")
    for s in REQUIRED_SKILLS:
        p = os.path.join(root, "skills", s, "SKILL.md")
        if not os.path.isfile(p):
            problems.append(f"缺少子技能: skills/{s}/SKILL.md")
    # Skill frontmatter
    skill_files = [f for f in files if f.endswith("SKILL.md")]
    if len(skill_files) != len(REQUIRED_SKILLS) + 1:
        problems.append(f"SKILL.md 数量异常: {len(skill_files)}（期望 {len(REQUIRED_SKILLS) + 1}）")
    for rel in skill_files:
        txt = read_text(os.path.join(root, rel.replace("/", os.sep)))
        m = re.match(r"^---\s*\n(.*?)\n---\s*\n", txt, re.S)
        if not m:
            problems.append(f"frontmatter 缺失: {rel}")
            continue
        head = m.group(1)
        nm = re.search(r"^name:\s*(.+?)\s*$", head, re.M)
        if not nm:
            problems.append(f"frontmatter 缺 name: {rel}")
        if not re.search(r"^description:\s*\S", head, re.M):
            problems.append(f"frontmatter 缺 description: {rel}")
        if nm:
            expected = "dm8-migration-toolkit" if rel == "SKILL.md" else os.path.basename(os.path.dirname(rel))
            if nm.group(1).strip() != expected:
                problems.append(f"name 与目录不一致: {rel} -> {nm.group(1).strip()}（期望 {expected}）")
    # 构建产物残留
    for f in files:
        if "__pycache__" in f or f.endswith((".pyc", ".pyo")):
            problems.append(f"构建产物残留: {f}")
    return problems


def check_s2(root, files):
    problems = []
    checked = 0
    for rel in files:
        if not rel.endswith(".md"):
            continue
        full = os.path.join(root, rel.replace("/", os.sep))
        txt = read_text(full)
        base = os.path.dirname(full)
        for m in LINK_RE.finditer(txt):
            tgt = m.group(1).split("#")[0].strip()
            if not tgt or tgt.startswith(("http://", "https://", "mailto:")):
                continue
            if any(skip in tgt for skip in LINK_SKIP_FRAGMENTS):
                continue
            checked += 1
            cand = os.path.normpath(os.path.join(base, tgt.replace("/", os.sep)))
            if not os.path.exists(cand):
                problems.append(f"{rel} -> {tgt}")
    return problems, checked


def check_s3(root, files):
    problems = []
    self_rel = os.path.join("scripts", "toolkit_selfcheck.py").replace(os.sep, "/")
    scanned = 0
    for rel in files:
        if rel == self_rel:
            continue
        if not (rel.endswith(SCAN_SUFFIXES) or os.path.basename(rel) == "LICENSE"):
            continue
        scanned += 1
        txt = read_text(os.path.join(root, rel.replace("/", os.sep)))
        for term in FORBIDDEN_TERMS:
            if term in txt:
                problems.append(f"{rel}: 命中脱敏词 {term}")
    return problems, scanned


def check_s4(root):
    problems = []
    scan_py = os.path.join(root, "scripts", "dm8_scan.py")
    if not os.path.isfile(scan_py):
        return ["缺少 scripts/dm8_scan.py"], 0
    try:
        tree = ast.parse(read_text(scan_py), filename=scan_py)
    except SyntaxError as e:
        return [f"dm8_scan.py 语法错误: {e}"], 0
    rules_len = None
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and t.id == "RULES":
                    try:
                        rules_len = len(ast.literal_eval(node.value))
                    except Exception:
                        rules_len = None
    if rules_len is None:
        problems.append("dm8_scan.py 中未找到可静态解析的 RULES")
    elif rules_len != EXPECTED_RULES:
        problems.append(f"RULES 条数 {rules_len} != 期望 {EXPECTED_RULES}")
    # 其余脚本可被 ast 解析（只读，不执行）
    for name in ("dm8_verify_schema.py", "dm8_statement_count.py"):
        p = os.path.join(root, "scripts", name)
        if not os.path.isfile(p):
            problems.append(f"缺少 scripts/{name}")
            continue
        try:
            ast.parse(read_text(p), filename=p)
        except SyntaxError as e:
            problems.append(f"{name} 语法错误: {e}")
    return problems, (rules_len or 0)


def check_s5(root):
    problems = []
    vp = os.path.join(root, "VERSION")
    cp = os.path.join(root, "CHANGELOG.md")
    if not os.path.isfile(vp) or not os.path.isfile(cp):
        return ["缺少 VERSION 或 CHANGELOG.md"]
    ver = read_text(vp).strip()
    if not SEMVER_RE.match(ver):
        problems.append(f"VERSION 不是 SemVer 三段: {ver!r}")
    txt = read_text(cp)
    if f"[{ver}]" not in txt:
        problems.append(f"CHANGELOG.md 顶部缺少 [{ver}] 小节")
    return problems, ver


def read_text(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def main():
    ap = argparse.ArgumentParser(description="工具包发布前自检（只读，仅标准库）")
    ap.add_argument("--root", help="工具包根目录（默认取脚本上一级）")
    ap.add_argument("--json", action="store_true", help="输出 JSON 而非文本")
    args = ap.parse_args()

    root = find_root(args.root)
    if not root:
        print("无法定位工具包根目录（需包含 SKILL.md）", file=sys.stderr)
        return 2

    files = walk_files(root)
    s1 = check_s1(root, files)
    s2, links_checked = check_s2(root, files)
    s3, scanned = check_s3(root, files)
    s4, rules_len = check_s4(root)
    s5, version = check_s5(root)
    checks = [
        ("S1 结构完整性", s1, f"{len(files)} files"),
        ("S2 引用可达", s2, f"{links_checked} links"),
        ("S3 脱敏与占位", s3, f"{scanned} files scanned"),
        ("S4 脚本一致性", s4, f"RULES={rules_len}"),
        ("S5 版本与变更记录", s5, f"VERSION={version}"),
    ]
    failed = [c for c in checks if c[1]]

    if args.json:
        print(json.dumps({
            "root": root,
            "version": version,
            "files": len(files),
            "rules": rules_len,
            "checks": [{"name": n, "ok": not p, "detail": d, "problems": p[:20]} for n, p, d in checks],
            "passed": not failed,
        }, ensure_ascii=False, indent=2))
    else:
        for name, probs, detail in checks:
            status = "OK" if not probs else "FAIL"
            print(f"[{status}] {name} ({detail})")
            for p in probs[:20]:
                print(f"       - {p}")
            if len(probs) > 20:
                print(f"       ... 另有 {len(probs) - 20} 条")
        print(f"files={len(files)} rules={rules_len} links={links_checked} "
              f"scanned={scanned} version={version}")
        print("SELFCHECK=" + ("PASS" if not failed else "FAIL"))
    return 0 if not failed else 1


if __name__ == "__main__":
    sys.exit(main())
