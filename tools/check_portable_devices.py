"""Rebuild every opaque device as a GLB. Can resume after an interruption.

The cache key includes all geometry/GLB scripts and is valid only within a
trusted local QA run. Opaque mesh coverage does not imply visual acceptance.
"""
import argparse
from pathlib import Path
import json
import sys

ROOT=Path(__file__).resolve().parents[1]/"skills"/"paper-figure-reference"
sys.path.insert(0,str(ROOT/"scripts"))
from studio_catalog import plan
from studio_geometry import compile_scene,sha,canonical
from studio_glb import glb_bytes
from device_catalog import INDEX,PRIORITY


def validate_glb(data,scene):
    import struct
    magic,version,n,size,kind=struct.unpack_from("<4sIII4s",data)
    meta=json.loads(data[20:20+size])
    if (magic!=b"glTF" or version!=2 or n!=len(data) or kind!=b"JSON" or
        [m["name"] for m in meta["meshes"]]!=[m.spec["id"] for m in scene.meshes] or
        sum(meta["accessors"][p["indices"]]["count"] for m in meta["meshes"]
            for p in m["primitives"])!=3*scene.triangles):
        raise ValueError("Unexpected exported GLB")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--outdir",type=Path,required=True)
    p.add_argument("--resume",action="store_true")
    args=p.parse_args()
    out=args.outdir
    out.mkdir(parents=True,exist_ok=args.resume)
    src=ROOT/"scripts"
    params={s.name:sha(s.read_bytes()) for s in sorted(src.glob("*.py"))
            if s.name.startswith(("device_","studio_catalog","studio_geometry","studio_glb","figure_auto"))}
    signature=sha(canonical(params))
    results=[]
    for key in INDEX:
        views=["standard","side","isometric"]+(["section","exploded"] if key in PRIORITY else [])
        for view in views:
            path=out/(key+"-"+view+".json")
            if args.resume and path.is_file():
                saved=json.loads(path.read_bytes())
                if saved.get("source")==signature and saved.get("ok") and saved["device"]==key and saved["view"]==view:
                    results.append(saved)
                    continue
            try:
                scene=compile_scene(plan(key,view))
                data=glb_bytes(scene)
                validate_glb(data,scene)
                row=dict(ok=True,source=signature,device=key,view=view,parts=len(scene.meshes),
                         triangles=scene.triangles,glb_sha256=sha(data),glb_bytes=len(data))
                del scene,data
            except (ValueError,IndexError,KeyError,TypeError) as e:
                row=dict(ok=False,source=signature,device=key,view=view,error=str(e))
                print(row,flush=True)
            results.append(row)
            temp=path.with_suffix(".new")
            temp.write_bytes(canonical(row))
            temp.replace(path)
        print(key,len(results),flush=True)
    summary=dict(scripts=params,attempts=len(results),passed=sum(x["ok"] for x in results),
                 failed=[row for row in results if not row["ok"]],devices=len(INDEX),
                 tested="closed_geometry_glb_readback",excluded_transparent=len(PRIORITY))
    (out/"summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    if summary["failed"]:
        raise SystemExit(1)


if __name__=="__main__":
    main()
