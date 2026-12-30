"""Source-local reconstruction, rendering and independently checkable bundles."""
import hashlib
import io
import json
import math
from pathlib import Path
import subprocess
import tempfile

from studio_geometry import canonical, compile_scene, sha, keys, vector, number
from studio_glb import glb_bytes

HERE = Path(__file__).resolve().parent


def read_blueprint(path):
    if not path.is_file() or path.stat().st_size>1024**2:
        raise ValueError("蓝图和候选表需要不超过 1 MiB 的本地 JSON 文件")
    def unique(pairs):
        result = {}
        for key,value in pairs:
            if key in result:
                raise ValueError(f"重复字段 {key}")
            result[key] = value
        return result
    job = json.loads(path.read_text(encoding="utf-8-sig"),object_pairs_hook=unique)
    if not isinstance(job,dict):
        raise ValueError("蓝图应为一个对象")
    return job


def propose(sample,out):
    """Keep measurements separate from hypotheses. No invented component names."""
    from figure import save
    w,h = sample["size_px"]
    cx = sample["axis_x"]
    traces = {}
    for short,group in (("R","rods"),("L","layers")):
        for i,r in enumerate(sample[group],1):
            x = r["x"] if group=="rods" else (r["x0"]+r["x1"])*.5
            width = r["width_px"] if group=="rods" else r["x1"]-r["x0"]
            if 0<=r["y0"]<r["y1"]<=h and width>0:
                traces[short+str(i)] = dict(x=x,top=r["y0"],bottom=r["y1"],width=width)
    marks = {r["id"]:[r["x"],r["y"]] for r in sample["pins"]}
    base = (sample.get("objects_bbox") or [0,0,w,h])[-1]
    ref = dict(axis_x=cx,origin_y=base,size_px=[w,h],source_sha256=sample["source_sha256"])
    leaders = sample.get("leaders",[])
    review = sample.get("leader_review")
    result = dict(format="measure-1",reference=ref,elevation=sample["elevation_deg"],
                  traces=traces,pins=marks,sections=sample.get("sections",[]),
                  leaders=leaders,legend_blocks=sample.get("legend_blocks",[]),leader_review=review,
                  index_pairs=sample.get("index_pairs",[]),
                  status="hypotheses_only",confidence=sample["confidence"],
                  cautions=["L 可能是对称切边或两根不同的杆。R 可能是壁厚或被遮挡的一段。",
                            "端面取椭圆中心。深度和内部尺寸无法从一个投影唯一确定。",
                            "P 按检测顺序编号，逐条读引线和图例再指派语义。"]+sample["warnings"])
    from studio_fit import starter
    draft = starter(result)
    if draft:
        save(out/"starter.json",draft)
    save(out/"candidates.json",result)
    return dict(status="measurement_only",outdir=str(out),source_sha256=sample["source_sha256"],
                size_px=[w,h],confidence=sample["confidence"],axis_x=cx,elevation=sample["elevation_deg"],
                traces=len(traces),pins=len(marks),leaders=len(leaders),index_pairs=len(result["index_pairs"]),
                semantic_review="required",modified_pixels=0,
                files=["measurement.json","measurement.svg","candidates.json"]+(["leader-review.png"] if review else [])+
                      (["starter.json"] if draft else []),warnings=result["cautions"])


