"""Carry one validated local Cycles view between machines without a .blend executable."""
import hashlib
import json
import math

from figure_overlay import check, image_size
from scene_validation import inspect_scene


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                                     separators=(",", ":")).encode("utf-8")).hexdigest()


def scene_id(scene):
    # Labels may be translated. Any change to optics, camera, geometry or evidence
    # invalidates the old projection, even if the new scene has the same device name.
    parts = [{k:v for k,v in p.items() if k != "label"} for p in scene["parts"]]
    return digest(dict(scene, parts=parts))


def read_file(path, limit):
    check(not path.is_symlink() and path.is_file() and path.stat().st_size <= limit,
          "视图文件缺失、超限或为链接 " + path.name)
    return path.read_bytes()


def companions(path):
    return (path.with_suffix(".view.json"), path.with_suffix(".view.png"))


def export(path, scene, pixels, metadata, mesh):
    """All paths are fixed by the caller. No machine-specific file names in the view."""
    inspect_scene(scene)
    header, bitmap = companions(path)
    data = {"schema_version":1, "source":"Cycles", "scene_sha256":scene_id(scene),
            "png_sha256":hashlib.sha256(pixels).hexdigest(), "projection":metadata, "mesh":mesh}
    data["record_sha256"] = digest(data)
    for target, obj in ((path, scene), (header, data)):
        with target.open("x", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=2, allow_nan=False)
            fh.write("\n")
    with bitmap.open("xb") as fh:
        fh.write(pixels)


def load(path, scene):
    """Read a fixed pair only. Hashes detect drift, not the trustworthiness of a sender."""
    inspect_scene(scene)
    header, bitmap = companions(path)
    if not any(p.exists() or p.is_symlink() for p in (header, bitmap)):
        return None
    data = json.loads(read_file(header, 4*1024**2))
    check(isinstance(data, dict) and data.get("schema_version")==1 and data.get("source")=="Cycles",
          "视图元数据不兼容")
    signed = data.pop("record_sha256", None)
    check(signed == digest(data), "视图记录摘要不符，需重新提供配套视图")
    check(data.get("scene_sha256")==scene_id(scene),
          "场景参数、视角或依据已变化，不能套用旧视图")
    pixels = read_file(bitmap, 64*1024**2)
    check(data.get("png_sha256")==hashlib.sha256(pixels).hexdigest(), "视图 PNG 摘要不符")
    mime, w, h = image_size(pixels)
    meta, mesh = data.get("projection"), data.get("mesh")
    check(isinstance(meta, dict) and isinstance(mesh, dict) and mesh.get("status") in ("pass","pending")
          and not mesh.get("findings") and mesh.get("parts_checked")==len(scene["parts"]),
          "原视图没有可用的网格检查记录")
    render = scene.get("render", {})
    check(mime=="image/png" and (w,h)==(meta.get("width"),meta.get("height"))
          and (w,h)==(render.get("width",960),render.get("height",600))
          and meta.get("coordinate_origin")=="top-left" and meta.get("unit")==scene["unit"],
          "视图像素尺寸、单位或坐标系不一致")
    parts=meta.get("parts")
    check(isinstance(parts,list) and len(parts)==len(scene["parts"]), "视图部件数量不一致")
    for spec, row in zip(scene["parts"], parts):
        check(isinstance(row,dict) and spec["id"]==row.get("id") and spec["material"]==row.get("material")
              and row.get("visibility") in ("visible","unconfirmed"), "视图部件或材质不一致")
        if row["visibility"]=="visible":
            pos=row.get("anchor_px")
            check(isinstance(pos,list) and len(pos)==2 and row.get("in_frame") is True and
                  all(type(x) in (int,float) and math.isfinite(x) and 0<=x<n for x,n in zip(pos,(w,h))),
                  "视图标注锚点越界")
        row["label"]=spec["label"]
    return pixels, meta, mesh


def line_distance(point, a, b):
    """Distance to a finite segment, in render pixels."""
    u,v=b[0]-a[0], b[1]-a[1]
    t=((point[0]-a[0])*u+(point[1]-a[1])*v)/max(1.e-9,u*u+v*v)
    t=max(0,min(1,t))
    return math.dist(point,(a[0]+t*u,a[1]+t*v))


