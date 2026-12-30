"""Independent, source-coordinate audit of one or two calibrated reconstructions.

The ID pass tells us where the *drawn* callouts landed. The original supplies
independent endpoints. A separate manifest, if provided, is the only ground
truth for words and dimensions. An automatic check never certifies meaning.
"""
import base64
import io
import math
import statistics
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape

from studio import read_blueprint, validate_reference
from studio_geometry import compile_scene, project, number, keys, vector, string
from figure_bundle import verify, read, member, digest
from figure_overlay import check


def add_cli(sub):
    p=sub.add_parser("audit",help="按原图坐标核对最终落点、编号、端部和两次独立重建的差异")
    p.add_argument("--bundle",type=Path,required=True)
    p.add_argument("--against",type=Path,help="可选的另一次独立交付，按原图编号配对")
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--expect",type=Path,help="独立核准的编号、原图落点与端部关系 JSON")
    p.add_argument("--outdir",type=Path,required=True)
    p.add_argument("--tolerance",type=float,help="落点误差容许值，单位为原图像素")
    p.add_argument("--min-overlap",type=float,help="同时用 --against 时可明确指定轮廓交并比下限，0 到 1")
    from studio_foreground import configure
    configure(p)
    p.add_argument("--strict",action="store_true",help="出现冲突或缺少可比证据时退出 2")


def inverse(view,cal,x,y):
    return [(p-d*.5)/view["scale"]+c+k for p,d,c,k in
            zip((x,y),(view["width"],view["height"]),view["center"],(cal["axis_x"],cal["origin_y"]))]


def snapshot(folder,reference):
    folder=folder.resolve(strict=True)
    qa=verify(folder)
    check(qa["automatic"]=="pass" and qa["metrics"].get("mode")=="blueprint",
          "需提供可重新核验的三维蓝图目录。"+qa.get("reason",""))
    q=read(folder,"quality.json")
    bp=read_blueprint(member(folder,"blueprint.json"))
    scene=compile_scene(bp)
    check(validate_reference(scene,reference)=="matched","仅支持校准到同一原图的蓝图")
    cal,view=scene.calibration,q["viewport"]
    endpoints=q["layout"]["labels"]
    result=[]
    for row in endpoints:
        spec=scene.meshes[row["part_id"]-1].spec
        original=spec["label"].get("pin")
        pos=inverse(view,cal,*row["points"][-1])
        item=dict(number=row["number"],text=row["text"],part_id=row["part_id"],part=row["id"],kind=spec["kind"],side=row["side"],
                  target_px=original,actual_px=[round(a,4) for a in pos],
                  placement_error_px=round(math.dist(pos,original),3) if original else None)
        # Compare projected *axis* ends, not the outside silhouette of a bevel or ellipse.
        if spec["kind"] in ("cylinder","tube","vessel","liquid") and "z" in spec:
            xy=spec.get("xy",[0,0])
            bottom,top=(project(scene.camera.basis,(*xy,z)) for z in spec["z"])
            item["axis_px"]=dict(top=round(top[1]+cal["origin_y"],4),
                bottom=round(bottom[1]+cal["origin_y"],4),x=round(top[0]+cal["axis_x"],4),
                width=round(spec["radius"]*2,4))
        result.append(item)
    return dict(draft=q["draft"],model_sha256=q["files"]["model.glb"],
                blueprint_sha256=q["files"]["blueprint.json"],calibration=cal,viewport=view,
                hidden=q["layout"]["hidden_parts"],near_markers=q["layout"].get("near_markers",[]),
                parts=qa["metrics"]["parts"],
                labels=sorted(result,key=lambda r:r["number"] or 0),relations=q["geometry"]["relations"])


