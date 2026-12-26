"""Check the complete studio atlas and make public and review-only contact sheets.

Use with trusted source and the optional Pillow runtime. It opens only named
catalogue renders. Results contain no local file names outside the catalogue.
"""
import argparse
from collections import Counter
from functools import lru_cache
import hashlib
import io
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile

from PIL import Image, ImageDraw, ImageFont

SKILL = Path(__file__).resolve().parents[1] / "skills" / "paper-figure-reference"
sys.path.insert(0, str(SKILL / "scripts"))
import compose_assets
from device_catalog import GROUPS, INDEX, PRIORITY
from render_assets import recipe, recipe_sha256

BASE = ("standard", "side", "isometric")
DETAIL = ("section", "transparent", "exploded")
VIEWS = dict(zip(BASE + DETAIL, ("标准视图", "侧视图", "轴测图", "剖面图", "半透明图", "爆炸图")))
INK, TEAL, MUTED, RULE = "#153449", "#00726A", "#4A6777", "#CCDBE1"
FONT = SKILL / "assets" / "fonts" / "NotoSansCJKsc-Regular.otf"


@lru_cache(maxsize=12)
def font(size):
    return ImageFont.truetype(str(FONT), size)


def label(draw, x, y, string, size, color=INK, anchor="lm", bold=False):
    draw.text((x, y), string, anchor=anchor, fill=color, font=font(size),
              stroke_width=1 if bold else 0, stroke_fill=color)


def ensure(condition, message):
    if not condition:
        raise ValueError(message)


def inspect(device, view, root):
    """Exercise the actual importer and every selectable coordinate."""
    asset = compose_assets.load_asset(device, view, require_renders=True)
    name = device + "/" + view
    expected = (3200, 2560) if view == "section" else (1600, 1280)
    ensure(asset.size == expected, f"{name} should be {expected}")
    w, h = asset.size
    meta = json.loads((root / (name + ".json")).read_text(encoding="utf-8"))
    ensure(meta["renderer"] == "Cycles" and meta["name"] == INDEX[device][1], name + " provenance")
    ensure(re.fullmatch("[0-9a-f]{64}", meta["scene_sha256"]), name + " recipe")
    spec = recipe(device, view)
    ensure(meta["samples"] == spec["render"]["samples"], name + " wrong sample count")
    if view == "transparent" and meta["denoise"] == "bounded":
        ensure(meta.get("coverage") == "Cycles primary transmission", name + " missing coverage pass")
    ensure(meta["scene_sha256"] == recipe_sha256(spec, meta["denoise"], meta["studio"]),
           name + " scene changed since Blender ran, render the affected view again")
    with Image.open(io.BytesIO(asset.source)) as img:
        ensure(img.mode == "RGBA", name + " mode")
        img.load()
        ensure(not img.getexif(), name + " unexpected EXIF")
        for key, value in img.text.items():
            ensure(not re.search(r"(?i)([a-z]:[\\/]|/(users|home)/|\\users\\)", value),
                   name + " unexpected path in PNG " + key)
    x, y, r, b = asset.bounds
    ensure(min(x, y, w-r, h-b) >= 3, name + " possible clipping")
    ensure(max((r-x)/w, (b-y)/h) >= 0.70, name + " subject too small")
    ensure(asset.anchors, name + " no visible part")
    for part in asset.anchors:
        asset.point(part)
    for part, side in asset.shell_edges:
        asset.point(part, side)
    visible = 1 - asset.alpha.histogram()[0] / (w * h)
    ensure(.002 < visible < .96, name + " foreground coverage")
    return {"id": name, "sha256": hashlib.sha256(asset.source).hexdigest(),
            "anchors": len(asset.anchors), "side_anchors": len(asset.shell_edges),
            "foreground": round(visible, 5), "bounds": list(asset.bounds),
            "samples": meta["samples"], "render": meta["renderer"], "studio": meta["studio"],
            "blender": meta["blender_version"], "denoise": meta["denoise"],
            "coverage": meta.get("coverage"),
            "scene_sha256": meta["scene_sha256"]}


