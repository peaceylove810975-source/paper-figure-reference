"""Inspect actual local drawing capabilities and gate scientific figure delivery."""
import argparse
import base64
import binascii
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import re
import shutil
import struct
import subprocess
import sys
import xml.etree.ElementTree as ET

CHECKLIST = {
    "materials": "材质与证据一致；颜色或透明度是示意还是实验数据已说明",
    "structure": "逐项对照来源：部件、接口、管路流向、测点、剖面边界和比例",
    "occlusion": "在成稿尺寸检查关键部件、测点、流向和引线是否被遮挡",
    "annotation": "在成稿尺寸核对编号、引线终点、图例、单位和可读性",
    "rendering": "检查黑块、透明异常、锯齿、噪点、裁切及导出实际效果",
}
PNG = b"\x89PNG\r\n\x1a\n"

def executable(name):
    location = shutil.which(name)
    if not location:
        return {"status": "unavailable", "path": None}
    try:
        result = subprocess.run([location, "--version"], capture_output=True, text=True,
                                timeout=10, check=False, encoding="utf-8", errors="replace")
        first = (result.stdout or result.stderr).splitlines()
        return {"status": "available" if result.returncode == 0 else "failed",
                "path": location, "version": first[0] if first else None}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"status": "failed", "path": location, "reason": str(exc)}

def find_blender(blender_path=None, verify_startup=False):
    """Prefer a working local build. Only the caller may supply a binary path."""
    from setup_blender import candidate_paths, portable_candidate, smoke
    errors = []
    if blender_path is not None:
        requested = Path(blender_path)
        if (not requested.is_absolute() or requested.name.lower() not in {"blender", "blender.exe"}
                or not requested.is_file()):
            return {"status":"failed", "path":str(requested), "supports_workflow":False,
                    "reason":"--blender 必须是可信的 Blender 可执行文件绝对路径"}
        candidates = [requested]
    else:
        candidates = list(candidate_paths(None))
        try:
            cached = portable_candidate()
            if cached and cached not in candidates:
                candidates.append(cached)
        except (OSError, ValueError, TypeError, RecursionError) as exc:
            errors.append(str(exc))

    first = None
    for path in candidates:
        info = executable(str(path))
        match = re.match(r"^Blender (4\.[345]\.\d+)\b", info.get("version") or "")
        ok = info["status"] == "available" and bool(match)
        if ok and verify_startup:
            try:
                smoke(path, workflow=True)
            except (OSError, ValueError, subprocess.SubprocessError) as exc:
                ok = False
                info.update(status="failed", reason=str(exc))
        info["supports_workflow"] = ok
        info["verification"] = ("background_cycles" if verify_startup else "version") if ok else "failed"
        if ok:
            return info
        if first is None:
            first = info
        errors.append(info.get("reason") or info.get("version") or "Blender not usable")
    result = first or {"status":"unavailable", "path":None, "supports_workflow":False}
    if errors:
        result["issues"] = errors
    return result


def probe(intent, input_kind, blender_path=None):
    blender = find_blender(blender_path)
    inkscape = executable("inkscape")
    routes = {
        ("preserve", "raster"): "raster-overlay",
        ("preserve", "svg"): "manual-vector-edit-on-copy",
        ("rebuild", "layout"): "vector-apparatus",
    }
    route = routes.get((intent, input_kind))
    if (intent, input_kind) == ("rebuild", "scene"):
        route = "blender-rebuild" if blender["supports_workflow"] else "blocked-no-compatible-blender"
    return {
        "python": sys.version.split()[0], "blender": blender, "inkscape": inkscape,
        "pillow": importlib.util.find_spec("PIL") is not None,
        "model_vision": "unverified", "model_image_editing": "unverified",
        "route": route or "needs-compatible-input",
        "note": "按本机实际工具选路；无 Blender 不宣称完成三维渲染，无图像工具不宣称已看图。",
    }