def resolve_candidates(job,path):
    if not path:
        if job.get("reference")=="measured" or any(isinstance(p,dict) and "match" in p
                for p in (job.get("parts") or []) if isinstance(job.get("parts"),list)):
            raise ValueError("引用候选需要 --candidates 指定 measure 产生的 candidates.json")
        return job
    measured = read_blueprint(path)
    if measured.get("format")!="measure-1":
        raise ValueError("需要 measure 命令产生的 candidates.json")
    if job.get("reference")=="measured":
        job["reference"] = measured["reference"]
    elif isinstance(job.get("reference"),dict):
        ref = dict(measured["reference"],**job["reference"])
        if any(ref[k]!=measured["reference"][k] for k in ("source_sha256","size_px")):
            raise ValueError("候选表与原图校准信息不一致")
        job["reference"] = ref
    else:
        raise ValueError('使用候选时请设置 "reference":"measured" 或给出校准字段')
    if job["reference"].get("axis_x") is None:
        raise ValueError("没有可靠中轴，请核实后填写 reference.axis_x")
    view = job.setdefault("view",{})
    if "elevation" not in view:
        if measured["elevation"] is None:
            raise ValueError("俯仰角不明，请依据原图或标明假设后填 view.elevation")
        view["elevation"] = measured["elevation"]
    for p in job["parts"]:
        if "match" in p:
            key = p.pop("match")
            if key not in measured["traces"]:
                raise ValueError(f"找不到轮廓候选 {key}")
            p["trace"] = dict(measured["traces"][key],**p.get("trace",{}))
        label = p.get("label")
        if isinstance(label,dict) and isinstance(label.get("pin"),str):
            key = label["pin"]
            if key.startswith("T"):
                matches=[line for line in measured.get("leaders",[]) if line.get("id")==key]
                if len(matches)!=1 or matches[0].get("confidence") not in ("medium","high") or not matches[0].get("pin_id"):
                    raise ValueError(f"{key} 引线关联不确定，请查看核对页并手动指定原图 pin")
                link=matches[0]
                key=link["pin_id"]
                if sum(line.get("pin_id")==key and line.get("confidence") in ("medium","high")
                       for line in measured["leaders"])!=1:
                    raise ValueError(f"{key} 对应多条引线，请核实后显式指定原图 pin")
                label.setdefault("side",link["side"])
            if key not in measured["pins"]:
                raise ValueError(f"找不到标记候选 {key}")
            label["pin"] = measured["pins"][key]
    if isinstance(job.get("legend"),dict) and job["legend"].get("positions")=="measured":
        from studio_numbered import resolve_positions
        job["legend"]["positions"]=resolve_positions(job,measured)
    return job


def validate_reference(scene,path):
    if not scene.calibration:
        if path:
            raise ValueError("原图核验需要蓝图 reference 校准字段")
        return "none"
    if not path:
        raise ValueError("请用 --reference 指向原图，以免复用另一份输入的校准坐标")
    from figure_bundle import digest
    from PIL import Image
    if path.stat().st_size>150*1024**2 or digest(path)!=scene.calibration["source_sha256"]:
        raise ValueError("原图超限或 SHA-256 不匹配，请重新运行 measure")
    with Image.open(path) as image:
        if list(image.size)!=scene.calibration["size_px"]:
            raise ValueError("参考图像素尺寸不符")
    return "matched"


def write(path,data):
    with path.open("xb") as f:
        f.write(data)


def engine(scene,folder,blender,state,draft,required):
    """Supplement the common paper view with a verified editable Cycles scene."""
    files = ["model.blend","cycles.png","cycles.json"]
    from figure import read_json, windows_memory
    from studio_bands import assemble, run_local, segment_count
    from studio_resume import guard
    count = segment_count(guard(draft,blender=True),draft)
    try:
        with tempfile.TemporaryDirectory(prefix=".cycles-",dir=folder) as d:
            stage = Path(d)
            cmd = [str(blender),"--background","--factory-startup","--disable-autoexec",
                   "-t",str(state["threads"]),"--python-exit-code","8","--python",
                   str(HERE/"studio_blender.py"),"--",str(folder/"model.glb"),str(stage),
                   "draft" if draft else "final",str(count)]
            run_local(cmd,windows_memory)
            meta = read_json(stage/"cycles.json")
            if meta.get("region_request",1)!=count:
                raise ValueError("Cycles 请求记录不符")
            assemble(stage,meta,draft,count)
            if not all((stage/p).is_file() and not (stage/p).is_symlink() for p in files):
                raise ValueError("Blender 文件不全")
            if (meta.get("triangles")!=scene.triangles or not meta.get("reopened") or
                    meta.get("parts")!=[m.spec["id"] for m in scene.meshes]):
                raise ValueError("Blender 回读几何与蓝图不一致")
            for name in files:
                (stage/name).rename(folder/name)
            return dict(status="verified",version=meta.get("version"),reopened=True)
    except (OSError,ValueError,subprocess.SubprocessError) as e:
        if required:
            raise ValueError(f"请求的 Blender 模型未完成，{e}") from e
        return dict(status="failed",reason=type(e).__name__,reopened=False)

