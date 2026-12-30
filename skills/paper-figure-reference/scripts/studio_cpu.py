"""Verified, import-free WebAssembly renderer. No Blender, GPU or network."""
import hashlib
import math
from pathlib import Path
import struct

from studio_geometry import dot, sub, mul, project, orient, number

REVISION = "3.1"
WASM_SHA256 = "04380c04f81510e10c7d257fc10391e43f4a3987790b5afb6c6a568b71771e99"
LEGACY_SHA256 = "1d75b19745c476f4fe88873c8e5d5d93b89fc15b017341a1251350441bcff8ba"
C_SHA256 = "202d79aea03312642765c388aacfccdca7900cb7e690fc05dff8a537b3a4b1f9"
WASM = Path(__file__).resolve().parents[1]/"assets"/"cpu"/"studio.wasm"
LIMIT = 384*1024**2
TRI = struct.Struct("<20f")
MAT = struct.Struct("<12f")
SURFACES = ("outer","inner","top","base","cut","edge")


def load_wasmtime():
    """Windows may return an empty machine string when its system query fails.

    Resolve only that case from the actual 64-bit interpreter build. Scope the
    fallback to this import in the single-threaded CLI, including on failure.
    A known architecture, a 32-bit process or an unknown build is never changed.
    """
    import sys
    if sys.platform=="win32" and struct.calcsize("P")==8 and "wasmtime" not in sys.modules:
        import platform
        import sysconfig
        original = platform.machine
        if not original():
            arch = {"win-amd64":"AMD64","win-arm64":"ARM64"}.get(sysconfig.get_platform())
            if arch:
                try:
                    platform.machine = lambda: arch
                    import wasmtime
                    return wasmtime
                finally:
                    platform.machine = original
    import wasmtime
    return wasmtime


def runtime(legacy=False):
    wasmtime = load_wasmtime()
    path = WASM.with_name("studio-3.0.wasm") if legacy else WASM
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest()!=(LEGACY_SHA256 if legacy else WASM_SHA256):
        raise ValueError("离线渲染内核校验失败，请从发行包恢复")
    config = wasmtime.Config()
    config.parallel_compilation = False
    config.memory_reservation = LIMIT
    config.memory_reservation_for_growth = 0
    engine = wasmtime.Engine(config)
    module = wasmtime.Module(engine,payload)
    if module.imports or {x.name for x in module.exports}!={"memory","start","paint"}:
        raise ValueError("渲染模块必须独立，且只公开规定入口")
    store = wasmtime.Store(engine)
    store.set_limits(memory_size=LIMIT,instances=1,memories=1)
    exports = wasmtime.Instance(store,module,[]).exports(store)
    return store,exports


def availability():
    try:
        import importlib.metadata as packages
        version = packages.version("wasmtime")
    except Exception as exc:
        return None,False,type(exc).__name__
    try:
        store,api = runtime()
        ok = 0<api["start"](store)<LIMIT
        return version,ok,None if ok else "unexpected_memory_layout"
    except Exception as exc:
        return version,False,type(exc).__name__


def probe():
    return availability()[:2]


def viewport(scene,draft,prior=None):
    from figure import windows_memory
    mem = windows_memory() or {}
    commit = mem.get("commit_available_mib",4096)
    if commit < 240:
        raise MemoryError("系统可用提交额度不足，请稍后重试")
    if not draft and commit < 500:
        raise MemoryError("当前内存仅适合 --draft，正式图请待可用提交额度恢复到 500 MiB")
    dim = 800 if draft else (2048 if commit<950 else 2576)
    cam = scene.camera
    if prior is not None:
        original = prior["scale"]*max(cam.span[:2])+10
        dim = round(original)
        if dim not in ((800,) if draft else (2048,2576)) or abs(original-dim)>1e-5:
            raise ValueError("回放视图比例无效")
        if dim==2576 and commit<950:
            raise MemoryError("复现原画幅需要 950 MiB 可用提交额度，稍后可从原包重试")
    scale = (dim-10)/max(cam.span[:2])
    w,h = (max(16,math.ceil(scale*q)+10) for q in cam.span[:2])
    side = 896 if draft else 2304
    view = dict(width=w,height=h,scale=scale,center=cam.center,basis=cam.basis,
                samples=5 if draft else 24,lightmap=side,draft=draft)
    if prior is None or "studio_version" in prior:
        view.update(studio_version=REVISION,kernel=WASM_SHA256)
        if "lighting" in scene.job:
            view["lighting"]=scene.job["lighting"]
    return view


