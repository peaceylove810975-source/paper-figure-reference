#!/usr/bin/env python3
"""Local entry point for a scientific drawing job; no model or service calls."""
import argparse
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

# Also work under isolated Python (-I), which omits the script's own directory.
HERE = Path(__file__).resolve().parent
if __name__ == "__main__" and str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from figure_workflow import labels_from_scene, probe, review
ASSETS = HERE.parent / "assets"
CJK = ASSETS / "fonts" / "NotoSansCJKsc-Regular.otf"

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
        options = {"font_files": [str(CJK)], "font_family": "Noto Sans CJK SC",
                   "skip_system_fonts":True, "sans_serif_family":"Noto Sans CJK SC"} if CJK.is_file() else {}
        encoded = svg_to_bytes(svg_path=str(svg), **options)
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

def windows_memory():
    """Read a local snapshot. Never change paging, application or system settings."""
    if sys.platform != "win32":
        return None
    import ctypes as ct

    class Status(ct.Structure):
        _fields_ = [("length", ct.c_uint32), ("load", ct.c_uint32)] + [
            (name, ct.c_uint64) for name in
            ("total", "available", "limit", "commit_free", "virtual", "address_free", "extended")]

    status = Status()
    status.length = ct.sizeof(status)
    if not ct.windll.kernel32.GlobalMemoryStatusEx(ct.byref(status)):
        return None
    return {"physical_total_mib": status.total // 2**20,
            "physical_available_mib": status.available // 2**20,
            "commit_available_mib": status.commit_free // 2**20,
            "note": "当前进程可用的提交额度受系统负载影响。此数值与空闲物理内存、可用磁盘空间分别计量。"}


def check_atlas(root, verify=False):
    """Check published pairs by device and view. Optional digest check needs no Pillow."""
    from device_catalog import INDEX, PRIORITY
    base = ("standard", "side", "isometric")
    detail = ("section", "transparent", "exploded")
    expected = {key + "/" + view for key in INDEX
                for view in (base + detail if key in PRIORITY else base)}
    found = {f.relative_to(root).as_posix() for f in root.glob("*/*") if f.is_file()}
    paired = {stem for stem in expected if stem+".json" in found and stem+".png" in found}
    unexpected = sorted(found - {stem+ext for stem in expected for ext in (".json",".png")})
    missing = sorted(expected - paired)
    broken = []
    partial = sorted(x for x in missing if x+".json" in found or x+".png" in found)
    if verify:
        for stem in sorted(paired):
            try:
                key, view = stem.split("/")
                path, sidecar = root / (stem+".png"), root / (stem+".json")
                if (path.is_symlink() or sidecar.is_symlink() or path.parent.is_symlink() or
                        sidecar.stat().st_size > 4*1024**2 or path.stat().st_size > 64*1024**2):
                    raise ValueError("unexpected asset path or size")
                item = read_json(sidecar)
                w, h = (3200,2560) if view == "section" else (1600,1280)
                if (item["device"],item["view"],item["width"],item["height"]) != (key,view,w,h):
                    raise ValueError("metadata mismatch")
                if not item["parts"] or item["renderer"] != "Cycles":
                    raise ValueError("incomplete Blender metadata")
                data = path.read_bytes()
                if (data[:8] != b"\x89PNG\r\n\x1a\n" or data[16:24] != w.to_bytes(4,"big")+h.to_bytes(4,"big")
                        or hashlib.sha256(data).hexdigest() != item["sha256"]):
                    raise ValueError("PNG or checksum mismatch")
            except (OSError, TypeError, KeyError, ValueError, RecursionError):
                broken.append(stem)
    if broken or unexpected or partial:
        status = "invalid"
    elif missing:
        status = "partial" if paired else "missing"
    else:
        status = "verified" if verify else "present"
    return {"status":status, "expected":len(expected), "paired":len(paired),
            "verified":len(paired)-len(broken) if verify else None,
            "missing_pairs":missing, "incomplete_pairs":partial, "invalid_pairs":broken,
            "unexpected":unexpected,
            "next":("预渲染 PNG 与记录匹配。请核对实验结构。"
                    if status == "verified" else "可用 doctor --verify-assets 复核 PNG 与摘要。"
                    if status == "present" else
                    "核对当前技能目录和完整发布包。高质量组合请加 --require-renders。")}


