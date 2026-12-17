"""Blender 4.3+ headless scientific illustration: explicit geometry in, editable scene out.

blender -b -noaudio --factory-startup --python-exit-code 1 --python scripts/science_scene.py -- \
    --scene examples/science-scene.json --outdir results/scene

Presets are visual conventions, not measured optical, thermal or material parameters.
Coordinates and dimensions are in the one length unit declared by the author. The script
does not infer missing geometry, dimensions, material identity, or visible liquid levels.
"""
import argparse
import json
import math
import os
import re
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector


# Scene-linear RGB for Principled BSDF. No external textures, fonts, HDRIs or files.
# Tuple: base RGB, metallic, roughness, transmission weight, IOR, coat weight.
PRESETS = {
    "steel":       ((0.53, 0.61, 0.68), 0.92, 0.25, 0.0, 1.45, 0.08),
    "graphite":    ((0.055, 0.062, 0.068), 0.12, 0.60, 0.0, 1.45, 0.0),
    "ceramic":     ((0.85, 0.80, 0.68), 0.0, 0.39, 0.0, 1.50, 0.06),
    "glass":       ((0.91, 0.96, 0.98), 0.0, 0.07, 1.0, 1.46, 0.0),
    "molten_salt": ((0.72, 0.35, 0.075), 0.0, 0.22, 0.30, 1.40, 0.22),
}
METERS = {"mm": 1e-3, "cm": 1e-2, "m": 1.0}
BLENDER_UNITS = {"mm": "MILLIMETERS", "cm": "CENTIMETERS", "m": "METERS"}
SHAPES = {"box": {"size"}, "cylinder": {"radius", "height"},
          "sphere": {"radius"}, "tube": {"radius", "inner_radius", "height"}}


def keys(mapping, required, optional, where):
    if not isinstance(mapping, dict):
        raise ValueError(f"{where}: expected object")
    missing, extra = required - mapping.keys(), mapping.keys() - required - optional
    if missing or extra:
        raise ValueError(f"{where}: missing={sorted(missing)}, unknown={sorted(extra)}")


def number(x, where, positive=False):
    if (type(x) not in (float, int) or not math.isfinite(x)
            or abs(x) > 1.e6 or (positive and not x > 0.)):
        raise ValueError(f"{where}: expected finite {'positive ' if positive else ''}number")
    return x


def vector(x, where, positive=False):
    if not isinstance(x, list) or len(x) != 3:
        raise ValueError(f"{where}: expected [x,y,z]")
    return [number(i, where, positive) for i in x]


def bounded_int(x, low, high, where):
    if type(x) != int or not low <= x <= high:
        raise ValueError(f"{where}: expected integer {low}..{high}")
    return x


def validate(cfg):
    keys(cfg, {"schema_version", "unit", "parts", "evidence"}, {"render"}, "scene")
    if type(cfg["schema_version"]) != int or cfg["schema_version"] != 1 or cfg["unit"] not in METERS:
        raise ValueError("expected schema_version 1 and unit mm/cm/m")
    if not isinstance(cfg["evidence"], str) or not cfg["evidence"].strip():
        raise ValueError("scene.evidence: cite dimensions or explicitly declare synthetic")
    if not isinstance(cfg["parts"], list) or not 1 <= len(cfg["parts"]) <= 200:
        raise ValueError("expected 1..200 explicit parts")
    ids = set()
    for i, part in enumerate(cfg["parts"]):
        loc = f"parts[{i}]"
        if not isinstance(part, dict) or part.get("shape") not in SHAPES:
            raise ValueError(f"{loc}: supported shapes: {sorted(SHAPES)}")
        shape = part["shape"]
        keys(part, {"id", "label", "shape", "material", "position"} | SHAPES[shape],
             {"rotation_deg", "anchor_local", "evidence"}, loc)
        ident = part["id"]
        if not isinstance(ident, str) or not re.fullmatch("[a-z][a-z0-9_]{0,47}", ident) or ident in ids:
            raise ValueError(f"{loc}: repeated or invalid id")
        ids.add(ident)
        if not isinstance(part["label"], str) or not part["label"].strip():
            raise ValueError(f"{loc}: label required")
        if part["material"] not in PRESETS:
            raise ValueError(f"{loc}: supported materials: {sorted(PRESETS)}")
        if "evidence" in part and (not isinstance(part["evidence"], str) or not part["evidence"].strip()):
            raise ValueError(f"{loc}.evidence: expected non-empty text")
        for k in ("position", "rotation_deg", "anchor_local"):
            if k in part:
                vector(part[k], loc + "." + k)
        if "size" in part:
            vector(part["size"], loc + ".size", True)
        for k in ("radius", "inner_radius", "height"):
            if k in part:
                number(part[k], loc + "." + k, True)
        if shape == "tube" and part["inner_radius"] >= part["radius"]:
            raise ValueError(f"{loc}: inner_radius must be less than the outer radius")
    r = cfg.get("render", {})
    keys(r, set(), {"width", "height", "samples"}, "render")
    for dimension in ("width", "height"):
        bounded_int(r.get(dimension, 960), 128, 4096, dimension)
    bounded_int(r.get("samples", 32), 1, 256, "samples")


