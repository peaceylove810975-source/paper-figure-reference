"""Blender-side companion. Reads only the GLB just built by studio_glb.py."""
import hashlib
import json
from pathlib import Path
import struct
import sys

import bpy
from mathutils import Matrix,Vector


def world(p):
    return (p[0],-p[2],p[1])


def read_glb(path):
    raw = path.read_bytes()
    magic,version,length,n,kind = struct.unpack_from("<4sIIII",raw)
    if (magic,version,length,kind)!=(b"glTF",2,len(raw),0x4e4f534a):
        raise ValueError("Expected the locally compiled GLB")
    meta = json.loads(raw[20:20+n])
    data = memoryview(raw)[28+n:]
    if (meta["buffers"]!=[dict(byteLength=len(data))] or "images" in meta or
            "textures" in meta or meta["asset"]["generator"]!="paper-figure-reference / studio"):
        raise ValueError("Embedded geometry only")
    def unpack(i,fmt):
        a = meta["accessors"][i]
        b = meta["bufferViews"][a["bufferView"]]
        k = b["byteOffset"]
        return list(struct.iter_unpack(fmt,data[k:k+b["byteLength"]]))
    return meta,unpack,hashlib.sha256(raw).hexdigest()


def finish(spec):
    m = bpy.data.materials.new(spec["name"])
    m.use_nodes = True
    p = spec["pbrMetallicRoughness"]
    m.diffuse_color = p["baseColorFactor"]
    nodes,links = m.node_tree.nodes,m.node_tree.links
    core = nodes.get("Principled BSDF")
    group = spec["extras"]["finish_id"]
    surface = spec["extras"]["surface"]
    core.inputs["Base Color"].default_value = p["baseColorFactor"]
    core.inputs["Roughness"].default_value = p["roughnessFactor"]
    core.inputs["Metallic"].default_value = p["metallicFactor"]
    if group in (1,3,5,7):
        core.inputs["Coat Weight"].default_value = .36 if group in (5,7) else .20
        core.inputs["Coat Roughness"].default_value = .12 if group in (5,7) else .21
    if group in (4,6):
        noise = nodes.new("ShaderNodeTexNoise")
        noise.inputs["Scale"].default_value = 270 if group==4 else 180
        noise.inputs["Detail"].default_value = 3
        noise.location = (-680,-100)
        bump = nodes.new("ShaderNodeBump")
        bump.inputs["Strength"].default_value = .24 if group==4 else .13
        bump.inputs["Distance"].default_value = .0017
        bump.location = (-400,-100)
        links.new(noise.outputs["Fac"],bump.inputs["Height"])
        links.new(bump.outputs["Normal"],core.inputs["Normal"])
    if group==5:
        coord = nodes.new("ShaderNodeTexCoord")
        coord.location = (-870,100)
        xyz = nodes.new("ShaderNodeSeparateXYZ")
        xyz.location = (-650,100)
        mix = nodes.new("ShaderNodeMixRGB")
        mix.location = (-420,210)
        color = p["baseColorFactor"][:3]
        mix.inputs[1].default_value = [c*.58 for c in color]+[1.]
        blend = .23 if surface=="top" else .15
        mix.inputs[2].default_value = [min(1.,c+blend*(1-c)) for c in color]+[1.]
        links.new(coord.outputs["Generated"],xyz.inputs[0])
        links.new(xyz.outputs["Z"],mix.inputs[0])
        links.new(mix.outputs[0],core.inputs["Base Color"])
    if group==8:
        core.inputs["Emission Color"].default_value = p["baseColorFactor"]
        core.inputs["Emission Strength"].default_value = .35
    return m


def geometry(meta,unpack):
    materials = [finish(s) for s in meta["materials"]]
    names,total = [],0
    for i,node in enumerate(meta["nodes"]):
        if "mesh" not in node:
            continue
        spec = meta["meshes"][node["mesh"]]
        pos,faces,normals,slots,mats,ix = [],[],[],[],[],{}
        for sub in spec["primitives"]:
            verts = unpack(sub["attributes"]["POSITION"],"<fff")
            ns = unpack(sub["attributes"]["NORMAL"],"<fff")
            ids = unpack(sub["indices"],"<III")
            lookup = []
            for v in verts:
                if v not in ix:
                    ix[v] = len(pos)
                    pos.append(world(v))
                lookup.append(ix[v])
            for indices in ids:
                faces.append(tuple(lookup[j] for j in indices))
                normals.extend(world(ns[j]) for j in indices)
                slots.append(len(mats))
            mats.append(materials[sub["material"]])
        mesh = bpy.data.meshes.new(spec["name"])
        mesh.from_pydata(pos,[],faces)
        for mat in mats:
            mesh.materials.append(mat)
        for face,slot in zip(mesh.polygons,slots):
            face.material_index = slot
            face.use_smooth = True
        mesh.update()
        mesh.normals_split_custom_set(normals)
        if mesh.validate(clean_customdata=False):
            raise ValueError(f"Mesh changed during validation {spec['name']}")
        obj = bpy.data.objects.new(spec["name"],mesh)
        obj.location = world(node["translation"])
        obj.pass_index = i+1
        obj["illustration_part"] = spec["name"]
        bpy.context.scene.collection.objects.link(obj)
        names.append(spec["name"])
        total += len(faces)
    return names,total

