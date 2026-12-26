"""Shared, dependency-free schema checks before opening a Blender scene."""
import math
import re

from device_materials import SPEC, ALIASES, preset

PRESETS = {k:preset(k) for k in (*SPEC,*ALIASES)}
METERS = {"mm": 1e-3, "cm": 1e-2, "m": 1.0}
BLENDER_UNITS = {"mm": "MILLIMETERS", "cm": "CENTIMETERS", "m": "METERS"}
SHAPES = {"mesh":{"vertices","faces"}, "box": {"size"}, "cylinder": {"radius", "height"},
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
             {"rotation_deg", "anchor_local", "evidence", "role", "opacity"}, loc)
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
        if "role" in part and part["role"] not in {"internal","structure","shell","panel","port","control","mark"}:
            raise ValueError(f"{loc}: unknown component role")
        if not 0 <= number(part.get("opacity", 1),loc+".opacity") <= 1:raise ValueError("invalid opacity")
        if shape=="mesh":
            vs,fs=part["vertices"],part["faces"]
            if not isinstance(vs,list) or not 3<=len(vs)<=8192 or not isinstance(fs,list) or not 1<=len(fs)<=16384:
                raise ValueError("mesh geometry outside supported bounds")
            for v in vs: vector(v,loc+".vertex")
            for f in fs:
                if not isinstance(f,list) or not 3<=len(f)<=256 or len(set(f))!=len(f) or any(type(i)!=int or not 0<=i<len(vs) for i in f):
                    raise ValueError("invalid polygon")
        if "size" in part:
            vector(part["size"], loc + ".size", True)
        for k in ("radius", "inner_radius", "height"):
            if k in part:
                number(part[k], loc + "." + k, True)
        if shape == "tube" and part["inner_radius"] >= part["radius"]:
            raise ValueError(f"{loc}: inner_radius must be less than the outer radius")
    r = cfg.get("render", {})
    keys(r, set(), {"width", "height", "samples", "style", "device", "transparent", "material_colors", "view_direction"}, "render")
    if "view_direction" in r and math.hypot(*vector(r["view_direction"], "render.view_direction")) < 1.e-6:
        raise ValueError("view_direction: nonzero vector required")
    if r.get("style","material") not in ("flat","isometric","material","transparent","section","exploded") or r.get("device","cpu") not in ("auto","cpu") or type(r.get("transparent",False)) is not bool:raise ValueError("invalid studio options")
    if not isinstance(r.get("material_colors",{}),dict) or any(k not in PRESETS or not isinstance(v,str) or not re.fullmatch("[0-9a-fA-F]{6}",v) for k,v in r.get("material_colors",{}).items()):raise ValueError("invalid material color override")
    for dimension in ("width", "height"):
        bounded_int(r.get(dimension, 960), 128, 4800, dimension)
    bounded_int(r.get("samples", 32), 1, 256, "samples")


def inspect_scene(cfg):
    """Describe validated inputs without inferring that geometry is experimentally correct."""
    validate(cfg)
    parts = cfg["parts"]
    return {"status": "valid_input", "unit": cfg["unit"], "part_count": len(parts),
            "materials": sorted({p["material"] for p in parts}),
            "declared_ports": [p["id"] for p in parts if p.get("role") == "port"],
            "render": cfg.get("render", {}), "rendered": False,
            "note": "仅检查参数、标识和网格索引，未验证装置实物、网格拓扑、遮挡或科学含义。"}
