"""Finish new Blender illustrations and cap the CPU OIDN filter's working memory.

Loads the Intel Open Image Denoise 2 library from the same trusted Blender
distribution. No downloads. API: https://www.openimagedenoise.org/documentation.html
Only applied to in-process studio renders, never user-provided scientific imagery.
"""
from array import array
import ctypes as ct
from pathlib import Path
import time

import struct
import zlib

P = ct.c_void_p
S = ct.c_char_p
I = ct.c_int
N = ct.c_size_t
B = ct.c_bool
FLOAT3 = 3


def publishable_png(buf):
    """Drop Blender scene/time/file metadata without re-encoding any pixels."""
    if not buf.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ValueError("not a PNG")
    offset, keep = 8, [buf[:8]]
    while offset+12 <= len(buf):
        length, kind = struct.unpack_from(">I4s",buf,offset)
        end = offset+length+12
        if end > len(buf) or zlib.crc32(buf[offset+4:end-4]) != struct.unpack_from(">I",buf,end-4)[0]:
            raise ValueError("broken render chunk")
        if kind in (b"IHDR",b"sRGB",b"gAMA",b"cHRM",b"pHYs",b"IDAT",b"IEND"):
            keep.append(buf[offset:end])
        offset = end
        if kind == b"IEND" and end == len(buf):
            return b"".join(keep)
    raise ValueError("missing PNG end")


def choose_filter(requested):
    if requested in ("off","bilateral"):
        return requested
    if requested not in ("bounded","auto"):
        raise ValueError("unsupported denoising mode")
    try:
        oidn_api()
    except (AttributeError, OSError, RuntimeError) as exc:
        if requested == "bounded":
            raise RuntimeError("Bundled OIDN 2 unavailable. Try --denoise bilateral.") from exc
        print("Using the Blender bilateral filter; no compatible bundled OIDN 2.",flush=True)
        return "bilateral"
    return "bounded"


def oidn_api():
    import bpy
    root=Path(bpy.app.binary_path).resolve().parent
    paths=[root/"blender.shared"/"OpenImageDenoise.dll",root/"OpenImageDenoise.dll",
           root/"lib"/"libOpenImageDenoise.so.2",root/"lib"/"libOpenImageDenoise.so"]
    path=next((p for p in paths if p.is_file() and root in p.resolve().parents),None)
    if not path:
        raise RuntimeError("No bundled OIDN 2 library. Use official Blender 4.5 LTS x64 or --denoise bilateral.")
    api=ct.CDLL(str(path))
    for name,ret,args in (
        ("NewDevice",P,[I]),("CommitDevice",None,[P]),("SetDeviceInt",None,[P,S,I]),
        ("GetDeviceError",I,[P,ct.POINTER(S)]),("ReleaseDevice",None,[P]),
        ("NewFilter",P,[P,S]),("SetSharedFilterImage",None,[P,S,P,I,N,N,N,N,N]),
        ("SetFilterInt",None,[P,S,I]),("SetFilterBool",None,[P,S,B]),
        ("CommitFilter",None,[P]),("ExecuteFilter",None,[P]),("ReleaseFilter",None,[P]),
    ):
        fn=getattr(api,"oidn"+name)
        fn.argtypes=args
        fn.restype=ret
    return api


def denoise(buffer, width, height, threads):
    api=oidn_api()
    device=api.oidnNewDevice(1)  # OIDN_DEVICE_TYPE_CPU
    if not device:
        raise RuntimeError("OIDN CPU unavailable")
    def check():
        message=S()
        code=api.oidnGetDeviceError(device,ct.byref(message))
        if code:
            raise RuntimeError("OIDN %s %s"%(code,(message.value or b"error").decode("utf-8","replace")))
    try:
        api.oidnSetDeviceInt(device,b"numThreads",threads)
        api.oidnCommitDevice(device)
        check()
        job=api.oidnNewFilter(device,b"RT")
        if not job:
            raise RuntimeError("OIDN RT unavailable")
        try:
            raw,n=buffer.buffer_info()
            if n!=width*height*4 or buffer.itemsize!=4:
                raise ValueError("Expected a full-resolution float32 RGBA image")
            # Same buffer in/out is explicitly supported. Keep the 4th channel unchanged.
            for slot in (b"color",b"output"):
                api.oidnSetSharedFilterImage(job,slot,raw,FLOAT3,width,height,0,16,16*width)
            api.oidnSetFilterBool(job,b"hdr",True)
            api.oidnSetFilterInt(job,b"maxMemoryMB",144)
            api.oidnCommitFilter(job)
            check()
            api.oidnExecuteFilter(job)
            check()
        finally:
            api.oidnReleaseFilter(job)
    finally:
        api.oidnReleaseDevice(device)


