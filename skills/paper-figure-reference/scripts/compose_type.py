"""Editable bilingual labels and optional local PNG rendering for figure_compose."""
import math
import os
from pathlib import Path
import unicodedata

from compose_assets import ASSETS
from figure_overlay import check, image_size, label_text, sub


def font_candidates():
    win = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts"
    return [
        (ASSETS / "fonts" / "NotoSansCJKsc-Regular.otf", "Noto Sans CJK SC", True),
        (win / "msyh.ttc", "Microsoft YaHei", True),
        (win / "simhei.ttf", "SimHei", True),
        (Path("/System/Library/Fonts/PingFang.ttc"), "PingFang SC", True),
        (Path("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc"), "Noto Sans CJK SC", True),
        (Path("/usr/share/fonts/truetype/wqy/wqy-zenhei.ttc"), "WenQuanYi Zen Hei", True),
        (win / "arial.ttf", "Arial", False),
        (Path("/System/Library/Fonts/Supplemental/Arial.ttf"), "Arial", False),
        (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), "DejaVu Sans", False),
    ]


def fmt(v):
    return f"{v:.3f}".rstrip("0").rstrip(".")


class Typography:
    def __init__(self, lang, size, records, warnings):
        check(lang in ("en", "zh", "bilingual"), "language 应为 en / zh / bilingual")
        self.size = size
        self.original_lang = lang
        self.path, self.family, cjk = next((x for x in font_candidates() if x[0].is_file()),
                                            (None, "sans-serif", False))
        if not cjk and lang != "en" and records:
            if all(r.get("en") for r in records):
                lang = "en"
                warnings.append("未发现可确认的中文字体，使用任务中提供的英文标注")
            else:
                warnings.append("请安装 Noto Sans CJK SC 并核对中文字形，保留给定中文")
        self.lang = lang
        self.lines = []
        self.fonts = {}
        self.checked = set()
        self.glyphs_verified = False
        if self.path:
            try:
                from PIL import ImageFont
            except ImportError:
                pass
            else:
                for px in (size, round(size * 0.82)):
                    self.fonts[px] = ImageFont.truetype(str(self.path), px)
                self.glyphs_verified = True
        if records and not self.glyphs_verified:
            warnings.append("缺少 Pillow 或可定位的字体，文本用保守字宽估算，字形和字距待核")

    def measure(self, text, size):
        font = self.fonts.get(size)
        if not font:
            width = sum(1.05 if unicodedata.east_asian_width(ch) in "WF" else
                        0.94 if ch in "WMmw" else 0.62 for ch in text) * size
            return width, -0.91 * size, 0.22 * size
        new_chars = set(text) - self.checked
        if new_chars:
            def glyph(c):
                bitmap = font.getmask(c)
                return bitmap.size, bytes(bitmap)
            missing = glyph(chr(0x10ffff))
            for c in new_chars:
                if not c.isspace():
                    shape = glyph(c)
                    check(shape != missing and any(shape[1]), f"{self.family} 缺少字形 {c!r}")
            self.checked.update(new_chars)
        l, t, r, b = font.getbbox(text, anchor="ls")
        return max(r, font.getlength(text)) - min(l, 0), t, b

    def draw(self, parent, item, xy, anchor, ref):
        """Position an entire text block by its optical center, with editable individual lines."""
        langs = ("zh", "en") if self.lang == "bilingual" else (self.lang,)
        x, y = xy
        lines = []
        for i, lang in enumerate(langs):
            word = label_text(item.get(lang))
            # Preserve the English line's intended size even if the CJK font is absent.
            size = round(self.size * 0.82) if lang == "en" and self.original_lang == "bilingual" else self.size
            w, t, b = self.measure(word, size)
            lines.append((word, lang, size, w, t, b))
        gap = self.size * 0.29
        top = y - (sum(b - t for _, _, _, _, t, b in lines) + gap * (len(lines) - 1)) / 2
        boxes = []
        for i, (word, lang, size, w, t, b) in enumerate(lines):
            left = x - {"start": 0, "middle": 0.5, "end": 1}[anchor] * w
            box = (left, top, left + w, top + b - t)
            family = self.family + ", Noto Sans CJK SC, Microsoft YaHei, PingFang SC, sans-serif"
            sub(parent, "text", {"x": fmt(x), "y": fmt(top - t), "font-family": family,
                "font-size": str(size), "text-anchor": anchor, "data-ref": ref, "data-lang": lang,
                "fill": "#486175" if i else "#162f40"}, word)
            self.lines.append({"ref": ref, "lang": lang, "text": word,
                               "box": [round(v, 2) for v in box]})
            boxes.append(box)
            top += b - t + gap
        return (min(b[0] for b in boxes), boxes[0][1], max(b[2] for b in boxes), boxes[-1][3])


def render_png(svg, dest, size, typography, warnings):
    try:
        from resvg_py import svg_to_bytes
    except ImportError:
        warnings.append("缺少 resvg-py，已保存独立 SVG，未生成 PNG")
        return {"renderer": None, "pixels_checked": False}
    options = {}
    if typography.path:
        options.update(font_files=[str(typography.path)], skip_system_fonts=True,
                       font_family=typography.family, sans_serif_family=typography.family)
    data = bytes(svg_to_bytes(svg_path=str(svg), **options))
    dest.write_bytes(data)
    mime, width, height = image_size(dest.read_bytes())
    check(mime == "image/png" and (width, height) == tuple(size), "PNG 回读尺寸不正确")
    report = {"renderer": "resvg-py", "size": [width, height], "pixels_checked": False}
    try:
        from PIL import Image
    except ImportError:
        warnings.append("PNG 已导出，缺少 Pillow，未做像素和文本区域回读")
        return report
    with Image.open(dest) as rendered:
        image = rendered.convert("L")
        low, high = image.getextrema()
        check(low < high, "PNG 为空白画面")
        # An empty box catches dropped text (e.g. a renderer ignoring a font collection).
        # It cannot prove the text or its scientific meaning is correct.
        for line in typography.lines:
            x, y, r, b = line["box"]
            crop = image.crop((math.floor(x), math.floor(y), math.ceil(r), math.ceil(b)))
            check(crop.getextrema()[0] < 174, "PNG 标注区域空白，请检查字体和渲染器：" + line["ref"])
        report.update(pixels_checked=True, nonempty_text_rows=len(typography.lines))
    return report
