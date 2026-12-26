#!/usr/bin/env python3
"""Same-canvas annotation of 8-bit PNG/JPEG figures; no inference or inpainting."""
import argparse
import base64
import copy
import hashlib
import io
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.etree import ElementTree as ET

from PIL import Image, ImageChops, ImageColor, ImageDraw, ImageFont
if __name__ == "__main__" and str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from figure_overlay import SVG, XLINK, check, image_size, intersects, label_text, sub


def dump(obj):
    return json.dumps(obj, indent=2, ensure_ascii=False) + "\n"


def rect(v, size):
    check(isinstance(v, list) and len(v) == 4 and all(type(i) is int for i in v)
          and 0 <= v[0] < v[2] <= size[0] and 0 <= v[1] < v[3] <= size[1],
          "Invalid half-open pixel rectangle [left,top,right,bottom]")
    return tuple(v)


def integer(v, lo, hi, name):
    check(type(v) is int and lo <= v <= hi, f"Invalid {name}, expected {lo}..{hi}")
    return v


def color(s):
    check(isinstance(s, str) and re.fullmatch("#[0-9a-fA-F]{6}", s), "Expected #RRGGBB")
    return s


def load_raster(path):
    b = path.read_bytes()
    kind, w, h = image_size(b)  # rejects rotation, animation, truncated PNG streams
    check(w*h <= 24_000_000, "Image exceeds the 24 MP annotation limit")
    check(kind != "image/png" or b[24] <= 8, "High bit-depth input needs a verified 8-bit illustration copy")
    with Image.open(io.BytesIO(b)) as img:
        check(img.mode in ("1", "L", "LA", "P", "RGB", "RGBA"), "Unsupported color model")
        return img.convert("RGBA"), b, {k: img.info[k] for k in ("dpi","icc_profile") if k in img.info}


def png(im):
    buf = io.BytesIO()
    im.save(buf, format="PNG")
    return buf.getvalue()


def count_nonzero(im):
    hist = im.histogram()
    return sum(hist[1:])


def pixel_diff(a, b):
    bands = ImageChops.difference(a, b).split()
    return ImageChops.lighter(ImageChops.lighter(bands[0],bands[1]), ImageChops.lighter(bands[2],bands[3]))


