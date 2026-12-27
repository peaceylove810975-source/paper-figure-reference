#!/usr/bin/env python3
"""Compose offline scientific diagrams from packaged views or the vector device library."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from compose_assets import coords, load_asset
from compose_type import Typography, fmt, render_png
from device_catalog import build
from figure_overlay import SVG, check, intersects, label_text, sub

PIPES = {"flow": "#087989", "return": "#3564a3", "heat": "#b75427", "signal": "#485769"}


def demo_job():
    """Read the same illustrative job that recipients can copy and edit."""
    example = Path(__file__).resolve().parents[1] / "examples" / "compose-cell.json"
    return json.loads(example.read_text(encoding="utf-8-sig"))


def fields(item, names):
    check(isinstance(item, dict), "预期 JSON 对象")
    extra = set(item) - set(names.split())
    check(not extra, "未知配置字段 " + ", ".join(sorted(extra)))


def sequence(items, name, minimum=0, maximum=80):
    check(isinstance(items, list) and minimum <= len(items) <= maximum,
          f"{name} 需包含 {minimum} 至 {maximum} 项")
    return items


def overlap(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def inside(p, box):
    return box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3]


def hits(a, b, box):
    l, t, r, d = box
    rect = [(l, t), (r, t), (r, d), (l, d), (l, t)]
    return inside(a, box) or any(intersects(a, b, c, e) for c, e in zip(rect, rect[1:]))


def points(path):
    return " ".join(f"{fmt(x)},{fmt(y)}" for x, y in path)


def rounded(values):
    return [round(v, 3) for v in values]


class Diagram:
    def __init__(self, job, *, local_view=None):
        self.local_view = local_view
        fields(job, "size language font_size devices labels links evidence require_renders")
        self.w, self.h = coords(job.get("size", [3200, 1920]), 2, "size")
        check(all(type(v) is int and 320 <= v <= 10000 for v in (self.w, self.h))
              and self.w * self.h <= 48_000_000, "画布要求每边 320 至 10000 像素，最多 4800 万像素")
        self.canvas = (0, 0, self.w, self.h)
        self.font_size = job.get("font_size", max(14, round(self.w / 46)))
        check(type(self.font_size) is int and 8 <= self.font_size <= 360, "font_size 应为 8 至 360 的整数")
        self.weight = self.font_size / 16
        self.warnings = []
        self.required = job.get("require_renders", False)
        check(type(self.required) is bool, "require_renders 应为布尔值")
        self.devices, self.assets, self.texts, self.paths = {}, {}, [], []
        self.parts, self.connections = [], []
        self.root = ET.Element(f"{{{SVG}}}svg", {"width": str(self.w), "height": str(self.h),
            "version": "1.1", "viewBox": f"0 0 {self.w} {self.h}"})
        sub(self.root, "desc", text=label_text(job.get("evidence", "Illustrative device composition."), 1000))
        sub(self.root, "rect", {"id": "paper", "width": "100%", "height": "100%", "fill": "#ffffff"})
        self.layers = {name: sub(self.root, "g", {"id": name}) for name in
                       ("devices", "pipes", "leaders", "points", "labels", "captions")}
        labels = sequence(job.get("labels", []), "labels")
        for item in labels:
            fields(item, "target side zh en at via")
        devices = sequence(job.get("devices"), "devices", 1, 24)
        captions = []
        for entry in devices:
            fields(entry, "id device view box caption")
            if "caption" in entry:
                fields(entry["caption"], "at zh en")
                captions.append(entry["caption"])
        self.type = Typography(job.get("language", "en"), self.font_size, labels + captions, self.warnings)
        for entry in devices:
            self.place(entry)
        for link in sequence(job.get("links", []), "links"):
            self.connect(link)
        self.annotate(labels)
        self.validate()

    def place(self, entry):
        name, key, view = entry.get("id"), entry.get("device"), entry.get("view", "standard")
        check(isinstance(name, str) and re.fullmatch("[A-Za-z][A-Za-z0-9_-]{0,63}", name)
              and name not in self.devices, "设备实例 ID 无效或重复")
        check(isinstance(key, str) and isinstance(view, str), "设备和视图需要字符串 ID")
        x, y, w, h = coords(entry.get("box"), 4, "box")
        check(w > 0 and h > 0 and inside((x, y), self.canvas) and inside((x + w, y + h), self.canvas),
              f"设备 {name} 布局越界或没有面积")
        if self.local_view is not None:
            asset, roles = self.local_view
            check((key, view) == (asset.key, asset.view), "本地场景与视图不匹配")
            self.assets[key, view] = asset
        elif (key, view) not in self.assets:
            asset = load_asset(key, view, self.required)
            if asset.kind == "vector_fallback":
                self.warnings.append(f"{key}/{view} 缺少预渲染，使用设备库矢量投影，遮挡和透明效果待复核")
            elif asset.alpha is None:
                self.warnings.append(f"{key}/{view} 缺少 Pillow，未核对透明边界和锚点像素")
            self.assets[key, view] = asset
        asset = self.assets[key, view]
        dx, dy, s = asset.draw(self.layers["devices"], name, (x, y, w, h))
        l, t, r, b = asset.bounds
        bounds = (dx + l * s, dy + t * s, dx + r * s, dy + b * s)
        for other, placed in self.devices.items():
            check(not overlap(bounds, placed["bounds"]), f"设备 {name} 与 {other} 的外接框重叠")
        if asset.kind == "prerender" and s > 1.01:
            self.warnings.append(f"{name} 位图放大至原像素的 {s:.2f} 倍，请核对印刷清晰度")
        self.devices[name] = {"asset": asset, "offset": (dx, dy), "scale": s, "bounds": bounds,
                              "roles": roles if self.local_view is not None else {p[0]: p[3] for p in build(key).parts}}
        if "caption" in entry:
            caption = entry["caption"]
            at = coords(caption.get("at", [x + w / 2, bounds[3] + self.font_size * 1.7]), 2, "caption.at")
            self.texts.append((name, self.type.draw(self.layers["captions"], caption, at, "middle", name)))

    def resolve(self, ref, port=False, side=None):
        check(isinstance(ref, str) and ref.count(".") == 1, "锚点使用 设备实例ID.部件ID")
        name, part = ref.split(".")
        check(name in self.devices, f"找不到设备 {name}")
        device = self.devices[name]
        check(part in device["roles"], f"找不到设备部件 {ref}")
        check(not port or device["roles"][part] == "port", f"请指定设备接口，{ref} 不属于端口")
        x, y = device["asset"].point(part, side)
        dx, dy = device["offset"]
        s = device["scale"]
        return name, (dx + s * x, dy + s * y)

    def stroke(self, group, path, ref, color, width, owners, dash=False):
        check(all(inside(p, (width / 2, width / 2, self.w - width / 2, self.h - width / 2))
                  for p in path), f"{ref} 线段越界")
        check(all(math.dist(a, b) >= 0.01 for a, b in zip(path, path[1:])), f"{ref} 线段长度为零")
        attrs = {"points": points(path), "fill": "none", "stroke-linecap": "round",
                 "stroke-linejoin": "round", "data-ref": ref}
        layer = sub(self.layers[group], "g", {"data-ref": ref})
        sub(layer, "polyline", dict(attrs, stroke="white", **{"stroke-width": fmt(width * 2.4)}))
        if dash:
            attrs["stroke-dasharray"] = f"{fmt(width * 3)} {fmt(width * 2)}"
        sub(layer, "polyline", dict(attrs, stroke=color, **{"stroke-width": fmt(width)}))
        self.paths.append((ref, path, owners))
        return layer

    def connect(self, link):
        fields(link, "from to via kind arrow")
        src, dst, kind = link.get("from"), link.get("to"), link.get("kind", "flow")
        left, a = self.resolve(src, True)
        right, b = self.resolve(dst, True)
        check(src != dst, "管线起止点不能相同")
        check(isinstance(kind, str) and kind in PIPES, "kind 应为 flow / heat / signal / return")
        arrow = link.get("arrow", True)
        check(type(arrow) is bool, "arrow 需为布尔值")
        if "via" in link:
            via = [coords(v, 2, "via") for v in sequence(link["via"], "via", maximum=24)]
        elif abs(a[1] - b[1]) < self.weight or abs(a[0] - b[0]) < self.weight:
            via = []
        elif abs(a[0] - b[0]) >= abs(a[1] - b[1]):
            mid = (a[0] + b[0]) / 2
            via = [(mid, a[1]), (mid, b[1])]
        else:
            mid = (a[1] + b[1]) / 2
            via = [(a[0], mid), (b[0], mid)]
        path = [a, *via, b]
        ref, width = src + " → " + dst, self.weight * 1.9
        layer = self.stroke("pipes", path, ref, PIPES[kind], width, {left, right}, kind == "signal")
        if arrow:
            length = math.dist(path[-2], b)
            check(length > width * 5, f"{ref} 末段过短，无法放置箭头")
            vx, vy = (b[0] - path[-2][0]) / length, (b[1] - path[-2][1]) / length
            cx, cy = b[0] - vx * width * 4.5, b[1] - vy * width * 4.5
            triangle = [b] + [(cx - k * vy * width * 1.85, cy + k * vx * width * 1.85)
                              for k in (-1, 1)]
            check(all(inside(p, self.canvas) for p in triangle), f"{ref} 箭头越界")
            sub(layer, "polygon", {"fill": PIPES[kind], "points": points(triangle)})
        self.connections.append({"from": src, "to": dst, "kind": kind, "arrow": arrow,
                                 "path": [rounded(v) for v in path]})

    def annotate(self, labels):
        tracks = defaultdict(list)
        seen = set()
        for item in labels:
            ref = item.get("target")
            name, anchor = self.resolve(ref)
            check(ref not in seen, f"标注目标重复 {ref}")
            seen.add(ref)
            l, _, r, _ = self.devices[name]["bounds"]
            side = item.get("side", "left" if anchor[0] < (l + r) / 2 else "right")
            check(side in ("left", "right"), "side 应为 left 或 right")
            _, anchor = self.resolve(ref, side=side)
            tracks[name, side].append((anchor, item))
        for (name, side), track in tracks.items():
            placed = self.devices[name]
            l, t, r, b = placed["bounds"]
            sign = 1 if side == "left" else -1
            x = (l if sign == 1 else r) - sign * self.font_size * 1.55
            if placed["asset"].kind == "prerender" and not placed["asset"].measured_bounds:
                x += sign * (r - l) * 0.18
            for i, (anchor, item) in enumerate(sorted(track, key=lambda z: z[0][1])):
                ref = item["target"]
                y = t + (b - t) * (0.5 if len(track) == 1 else 0.12 + 0.76 * i / (len(track) - 1))
                at = coords(item.get("at", [x, y]), 2, ref + ".at")
                alignment = "end" if sign == 1 else "start"
                box = self.type.draw(self.layers["labels"], item, at, alignment, ref)
                self.texts.append((ref, box))
                end = (at[0] + sign * self.font_size * 0.38, at[1])
                check(sign * (anchor[0] - end[0]) > self.weight * 4, f"{ref} 引线方向或空间不足")
                if "via" in item:
                    via = [coords(p, 2, "via") for p in sequence(item["via"], "via", maximum=12)]
                else:
                    via = [(end[0] + (anchor[0] - end[0]) * 0.32, end[1])]
                path = [end, *via, anchor]
                self.stroke("leaders", path, ref, "#2c5261", self.weight, {name})
                radius = self.weight * 3
                check(inside(anchor, (radius, radius, self.w - radius, self.h - radius)), f"{ref} 标记点越界")
                sub(self.layers["points"], "circle", {"cx": fmt(anchor[0]), "cy": fmt(anchor[1]),
                    "r": fmt(radius * 0.8), "stroke": "white", "stroke-width": fmt(self.weight),
                    "fill": "#006b74", "data-ref": ref})
                self.parts.append({"target": ref, "anchor": rounded(anchor), "side": side,
                                   "path": [rounded(v) for v in path]})

    def validate(self):
        for i, (ref, box) in enumerate(self.texts):
            check(inside(box[:2], self.canvas) and inside(box[2:], self.canvas), f"{ref} 文字越界")
            for other, rect in self.texts[:i]:
                check(not overlap(box, rect), f"{ref} 与 {other} 文字重叠")
            for name, placed in self.devices.items():
                if placed["asset"].measured_bounds or placed["asset"].kind == "vector_fallback":
                    check(not overlap(box, placed["bounds"]), f"{ref} 文字与设备 {name} 外接框重叠")
        for i, (ref, path, owners) in enumerate(self.paths):
            for j, (a, b) in enumerate(zip(path, path[1:])):
                for c, d in zip(path[:max(0, j - 1)], path[1:j]):
                    check(not intersects(a, b, c, d), f"{ref} 折线自交")
                for target, box in self.texts:
                    check(not hits(a, b, box), f"{ref} 线段穿过 {target} 文字")
                for name, placed in self.devices.items():
                    check(name in owners or not hits(a, b, placed["bounds"]), f"{ref} 穿过无关设备 {name}")
                for other, prev, _ in self.paths[:i]:
                    check(not any(intersects(a, b, c, d) for c, d in zip(prev, prev[1:])),
                          f"{ref} 与 {other} 线段相交，请调整 side、at 或 via")
        for i, part in enumerate(self.parts):
            check(all(math.dist(part["anchor"], other["anchor"]) > self.weight * 6
                      for other in self.parts[:i]), f"{part['target']} 标记点重叠")


def dump(path, obj):
    path.write_text(json.dumps(obj, ensure_ascii=False, allow_nan=False, indent=2) + "\n", encoding="utf-8")


def compose(job, outdir):
    """Publish a new bundle after checking the actual SVG and optional rendered PNG."""
    dest = Path(outdir)
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"请选择新的输出目录 {dest}")
    drawing = Diagram(job)
    dest.parent.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(prefix=".compose-", dir=dest.parent) as tmp:
        stage = Path(tmp) / "bundle"
        stage.mkdir()
        svg, png = stage / "figure.svg", stage / "figure.png"
        dump(stage / "job.json", job)
        ET.ElementTree(drawing.root).write(svg, encoding="utf-8", xml_declaration=True)
        doc = ET.parse(svg).getroot()
        actual = Counter((n.get("data-ref"), n.get("data-lang"), n.text)
                         for n in doc.iter(f"{{{SVG}}}text"))
        expected = Counter((v["ref"], v["lang"], v["text"]) for v in drawing.type.lines)
        check(actual == expected, "SVG 可编辑文字回读不一致")
        size = [drawing.w, drawing.h]
        rendering = render_png(svg, png, size, drawing.type, drawing.warnings)
        assets = []
        for name, placed in drawing.devices.items():
            asset = placed["asset"]
            assets.append({"id": name, "device": asset.key, "view": asset.view, "source": asset.kind,
                           "sha256": hashlib.sha256(asset.source).hexdigest(), "size": list(asset.size),
                           "canvas_bounds": rounded(placed["bounds"]), "scale": round(placed["scale"], 6)})
        fallback = sum(a["source"] == "vector_fallback" for a in assets)
        report = {"status": "pending", "size": size, "assets": assets, "fallback_count": fallback,
                  "warnings": drawing.warnings, "labels": drawing.parts, "links": drawing.connections,
                  "text": drawing.type.lines, "language": drawing.type.lang, "font": drawing.type.family,
                  "glyphs_checked": drawing.type.glyphs_verified, "render": rendering,
                  "layout": {"line_crossings": 0, "text_overlaps": 0, "out_of_canvas": 0},
                  "files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                            for p in (svg, png, stage / "job.json") if p.is_file()},
                  "review": ["逐一核对部件、测点、进出口、流向和剖面依据。",
                             "核对遮挡、翻译、色彩和最终印刷尺寸下的字体、线宽与清晰度。"]}
        dump(stage / "check.json", report)
        lines = ["# 组合图核验", "", "待人工复核。", "",
                 f"- 画布 {drawing.w} × {drawing.h}，{len(assets)} 台设备，{fallback} 台使用矢量回退。",
                 f"- 已检查 {len(drawing.parts)} 条引线、{len(drawing.connections)} 条管线和 "
                 f"{len(drawing.type.lines)} 行可编辑文字的布局。未发现线段交叉和文字框重叠。",
                 f"- 语言 {drawing.type.lang}，字体 {drawing.type.family}。"
                 + ("已检查字形覆盖。" if drawing.type.glyphs_verified else "字形覆盖待核。"),
                 "- " + ("已用 resvg-py 导出 PNG 并回读尺寸。" if png.is_file() else "仅导出 SVG。"),
                 "", "## 素材来源", ""]
        lines += [f"- {a['id']} · {a['device']}/{a['view']} · {a['source']}" for a in assets]
        lines += ["", "## 待核事项", ""] + ["- " + v for v in drawing.warnings + report["review"]]
        (stage / "check.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        if dest.exists() or dest.is_symlink():
            raise FileExistsError(dest)
        stage.rename(dest)
    return {"status": "composed_pending_review", "outdir": str(dest), "svg": str(dest / "figure.svg"),
            "png": str(dest / "figure.png") if rendering["renderer"] else None,
            "check": str(dest / "check.json"), "fallback_count": fallback, "warnings": drawing.warnings}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--job", type=Path, help="UTF-8 composition JSON")
    source.add_argument("--demo", action="store_true", help="Bilingual sectioned conductivity cell")
    parser.add_argument("--outdir", type=Path, required=True, help="New output directory")
    args = parser.parse_args()
    try:
        job = demo_job() if args.demo else json.loads(args.job.read_text(encoding="utf-8-sig"))
        print(json.dumps(compose(job, args.outdir), ensure_ascii=False, indent=2))
    except (OSError, ValueError, TypeError, OverflowError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
