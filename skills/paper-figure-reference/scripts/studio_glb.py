"""Embedded-buffer glTF 2.0 export, Y up, with per-surface PBR materials."""
import json
import math
import struct
from studio_geometry import orient, plus, mul, sha, canonical


def xyz(v):
    return v[0],v[2],-v[1]


def linear(v):
    return v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4


def glb_bytes(scene):
    cam = scene.camera
    scale = .001 if scene.job["unit"]=="mm" else 2./max(cam.span)
    physical=(scene.calibration or {}).get("mm_per_unit")
    if physical is not None:
        scale=.001*physical
    meta = dict(blueprint_sha256=sha(canonical(scene.job)),illustration=True,
                meters_per_unit=scale,units=scene.job["unit"],
                center=cam.center,span=cam.span,axes=cam.basis)
    if "lighting" in scene.job:
        meta.update(lighting=scene.job["lighting"])
    if physical is not None:
        meta.update(calibrated_mm_per_unit=physical,scale_evidence=scene.calibration["scale"]["evidence"])
    data = dict(asset=dict(version="2.0",generator="paper-figure-reference / studio"),
                extras=meta,scene=0,scenes=[dict(nodes=[])],nodes=[],meshes=[],materials=[],
                accessors=[],bufferViews=[],buffers=[],cameras=[])
    binary = bytearray()

    def accessor(payload,num,vector,**extra):
        n = len(data["accessors"])
        data["bufferViews"].append(dict(buffer=0,byteLength=len(payload),byteOffset=len(binary),
                                       target=34962 if vector else 34963))
        binary.extend(payload)
        data["accessors"].append(dict(bufferView=n,componentType=5126 if vector else 5125,count=num,
                                      type="VEC3" if vector else "SCALAR",**extra))
        return n

    v3 = struct.Struct("<fff").pack
    i3 = struct.Struct("<III").pack
    for j,(mesh,finishes) in enumerate(zip(scene.meshes,scene.materials)):
        name = mesh.spec["id"]
        obj = dict(name=name,primitives=[])
        data["meshes"].append(obj)
        data["scenes"][0]["nodes"].append(j)
        # Nodes use part-local origins so an artist can move individual components.
        center = mul(plus(*mesh.bounds),.5)
        data["nodes"].append(dict(name=name,mesh=j,translation=xyz(mul(center,scale)),
                                  extras=dict(kind=mesh.spec["kind"],part_id=j+1)))
        groups = {t:[] for t in finishes}
        for tri in mesh.triangles:
            groups[tri[1]].append(tri)
        for tag,style in finishes.items():
            rgb,family,rough,metal = style
            mat = len(data["materials"])
            data["materials"].append(dict(name=name+"."+tag,
                pbrMetallicRoughness=dict(baseColorFactor=[linear(c) for c in rgb]+[1.],
                    roughnessFactor=rough,metallicFactor=metal),
                extras=dict(finish_id=family,surface=tag,srgb=rgb)))
            lookup,pts,ns,indices = {},bytearray(),bytearray(),bytearray()
            lo,hi = [float("inf")]*3,[float("-inf")]*3
            for face,_,normals in groups[tag]:
                ids = []
                for ix,normal in zip(face,normals):
                    key = ix,normal
                    if key not in lookup:
                        lookup[key] = len(lookup)
                        p = xyz(mul(tuple(a-b for a,b in zip(mesh.vertices[ix],center)),scale))
                        b = v3(*p)
                        pts.extend(b)
                        ns.extend(v3(*xyz(normal)))
                        for k,c in enumerate(struct.unpack("<fff",b)):
                            lo[k],hi[k] = min(lo[k],c),max(hi[k],c)
                    ids.append(lookup[key])
                indices.extend(i3(*ids))
            pos = accessor(pts,len(lookup),True,min=lo,max=hi)
            nrm = accessor(ns,len(lookup),True)
            idx = accessor(indices,len(indices)//4,False)
            obj["primitives"].append(dict(attributes=dict(POSITION=pos,NORMAL=nrm),indices=idx,material=mat))
    right,down,eye = cam.basis
    location = plus(orient(cam.basis,cam.center),mul(eye,3*max(cam.span)))
    matrix = [c for v,k in ((right,0.),(mul(down,-1),0.),(eye,0.),(mul(location,scale),1.))
              for c in (*xyz(v),k)]
    data["cameras"].append(dict(type="orthographic",orthographic=dict(
        xmag=scale*cam.span[0]*.54,ymag=scale*cam.span[1]*.54,
        znear=scale*max(cam.span)*.001,zfar=scale*max(cam.span)*10)))
    data["scenes"][0]["nodes"].append(len(data["nodes"]))
    data["nodes"].append(dict(camera=0,name="Illustration",matrix=matrix))
    data["buffers"].append(dict(byteLength=len(binary)))
    header = json.dumps(data,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf8")
    header += b" "*(-len(header)%4)
    return (struct.pack("<4sIIII",b"glTF",2,28+len(header)+len(binary),len(header),0x4e4f534a)
            + header + struct.pack("<I4s",len(binary),b"BIN\0")+binary)
