#!/usr/bin/env python3
"""Optional, read-only CLI acceptance test across every subject. Python 3.9+.

The interpreter always runs the script in this trusted checkout. --library
changes only the data directory. No user files, downloads or renderers needed.
"""
import argparse
import json
from pathlib import Path
import subprocess
import sys

SOURCE = Path(__file__).resolve().parents[1] / "skills" / "paper-figure-reference"
SCRIPT = SOURCE / "scripts" / "find_figures.py"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def lookup(root, query):
    command = [sys.executable, "-B", "-I", "-S", "-X", "utf8", str(SCRIPT),
               "--library", str(root), *query, "--json", "--limit", "2"]
    result = subprocess.run(command, capture_output=True, encoding="utf-8", timeout=90)
    require(result.returncode == 0, result.stderr.strip()[-250:] or "检索进程未成功退出")
    return json.loads(result.stdout)


def verify(root, subject, sub, mode):
    key = subject["id"]
    selector = "--subfield" if sub else "--field"
    if mode == "figures":
        query = ["--field", subject["zh"]]
    elif mode == "papers":
        query = [selector, subject["en"], "--papers"]
    else:
        query = [selector, key, "--distinct-papers"]
    data = lookup(root, query)
    require(data["count"] == subject[mode] and data["count"] >= 2, "总量与目录不符或不足两项")
    require(len(data["results"]) == 2, "未按上限返回两项")
    for row in data["results"]:
        require(key in row["subfields" if sub else "field_ids"], "学科不符")
        require(row["doi"].startswith("10."), "缺少 DOI")
        if mode != "papers":
            for rel, absolute in (("preview", "local_image"), ("guide", "guide_file")):
                path = (root / row[rel]).resolve()
                require(path.is_relative_to(root) and path.is_file() and
                        path == Path(row[absolute]).resolve(), "缺少原图或分类页，或路径不符")
    if mode in ("papers", "figure_papers"):
        require(len({r["doi"].casefold() for r in data["results"]}) == 2, "重复论文")
    if mode == "figure_papers":
        require(data["distinct_papers"] is True, "未启用跨论文对照")


def main():
    cli = argparse.ArgumentParser(description="离线核对学科中文查图、英文查书目与按编号选两篇不同论文。")
    cli.add_argument("--library", type=Path, default=SOURCE / "references", help="待核对的 references 目录")
    cli.add_argument("--id", help="仅测试一个两位大类或四位子学科编号")
    cli.add_argument("--json", action="store_true", help="只输出 JSON 汇总")
    args = cli.parse_args()
    root = args.library.resolve()
    try:
        catalog = json.loads((root / "学科文献" / "目录.json").read_text(encoding="utf-8-sig"))
        fields = catalog["fields"]
        tasks = [(s, s is not f) for f in fields for s in [f, *f["subfields"]]]
        require(len(fields) == catalog["summary"]["fields"] == 26 and
                len(tasks) - len(fields) == catalog["summary"]["subfields"] == 252 and
                len({v["id"] for v, _ in tasks}) == len(tasks), "学科目录不完整")
        if args.id is not None:
            tasks = [(s, sub) for s, sub in tasks if s["id"] == args.id]
            require(tasks, "查无该学科编号")
    except (OSError, KeyError, ValueError, TypeError) as exc:
        cli.error(str(exc))
    errors, checks = [], 0
    for s, sub in tasks:
        if not args.json and (not sub or args.id is not None):
            print(s["id"], s["zh"], flush=True)
        for mode in ("figures", "papers", "figure_papers"):
            checks += 1
            try:
                verify(root, s, sub, mode)
            except (OSError, ValueError, TypeError, KeyError, subprocess.TimeoutExpired) as exc:
                errors.append({"id": s["id"], "mode": mode, "reason": str(exc)})
    if args.json:
        print(json.dumps({"ok": not errors, "subjects": len(tasks), "checks": checks,
                          "errors": errors}, ensure_ascii=False))
    else:
        for e in errors:
            print(e["id"], e["mode"], e["reason"])
        print(f"共 {checks} 项，失败 {len(errors)} 项")
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