def stream(scene,view):
    cam = scene.camera
    scale = view["scale"]
    center_z = orient(cam.basis,cam.center)[2]
    data = bytearray(scene.triangles*TRI.size + MAT.size*512)
    pos,cursor = 0,0
    for part_id,(mesh,finishes) in enumerate(zip(scene.meshes,scene.materials),1):
        slots = {}
        lo,hi = mesh.bounds
        ref = mesh.spec.get("xy",[.5*(a+b) for a,b in zip(lo,hi)])
        cx,_,_ = project(cam.basis,(ref[0],ref[1],0.))
        anchor = orient(cam.basis,cam.center)
        az = math.radians(cam.azimuth)
        depth = math.sin(az)*(ref[0]-anchor[0])-math.cos(az)*(ref[1]-anchor[1])
        radius = mesh.spec.get("radius",max(hi[0]-lo[0],hi[1]-lo[1])*.5)
        for tag,(rgb,family,rough,metal) in finishes.items():
            slots[tag] = cursor
            MAT.pack_into(data,scene.triangles*TRI.size+cursor*MAT.size,
                *rgb,family,rough,metal,(lo[2]-center_z)*scale,
                (hi[2]-lo[2])*scale,SURFACES.index(tag),(cx-cam.center[0])*scale,depth*scale,radius*scale)
            cursor += 1
        pts = [mul(sub(project(cam.basis,p),cam.center),scale) for p in mesh.vertices]
        normals = {}
        def normal(n):
            if n not in normals:
                normals[n] = project(cam.basis,n)
            return normals[n]
        for (a,b,c),tag,(na,nb,nc) in mesh.triangles:
            TRI.pack_into(data,pos,*pts[a],*normal(na),*pts[b],*normal(nb),*pts[c],*normal(nc),slots[tag],part_id)
            pos += TRI.size
    return data


def render(scene,draft=False,prepared=None,prior=None):
    from PIL import Image
    view = viewport(scene,draft,prior)
    store,api = prepared or runtime(legacy="studio_version" not in view)
    mem = api["memory"]
    start = api["start"](store)
    w,h,side = view["width"],view["height"],view["lightmap"]
    pixels = w*h
    out = start+scene.triangles*TRI.size+512*MAT.size
    needed = ((out+5*pixels+15)&~15)+24*pixels+4*side**2
    if needed>LIMIT:
        raise MemoryError("场景超出渲染组件容量，请减少小零件细分")
    mem.grow(store,max(0,math.ceil(needed/65536)-mem.size(store)))
    mem.write(store,stream(scene,view),start)
    angle = math.radians(scene.camera.elevation)
    bound = math.sqrt(sum(t*t for t in scene.camera.span))*view["scale"]
    rig=view.get("lighting",{})
    options=(int(rig.get("mirror",False)),float(rig.get("balance",0))) if "studio_version" in view else ()
    code = api["paint"](store,scene.triangles,w,h,side,view["samples"],math.sin(angle),math.cos(angle),bound,*options)
    if code:
        raise ValueError(f"渲染未完成，内核返回 {code}")
    cut = out+4*pixels
    pic = Image.frombytes("RGBA",(w,h),bytes(mem.read(store,out,cut)))
    mask = Image.frombytes("L",(w,h),bytes(mem.read(store,cut,cut+pixels)))
    return pic,mask,view
