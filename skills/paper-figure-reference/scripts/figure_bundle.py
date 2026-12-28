"""Read-only consistency checks for a delivered figure directory. No job code is run."""
import base64
from collections import Counter
import hashlib
import json
from pathlib import Path
import xml.etree.ElementTree as ET

from figure_overlay import check, SVG, XLINK, image_size


def member(folder, rel):
    check(isinstance(rel,str) and rel and not Path(rel).is_absolute(), "需要包内相对路径")
    path = (folder/rel).resolve(strict=True)
    check(folder in path.parents and path.is_file(), "输出引用了包外文件")
    return path


def read(folder, name):
    return json.loads(member(folder,name).read_text(encoding="utf-8-sig"))


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda:f.read(2**20),b""):
            h.update(b)
    return h.hexdigest()


def svg_tree(path):
    raw = path.read_bytes()
    check(b"<!DOCTYPE" not in raw and b"<!ENTITY" not in raw, "不接受含 DTD 的 SVG")
    root = ET.fromstring(raw)
    check(root.tag == "{%s}svg"%SVG, "SVG 文件格式无效")
    for item in root.iter():
        check(item.tag.rsplit("}",1)[-1] not in ("script","foreignObject"),"检测到活动内容")
        for name,value in item.attrib.items():
            if name.rsplit("}",1)[-1]=="href":
                check(value.startswith(("data:image/png;base64,","data:image/jpeg;base64,","#")),
                      "SVG 不能依赖外部文件")
    return root


def check_edit(folder, job):
    try:
        from PIL import Image,ImageChops
    except ImportError:
        raise ValueError("检查同画布像素需要 Pillow")
    report=read(folder,"edit-check.json")
    src=member(folder,job["source"])
    dst=member(folder,"figure.png")
    check(digest(src)==report["source_sha256"],"原图摘要与本次记录不符")
    check(digest(dst)==report["result_sha256"],"输出 PNG 摘要与本次记录不符")
    with Image.open(src) as s,Image.open(dst) as d,Image.open(member(folder,"edit-mask.png")) as mask:
        check(s.size==d.size==mask.size and mask.mode=="L" and list(s.size)==report["size_px"],
              "原图、成图或掩膜尺寸不符")
        check(not any(mask.histogram()[1:255]),"掩膜包含灰度过渡")
        approved=Image.new("L",s.size)
        if "regions" in job:
            for rect in job["regions"]:
                left,top,right,bottom=rect
                check(0<=left<right<=s.width and 0<=top<bottom<=s.height,"编辑区域越界")
                approved.paste(255,tuple(rect))
        else:
            with Image.open(member(folder,job["mask"])) as m:
                approved=m.convert("L")
        check(approved.size==mask.size and not ImageChops.difference(approved,mask).getbbox(),
              "掩膜与任务授权范围不一致")
        # Include RGB behind transparent pixels, as well as alpha. Work in strips.
        protected=mask.histogram()[0]
        changed=outside=0
        for y in range(0,s.height,96):
            crop=(0,y,s.width,min(y+96,s.height))
            a=s.crop(crop).convert("RGBA")
            b=d.crop(crop).convert("RGBA")
            diff=ImageChops.difference(a,b)
            signal=Image.new("L",a.size)
            for channel in diff.split():
                signal=ImageChops.lighter(signal,channel)
            total=a.width*a.height
            changed+=total-signal.histogram()[0]
            signal.paste(0,(0,0,a.width,a.height),mask.crop(crop))
            outside+=total-signal.histogram()[0]
    check(outside==0 and report["outside_changed_pixels"]==0,"授权区外像素发生变化")
    check(protected==report["protected_pixels"] and changed==report["changed_pixels"]>0,
          "变化范围与原验收记录不一致")
    check(job.get("mode")!="preserve" or protected>0,"保真任务不能覆盖全部画布")
    svg=svg_tree(member(folder,"figure.svg"))
    overlay=svg_tree(member(folder,"annotations.svg"))
    def texts(doc):
        return Counter((x.get("data-part"),x.text,x.get("x"),x.get("y")) for x in doc.iter("{%s}text"%SVG))
    check(texts(svg)==texts(overlay) and sum(texts(overlay).values())==report["texts"],
          "标注图层与主 SVG 不一致")
    check(len(job.get("labels",[]))==len(report["component_map"]),"图例对应关系数量不一致")
    for name,expected in report.get("files",{}).items():
        check(digest(member(folder,name))==expected,"改图文件摘要变化，请重新验收")
    return {"mode":"annotate","outside_changed_pixels":outside,"protected_pixels":protected,
            "changed_pixels":changed,"labels":len(report["component_map"])}


