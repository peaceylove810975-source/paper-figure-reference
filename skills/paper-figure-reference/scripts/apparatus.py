"""Find local apparatus symbols and assemble editable SVG diagrams using named ports."""
import argparse
import json
import math
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1] / "references" / "装置绘图"
NS = "http://www.w3.org/2000/svg"
ET.register_namespace("", NS)
COLORS = {"flow": "#183A50", "return": "#007F83", "heat": "#B75B21", "signal": "#647689"}


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def tag(parent, name, **attrs):
    return ET.SubElement(parent, f"{{{NS}}}{name}", {k.replace("_", "-"): str(v) for k, v in attrs.items()})


def number(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v):
        raise ValueError(f"坐标或尺寸必须是有限数值，收到 {v!r}")
    return v


def point(xy):
    x, y = xy
    return number(x), number(y)


def route(layer, name, kind, pts, arrow):
    color = COLORS[kind]
    parts = []
    for xy in pts:
        if not parts or parts[-1] != xy:
            parts.append(xy)
    if len(parts) < 2:
        raise ValueError(f"{name} 的起点与终点重合")
    for a, b in zip(parts, parts[1:]):
        if not (math.isclose(a[0], b[0], abs_tol=1e-7) or math.isclose(a[1], b[1], abs_tol=1e-7)):
            raise ValueError(f"{name} 的 {a} 至 {b} 不是正交折线，请补充 via 转折点")
    g = tag(layer, "g", id=name)
    shape = "M" + " L".join(f"{x:g} {y:g}" for x, y in parts)
    attrs = {"stroke_dasharray": "8 6"} if kind == "signal" else {}
    tag(g, "path", d=shape, stroke=color, stroke_width=3, fill="none", stroke_linejoin="round", **attrs)
    if arrow:
        a, b = parts[-2:]
        if math.dist(a, b) < 12:
            raise ValueError(f"{name} 末段过短，箭头至少需要 12 个画板单位")
        angle = math.degrees(math.atan2(b[1]-a[1], b[0]-a[0]))
        tag(g, "path", d="M0 0L-13 -6V6Z", fill=color, transform=f"translate({b[0]} {b[1]}) rotate({angle})")


def compose(spec, catalog):
    width, height = point(spec["size"])
    if min(width, height) <= 0:
        raise ValueError("画板尺寸必须为正")
    root = ET.Element(f"{{{NS}}}svg", {"viewBox": f"0 0 {width} {height}", "width": str(width), "height": str(height)})
    tag(root, "title").text = spec.get("title", "科研装置示意图")
    if spec.get("white", True):
        tag(root, "rect", width=width, height=height, fill="#FFFFFF")
    pipes = tag(root, "g", id="connections")
    devices = tag(root, "g", id="equipment")
    labels = tag(root, "g", id="annotations", font_family="Arial, Microsoft YaHei, sans-serif", fill="#183A50")
    ports = {}
    ids = set()
    for item in spec["devices"]:
        uid = item["id"]
        if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]*", uid) or uid in ids:
            raise ValueError(f"设备编号不合法或重复 {uid}")
        ids.add(uid)
        device = catalog[item["asset"]]
        x, y = point(item["at"])
        scale = number(item.get("scale", 1))
        if scale <= 0 or min(x, y) < 0 or x+160*scale > width or y+160*scale > height:
            raise ValueError(f"{uid} 已超出画板或比例无效")
        group = tag(devices, "g", id="device-" + uid, transform=f"translate({x} {y}) scale({scale})")
        tag(group, "title").text = uid + " " + device["name"]
        source = ET.parse(ROOT / device["file"]).getroot().find(f"{{{NS}}}g")
        for node in source.iter():
            if node.get("id"):
                node.set("id", uid + "__" + node.get("id"))
        group.append(source)
        for key, (px, py) in device["ports"].items():
            ports[f"{uid}.{key}"] = (x + scale*px, y + scale*py)

    def locate(v):
        xy = ports[v] if isinstance(v, str) else point(v)
        if not (0 <= xy[0] <= width and 0 <= xy[1] <= height):
            raise ValueError(f"{xy} 位于画板之外")
        return xy

    for i, link in enumerate(spec.get("links", []), 1):
        start, end = locate(link["from"]), locate(link["to"])
        via = link.get("via")
        if via is None:
            via = [[end[0], start[1]]]
        pts = [start, *(locate(v) for v in via), end]
        route(pipes, f"line-{i}", link.get("kind", "flow"), pts, link.get("arrow", True))
    for i, item in enumerate(spec.get("labels", []), 1):
        x, y = locate(item["at"])
        tag(labels, "text", id=f"text-{i}", x=x, y=y, text_anchor=item.get("anchor", "middle"),
            font_size=number(item.get("size", 22)), font_weight=item.get("weight", 400),
            fill=COLORS[item.get("kind", "flow")]).text = item["text"]
    ET.indent(root, space="  ")
    return ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n"


def main():
    parser = argparse.ArgumentParser(description="检索设备素材，或使用布局文件组装可编辑 SVG。")
    parser.add_argument("keyword", nargs="?", help="设备编号、中英文名称、类别或关键词")
    parser.add_argument("--layout", type=Path, help="按 JSON 布局组装设备")
    parser.add_argument("--out", type=Path, help="保存为新的 .svg 文件。单件导出时用唯一设备编号或名称")
    args = parser.parse_args()
    if args.keyword and args.layout:
        parser.error("单件检索和布局组装请分开运行")
    rows = read_json(ROOT / "设备索引.json")
    try:
        if args.layout:
            if args.out is None:
                parser.error("请用 --out 指定要生成的 SVG")
            data = compose(read_json(args.layout), {r["id"]: r for r in rows})
        else:
            word = (args.keyword or "").strip().casefold()
            hits = [r for r in rows if word in (r["code"], r["id"], r["name"], r["en"].casefold())]
            if not hits:
                hits = [r for r in rows if word in " ".join([r["name"], r["en"], r["category"], r["id"], *r["keywords"]]).casefold()]
            if not hits:
                parser.error("没有匹配设备，可省略关键词查看完整清单")
            if args.out is None:
                for r in hits:
                    print(r["code"], r["name"], r["id"], "接口", json.dumps(r["ports"], ensure_ascii=False))
                    print(ROOT / r["file"])
                return
            if len(hits) != 1:
                parser.error("匹配多件设备，请用两位编号或唯一英文标识导出")
            data = (ROOT / hits[0]["file"]).read_bytes()
        if args.out.suffix.lower() != ".svg":
            parser.error("输出文件扩展名须为 .svg")
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with args.out.open("xb") as stream:
            stream.write(data)
        print(args.out.resolve())
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        parser.error(f"请检查文件、设备标识、端口和布局参数。{exc}")


if __name__ == "__main__":
    main()
