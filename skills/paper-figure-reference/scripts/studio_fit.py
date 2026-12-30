"""Compile measured orthographic front/side observations into an ordinary studio blueprint.

Observation units stay in the front image coordinate system. The optional
physical scale affects the GLB export only. All numeric checks can be repeated
from the stored observations without running an agent or importing an image.
"""
from pathlib import Path
import math
from tempfile import TemporaryDirectory
from studio_geometry import (MAX_PARTS, camera, calibration, vector, number, string,
                             keys, canonical, sha, compile_scene, project)


def require(cond,why):
    if not cond:
        raise ValueError(why)


def coordinates(trace,cal,name):
    t=keys(trace,"x top bottom width",name)
    w,h=cal["size_px"]
    top=number(t.get("top"),name+".top",0,h)
    return dict(x=number(t.get("x",cal["axis_x"]),name+".x",0,w),top=top,
                bottom=number(t.get("bottom"),name+".bottom",top+.0001,h),
                width=number(t.get("width"),name+".width",.01,w))


def side_view(doc,front):
    side=keys(doc["side"],"reference azimuth elevation same_length_px tolerance_px evidence","side")
    evidence=string(side.get("evidence"),"side.evidence",500)
    sign=number(side.get("azimuth"),"side.azimuth",-90,90)
    require(abs(sign)==90,"侧视图必须与正视图正交，方位角取 90 或 -90°")
    pitch=number(side.get("elevation"),"side.elevation",-75,75)
    pixel_f,pixel_s=vector(side.get("same_length_px"),2,"side.same_length_px")
    side_cal=calibration(dict(reference=side.get("reference")),camera({}))
    require(5<=pixel_f<=max(front["size_px"]) and 5<=pixel_s<=max(side_cal["size_px"]),
            "两幅图必须提供同一已知长度对应的像素跨度")
    require(side_cal["source_sha256"]!=front["source_sha256"],"正面与侧面不能使用同一份原图")
    ratio=pixel_f/pixel_s
    require(.01<=ratio<=100,"视图比例相差过大，请核对共用尺度")
    if "mm_per_unit" in side_cal:
        require("mm_per_unit" in front and math.isclose(side_cal["mm_per_unit"],front["mm_per_unit"]*ratio,
                rel_tol=.01),"正、侧视图比例尺不一致")
    tol=number(side.get("tolerance_px",3.),"side.tolerance_px",.01,25.)
    return side_cal,camera({"view":dict(azimuth=sign,elevation=pitch)}),ratio,tol


