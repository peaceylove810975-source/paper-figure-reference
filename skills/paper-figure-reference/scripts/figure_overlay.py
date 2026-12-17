#!/usr/bin/env python3
"""Non-destructive scientific callouts. No renderer, model or network is needed.

From the skill root:
 python scripts/figure_overlay.py --source INPUT.png --spec examples/overlay.json --out OUTPUT.svg
An adjacent OUTPUT.qa.json records the byte digest and review warnings. Coordinates
are fractions of the ORIGINAL image rectangle, top-left (0,0), bottom-right (1,1).
Scientific identities are supplied by the user; this script does not identify parts.
"""
import argparse
import base64
import hashlib
import json
import math
from pathlib import Path
import struct
import sys
import unicodedata
from xml.etree import ElementTree as ET
import zlib

SVG = "http://www.w3.org/2000/svg"
XLINK = "http://www.w3.org/1999/xlink"
ET.register_namespace("", SVG)
ET.register_namespace("xlink", XLINK)


def check(condition, message):
    if not condition:
        raise ValueError(message)


def display_orientation(exif):
    """Do not silently rotate coordinate systems according to image metadata."""
    if exif.startswith(b"Exif\0\0"):
        exif = exif[6:]
    check(exif[:2] in (b"II", b"MM") and len(exif) >= 8, "Invalid EXIF header")
    order = "little" if exif[:2] == b"II" else "big"

    def number(p, n):
        check(0 <= p and p+n <= len(exif), "Invalid EXIF offset")
        return int.from_bytes(exif[p:p+n], order)

    check(number(2, 2) == 42, "Unsupported EXIF header")
    pos = number(4, 4)
    for i in range(number(pos, 2)):
        p = pos + 2 + 12*i
        if number(p, 2) == 274:
            check(number(p+2, 2) == 3 and number(p+4, 4) == 1 and number(p+8, 2) == 1,
                  "EXIF orientation is not 1; supply an explicitly oriented, verified image")


