#!/usr/bin/env python3
"""Create a full-view + enlarged detail SVG without changing the source image."""
import argparse
import base64
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from figure_overlay import SVG, XLINK, image_size, label_text, norm, sub

def compose(blob, spec):
    if not isinstance(spec, dict) or set(spec) - {"detail", "overview_label", "detail_label"}:
        raise ValueError("只接受 detail、overview_label 和 detail_label")
    x0, y0, x1, y1 = norm(spec["detail"], 4)
    if not (x1 > x0 and y1 > y0):
        raise ValueError("局部应为左上到右下的非空区域")
    mime, iw, ih = image_size(blob)
    overview_label = label_text(spec.get("overview_label", "A"), 30)
    detail_label = label_text(spec.get("detail_label", "B"), 30)
    ow, oh = min(600/iw, 440/ih)*iw, min(600/iw, 440/ih)*ih
    pixel_w, pixel_h = (x1-x0)*iw, (y1-y0)*ih
    zoom = min(340/pixel_w, 440/pixel_h)
    dx, dy = 28+ow+48, 42
    dw, dh = zoom*pixel_w, zoom*pixel_h
    if zoom <= ow/iw:
        raise ValueError("指定区域不足以放大；可缩小局部选择框")
    root = ET.Element("{%s}svg" % SVG, {"viewBox":f"0 0 {dx+dw+28:.3f} {80+max(oh,dh):.3f}",
                                       "font-family":"Noto Sans CJK SC, sans-serif"})
    defs = sub(root, "defs")
    sub(defs, "image", {"id":"source", "width":str(iw), "height":str(ih),
                        "{%s}href"%XLINK: f"data:{mime};base64,"+base64.b64encode(blob).decode("ascii")})
    clip = sub(defs, "clipPath", {"id":"detail-region"})
    sub(clip, "rect", {"x":str(dx), "y":str(dy), "width":str(dw), "height":str(dh)})
    d = {"source_sha256": hashlib.sha256(blob).hexdigest(), "source_px": [iw,ih],
         "detail_normalized": [x0,y0,x1,y1], "visual_magnification": zoom/(ow/iw),
         "note": "局部插图只是放大，未添加数据或以新增分辨率代替原始采样。"}
    sub(root, "metadata", text=json.dumps(d, ensure_ascii=False))
    sub(root, "rect", {"width":"100%", "height":"100%", "fill":"white"})
    sub(root, "use", {"{%s}href"%XLINK:"#source", "transform":f"translate(28 {dy}) scale({ow/iw})"})
    sub(root, "rect", {"x":str(28+ow*x0), "y":str(dy+oh*y0), "width":str((x1-x0)*ow),
                       "height":str((y1-y0)*oh), "fill":"none", "stroke":"#08708a",
                       "stroke-width":"2", "stroke-dasharray":"5 3"})
    group = sub(root, "g", {"clip-path":"url(#detail-region)"})
    sub(group, "use", {"{%s}href"%XLINK:"#source",
                       "transform":f"translate({dx-x0*iw*zoom} {dy-y0*ih*zoom}) scale({zoom})"})
    sub(root, "rect", {"x":str(dx), "y":str(dy), "width":str(dw), "height":str(dh),
                       "fill":"none", "stroke":"#08708a", "stroke-width":"2"})
    for cx, label in [(28, overview_label), (dx, detail_label)]:
        sub(root, "text", {"x":str(cx), "y":"28", "font-size":"18", "font-weight":"bold"}, label)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--spec", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    try:
        data = compose(a.source.read_bytes(), json.loads(a.spec.read_text(encoding="utf-8-sig")))
        with a.out.open("xb") as f:
            f.write(data)
    except (ValueError, OSError, KeyError) as exc:
        p.error(str(exc))

if __name__ == "__main__":
    main()