def edition():
    marker = HERE.parent/"DRAW-EDITION.json"
    if not marker.is_file():
        return "full"
    data = read_json(marker)
    if not isinstance(data,dict) or data.get("schema")!=1 or data.get("edition")!="draw" or data.get("name")!="paper-figure-reference":
        raise ValueError("轻量版标识无效，请重新核对安装包")
    return "draw"


def doctor(folder, blender_path=None, verify_assets=False):
    caps = probe("rebuild", "scene", blender_path)
    caps["edition"] = edition()
    caps["literature"] = (HERE.parent/"references"/"案例索引.jsonl").is_file()
    from importlib import metadata
    caps["packages"] = {}
    for package in ("Pillow", "resvg-py"):
        try:
            caps["packages"][package] = metadata.version(package)
        except (metadata.PackageNotFoundError, OSError, ValueError):
            caps["packages"][package] = None
    memory = windows_memory()
    if memory is not None:
        caps["memory_snapshot"] = memory
    with TemporaryDirectory(prefix=".figure-probe-", dir=folder) as temp:
        scratch = Path(temp)
        test = scratch / "write-check.txt"
        test.write_text("figure", encoding="utf-8")
        caps["write_readback"] = test.read_text(encoding="utf-8") == "figure"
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
    caps["bundled_cjk"] = CJK.is_file()
    if CJK.is_file():
        caps["chinese_font_candidates"] = ["Noto Sans CJK SC", *caps.get("chinese_font_candidates", [])]
    caps["atlas"] = check_atlas(ASSETS/"renders", verify_assets)
    if caps["edition"]=="draw" and caps["atlas"]["status"]=="missing":
        caps["atlas"].update(status="not_in_edition",expected=0,missing_pairs=[],
            next="轻量版用新蓝图本地建模。设备预渲染图库和文献检索可用 full --upgrade 补齐。")
    caps["render_asset_pairs"] = caps["atlas"]["paired"]
    caps["requires_blender"] = {"demo": False, "inspect": False, "annotate": False, "compose": False,
                                "compare": False, "validate-scene": False, "render": True}
    caps["auto"] = {"entry":"auto","annotate":"original_only","compose":"prerender_only",
                    "scene":"render_or_verified_view","unknown":"needs_structure",
                    "startup":"on_demand","download":False}
    caps["render_route"] = caps.pop("route")
    if caps["atlas"]["status"] == "invalid":
        caps["route"] = "inspect-assets"
    else:
        caps["route"] = "compose-offline-3d" if caps["render_asset_pairs"] else "compose-vector"
    caps["available"] = {
        "compose_svg": True,
        "compose_png": caps["svg_render"]["status"] == "verified" and
                       caps["svg_render"]["engine"] == "resvg-py" and caps["image_decode"] == "verified",
        "annotate_raster": caps["image_decode"] == "verified",
        "inspect_raster": caps["image_decode"] == "verified" and caps["bundled_cjk"],
        "render_new_scene": caps["blender"]["supports_workflow"] and caps["svg_render"]["status"] == "verified",
    }
    from studio_cpu import availability
    version, kernel, reason = availability()
    caps["studio_kernel"] = {"verified":kernel,"failure":reason,"parallel_compilation":False}
    caps["packages"]["wasmtime"] = version
    caps["available"]["studio_cpu"] = bool(kernel and caps["available"]["compose_png"] and CJK.is_file())
    caps["requires_blender"].update({"measure":False,"validate-blueprint":False,"blueprint":False})
    caps["auto"]["blueprint"] = "mesh_cpu_with_optional_blender"
    if caps["edition"]=="draw":
        caps["auto"]["compose"]="vector_or_blueprint"
        if caps["available"]["studio_cpu"]:
            caps["route"]="studio_cpu"
    caps["note"] = ("请用 auto 按任务选择。Blender 版本预检不保证能渲染，新建场景前会验证后台启动。"
                    "atlas 区分目录是否齐全和 PNG 摘要是否已核验。模型读图及客户端加载能力需实测。")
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

