"""Deterministic dispatch after the agent has identified the task and evidence.

No prompts, external services, downloads, or program paths in task documents.
An input photo alone is never evidence for a hidden internal geometry.
"""
import os
from pathlib import Path
import platform
import subprocess

from compose_assets import STYLES
from device_catalog import PRIORITY
from figure_bundle import verify
from figure_workflow import find_blender
from scene_validation import inspect_scene

DEFAULT_VIEWS = ("standard","side","isometric")
DIRECTIONS = {"standard": [.48,-1.,.48], "side":[0.,-1.,.02], "isometric":[1.,-1.,1.],
              "section":[.49,-1.,.43], "transparent":[.62,-1.,.53], "exploded":[.60,-1.,.58]}


def parser(sub):
    p = sub.add_parser("auto", help="按输入、实际环境和可核对的视图自动选择出图方式")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--source", type=Path, help="先只读测量原图，核对语义后提交编辑任务")
    source.add_argument("--job", type=Path, help="保真标注、组合、场景或渲染任务 JSON")
    source.add_argument("--device", help="通用设备三维重绘，接受精确名称或设备 ID")
    source.add_argument("--resume",type=Path,help="恢复数据检查点。另传原图和新的输出目录")
    p.add_argument("--outdir", type=Path, required=True)
    p.add_argument("--checkpoint",type=Path,help="在出图前另存只含参数的检查点到新目录")
    p.add_argument("--footer-lines", type=int, help="配合 --source 指定已知的独立图例行数")
    p.add_argument("--view", choices=tuple(STYLES), help="配合 --device 使用")
    renderer = p.add_mutually_exclusive_group()
    renderer.add_argument("--blender", type=Path, help="可信的本机 Blender 程序绝对路径")
    renderer.add_argument("--no-blender", action="store_true", help="不启动 Blender。新蓝图用离线内核，完整设备库优先用核实视图")
    p.add_argument("--portable",action="store_true",help="通用设备按随包参数新建 GLB 和图像，轻量版非透明视图默认启用")
    p.add_argument("--model-required", action="store_true", help="需要 Blender 可编辑源文件，禁止回退到只交 GLB 或视图")
    p.add_argument("--draft",action="store_true",help="仅用于新蓝图，快速检查构图及可见性")
    p.add_argument("--candidates",type=Path,help="蓝图可选的 measure 几何候选表")
    p.add_argument("--reference",type=Path,help="蓝图校准用原图，只在本地校验摘要")
    p.add_argument("--side-reference",type=Path,help="第二张正交侧视原图，配合配对观测文件使用")
    p.add_argument("--threads", type=int)
    p.add_argument("--denoise", choices=("auto","bounded","bilateral","off"), default="auto")


def hardware():
    from figure import windows_memory
    info={"cpu_count":os.cpu_count() or 1}
    memory=windows_memory()
    if memory:
        info.update({k:v for k,v in memory.items() if k.endswith("_mib")})
    return info


def renderer(args):
    """A compatible version number alone is insufficient to schedule a render."""
    system=hardware()
    threads=max(1,min(4,system["cpu_count"]-1))
    if system.get("physical_available_mib",2048)<1536:
        threads=min(threads,2)
    system["threads"]=args.threads or threads
    if args.no_blender:
        return None, dict(system, status="disabled", verification="skipped")
    # Don't launch a new 3D process under severe Windows commit pressure.
    if system.get("commit_available_mib",2048)<1024:
        return None, dict(system, status="low_commit", verification="deferred")
    check=find_blender(args.blender,verify_startup=True)
    state=dict(system, status=check["status"], verification=check.get("verification","unavailable"),
               version=check.get("version"))
    if not check["supports_workflow"]:
        if state["status"]=="available":
            state["status"]="incompatible"
        return None,state
    return Path(check["path"]),state


def save_auto(out, record):
    from figure import save
    save(out/"auto.json",record)
    return dict(record,outdir=str(out))


def done(out, route, **info):
    qa=verify(out)
    if qa["automatic"]!="pass":
        raise ValueError("自动复核失败 "+qa.get("reason","请检查交付文件"))
    png=(out/"figure.png").is_file()
    return save_auto(out,dict(route=route,status="generated_pending_review" if png else "svg_only",
             figure="figure.png" if png else "figure.svg",png=png,review="pending",
             model=(out/"model.blend").is_file(),automatic=qa["automatic"],metrics=qa["metrics"],**info))


def waiting(out, status, note, *, scene=None, spec=None, **info):
    """A useful pending result is not a completed figure. Never write a stand-in."""
    from figure import save
    payload=dict(status=status,route="prepare_scene" if scene else "request_input",
                 figure=None,png=False,model=False,note=note,**info)
    out.mkdir(parents=True)
    if scene is not None:
        payload["scene_check"]=inspect_scene(scene)
        save(out/"scene.json",scene)
        job={k:spec[k] for k in ("label_ids","label_side") if k in spec}
        save(out/"draw.json",dict(job,scene="scene.json"))
        payload["resume_job"]="draw.json"
    return save_auto(out,payload)


