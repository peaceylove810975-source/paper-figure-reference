"""Local foreground comparison. A hypothesis from white paper is distinct from a reviewed mask."""
from pathlib import Path
import math

from figure_overlay import check
from figure_bundle import digest, member

THRESHOLDS = (195, 210, 225, 235)
MAX_AXIS = 2560


def configure(parser):
    src = parser.add_mutually_exclusive_group()
    src.add_argument("--source-mask", type=Path, help="校准原图等大的灰度 PNG。255 主体、0 背景、128 不计")
    src.add_argument("--white-box", type=int, nargs=4, metavar=("LEFT","TOP","RIGHT","BOTTOM"),
                     help="仅用于白底图。框住完整主体、避开文字，按多个阈值估算轮廓")
    parser.add_argument("--ignore-red", action="store_true", help="仅附加于 --white-box，忽略红色引线及其边缘")
    parser.add_argument("--min-source-overlap", type=float, help="明确指定与原图的最低交并比。多个阈值时取最小值")


def options(args):
    mask, box = getattr(args,"source_mask",None), getattr(args,"white_box",None)
    ink = getattr(args,"ignore_red",False)
    limit = getattr(args,"min_source_overlap",None)
    check(not (box and mask), "原图掩膜和白底估计只可选其一")
    check(not ink or box, "--ignore-red 需要 --white-box")
    if limit is not None:
        check(bool(mask or box) and math.isfinite(limit) and 0 <= limit <= 1,
              "--min-source-overlap 需要 --source-mask 或 --white-box，范围为 0 到 1")
    return mask, box, ink, limit