def position_rows(labels,anchors,bounds,margin,size,all_parts):
    """Try aligned rows while avoiding other projected part anchors.

    The visibility probe supplies points, not segmentation masks. The result
    still needs visual inspection at print size.
    """
    visible={p["id"]:p["anchor_px"] for p in all_parts if p["visibility"]=="visible"}
    l,t,r,b=bounds
    tracks={}
    for row in labels:
        part=row["target"].split(".")[1]
        tracks.setdefault(row["side"],[]).append((anchors[part][1],part,row))
    rows={}
    for group in tracks.values():
        for n,(_,part,row) in enumerate(sorted(group,key=lambda x:x[0])):
            rows.setdefault((n,len(group)),[]).append((part,row))
    for (i,count),group in rows.items():
        step=.76*(b-t)/max(1,count-1)
        center=(b+t)*.5 if count==1 else t+.12*(b-t)+i*step
        reach=min(.36*step, max(0,(step-1.5*size)/2))
        candidates=[center+d*reach/20 for d in range(-20,21)]
        def metric(y):
            cost=((y-center)/size)**2*.12
            for key,row in group:
                sign=1 if row["side"]=="left" else -1
                at=(l if sign==1 else r)-sign*size*1.55
                end=at+sign*.38*size
                a=anchors[key]
                corner=(end+.32*(a[0]-end),y)
                cost+=((a[1]-y)/size)**2*.065
                for name,pt in visible.items():
                    if name==key:
                        continue
                    d=min(line_distance(pt,a,corner),line_distance(pt,corner,(end,y)))
                    cost+=max(0,.78-d/size)**2*25
            return cost
        y=min((y for y in candidates if t+size*.65<=y<=b-size*.65),key=metric,default=center)
        for _,row in group:
            x=l-1.55*size if row["side"]=="left" else r+1.55*size
            row["at"]=[round(margin+x,3),round(y,3)]


def direct(pixels, metadata, all_parts):
    """Use the same typography and crossing checks for custom and stock apparatus."""
    import io
    from xml.etree import ElementTree as ET
    from compose_assets import Asset
    from compose_type import Typography
    from figure_compose import Diagram
    from figure_overlay import SVG

    w,h=metadata["width"],metadata["height"]
    parts=[p for p in metadata["parts"] if p["visibility"]=="visible"]
    check(parts or not metadata["parts"], "所选部件全部被遮挡，请先核对视角")
    check(len(parts)<=16, "直接标注适合少量部件。请精简 label_ids，或改用分图。")
    anchors={p["id"]:p["anchor_px"] for p in parts}
    alpha=None
    bounds=(0,0,w,h)
    try:
        from PIL import Image
    except ImportError:
        pass
    else:
        with Image.open(io.BytesIO(pixels)) as im:
            alpha=im.convert("RGBA").getchannel("A")
            bounds=alpha.getbbox()
            check(bounds is not None,"成图无可见部件")
    view=Asset("projection","standard",(w,h),bounds,anchors,pixels,alpha=alpha,measured_bounds=True)
    roles={p["id"]:p.get("role","structure") for p in parts}
    lang="zh" if any(not p["label"].isascii() for p in parts) else "en"
    size=max(12,round(min(w/37,h/22)))
    order=sorted(parts,key=lambda p:p["anchor_px"][0])
    labels=[]
    split=(len(order)+1)//2
    for i,p in enumerate(order):
        labels.append({"target":"scene."+p["id"],lang:p["label"],"side":"left" if i<split else "right"})
    typ=Typography(lang,size,labels,[])
    margins=[]
    for side in ("left","right"):
        span=max((typ.measure(entry[lang],size)[0] for entry in labels if entry["side"]==side),default=0)
        margins.append(math.ceil(span+size*2.45) if span else 0)
    position_rows(labels,anchors,bounds,margins[0],size,all_parts)
    full_w,full_h=max(320,w+sum(margins)),max(320,h)
    job={"size":[full_w,full_h],"devices":[{"id":"scene","device":"projection",
         "box":[margins[0],0,w,h]}],"language":lang,"font_size":size,"labels":labels,
         "evidence":metadata["evidence"],"require_renders":True}
    diagram=Diagram(job,local_view=(view,roles))
    image=diagram.root.find(".//{%s}image"%SVG)
    image.set("id","source")
    doc=ET.tostring(diagram.root,encoding="utf-8",xml_declaration=True)
    layout={"mode":"direct","labels":labels,"language":lang}
    details={"mode":"direct","label_count":len(labels),"warnings":diagram.warnings,
             "anchors":diagram.parts,"glyphs_checked":diagram.type.glyphs_verified,
             "source_bbox_svg":[margins[0],0,w,h]}
    return layout,doc,details