def generate(args,out,job):
    from studio_resume import checkpoint,guard
    if args.draft and args.model_required:
        raise ValueError("仅检查草图时请去掉 --model-required，正式交付用新目录")
    saved=getattr(args,"checkpoint",None)
    if saved:
        dest=saved.resolve()
        if dest==out.resolve() or dest in out.resolve().parents or out.resolve() in dest.parents:
            raise ValueError("--checkpoint 与 --outdir 需要独立的新目录")
        checkpoint(saved,job,args)
    try:
        # A required .blend cannot be delivered on the CPU-only path.
        # Postpone before compiling a large scene, but keep CPU-only work available.
        guard(args.draft,blender=bool(args.model_required))
        return _generate(args,out,job)
    except MemoryError as exc:
        if getattr(args,"replay_view",None) is not None or out.exists() or out.is_symlink():
            raise
        reason=str(exc) or "内存分配未完成"
    return checkpoint(out,job,args,reason)


def _generate(args,out,job):
    from figure import save,render_svg
    from figure_auto import renderer,done,save_auto
    import studio_cpu as cpu
    from studio_resume import record as resume_state
    from studio_fit import references
    scene = compile_scene(job)
    if job.get("reconstruction",{}).get("input",{}).get("unreviewed") and not args.draft:
        raise ValueError("自动轮廓只可 --draft，先读图修正结构、补证据并移除 unreviewed")
    reference = references(scene,args.reference,getattr(args,"side_reference",None))
    if args.draft and not args.blender:
        blender,state = None,dict(status="draft_skipped")
    else:
        blender,state = renderer(args)
    if args.model_required and not blender:
        if state.get("status")=="low_commit":
            # Available commit may have dropped during scene compilation.
            raise MemoryError("Blender 启动检查因可用提交额度不足而推迟")
        out.mkdir(parents=True)
        save(out/"blueprint.json",job)
        save(out/"resume.json",resume_state(job,args))
        return save_auto(out,dict(status="needs_blender",route="prepare_blueprint",blender=state,
            png=False,model=False,mesh=False,note="需要 .blend，未使用 GLB 冒充。保留已核对的几何蓝图。"))
    out.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".studio-",dir=out.parent) as d:
        stage = Path(d)/"proof"
        stage.mkdir()
        save(stage/"blueprint.json",job)
        write(stage/"model.glb",glb_bytes(scene))
        problem = None
        try:
            from PIL import Image
            import resvg_py
            prior = getattr(args,"replay_view",None)
            prepared = cpu.runtime(legacy=prior is not None and "studio_version" not in prior)
        except (ImportError,OSError,RuntimeError) as exc:
            prepared = None
            problem = type(exc).__name__
        available = prepared is not None
        if available:
            from studio_layout import compose
            pic,mask,view = cpu.render(scene,args.draft,prepared,prior)
            del prepared
            pic.save(stage/"model.png",compress_level=4)
            mask.save(stage/"parts.png")
            svg,layout = compose(scene,mask,view,(stage/"model.png").read_bytes())
            write(stage/"figure.svg",svg)
            pic.close()
            mask.close()
            del svg
            engine_svg = render_svg(stage/"figure.svg",stage/"figure.png")
        if blender:
            try:
                state = engine(scene,stage,blender,state,args.draft,args.model_required)
            except MemoryError as exc:
                if args.model_required:
                    raise
                state=dict(status="low_commit",verification="deferred",reason=str(exc))
        built = bool(state.get("reopened"))
        if not available:
            save(stage/"resume.json",resume_state(job,args))
            record = save_auto(stage,dict(status="needs_dependencies",route="prepare_blueprint",mesh=True,
                model=built,png=False,blender=state,source="mesh_only",metrics=scene.summary(),dependency_error=problem,
                note="已按蓝图新建 GLB 模型。排版需要安装器的 Pillow、resvg-py 和可用的 wasmtime。"))
        else:
            from figure_bundle import digest
            files = {p.name:digest(p) for p in sorted(stage.iterdir())}
            report = dict(format="studio-1",source="mesh_cpu",reference=reference,
                          semantic_review="required",draft=bool(args.draft),renderer=engine_svg,
                          blender=state,geometry=scene.summary(),viewport=view,layout=layout,files=files)
            save(stage/"quality.json",report)
            warnings=scene.warnings
            # Release the first mesh before the independent GLB/layout pass.
            del scene,report
            record = done(stage,"studio_blender" if built else "studio_cpu",source="mesh_cpu",
                          mesh=True,blender=state,draft=bool(args.draft),warnings=warnings,
                          note="先核对原图的数量、连接、端点、标注和材质。"+(
                               "这是一张构图草图，不能直接交稿。" if args.draft else
                               "论文图使用相同的离线内核。"+("另附 Cycles 独立视图。" if built else "可编辑模型为 GLB。")))
        if out.exists() or out.is_symlink():
            raise FileExistsError(out)
        stage.rename(out)
    return dict(record,outdir=str(out))