def solve(doc):
    keys(doc,"observations evidence assumptions reference view side parts relations language detail opening unreviewed lighting legend","observations")
    require(type(doc.get("observations"))==int and doc["observations"]==1,"观测格式需为整数 1")
    require(type(doc.get("unreviewed",False)) is bool,"unreviewed 应为布尔值")
    cam=camera(doc)
    front=calibration(doc,cam)
    require(front and "elevation" in doc.get("view",{}) and abs(cam.elevation)<=75,
            "观测建模需原图校准和明确的俯仰角，范围为 ±75°")
    parts=doc.get("parts")
    require(isinstance(parts,list) and 1<=len(parts)<=MAX_PARTS,"没有可用于建模的零件，或数量超限")
    pair=side_view(doc,front) if "side" in doc else None
    if pair:
        sc,sidecam,ratio,tol=pair
    result={k:v for k,v in doc.items() if k in
            ("evidence","assumptions","reference","view","opening","language","detail","relations","lighting","legend")}
    result.update(blueprint=1,unit="relative",parts=[])
    matched=[]
    unknown=[]
    cx,cy=front["axis_x"],front["origin_y"]
    sw,sh=front["size_px"]
    for entry in parts:
        require(isinstance(entry,dict),"零件观测应为对象")
        p=dict(entry)
        ident=string(p.get("id"),"id",48)
        kind=p.get("kind")
        other=p.pop("side_trace",None)
        if "trace" not in p:
            require(other is None,"只有正面同时可见的零件才能配对")
            result["parts"].append(p)
            unknown.append(ident)
            continue
        obs=p.pop("trace")
        require(isinstance(obs,dict),f"{ident} 的 trace 需要坐标")
        require(not any(k in p for k in ("center","radius","xy","z","start","end","size","points")),
                f"{ident} 已用 trace 标定，禁止再声明三维位置或尺寸")
        if other is not None:
            require(pair and isinstance(other,dict),f"{ident} 的 side_trace 需要侧视图标定")
            require("depth" not in obs and "depth_size" not in p,f"{ident} 深度已由侧视图确定")
        else:
            unknown.append(ident)
        errors={}
        def world(u,v,side_x,side_y,key,depth=0.):
            x=number(u,"x",0,sw)-cx
            v=number(v,"y",0,sh)
            if other is not None:
                sx=number(side_x,"side.x",0,sc["size_px"][0])
                sy=number(side_y,"side.y",0,sc["size_px"][1])
                depth=(sx-sc["axis_x"])*ratio*sidecam.basis[0][1]
            dep=number(depth,"depth",-2*sw,2*sw)
            z=(cy-v+dep*cam.basis[1][1])/(-cam.basis[1][2])
            pt=[x,dep,z]
            if other is not None:
                yhat=sc["origin_y"]+project(sidecam.basis,pt)[1]/ratio
                errors[key]=round(yhat-sy,6)
            return pt

        if kind in ("pipe","path"):
            keys(obs,"points width depth",ident+".trace")
            points=obs.get("points")
            require(isinstance(points,list) and 2<=len(points)<=80,"中心线需要 2–80 个对应点")
            width=number(obs.get("width"),"width",.01,sw)
            if other is not None:
                keys(other,"points width",ident+".side_trace")
                sp=other.get("points")
                require(isinstance(sp,list) and len(sp)==len(points),"正、侧两张中心线点数要一致且顺序相同")
                errors["width"]=round(width/ratio-number(other.get("width"),"side.width",.01,sc["size_px"][0]),6)
            pts=[]
            for i,point in enumerate(points):
                sx,sy=vector(sp[i],2,"side point") if other is not None else (None,None)
                pts.append(world(*vector(point,2,"point"),sx,sy,"point_"+str(i),obs.get("depth",0.)))
            p.update(points=pts,radius=width/2)
        elif "left" in obs or "right" in obs:
            require(other is None and kind in ("tube","cylinder"),"水平轴零件请用 trace.depth，或用 pipe 的多点观测")
            p["trace"]=obs
            width=number(obs.get("diameter"),"diameter",.01,sh)
        else:
            require(kind in ("cylinder","tube","vessel","liquid","box","tank"),f"{ident} 不支持这种轮廓，请采用三维坐标")
            depth=obs.get("depth",0.)
            m=coordinates({k:v for k,v in obs.items() if k!="depth"},front,ident+".trace")
            width=m["width"]
            if other is not None:
                require("x" in other and "x" in obs,"双视图应明确填写各自轴心 x")
                s=coordinates(other,sc,ident+".side_trace")
            else:
                s=dict(x=None,top=None,bottom=None)
            x,y,top=world(m["x"],m["top"],s["x"],s["top"],"top",depth)
            _,_,bottom=world(m["x"],m["bottom"],s["x"],s["bottom"],"bottom",depth)
            if kind in ("box","tank"):
                require(p.get("yaw",0)==0,"矩形件须正对标定轴")
                size_y=s["width"]*ratio if other is not None else number(p.pop("depth_size",None),"depth_size",.01)
                p.update(center=[x,y,(top+bottom)/2],size=[width,size_y,top-bottom])
            else:
                if other is not None:
                    errors["width"]=round(width/ratio-s["width"],6)
                p["trace"]=dict(m,depth=y)
        if "wall" in p and kind in ("tube","vessel","pipe"):
            require("inner" not in p,"wall 壁厚与 inner 内半径只需提供其一")
            p["inner"]=width/2-number(p.pop("wall"),"wall",.0001,width/2-.0001)
        if other is not None:
            key=max(errors,key=lambda k:abs(errors[k]))
            peak=abs(errors[key])
            require(peak<=tol,f"{ident} 侧视 {key} 重投影偏差 {peak:.3f} px，超过 {tol:g} px。核对对应关系、正负方向与共同尺度")
            matched.append(dict(id=ident,residuals_px=errors,max_px=peak))
        result["parts"].append(p)
    require(not pair or matched,"提供了侧视图，但没有任何成对的 side_trace")
    report=dict(matched=matched,unpaired=unknown,
                max_residual_px=max((m["max_px"] for m in matched),default=None),
                front_px_per_side_px=ratio if pair else None,mm_per_unit=front.get("mm_per_unit"))
    result["reconstruction"]=dict(input=doc,fit=report)
    return result


def verify_solution(job):
    record=keys(job["reconstruction"],"input fit","reconstruction")
    require(canonical(solve(record.get("input")))==canonical(job),
            "模型与重算的观测解不一致。请改原始观测再运行 fit")