def need_scene(out, device, view, reason):
    return waiting(out,"needs_structure",reason, device=device, view=view,
           needed=["已确认的部件、连接和层序", "与要求相关的视角、剖面及尺寸依据或允许示意的范围"],
           next="能从原图读出的先自行整理。仅缺失的关键信息向用户核对，按实物证据制作 scene.json。"
                "如只改标注，以 --source 测量原图，不需要三维结构。")


def compose_job(job, out, **info):
    from figure_compose import compose
    from figure import device_key
    # Resolve exact catalogue names only. Never pick a look-alike or a different view.
    data=job.get("devices")
    if not isinstance(data,list) or not 1<=len(data)<=24:
        raise ValueError("请提供 1 至 24 台设备")
    devices=[]
    for entry in data:
        if not isinstance(entry,dict) or not isinstance(entry.get("device"),str):
            raise ValueError("组合任务的 device 应为设备 ID")
        try:
            key=device_key(entry["device"])
        except ValueError:
            return need_scene(out,entry["device"],entry.get("view","standard"),"没有该设备，未替换组合图中的任一设备。")
        view=entry.get("view","standard")
        if not isinstance(view,str) or view not in STYLES:
            raise ValueError("未知视图。请核对 catalog")
        if view not in DEFAULT_VIEWS and key not in PRIORITY:
            return need_scene(out,key,view,"该视图需要独立核对几何和剖切依据。")
        devices.append(dict(entry,device=key))
    result=compose(dict(job,devices=devices,require_renders=True),out)
    if result["fallback_count"]:
        raise ValueError("正式图不能通过简化投影交付")
    return done(out,"compose",source="prerender",**info)


def library_scene(key, view):
    from device_library import scene
    style=view if view in ("section","transparent","exploded") else "material"
    doc=scene(key,style=style,device="cpu")
    w=3200 if view=="section" else 1600
    doc["render"].update(width=w,height=round(w*.8),samples=16,view_direction=DIRECTIONS[view])
    return doc


def missing_renderer(out, scene, spec, state, reason=None):
    from setup_blender import PACKAGES
    state=state or {}
    extra={}
    if reason:
        extra["detail"]=reason
    if state.get("status")=="disabled":
        status,note="needs_renderer","本次禁用 Blender。任务已保存，可移至有 Blender 的可信环境运行。"
    elif state.get("status")=="low_commit":
        status,note="resources_busy","当前可用提交额度不足 1 GiB，已保存场景，待资源恢复再运行。"
    elif state.get("status")=="renderer_failed":
        status,note="render_failed","渲染未完成，输入已保留。查阅本次错误并修正，不能声称已生成图或模型。"
    else:
        status,note="needs_renderer","请核对已有 Blender 4.3 至 4.5 路径，或在有 Blender 的电脑运行所附任务。"
        p=PACKAGES.get(platform.system().lower())
        if p and platform.machine().lower() in ("amd64","x86_64","x64"):
            extra["portable"]={"requires_consent":True,"downloaded":False,"url":p.url,"bytes":p.length}
            note+=" 如需使用便携版，先说明下载来源、体积和存放位置，获得同意后再下载。"
    return waiting(out,status,note,scene=scene,spec=spec,blender=state,**extra)


def draw(args, out, scene, spec, *, source=None, template=None):
    from figure import render_scene, single_device
    from figure_view import load
    from figure import validate_labels
    inspect_scene(scene)
    validate_labels(scene,spec)
    binary,state=renderer(args)
    issue=None
    if binary:
        try:
            result=render_scene(scene,out,spec,binary,state["threads"],args.denoise)
        except subprocess.CalledProcessError as exc:
            if out.exists():
                raise
            state.update(status="renderer_failed",exit_code=exc.returncode)
            issue="本轮 Blender 后台运行失败，未将本轮渲染标作完成。"
        else:
            return done(out,"render",source="new_cycles",blender=state,
                        layout_warnings=result["layout_warnings"],unconfirmed_labels=result["unconfirmed_labels"])
    if not args.model_required:
        if template:
            device,view=template
            try:
                return compose_job(single_device(device,view),out,blender=state,
                                   note=issue or "使用匹配的正式预渲染视图。未新建模型。")
            except (ValueError,OSError) as exc:
                if out.exists():
                    raise
                issue="预渲染视图无法核验，未降级为简图。"+str(exc)
        elif source:
            try:
                prior=load(source,scene)
            except (ValueError,OSError,TypeError,KeyError,RecursionError) as exc:
                prior=None
                issue="已拒绝不匹配或损坏的缓存。"+str(exc)
            if prior:
                result=render_scene(scene,out,spec,prior=prior)
                return done(out,"reuse_view",source="verified_saved_view",blender=state,
                            layout_warnings=result["layout_warnings"],unconfirmed_labels=result["unconfirmed_labels"],
                            note=issue or "只复用相同场景的既有视图，未新建模型。")
    return missing_renderer(out,scene,spec,state,issue)


