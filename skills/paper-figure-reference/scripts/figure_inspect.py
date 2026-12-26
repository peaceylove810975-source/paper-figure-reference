"""Local pixel rulers and conservative, non-executable bottom-legend suggestions."""
import math
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageChops, ImageDraw, ImageFont

from figure_edit import count_nonzero, dump, load_raster, source_name
from figure_overlay import check


def bands(mask):
    """Group horizontal bands using the same ink threshold as the editor."""
    groups = []
    for y, value in enumerate(mask.getprojection()[1]):
        if not value or count_nonzero(mask.crop((0, y, mask.width, y+1))) < 3:
            continue
        if groups and y - groups[-1][1] < 3:
            groups[-1][1] = y + 1
        else:
            groups.append([y, y+1])
    return groups


def footer(image, n):
    """Look for a separated footer on uniform white paper. No OCR or authorization."""
    w, h = image.size
    floor = math.ceil(.65*h)
    last = image.crop((0, floor, w, h))
    red, green, blue, alpha = last.split()
    hi = ImageChops.lighter(ImageChops.lighter(red, green), blue)
    low = ImageChops.darker(ImageChops.darker(red, green), blue)
    mask = hi.point([255 if value < 175 else 0 for value in range(256)])
    runs = bands(mask)
    check(len(runs) >= n, "下方独立文字行不足")
    lines = runs[-n:]
    before = runs[-n-1][1] if len(runs) > n else 0
    start = lines[0][0]
    gap = start - before
    tallest = max(end-begin for begin, end in lines)
    check(tallest >= 3 and gap >= max(12, tallest*.45), "候选区上方留白过窄")
    # Keep as much white paper as needed without reaching a separator rule.
    y0 = start - min(gap-5, max(8, math.ceil(tallest*.85)))
    box = (0, y0, w, h-floor)
    layer = mask.crop(box)
    check(lines[0][0]-y0 >= 4 and layer.height-1 >= lines[-1][1]-y0+3,
          "候选区上下留白不足")
    check(alpha.crop(box).getextrema() == (255,255), "底部包含透明区域")
    check(all(2 <= b-a <= .28*layer.height for a,b in lines), "候选区含大块内容或分隔线")
    check(count_nonzero(layer) < w*layer.height*.4, "候选区深色像素过密")
    tint = ImageChops.subtract(hi.crop(box), low.crop(box))
    check(sum(tint.histogram()[37:]) <= max(4, w*layer.height//1200), "候选区内有彩色内容")
    # The regular annotation path still requires an explicit text-only confirmation.
    white = low.crop(box)
    for edge in [(0, 0, w, 3), (0, layer.height-3, w, layer.height)]:
        check(white.crop(edge).getextrema()[0] >= 245, "候选区边缘并非均匀白底")
    for a,b in lines:
        line = mask.crop((0,a,w,b))
        check(line.getbbox() and line.getbbox()[2]-line.getbbox()[0] >= .12*w,
              "下方内容过窄，不能确定为图例")
        check(max(count_nonzero(line.crop((0,y,w,y+1))) for y in range(b-a)) < w*.75,
              "候选区出现连续深色横线")
    return {"rect": [0, floor+y0, w, h], "ink_rows": [[a+floor,b+floor] for a,b in lines],
            "previous_ink_bottom": floor+before if len(runs) > n else None,
            "text_only_confirmed": False}


def rulers(src, proposal):
    w,h = src.size
    view = src.copy()
    view.thumbnail((1600,1400), Image.Resampling.LANCZOS)
    vx,vy = view.size
    left, top = 75, 46
    sheet = Image.new("RGB", (vx+left+45,vy+top+45), "white")
    sheet.paste(view,(left,top),view)
    draw = ImageDraw.Draw(sheet, "RGBA")
    font = ImageFont.truetype(str(Path(__file__).resolve().parents[1] /
                                  "assets/fonts/NotoSansCJKsc-Regular.otf"), 15)
    for span, pixels, horizontal in ((w,vx,True), (h,vy,False)):
        step = next(s for decade in (1,10,100,1000,10000,100000,1000000,10000000)
                    for s in (decade,2*decade,5*decade) if s*pixels/span >= 85)
        for tick in range(0,span,step):
            offset = round(tick*pixels/span)
            if horizontal:
                x = left+offset
                draw.line((x,top-6,x,top+vy), fill=(17,77,115,73))
                draw.text((x,top-21),str(tick),fill="#123951",font=font,anchor="mm")
            else:
                y = top+offset
                draw.line((left-6,y,left+vx,y), fill=(17,77,115,73))
                draw.text((left-13,y),str(tick),fill="#123951",font=font,anchor="rm")
    if proposal:
        y = top+round(proposal["rect"][1]*vy/h)
        draw.rectangle((left-3,y,left+vx+3,top+vy+3),outline="#CF5217",width=2)
    draw.text((left,top+vy+18),f"px    {w} x {h}",fill="#123951",font=font,anchor="lm")
    return sheet


def inspect(source, out, lines=None):
    check(not out.exists() and not out.is_symlink(), "输出目录已存在，请换一个新目录")
    check(lines is None or type(lines) is int and 1 <= lines <= 12, "原图图例行数应为 1 到 12")
    img, raw, _ = load_raster(source)
    record = {"size_px": list(img.size), "source_sha256": source_name(raw),
              "coordinates": "original pixels, origin top-left, right and bottom excluded",
              "candidate": None, "semantic_review": "required", "modified_pixels": 0,
              "status": "inspection_only"}
    if lines:
        try:
            record["candidate"] = footer(img, lines)
        except ValueError as exc:
            record["reason"] = str(exc)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent) as temp:
        stage = Path(temp)/"review"
        stage.mkdir()
        rulers(img,record["candidate"]).save(stage/"rulers.png")
        if record["candidate"]:
            region = record["candidate"]["rect"]
            img.crop(region).save(stage/"footer-preview.png")
            try:
                name = os.path.relpath(source.resolve(),out.resolve())
            except ValueError:  # Windows drives may differ
                name = str(source.resolve())
            px = max(8, min(160, round((region[3]-region[1])*.24), round(img.width*.022)))
            draft = {"mode":"preserve", "source":name, "source_sha256":record["source_sha256"],
                     "restore":"legend_panel", "regions":[region], "apparatus_bbox":None,
                     "legend_rect":region, "layout":"two_rows", "language":"zh",
                     "legend_panel":{"confirmed_text_only":False, "reference":"",
                                     "old_row_count":lines,"color":"#ffffff"},
                     "style":{"font_size":px, "minimum_font_size":max(8,round(px*.72))}, "labels":[]}
            (stage/"draft.json").write_text(dump(draft),encoding="utf-8")
        (stage/"inspect.json").write_text(dump(record),encoding="utf-8")
        stage.rename(out)
    return record