def starter(measured):
    """Unconfirmed traces only. No invisible bores or materials are invented."""
    ref=measured["reference"]
    if ref["axis_x"] is None or measured["elevation"] is None or not measured["traces"]:
        return None
    if abs(measured["elevation"])>75:
        return None
    # One outer silhouette and candidate shafts. Avoid filling every
    # nested radius with overlapping solid cylinders.
    rods=[n for n in measured["traces"] if n.startswith("R")]
    layers=[n for n in measured["traces"] if n.startswith("L")]
    shell=max(layers,key=lambda k:measured["traces"][k]["width"]) if layers else None
    selected=([shell] if shell else [])+rods[:18]
    if not selected:
        return None
    return dict(observations=1,reference="measured",unreviewed=True,
                view={"elevation":measured["elevation"]},
                evidence="未确认的图面轮廓，仅用于检查外形。应先核对原图再决定是否采用。",
                assumptions=["竖直候选暂按不透明圆柱示意，深度为零。重叠部分不代表实际结构。",
                             "核清标注、截面、遮挡和投影后删除不相干候选，补充漏件、材质与约束，再移除 unreviewed。"],
                parts=[dict(id="candidate_"+n,kind="cylinder",match=n,segments=32,
                            material="matte" if n==shell else "teal") for n in selected])


def references(scene,front,side):
    from studio import validate_reference
    from figure_bundle import digest
    state=validate_reference(scene,front)
    record=scene.job.get("reconstruction",{}).get("input",{})
    observation=record.get("side")
    if not observation:
        require(side is None,"单视图不接受 --side-reference")
        return state
    require(side is not None,"双视图重建需要 --side-reference 指向原侧视图")
    cal=observation["reference"]
    require(side.is_file() and side.stat().st_size<=150*1024**2 and digest(side)==cal["source_sha256"],
            "侧视图摘要不一致，请核对来源")
    from PIL import Image
    with Image.open(side) as img:
        require(list(img.size)==cal["size_px"],"侧视图像素尺寸不符")
    return state


def read_job(path,candidates):
    from studio import read_blueprint,resolve_candidates
    spec=read_blueprint(path)
    if ("observations" in spec and "blueprint" in spec):
        raise ValueError("请选择观测文件或蓝图，不要混用两个入口")
    spec=resolve_candidates(spec,candidates)
    if "observations" in spec:
        spec=solve(spec)
    import json
    require(len((json.dumps(spec,ensure_ascii=False,indent=2)+"\n").encode("utf8"))<=1024**2,
            "展开后蓝图超过 1 MiB，请按子组件拆分或减少路径点")
    return spec


def add_cli(sub):
    p=sub.add_parser("fit",help="将已核实的单视图或双视图观测拟合成可重算蓝图")
    p.add_argument("--job",type=Path,required=True)
    p.add_argument("--reference",type=Path,required=True)
    p.add_argument("--side-reference",type=Path)
    p.add_argument("--candidates",type=Path)
    p.add_argument("--outdir",type=Path,required=True)


def fit(args):
    from figure import save
    plan=read_job(args.job,args.candidates)
    require("reconstruction" in plan,"fit 需要 observations 观测文件")
    scene=compile_scene(plan)
    references(scene,args.reference,args.side_reference)
    out=args.outdir.absolute()
    out.parent.mkdir(parents=True,exist_ok=True)
    report=plan["reconstruction"]["fit"]
    estimates=[]
    for obj in scene.meshes:
        low,high=obj.bounds
        spans=[round(b-a,6) for a,b in zip(low,high)]
        row=dict(id=obj.spec["id"],bounding_box_units=spans)
        if report["mm_per_unit"]:
            row["estimated_bbox_mm"]=[round(x*report["mm_per_unit"],6) for x in spans]
        estimates.append(row)
    draft=bool(plan["reconstruction"]["input"].get("unreviewed"))
    with TemporaryDirectory(dir=out.parent,prefix=".fit-") as d:
        stage=Path(d)/"solved"
        stage.mkdir()
        save(stage/"blueprint.json",plan)
        save(stage/"fit.json",dict(report,geometry_sha256=sha(canonical(plan)),
                                  objects=estimates,draft_only=draft,semantic_review="required",
                                  note="包围盒仅表示建模结果。比例尺、投影方式、隐藏面与对应关系仍须查证。"))
        require(not out.exists() and not out.is_symlink(),"请用新的拟合目录")
        stage.rename(out)
    return dict(status="fitted",outdir=str(out),parts=len(estimates),paired=len(report["matched"]),
                max_residual_px=report["max_residual_px"],mm_per_unit=report["mm_per_unit"],
                draft_only=draft,semantic_review="required",files=["blueprint.json","fit.json"])