def expectation(spec,cal):
    keys(spec,"reference_sha256 labels deltas","expect")
    check(spec.get("reference_sha256")==cal["source_sha256"],"验收表与本次原图不匹配")
    labels=spec.get("labels",[])
    delta=spec.get("deltas",[])
    check(isinstance(labels,list) and 1<=len(labels)<=24 and isinstance(delta,list) and len(delta)<=80,
          "验收表需有 1–24 条编号标注，最多 80 条端部关系")
    wanted={}
    for row in labels:
        keys(row,"number text pin side","expect.labels")
        n=row.get("number")
        check(type(n)==int and 1<=n<=999 and n not in wanted,"验收表编号无效或重复")
        pt=vector(row.get("pin"),2,"expect.pin")
        check(all(0<=x<d for x,d in zip(pt,cal["size_px"])),"验收表原图落点越界")
        if "text" in row:
            string(row["text"],"expect.text",64)
        check(row.get("side","left") in ("left","right"),"验收表 side 需为 left 或 right")
        wanted[n]=row
    for rule in delta:
        keys(rule,"a b end min_px max_px","expect.deltas")
        a,b=rule.get("a"),rule.get("b")
        check(type(a)==type(b)==int and a in wanted and b in wanted and a!=b,"端部关系引用了错误的编号")
        check(rule.get("end") in ("top","bottom","x","width"),"端部关系用 top/bottom/x/width")
        low=number(rule.get("min_px"),"min_px")
        number(rule.get("max_px"),"max_px",low)
    return wanted,delta


def observed(reference,tmp):
    from blueprint_measure import measure
    from glyph_match import suggest
    obs=measure(reference,tmp)
    pins={p["id"]:[p["x"],p["y"]] for p in obs["pins"]}
    legs={x["id"]:x for x in obs.get("leaders",[])}
    matched={}
    repeated=set()
    for hint in suggest(reference,obs):
        n=hint.get("number_hint")
        leader=legs.get(hint["leader_id"],{})
        pid=leader.get("pin_id")
        if not n or pid not in pins:
            continue
        if n in matched:
            repeated.add(n)
        matched[n]=dict(number=n,pin=pins[pid],pin_id=pid,leader_id=leader["id"],
                        block_id=hint["block_id"],source="shape_hint")
    return pins,{n:v for n,v in matched.items() if n not in repeated}


def assess(one,wanted,deltas,tol,independent):
    rows=one["labels"]
    mapping={r["number"]:r for r in rows if r["number"] is not None}
    issues=[]
    def issue(level,code,nums,why):
        issues.append(dict(level=level,code=code,labels=list(nums),reason=why))
    if one["draft"]:
        issue("review","draft",[],"只收到构图草稿")
    if one.get("near_markers"):
        issue("review","close_markers",[],"引线靠近另一标记，请放大查看是否容易误读")
    if not mapping or len(mapping)!=len(rows):
        issue("review","without_number",[],"有标注未编号或没有可比标注")
    if not wanted:
        issue("review","no_source_index",[],"无法可靠配对原图编号，可补独立验收表")
    if independent:
        for n in sorted(mapping.keys()-wanted.keys()):
            issue("conflict","unexpected",[n],"交付多出该编号")
    for n,expected in wanted.items():
        row=mapping.get(n)
        if row is None:
            issue("conflict" if independent else "review","missing",[n],"未找到原图对应的标注")
            continue
        err=math.dist(row["actual_px"],expected["pin"])
        row.update(source_error_px=round(err,3),source_pin=expected["pin"])
        if err>tol:
            issue("conflict","source_pin",[n],f"标注与原图对应点偏离 {err:.2f} px")
        if "text" in expected and row["text"]!=expected["text"]:
            issue("conflict","legend_text",[n],"与验收文字不同")
        if "side" in expected and row["side"]!=expected["side"]:
            issue("conflict","legend_side",[n],"和指定的引线侧不同")
    for n,row in mapping.items():
        if n not in wanted and not independent:
            issue("review","unmatched",[n],"该编号缺少独立点位")
        if row["placement_error_px"] is not None and row["placement_error_px"]>tol:
            issue("conflict","mask_snap",[n],"标记为寻找可见像素移动过远")
    measured=[]
    for rule in deltas:
        a,b,end=rule["a"],rule["b"],rule["end"]
        if not all(mapping.get(n,{}).get("axis_px") for n in (a,b)):
            issue("conflict","no_axis",[a,b],"缺少可比的竖直轴端点")
            continue
        val=round(mapping[a]["axis_px"][end]-mapping[b]["axis_px"][end],4)
        ok=rule["min_px"]-1.e-4<=val<=rule["max_px"]+1.e-4
        measured.append(dict(rule,value_px=val,passed=ok))
        if not ok:
            issue("conflict","delta",[a,b],f"投影差值 {end} 为 {val:g} px，偏离独立验收范围")
    errors=[r["source_error_px"] for r in rows if "source_error_px" in r]
    one.update(issues=issues,deltas=measured,source_matches=len(errors),
               max_error_px=max(errors,default=None),
               median_error_px=round(statistics.median(errors),3) if errors else None)
    return mapping