def render(job, outdir, blender_path=None, threads=None, denoise="auto"):
    spec = config(job, {"scene", "outdir", "label_side", "label_ids"})
    dest = outdir or relative(job, spec["outdir"])
    scene = read_json(relative(job, spec["scene"]))
    return render_scene(scene, dest, spec, blender_path, threads, denoise)


def validate_labels(scene, spec):
    preferred = spec.get("label_side", "direct" if spec.get("label_ids")==[] else "top")
    if preferred not in ("left","right","top","bottom","direct"):
        raise ValueError("label_side 必须为 left、right、top、bottom 或 direct")
    selected = spec.get("label_ids")
    if selected is not None and (not isinstance(selected,list) or len(selected)>80 or
            not all(isinstance(n,str) for n in selected) or len(set(selected))!=len(selected)
            or set(selected)-{p["id"] for p in scene["parts"]}):
        raise ValueError("label_ids 应指定不重复的场景部件 ID，最多 80 个")
    return preferred, selected


def render_scene(scene, dest, spec, blender_path=None, threads=None, denoise="auto", prior=None):
    """Use a single scene snapshot for validation, modelling, annotation and transfer."""
    from figure_view import export
    from scene_validation import validate
    from figure_overlay import build
    validate(scene)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(dest)
    preferred, selected = validate_labels(scene, spec)
    if threads is None:
        threads = max(1, min(4, (os.cpu_count() or 2)-1))
    if type(threads) is not int or not 1 <= threads <= 1024:
        raise ValueError("--threads 需要 1 到 1024 之间的整数")
    if prior is None:
        caps = probe("rebuild", "scene", blender_path)["blender"]
        if not caps["supports_workflow"]:
            raise ValueError("新场景需要可用的 Blender 4.3 至 4.5。请指定可信路径，或用 auto 检查可用视图。")
        blender = caps["path"]
    dest.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".figure-", dir=dest.parent) as scratch:
        stage = Path(scratch) / "delivery"
        stage.mkdir()
        if prior is None:
            src = Path(scratch) / "scene.json"
            save(src, scene)
            work = Path(scratch) / "render"
            run(blender, "-b", "-noaudio", "--factory-startup", "--disable-autoexec",
                "--threads", str(threads), "--python-exit-code", "1",
                "--python", HERE / "science_scene.py", "--", "--scene", src, "--outdir", work,
                "--denoise", denoise)
            for old, new in (("scene.blend", "model.blend"), ("scene.json", "scene-metadata.json")):
                shutil.copyfile(work / old, stage / new)
            metadata = read_json(stage / "scene-metadata.json")
            pixels = (work / "scene.png").read_bytes()
            run(blender, "-b", "-noaudio", "--factory-startup", "--disable-autoexec",
                "--threads", str(threads), stage / "model.blend", "--python-exit-code", "1",
                "--python", HERE / "mesh_check.py", "--", "--manifest", stage / "scene-metadata.json",
                "--out", stage / "mesh-check.json")
            mesh = read_json(stage / "mesh-check.json")
        else:
            pixels, metadata, mesh = prior
            save(stage / "scene-metadata.json", metadata)
            save(stage / "mesh-check.json", mesh)
        if mesh["status"] == "fail":
            raise ValueError(f"网格检查失败：{mesh['findings']}")
        (stage/"model.png").write_bytes(pixels)
        # These three data files suffice for offline relabelling. No external paths.
        export(stage/"scene.json", scene, pixels, metadata, mesh)
        chosen_parts = dict(metadata)
        if selected is not None:
            indexed = {part["id"]:part for part in metadata["parts"]}
            chosen_parts["parts"] = [indexed[k] for k in selected]
        attempts = []
        sides = ["direct"] if preferred == "direct" else dict.fromkeys([preferred, "top", "right", "bottom", "left"])
        for side in sides:
            candidate = Path(scratch) / f"layout-{side}"
            candidate.mkdir()
            if side == "direct":
                from figure_view import direct
                layout, svg, details = direct(pixels, chosen_parts, metadata["parts"])
            else:
                layout = (labels_from_scene(chosen_parts, side) if selected != [] else
                          {"mode":"preserve", "labels":[]})
                svg, details = build(pixels, layout)
            save(candidate / "annotations.json", layout)
            # Retain the rendered resolution instead of shrinking a large model to 800 px.
            from xml.etree import ElementTree as ET
            doc = ET.fromstring(svg)
            _,_,vw,vh = map(float, doc.get("viewBox").split())
            factor = min(max(1, metadata["width"]/details["source_bbox_svg"][2]),
                         (48_000_000/(vw*vh))**.5, 10000/max(vw,vh))
            doc.set("width", str(round(vw*factor)))
            doc.set("height", str(round(vh*factor)))
            ET.ElementTree(doc).write(candidate/"figure.svg", encoding="utf-8", xml_declaration=True)
            save(candidate / "layout-check.json", details)
            count = len(details["warnings"])
            attempts.append((count, side, candidate))
            if not count:
                break
        count, chosen, candidate = min(attempts, key=lambda item: item[0])
        for name in ("annotations.json", "figure.svg", "layout-check.json"):
            shutil.copyfile(candidate / name, stage / name)
        save(stage / "layout-attempts.json", {"attempts": [{"side": side, "warnings": n} for n, side, _ in attempts],
                                             "selected": chosen, "remaining_warnings": count})
        engine = None
        if importlib.util.find_spec("resvg_py") is not None or shutil.which("inkscape"):
            engine = render_svg(stage / "figure.svg", stage / "figure.png")
        mode = "rebuild" if prior is None else "reuse_view"
        save(stage / "draw.json", dict({"scene":"scene.json","label_side":chosen},
              **({"label_ids":selected} if selected is not None else {})))
        save(stage / "job.json", {"mode":mode, "scene_input":scene, "label_ids":selected,
                                  "label_side":chosen, "svg_renderer":engine,"denoise":metadata["denoise"]})
        outcome = review(stage / "figure.svg", {}, stage / "model.png")
        outcome["figure"] = "figure.svg"
        outcome["checks"].append({"check":"mesh", "status":mesh["status"],
                "evidence":("本轮核验模型网格" if prior is None else "沿用原视图网格记录，本轮未建模") +
                           "。候选表面相交需逐处复核。"})
        outcome["checks"].append({"check":"layout", "status":"pending" if count else "pass",
                                  "evidence":f"尝试 {len(attempts)} 轮，仍有 {count} 项布局告警"})
        skipped = [p["id"] for p in chosen_parts["parts"] if p["visibility"] != "visible"]
        outcome["checks"].append({"check":"visible_anchors", "status":"pending" if skipped else "pass",
            "evidence": ("未核验可见性，略去引线，请核对视角或剖面。" + ", ".join(skipped))
                        if skipped else "核对所选标注与实际图像及科学含义。"})
        outcome["files"] = {p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in stage.iterdir() if p.is_file()}
        report(stage, outcome, ("本轮已生成三维模型。" if prior is None else "本轮复用已保存的相同视图，未新建模型。") +
               "SVG 内嵌位图，标注为矢量。透明表面按遮挡处理，需人工核对。")
        if outcome["status"] == "fail":
            raise ValueError("自动检查失败，不交付本次导出")
        dest.mkdir()
        for file in stage.iterdir():
            shutil.copyfile(file, dest / file.name)
    return {"status":("svg_only" if not engine else "rendered_pending_review" if prior is None else "reused_pending_review"),
            "outdir":str(dest),"rendered":prior is None, "layout_warnings":count, "unconfirmed_labels":skipped}