def source(reference, wh, mask, box, ink):
    from PIL import Image, ImageChops, ImageFilter
    w,h = wh
    x,y,right,bottom = box or (0,0,w,h)
    check(0 <= x < right <= w and 0 <= y < bottom <= h,"白底框超出原图或为空")
    a,b = right-x, bottom-y
    pitch = max(1., max(a,b)/MAX_AXIS)
    size = (max(1, round(a/pitch)), max(1, round(b/pitch)))
    info = dict(box_px=[x,y,right,bottom], grid=list(size),
                source_px_per_sample=[a/size[0],b/size[1]], ignore_red=bool(ink))
    if mask:
        check(mask.stat().st_size <= 80*1024**2,"原图掩膜过大")
        snapshot = digest(mask)
        with Image.open(mask) as raw:
            check(raw.format=="PNG" and raw.mode in ("1","L") and raw.size==(w,h)
                  and getattr(raw,"n_frames",1)==1 and "transparency" not in raw.info,
                  "请使用与原图同尺寸、不透明的单帧灰度 PNG 掩膜")
            gray = raw.convert("L")
            check(all(i in (0,128,255) or n==0 for i,n in enumerate(gray.histogram())),
                  "原图掩膜只允许 0、128 和 255，请核准边界与忽略区域")
            gray = gray.resize(size,Image.Resampling.NEAREST)
        check(snapshot==digest(mask),"核查时原图掩膜发生变化")
        info.update(method="supplied_mask",mask_sha256=snapshot)
        ignore = gray.point([255 if i==128 else 0 for i in range(256)])
        truth = [(None,gray.point([0]*255+[255]))]
    else:
        with Image.open(reference) as raw:
            check(raw.size==(w,h),"原图尺寸发生变化")
            roi=raw.crop((x,y,right,bottom))
            if "A" in roi.getbands() or "transparency" in roi.info:
                rgba=roi.convert("RGBA")
                roi=Image.new("RGB",rgba.size,"white")
                roi.paste(rgba,mask=rgba.getchannel("A"))
            r,g,b=roi.convert("RGB").resize(size,Image.Resampling.LANCZOS).split()
        info.update(method="white_background_estimate",thresholds=list(THRESHOLDS))
        ignore=Image.new("L",size,0)
        if ink:
            # Require saturated red ink. A channel difference alone also removes
            # warm metal, brick and amber faces, inflating apparent agreement.
            bound=ImageChops.lighter(g,b).point([min(255,3*i//2+12) for i in range(256)])
            red=ImageChops.subtract(r,bound).point([0]+[255]*255)
            strong=ImageChops.darker(red,r.point([0]*131+[255]*125))
            ignore=strong.filter(ImageFilter.MaxFilter(5))
        low=ImageChops.darker(r,ImageChops.darker(g,b))
        truth=[(t,ImageChops.subtract(low.point([255]*t+[0]*(256-t)),ignore)) for t in THRESHOLDS]
    info["ignored_samples"]=ignore.histogram()[255]
    known = size[0]*size[1]-info["ignored_samples"]
    for _,fg in truth:
        check(0 < fg.histogram()[255] < known,"缺少可比较的主体或背景，请提供已核准的掩膜")
    return info,truth,ignore


def project_model(folder, shot, info):
    from PIL import Image
    view,cal = shot["viewport"],shot["calibration"]
    s=view["scale"]
    left=cal["axis_x"]+view["center"][0]-view["width"]*.5/s
    top=cal["origin_y"]+view["center"][1]-view["height"]*.5/s
    x,y,right,bottom = info["box_px"]
    px,py = info["source_px_per_sample"]
    matrix=(s*px,0,(x-left)*s,0,s*py,(y-top)*s)
    with Image.open(member(folder,"model.png")) as raw:
        alpha=raw.getchannel("A")
        bounds=alpha.point([0]*128+[255]*128).getbbox()
        check(bounds is not None,"模型没有可辨认的投影")
        a,b,c,d=bounds
        spill=max(0.,x-(left+a/s),y-(top+b/s),left+c/s-right,top+d/s-bottom)
        predicted=alpha.transform(tuple(info["grid"]),Image.Transform.AFFINE,matrix,
                                  resample=Image.Resampling.BILINEAR,fillcolor=0)
    return predicted.point([0]*128+[255]*128),spill


def compare(args, folders, shots, dest):
    mask,box,ink,limit=options(args)
    if not mask and not box:
        return None
    from PIL import Image, ImageChops
    cal=shots[0]["calibration"]
    info,truth,ignore=source(args.reference,cal["size_px"],mask,box,ink)
    info.update(trials=[],minimum_requested=limit)
    for tag,folder,shot in zip("AB",folders,shots):
        pred,spill=project_model(folder,shot,info)
        scores=[]
        predicted=ImageChops.subtract(pred,ignore)
        seen=predicted.histogram()[255]
        for threshold,target in truth:
            n=target.histogram()[255]
            both=ImageChops.darker(target,predicted)
            common=both.histogram()[255]
            union=n+seen-common
            scores.append(dict(threshold=threshold,intersection=common,union=union,
                               missing=n-common,extra=seen-common,iou=round(common/union,6)))
            if threshold in (None,210):
                filename=f"silhouette-{tag}.png"
                delta=Image.new("RGB",target.size,"white")
                for layer,col in ((ignore,"#E3E8EF"),(target,"#BA3058"),(predicted,"#008B99"),(both,"#41526A")):
                    delta.paste(col,(0,0,*delta.size),layer)
                delta.save(dest/filename)
        values=[row["intersection"]/row["union"] for row in scores]
        info["trials"].append(dict(tag=tag,file=filename,scores=scores,minimum=round(min(values),6),
                   maximum=round(max(values),6),outside_px=round(spill,4),clipped=spill>.5,
                   below_limit=limit is not None and min(values)<limit,empty=seen==0))
    return info


def explain(info, shots):
    if info is None:
        return []
    lines=["","## 与原图可见轮廓对照","",
           "深灰为共有区域，玫红为原图有而模型缺少，青色为模型多出，浅灰为忽略。忽略区不计分。"]
    if info["method"]=="white_background_estimate":
        lines+=["白底区域按三个颜色通道的最小值取前景。四个阈值分别计算，差异图使用 210。"
                "浅色零件、阴影、文字和压缩噪声会影响判断，结果仅供定位。"]
        if info["ignore_red"]:
            lines+=["忽略条件为 R 大于 130 且大于 1.5 × max(G,B) + 12，再向外扩展两格。红色零件也可能被排除。"]
    else:
        lines+=["以提供的掩膜为准，须另行核对掩膜是否来自同一原图。"]
    lines += [f'采样网格 {info["grid"][0]} × {info["grid"][1]}，忽略 {info["ignored_samples"]} 格。'
              "轮廓不能验证内部结构或颜色。超出比较框的投影须扩大框后重新核验。","",
              "|交付|阈值|交并比|原图独有|模型独有|","|---|---:|---:|---:|---:|"]
    for record,shot in zip(info["trials"],shots):
        tag=record["tag"]
        for score in record["scores"]:
            lines.append(f'|[{tag}]({record["file"]})|{score["threshold"] or "掩膜"}|{score["iou"]}|'
                         f'{score["missing"]}|{score["extra"]}|')
        for key,msg in (("clipped",f'模型超出比较框约 {record["outside_px"]:g} 原图像素，框内分数不代表整体'),
                        ("empty","未采到模型的有效前景"),
                        ("below_limit",f'与原图的最低轮廓交并比小于 {info["minimum_requested"]}')):
            if record[key]:
                shot["issues"].append(dict(labels=[],code="source_"+key,level="conflict",reason=msg))
    return lines