def difference(a,b,tol):
    result=[]
    for n in sorted(a.keys() | b.keys()):
        if n not in a or n not in b:
            result.append(dict(number=n,changes=["missing"],level="conflict"))
            continue
        left,right=a[n],b[n]
        delta=round(math.dist(left["actual_px"],right["actual_px"]),3)
        changed=[k for k in ("text","side","kind") if left[k]!=right[k]]
        spans={}
        if delta>tol:
            changed.append("position")
        if "axis_px" in left and "axis_px" in right:
            for k,x in left["axis_px"].items():
                spans[k]=round(right["axis_px"][k]-x,4)
                if abs(spans[k])>tol:
                    changed.append(k)
        elif ("axis_px" in left)!=("axis_px" in right):
            changed.append("axis")
        level=("conflict" if any(k in changed for k in ("text","position")) else
               "review" if changed else "consistent")
        result.append(dict(number=n,anchor_distance_px=delta,axis_delta_px=spans,
                           changes=changed,level=level))
    return result


def overlap(folders,shots):
    """Compare ID passes, not RGB or the reflowed page. Include off-canvas extras.

    At most 2048 samples on the long axis. Each model has its own scale,
    calibration and object order. Unnumbered surfaces still count as foreground.
    """
    from PIL import Image,ImageChops
    areas=[]
    for shot in shots:
        view,cal=shot["viewport"],shot["calibration"]
        areas.append((*inverse(view,cal,0,0),*inverse(view,cal,view["width"],view["height"])))
    left,top=min(a[0] for a in areas),min(a[1] for a in areas)
    width=max(a[2] for a in areas)-left
    height=max(a[3] for a in areas)-top
    pitch=max(width,height)/2048
    check(0<pitch<math.inf,"投影比较的比例异常")
    size=(max(1,math.ceil(width/pitch)),max(1,math.ceil(height/pitch)))
    ids=sorted(set(r["number"] for shot in shots for r in shot["labels"] if r["number"] is not None))
    maps=[]
    for folder,shot,(x,y,_,_) in zip(folders,shots,areas):
        grid=shot["viewport"]["scale"]
        lut=[0]+[255]*255
        for r in shot["labels"]:
            if r["number"] is not None:
                lut[r["part_id"]]=ids.index(r["number"])+1
        matrix=(grid*pitch,0,(left-x)*grid,0,grid*pitch,(top-y)*grid)
        with Image.open(member(folder,"parts.png")) as mask:
            maps.append(mask.point(lut).transform(size,Image.Transform.AFFINE,matrix,
                                                 resample=Image.Resampling.NEAREST,fillcolor=0))
    a,b=maps
    u,v=a.histogram(),b.histogram()
    fg=sum(ImageChops.darker(a,b).histogram()[1:])
    both=ImageChops.difference(a,b).point([255]+[0]*255)
    agree=ImageChops.multiply(a,both).histogram()
    def score(aa,bb,inter):
        union=aa+bb-inter
        return dict(a=aa,b=bb,intersection=inter,union=union,
                    iou=round(inter/union,6) if union else None)
    result=score(sum(u[1:]),sum(v[1:]),fg)
    result.update(grid=list(size),source_px_per_sample=round(pitch,7),
        numbered=[dict(number=n,**score(u[i],v[i],agree[i])) for i,n in enumerate(ids,1)])
    return result