def png_metrics(path, data):
    if len(data) < 33 or data[:8] != PNG or data[12:16] != b"IHDR":
        raise ValueError("不是有效的 PNG 文件头")
    width, height = struct.unpack(">II", data[16:24])
    if not width or not height:
        raise ValueError("PNG 尺寸无效")
    metrics = {"width": width, "height": height, "pixel_review": "not_checked"}
    if importlib.util.find_spec("PIL") is not None:
        from PIL import Image
        with Image.open(path) as im:
            im.verify()
        with Image.open(path) as im:
            im.load()
            rgba = im.convert("RGBA")
            # Evaluate what a reader sees against the standard light page.
            bg = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            shown = Image.alpha_composite(bg, rgba).convert("RGB")
            extrema = shown.getextrema()
            metrics["pixel_review"] = "decoded"
            metrics["flat"] = all(lo == hi for lo, hi in extrema)
    return metrics

def svg_metrics(data):
    root = ET.fromstring(data)
    if root.tag not in ("svg", "{http://www.w3.org/2000/svg}svg"):
        raise ValueError("文件根节点不是 SVG")
    box = root.get("viewBox")
    if not box and not (root.get("width") and root.get("height")):
        raise ValueError("SVG 没有声明画布尺寸")
    kinds = {node.tag.rsplit("}", 1)[-1] for node in root.iter()}
    return {"viewbox": box, "text_elements": sum(n.tag.rsplit("}", 1)[-1] == "text"
                                              for n in root.iter()),
            "has_graphics": bool(kinds & {"image", "path", "rect", "line", "polyline",
                                         "polygon", "circle", "ellipse", "use", "text"})}

def review(path, evidence, source=None):
    checks = []
    def add(key, status, reason):
        checks.append({"check": key, "status": status, "evidence": reason})
    metrics = {}
    try:
        data = path.read_bytes()
        metrics["sha256"] = hashlib.sha256(data).hexdigest()
        if path.suffix.lower() == ".png":
            metrics.update(png_metrics(path, data))
            flat = metrics.get("flat")
            add("file", "fail" if flat else "pass" if flat is False else "pending",
                "单色或透明画布" if flat else "PNG 像素已解码" if flat is False
                else "PNG 文件头有效，未做像素解码（缺少 Pillow）")
        elif path.suffix.lower() == ".svg":
            metrics.update(svg_metrics(data))
            add("file", "pass" if metrics["has_graphics"] else "fail",
                "SVG 已解析；仍需查看实际渲染" if metrics["has_graphics"] else "没有图形元素")
        else:
            raise ValueError("自动检查只支持导出的 SVG 和 PNG")
    except (OSError, ValueError, ET.ParseError, SyntaxError) as exc:
        add("file", "fail", str(exc))
    if source is not None:
        try:
            tree = ET.fromstring(path.read_bytes())
            node = next(n for n in tree.iter()
                        if n.tag.rsplit("}", 1)[-1] == "image" and n.get("id") == "source")
            href = node.get("{http://www.w3.org/1999/xlink}href") or node.get("href", "")
            header, encoded = href.split(",", 1)
            if header not in ("data:image/png;base64", "data:image/jpeg;base64"):
                raise ValueError("没有找到内嵌的原图数据")
            embedded = base64.b64decode(encoded, validate=True)
            original = source.read_bytes()
            digest = hashlib.sha256(original).hexdigest()
            metrics["original_sha256"] = digest
            changed = embedded != original
            add("original_bytes", "fail" if changed else "pass", "内嵌原图与指定文件不同" if changed else digest)
        except (OSError, ValueError, binascii.Error, ET.ParseError, StopIteration) as exc:
            add("original_bytes", "fail", str(exc) or "未找到指定原图层")
    if not isinstance(evidence, dict) or set(evidence) - (CHECKLIST.keys() | {"figure_sha256"}):
        raise ValueError("人工核验 JSON 只可使用已列出的五个检查项")
    for key, requirement in CHECKLIST.items():
        entry = evidence.get(key, {})
        if not isinstance(entry, dict):
            raise ValueError(f"无效核验记录: {key}")
        status = entry.get("status", "pending")
        reason = entry.get("evidence", "")
        if status not in ("pass", "fail", "pending") or not isinstance(reason, str):
            raise ValueError(f"无效核验记录: {key}")
        if status != "pending" and not reason.strip():
            raise ValueError(f"{key} 必须提供本图的依据，不能只填通过或失败")
        add(key, status, reason or requirement)
    if any(c["status"] != "pending" and c["check"] in CHECKLIST for c in checks):
        digest = metrics.get("sha256")
        if not digest or evidence.get("figure_sha256") != digest:
            add("review_version", "fail", "人工验收必须写入本次导出图的 SHA-256，不能沿用旧图验收")
    kinds = {check["status"] for check in checks}
    status = "fail" if "fail" in kinds else "pending" if "pending" in kinds else "pass"
    return {"figure": str(path), "status": status, "metrics": metrics, "checks": checks}

