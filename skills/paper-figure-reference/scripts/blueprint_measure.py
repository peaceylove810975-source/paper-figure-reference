#!/usr/bin/env python3
"""Read-only image measurements for reviewing apparatus drawings. No OCR or part labels."""
import argparse
import base64
from collections import Counter, defaultdict
from io import BytesIO
import math
from pathlib import Path
import re
from statistics import median
import sys
from tempfile import TemporaryDirectory
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops, ImageDraw, ImageFilter

if __name__ == "__main__" and str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from figure_edit import count_nonzero, dump, integer, load_raster, rect, source_name
from figure_overlay import SVG, XLINK, check, sub
from leader_measure import review_sheet, trace_leaders


def _fresh(out):
    check(not out.exists() and not out.is_symlink(), "输出目录已存在，请另选新目录")


def _rgb(image):
    white = Image.new("RGB", image.size, "white")
    white.paste(image, mask=image.getchannel("A"))
    return white


def _threshold(mask, low):
    return mask.point([255 if v >= low else 0 for v in range(256)])


def _range(image):
    r, g, b = image.split()
    return (ImageChops.darker(ImageChops.darker(r, g), b),
            ImageChops.lighter(ImageChops.lighter(r, g), b))


def _opening(mask, radius):
    # Two box sums give an O(pixels) binary opening, even on a large page.
    shrink = _threshold(mask.filter(ImageFilter.BoxBlur(radius)), 242)
    return _threshold(shrink.filter(ImageFilter.BoxBlur(radius)), 1)


class _ComplexImage(Exception):
    """Bound the number of records for noisy or patterned input."""


def _regions(mask):
    """Return (area, half-open box, horizontal spans) using 8-connectivity."""
    data = mask.tobytes()
    spans, roots, previous = [], [], []

    def root(i):
        while roots[i] != i:
            roots[i] = roots[roots[i]]
            i = roots[i]
        return i

    w = mask.width
    for y in range(mask.height):
        row, k = [], 0
        for run in re.finditer(b"\xff+", data[y*w:y*w+w]):
            l, r = run.span()
            while k < len(previous) and previous[k][1] < l:
                k += 1
            i = len(roots)
            roots.append(i)
            j = k
            while j < len(previous) and previous[j][0] <= r:
                roots[root(previous[j][2])] = i
                j += 1
            spans.append((l, r, y))
            row.append((l, r, i))
            if i >= 100000:
                raise _ComplexImage
        previous = row
    groups = defaultdict(list)
    for i, span in enumerate(spans):
        groups[root(i)].append(span)
    for runs in groups.values():
        box = (min(s[0] for s in runs), runs[0][2], max(s[1] for s in runs), runs[-1][2]+1)
        yield sum(r-l for l, r, _ in runs), box, runs


def _body(ink):
    w, h = ink.size
    # Enclosed voids preserve thin outline drawings through the opening.
    filled = ink.copy()
    draw = ImageDraw.Draw(filled)
    for area, (l, t, r, b), runs in _regions(ImageChops.invert(ink)):
        if l and t and r < w and b < h and area >= .001*w*h:
            for x0, x1, y in runs:
                draw.line((x0, y, x1-1, y), fill=255)
    radius = max(2, min(7, round(min(w, h)/255)))
    blobs = []
    for area, box, runs in _regions(_opening(filled, radius)):
        l, t, r, b = box
        if area > .002*w*h and r-l >= .055*w and b-t >= .055*h:
            blobs.append((area, box, runs))
    blobs.sort(reverse=True, key=lambda item: item[0])
    return blobs