def overlay(reference,folders,shots,dest):
    """Embed the unchanged original and independently derived ID outlines locally."""
    from PIL import Image,ImageFilter,ImageChops
    from figure_overlay import image_size
    raw=reference.read_bytes()
    mime,w,h=image_size(raw)
    enc=lambda data:base64.b64encode(data).decode("ascii")
    with dest.open("x",encoding="utf-8",newline="\n") as out:
        print(f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
              f'width="{w}" height="{h}" viewBox="0 0 {w} {h}">',file=out)
        print(f'<image id="reference" x="0" y="0" width="{w}" height="{h}" '
              f'xlink:href="data:{mime};base64,{enc(raw)}" opacity=".75"/>',file=out)
        for name,color,folder,one in zip(("A","B"),("#037B94","#BF3A82"),folders,shots):
            view=one["viewport"]
            x,y=inverse(view,one["calibration"],0,0)
            with Image.open(folder/"parts.png") as mask:
                # ID differences give per-part contours, including interior edges.
                thumb=mask.copy()
                thumb.thumbnail((1900,1900),Image.Resampling.NEAREST)
                edges=ImageChops.difference(thumb.filter(ImageFilter.MaxFilter(3)),
                                             thumb.filter(ImageFilter.MinFilter(3)))
                rgba=Image.new("RGBA",thumb.size,color)
                rgba.putalpha(edges.point([0]+[216]*255))
                buf=io.BytesIO()
                rgba.save(buf,format="PNG")
            print(f'<g id="trial-{name}" fill="none" stroke="{color}" stroke-width="1.5">',
                  f'<image x="{x}" y="{y}" width="{view["width"]/view["scale"]}" '
                  f'height="{view["height"]/view["scale"]}" preserveAspectRatio="none" '
                  f'xlink:href="data:image/png;base64,{enc(buf.getvalue())}"/>',file=out)
            for row in one["labels"]:
                x,y=row["actual_px"]
                if "source_pin" in row:
                    u,v=row["source_pin"]
                    print(f'<path stroke="#B82316" d="M {x} {y} L {u} {v}"/>',file=out)
                title=escape(str(row["number"] or "")+" "+row["text"])
                print(f'<circle cx="{x}" cy="{y}" r="{6 if name=="A" else 9}"><title>{title}</title></circle>',file=out)
            print("</g>",file=out)
        print("</svg>",file=out)