def check_composition(folder, job):
    from compose_assets import load_asset
    report=read(folder,"check.json")
    expected={"job.json","figure.svg"}
    if report["render"]["renderer"]:
        expected.add("figure.png")
    check(set(report["files"])==expected,"组合图清单与导出格式不符")
    for name,sha in report["files"].items():
        check(digest(member(folder,name))==sha,"文件摘要变化，请重新验收 "+name)
    root=svg_tree(member(folder,"figure.svg"))
    records={a["id"]:a for a in report["assets"]}
    check(len(records)==len(job["devices"]),"设备记录数量不符")
    for entry in job["devices"]:
        rec=records[entry["id"]]
        check(entry["device"]==rec["device"] and entry.get("view","standard")==rec["view"],"设备或视角不符")
        if rec["source"]=="prerender":
            group=root.find(".//{%s}g[@id='device-%s']"%(SVG,entry["id"]))
            element=group.find("{%s}image"%SVG) if group is not None else None
            check(element is not None,"缺少内嵌的设备视图")
            uri=element.get("{%s}href"%XLINK,"")
            check(uri.startswith("data:image/png;base64,"),"设备位图编码无效")
            data=base64.b64decode(uri.split(",",1)[1],validate=True)
            check(hashlib.sha256(data).hexdigest()==rec["sha256"],"嵌入的预渲染视图已改变")
            asset=load_asset(rec["device"],rec["view"],require_renders=True)
            check(data==asset.source,"当前素材库与导出时不一致，请核对版本")
        else:
            check(rec["source"]=="vector_fallback" and not job.get("require_renders"),"未经允许的素材降级")
    if "figure.png" in expected:
        mime,w,h=image_size(member(folder,"figure.png").read_bytes())
        check(mime=="image/png" and [w,h]==report["size"],"组合图 PNG 尺寸异常")
    return {"mode":"compose","devices":len(records),"labels":len(report["labels"]),
            "fallback_count":report["fallback_count"],"warnings":report["warnings"]}


def verify(folder):
    folder=Path(folder).resolve()
    try:
        if (folder/"blueprint.json").is_file() or (folder/"quality.json").is_file():
            from studio import verify
            return verify(folder)
        job=read(folder,"job.json")
        if (folder/"edit-check.json").is_file():
            metrics=check_edit(folder,job)
        elif "devices" in job:
            metrics=check_composition(folder,job)
        elif job.get("mode") in ("rebuild","reuse_view"):
            from figure_workflow import review
            result=review(member(folder,"figure.svg"),{},member(folder,"model.png"))
            check(result["status"]!="fail" and read(folder,"mesh-check.json")["status"]!="fail","模型检查失败")
            files=read(folder,"check.json")["files"]
            reused=job["mode"]=="reuse_view"
            required={"figure.svg","model.png","job.json","scene-metadata.json","mesh-check.json"}
            if job.get("svg_renderer"):
                required.add("figure.png")
            else:
                check(not (folder/"figure.png").exists(),"仅 SVG 的导出目录混入旧 PNG")
            if not reused:
                required.add("model.blend")
            check(required<=files.keys(),"三维交付清单不完整")
            for name,sha in files.items():
                check(digest(member(folder,name))==sha,"渲染文件与验收记录不符")
            if reused or "scene.json" in files or "label_ids" in job:
                from figure_view import load
                check({"scene.json","scene.view.png","scene.view.json"}<=files.keys(),"缺少可复用视图")
                scene=read(folder,"scene.json")
                check(scene==job["scene_input"],"场景输入与交付目录不匹配")
                data=load(member(folder,"scene.json"),scene)
                check(data and data[0]==member(folder,"model.png").read_bytes() and
                      data[1]==read(folder,"scene-metadata.json") and data[2]==read(folder,"mesh-check.json"),
                      "视图与本次图像或网格记录不一致")
                svg_tree(member(folder,"figure.svg"))
                check(not reused or not (folder/"model.blend").exists(),"复用视图不应声称新建模型")
            metrics={"mode":"reuse_view" if reused else "render","mesh":read(folder,"mesh-check.json")["status"]}
        else:
            raise ValueError("未识别交付目录")
        return {"status":"pending","automatic":"pass","metrics":metrics,
                "note":"文件一致性复核通过。仍需核对装置含义、图例和成稿尺寸。"}
    except (OSError,ValueError,TypeError,KeyError,IndexError,AttributeError,ET.ParseError,SyntaxError,ImportError,OverflowError,RecursionError,MemoryError) as e:
        return {"status":"fail","automatic":"fail","reason":str(e)}
