#!/usr/bin/env python3
"""Local entry point for a scientific drawing job; no model or service calls."""
import argparse
import importlib.util
import io
import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from figure_workflow import labels_from_scene, probe, review

HERE = Path(__file__).resolve().parent

def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def save(path, data):
    with path.open("x", encoding="utf-8") as handle:
        handle.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")

def render_svg(svg, png):
    if png.exists():
        raise FileExistsError(png)
    if importlib.util.find_spec("resvg_py") is not None:
        from resvg_py import svg_to_bytes
        encoded = svg_to_bytes(svg_path=str(svg))
        if not bytes(encoded).startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("resvg 没有返回 PNG")
        png.write_bytes(bytes(encoded))
        return "resvg-py"
    exe = shutil.which("inkscape")
    if exe:
        subprocess.run([exe, str(svg), "--export-filename=" + str(png)], check=True,
                       stdout=sys.stderr)
        if not png.is_file():
            raise ValueError("SVG 导出未生成 PNG")
        return "Inkscape"
    raise ValueError("未找到 resvg-py 或 Inkscape；不能声称已导出高清 PNG")

def doctor(folder):
    caps = probe("rebuild", "scene")
    with TemporaryDirectory(prefix=".figure-probe-", dir=folder) as temp:
        scratch = Path(temp)
        test = scratch / "write-check.txt"
        test.write_text("figure", encoding="utf-8")
        caps["write_readback"] = test.read_text() == "figure"
        try:
            from PIL import Image
            buf = io.BytesIO()
            Image.new("RGB", (3, 2), (23, 46, 72)).save(buf, format="PNG")
            buf.seek(0)
            with Image.open(buf) as im:
                caps["image_decode"] = "verified" if im.getpixel((0, 0)) == (23, 46, 72) else "failed"
        except ImportError:
            caps["image_decode"] = "unavailable"
        svg = scratch / "fixture.svg"
        svg.write_text('<svg xmlns="http://www.w3.org/2000/svg" width="96" height="32">'
                       '<rect width="96" height="32" fill="#cfe1ef"/>'
                       '<text x="5" y="22">科学图 SCI</text></svg>', encoding="utf-8")
        try:
            caps["svg_render"] = {"status": "verified", "engine": render_svg(svg, scratch / "test.png")}
        except (OSError, ValueError, TypeError, subprocess.CalledProcessError) as exc:
            caps["svg_render"] = {"status": "unavailable_or_failed", "reason": str(exc)}
    fc = shutil.which("fc-list")
    if fc:
        try:
            found = subprocess.run([fc, ":lang=zh", "family"], capture_output=True, check=True,
                                   encoding="utf-8", errors="replace", timeout=10).stdout
            caps["chinese_font_candidates"] = sorted(set(found.splitlines()))[:15]
            caps["chinese_final_glyphs"] = "review_render"
        except (OSError, subprocess.SubprocessError):
            caps["chinese_final_glyphs"] = "unverified"
    else:
        caps["chinese_final_glyphs"] = "unverified"
    caps["client_skill_activation"] = "unverified"
    caps["net_required_by_core"] = False
    return caps

def config(path, accepted):
    item = read_json(path)
    if not isinstance(item, dict) or set(item) - accepted:
        raise ValueError(f"配置应为 JSON 对象，可用字段：{', '.join(sorted(accepted))}")
    return item