def lighting(meta,draft):
    sc = bpy.context.scene
    q = meta["extras"]
    scale = q["meters_per_unit"]
    sw,sh,depth = [f*scale for f in q["span"]]
    span = max(sw,sh)
    basis = [Vector(p) for p in q["axes"]]
    center = sum((axis*t*scale for axis,t in zip(basis,q["center"])),Vector())
    cam = bpy.data.cameras.new("Orthographic")
    cam.type = "ORTHO"
    cam.ortho_scale = span*1.024
    cam.clip_start = span*.001
    cam.clip_end = max(depth,span)*20
    obj = bpy.data.objects.new("Illustration",cam)
    sc.collection.objects.link(obj)
    sc.camera = obj
    obj.matrix_world = Matrix([basis[0],-basis[1],basis[2]]).transposed().to_4x4()
    obj.location = center + basis[2]*max(depth,span)*3
    def area(name,place,width,height,power,tint):
        lamp = bpy.data.lights.new(name,"AREA")
        lamp.shape = "RECTANGLE"
        # Keep the orthographic camera fixed. Reflect the lights in its
        # vertical centre plane, including for a nonzero camera azimuth.
        rig=q.get("lighting",{})
        offset=Vector(place)
        if rig.get("mirror"):
            offset-=basis[0]*(2.0*offset.dot(basis[0]))
        gain=1+rig.get("balance",0.)*offset.normalized().dot(basis[0])
        lamp.energy = power*span*span*gain
        lamp.color = tint
        lamp.size = width*span
        lamp.size_y = height*span
        light = bpy.data.objects.new(name,lamp)
        sc.collection.objects.link(light)
        light.location = center + offset*span
        light.rotation_euler = (center-light.location).to_track_quat("-Z","Y").to_euler()
    area("Key",(-1.15,-1.24,1.82),1.24,1.66,174,(1,.964,.934))
    area("Fill",(1.32,-1.34,.73),.65,1.94,96,(.885,.942,1.))
    area("Rim",(-.38,1.16,1.48),1.85,.48,171,(.88,.96,1.))
    area("Front strip",(-.62,-1.65,.13),.31,1.64,30,(.95,.98,1.))
    sc.world = bpy.data.worlds.new("Studio")
    sc.world.use_nodes = True
    sky = sc.world.node_tree.nodes.get("Background")
    sky.inputs["Strength"].default_value = .62
    sky.inputs["Color"].default_value = (.88,.92,1.,1.)
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 5 if draft else 24
    sc.cycles.seed = 61
    sc.cycles.max_bounces = 4
    sc.cycles.diffuse_bounces = 2
    sc.cycles.glossy_bounces = 3
    sc.cycles.sample_clamp_indirect = 4.
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.view_settings.exposure = -.92
    sc.render.film_transparent = True
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.render.image_settings.color_depth = "8"
    sc.render.resolution_percentage = 100
    dim = 680 if draft else 1950
    sc.render.resolution_x = max(16,round(dim*sw/span))
    sc.render.resolution_y = max(16,round(dim*sh/span))
    sc.render.filepath = "//cycles.png"
    return sc


def main():
    src,out,mode,num = sys.argv[sys.argv.index("--")+1:]
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from studio_bands import ranges, HALO
    folder = Path(out)
    meta,loader,signature = read_glb(Path(src))
    bpy.ops.wm.read_factory_settings(use_empty=True)
    names,count = geometry(meta,loader)
    sc = lighting(meta,mode=="draft")
    sc["illustration"] = True
    sc["units_in_blueprint"] = meta["extras"]["units"]
    sc["source_digest"] = signature
    bpy.context.preferences.filepaths.save_version = 0
    path = str(folder/"model.blend")
    bpy.ops.wm.save_as_mainfile(filepath=path,compress=True,relative_remap=False)
    bpy.ops.wm.open_mainfile(filepath=path,load_ui=False,use_scripts=False)
    sc = bpy.context.scene
    meshes = sorted([o for o in sc.objects if o.type=="MESH"],key=lambda o:o.pass_index)
    if ([o.get("illustration_part") for o in meshes]!=names or sum(len(o.data.polygons) for o in meshes)!=count
            or any(p.loop_total!=3 for o in meshes for p in o.data.polygons) or sc["source_digest"]!=signature):
        raise RuntimeError("Reopened Blender scene differs from the generated mesh")
    # Enable temporary camera borders only AFTER saving and checking the full scene.
    # Each denoiser invocation sees the extra rows. The parent keeps only the interior.
    height = sc.render.resolution_y
    strips = list(ranges(height,int(num)))
    for i, (_,_,lo,hi) in enumerate(strips):
        if len(strips) > 1:
            sc.render.use_border = True
            sc.render.use_crop_to_border = True
            sc.render.border_min_y = (lo+.125)/height if lo else 0.
            sc.render.border_max_y = (hi+.125)/height if hi<height else 1.
            sc.render.filepath = str(folder/("strip-%02d.png" % i))
        else:
            sc.render.filepath = str(folder/"cycles.png")
        bpy.ops.render.render(write_still=True)
    result = dict(engine=sc.render.engine,version=bpy.app.version_string,
        size_px=[sc.render.resolution_x,sc.render.resolution_y],samples=sc.cycles.samples,
        source_sha256=signature,parts=names,triangles=count,reopened=True,
        region_request=int(num),regions=len(strips),overlap_px=HALO if len(strips)>1 else 0)
    (folder/"cycles.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf8")


if __name__=="__main__":
    main()