def verify(folder):
    """Read-only. Recompute the geometry and the callouts from the ID pass."""
    from figure_bundle import read,member,digest,svg_tree
    from figure_overlay import check
    from studio_layout import compose
    from PIL import Image,ImageChops
    report = read(folder,"quality.json")
    job = read_blueprint(member(folder,"blueprint.json"))
    scene = compile_scene(job)
    check(report["format"]=="studio-1" and report["source"]=="mesh_cpu","未知的出图报告")
    check(report["draft"] or not job.get("reconstruction",{}).get("input",{}).get("unreviewed"),
          "自动轮廓不能作为正式图")
    check(canonical(report["geometry"])==canonical(scene.summary()),"几何验收数据不匹配")
    check(report["reference"]==("matched" if scene.calibration else "none"),"原图校准信息不一致")
    expected = {"blueprint.json","model.glb","model.png","parts.png","figure.png","figure.svg"}
    built = report["blender"].get("status")=="verified"
    if built:
        expected.update(("model.blend","cycles.png","cycles.json"))
    else:
        check(not any((folder/p).exists() for p in ("model.blend","cycles.png","cycles.json")),"混入其他渲染")
    check(set(report["files"])==expected,"输出文件清单不完整")
    for name,record in report["files"].items():
        path = member(folder,name)
        check(not (folder/name).is_symlink() and path.parent==folder and path.stat().st_size and
              digest(path)==record,"输出与记录不符 "+name)
    model = member(folder,"model.glb")
    check(model.stat().st_size<=64*1024**2 and model.read_bytes()==glb_bytes(scene),"GLB 与重新编译的几何不同")
    view = report["viewport"]
    w,h = view["width"],view["height"]
    check(type(w)==type(h)==int and 8<=w<=4096 and 8<=h<=4096 and w*h<=10**7,"画布越界")
    check(type(report["draft"])==bool and report["draft"]==view["draft"] and
          view["center"]==list(scene.camera.center) and canonical(view["basis"])==canonical(scene.camera.basis),
          "视图参数不一致")
    dim = max(w,h)
    check(view.get("lighting")==job.get("lighting"),"灯光参数不匹配")
    check("studio_version" in view or ("lighting" not in job and "legend" not in job),"旧渲染器不支持新蓝图选项")
    if "studio_version" in view:
        from studio_cpu import REVISION,WASM_SHA256
        check(view["studio_version"]==REVISION and view.get("kernel")==WASM_SHA256,"未知的内核或排版版本")
    check(view.get("samples")== (5 if report["draft"] else 24) and
          view.get("lightmap")== (896 if report["draft"] else 2304),"采样与出图级别不符")
    check(any(math.isclose(view["scale"],(d-10)/max(scene.camera.span[:2]),rel_tol=1.e-12)
              for d in ((800,) if report["draft"] else (2048,2576))),"模型比例与规定的视图不一致")
    check((800<=dim<=801 if report["draft"] else 2048<=dim<=2577) and
          all(max(16,math.ceil(length*view["scale"])+10)==n for length,n in zip(scene.camera.span,(w,h))),
          "画布或比例与出图级别不符")
    with Image.open(member(folder,"model.png")) as pic,Image.open(member(folder,"parts.png")) as mask:
        check(pic.size==mask.size==(w,h) and pic.mode=="RGBA" and mask.mode=="L","模型与可见性图不匹配")
        check(0<mask.getextrema()[1]<=len(scene.meshes),"零件编号异常")
        alpha = pic.getchannel("A")
        check(ImageChops.difference(alpha.point([0]*128+[255]*128),mask.point([0]+[255]*255)).getbbox() is None,
              "模型与可见性图轮廓不一致")
        b = alpha.getbbox()
        check(b and min(b[0],b[1],w-b[2],h-b[3])>=1,"模型为空或被裁切")
        svg,layout = compose(scene,mask,view,(folder/"model.png").read_bytes())
    check(canonical(report["layout"])==canonical(layout),"布局或落点发生变化")
    check(not layout["crossings"] and (folder/"figure.svg").read_bytes()==svg,"引线交叉或 SVG 与标注不一致")
    svg_tree(folder/"figure.svg")
    with Image.open(folder/"figure.png") as im:
        check(list(im.size)==layout["size_px"] and im.format=="PNG","成图尺寸不符")
        im.load()
        check(im.convert("L").getextrema()[0]<248,"成图为空白")
    if built:
        data = read(folder,"cycles.json")
        from studio_bands import validate
        validate(data,report["draft"],data.get("region_request",1))
        check(data["reopened"] and data["triangles"]==scene.triangles and
            data["parts"]==[m.spec["id"] for m in scene.meshes] and
            data["source_sha256"]==digest(model) and data["engine"]=="CYCLES","Blender 回读记录不符")
        with Image.open(folder/"cycles.png") as im:
            check(im.mode=="RGBA" and im.format=="PNG" and list(im.size)==data["size_px"] and
                  im.getbbox() is not None,"Cycles 图像异常")
    metrics = dict(mode="blueprint",parts=len(scene.meshes),triangles=scene.triangles,
                   visible_parts=layout["visible_parts"],labels=len(layout["labels"]),crossings=0,
                   relationships=len(scene.checks),draft=report["draft"],size_px=layout["size_px"],
                   glb=True,blend_reopened=built,reference=report["reference"])
    if (folder/"auto.json").is_file():
        rec = read(folder,"auto.json")
        check(rec["metrics"]==metrics and rec["model"]==built and rec["mesh"] is True and
            rec["draft"]==report["draft"] and rec["source"]=="mesh_cpu" and
            rec["route"]==("studio_blender" if built else "studio_cpu"),"入口摘要与实际文件不符")
    return {"status":"pending","automatic":"pass","metrics":metrics,
            "note":"模型封闭性、图像轮廓、引线归属和版面复核通过。原图语义、隐蔽结构、图例与实际尺寸需另核。"}