def image_size(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        check(len(data) >= 33 and data[8:16] == b"\0\0\0\rIHDR", "Invalid PNG header")
        dims = struct.unpack_from(">II", data, 16)
        p = 8
        has_data = False
        while p < len(data):
            check(p + 12 <= len(data), "Truncated PNG chunk")
            n = struct.unpack_from(">I", data, p)[0]
            kind = data[p+4:p+8]
            check(p+12+n <= len(data), "Truncated PNG payload")
            check(zlib.crc32(data[p+4:p+8+n]) & 0xffffffff == struct.unpack_from(">I", data, p+8+n)[0],
                  "PNG checksum mismatch")
            if kind == b"eXIf":
                display_orientation(data[p+8:p+8+n])
            check(kind != b"acTL", "Animated PNG not supported; provide a reviewed still image")
            has_data |= kind == b"IDAT"
            p += n+12
            if kind == b"IEND":
                check(has_data and n == 0 and p == len(data), "Invalid PNG end")
                return "image/png", *dims
        raise ValueError("PNG missing IEND")
    if data[:2] == b"\xff\xd8":
        check(data.endswith(b"\xff\xd9"), "Truncated JPEG")
        p, dims = 2, None
        while p+3 < len(data):
            check(data[p] == 255, "Invalid JPEG marker")
            while p < len(data) and data[p] == 255:
                p += 1
            check(p+3 <= len(data), "Truncated JPEG marker")
            marker = data[p]
            p += 1
            n = int.from_bytes(data[p:p+2], "big")
            check(n >= 2 and p+n <= len(data), "Invalid JPEG segment")
            payload = data[p+2:p+n]
            if marker == 225 and payload[:6] == b"Exif\0\0":
                display_orientation(payload)
            if marker in (192, 193, 194):
                check(len(payload) >= 6, "Invalid JPEG dimensions")
                h, w = struct.unpack_from(">HH", payload, 1)
                dims = w, h
            if marker == 218:
                break
            p += n
        check(dims is not None, "Unsupported JPEG frame; use PNG or a baseline/progressive JPEG")
        return "image/jpeg", *dims
    raise ValueError("Source must be a still PNG or JPEG")


def label_text(value, maximum=160):
    check(isinstance(value, str) and 0 < len(value.strip()) <= maximum, "Empty or overlong text")
    check(all(c.isprintable() and ord(c) not in (0xfffe, 0xffff) for c in value), "Invalid character in label")
    return value.strip()


def norm(values, length):
    check(isinstance(values, list) and len(values) == length, f"Expected {length} normalized coordinates")
    check(all(type(v) in (int, float) and math.isfinite(v) and 0 <= v <= 1 for v in values),
          "Coordinates must be finite numbers in [0,1]")
    return values


def sub(parent, tag, attrs=None, text=None):
    node = ET.SubElement(parent, "{%s}%s" % (SVG, tag), attrs or {})
    node.text = text
    return node


def wrap(text, limit=37):
    lines, line, n = [], "", 0
    for char in text:
        width = 2 if unicodedata.east_asian_width(char) in "WF" else 1
        if n + width > limit:
            lines.append(line)
            line, n = "", 0
        line, n = line + char, n + width
    return lines + [line]


def orient(a, b, c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def intersects(a, b, c, d):
    if any(max(min(a[i], b[i]), min(c[i], d[i])) > min(max(a[i], b[i]), max(c[i], d[i]))+1e-8 for i in (0, 1)):
        return False
    return orient(a,b,c)*orient(a,b,d) <= 1e-8 and orient(c,d,a)*orient(c,d,b) <= 1e-8


def build(blob, spec):
    check(isinstance(spec, dict) and spec.get("mode") == "preserve", "mode must be preserve; reconstruction is a separate workflow")
    check(not (set(spec) - {"mode","title","labels","protected_rects"}), "Unknown top-level spec field")
    title = label_text(spec.get("title", "Source-preserving annotated figure"))
    records = spec.get("labels")
    check(isinstance(records, list) and len(records) <= 80, "labels must be an array of at most 80 items")
    mime, iw, ih = image_size(blob)
    check(iw > 0 and ih > 0, "Invalid source dimensions")
    # A uniform transform keeps the entire frame visible, including edge features.
    scale = min(800/iw, 650/ih)
    w, h = iw*scale, ih*scale
    records_out, seen = [], set()
    for i, record in enumerate(records, 1):
        check(isinstance(record, dict) and not(set(record)-{"id","text","xy","side"}), "Unknown label field")
        key = label_text(record.get("id", str(i)), 40)
        check(key not in seen, "Duplicate label id: "+key)
        seen.add(key)
        text = label_text(record.get("text"))
        x,y = norm(record.get("xy"),2)
        side = record.get("side", "left" if x < .5 else "right")
        check(side in ("left", "right", "top", "bottom"), "side must be left, right, top or bottom")
        records_out.append(dict(key=key, index=i, text=text, x=x, y=y, side=side))
    regions = spec.get("protected_rects", [])
    check(isinstance(regions, list) and len(regions) <= 100, "Invalid protected_rects")
    for r in regions:
        x0,y0,x1,y1 = norm(r,4)
        check(x0 < x1 and y0 < y1, "protected_rects require [left,top,right,bottom]")
    sides = ("left", "right", "top", "bottom")
    counts = {side: sum(r["side"] == side for r in records_out) for side in sides}
    inner_h = max(h, max(counts["left"], counts["right"])*42+16)
    inner_w = max(w, max(counts["top"], counts["bottom"])*42+16)
    left, top = 70, 70 if counts["top"] else 36
    sx, sy = left+(inner_w-w)/2, top+(inner_h-h)/2
    vw = max(2*left+inner_w, 480)
    foot_y = top+inner_h+(72 if counts["bottom"] else 32)
    # Numbered, keyed legend below the source; text is SVG text, not outlines.
    cols = 2 if vw >= 800 else 1
    legend = [wrap(r["text"], max(12, int((vw/cols-70)/11))) for r in records_out]
    heights = [max(len(t) for t in legend[k:k+cols])*23+15 for k in range(0,len(legend),cols)]
    vh = foot_y+16+sum(heights)+24
    f = lambda x: f"{x:.3f}".rstrip("0").rstrip(".")
    root = ET.Element("{%s}svg"%SVG, {"version":"1.1","width":f(vw),"height":f(vh),"viewBox":f"0 0 {f(vw)} {f(vh)}","font-family":"DejaVu Sans, Noto Sans CJK SC, sans-serif"})
    sub(root,"title",text=title)
    sha = hashlib.sha256(blob).hexdigest()
    sub(root,"desc",text="Original raster is embedded unmodified. Disable the callouts group to see the full source unobscured. Labels are editable and supplied by the author.")
    sub(root,"metadata",text=json.dumps({"sha256":sha,"source_px":[iw,ih],"coordinates":"normalized top-left origin","labels":records},ensure_ascii=False))
    sub(root,"rect",{"width":"100%","height":"100%","fill":"white","id":"page"})
    sub(root,"image",{"id":"source","x":f(sx),"y":f(sy),"width":f(w),"height":f(h),"preserveAspectRatio":"xMinYMin meet","{%s}href"%XLINK:"data:"+mime+";base64,"+base64.b64encode(blob).decode("ascii")})
    group = sub(root,"g",{"id":"callouts"})
    legend_group = sub(root,"g",{"id":"legend","fill":"#192431","font-size":"14"})
    paths, warnings = [], []
    for side in sides:
        horizontal = side in ("top", "bottom")
        coord = "x" if horizontal else "y"
        ordered = sorted((r for r in records_out if r["side"] == side),
                         key=lambda r: (r[coord], r["index"]))
        lower, upper = (left, left+inner_w) if horizontal else (top, top+inner_h)
        start, span = (sx, w) if horizontal else (sy, h)
        slots = []
        for r in ordered:
            slots.append(max(lower+16, start+span*r[coord], slots[-1]+40 if slots else 0))
        for i in range(len(slots)-1, -1, -1):
            slots[i] = min(slots[i], upper-16 if i+1 == len(slots) else slots[i+1]-40)
        for r, slot in zip(ordered, slots):
            sign = -1 if side in ("left", "top") else 1
            point = (sx+w*r["x"], sy+h*r["y"])
            if horizontal:
                edge = sy if side == "top" else sy+h
                cx, cy = slot, edge+sign*43
                pts = [point, (point[0],edge), (cx,cy-sign*15)]
            else:
                edge = sx if side == "left" else sx+w
                cx, cy = edge+sign*43, slot
                pts = [point, (edge,point[1]), (cx-sign*15,cy)]
            if pts[0]==pts[1]:
                del pts[1]
            paths.append((r,pts))
            callout = sub(group,"g",{"id":"label-"+str(r["index"])})
            sub(callout,"title",text=r["text"])
            sub(callout,"polyline",{"points":" ".join(f(x)+","+f(y) for x,y in pts),"fill":"none","stroke":"#27657a","stroke-width":"1.6"})
            sub(callout,"circle",{"cx":f(point[0]),"cy":f(point[1]),"r":"3","fill":"white","stroke":"#27657a","stroke-width":"1.6"})
            sub(callout,"circle",{"cx":f(cx),"cy":f(cy),"r":"13","fill":"white","stroke":"#27657a","stroke-width":"1.6"})
            sub(callout,"text",{"x":f(cx),"y":f(cy+4.5),"text-anchor":"middle","fill":"#142d39","font-size":"13"},str(r["index"]))
    for i,(r,pts) in enumerate(paths):
        for other,q in paths[:i]:
            if any(intersects(a,b,c,d) for a,b in zip(pts,pts[1:]) for c,d in zip(q,q[1:])):
                warnings.append({"type":"leaders_touch_or_cross","ids":[other["key"],r["key"]]})
            if math.dist(pts[0],q[0])<9:
                warnings.append({"type":"anchors_too_close","ids":[other["key"],r["key"]]})
        for j,(x0,y0,x1,y1) in enumerate(regions,1):
            x0,x1,y0,y1 = sx+w*x0,sx+w*x1,sy+h*y0,sy+h*y1
            box = [(x0,y0),(x1,y0),(x1,y1),(x0,y1),(x0,y0)]
            if (x0<=pts[0][0]<=x1 and y0<=pts[0][1]<=y1) or any(intersects(a,b,c,d) for a,b in zip(pts,pts[1:]) for c,d in zip(box,box[1:])):
                warnings.append({"type":"protected_region_touched","id":r["key"],"region":j})
    y = foot_y+12
    for j, row_h in enumerate(heights):
        for c,lines in enumerate(legend[j*cols:(j+1)*cols]):
            idx = j*cols+c
            x = 24+c*vw/cols
            sub(legend_group,"text",{"x":f(x),"y":f(y),"font-weight":"bold"},str(idx+1)+".")
            for k,line in enumerate(lines):
                sub(legend_group,"text",{"x":f(x+32),"y":f(y+23*k)},line)
        y += row_h
    report = {"mode":"preserve","mime":mime,"source_sha256":sha,"source_px":[iw,ih],"source_bbox_svg":[sx,sy,w,h],"label_count":len(records_out),"warnings":warnings,"review_required":["Confirm each user-supplied anchor and scientific name against source evidence.","Inspect final-size render for legibility, leader occlusion, and font availability. No automated check confirms scientific correctness."]}
    return ET.tostring(root, encoding="utf-8", xml_declaration=True), report


def main():
    parser=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    for flag,desc in (("--source","Local PNG or JPEG"),("--spec","Overlay specification JSON"),("--out","New editable SVG file")):
        parser.add_argument(flag, type=Path, required=True, help=desc)
    parser.add_argument("--report",type=Path,help="New JSON QA file; default: <out-stem>.qa.json")
    args=parser.parse_args()
    reportfile = args.report or args.out.with_suffix(".qa.json")
    try:
        check(args.out.suffix.lower()==".svg","Output must end in .svg")
        check(len({p.resolve() for p in (args.source,args.spec,args.out,reportfile)})==4,"Source, spec, SVG and QA paths must be distinct")
        for p in (args.out,reportfile):
            check(not p.exists() and not p.is_symlink(),"Output already exists: "+str(p))
            check(p.parent.is_dir(),"Create output directory first: "+str(p.parent))
        check(args.source.stat().st_size <= 64*1024*1024, "Image exceeds 64 MiB")
        svg, report=build(args.source.read_bytes(),json.loads(args.spec.read_text(encoding="utf-8-sig")))
        with args.out.open("xb") as dest:
            dest.write(svg)
        with reportfile.open("x",encoding="utf-8") as dest:
            json.dump(report,dest,ensure_ascii=False,indent=2)
            dest.write("\n")
        print(f"{args.out} | {reportfile} | {len(report['warnings'])} layout warning(s); manual review required")
    except (ValueError, OSError, TypeError, struct.error) as error:
        parser.exit(2,"error: "+str(error)+"\n")


if __name__=="__main__":
    main()