def make_material(name, p):
    colour, metal, rough, trans, ior, coat = p
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*colour, 1)
    mat.use_nodes = True
    b = mat.node_tree.nodes.get("Principled BSDF")
    for key, value in (("Base Color", (*colour, 1.)), ("Metallic", metal),
                       ("Roughness", rough), ("Transmission Weight", trans),
                       ("IOR", ior), ("Coat Weight", coat)):
        b.inputs[key].default_value = value
    return mat


def tube(part):
    n = 96
    half = part["height"] * 0.5
    radii = (part["radius"], part["radius"], part["inner_radius"], part["inner_radius"])
    zs = (-half, half, half, -half)
    verts, faces = [], []
    for r, z in zip(radii, zs):
        for i in range(n):
            a = 2. * math.pi * i / n
            verts.append((r * math.cos(a), r * math.sin(a), z))
    # Outward outer normals, upward top annulus, inward bore, downward base annulus.
    for j in range(4):
        k = (j + 1) % 4
        for i in range(n):
            f = (i + 1) % n
            faces.append((j*n+i, j*n+f, k*n+f, k*n+i))
    mesh = bpy.data.meshes.new(part["id"])
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    for f in mesh.polygons:
        f.use_smooth = f.index // n in (0, 2)
    obj = bpy.data.objects.new(part["id"], mesh)
    bpy.context.collection.objects.link(obj)
    return obj


def make_part(p, mat):
    s = p["shape"]
    if s == "box":
        bpy.ops.mesh.primitive_cube_add(size=1)
        obj = bpy.context.object
        # Apply dimensions to mesh, not object scale: anchor_local uses scene units.
        for v in obj.data.vertices:
            v.co = [v.co[i] * p["size"][i] for i in range(3)]
    elif s == "cylinder":
        bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=p["radius"], depth=p["height"])
        obj = bpy.context.object
        for f in obj.data.polygons:
            f.use_smooth = abs(f.normal.z) < .5
    elif s == "sphere":
        bpy.ops.mesh.primitive_uv_sphere_add(segments=64, ring_count=32, radius=p["radius"])
        obj = bpy.context.object
        for f in obj.data.polygons:
            f.use_smooth = True
    else:
        obj = tube(p)
    obj.name = p["id"]
    obj.location = p["position"]
    obj.rotation_euler = tuple(math.radians(v) for v in p.get("rotation_deg", [0,0,0]))
    obj.data.materials.append(mat)
    obj["figure_label"] = p["label"]
    obj["material_preset"] = p["material"]
    if "evidence" in p:
        obj["geometry_evidence"] = p["evidence"]
    return obj


def aim(obj, at):
    obj.rotation_euler = (at - obj.location).to_track_quat("-Z", "Y").to_euler()


