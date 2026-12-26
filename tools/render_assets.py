"""Rebuild the offline RGBA device atlas in official Blender 4.5 LTS.

blender -b --factory-startup --disable-autoexec --python-exit-code 1 \
  --python tools/render_assets.py -- --outdir skills/paper-figure-reference/assets/renders
The release recipe uses Cycles on CPU. No external texture or network requests.
Validate the complete request matrix without Blender using Python:
python -B tools/render_assets.py --validate-only
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from tempfile import TemporaryDirectory

SCRIPTS = Path(__file__).resolve().parents[1] / "skills" / "paper-figure-reference" / "scripts"
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(SCRIPTS))
from device_library import scene, INDEX, PRIORITY
from scene_validation import validate
from render_finish import publishable_png

VIEWS = {
    "standard": (.48, -1., .48),
    "side": (0., -1., .02),
    "isometric": (1., -1., 1.),
    "section": (.49, -1., .43),
    "transparent": (.62, -1., .53),
    "exploded": (.60, -1., .58),
}
FEATURED = [("conductivity", "section"), ("mass_flow", "standard"),
            ("tube_furnace", "section"), ("analyzer", "standard")]


def schedule():
    tasks = [(key, view) for view in VIEWS for key in INDEX
             if key in PRIORITY or view in ("standard", "isometric", "side")]
    return list(dict.fromkeys(FEATURED + tasks))


def nested_glass(key, view):
    # In a closed column a camera ray traverses both walls and the liquid
    # (six interfaces), and two more surfaces where a bubble is visible.
    return key == "bubble" and view in ("standard", "side", "isometric")


def recipe(key, view, override=None, samples=None):
    style = view if view in ("section", "transparent", "exploded") else "material"
    spec = scene(key, style=style, device="cpu")
    w = override or (3200 if view == "section" else 1600)
    default_samples = 12 if view in ("section", "transparent") else 6
    n = samples or (16 if nested_glass(key, view) else default_samples)
    spec["render"].update(width=w, height=round(w*.8), samples=n, view_direction=list(VIEWS[view]))
    return spec


def sha(data):
    return hashlib.sha256(data).hexdigest()


def recipe_sha256(spec, denoise, studio):
    """Identify the exact assembly, camera, material and rendering options."""
    return sha(json.dumps([spec, denoise, studio], sort_keys=True, separators=(",", ":")).encode())


def studio(sc, threads, denoise):
    sc.render.threads_mode = "FIXED"
    sc.render.threads = threads
    sc.render.use_compositing = False
    sc.render.use_persistent_data = False
    sc.cycles.use_auto_tile = True
    sc.cycles.tile_size = 384
    sc.cycles.use_denoising = denoise == "oidn"
    if sc.cycles.use_denoising:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
        sc.cycles.denoising_input_passes = "RGB_ALBEDO_NORMAL"
    sc.render.use_compositing = denoise == "bilateral"
    sc.cycles.max_bounces = 5
    sc.cycles.diffuse_bounces = 1
    sc.cycles.glossy_bounces = 2
    sc.cycles.transmission_bounces = 4
    sc.cycles.transparent_max_bounces = 10
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.cycles.use_adaptive_sampling = False
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.render.image_settings.compression = 75
    sc.render.use_stamp = False


def publish(args, key, view):
    import bpy
    from science_scene import assemble
    out = args.outdir / key
    spec = recipe(key, view, args.width, args.samples)
    validate(spec)
    fingerprint = recipe_sha256(spec, args.denoise, args.studio)
    png, meta = out / (view+".png"), out / (view+".json")
    if not args.replace and meta.is_file() and png.is_file():
        old = json.loads(meta.read_text(encoding="utf-8"))
        if old.get("scene_sha256") == fingerprint and old.get("sha256") == sha(png.read_bytes()):
            return "cached"
        raise ValueError(f"changed recipe or file for {key}/{view}, inspect before --replace")
    if not args.replace and (meta.exists() or png.exists()):
        raise ValueError(f"incomplete pair for {key}/{view}, inspect before --replace")
    sc, manifest = assemble(spec)
    studio(sc, args.threads, args.denoise)
    if nested_glass(key, view):
        sc.cycles.max_bounces = 12
        sc.cycles.transmission_bounces = 10
        sc.cycles.min_light_bounces = 8
        manifest["transmission_bounces"] = sc.cycles.transmission_bounces
    if view == "transparent":
        sc.cycles.transparent_max_bounces = 24
        sc.cycles.min_transparent_bounces = 16
    if args.denoise == "bilateral":
        from science_scene import enable_bilateral
        enable_bilateral(sc)
    if args.studio == "illustration":
        from illustration_studio import configure
        configure(sc,spec)
    if not any(p["visibility"] == "visible" for p in manifest["parts"]):
        raise ValueError("no visible part")
    out.mkdir(exist_ok=True, parents=True)
    with TemporaryDirectory(dir=out, prefix=".building-") as tmp:
        src = Path(tmp)/"view.png"
        sc.render.filepath = str(src)
        if args.denoise == "bounded":
            from render_finish import output
            output(sc,src,coverage=view == "transparent")
            if view == "transparent":
                manifest["coverage"] = "Cycles primary transmission"
        elif "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("render failed")
        buf = publishable_png(src.read_bytes())
        src.write_bytes(buf)
        w,h = manifest["width"], manifest["height"]
        if buf[:8] != b"\x89PNG\r\n\x1a\n" or buf[25] != 6 or int.from_bytes(buf[16:20], "big") != w or int.from_bytes(buf[20:24], "big") != h:
            raise RuntimeError("expected full-size RGBA PNG")
        manifest.update(device=key, name=INDEX[key][1], view=view, samples=spec["render"]["samples"], denoise=args.denoise,
                        blender_version=bpy.app.version_string, renderer="Cycles", studio=args.studio, sha256=sha(buf),
                        scene_sha256=fingerprint)
        label = src.with_suffix(".json")
        label.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
        os.replace(src, png)
        os.replace(label, meta)
    return "rendered"


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--outdir", type=Path)
    p.add_argument("--view", action="append", choices=tuple(VIEWS), help="select one or more complete views")
    p.add_argument("--only", action="append", help="repeat DEVICE/VIEW to select entries")
    p.add_argument("--threads", type=int, default=max(1, min(6, (os.cpu_count() or 2)-1)))
    p.add_argument("--width", type=int, help="test width, in a separate output directory")
    p.add_argument("--samples", type=int)
    p.add_argument("--denoise", choices=("bounded","oidn", "bilateral", "off"), default="bounded")
    p.add_argument("--studio", choices=("bsdf","illustration"), default="bsdf")
    p.add_argument("--replace", action="store_true")
    p.add_argument("--validate-only", action="store_true")
    args = p.parse_args(sys.argv[sys.argv.index("--")+1:] if "--" in sys.argv else sys.argv[1:])
    if not args.validate_only and not args.outdir:
        p.error("rendering requires --outdir")
    if args.studio == "illustration":
        args.denoise = "off"
    if args.outdir:
        args.outdir = args.outdir.resolve()
    tasks = schedule()
    if args.view:
        tasks = [item for item in tasks if item[1] in args.view]
    if args.only:
        selected = [tuple(item.split("/")) for item in args.only]
        if any(item not in tasks for item in selected):
            p.error("unsupported combination")
        tasks = selected
    if not 1 <= args.threads <= 1024:
        p.error("invalid thread count")
    errors = []
    for num, (key, view) in enumerate(tasks, 1):
        start = time.monotonic()
        try:
            if args.validate_only:
                validate(recipe(key, view, args.width, args.samples))
                status = "valid"
            else:
                status = publish(args, key, view)
        except Exception as exc:
            import traceback
            traceback.print_exc()
            errors.append((key, view, str(exc)))
            status = "failed"
        print(f"ATLAS {num}/{len(tasks)} {key}/{view} {status} {time.monotonic()-start:.2f}s", flush=True)
        if len(errors) >= 3:
            break
    if errors:
        raise RuntimeError(f"atlas errors: {errors}")


if __name__ == "__main__":
    main()