def audit(args):
    from figure import save
    out=args.outdir.absolute()
    check(not out.exists() and not out.is_symlink(),"请为本次核查指定新目录")
    folders=[args.bundle.resolve(strict=True)]
    if args.against:
        second=args.against.resolve(strict=True)
        check(not second.samefile(folders[0]),"比较需要两个不同的交付目录")
        folders.append(second)
    check(not any(folder in out.resolve().parents for folder in folders),"核查目录应当在交付包之外")
    minimum=getattr(args,"min_overlap",None)
    if minimum is not None:
        check(bool(args.against),"--min-overlap 仅用于两份同时比较的交付")
        minimum=number(minimum,"min_overlap",0,1)
    shots=[snapshot(folder,args.reference) for folder in folders]
    cal=shots[0]["calibration"]
    tol=number(args.tolerance if args.tolerance is not None else min(10,max(3,.004*max(cal["size_px"]))),
               "tolerance",0,100)
    out.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=out.parent,prefix=".audit-") as d:
        tmp=Path(d)
        if args.expect:
            wanted,delta=expectation(read_blueprint(args.expect),cal)
            authority="supplied_manifest"
            n_pins=None
        else:
            detected,wanted=observed(args.reference,tmp/"survey")
            authority="glyph_hypotheses"
            n_pins=len(detected)
            delta=[]
        pairs=[assess(one,wanted,delta,tol,authority=="supplied_manifest") for one in shots]
        diffs=difference(*pairs,tol) if len(pairs)>1 else []
        area=overlap(folders,shots) if len(shots)==2 else None
        if area is not None and (area["iou"] is None or min(area["a"],area["b"])==0):
            diffs.append(dict(number="—",changes=["轮廓采样过小，请核对投影单位与尺寸"],level="conflict"))
        elif minimum is not None and area["iou"]<minimum:
            diffs.append(dict(number="—",changes=[f"轮廓交并比低于 {minimum:g}"],level="conflict"))
        stage=tmp/"result"
        stage.mkdir()
        from studio_foreground import compare,explain
        foreground=compare(args,folders,shots,stage)
        extra_lines=explain(foreground,shots)
        issues=[item for s in shots for item in s["issues"]]+diffs
        conflicts=sum(r["level"]=="conflict" for r in issues)
        review=sum(r["level"]=="review" for r in issues)
        status="conflict" if conflicts else "review" if review else "consistent"
        report=dict(format="source-audit-1",status=status,authority=authority,
                    semantic_review="required",tolerance_px=tol,reference_sha256=cal["source_sha256"],
                    detected_pins=n_pins,expected_numbers=sorted(wanted),trials=shots,differences=diffs,
                    conflicts=conflicts,review_items=review,overlap=area,min_overlap=minimum)
        if foreground:
            report["source_silhouette"]=foreground
        overlay(args.reference,folders,shots,stage/"projection.svg")
        check(digest(args.reference)==cal["source_sha256"],"核查期间原图已变动")
        save(stage/"audit.json",report)
        lines=["# 原图坐标核查","",f"核查状态为 {status}。容许误差为 {tol:g} 个原图像素。",
               "判断范围限于编号、落点与指定的投影量，不能证明被遮挡的结构、实际尺度或材质正确。",
               "依据为"+("单独提供的验收表。" if args.expect else "原图字形匹配候选，编号含义仍须查原图。"),
               "","[投影对照图](projection.svg) 内嵌本地原图。蓝绿色表示 A，紫红色表示 B，红线表示落点偏差。请保留在本地。",
               "","|交付|编号|原图横坐标|原图纵坐标|偏差 px|落点移动 px|","|---|---:|---:|---:|---:|---:|"]
        for tag,shot in zip("AB",shots):
            for r in shot["labels"]:
                x,y=r["actual_px"]
                lines.append(f'|{tag}|{r["number"] or "—"}|{x:.2f}|{y:.2f}|{r.get("source_error_px","—")}|'
                             f'{r["placement_error_px"] if r["placement_error_px"] is not None else "—"}|')
        if area is not None:
            lines+=["","## 两份交付在原图坐标系中的重合度","",
               f'可见整体轮廓交并比为 {area["iou"]}。网格为 {area["grid"][0]} × {area["grid"][1]}。',
               "按编号列出可见区域交并比。分件方式不同、遮挡或细杆位置差异都会影响结果。",
               "这项指标只比较两份三维重建，不能证明与原图完全一致，也不能验证内部连接。","",
               "|编号|交并比|交集采样数|并集采样数|","|---|---:|---:|---:|"]
            for row in area["numbered"]:
                lines.append(f'|{row["number"]}|{row["iou"] if row["iou"] is not None else "—"}|'
                             f'{row["intersection"]}|{row["union"]}|')
        lines+=extra_lines
        lines+=["","## 需要检查的差异",""]
        lines += [f'- {t} 编号 {i["labels"]}　{i["reason"]}' for t,shot in zip("AB",shots) for i in shot["issues"]]
        lines += [f'- A/B 编号 {r["number"]}　{", ".join(r["changes"])}' for r in diffs if r["changes"]]
        if not conflicts and not review:
            lines.append("指定范围内未发现超差。请继续核对文字和实验结构。")
        (stage/"review.md").write_text("\n".join(lines)+"\n",encoding="utf-8")
        check(not out.exists() and not out.is_symlink(),"目标已占用")
        stage.rename(out)
    return dict(status=status,conflicts=conflicts,review_items=review,semantic_review="required",
                tolerance_px=tol,authority=authority,outdir=str(out),
                silhouette_iou=area["iou"] if area else None,
                max_errors_px=[shot["max_error_px"] for shot in shots],
                files=["review.md","projection.svg","audit.json"]+
                      ([row["file"] for row in foreground["trials"]] if foreground else []))