def relative(job, value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("需提供相对于任务配置的文件路径")
    return (job.parent / value).resolve()

def run(*args):
    subprocess.run([str(arg) for arg in args], stdout=sys.stderr, check=True)

def report(folder, outcome, context):
    save(folder / "check.json", outcome)
    messages = ["# 成图验收", "", f"状态：{outcome['status']}", "", context, ""]
    messages.extend(f"- {c['check']}：{c['status']}。{c['evidence']}" for c in outcome["checks"])
    with (folder / "check.md").open("x", encoding="utf-8") as handle:
        handle.write("\n".join(messages) + "\n")

def render(job, outdir):
    spec = config(job, {"scene", "outdir", "label_side"})
    dest = outdir or relative(job, spec["outdir"])
    if dest.exists():
        raise FileExistsError(dest)
    src = relative(job, spec["scene"])
    blender = shutil.which("blender")
    if not blender:
        raise ValueError("未发现 Blender；请使用明确的二维布局，不能以二维图替代三维验收")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".figure-", dir=dest.parent) as scratch:
        stage = Path(scratch) / "delivery"
        stage.mkdir()
        work = Path(scratch) / "render"
        run(blender, "-b", "-noaudio", "--factory-startup", "--python-exit-code", "1",
            "--python", HERE / "science_scene.py", "--", "--scene", src, "--outdir", work)
        for old, new in (("scene.blend", "model.blend"), ("scene.png", "model.png"),
                         ("scene.json", "scene-metadata.json")):
            shutil.copyfile(work / old, stage / new)
        metadata = read_json(stage / "scene-metadata.json")
        run(blender, "-b", "--disable-autoexec", stage / "model.blend", "--python-exit-code", "1",
            "--python", HERE / "mesh_check.py", "--", "--manifest", stage / "scene-metadata.json",
            "--out", stage / "mesh-check.json")
        mesh = read_json(stage / "mesh-check.json")
        if mesh["status"] == "fail":
            raise ValueError(f"网格检查失败：{mesh['findings']}")
        preferred = spec.get("label_side", "top")
        if preferred not in ("left", "right", "top", "bottom"):
            raise ValueError("label_side 必须为 left、right、top 或 bottom")
        attempts = []
        for side in list(dict.fromkeys([preferred, "top", "right", "bottom", "left"]))[:3]:
            candidate = Path(scratch) / f"layout-{side}"
            candidate.mkdir()
            layout = labels_from_scene(metadata, side)
            save(candidate / "annotations.json", layout)
            run(sys.executable, HERE / "figure_overlay.py", "--source", stage / "model.png",
                "--spec", candidate / "annotations.json", "--out", candidate / "figure.svg",
                "--report", candidate / "layout-check.json")
            count = len(read_json(candidate / "layout-check.json")["warnings"])
            attempts.append((count, side, candidate))
            if not count:
                break
        count, chosen, candidate = min(attempts, key=lambda item: item[0])
        for name in ("annotations.json", "figure.svg", "layout-check.json"):
            shutil.copyfile(candidate / name, stage / name)
        save(stage / "layout-attempts.json", {"attempts": [{"side": side, "warnings": n} for n, side, _ in attempts],
                                             "selected": chosen, "remaining_warnings": count})
        engine = render_svg(stage / "figure.svg", stage / "figure.png")
        save(stage / "job.json", {"mode": "rebuild", "scene_input": read_json(src),
                                  "label_side": chosen, "svg_renderer": engine})
        outcome = review(stage / "figure.svg", {}, stage / "model.png")
        outcome["figure"] = "figure.svg"
        outcome["checks"].append({"check": "mesh", "status": mesh["status"],
                                  "evidence": "mesh-check.json；候选表面相交需逐处复核"})
        outcome["checks"].append({"check": "layout", "status": "pending" if count else "pass",
                                  "evidence": f"尝试 {len(attempts)} 轮，仍有 {count} 项布局算法告警"})
        report(stage, outcome, "SVG 中的模型图是位图；编号、引线和图例为独立矢量。"
               "投影坐标不证明引线终点无遮挡。")
        if outcome["status"] == "fail":
            raise ValueError("自动检查失败，不交付本次导出")
        # Exclusive directory creation prevents replacement if another job wins the name.
        dest.mkdir()
        for file in stage.iterdir():
            shutil.copyfile(file, dest / file.name)
    return {"status": "rendered_pending_review", "outdir": str(dest)}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    doc = sub.add_parser("doctor")
    doc.add_argument("--workspace", type=Path, default=Path.cwd())
    for name in ("annotate", "render", "check"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--job", type=Path, required=True)
        if name in ("annotate", "render"):
            cmd.add_argument("--outdir", type=Path)
    a = parser.parse_args()
    try:
        if a.command == "doctor":
            result = doctor(a.workspace.resolve())
        elif a.command == "render":
            result = render(a.job.resolve(), a.outdir.resolve() if a.outdir else None)
        elif a.command == "annotate":
            job = a.job.resolve()
            edit = HERE / "figure_edit.py"
            if not edit.is_file():
                raise ValueError("当前副本缺少保真编辑模块")
            dest = a.outdir.resolve() if a.outdir else job.parent / (job.stem + "-output")
            run(sys.executable, edit, "--job", job, "--outdir", dest)
            result = {"status": "annotated_pending_review", "outdir": str(dest),
                      "check": str(dest / "edit-check.json")}
        else:
            job = a.job.resolve()
            item = config(job, {"figure", "source", "review", "outdir"})
            result = review(relative(job, item["figure"]),
                            read_json(relative(job, item["review"])) if item.get("review") else {},
                            relative(job, item["source"]) if item.get("source") else None)
            if item.get("outdir"):
                dest = relative(job, item["outdir"])
                dest.mkdir()
                report(dest, result, "只对这次导出的文件生效。")
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
    return {"pass": 0, "fail": 1, "pending": 2}[result["status"]] if a.command == "check" else 0

if __name__ == "__main__":
    sys.exit(main())