def coverage_pass(sc, path, width, height):
    """Trace a separate Cycles opacity pass for a new translucent illustration.

    Trace primary transmission only, using the same camera, object geometry,
    opacity values and pixel sampling as the colour render. Black emission
    stops rays at solid parts. No image-space alpha blur or edge dilation.
    """
    import bpy
    slots, masks = [], {}
    settings = sc.cycles
    old = sc.render.filepath, settings.min_transparent_bounces, settings.transparent_max_bounces
    try:
        for obj in sc.objects:
            if obj.type != "MESH" or obj.hide_render:
                continue
            for slot in obj.material_slots:
                source = slot.material
                if source is None:
                    continue
                opacity = source.diffuse_color[3]
                if opacity not in masks:
                    mask = bpy.data.materials.new("Coverage")
                    masks[opacity] = mask
                    mask.use_nodes = True
                    tree = mask.node_tree
                    tree.nodes.clear()
                    end = tree.nodes.new("ShaderNodeOutputMaterial")
                    shader = tree.nodes.new("ShaderNodeBsdfTransparent" if opacity < 1 else "ShaderNodeEmission")
                    shader.inputs["Color"].default_value = (1-opacity,)*3 + (1.0,)
                    tree.links.new(shader.outputs[0],end.inputs["Surface"])
                slots.append((slot,source))
                slot.material = masks[opacity]
        settings.transparent_max_bounces = settings.min_transparent_bounces = 32
        sc.render.filepath = str(path)
        if "FINISHED" not in bpy.ops.render.render(write_still=True):
            raise RuntimeError("Cycles coverage render failed")
        matte = bpy.data.images.load(str(path),check_existing=False)
        try:
            if tuple(matte.size) != (width,height):
                raise ValueError("unexpected coverage resolution")
            rgba=array("f",[0.])*(width*height*4)
            matte.pixels.foreach_get(rgba)
            return rgba[3::4]
        finally:
            bpy.data.images.remove(matte)
    finally:
        for slot, source in reversed(slots):
            slot.material = source
        for material in masks.values():
            bpy.data.materials.remove(material)
        sc.render.filepath, settings.min_transparent_bounces, settings.transparent_max_bounces = old


def output(sc,path,coverage=False):
    """Keep scene-linear RGBA before converting to the same final AgX display."""
    import bpy
    oidn_api()
    raw=path.with_suffix(".exr")
    sc.render.image_settings.file_format="OPEN_EXR"
    sc.render.image_settings.color_mode="RGBA"
    sc.render.image_settings.color_depth="16"
    sc.render.image_settings.exr_codec="ZIP"
    sc.render.filepath=str(raw)
    if "FINISHED" not in bpy.ops.render.render(write_still=True):
        raise RuntimeError("Cycles render failed")
    start=time.monotonic()
    # The colour EXR uses scene-linear premultiplied RGB. The matte provides
    # its matching per-pixel coverage without sampling glossy light paths.
    opacity = None
    if coverage:
        if not sc.render.film_transparent:
            raise ValueError("coverage requires transparent film")
        opacity = coverage_pass(sc,raw.with_suffix(".coverage.exr"),
                                sc.render.resolution_x,sc.render.resolution_y)
    rendered=bpy.data.images.load(str(raw),check_existing=False)
    try:
        w,h=rendered.size
        data=array("f",[0.])*(w*h*4)
        rendered.pixels.foreach_get(data)
        print(f"Bounded CPU denoise {w} x {h}",flush=True)
        denoise(data,w,h,min(4,sc.render.threads))
        if opacity is not None:
            if len(opacity)!=w*h:
                raise ValueError("coverage does not match render")
            data[3::4]=opacity
        rendered.pixels.foreach_set(data)
        del data
        rendered.update()
        sc.render.image_settings.file_format="PNG"
        sc.render.image_settings.color_depth="8"
        sc.render.image_settings.color_mode="RGBA"
        rendered.save_render(filepath=str(path),scene=sc)
    finally:
        bpy.data.images.remove(rendered)
    print(f"Studio finalization {time.monotonic()-start:.2f}s",flush=True)