def assemble(cfg):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.unit_settings.system = "METRIC"
    sc.unit_settings.scale_length = METERS[cfg["unit"]]
    sc.unit_settings.length_unit = BLENDER_UNITS[cfg["unit"]]
    sc["geometry_evidence"] = cfg["evidence"]
    sc["material_disclaimer"] = "Illustrative presets; no measured optical or thermal properties."
    mats = {k:make_material(k, p) for k,p in PRESETS.items()}
    objects = [make_part(p, mats[p["material"]]) for p in cfg["parts"]]
    bpy.context.view_layer.update()
    points = [o.matrix_world @ Vector(v) for o in objects for v in o.bound_box]
    lo = Vector([min(v[i] for v in points) for i in range(3)])
    hi = Vector([max(v[i] for v in points) for i in range(3)])
    target = (lo + hi) / 2
    extent = max((hi-lo).length, 0.001)
    r = cfg.get("render", {})
    w, h = r.get("width", 960), r.get("height", 600)
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = r.get("samples", 32)
    sc.cycles.seed = 17
    sc.cycles.use_animated_seed = False
    # Denoise backends are optional Blender build features; avoid that dependency.
    sc.cycles.use_denoising = False
    sc.cycles.sample_clamp_indirect = 2.5
    # Editable edge-aware compositor filter for these synthetic renders only;
    # unlike the optional OIDN backend, this is available in stock/offline builds.
    sc.use_nodes = True
    tree = sc.node_tree
    tree.nodes.clear()
    raw = tree.nodes.new("CompositorNodeRLayers")
    smooth = tree.nodes.new("CompositorNodeBilateralblur")
    smooth.label = "Studio render noise suppression"
    smooth.iterations, smooth.sigma_color, smooth.sigma_space = 1, .12, 2.0
    result = tree.nodes.new("CompositorNodeComposite")
    tree.links.new(raw.outputs["Image"], smooth.inputs["Image"])
    tree.links.new(raw.outputs["Image"], smooth.inputs["Determinator"])
    tree.links.new(smooth.outputs["Image"], result.inputs["Image"])
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w,h,100
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGB"
    sc.view_settings.view_transform = "AgX"
    world = bpy.data.worlds.new("Studio world")
    sc.world = world
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.83,0.87,0.94,1.)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = .52

    floor_z = lo.z - extent * 0.0002
    bpy.ops.mesh.primitive_plane_add(size=extent*200, location=(target.x,target.y,floor_z))
    floor = bpy.context.object
    floor.name = "Studio ground (presentation only)"
    floor.data.materials.append(make_material("studio_floor", ((0.78,0.81,0.85),0,.73,0,1.45,0)))
    # One fixed orthographic studio, scaled to the explicit object bounding box.
    direction = Vector((.43,-1.0,.60)).normalized()
    bpy.ops.object.camera_add(location=target+direction*extent*2.5)
    camera = bpy.context.object
    camera.name = "Figure camera"
    camera.data.type = "ORTHO"
    aim(camera, target)
    sc.camera = camera
    bpy.context.view_layer.update()
    inv = camera.matrix_world.inverted()
    coords = [inv @ p for p in points]
    u = max(abs(v.x) for v in coords)*2
    v = max(abs(v.y) for v in coords)*2
    camera.data.ortho_scale = max(u*max(1.,h/w), v*max(1.,w/h)) * 1.17
    camera.data.clip_start = max(.000001,extent*.001)
    camera.data.clip_end = extent*205
    for name, offset, power, size, colour in (
        ("Key softbox", (-.70,-.80,1.35), 44,.90,(1.,.96,.90)),
        ("Fill softbox", (1.,-.16,.62), 23,1.05,(.86,.93,1.)),
        ("Rim softbox", (-.34,.82,.85), 39,.72,(1.,1.,1.)),
    ):
        light = bpy.data.lights.new(name, "AREA")
        light.energy = power * extent**2
        light.color = colour
        light.shape = "DISK"
        light.size = size*extent
        o = bpy.data.objects.new(name,light)
        sc.collection.objects.link(o)
        o.location = target+Vector(offset)*extent
        aim(o,target)
    bpy.context.view_layer.update()
    parts = []
    for p,o in zip(cfg["parts"],objects):
        anchor = o.matrix_world @ Vector(p.get("anchor_local", [0,0,0]))
        uv = world_to_camera_view(sc, camera, anchor)
        parts.append({"id":p["id"], "label":p["label"], "material":p["material"],
                      "in_frame": bool(uv.z > 0 and 0 <= uv.x <= 1 and 0 <= uv.y <= 1),
                      "visibility":"not_tested", "anchor_world":list(anchor), "anchor_px":[round(uv.x*w,2),round((1-uv.y)*h,2)]})
    return sc, {"schema_version":1, "unit":cfg["unit"], "width":w, "height":h,
                "evidence":cfg["evidence"], "coordinate_origin":"top-left",
                "parts":parts}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--scene", type=Path, required=True)
    ap.add_argument("--outdir", type=Path, required=True)
    args = ap.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else [])
    cfg = json.loads(args.scene.read_text(encoding="utf-8"))
    validate(cfg)
    out = args.outdir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError(f"output directory must be new or empty: {out}")
    sc, manifest = assemble(cfg)
    with TemporaryDirectory(dir=out, prefix=".building-") as tmp:
        tmp = Path(tmp)
        # A portable output path is saved inside .blend; render to staging only afterwards.
        sc.render.filepath = "//scene.png"
        if "FINISHED" not in bpy.ops.wm.save_as_mainfile(filepath=str(tmp/"scene.blend")):
            raise RuntimeError("Blender did not save the scene")
        sc.render.filepath = str(tmp/"scene.png")
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Blender did not render the figure")
        manifest["blender_version"] = bpy.app.version_string
        (tmp/"scene.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        for fname in ("scene.blend","scene.png","scene.json"):
            os.replace(tmp/fname, out/fname)
    print(f"SCIENCE_SCENE_OK {out}")


if __name__ == "__main__":
    main()