def audit(root, out, partial=False):
    compose_assets.ASSETS = root.parent
    ensure(root.name == "renders", "expected path ending with renders")
    items = [(device, view) for device in INDEX for view in BASE + (DETAIL if device in PRIORITY else ())]
    expect = {device+"/"+view+suffix for device, view in items for suffix in (".json", ".png")}
    present = {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}
    unexpected = present - expect
    ensure(not unexpected, f"unexpected atlas files {sorted(unexpected)[:5]}")
    errors, rows = [], []
    for device, view in items:
        if partial and not (root / device / (view+".json")).is_file():
            continue
        try:
            rows.append(inspect(device, view, root))
        except Exception as exc:
            errors.append(f"{device}/{view} {exc}")
    hashes = Counter(x["sha256"] for x in rows)
    duplicates = [x["id"] for x in rows if hashes[x["sha256"]] > 1]
    if duplicates:
        errors.append("repeated PNG " + ", ".join(duplicates))
    totals = {"checked": len(rows), "expected": len(items), "distinct": len(hashes),
              "anchors": sum(x["anchors"] for x in rows),
              "side_anchors": sum(x["side_anchors"] for x in rows),
              "missing_files": len(expect-present), "error_count": len(errors)}
    report = {"summary": totals, "errors": errors, "images": rows}
    (out / "audit.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps(totals), flush=True)
    ensure(not errors, "\n".join(errors[:10]))
    ensure(partial or (len(rows) == len(items) == 216 and present == expect), "incomplete atlas")
    return rows


def record_bounds(root, rows):
    """Keep layout identical without requiring the recipient to decode PNGs."""
    for row in rows:
        path = root / (row["id"] + ".json")
        ensure(not path.is_symlink() and not path.parent.is_symlink(), "symlink in assets")
        data = json.loads(path.read_text(encoding="utf-8"))
        ensure(data["sha256"] == row["sha256"], "asset changed during audit")
        if data.get("bounds_px") == row["bounds"]:
            continue
        data["bounds_px"] = row["bounds"]
        with NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
            tmp.write((json.dumps(data, ensure_ascii=False, indent=2)+"\n").encode("utf-8"))
        Path(tmp.name).replace(path)


def paste(dest, root, device, view, box):
    x, y, w, h = box
    with Image.open(root / device / (view+".png")) as src:
        tile = src.crop(src.getbbox())
        tile.thumbnail((w, h), Image.Resampling.LANCZOS)
        dest.paste(tile, (x+(w-tile.width)//2, y+(h-tile.height)//2), tile)


def page(w, h, title, index, subtitle):
    img = Image.new("RGB", (w, h), "white")
    pen = ImageDraw.Draw(img)
    label(pen, 64, 67, title, 53, bold=True)
    label(pen, 65, 133, subtitle, 26, MUTED)
    label(pen, w-64, 75, index, 34, TEAL, "rm", True)
    pen.line((64, 187, w-64, 187), fill=INK, width=4)
    return img, pen


def all_devices(root, out, view):
    dw, rh = 353, 322
    w, h = 370+6*dw, 200+10*rh+48
    img, pen = page(w, h, "科研装置图谱", "60 种设备   /   "+VIEWS[view],
                    "按用途分组　·　名称下方为设备 ID　·　各图独立缩放，尺寸不作比较")
    for i, (group, data) in enumerate(GROUPS):
        top = 198+i*rh
        label(pen, 65, top+94, f"{i+1:02}", 28, TEAL, bold=True)
        label(pen, 65, top+152, group, 32, bold=True)
        for j, pair in enumerate(data.split()):
            device, name = pair.split(":")
            left = 306+j*dw
            paste(img, root, device, view, (left+20, top+14, dw-40, 195))
            label(pen, left+dw//2, top+246, name, 30, anchor="mm")
            label(pen, left+dw//2, top+284, device, 22, MUTED, "mm")
        pen.line((64, top+rh-3, w-64, top+rh-3), fill=RULE, width=2)
    if view == "standard":
        img.save(out/"atlas-60.png")
    img.save(out/("devices.jpg" if view == "standard" else view+".jpg"), quality=94, subsampling=0)


def view_guide(root, out, keys, views, filename, title, sub):
    n = len(views)
    dw, rh = (395, 395) if n == 6 else (475, 325)
    w, h = 393+n*dw, 320+len(keys)*rh+44
    img, pen = page(w, h, title, f"{len(keys)} 种设备   /   {n} 个视图", sub)
    for j, view in enumerate(views):
        x = 329+dw*j+dw//2
        label(pen, x, 231, VIEWS[view], 33, TEAL, "mm", True)
        label(pen, x, 274, view, 24, MUTED, "mm")
    pen.line((64, 316, w-64, 316), fill=RULE, width=2)
    for i, key in enumerate(keys):
        top = 320+i*rh
        label(pen, 64, top+rh//2-25, INDEX[key][1], 30, bold=True)
        label(pen, 64, top+rh//2+22, key, 24, MUTED)
        for j, view in enumerate(views):
            paste(img, root, key, view, (345+dw*j, top+25, dw-32, rh-50))
        pen.line((64, top+rh-3, w-64, top+rh-3), fill=RULE, width=2)
    img.save(out/filename, quality=94, subsampling=0)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--renders", type=Path, default=SKILL/"assets"/"renders")
    parser.add_argument("--partial", action="store_true", help="validate available assets only, without publishing sheets")
    parser.add_argument("--record-bounds", action="store_true",
                        help="save verified alpha extents in render metadata for stdlib-only clients")
    args = parser.parse_args()
    root, out = args.renders.resolve(), args.outdir.resolve()
    ensure(out != root and root not in out.parents, "output inside atlas")
    out.mkdir(parents=True, exist_ok=False)
    rows = audit(root, out, args.partial)
    if args.record_bounds:
        record_bounds(root, rows)
    if args.partial:
        return
    for view in BASE:
        all_devices(root, out, view)
    keys = [d for d in INDEX if d in PRIORITY]
    view_guide(root, out, ["conductivity", "tube_furnace", "stirred", "plate_hx"], BASE+DETAIL,
               "views.jpg", "同一设备的六种视图", "通用示意模型　·　每个视图可独立标注　·　结构需按实际装置核对")
    view_guide(root, out, keys, DETAIL, "detail.jpg", "十二种设备的扩展视图", "逐项检查内部结构、轮廓和爆炸方向")


if __name__ == "__main__":
    main()
