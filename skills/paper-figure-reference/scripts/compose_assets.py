"""Resolve a packaged device view, or project the public vector mesh offline."""
import base64
from dataclasses import dataclass
import hashlib
import io
import json
import math
from pathlib import Path
from xml.etree import ElementTree as ET

import device_library
from figure_overlay import SVG, XLINK, check, image_size, sub

ASSETS = Path(__file__).resolve().parents[1] / "assets"
STYLES = {"standard": "material", "side": "flat", "section": "section",
          "isometric": "isometric", "transparent": "transparent", "exploded": "exploded"}


def number(x):
    return type(x) in (int, float) and math.isfinite(x)


def coords(value, n, name):
    check(isinstance(value, list) and len(value) == n and all(number(v) for v in value),
          f"{name} 需要 {n} 个有限坐标")
    return value


@dataclass
class Asset:
    key: str
    view: str
    size: tuple
    bounds: tuple
    anchors: dict
    source: bytes
    polygons: list = None
    alpha: object = None
    shell_edges: dict = None
    measured_bounds: bool = False

    @property
    def kind(self):
        return "vector_fallback" if self.polygons is not None else "prerender"

    def draw(self, parent, instance, box):
        x, y, w, h = box
        scale = min(w / self.size[0], h / self.size[1])
        dx, dy = x + (w - scale * self.size[0]) / 2, y + (h - scale * self.size[1]) / 2
        group = sub(parent, "g", {"id": "device-" + instance, "data-device": self.key,
                     "data-view": self.view, "data-source": self.kind,
                     "transform": f"translate({dx:.6f} {dy:.6f}) scale({scale:.9f})"})
        if self.polygons is None:
            sub(group, "image", {"width": str(self.size[0]), "height": str(self.size[1]),
                                 f"{{{XLINK}}}href": "data:image/png;base64," +
                                 base64.b64encode(self.source).decode("ascii")})
        else:
            group.extend(self.polygons)
        return dx, dy, scale

    def point(self, part, side=None):
        check(part in self.anchors, f"{self.key}/{self.view} 中没有可见部件 {part}，请核对部件或更换视图")
        x, y = (self.shell_edges or {}).get((part,side),self.anchors[part])
        if self.alpha is not None:
            check(self.alpha.getpixel((int(x), int(y))) > 0,
                  f"{self.key}/{self.view} 的 {part} 锚点落在全透明区")
        return x, y


def vector_anchors(polygons, width, height, shells):
    """Scan-convert the library's painter order. Choose an interior pixel, never a hidden centroid."""
    grid = [[None] * width for _ in range(height)]
    for poly in polygons:
        vertices = [tuple(map(float, p.split(","))) for p in poly.get("points").split()]
        edges = list(zip(vertices, vertices[1:] + vertices[:1]))
        ys = [v[1] for v in vertices]
        for y in range(max(0, int(min(ys))), min(height, math.ceil(max(ys)))):
            row = y + 0.5
            xs = sorted(ax + (row - ay) * (bx - ax) / (by - ay)
                        for (ax, ay), (bx, by) in edges if (ay <= row) != (by <= row))
            for a, b in zip(xs[::2], xs[1::2]):
                left, right = max(0, math.ceil(a - 0.5)), min(width, math.ceil(b - 0.5))
                if right > left:
                    grid[y][left:right] = [poly.get("data-part")] * (right - left)

    # Score both distance to the part's outline and proximity to its visible center.
    spans, stats = [], {}
    for y, row in enumerate(grid):
        x = 0
        while x < width:
            key, left = row[x], x
            x += 1
            while x < width and row[x] == key:
                x += 1
            if key is not None:
                spans.append((key, left, x, y))
                a, b, c, d = stats.get(key, (left, y, x, y + 1))
                stats[key] = min(a, left), b, max(c, x), y + 1
    check(stats, "设备投影没有可见面")
    best, edges = {}, {}
    for key, l, r, y in spans:
        x = (l + r) // 2
        clearance = min(x - l, r - x - 1, y, height - 1 - y, 40)
        for k in range(1, clearance + 1):
            if grid[y - k][x] != key or grid[y + k][x] != key:
                clearance = k - 1
                break
        a, b, c, d = stats[key]
        score = clearance - 0.035 * math.hypot(x - (a + c) / 2, y - (b + d) / 2)
        if key not in best or score > best[key][0]:
            best[key] = score, (x + 0.5, y + 0.5)
        # A cut shell also has a rear inner face. Prefer the visible side wall
        # near a label over a long leader across the cutaway's central contents.
        if key in shells:
            for side, edge in (("left", a), ("right", c)):
                value = min(clearance, 10) - 0.2 * abs(x - edge) - 0.045 * abs(y - (b + d) / 2)
                if (key, side) not in edges or value > edges[key, side][0]:
                    edges[key, side] = value, (x + 0.5, y + 0.5)
    left, top, right, bottom = zip(*stats.values())
    bounds = (min(left), min(top), max(right), max(bottom))
    return bounds, {k: v[1] for k, v in best.items()}, {k: v[1] for k, v in edges.items()}