def device_key(value):
    from device_catalog import INDEX
    for name, (_, zh) in INDEX.items():
        if value in (name, zh):
            return name
    raise ValueError("设备名称或 ID 不匹配，请先用 catalog 查阅完整清单")


def catalog(device=None, view=None):
    from device_catalog import INDEX, PRIORITY, build
    from compose_assets import STYLES, load_asset
    if not device:
        if view:
            raise ValueError("--view 需要指定 --device")
        groups = {}
        for key, (category, zh) in INDEX.items():
            groups.setdefault(category, []).append({"device": key, "name": zh,
                                                   "extended": key in PRIORITY})
        return {"devices": len(INDEX), "categories": groups, "default_views": ["standard", "side", "isometric"],
                "extended_views": ["section", "transparent", "exploded"],
                "help": "catalog --device 设备名 --view section 列出该视角可标注的部件和端口"}
    key = device_key(device)
    folder = ASSETS/"renders"/key
    available = [name for name in STYLES if (folder/(name+".png")).is_file()
                 and (folder/(name+".json")).is_file()]
    info = {"device": key, "name": INDEX[key][1], "prerender_views": available,
            "evidence": "通用示意。接口含义、部件材质和实物位置请与原始证据核对。"}
    if view:
        asset = load_asset(key, view)
        roles = {part[0]: part[3] for part in build(key).parts}
        info.update(view=view, source=asset.kind, dimensions=list(asset.size),
                    visible_parts=sorted(asset.anchors),
                    visible_ports=sorted(k for k in asset.anchors if roles.get(k) == "port" and
                                         not k.endswith("_lip")),
                    unavailable_parts=sorted(set(roles)-asset.anchors.keys()))
    return info


