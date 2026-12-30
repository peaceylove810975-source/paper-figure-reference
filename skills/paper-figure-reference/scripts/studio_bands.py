"""Bound peak Cycles work on low-commit PCs. Crops never change the saved full camera."""
import subprocess
import tempfile
import time

HALO = 80
COUNTS = (1, 5, 8)


def segment_count(mem, draft):
    """Conservative hints for 1950 px companion renders, not an allocation guarantee."""
    free = mem.get("commit_available_mib")
    if draft or free is None:
        return 1
    if free < 3456:
        return 8
    if free < 5632 or mem.get("physical_available_mib", 8192) < 1536:
        return 5
    return 1


def ranges(height, count):
    # y increases from the bottom, as in Blender. Each interior row belongs to one band.
    if type(height) is not int or not 16 <= height <= 1950 or type(count) is not int or count not in COUNTS:
        raise ValueError("Invalid Cycles region")
    count = min(count, max(1, height // 192))
    for i in range(count):
        a, b = i*height//count, (i+1)*height//count
        yield a, b, max(0, a-HALO), min(height, b+HALO)


def validate(data, draft, count):
    size = data.get("size_px")
    if (type(size) is not list or len(size) != 2 or any(type(n) is not int or n < 16 for n in size)
            or max(size) != (680 if draft else 1950) or data.get("samples") != (5 if draft else 24)):
        raise ValueError("Cycles 分辨率或采样级别不匹配")
    plan = list(ranges(size[1], count))
    if data.get("regions", 1) != len(plan) or data.get("overlap_px", 0) != (HALO if len(plan)>1 else 0):
        raise ValueError("Cycles 分段数或重叠宽度不匹配")
    return plan


def assemble(folder, data, draft, count):
    """Verify every temporary image before accepting a stitched frame. No scaling or blending."""
    plan = validate(data, draft, count)
    if len(plan) == 1:
        return
    from PIL import Image
    w, h = data["size_px"]
    with Image.new("RGBA", (w,h)) as merged:
        for i, (a,b,lo,hi) in enumerate(plan):
            path = folder/("strip-%02d.png" % i)
            if path.is_symlink():
                raise ValueError("Unexpected linked image")
            with Image.open(path) as piece:
                if piece.mode != "RGBA" or piece.format != "PNG" or piece.size != (w,hi-lo):
                    raise ValueError(f"Cycles 分段 {i} 尺寸或通道不符")
                with piece.crop((0, hi-b, w, hi-a)) as keep:
                    merged.paste(keep, (0, h-b))
        if merged.getbbox() is None:
            raise ValueError("Cycles 视图为空")
        with (folder/"cycles.png").open("xb") as f:
            merged.save(f, format="PNG", compress_level=4)


def run_local(cmd, snapshot, timeout=1800):
    """Stop only the renderer started here if Windows commit headroom becomes critical."""
    deadline = time.monotonic()+timeout
    with tempfile.TemporaryFile() as log, subprocess.Popen(
            cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL) as child:
        try:
            while child.poll() is None:
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(cmd, timeout)
                try:
                    child.wait(timeout=1.)
                except subprocess.TimeoutExpired:
                    remaining = (snapshot() or {}).get("commit_available_mib")
                    if remaining is not None and remaining < 640:
                        raise MemoryError(f"渲染时剩余提交额度仅 {remaining} MiB，已暂停本次 Blender 任务")
        finally:
            if child.poll() is None:
                child.kill()
                child.wait()
        if child.returncode:
            log.seek(max(0, log.seek(0, 2)-1000))
            raise ValueError("Blender 退出 "+str(child.returncode)+" "+log.read().decode("utf8","replace"))