def load_asset(key, view, require_renders=False):
    check(isinstance(key, str) and key in device_library.INDEX, f"未知设备 {key}")
    check(isinstance(view, str) and view in STYLES, f"未知视图 {view}")
    base = ASSETS / "renders" / key
    png, meta = base / (view + ".png"), base / (view + ".json")
    if not png.exists() and not meta.exists():
        check(not require_renders, f"缺少预渲染素材 {key}/{view}")
        cfg = device_library.scene(key, style=STYLES[view])
        source = device_library.svg(cfg, key)
        doc = ET.fromstring(source)
        _, _, width, height = map(int, doc.get("viewBox").split())
        polygons = doc.findall(f"{{{SVG}}}polygon")
        shells = {part["id"] for part in cfg["parts"] if part["role"] == "shell"}
        bounds, anchors, edges = vector_anchors(polygons, width, height, shells)
        return Asset(key, view, (width, height), bounds, anchors, source, polygons=polygons,
                     shell_edges=edges)

    check(png.is_file() and meta.is_file(), f"预渲染素材 {key}/{view} 不完整，PNG 与 JSON 需成对提供")
    check(png.stat().st_size <= 64 * 1024 * 1024, f"{key}/{view} 素材超过 64 MiB")
    source = png.read_bytes()
    data = json.loads(meta.read_text(encoding="utf-8-sig"))
    check(isinstance(data, dict), "素材元数据应为 JSON 对象")
    names = [data[k] for k in ("device", "device_id") if k in data]
    check(names and all(name == key for name in names) and data.get("view") == view,
          f"{key}/{view} 素材标识和目录不符")
    mime, w, h = image_size(source)
    check(mime == "image/png" and 0 < w * h <= 48_000_000 and
          (data.get("width"), data.get("height")) == (w, h), f"{key}/{view} 素材尺寸不符")
    check(source[25] in (4, 6) or b"tRNS" in source, f"{key}/{view} 需要带透明背景的 PNG")
    digest = hashlib.sha256(source).hexdigest()
    declared = [data[k] for k in ("sha256", "png_sha256") if k in data]
    check(declared, f"{key}/{view} 元数据缺少 PNG 摘要 sha256")
    check(all(isinstance(d, str) and d.lower() == digest for d in declared),
          f"{key}/{view} PNG 摘要不匹配")
    check(isinstance(data.get("parts"), list), f"{key}/{view} 缺少部件列表")
    anchors, known, edges = {}, set(), {}
    for part in data["parts"]:
        check(isinstance(part, dict) and isinstance(part.get("id"), str) and part["id"]
              and part["id"] not in known, f"{key}/{view} 部件 ID 无效或重复")
        name = part["id"]
        known.add(name)
        if part.get("visibility") == "visible":
            x, y = coords(part.get("anchor_px"), 2, name + ".anchor_px")
            check(0 <= x < w and 0 <= y < h, f"{key}/{view} 的 {name} 锚点越界")
            anchors[name] = (x, y)
            sides = part.get("side_anchors_px", {})
            check(isinstance(sides, dict) and set(sides) <= {"left","right"}, "无效的侧面锚点")
            for side,value in sides.items():
                x,y = coords(value, 2, name + ".side_anchors_px")
                check(0 <= x < w and 0 <= y < h, f"{name} 的侧面锚点越界")
                edges[name,side] = (x,y)
    bounds, alpha = (0, 0, w, h), None
    recorded = "bounds_px" in data
    if recorded:
        box = coords(data["bounds_px"], 4, "bounds_px")
        check(all(type(v) is int for v in box) and 0 <= box[0] < box[2] <= w and
              0 <= box[1] < box[3] <= h, f"{key}/{view} 前景边界无效")
        bounds = tuple(box)
        for x, y in (*anchors.values(), *edges.values()):
            check(bounds[0] <= x < bounds[2] and bounds[1] <= y < bounds[3],
                  f"{key}/{view} 锚点落在前景边界外")
    try:
        from PIL import Image
    except ImportError:
        pass
    else:
        with Image.open(io.BytesIO(source)) as image:
            alpha = image.convert("RGBA").getchannel("A")
            actual = alpha.getbbox()
            check(not recorded or bounds == actual, f"{key}/{view} 前景边界与 PNG 不符")
            bounds = actual
            check(bounds is not None and alpha.getextrema()[0] == 0,
                  f"{key}/{view} 未检测到前景或透明背景")
    return Asset(key, view, (w, h), bounds, anchors, source, alpha=alpha, shell_edges=edges,
                 measured_bounds=recorded or alpha is not None)