def auto(args):
    from figure import read_json, relative, device_key
    out=args.outdir.absolute()
    if out.exists() or out.is_symlink():
        raise FileExistsError("请选择新目录 "+str(out))
    if args.footer_lines is not None and not args.source:
        raise ValueError("--footer-lines 只用于 --source")
    if args.view and not args.device:
        raise ValueError("--view 只用于 --device，JSON 任务在文件中设定视角")
    if args.threads is not None and not 1<=args.threads<=1024:
        raise ValueError("--threads 需要 1 至 1024 的整数")
    specific = (getattr(args,"draft",False) or getattr(args,"reference",None) or
                getattr(args,"candidates",None) or getattr(args,"side_reference",None))
    if getattr(args,"resume",None):
        if args.candidates or args.portable or args.footer_lines is not None:
            raise ValueError("恢复检查点时不可更换任务类型或重新绑定候选")
        from studio_resume import restore
        from studio import generate
        return generate(args,out,restore(args.resume,args))
    device_draft=(args.device and getattr(args,"draft",False) and not
                  any(getattr(args,k,None) for k in ("reference","candidates","side_reference")))
    if specific and not args.job and not device_draft:
        raise ValueError("--draft 和 --reference 仅用于蓝图任务")
    if getattr(args,"checkpoint",None) and args.source:
        raise ValueError("--checkpoint 仅支持蓝图、观测建模和本地参数设备")
    if getattr(args,"portable",False) and not args.device:
        raise ValueError("--portable 仅配合 --device 使用")
    if args.device:
        if not args.device.strip():
            raise ValueError("设备名称不能为空")
        view=args.view or "standard"
        try:
            key=device_key(args.device)
        except ValueError:
            return need_scene(out,args.device,view,"设备库无精确匹配。未替换为相似装置，也未推断内部构造。")
        if view not in DEFAULT_VIEWS and key not in PRIORITY:
            return need_scene(out,key,view,"该设备没有核对过的扩展视图，未擅自开剖面或更换视角。")
        from figure import edition
        if (getattr(args,"portable",False) or getattr(args,"draft",False) or
            getattr(args,"checkpoint",None) or (edition()=="draw" and view!="transparent")):
            if view=="transparent":
                return need_scene(out,key,view,"本地不透明内核不模拟透射。透明视图需 Blender 或完整版核实视图。")
            from studio import generate
            from studio_catalog import plan
            return generate(args,out,plan(key,view))
        return draw(args,out,library_scene(key,view),{"label_ids":[]},template=(key,view))

    if args.source:
        if args.model_required:
            return need_scene(out,None,None,"仅有图片不能直接推断真实三维几何，先核对装置资料。")
        try:
            from figure_inspect import inspect
        except ImportError:
            return waiting(out,"needs_dependencies","只读测量需要 Pillow，先核对安装器返回的解释器。")
        report=inspect(args.source.resolve(),out,args.footer_lines)
        return save_auto(out,dict(route="inspect",status="inspection_only",figure=None,png=False,model=False,
               source_sha256=report["source_sha256"],size_px=report["size_px"],modified_pixels=0,
               next="核对原图和像素标尺。按用户范围制作编辑任务或有依据的场景，不直接套用示例坐标。"))

    path=args.job.resolve(strict=True)
    job=read_json(path)
    if isinstance(job,dict) and ("blueprint" in job or "observations" in job):
        from studio import generate
        from studio_fit import read_job
        return generate(args,out,read_job(path,args.candidates))
    if specific or getattr(args,"checkpoint",None):
        raise ValueError("--draft、--reference 和 --checkpoint 仅用于蓝图或观测建模任务")
    if not isinstance(job,dict) or sum(k in job for k in ("source","devices","scene","parts"))!=1:
        raise ValueError("需提供单一任务。请分别保存原图编辑、组合或场景 JSON。")
    if "scene" in job:
        if set(job)-{"scene","outdir","label_ids","label_side"}:
            raise ValueError("渲染任务只接受场景和标注参数，不接受程序路径或命令")
        src=relative(path,job["scene"])
        return draw(args,out,read_json(src),job,source=src)
    if "parts" in job:
        return draw(args,out,job,{},source=path)
    if args.model_required:
        raise ValueError("需要可编辑模型时请提供场景或已核对的单设备，不能用底图或二维组合代替")
    if "source" in job:
        try:
            from figure_edit import process
        except ImportError:
            return waiting(out,"needs_dependencies","保真改图需要 Pillow，先核对安装器返回的解释器。")
        process(path,out)
        return done(out,"annotate",source="original_pixels")
    return compose_job(job,out)