def strips(size):
    """Bound temporary buffers even for a large camera frame."""
    width, height = size
    step = max(1, min(128, 262144 // width))
    for y in range(0, height, step):
        yield (0, y, width, min(y+step, height))


def change_counts(original, result, mask=None):
    """Count every RGBA change, including color behind fully transparent pixels."""
    check(original.size == result.size and original.mode == result.mode == "RGBA",
          "Expected a registered RGBA pair")
    changed = outside = 0
    for area in strips(original.size):
        distance = pixel_diff(original.crop(area), result.crop(area))
        changed += count_nonzero(distance)
        if mask is not None:
            distance.paste(0, (0, 0, *distance.size), mask.crop(area))
            outside += count_nonzero(distance)
    return changed, outside


def remap(painted, mask, palette):
    """Match all colors against the pre-edit pixels, even for chained colors."""
    pairs = [(ImageColor.getrgb(color(old)), ImageColor.getrgb(color(new)))
             for old, new in palette.items()]
    for area in strips(painted.size):
        authorized = mask.crop(area)
        if authorized.getbbox() is None:
            continue
        channels = painted.crop(area).split()
        for before, after in pairs:
            keep = authorized
            for band, v in zip(channels[:3], before):
                keep = ImageChops.multiply(keep, band.point([255 if i == v else 0 for i in range(256)]))
            if keep.getbbox() is not None:
                layer = Image.new("RGBA", keep.size, after+(255,))
                layer.putalpha(channels[3])
                painted.paste(layer, area, keep)


def mask_for(job, root, size):
    check("regions" in job or "mask" in job, "An explicit editing mask/region is required")
    check(not ("regions" in job and "mask" in job), "Specify either regions or a binary mask")
    if "mask" in job:
        with Image.open(root / job["mask"]) as m:
            check(m.size == size and m.mode in ("1","L"), "mask must be 1/L, same dimensions")
            mask = m.convert("L")
            check(not sum(mask.histogram()[1:-1]), "mask must be binary, 0/255")
    else:
        check(isinstance(job["regions"],list) and 0 < len(job["regions"]) <= 160, "Empty or excessive region list")
        mask = Image.new("L", size)
        for v in job["regions"]:
            mask.paste(255, rect(v, size))
    check(mask.getbbox() is not None, "Empty mask")
    return mask


def source_name(path):
    return hashlib.sha256(path).hexdigest()


def select_font(cfg, directory, chars, px):
    explicit = cfg.get("font")
    choices = []
    if explicit:
        choices.append((str(directory / explicit), integer(cfg.get("font_index", 0),0,64,"font_index")))
    else:
        if shutil.which("fc-match"):
            for family in ["Noto Sans CJK SC","DejaVu Sans"]:
                p = subprocess.run(["fc-match","-f","%{file}|%{index}",family], capture_output=True,text=True)
                path, _, idx = p.stdout.rpartition("|")
                if path and idx.isdecimal():
                    choices.append((path,int(idx)))
        choices.insert(0, (str(Path(__file__).resolve().parents[1] / "assets/fonts/NotoSansCJKsc-Regular.otf"), 0))
        choices += [(p, 0) for p in ("NotoSansCJKsc-Regular.otf","msyh.ttc","PingFang.ttc","DejaVuSans.ttf")]
    for path, idx in choices:
        try:
            font = ImageFont.truetype(path, px, index=idx)
        except (OSError, ValueError):
            continue
        # An unsupported character draws an empty glyph or the font's .notdef glyph.
        def glyph(c):
            g = font.getmask(c)
            return g.size, bytes(g)
        missing = glyph(chr(0x10ffff))
        if all(glyph(c) != missing and any(glyph(c)[1]) for c in set(chars) if not c.isspace()):
            return font
    raise ValueError("No installed font covers every requested glyph; select a verified CJK font or English explicitly")


def labels(job, size):
    ls = job.get("labels", [])
    check(isinstance(ls,list) and len(ls) <= 80, "labels must be an array (max 80)")
    lang = job.get("language","en")
    check(lang in ("en","zh","bilingual"), "language must be en/zh/bilingual")
    out = []
    for v in ls:
        check(isinstance(v,dict) and not set(v)-{"id","zh","en","anchor","side","component"}, "Unknown label field")
        i = integer(v.get("id"), 1, 80, "id")
        texts = [label_text(v.get(k)) for k in (("zh","en") if lang=="bilingual" else (lang,))]
        a = v.get("anchor")
        if a is not None:
            check(isinstance(a,list) and len(a)==2 and all(type(n) is int and 0<=n<s for n,s in zip(a,size)), "Anchor outside canvas")
        side = v.get("side", "left" if a and a[0]<size[0]/2 else "right")
        check(side in ("left","right"), "side must be left or right")
        component = label_text(v.get("component",str(i)))
        out.append((i," / ".join(texts),a,side,component))
    check(sorted(v[0] for v in out)==list(range(1,len(ls)+1)), "IDs must be complete and unique: 1..N")
    check(len(set(v[4] for v in out))==len(ls), "Duplicate component key")
    return sorted(out)


def svgroot(size):
    w,h=size
    return ET.Element("{%s}svg"%SVG,{"version":"1.1","width":str(w),"height":str(h),"viewBox":f"0 0 {w} {h}"})


def overlap(a,b):
    return max(a[0],b[0])<min(a[2],b[2]) and max(a[1],b[1])<min(a[3],b[3])


def crosses_box(a,b,box):
    l,t,r,d=box
    corners=[(l,t),(r,t),(r,d),(l,d)]
    return (l<=a[0]<=r and t<=a[1]<=d) or any(intersects(a,b,p,q) for p,q in zip(corners,corners[1:]+corners[:1]))


def overlay_for(job, directory, size, rows, mask):
    W,H=size
    style=job.get("style",{})
    check(isinstance(style,dict) and not set(style)-{"font","font_index","font_size","minimum_font_size","color","line_color","line_width"}, "Unknown style field")
    fmax=integer(style.get("font_size",18),6,192,"font_size")
    fmin=integer(style.get("minimum_font_size",max(8,fmax-4) if fmax>=8 else fmax),6,fmax,"minimum_font_size")
    layout=job.get("layout","two_rows")
    check(layout in ("two_rows","columns","direct","numbered","none"), "Invalid layout")
    check((layout=="none")==(len(rows)==0), "none is for clearing/palette only; otherwise supply labels")
    legend=layout in ("two_rows","columns","numbered")
    if legend:
        L,T,R,B=rect(job.get("legend_rect"),size)
    if layout in ("direct","numbered"):
        bL,bT,bR,bB=rect(job.get("callout_rect",[0,0,W,T if legend else H]),size)
        check(all(z[2] is not None for z in rows), "Direct/numbered callouts require confirmed source anchors")
    linepx=integer(style.get("line_width",2),1,16,"line_width")
    ink=color(style.get("color","#202c38"))
    linecolor=color(style.get("line_color","#415363"))
    errors=[]
    for px in dict.fromkeys([fmax,max(fmin,(fmax+fmin)//2),fmin]):  # up to three honest attempts
        try:
            root=svgroot(size)
            art=Image.new("RGBA",size,(0,0,0,0)); draw=ImageDraw.Draw(art)
            font=select_font(style,directory,"0123456789. /"+"".join(r[1] for r in rows),px) if rows else None
            family=font.getname()[0] if font else ""
            groups={s:sub(root,"g",{"id":s}) for s in ("leaders","numbers","legend","direct-labels")}
            boxes=[]; paths=[]
            def put(x,y,string,key,group,zone):
                # y is a baseline; rendering and validation use the same actual font/metrics.
                box=draw.textbbox((x,y), string,font=font,anchor="ls")
                check(box[0]>=zone[0] and box[2]<=zone[2] and box[1]>=zone[1] and box[3]<=zone[3], "Label exceeds its reserved area")
                check(not any(overlap(box,b) for _,b in boxes), "Label collision")
                boxes.append((key,box))
                draw.text((x,y),string,anchor="ls",font=font,fill=ink)
                sub(groups[group],"text",{"x":str(x),"y":str(y),"fill":ink,"font-size":str(px),"font-family":family,"data-part":str(key)},string)
            if layout=="two_rows":
                # Continuous text rows, not a table. First row holds ceil(N/2).
                cut=math.ceil(len(rows)/2); lines=[rows[:cut]]+([rows[cut:]] if rows[cut:] else [])
                chunks=[[f"{v[0]}. {v[1]}" for v in line] for line in lines]
                gap=max(8,px)
                widths=[[math.ceil(draw.textlength(word,font=font)) for word in chunk] for chunk in chunks]
                widest=max(sum(ws)+(len(ws)-1)*gap for ws in widths)
                check(widest<=R-L-8,"Two-line legend exceeds its reserved width")
                start=L+(R-L-widest)//2
                for row,(line,chunk,ws) in enumerate(zip(lines,chunks,widths)):
                    t,b=T+row*(B-T)//len(lines),T+(row+1)*(B-T)//len(lines)
                    boxes_for_row=[draw.textbbox((0,0),word,font=font,anchor="ls") for word in chunk]
                    baseline=round((t+b-min(bb[1] for bb in boxes_for_row)-max(bb[3] for bb in boxes_for_row))/2)
                    x=start
                    for record,word,w in zip(line,chunk,ws):
                        put(x,baseline,word,record[0],"legend",(L+2,t+1,R-2,b-1));x+=w+gap
            elif legend:
                n=len(rows);cols=integer(job.get("columns", min(3,n)),1,n,"columns"); nr=math.ceil(n/cols)
                for j,(key,word,_,_,_) in enumerate(rows):
                    col,row=j//nr,j%nr
                    l,r=L+col*(R-L)//cols,L+(col+1)*(R-L)//cols
                    t,b=T+row*(B-T)//nr,T+(row+1)*(B-T)//nr
                    word=f"{key}. {word}";bb=draw.textbbox((0,0),word,font=font,anchor="ls")
                    put(l+4-bb[0],int((t+b-bb[1]-bb[3])/2),word,key,"legend",(l+2,t+1,r-2,b-1))
            if layout in ("direct","numbered"):
                for side in ("left","right"):
                    items=sorted((z for z in rows if z[3]==side),key=lambda z:(z[2][1],z[0]))
                    for j,(key,word,a,_,_) in enumerate(items):
                        s=word if layout=="direct" else str(key)
                        bb=draw.textbbox((0,0),s,font=font,anchor="ls")
                        slot=round(bT+(j+.5)*(bB-bT)/len(items))
                        x=bL+5-bb[0] if side=="left" else bR-5-bb[2]
                        y=slot-(bb[1]+bb[3])//2
                        put(x,y,s,key,"direct-labels" if layout=="direct" else "numbers",(bL,bT,bR,bB))
                        box=boxes[-1][1]
                        end=(box[2]+4 if side=="left" else box[0]-4,slot)
                        check((end[0]<a[0]) if side=="left" else (end[0]>a[0]),"No horizontal room between callout and its anchor")
                        bend=(round(end[0]+.25*(a[0]-end[0])),slot)
                        points=[tuple(a),bend,end]
                        paths.append((key,points))
                        draw.line(points,fill=linecolor,width=linepx)
                        sub(groups["leaders"],"polyline",{"points":" ".join(f"{u},{v}" for u,v in points),"fill":"none","stroke":linecolor,"stroke-width":str(linepx),"data-part":str(key)})
            for idx,(key,pts) in enumerate(paths):
                for a,b in zip(pts,pts[1:]):
                    check(not any(crosses_box(a,b,bx) for _,bx in boxes),"Leader crosses a label")
                    check(not any(intersects(a,b,c,d) for _,other in paths[:idx] for c,d in zip(other,other[1:])), "Leaders cross")
            for area in strips(size):
                alpha = art.crop(area).getchannel("A")
                alpha.paste(0, (0, 0, *alpha.size), mask.crop(area))
                check(alpha.getbbox() is None, "New drawing extends beyond the authorized mask")
            return root,art,{"layout":layout,"font_family":family,"font_px":px,"attempts":len(errors)+1,"previous_attempts":errors,"texts":len(boxes),"leaders":len(paths),"crossings":0,"overlaps":0}
        except ValueError as exc:
            errors.append(str(exc))
    raise ValueError("Layout needs review: "+"; ".join(errors))


def process(path, outdir):
    job=json.loads(path.read_text(encoding="utf-8-sig"))
    check(isinstance(job,dict), "Job must be an object")
    # In an integrate-and-dispatch job, renderer settings are intentionally ignored here;
    # reject unknown *editing* controls rather than silently accepting them.
    allowed={"mode","source","clean_source","restore","regions","mask","legend_panel","labels","layout","language","style","columns","legend_rect","callout_rect","palette","illustration_confirmed","apparatus_bbox","inset","type","output_dir"}
    allowed.add("source_sha256")
    check(not set(job)-allowed,"Unknown edit job fields: "+", ".join(sorted(set(job)-allowed)))
    mode=job.get("mode","preserve")
    check(mode in ("preserve","visual_optimize"),"3D reconstruction is separate: use render with independently confirmed geometry")
    base=path.parent
    check(isinstance(job.get("source"),str),"source is required")
    source,raw,meta=load_raster(base/job["source"])
    original_sha = source_name(raw)
    del raw
    if "source_sha256" in job:
        check(job["source_sha256"] == original_sha, "Original file changed since inspection. Measure the current source again.")
    size=source.size; mask=mask_for(job,base,size); approved=count_nonzero(mask)
    check(mode != "preserve" or approved < size[0]*size[1], "A preserve job must protect at least one pixel")
    bounds=rect(job["apparatus_bbox"],size) if "apparatus_bbox" in job else None
    restore=job.get("restore","none")
    check(restore in ("none","clean","legend_panel"),"restore must be none, clean, or an explicitly confirmed lower legend_panel")
    panel=None
    check("legend_panel" not in job or restore=="legend_panel","legend_panel must use the matching restore policy")
    painted=source
    if restore=="clean":
        check(isinstance(job.get("clean_source"),str),"Flattened marking: supply a registered clean base. Without it, review the specified mask; no structures were inferred.")
        clean,clean_bytes,cleanmeta=load_raster(base/job["clean_source"])
        del clean_bytes
        check(clean.size==size,"Clean source is not on the same pixel grid")
        check(meta.get("icc_profile")==cleanmeta.get("icc_profile"),"Clean source profile differs")
        check(change_counts(source,clean,mask)[1] == 0,
              "Clean source differs outside the mask; verify registration/metadata or provide a truly registered base")
        # Outside the mask we just proved an exact match, so no second base copy is needed.
        painted=clean
        del clean
    elif restore=="legend_panel":
        # This is replacement typesetting, NOT recovery of covered source pixels.
        # Never allow this option on old callouts/labels over the apparatus.
        p=job.get("legend_panel")
        check(isinstance(p,dict) and set(p)=={"confirmed_text_only","reference","old_row_count","color"} and p["confirmed_text_only"] is True,
              "Replacing a footer needs affirmative source evidence that the masked region contains only old typeset legend and background")
        check("clean_source" not in job and job.get("layout") in ("two_rows","columns") and job.get("labels") and not job.get("palette"),
              "Footer replacement is only for re-typesetting a legend, not removing objects")
        reference=label_text(p["reference"],240); old_rows=integer(p["old_row_count"],1,12,"old rows"); paper=color(p["color"])
        box=mask.getbbox(); x0,y0,x1,y1=box
        check(approved==(x1-x0)*(y1-y0) and y0>=size[1]*.65 and (x1-x0)>=size[0]*.8,"Only a single isolated bottom legend rectangle is supported")
        lr=rect(job.get("legend_rect"),size)
        check(x0<=lr[0]<lr[2]<=x1 and y0<=lr[1]<lr[3]<=y1,"Legend outside footer panel")
        bnd=rect(job["apparatus_bbox"],size) if "apparatus_bbox" in job else None
        check(bnd and y0-bnd[3]>=4,"Confirm apparatus bounds and leave a gap below apparatus")
        sample=source.crop(box)
        check(sample.getchannel("A").getextrema()==(255,255),"Non-opaque footer requires manual review")
        R,G,B,opacity=sample.split()
        hi=ImageChops.lighter(ImageChops.lighter(R,G),B);lo=ImageChops.darker(ImageChops.darker(R,G),B)
        check(count_nonzero(ImageChops.subtract(hi,lo).point([255 if i>36 else 0 for i in range(256)]))<=max(4,approved//1200),
              "Chromatic source features inside candidate footer: request a clean source instead")
        dark=hi.point([255 if i<175 else 0 for i in range(256)])
        occupied=[y for y in range(dark.height) if count_nonzero(dark.crop((0,y,dark.width,y+1)))>=3]
        bands=[]
        for y in occupied:
            if not bands or y>bands[-1][-1]+3: bands.append([y])
            else: bands[-1].append(y)
        check(len(bands)==old_rows and min(occupied)>=4 and dark.height-1-max(occupied)>=4 and count_nonzero(dark)/approved<.40,
              "Ink-pattern/spacing does not match the confirmed footer; do not infer covered content")
        check(all(2<=v[-1]-v[0]+1<=.28*dark.height for v in bands),"Possible non-text feature in footer")
        del sample, R, G, B, opacity, hi, lo, dark
        painted=source.copy()
        painted.paste(paper,box)
        panel={"rect":list(box),"old_rows":old_rows,"reference":reference,"background":paper,
               "status":"manual_review_footer_stock_not_recovered",
               "warning":"The original background behind flattened letters is not recoverable. Only this confirmed footer was re-typeset as a new solid panel; no apparatus pixels were filled."}
    else:
        check("clean_source" not in job, "clean_source must be accompanied by restore=clean")
    palette=job.get("palette",{})
    check(isinstance(palette,dict) and len(palette)<=30, "Invalid palette")
    if palette:
        check(mode=="visual_optimize" and job.get("illustration_confirmed") is True,"Palette changes are for confirmed schematic illustrations only")
        if painted is source:
            painted=source.copy()
        remap(painted,mask,palette)
    inset=job.get("inset")
    zoom=None
    if inset is not None:
        check(mode=="visual_optimize" and job.get("illustration_confirmed") is True,
              "A detail inset is a visual-optimization operation on a confirmed schematic")
        check(isinstance(inset,dict) and set(inset)=={"source_rect","target_rect"},"Inset requires source_rect and target_rect")
        x0,y0,x1,y1=rect(inset["source_rect"],size); l,t,r,b=rect(inset["target_rect"],size)
        check((r-l)*(y1-y0)==(x1-x0)*(b-t) and r-l>x1-x0,"Inset must magnify without changing proportions")
        check(not overlap((x0,y0,x1,y1),(l,t,r,b)) and (not bounds or not overlap(bounds,(l,t,r,b))),"Inset would cover the source apparatus")
        check(mask.crop((l,t,r,b)).getextrema()==(255,255),"Inset lies outside the approved mask")
        crop=painted.crop((x0,y0,x1,y1))
        zoom=(crop.resize((r-l,b-t),Image.Resampling.LANCZOS),(l,t,r,b))
        del crop
    rows=labels(job,size)
    overlay,art,qa=overlay_for(job,base,size,rows,mask)
    if zoom:
        im,(l,t,r,b)=zoom
        check(art.crop((l,t,r,b)).getchannel("A").getbbox() is None,"Inset overlaps new labels/leaders; allocate its own area")
    # Composite in strips, reusing the overlay allocation once its coverage was verified.
    result=art
    for area in strips(size):
        result.paste(Image.alpha_composite(painted.crop(area),art.crop(area)),area)
    del art
    if zoom:
        result.paste(im,(l,t))
    changed,outside=change_counts(source,result,mask)
    check(outside==0,"Protected pixel mismatch")
    check(changed>0, "No visible or RGBA pixel changes; not a completed edit")
    svg_base=source if panel else painted
    del source,painted
    check(not outdir.exists(),"Use a new output directory; outputs are never overwritten")
    outdir.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=outdir.parent) as stage:
        tmp=Path(stage)/"bundle"; tmp.mkdir(); inp=tmp/"inputs"; inp.mkdir()
        exported=copy.deepcopy(job)
        for key in ("source","clean_source","mask"):
            if key in exported:
                src=base/job[key]; dest=Path("inputs")/(key+src.suffix.lower())
                shutil.copyfile(src,tmp/dest); exported[key]=dest.as_posix()
        if "font" in exported.get("style",{}):
            # Fonts are not redistributed; keep a user-selected local dependency explicit.
            exported["style"]["font"]=str((base / exported["style"]["font"]).resolve())
        (tmp/"job.json").write_text(dump(exported),encoding="utf-8")
        result.save(tmp/"figure.png",**meta); mask.save(tmp/"edit-mask.png")
        with Image.open(tmp/"figure.png") as saved:
            check(change_counts(saved,result)[0] == 0,"Output PNG roundtrip failed")
        del result, saved, mask
        (tmp/"annotations.svg").write_bytes(ET.tostring(overlay,encoding="utf-8",xml_declaration=True))
        full=svgroot(size); sub(full,"desc",text="Illustration base (embedded bitmap); leaders, numbers and labels are separately editable SVG elements.")
        group=sub(full,"g",{"id":"apparatus-raster"})
        sub(group,"image",{"width":str(size[0]),"height":str(size[1]),"{%s}href"%XLINK:"data:image/png;base64,"+base64.b64encode(png(svg_base)).decode("ascii")})
        if panel:
            x0,y0,x1,y1=panel["rect"]
            sub(full,"rect",{"id":"replacement-legend-panel","x":str(x0),"y":str(y0),"width":str(x1-x0),"height":str(y1-y0),"fill":panel["background"]})
        if zoom:
            im,(l,t,r,b)=zoom
            sub(full,"image",{"id":"detail-inset","x":str(l),"y":str(t),"width":str(r-l),"height":str(b-t),"{%s}href"%XLINK:"data:image/png;base64,"+base64.b64encode(png(im)).decode("ascii")})
        for child in overlay: full.append(copy.deepcopy(child))
        (tmp/"figure.svg").write_bytes(ET.tostring(full,encoding="utf-8",xml_declaration=True))
        qa.update({"status":"automatic_pass_visual_review_required","mode":mode,"size_px":list(size),
                   "approved_pixels":approved,"protected_pixels":size[0]*size[1]-approved,
                   "outside_changed_pixels":outside,"changed_pixels":changed,
                   "source_sha256":original_sha,"result_sha256":source_name((tmp/"figure.png").read_bytes()),
                   "component_map":[dict(id=v[0],text=v[1],anchor=v[2],component=v[4]) for v in rows]})
        if panel:
            qa["footer_review"]=panel
        if bounds:
            x0,y0,x1,y1=bounds
            qa["apparatus"]={"source":"author-supplied bounds","bbox":list(bounds),"area_fraction":(x1-x0)*(y1-y0)/(size[0]*size[1]),"margins_ltrb_px":[x0,y0,size[0]-x1,size[1]-y1]}
        if zoom:
            qa["inset"]={"source_rect":inset["source_rect"],"target_rect":inset["target_rect"],"method":"registered source crop; uniform Lanczos magnification; no generated detail"}
        qa["files"]={p.relative_to(tmp).as_posix():source_name(p.read_bytes())
                     for p in (*tmp.iterdir(), *inp.iterdir()) if p.is_file()}
        (tmp/"edit-check.json").write_text(dump(qa),encoding="utf-8")
        (tmp/"check.md").write_text(
          f"# Edit checks\n\n- Canvas: {size[0]} × {size[1]}; protected pixels changed: {outside}.\n"
          f"- {len(rows)} consecutive unique label IDs, {qa['leaders']} routed leaders; no measured intersections/overlaps.\n"
          "- Source file is not overwritten. PNG comparison is decoded 8-bit RGBA, all four channels.\n"
          "- Confirm label identities, translations, anchors, contrast and print-size legibility against the source before publication.\n"
          "- The apparatus is an embedded bitmap, not an inferred vector/3D reconstruction.\n"+
          (f"- MANUAL FOOTER REVIEW: {panel['warning']} Region {panel['rect']}.\n" if panel else ""),encoding="utf-8")
        tmp.rename(outdir)
    return qa


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--job",type=Path,required=True);p.add_argument("--outdir",type=Path,required=True)
    args=p.parse_args()
    try:
        print(dump(process(args.job,args.outdir)))
    except (OSError,ValueError,TypeError,KeyError) as exc:
        p.exit(2,f"REVIEW REQUIRED: {exc}\n")


if __name__=="__main__":
    main()