def single_device(device, view):
    key = device_key(device)
    w = 3200 if view == "section" else 1600
    h = round(.8*w)
    return {"size": [w,h], "devices": [{"id": "unit", "device": key, "view": view, "box": [0,0,w,h]}],
            "evidence": "Original illustrative template. Compare against the actual apparatus before use."}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    doc = sub.add_parser("doctor")
    doc.add_argument("--workspace", type=Path, default=Path.cwd())
    doc.add_argument("--verify-assets", action="store_true", help="逐个核对正式三维素材的 ID、尺寸和 SHA-256")
    doc.add_argument("--blender", type=Path, help="可信的便携版 Blender 可执行文件的绝对路径")
    from studio_audit import add_cli as audit_cli
    audit_cli(sub)
    from studio_print import add_cli as size_cli
    size_cli(sub)
    from studio_fit import add_cli as fit_cli
    fit_cli(sub)
    measurement = sub.add_parser("measure",help="读图定位、局部放大与尺寸候选，用于新素材建模")
    measurement.add_argument("--source",type=Path,required=True)
    measurement.add_argument("--outdir",type=Path,required=True)
    measurement.add_argument("--rows",type=int,nargs="+",default=[])
    measurement.add_argument("--columns",type=int,nargs="+",default=[])
    measurement.add_argument("--crop",type=int,nargs=4,metavar=("LEFT","TOP","RIGHT","BOTTOM"))
    measurement.add_argument("--zoom",type=int)
    validate = sub.add_parser("validate-blueprint",help="从蓝图编译封闭几何，核对可测约束，不渲染")
    validate.add_argument("--job",type=Path,required=True)
    validate.add_argument("--candidates",type=Path,help="measure 生成的 candidates.json")
    validate.add_argument("--reference",type=Path,help="只读核对校准原图的摘要")
    validate.add_argument("--side-reference",type=Path)
    read = sub.add_parser("inspect", help="只读测量原图与底部图例候选区，输出像素标尺和复核草稿")
    read.add_argument("--source", type=Path, required=True)
    read.add_argument("--outdir", type=Path, required=True)
    read.add_argument("--footer-lines", type=int, help="独立底部旧图例的已知行数，不是条目数")
    compare = sub.add_parser("compare", help="逐像素复核独立运行的公开样图")
    compare.add_argument("--example", choices=("cell", "workflow", "annotate"), required=True)
    compare.add_argument("--bundle", type=Path, required=True)
    replay = sub.add_parser("replay", help="从本地已验收的蓝图、改图或组合目录复现 PNG，与上次逐像素对比")
    replay.add_argument("--bundle", type=Path, required=True)
    replay.add_argument("--outdir", type=Path, required=True, help="原目录之外的新目录")
    replay.add_argument("--reference",type=Path,help="仅蓝图已使用原图标定时，传入同一份原图")
    replay.add_argument("--side-reference",type=Path)
    replay.add_argument("--font", type=Path, help="原任务自选字体时，提供当前本机核准的字体文件")
    scene = sub.add_parser("validate-scene", help="仅检查三维场景参数，无需 Blender")
    scene.add_argument("--scene", type=Path, required=True)
    demo = sub.add_parser("demo", help="生成原创双语剖面示例，无需 Blender")
    demo.add_argument("--outdir", type=Path, default=Path("paper-figure-demo"))
    demo.add_argument("--require-renders", action="store_true", help="缺少正式视图时停止，不用矢量投影")
    lookup = sub.add_parser("catalog", help="列出设备、预渲染视图和可用部件 ID")
    lookup.add_argument("--device")
    lookup.add_argument("--view")
    for name in ("annotate", "compose", "render", "check"):
        cmd = sub.add_parser(name)
        if name == "check":
            data = cmd.add_mutually_exclusive_group(required=True)
            data.add_argument("--job", type=Path)
            data.add_argument("--bundle", type=Path, help="只读复核已交付目录")
        elif name == "compose":
            data = cmd.add_mutually_exclusive_group(required=True)
            data.add_argument("--job", type=Path)
            data.add_argument("--device", help="从设备名或 ID 快速生成单设备图")
            cmd.add_argument("--view", help="与 --device 配套，默认 standard")
            cmd.add_argument("--require-renders", action="store_true", help="每台设备都必须有正式预渲染视图")
        else:
            cmd.add_argument("--job", type=Path, required=True)
        if name in ("annotate", "compose", "render"):
            cmd.add_argument("--outdir", type=Path)
        if name == "render":
            cmd.add_argument("--blender", type=Path, help="可信的 Blender 可执行文件的绝对路径")
            cmd.add_argument("--threads", type=int, help="Blender 渲染线程数，默认最多 4 个")
            cmd.add_argument("--denoise", choices=("auto","bounded","bilateral","off"), default="auto",
                             help="新建插图的降噪方式。auto 优先使用 Blender 自带的 OIDN 2")
    from figure_auto import parser as auto_parser
    auto_parser(sub)
    a = parser.parse_args()
    try:
        if a.command == "auto":
            from figure_auto import auto
            result = auto(a)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["status"] in ("generated_pending_review", "inspection_only", "svg_only") else 2
        if a.command == "doctor":
            result = doctor(a.workspace.resolve(), a.blender, a.verify_assets)
        elif a.command == "audit":
            from studio_audit import audit
            result=audit(a)
            print(json.dumps(result,ensure_ascii=False,indent=2))
            return 2 if a.strict and result["status"]!="consistent" else 0
        elif a.command == "print-size":
            from studio_print import measure as print_sizes
            result = print_sizes(a)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 2 if a.strict and result["status"] != "within_limits" else 0
        elif a.command == "measure":
            from blueprint_measure import measure,inspect_detail
            from studio import propose
            if a.zoom is not None and a.crop is None:
                raise ValueError("--zoom 需要 --crop")
            if a.rows or a.columns or a.crop:
                info = inspect_detail(a.source,a.outdir,rows=a.rows,columns=a.columns,crop=a.crop,zoom=4 if a.zoom is None else a.zoom)
                result = {k:info[k] for k in ("size_px","source_sha256","crop","zoom","modified_pixels")}
                result.update(status="measurement_only",outdir=str(a.outdir),rows=len(info["rows"]),
                              columns=len(info["columns"]),files=["detail.json"]+(["detail.png"] if a.crop else []))
            else:
                sample = measure(a.source,a.outdir)
                from glyph_match import suggest
                sample["index_pairs"] = suggest(a.source,sample)
                result = propose(sample,a.outdir)
        elif a.command == "fit":
            from studio_fit import fit
            result=fit(a)
        elif a.command == "validate-blueprint":
            from studio_fit import read_job,references
            from studio_geometry import compile_scene
            plan = compile_scene(read_job(a.job,a.candidates))
            result = dict(status="checked",reference=references(plan,a.reference,a.side_reference),**plan.summary())
        elif a.command == "validate-scene":
            from scene_validation import inspect_scene
            result = inspect_scene(read_json(a.scene))
        elif a.command == "inspect":
            if importlib.util.find_spec("PIL") is None:
                raise ValueError("测量图片需要 Pillow，请用安装器返回的 Python，或准备离线依赖")
            from figure_inspect import inspect
            result = inspect(a.source.resolve(), a.outdir.absolute(), a.footer_lines)
        elif a.command == "compare":
            from figure_compare import compare as compare_images
            result = compare_images(a.bundle.resolve(), a.example)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["exact"] else 2
        elif a.command == "replay":
            from figure_replay import replay as repeat
            result = repeat(a.bundle, a.outdir, a.font, a.reference, a.side_reference)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["exact"] else 2
        elif a.command == "check" and a.bundle:
            from figure_bundle import verify
            result = verify(a.bundle)
        elif a.command == "catalog":
            result = catalog(a.device, a.view)
        elif a.command in ("demo", "compose"):
            from figure_compose import compose, demo_job
            if a.command == "demo":
                job, dest = demo_job(), a.outdir.resolve()
            elif a.device:
                job = single_device(a.device, a.view or "standard")
                dest = a.outdir.resolve() if a.outdir else Path.cwd()/(device_key(a.device)+"-output")
            else:
                if a.view:
                    raise ValueError("使用 --job 时请在 JSON 内指定 view")
                job = read_json(a.job)
                dest = a.outdir.resolve() if a.outdir else a.job.resolve().with_name(a.job.stem + "-output")
            if a.require_renders:
                if not isinstance(job, dict):
                    raise ValueError("组合任务应为 JSON 对象")
                job = dict(job, require_renders=True)
            result = compose(job, dest)
        elif a.command == "render":
            result = render(a.job.resolve(), a.outdir.resolve() if a.outdir else None, a.blender, a.threads, a.denoise)
        elif a.command == "annotate":
            job = a.job.resolve()
            edit = HERE / "figure_edit.py"
            if not edit.is_file():
                raise ValueError("当前副本缺少保真编辑模块")
            dest = a.outdir.resolve() if a.outdir else job.parent / (job.stem + "-output")
            if importlib.util.find_spec("PIL") is None:
                raise ValueError("保真标注需要 Pillow，请用安装器返回的 Python，或准备离线依赖")
            from figure_edit import process
            process(job, dest)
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
    except (OSError, ValueError, KeyError, TypeError, OverflowError, ImportError, RecursionError, MemoryError, RuntimeError, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    if a.command == "doctor" and a.verify_assets and (result["atlas"]["status"] not in ("verified","not_in_edition") or
            (result["edition"]=="draw" and not result["available"]["studio_cpu"])):
        return 2
    return {"pass": 0, "fail": 1, "pending": 2}[result["status"]] if a.command == "check" else 0

if __name__ == "__main__":
    sys.exit(main())
