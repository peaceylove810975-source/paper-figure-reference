"""Trace peripheral strokes on a paper background. All IDs are local geometry IDs."""
import math
import re
from statistics import median

from PIL import Image, ImageDraw, ImageFont


def _intervals(projection, join=0):
    groups = []
    for i, ink in enumerate(projection):
        if ink:
            if not groups or i-groups[-1][1] > join:
                groups.append([i, i+1])
            else:
                groups[-1][1] = i+1
    return groups


def _pad(box, size, n):
    l, t, r, b = box
    return [max(0, l-n), max(0, t-n), min(size[0], r+n), min(size[1], b+n)]


def _footer(mask, bottom):
    """Group neighbouring ink by rows and whitespace. No reading order assumed."""
    w, h = mask.size
    blocks = []
    for top, end in _intervals(mask.getprojection()[1], max(1, h//650)):
        height = end-top
        if top <= bottom or not 4 <= height <= max(24, h*.09):
            continue
        strip = mask.crop((0, top, w, end))
        for a, b in _intervals(strip.getprojection()[0], round(1.35*height)):
            if b-a < height:
                continue
            box = strip.crop((a, 0, b, height)).getbbox()
            if box and box[3]-box[1] >= 4:
                blocks.append(dict(id=f"B{len(blocks)+1}",
                                   bbox=_pad([a, top+box[1], b, top+box[3]], (w, h), 2)))
                if len(blocks) == 80:
                    return blocks
    return blocks


def _label(mask, x, y, step):
    """A compact ink cluster just beyond the outer end, possibly several glyphs."""
    w, h = mask.size
    a, b = (0, int(x)) if step == 1 else (math.ceil(x), w)
    top, end = max(0, int(y)-max(12, h//22)), min(h, int(y)+max(13, h//22))
    if b <= a:
        return None
    strip = mask.crop((a, top, b, end))
    rows = _intervals(strip.getprojection()[1], 1)
    rows = [(t, z) for t, z in rows if z-t >= 4 and t-2 <= y-top <= z+2]
    if not rows:
        return None
    t, z = min(rows, key=lambda row: abs(sum(row)/2+top-y))
    row = strip.crop((0, t, b-a, z))
    columns = _intervals(row.getprojection()[0], max(2, round(.6*(z-t))))
    if not columns:
        return None
    l, r = columns[-1 if step == 1 else 0]
    if min(abs(a+l-x), abs(a+r-x)) > max(10, w*.065) or r-l > .32*w:
        return None
    box = row.crop((l, 0, r, z-t)).getbbox()
    if not box or box[3]-box[1] < 4 or r-l < 2:
        return None
    return _pad((a+l, top+t+box[1], a+r, top+t+box[3]), mask.size, 1)


def _margin(mask, box, step):
    """Track thin, nearly continuous strokes inward, preserving slopes at crossings."""
    w, h = mask.size
    edge = box[0] if step == 1 else w-box[2]
    minimum = max(10, round(.022*w))
    if edge < minimum:
        return
    left = 0 if step == 1 else w-edge
    strip = mask.crop((left, 0, left+edge, h)).transpose(Image.Transpose.TRANSPOSE)
    data = strip.tobytes()
    cap = max(5, round(min(w, h)*.009))
    active = []
    for i in range(edge+1):
        x = i if step == 1 else edge-1-i
        runs = []
        if i < edge:
            for run in re.finditer(b"\\xff+", data[x*h:x*h+h]):
                a, b = run.span()
                if b-a <= cap:
                    runs.append((left+x+.5, (a+b)/2, b-a))
        if len(runs) > 96:
            return
        following = []
        for line in sorted(active, key=len, reverse=True):
            u, y, width = line[-1]
            gap = abs(left+x+.5-u)
            older = line[max(0, len(line)-9)]
            slope = (y-older[1])/max(1, abs(u-older[0]))
            prediction = y+gap*slope
            bridge = min(28, max(6, round(.035*w))) if len(line) >= minimum else 2
            match = min(runs, key=lambda p: abs(p[1]-prediction), default=None)
            if match and gap > 3:
                # A word can contain enough short strokes to cross a space.
                # Only bridge a break after a consistent segment, never text.
                tail = line[-minimum:]
                a, b, _ = tail[0]
                if (abs(a-u) > 1.15*minimum or
                        any(abs(v-b-(y-b)*(z-a)/(u-a)) > max(1.3, width*.45)
                            for z, v, _ in tail)):
                    match = None
            if match and abs(match[1]-prediction) <= 1.9+.35*width+.18*gap:
                runs.remove(match)
                line.append(match)
                following.append(line)
            elif i < edge and gap <= bridge:
                following.append(line)
            elif (len(line) >= minimum and len(line) >= .80*abs(u-line[0][0])
                  and edge-i < max(.10*w, minimum)):
                yield line
        active = following+[[run] for run in runs]


def _distance(a, b):
    return max(abs(a[i]-b[i]) for i in range(3))


class _Stroke:
    """Sample the actual ink and both flanks, including inside a shaded object."""
    def __init__(self, image, line, step):
        self.pixels = image.load()
        self.w, self.h = image.size
        self.line, self.step = line, step
        self.x, self.y = line[0][:2]
        self.width = median(p[2] for p in line)
        samples = [self.pixels[int(x), int(y)] for x, y, _ in line[::max(1, len(line)//32)]]
        self.color = tuple(median(values) for values in zip(*samples))
        self.hi = self.color.index(max(self.color))
        self.lo = self.color.index(min(self.color))
        self.chroma = max(self.color)-min(self.color)
        self.reach = max(2, round(self.width*.65+1.5))

    def probe(self, x, y):
        """The stroke must be distinct from its surroundings on both sides."""
        i, j = int(x), int(y)
        d = self.reach
        if not 0 <= i < self.w or not d <= j < self.h-d:
            return False
        pixel = self.pixels[i, j]
        if self.chroma >= 40:
            if pixel[self.hi]-pixel[self.lo] < .20*self.chroma:
                return False
        elif max(pixel) > min(221, max(self.color)+88):
            return False
        return (_distance(pixel, self.pixels[i, j-d]) >= 21
                and _distance(pixel, self.pixels[i, j+d]) >= 21)

    def at(self, x, y):
        return self.probe(x, y) or self.probe(x, y-1) or self.probe(x, y+1)

    def fit(self, pin):
        """Test a straight segment and a horizontal shelf ending at a single turn."""
        dx = (pin["x"]-self.x)*self.step
        dy = pin["y"]-self.y
        radius = pin["radius_px"]
        length = abs(self.line[-1][0]-self.x)
        if dx < length-radius or dx < 8 or abs(dy) > 2.4*dx:
            return None
        best = self._path(pin, dx, dy, length, radius)
        # Leaders sometimes meet a dot off-centre. Verify a real stroke to its
        # rim, then retain the measured circle centre as the reference point.
        if not best or best["support"] < .97:
            for fraction in (.30, -.30, .58, -.58):
                candidate = self._path(pin, dx, dy+radius*fraction, length, radius)
                if candidate and (not best or candidate["support"] > best["support"]):
                    best = candidate
                    if best["support"] >= .99:
                        break
        return best

    def _path(self, pin, dx, dy, length, radius):
        sample = [(abs(x-self.x), y-self.y) for x, y, _ in
                  self.line[::max(1, len(self.line)//18)] if abs(x-self.x) < dx-radius]
        if not sample or any(v < min(0, dy)-3 or v > max(0, dy)+3 for _, v in sample):
            return None

        def residual(k):
            return sum(abs(v-dy*max(0, u-k)/(dx-k)) for u, v in sample)/len(sample)

        best = residual(0), 0
        if best[0] > .35 and abs(dy) >= 2:
            # Each off-shelf measurement votes for the extrapolated intersection.
            votes = [(u*dy-v*dx)/(dy-v) for u, v in sample if abs(v) >= 1 and abs(dy-v) > 1]
            if votes:
                k = min(dx-1, max(0, round(median(votes))))
                best = min(best, (residual(k), k))
            if best[0] > .8:
                stride = max(1, math.ceil(length/32))
                rough = min((residual(k), k) for k in range(0, math.ceil(min(length, dx)), stride))
                best = min(best, rough)
                k = best[1]
                if stride > 1:
                    best = min(best, min((residual(v), v) for v in
                               range(max(0, k-stride), min(math.ceil(dx), k+stride+1))))
        if best[0] > max(1.65, .65*self.width):
            return None
        turn = best[1]
        if turn > .85*length and abs(dy) > 2:
            # A bend may be just inside the object. Follow visible shelf pixels only.
            for i in range(round(length), math.ceil(dx-radius)):
                if not self.at(self.x+i*self.step, self.y):
                    # A sloping stroke overlaps the shelf for a few columns
                    # after turning. Back-project the measured half thickness.
                    overlap = (1+.5*self.width)*(dx-i)/abs(dy)
                    turn = max(0, round(max(length-3, i-overlap)))
                    break
        if dx-turn < 1 or abs(dy) > 2.5*(dx-turn):
            return None
        supported = gap = longest = 0
        n = max(1, math.ceil(dx-radius))
        last = -1
        for i in range(n):
            y = self.y+dy*max(0, i-turn)/(dx-turn)
            if self.at(self.x+i*self.step, y):
                supported += 1
                gap = 0
                last = i
            else:
                gap += 1
                longest = max(longest, gap)
        ratio = supported/n
        if ratio < .70 or longest > max(8, .20*n) or n-last > max(5, radius):
            return None
        path = [[self.x, self.y]]
        if turn >= 3 and abs(dy) >= 1:
            path.append([self.x+self.step*turn, self.y])
        if abs(self.y+dy-pin["y"]) > 1:
            path.append([self.x+last*self.step,
                         round(self.y+dy*max(0, last-turn)/(dx-turn), 2)])
        path.append([pin["x"], pin["y"]])
        return dict(pin_id=pin["id"], path=path, support=round(ratio, 3),
                    max_gap_px=longest)

    def free_end(self):
        """Continue an unmarked stroke to the last visible pixel, without snapping."""
        points = [(x, y) for x, y, _ in self.line]
        x, y = points[-1]
        missed = 0
        longest = int(max(abs(a[0]-b[0])-1 for a, b in zip(points, points[1:])))
        # Avoid tracking an unrelated line through to labels on the opposite side.
        for _ in range(int(.7*self.w)):
            x += self.step
            if not 0 <= x < self.w:
                break
            u, v = points[max(0, len(points)-10)]
            a, b = points[-1]
            slope = (b-v)/max(1, abs(a-u))
            predicted = b+abs(x-a)*slope
            hits = [j+.5 for j in range(math.floor(predicted)-2, math.floor(predicted)+3)
                    if self.probe(x, j)]
            if not hits:
                missed += 1
                if missed > 3:
                    break
                continue
            longest, missed = max(longest, missed), 0
            points.append((x, median(hits)))
        last = points[-1]
        length = abs(last[0]-self.x)
        if length < 12:
            return None
        # Keep at most one supported bend. Reject paths meandering through text.
        def deviation(p, a, b):
            return abs(p[1]-a[1]-(p[0]-a[0])*(b[1]-a[1])/(b[0]-a[0]))

        start = points[0]
        error, pos = max((deviation(p, start, last), i) for i, p in enumerate(points))
        path = [list(start)]
        if error > 2:
            knee = points[pos]
            if (max(deviation(p, start, knee) for p in points[:pos]) > 3
                    or max(deviation(p, knee, last) for p in points[pos+1:]) > 3):
                return None
            path.append(list(knee))
        path.append(list(last))
        hits = sum(self.at(x, y) for x, y in points)
        if hits < .78*(length+1):
            return None
        return dict(pin_id=None, path=path, support=round(hits/(length+1), 3),
                    max_gap_px=longest)


def _crosses(first, second):
    def turn(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1])-(c[0]-a[0])*(b[1]-a[1])

    for a, b in zip(first, first[1:]):
        for c, d in zip(second, second[1:]):
            if (turn(a, b, c)*turn(a, b, d) <= 0 and turn(c, d, a)*turn(c, d, b) <= 0
                    and all(max(min(a[i], b[i]), min(c[i], d[i]))
                            <= min(max(a[i], b[i]), max(c[i], d[i])) for i in (0, 1))):
                return True
    return False


def trace_leaders(image, low, report, dark_marks):
    """Measure line/pin associations independently of body symmetry and numbering."""
    box = report["objects_bbox"]
    mask = low.point([255 if i < 212 else 0 for i in range(256)])
    pins, leaders = report["pins"][:], []
    neutral = None
    for step in (1, -1):
        for i, line in enumerate(_margin(mask, box, step)):
            if i >= 100 or len(leaders) >= 80:
                report["warnings"].append("外围细线过多，已限制候选数量，请分区复核。")
                break
            if (min(line[0][1], line[-1][1]) > box[3]+.06*image.height
                    and line[-1][1] >= line[0][1]):
                continue
            stroke = _Stroke(image, line, step)
            label = _label(mask, stroke.x, stroke.y, step)
            if neutral is None and stroke.chroma < 40:
                neutral = [p for p in dark_marks() if all(
                    math.hypot(p["x"]-q["x"], p["y"]-q["y"]) > .75*max(p["radius_px"], q["radius_px"])
                    for q in pins)]
                pins.extend(neutral)
            matches = [p for pin in pins if (p := stroke.fit(pin))]
            matches.sort(key=lambda p: p["support"], reverse=True)
            flags = []
            if matches:
                entry = matches[0]
                if len(matches) > 1 and matches[1]["support"] >= entry["support"]-.05:
                    flags.append("ambiguous")
                    entry["alternate_pins"] = [p["pin_id"] for p in matches[1:]]
            elif label:
                entry = stroke.free_end()
                if entry is None:
                    continue
                x, y = entry["path"][-1]
                if not (box[0]-2 <= x <= box[2]+2 and box[1]-2 <= y <= box[3]+2):
                    continue
                flags.append("no_pin")
            else:
                continue
            if entry["max_gap_px"] > max(2, .9*stroke.width) or entry["support"] < .91:
                flags.append("gap")
            entry.update(outer=entry["path"][0], inner=entry["path"][-1], flags=flags,
                         side="left" if step == 1 else "right", label_bbox=label)
            leaders.append(entry)
    # Neutral circles from text, holes and shadows do not become P references
    # unless a visible peripheral stroke actually leads to one.
    used = {p["pin_id"] for p in leaders}
    used.update(pid for p in leaders for pid in p.get("alternate_pins", []))
    remap = {}
    for pin in neutral or []:
        if pin["id"] in used:
            pid = f"P{len(report['pins'])+1}"
            remap[pin["id"]] = pid
            report["pins"].append(dict(pin, id=pid))
    leaders.sort(key=lambda r: (r["side"], r["outer"][1], r["outer"][0]))
    for i, item in enumerate(leaders):
        item["id"] = f"T{i+1}"
        item["pin_id"] = remap.get(item["pin_id"], item["pin_id"])
        if "alternate_pins" in item:
            item["alternate_pins"] = [remap.get(pid, pid) for pid in item["alternate_pins"]]
        for other in leaders[:i]:
            flag = None
            if item["pin_id"] and item["pin_id"] == other["pin_id"]:
                flag = "shared_pin"
            elif _crosses(item["path"], other["path"]):
                flag = "crossing"
            if flag:
                for candidate in (item, other):
                    if flag not in candidate["flags"]:
                        candidate["flags"].append(flag)
    for item in leaders:
        item["confidence"] = ("low" if item["flags"] else "high"
                              if item["support"] >= .97 and item["label_bbox"] else "medium")
    if any(p["flags"] for p in leaders):
        report["warnings"].append("有低置信引线，按 flags 核对断点、交叉和圆点归属。")
    report["leaders"] = leaders
    bottom = max([box[3]]+[math.ceil(p["outer"][1]) for p in leaders])
    report["legend_blocks"] = _footer(mask, bottom)


def review_sheet(source, report, folder):
    """Render local crops only. Never typeset, reorder or guess the source text."""
    leaders, blocks = report["leaders"], report["legend_blocks"]
    if not leaders and not blocks:
        return
    w, h = source.size
    scale = max(w/report["analysis_size_px"][0], h/report["analysis_size_px"][1])
    pins = {p["id"]: p for p in report["pins"]}
    width, row = 820, 92
    footer = 70+len(leaders)*row
    height = footer+(42+66*math.ceil(len(blocks)/2) if blocks else 0)
    sheet = Image.new("RGB", (width, height), "white")
    pen = ImageDraw.Draw(sheet)
    normal = ImageFont.load_default(size=16)
    bold = ImageFont.load_default(size=19)
    ink, teal, muted = "#18384C", "#006D63", "#536977"
    pen.text((18, 9), "Leader review   /   Local IDs only", font=bold, fill=ink)
    for x, label in ((18, "Trace / pin"), (173, "Outer label"), (386, "Line start"),
                     (541, "Inner point"), (686, "Ink support")):
        pen.text((x, 43), label, fill=muted, font=normal)

    def patch(box, x, y, width, height):
        if not box:
            pen.text((x+width//2-4, y+height//2-10), "?", fill=muted, font=normal)
            return
        image = source.crop(tuple(box)).convert("RGBA")
        size = min(width/image.width, height/image.height, 5)
        dims = max(1, round(size*image.width)), max(1, round(size*image.height))
        resized = image.resize(dims, Image.Resampling.NEAREST if size >= 1 else Image.Resampling.LANCZOS)
        sheet.paste(resized, (x+(width-dims[0])//2, y+(height-dims[1])//2), resized)

    def crop(point, radius):
        x, y = map(int, point)
        return _pad([x, y, x+1, y+1], (w, h), math.ceil(radius))

    data = dict(file="leader-review.png", size_px=[width, height], rows=[], blocks=[])
    for i, item in enumerate(leaders):
        y = 70+i*row
        pen.line((14, y, width-14, y), "#BDCED6")
        pid = item["pin_id"]
        radius = pins.get(pid, {}).get("radius_px", 0)
        outer = crop(item["outer"], max(13*scale, min(w, h)*.024))
        if item["label_bbox"]:
            l, t, r, b = _pad(item["label_bbox"], (w, h), math.ceil(2*scale))
            outer = [min(l, outer[0]), min(t, outer[1]), max(r, outer[2]), max(b, outer[3])]
        inner = crop(item["inner"], max(17*scale, min(w, h)*.028, radius*3.5))
        pen.text((18, y+21), item["id"]+" / "+(pid or "?"), fill=ink, font=bold)
        pen.text((18, y+47), item["side"], fill=muted, font=normal)
        patch(item["label_bbox"], 138, y+8, 166, row-16)
        patch(outer, 343, y+6, 154, row-12)
        patch(inner, 500, y+6, 165, row-12)
        color = "#9F3C09" if item["flags"] else teal
        pen.text((686, y+16), item["confidence"], fill=color, font=normal)
        pen.text((686, y+37), f'{item["support"]:.1%}', fill=muted, font=normal)
        if item["flags"]:
            pen.text((686, y+58), item["flags"][0], fill=color, font=normal)
        data["rows"].append(dict(id=item["id"], pin_id=pid, label_bbox=item["label_bbox"],
                                 outer_bbox=outer, inner_bbox=inner, row_bbox=[0, y, width, y+row]))
    if blocks:
        pen.rectangle((0, footer, width-1, footer+39), fill="#EFF4F6")
        pen.text((18, footer+8), "Lower text regions   /   No automatic pairing", fill=ink, font=bold)
    for i, block in enumerate(blocks):
        x, y = i%2*(width//2), footer+42+66*(i//2)
        pen.text((x+18, y+22), block["id"], fill=muted, font=normal)
        patch(block["bbox"], x+65, y+4, width//2-75, 58)
        data["blocks"].append(dict(**block, row_bbox=[x, y, x+width//2, y+66]))
    sheet.save(folder/data["file"], "PNG")
    report["leader_review"] = data