def labels_from_scene(scene, side=None):
    """Convert projected geometry to draft labels, not proof of visibility."""
    if scene.get("coordinate_origin") != "top-left":
        raise ValueError("只支持左上为原点的场景坐标")
    width, height = scene["width"], scene["height"]
    if not all(isinstance(d, int) and d > 0 for d in (width, height)):
        raise ValueError("场景像素尺寸无效")
    labels = []
    for part in scene["parts"]:
        if not part.get("label") or part.get("visibility", "visible") != "visible":
            continue
        x, y = part["anchor_px"]
        if not all(math.isfinite(n) for n in (x, y)) or not (0 < x < width and 0 < y < height) or part.get("in_frame") is False:
            raise ValueError(f"{part['id']} 的标注点超出画布，先调整相机或定位点")
        if len(part["id"]) > 40 or len(part["label"]) > 160:
            raise ValueError(f"{part['id']} 的编号或标注文字太长，请手工缩短")
        label = {"id": part["id"], "text": part["label"], "xy": [x / width, y / height]}
        if side:
            label["side"] = side
        labels.append(label)
    if not labels:
        raise ValueError("场景没有可标注的部件")
    if len(labels) > 80:
        raise ValueError("单幅图最多生成 80 条标注，请拆分或合并相关部件")
    return {"mode": "preserve", "labels": labels}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest="command", required=True)
    caps = subs.add_parser("probe")
    caps.add_argument("--intent", required=True, choices=["preserve", "rebuild"])
    caps.add_argument("--input", required=True, choices=["raster", "svg", "scene", "layout", "none"])
    labels = subs.add_parser("labels", help="从三维视图坐标生成待复核的标注草稿")
    labels.add_argument("scene", type=Path)
    labels.add_argument("--out", type=Path, required=True)
    labels.add_argument("--side", choices=["left", "right", "top", "bottom"])
    qa = subs.add_parser("qa")
    qa.add_argument("figure", type=Path)
    qa.add_argument("--source", type=Path, help="验证保真 SVG 内嵌原图与指定文件逐字节一致")
    qa.add_argument("--review", type=Path, help="五项人工回读结果及证据；缺失项保持 pending")
    args = parser.parse_args()
    try:
        if args.command == "probe":
            outcome = probe(args.intent, args.input)
        elif args.command == "labels":
            outcome = labels_from_scene(json.loads(args.scene.read_text(encoding="utf-8-sig")), args.side)
            with args.out.open("x", encoding="utf-8", newline="\n") as handle:
                json.dump(outcome, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
            outcome = {"draft": str(args.out), "label_count": len(outcome["labels"]),
                       "visibility": "not_tested", "note": "先看实际渲染，确认引线终点没有遮挡。"}
        else:
            evidence = json.loads(args.review.read_text(encoding="utf-8-sig")) if args.review else {}
            outcome = review(args.figure, evidence, args.source)
        print(json.dumps(outcome, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    if args.command == "qa":
        return {"pass": 0, "fail": 1, "pending": 2}[outcome["status"]]
    return 0

if __name__ == "__main__":
    sys.exit(main())