def _color_regions(image, contrast):
    # Try detached symbols first, then remove narrow leads of the same hue.
    chroma = _threshold(contrast, 68)
    if not chroma.getbbox():
        return
    hue = image.convert("HSV").getchannel("H")
    bins = Counter()
    for v, n in enumerate(hue.histogram(mask=chroma)):
        bins[((v+8)//16) % 16] += n
    radius = max(1, min(4, round(min(image.size)/620)))
    for key, total in bins.most_common():
        if total < 12:
            break
        sector = hue.point([255 if abs((v-16*key+128) % 256-128) <= 14 else 0
                            for v in range(256)])
        mask = ImageChops.darker(chroma, sector)
        yield mask, mask, mask
        solid = ImageChops.darker(_threshold(contrast, 132), sector)
        if solid.getbbox():
            yield _opening(solid, radius), solid, mask
        yield _opening(mask, radius), mask, mask
        if radius == 1:
            yield _opening(mask, 2), mask, mask


def _dark_regions(high):
    for shade in (84, 139):
        mask = ImageChops.invert(_threshold(high, shade))
        for radius in (1, 2, 3):
            yield _opening(mask, radius), mask, mask


def _pins(image, low, high, neutral=False):
    """Local high-chroma round components. Hue carries no physical meaning."""
    w, h = image.size
    pixels = image.load()
    hits = []
    masks = _dark_regions(high) if neutral else _color_regions(image, ImageChops.subtract(high, low))
    for mask, original, broad in masks:
        for area, box, runs in _regions(mask):
            l, t, r, b = box
            dx, dy = r-l, b-t
            if (mask is not original and 5 <= min(dx, dy) <= max(dx, dy) <= 10
                    and area > .92*dx*dy):
                # Opening has removed the corners of a very small mark.
                # Recover its support from the unfiltered colour mask.
                a, c = max(0, l-1), max(0, t-1)
                patch = original.crop((a, c, min(w, r+1), min(h, b+1)))
                local = max(_regions(patch), default=None)
                if not local:
                    continue
                area, (x0, y0, x1, y1), local_runs = local
                box = l, t, r, b = a+x0, c+y0, a+x1, c+y1
                dx, dy = r-l, b-t
                runs = [(a+u, a+v, c+y) for u, v, y in local_runs]
            # On small JPEG markers chroma subsampling can move one edge
            # by a pixel. Keep these candidates, at reduced confidence.
            aspect = min(dx, dy)/max(dx, dy)
            if not (5 <= min(dx, dy) <= max(dx, dy) <= .105*min(w, h)
                    and aspect >= (.70 if max(dx, dy) <= 14 else .78)
                    and .24 <= area/(dx*dy) <= .95):
                continue
            cx, cy, rad = (l+r)/2, (t+b)/2, (dx+dy)/4
            # A circle should touch most of the perimeter, with few filled corners.
            sectors, corners = set(), 0
            for a, z, y in runs:
                for x in range(a, z):
                    u, v = (x+.5-cx)/(dx/2), (y+.5-cy)/(dy/2)
                    d = u*u+v*v
                    corners += d > 1.12
                    if .45 <= d <= 1.15:
                        sectors.add(round(math.atan2(v, u)*8/math.pi) % 16)
            if (corners > area*(.14 if rad <= 8 else .085)
                    or len(sectors) < (12 if rad <= 6 else 13)):
                continue
            # A threshold in a continuous gradient can create a round patch.
            # Require a real local colour step at its perimeter.
            contrasts, supported = [], 0
            for i in range(24):
                sx, sy = rad*math.cos(i*math.pi/12), rad*math.sin(i*math.pi/12)
                x, y = int(cx+1.3*sx), int(cy+1.3*sy)
                if 0 <= x < w and 0 <= y < h:
                    outer = pixels[x, y]
                    d = .90 if area < .55*dx*dy else .8
                    inner = (int(cx+d*sx), int(cy+d*sy))
                    supported += bool(original.getpixel(inner))
                    delta = [a-b for a, b in zip(outer, pixels[inner])]
                    contrasts.append(min(delta) if neutral else max(delta)-min(delta))
            if (len(contrasts) < 16 or supported < .70*len(contrasts) or median(contrasts) < 35
                    or sorted(contrasts)[len(contrasts)//4] < 18):
                continue
            # Resampling can split a thick diagonal into a row of tiny islands.
            # Opposite sectors still contain the wider, unfiltered colour stroke.
            if rad <= 6:
                outside = []
                for i in range(24):
                    x = int(cx+1.75*rad*math.cos(i*math.pi/12))
                    y = int(cy+1.75*rad*math.sin(i*math.pi/12))
                    outside.append(0 <= x < w and 0 <= y < h and bool(broad.getpixel((x, y))))
                if sum(a and b for a, b in zip(outside, outside[12:])) >= 2:
                    continue
            quality = len(sectors)/16 - corners/area - abs(dx-dy)/max(dx, dy)
            hits.append((quality, cx, cy, rad, box))
    pins = []
    for quality, x, y, rad, box in sorted(hits, reverse=True):
        if any(math.hypot(x-a["x"], y-a["y"]) < .75*max(rad, a["radius_px"]) for a in pins):
            continue
        pins.append(dict(x=x, y=y, radius_px=rad, bbox=list(box),
                         confidence="medium" if quality >= .80 else "low"))
        if len(pins) >= 80:
            break
    # Repeated size is useful evidence for a family of markers. A one-off
    # circular part may still be included but receives a low confidence.
    for pin in pins:
        if not any(p is not pin and abs(p["radius_px"]/pin["radius_px"]-1) < .25
                   for p in pins):
            pin["confidence"] = "low"
    pins.sort(key=lambda p: (p["y"], p["x"]))
    if neutral:
        for i, pin in enumerate(pins, 1):
            pin.update(id=f"D{i}", appearance="dark")
        return pins
    other = []
    if len(pins) >= 4:
        typical = median(p["radius_px"] for p in pins)
        if sum(.72 <= p["radius_px"]/typical <= 1.4 for p in pins) >= .70*len(pins):
            other = [p for p in pins if p["confidence"] == "low"
                     and not .40 <= p["radius_px"]/typical <= 2.5]
            pins = [p for p in pins if p not in other]
    for prefix, items in (("P", pins), ("Q", other)):
        for i, pin in enumerate(items, 1):
            pin["id"] = prefix+str(i)
    return pins, other


def _gradient(image, dx, dy):
    # At x=i compare pixel i with i-1, so a step is located at boundary i.
    difference = ImageChops.difference(image, ImageChops.offset(image, dx, dy))
    edge = _range(difference)[1]
    edge.paste(0, (0, 0, 1, image.height) if dx else (0, 0, image.width, 1))
    return edge


def _lines(edge, left, right, start, end):
    """Long runs of contrast with short interruptions from leaders or markers."""
    span = end-start
    gap, minimum = max(2, round(.017*span)), max(9, round(.105*span))
    pitch = edge.width
    data = edge.tobytes()
    peaks = []
    for pos in range(max(left, 1), min(right+1, edge.height)):
        row = data[pos*pitch+start:pos*pitch+end]
        runs = []
        for run in re.finditer(b"[\x0b-\xff]+", row):
            a, b = run.span()
            if runs and a-runs[-1][1] <= gap:
                runs[-1][1] = b
                runs[-1][2] += b-a
            else:
                runs.append([a, b, b-a])
        for a, b, n in runs:
            if b-a >= minimum and n >= .57*(b-a):
                strength = sum(row[a:b])/(b-a)
                peaks.append((n*(1+min(1, strength/72)), pos, start+a, start+b))
    lines = []
    for _, x, a, b in sorted(peaks, reverse=True):
        if not any(abs(x-other) <= 2 and min(b, z)-max(a, y) > 0 for other, y, z in lines):
            lines.append((x, a, b))
        if len(lines) >= 72:
            break
    return sorted(lines)


def _geometry(box, lines):
    """Pair opposite long boundaries. Never force a cylinder onto an arbitrary box."""
    l, t, r, b = box
    width, height = r-l, b-t
    pairs, shafts = [], []
    for i, (x, a, z) in enumerate(lines):
        for other, c, e in lines[i+1:]:
            start, end = max(a, c), min(z, e)
            length, span = end-start, other-x
            if length < .12*height or span < 3:
                continue
            center = (x+other)/2
            if (span <= .115*width and length >= 4*span
                    and abs(a-c)+abs(z-e) < max(6, .23*length)):
                shafts.append((length*math.sqrt(span), center, start, end, span))
            if span >= .16*width:
                weight = length*span/(1+4*abs(center-(l+r)/2)/width)
                pairs.append((weight, center, x, other, start, end))
    rods = []
    for _, x, a, z, span in sorted(shafts, reverse=True):
        if any(abs(s["x"]-x) <= .5*max(span, s["width_px"])
               and min(z, s["y1"])-max(a, s["y0"]) > .5*(z-a) for s in rods):
            continue
        rods.append(dict(x=x, y0=a, y1=z, width_px=span))
        if len(rods) >= 16:
            break
    major = [p for p in pairs if p[3]-p[2] >= .53*width and p[5]-p[4] >= .24*height
             and abs(p[1]-(l+r)/2) <= .11*width]
    if not major:
        return None, None, [], rods
    _, axis, x0, x1, _, _ = max(major)
    radius = (x1-x0)/2
    layers = []
    for _, x, left, right, start, end in sorted(pairs, reverse=True):
        rad = (right-left)/2
        if abs(x-axis) > max(2, width*.009):
            continue
        if any(abs(s["radius_px"]-rad) <= max(2, .004*width) for s in layers):
            continue
        layers.append(dict(x0=left, x1=right, y0=start, y1=end,
                           radius_px=rad, ratio=round(rad/radius, 5)))
        if len(layers) >= 20:
            break
    layers.sort(key=lambda item: -item["radius_px"])
    return axis, radius, layers, rods


def _fit_arc(points, radius):
    """Robustly fit y = center + k*sqrt(1-u**2) to the visible outer contour."""
    tolerance = max(1.25, .012*radius)
    # Ignore the near-vertical extreme of the arc. Require two flanks and a
    # wide spread of abscissae so a short curve cannot set the viewing angle.
    samples = [(u, math.sqrt(1-u*u), y) for u, y in points if abs(u) < .987]
    if len(samples) < 25:
        return None
    best = []
    for i, (_, f, y) in enumerate(samples[::2]):
        for _, g, z in samples[2*i+1::2]:
            if abs(f-g) < .34:
                continue
            k = (y-z)/(f-g)
            if not max(4, .04*radius) <= abs(k) <= .88*radius:
                continue
            center = y-f*k
            inside = [(u, q, v) for u, q, v in samples if abs(center+q*k-v) <= tolerance]
            if len(inside) > len(best):
                best = inside
    if len(best) < .54*len(samples) or any(
            sum(a < u < b for u, _, _ in best) < max(1, .02*len(samples))
            for a, b in ((-1, -.88), (.88, 1), (-.53, .53))):
        return None
    f0 = sum(f for _, f, _ in best)/len(best)
    y0 = sum(y for _, _, y in best)/len(best)
    k = sum((f-f0)*(y-y0) for _, f, y in best)/sum((f-f0)**2 for _, f, _ in best)
    if not max(4, .04*radius) <= abs(k) <= .88*radius:
        return None
    center = y0-k*f0
    return dict(center_y=round(center, 2), radius_px=radius, rise_px=round(k, 2),
                support=round(len(best)/len(samples), 3),
                residual_px=round(median(abs(center+f*k-y) for _, f, y in best), 2))


def _arcs(box, runs, axis, radius, ink):
    if not radius or radius < 16:
        return []
    l, t, r, b = box
    top, bottom = [b]*(r-l), [t]*(r-l)
    for x0, x1, y in runs:
        for x in range(x0-l, x1-l):
            if top[x] == b:
                top[x] = y
            bottom[x] = y+1
    # Opening removes the extreme tips of small arcs. Revisit the original
    # silhouette at each accepted column before fitting the projection.
    pixels = ink.load()
    for i, y in enumerate(top):
        if y < bottom[i]:
            while top[i] > 0 and pixels[l+i, top[i]-1]:
                top[i] -= 1
            while bottom[i] < ink.height and pixels[l+i, bottom[i]]:
                bottom[i] += 1
    arcs = []
    for rad in sorted({radius, min(axis-l, r-axis)}, reverse=True):
        for profile, boundary in ((top, "top"), (bottom, "bottom")):
            if any(q["boundary"] == boundary and abs(q["radius_px"]-rad) <= 2 for q in arcs):
                continue
            step = max(1, round(rad/60))
            points = [((i+l+.5-axis)/rad, profile[i]) for i in range(0, r-l, step)
                      if top[i] < bottom[i]]
            arc = _fit_arc(points, rad)
            if arc:
                arc.update(boundary=boundary)
                arcs.append(arc)
    return sorted(arcs, key=lambda s: -s["support"])


def _estimate(arcs):
    angles = [math.degrees(math.asin(abs(s["rise_px"])/s["radius_px"])) for s in arcs]
    if angles and max(angles)-min(angles) <= 4:
        return round(median(angles), 2)
    return None


def _sensitivity(arcs):
    """Effect of a one-pixel perturbation of both semiaxes, not a confidence interval."""
    values = []
    for arc in arcs:
        a, b = arc["radius_px"], abs(arc["rise_px"])
        for d in (-1, 1):
            values.append(math.degrees(math.asin(min(1, max(0, (b+d)/(a-d))))))
    return [round(min(values), 2), round(max(values), 2)]


def _sections(edge, box, axis, radius, layers, elevation):
    """Vote for straight or curved cross-sections despite small occlusions."""
    if not radius:
        return []
    _, top, _, bottom = box
    data = edge.transpose(Image.Transpose.TRANSPOSE).tobytes()
    candidates = []
    slope = math.sin(math.radians(elevation or 0))
    for rad in sorted({radius, *(p["radius_px"] for p in layers[:8])}, reverse=True):
        if rad < max(12, .28*radius):
            continue
        step = max(1, round(rad/32))
        columns = []
        for x in range(math.ceil(axis-rad), math.floor(axis+rad), step):
            u = (x+.5-axis)/rad
            if abs(u) > .96:
                continue
            row = data[x*edge.height+top:x*edge.height+bottom]
            peaks = []
            for run in re.finditer(b"[\x10-\xff]+", row):
                a, b = run.span()
                if b-a <= max(6, .035*(bottom-top)):
                    peaks.append(top+row.index(max(row[a:b]), a, b))
            columns.append((u, peaks))
        tolerance = max(1, round(.006*rad))
        rises = (0, -slope*rad, slope*rad) if slope*rad > 4 else (0,)
        for rise in rises:
            votes = Counter()
            for u, peaks in columns:
                offset = rise*math.sqrt(1-u*u)
                votes.update({round(y-offset)+d for y in peaks
                              for d in range(-tolerance, tolerance+1)})
            for center, n in votes.most_common(48):
                if n < .52*len(columns):
                    break
                if not top <= center+rise <= bottom:
                    continue
                positions, centers = [], []
                for u, peaks in columns:
                    offset = rise*math.sqrt(1-u*u)
                    if peaks:
                        match = min(peaks, key=lambda y: abs(y-offset-center))
                        if abs(match-offset-center) <= tolerance+.5:
                            positions.append(u)
                            centers.append(match-offset)
                if not positions or min(positions) > -.65 or max(positions) < .65:
                    continue
                candidates.append((n/len(columns)*math.sqrt(rad), rad, round(median(centers), 2), rise,
                                   round(n/len(columns), 3)))
    sections = []
    for _, rad, center, rise, support in sorted(candidates, reverse=True):
        y = round(center+rise, 2)
        if any(abs(y-p["y"]) < max(4, .025*radius) for p in sections):
            continue
        sections.append(dict(x0=axis-rad, x1=axis+rad, y=y, center_y=center,
                             rise_px=round(rise, 2), support=support))
        if len(sections) >= 16:
            break
    return sorted(sections, key=lambda p: p["y"])


def _features(image, report):
    w, h = image.size
    low, high = _range(image)
    ink = ImageChops.invert(_threshold(low, 238))
    total = count_nonzero(ink)

    def reject(reason, message):
        report["reason"] = reason
        report["warnings"].append(message)

    if min(w, h) < 32 or total < max(64, .001*w*h):
        return reject("insufficient_ink", "可用笔画过少或图片过小，请手工读图。")
    rim = max(1, min(w, h)//50)
    interior = count_nonzero(ink.crop((rim, rim, w-rim, h-rim)))
    if (total-interior) > .34*(w*h-(w-2*rim)*(h-2*rim)) or total > .93*w*h:
        return reject("background", "边缘缺少足够的白底，无法可靠地分离主体。")
    dx, dy = _gradient(image, 1, 0), _gradient(image, 0, 1)
    texture = ImageChops.darker(dx, dy)
    if count_nonzero(_threshold(texture, 26)) > .22*total and image.getcolors(96) is None:
        return reject("texture", "密集纹理可能来自照片或压缩噪声，请人工确定边界。")
    blobs = _body(ink)
    report["component_boxes"] = [list(item[1]) for item in blobs[:8]]
    if not blobs:
        return reject("no_body", "未分离出连续主体，细线图或开放轮廓需要手工核对。")
    area, box, runs = blobs[0]
    if len(blobs) > 1 and blobs[1][0] >= .38*area:
        return reject("multiple_bodies", "存在多个相近大小的主体，请先分别确定测量范围。")
    # A photo panel may have excellent vertical edges at the picture frame.
    # Test the interior before treating its border as an apparatus wall.
    if (count_nonzero(_threshold(texture.crop(box), 9)) > .17*area
            and image.crop(box).getcolors(96) is None):
        return reject("texture", "主体框内纹理密集，外边框可能是照片或面板边界。")
    report["pins"], report["other_round_marks"] = _pins(image, low, high)
    report["objects_bbox"] = list(box)
    try:
        trace_leaders(image, low, report, lambda: _pins(image, low, high, neutral=True))
    except _ComplexImage:
        report["warnings"].append("暗色区域过于零碎，跳过引线关联，请人工核对。")
    l, t, r, b = box
    columns = dx.transpose(Image.Transpose.TRANSPOSE)
    verticals = _lines(columns, l, r, t, b)
    horizontals = _lines(dy, t, b, l, r)
    report["verticals"] = [dict(x=x, y0=a, y1=z) for x, a, z in verticals]
    report["horizontals"] = [dict(y=y, x0=a, x1=z) for y, a, z in horizontals]
    axis, radius, layers, rods = _geometry(box, verticals)
    # A narrow shaft can project beyond the thick body retained by opening.
    # Check pairs of edges crossing that boundary without inflating the body box.
    margin = (b-t)//2
    extended = _lines(columns, l, r, max(0, t-margin), min(h, b+margin))
    for shaft in _geometry(box, extended)[3]:
        if (shaft["y0"] < t-2 <= shaft["y1"] or shaft["y0"] <= b+2 < shaft["y1"]):
            rods = [v for v in rods if abs(v["x"]-shaft["x"]) > 2
                    or min(v["y1"], shaft["y1"]) < max(v["y0"], shaft["y0"])]
            rods.append(shaft)
    report.update(axis_x=axis, radius_px=radius, layers=layers, rods=rods)
    if axis is None:
        return reject("no_axis", "长边不足或方向不一致，未推断竖直对称轴和俯视角。")
    arcs = _arcs(box, runs, axis, radius, ink)
    angle = _estimate(arcs)
    report.update(arcs=arcs, elevation_deg=angle, confidence="medium")
    if angle is None:
        if arcs:
            report["confidence"] = "low"
            report["warnings"].append("各段圆弧给出的角度冲突，请核对投影方式和端面。")
        else:
            report["warnings"].append("缺少两侧一致的圆弧证据，俯视角待定。")
    elif arcs[0]["support"] >= .80 and len(layers) >= 2:
        report["confidence"] = "high"
    if angle is not None:
        low_angle, high_angle = _sensitivity(arcs)
        report["elevation_sensitivity_deg"] = [low_angle, high_angle]
        if high_angle-low_angle > 4:
            report["confidence"] = "low"
            report["warnings"].append("半轴一个分析像素的偏差会显著改变角度，请核对圆弧端点。")
    report["sections"] = _sections(dy, box, axis, radius, layers, angle)
    if min(l, t, w-r, h-b) < rim or (len(blobs) > 1 and blobs[1][0] > .15*area):
        report["confidence"] = "low"
        report["warnings"].append("主体靠近画布边缘或存在其他大区域，核对裁切和归属。")


def _scale(report, sx, sy):
    """Return all measurements in native pixels even when the search used a thumbnail."""
    if (sx, sy) == (1, 1):
        return

    def box(rectangle):
        l, t, r, b = rectangle
        return [math.floor(l*sx), math.floor(t*sy), math.ceil(r*sx), math.ceil(b*sy)]

    if report["objects_bbox"]:
        report["objects_bbox"] = box(report["objects_bbox"])
    report["component_boxes"] = [box(p) for p in report["component_boxes"]]
    for item in report["leaders"]:
        item["path"] = [[round(x*sx, 2), round(y*sy, 2)] for x, y in item["path"]]
        item.update(outer=item["path"][0], inner=item["path"][-1],
                    max_gap_px=round(item["max_gap_px"]*sx, 2))
        if item["label_bbox"]:
            item["label_bbox"] = box(item["label_bbox"])
    for block in report["legend_blocks"]:
        block["bbox"] = box(block["bbox"])
    for record in [report] + [item for key in ("pins", "other_round_marks", "layers", "rods", "arcs", "sections",
                                              "horizontals", "verticals") for item in report[key]]:
        if "bbox" in record:
            record["bbox"] = box(record["bbox"])
        for names, factor in ((("x", "x0", "x1", "axis_x", "radius_px", "width_px"), sx),
                              (("y", "y0", "y1", "center_y", "rise_px", "residual_px"), sy)):
            for key in names:
                if record.get(key) is not None:
                    record[key] = round(record[key]*factor, 2)


def measure(source: Path, out: Path) -> dict:
    """Produce a local measurement record and standalone annotated ruler sheet."""
    _fresh(out)
    image, raw, _ = load_raster(source)
    w, h = image.size
    image.thumbnail((1800, 1800), Image.Resampling.LANCZOS)
    report = dict(status="measurement_only", semantic_review="required",
                  source_sha256=source_name(raw), size_px=[w, h], modified_pixels=0,
                  coordinates="source pixels, top-left origin, right and bottom excluded",
                  analysis_size_px=list(image.size), confidence="low", warnings=[],
                  objects_bbox=None, axis_x=None, elevation_deg=None, elevation_sensitivity_deg=None,
                  radius_px=None, other_round_marks=[],
                  component_boxes=[], pins=[], leaders=[], legend_blocks=[], leader_review=None,
                  verticals=[], horizontals=[],
                  layers=[], rods=[], arcs=[], sections=[])
    try:
        _features(_rgb(image), report)
    except _ComplexImage:
        report.update(reason="texture", confidence="low")
        report["warnings"].append("零碎色块过多，停止推断，请使用局部像素读数。")
    sx, sy = w/image.width, h/image.height
    _scale(report, sx, sy)
    if sx > 1 or sy > 1:
        report["warnings"].append("在缩略图定位，坐标已换回原图，细节请用原始行列读数复核。")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)/"measurement"
        stage.mkdir()
        if report["leaders"] or report["legend_blocks"]:
            if image.size == (w, h):
                review_sheet(image, report, stage)
            else:
                with Image.open(BytesIO(raw)) as native:
                    review_sheet(native, report, stage)
        (stage/"measurement.json").write_text(dump(report), encoding="utf-8")
        _sheet(report, raw).write(stage/"measurement.svg", encoding="utf-8", xml_declaration=True)
        stage.rename(out)
    return report


def _sheet(report, raw):
    """The original is embedded, never linked. All marks are separate SVG elements."""
    w, h = report["size_px"]
    scale = min(1140/w, 960/h)
    x0, y0 = 74, 112
    right, bottom = x0+scale*w, y0+scale*h
    panel = max(470, round(right+64))
    width, height = panel+358, max(1010, round(bottom+78))
    ink, teal, purple, ochre = "#153651", "#007A70", "#813798", "#AE4206"
    root = ET.Element("{%s}svg" % SVG, {
        "width": str(width), "height": str(height), "viewBox": f"0 0 {width} {height}",
        "font-family": "Noto Sans CJK SC, Microsoft YaHei, sans-serif"})
    sub(root, "title", text="原图像素测量与待核实的几何位置")

    def draw(group, tag, **attrs):
        return sub(group, tag, {k.replace("_", "-"): str(v) for k, v in attrs.items()})

    def label(x, y, value, color=ink, size=16, align="start", **attrs):
        draw(root, "text", x=x, y=y, fill=color, font_size=size, text_anchor=align,
             **attrs).text = str(value)

    def line(group, xa, ya, xb, yb, color, **attrs):
        draw(group, "line", x1=xa, y1=ya, x2=xb, y2=yb, stroke=color, **attrs)

    def X(x):
        return x0+x*scale

    def Y(y):
        return y0+y*scale

    draw(root, "rect", width=width, height=height, fill="white")
    label(x0, 43, "原图测量", size=26, font_weight="bold")
    label(x0+134, 42, f"{w} × {h} px", size=18)
    mime = "image/png" if raw[:4] == b"\x89PNG" else "image/jpeg"
    img = draw(root, "image", id="source", x=x0, y=y0, width=w*scale, height=h*scale)
    img.set("{%s}href" % XLINK, f"data:{mime};base64,"+base64.b64encode(raw).decode("ascii"))
    grid = draw(root, "g", id="rulers")
    draw(grid, "rect", x=x0, y=y0, width=w*scale, height=h*scale, fill="none", stroke="#C1CED5")
    step = next(n*10**k for k in range(10) for n in (1, 2, 5) if n*10**k*scale >= 75)
    for span, horizontal in ((w, True), (h, False)):
        ticks = list(range(0, span+1, step))
        if (span-ticks[-1])*scale > 40:
            ticks.append(span)
        for i in ticks:
            if horizontal:
                line(grid, X(i), y0-8, X(i), bottom, ink, stroke_opacity=.19)
                label(X(i), y0-15, i, size=14, align="middle")
            else:
                line(grid, x0-8, Y(i), right, Y(i), ink, stroke_opacity=.19)
                label(x0-14, Y(i)+5, i, size=14, align="end")
    body = draw(root, "g", id="candidate-geometry", fill="none")
    box = report["objects_bbox"]
    if box:
        l, t, r, b = box
        draw(body, "rect", x=X(l), y=Y(t), width=(r-l)*scale, height=(b-t)*scale,
             stroke=teal, stroke_width=2, stroke_dasharray="9 5")
    elif report["component_boxes"]:
        for l, t, r, b in report["component_boxes"]:
            draw(body, "rect", x=X(l), y=Y(t), width=(r-l)*scale, height=(b-t)*scale,
                 stroke=ochre, stroke_dasharray="6 4")
    axis = report["axis_x"]
    if axis is not None:
        line(body, X(axis), y0, X(axis), bottom, teal, stroke_width=2, stroke_dasharray="12 4 2 4")
        for item in report["layers"]:
            for x in (item["x0"], item["x1"]):
                line(body, X(x), Y(item["y0"]), X(x), Y(item["y1"]), teal, stroke_opacity=.65)
        for s in report["sections"]+report["arcs"]:
            rad = s.get("radius_px") or (s["x1"]-s["x0"])/2
            rise, center = s["rise_px"], Y(s["center_y"])
            if rise:
                path = (f"M {X(axis-rad)} {center} A {scale*rad} {scale*abs(rise)} "
                        f"0 0 {int(rise < 0)} {X(axis+rad)} {center}")
                draw(body, "path", d=path, stroke=teal, stroke_width=1.5, stroke_dasharray="4 4")
            else:
                line(body, X(axis-rad), center, X(axis+rad), center, teal, stroke_dasharray="4 4")
    occupied = []

    def tag(x, y, title, color, offset):
        for dx, dy in ((offset, -4), (-offset-34, -4), (offset, 17), (-offset-34, 17)):
            a = max(x0, min(right-32, x+dx))
            z = max(y0+14, min(bottom-2, y+dy))
            if all(abs(a-u) > 31 or abs(z-v) > 16 for u, v in occupied):
                occupied.append((a, z))
                label(a, z, title, color, 14, stroke="white", stroke_width=3, paint_order="stroke")
                break

    for p in report["pins"]+report["other_round_marks"]:
        x, y, rad = X(p["x"]), Y(p["y"]), max(6, p["radius_px"]*scale+3)
        draw(body, "circle", cx=x, cy=y, r=rad, stroke=purple, stroke_width=1.8,
             stroke_dasharray="3 3" if p["confidence"] == "low" else "none")
        line(body, x-3, y, x+3, y, purple)
        line(body, x, y-3, x, y+3, purple)
        tag(x, y, p["id"], purple, rad+3)
    tracks = draw(root, "g", id="candidate-leaders", fill="none")
    for p in report["leaders"]:
        color = ochre if p["flags"] else teal
        points = " ".join(f"{X(x):.2f},{Y(y):.2f}" for x, y in p["path"])
        trace = draw(tracks, "polyline", points=points, stroke=color, stroke_width=1.5,
                     stroke_opacity=.68, stroke_dasharray="4 4")
        sub(trace, "title", text=p["id"]+" → "+(p["pin_id"] or "?"))
        x, y = p["outer"]
        draw(tracks, "circle", cx=X(x), cy=Y(y), r=3.5, stroke=color)
        tag(X(x)+(12 if p["side"] == "left" else -42), Y(y)-4, p["id"], color, 1)
        if p["label_bbox"]:
            l, t, r, b = p["label_bbox"]
            draw(tracks, "rect", x=X(l)-2, y=Y(t)-2, width=(r-l)*scale+4,
                 height=(b-t)*scale+4, stroke=color, stroke_opacity=.65)
    for i, p in enumerate(report["rods"], 1):
        x, start, end = X(p["x"]), Y(p["y0"]), Y(p["y1"])
        line(body, x, start, x, end, ochre, stroke_dasharray="3 3")
        for y in (start, end):
            line(body, x-5, y, x+5, y, ochre, stroke_width=2)
        tag(x, end, f"R{i}", ochre, 7)
    for i, p in enumerate(report["layers"], 1):
        tag(X(p["x1"]), Y(p["y0"]), f"L{i}", teal, 4)
    line(root, panel-30, 38, panel-30, height-50, "#C1CED5")
    label(panel, 43, "几何候选 · 需核对", size=21, font_weight="bold")
    confidence = {"low": "低", "medium": "中", "high": "高"}[report["confidence"]]
    label(panel, 80, "定位置信度 "+confidence+"　　坐标单位 px")
    label(panel, 125, "主体边界与截面", teal, 18)
    label(panel, 156, str(box) if box else "未确定主体范围")
    label(panel, 185, "中轴 x　"+(str(axis) if axis is not None else "待定"))
    label(panel, 214, "长边半宽　"+str(report["radius_px"] or "待定"))
    angle = report["elevation_deg"]
    label(panel, 243, "俯视角估值　"+(f"约 {angle:.1f}°" if angle is not None else "待定"))

    def listing(items, y, limit, title, color, caption):
        label(panel, y, title+f"   ({len(items)})", color, 18)
        for i, item in enumerate(items[:limit], 1):
            label(panel, y+25*i, caption(i, item), size=15)
        if len(items) > limit:
            label(panel, y+25*(limit+1), "其余坐标见 measurement.json", size=14)
        return y+25*min(len(items), limit+1)+48

    y = listing(report["layers"], 293, 4, "成对边界　左 / 右", teal,
                lambda i, p: f"L{i}　{p['x0']} / {p['x1']}　× {p['ratio']:.3f}")
    y = listing(report["pins"]+report["other_round_marks"], y, 12, "圆形标记　x / y", purple,
                lambda i, p: f"{p['id']}　{p['x']} / {p['y']}"+("  ?" if p["confidence"] == "low" else ""))
    listing(report["rods"], y, 4, "细长区域　x / 起止 y", ochre,
            lambda i, p: f"R{i}　{p['x']} / {p['y0']} → {p['y1']}")
    label(x0, bottom+42, "左上角为原点。标记序号仅用于核对位置。", size=15)
    return ET.ElementTree(root)


def _profile(pixels, start):
    """Lossless run lengths in native coordinates, including hidden RGB under alpha."""
    runs = []
    for i in range(0, len(pixels), 4):
        if i == 0 or pixels[i:i+4] != pixels[i-4:i]:
            runs.append([start+i//4, start+i//4+1, "#"+pixels[i:i+4].hex()])
        else:
            runs[-1][1] += 1
    return runs


def inspect_detail(source: Path, out: Path, *, rows=(), columns=(), crop=None, zoom=4) -> dict:
    """Read exact source runs along chosen rows or columns and optionally magnify a crop."""
    _fresh(out)
    image, raw, _ = load_raster(source)
    w, h = image.size
    check(rows or columns or crop is not None, "请指定行、列或局部区域")
    l, t, r, b = rect(list(crop), image.size) if crop is not None else (0, 0, w, h)
    integer(zoom, 1, 32, "zoom")
    check(len(rows)*(r-l)+len(columns)*(b-t) <= 131072, "读取像素过多，请缩小范围或分批读取")
    record = dict(source_sha256=source_name(raw), size_px=[w, h], modified_pixels=0,
                  run_format="[start, end_exclusive, #RRGGBBAA] in original pixels",
                  crop=list(crop) if crop is not None else None,
                  zoom=zoom if crop is not None else None, rows=[], columns=[])
    for y in rows:
        integer(y, t, b-1, "row")
        raw_row = image.crop((l, y, r, y+1)).tobytes()
        record["rows"].append(dict(y=y, runs=_profile(raw_row, l)))
    for x in columns:
        integer(x, l, r-1, "column")
        raw_col = image.crop((x, t, x+1, b)).tobytes()
        record["columns"].append(dict(x=x, runs=_profile(raw_col, t)))
    if crop is not None:
        check((r-l)*(b-t)*zoom**2 <= 24_000_000, "局部放大图超过 2400 万像素，请减小范围或倍率")
    out.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as tmp:
        stage = Path(tmp)/"detail"
        stage.mkdir()
        if crop is not None:
            size = ((r-l)*zoom, (b-t)*zoom)
            view = image.crop((l, t, r, b)).resize(size, Image.Resampling.NEAREST)
            view.save(stage/"detail.png")
        (stage/"detail.json").write_text(dump(record), encoding="utf-8")
        stage.rename(out)
    return record


def main():
    parser = argparse.ArgumentParser(description="Read the native pixels of a local PNG or JPEG.")
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--outdir", type=Path, required=True)
    parser.add_argument("--rows", type=int, nargs="+", default=[])
    parser.add_argument("--columns", type=int, nargs="+", default=[])
    parser.add_argument("--crop", type=int, nargs=4, metavar=("LEFT", "TOP", "RIGHT", "BOTTOM"))
    parser.add_argument("--zoom", type=int)
    args = parser.parse_args()
    if args.zoom is not None and args.crop is None:
        parser.error("--zoom 需要指定 --crop 局部范围")
    try:
        if args.rows or args.columns or args.crop is not None:
            inspect_detail(args.source, args.outdir, rows=args.rows, columns=args.columns,
                           crop=args.crop, zoom=4 if args.zoom is None else args.zoom)
            print(args.outdir/"detail.json")
        else:
            measure(args.source, args.outdir)
            print(args.outdir/"measurement.json")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
