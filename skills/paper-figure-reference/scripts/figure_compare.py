"""Compare regenerated public demonstrations to packaged PNGs offline.

No tolerance grants an automatic pass. Return exact decoded RGBA equality and
pixel-difference measurements for investigating rendering differences.
"""
import hashlib
from pathlib import Path

from figure_overlay import check, image_size

REFERENCE = Path(__file__).resolve().parents[1] / "assets" / "gallery"
EXAMPLES = ("cell", "workflow", "annotate")


def compare(bundle, sample):
    check(sample in EXAMPLES, "仅支持 cell、workflow、annotate 三个公开样例")
    path = bundle / "figure.png"
    original = REFERENCE / (sample + ".png")
    if sample!="annotate" and (REFERENCE.parents[1]/"DRAW-EDITION.json").is_file():
        raise ValueError("轻量绘图版内置 annotate 比对。cell 与 workflow 基准图随完整包提供，不能以不同底图比较。")
    check(original.is_file(), "缺少公开样例基准 PNG，请确认安装的版本")
    check(path.is_file(), "未找到本次导出的 figure.png")
    return compare_png(original, path, sample)


def compare_png(original, path, sample):
    """Compare two independent raster exports, preserving alpha and hidden RGB."""
    check(not original.samefile(path), "请提供实际运行生成的目录")
    try:
        from PIL import Image, ImageChops
    except ImportError as exc:
        raise ValueError("逐像素对比需要 Pillow，请使用安装器返回的 Python") from exc

    data = {"sample":sample, "status":"different", "exact":False}
    for name, p in (("reference", original), ("actual", path)):
        check(p.stat().st_size <= 64 * 1024**2, "样例图片过大")
        raw = p.read_bytes()
        mime, w, h = image_size(raw)
        check(mime=="image/png" and 0 < w*h <= 24_000_000 and raw[24] <= 8,
              "样例必须为不超过 24 MP 的普通 8 位 PNG")
        data[name] = {"size":[w,h], "sha256":hashlib.sha256(raw).hexdigest()}
        del raw
    if data["actual"]["size"] != data["reference"]["size"]:
        data["reason"] = "画布尺寸不同，未缩放或对齐"
        return data
    changed = large = max_delta = total = 0
    with Image.open(original) as a, Image.open(path) as b:
        for y in range(0, h, 64):
            area = (0, y, w, min(h,y+64))
            delta = ImageChops.difference(a.crop(area).convert("RGBA"), b.crop(area).convert("RGBA"))
            magnitude = Image.new("L", delta.size)
            for plane in delta.split():
                magnitude = ImageChops.lighter(magnitude, plane)
            hist = magnitude.histogram()
            changed += sum(hist[1:])
            large += sum(hist[32:])
            total += sum(d*n for d,n in enumerate(hist))
            max_delta = max(max_delta, magnitude.getextrema()[1])
    data.update(status="identical" if not changed else "different", exact=not changed,
                compared_pixels=w*h, changed_pixels=changed, changed_fraction=changed/(w*h),
                max_channel_delta=max_delta, pixels_delta_ge_32=large, mean_max_delta=total/(w*h))
    return data
