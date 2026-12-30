"""Project the same drawing edition from a trusted checkout, full ZIP or Git tree.

Never use this module to audit a download. The independent, standalone
tools/verify_release.py treats the package being inspected as untrusted data.
"""
import json
import posixpath
import re
from urllib.parse import unquote

NAME = "paper-figure-reference"
PREFIX = f"skills/{NAME}/"
MARKER = "DRAW-EDITION.json"
OMIT_FOLDERS = (
    "assets/renders/", "assets/gallery/", "examples/device-library/",
    "references/学科文献/", "references/图形分类/", "references/原图/",
)
OMIT_FILES = {
    "references/案例索引.jsonl", "references/期刊索引.md", "references/专题选图.md",
    "references/专题索引.json", "references/装置绘图/设备图谱.png",
    "examples/new-stage/scene.view.json", "examples/new-stage/scene.view.png",
}
LINK = re.compile(r"(!?)\[([^\]\n]*)\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)\n]+[\"'])?\s*\)")


def marker(version):
    data = {"name": NAME, "schema": 1, "version": version, "edition": "draw"}
    return (json.dumps(data, sort_keys=True) + "\n").encode("ascii")


def keep_skill(path):
    if path.startswith("tests/"):
        return path == "tests/test_studio.py"
    if path == "assets/gallery/annotate.png":
        return True  # The annotation self-test can still compare every pixel.
    return (path not in OMIT_FILES and not (path.rstrip("/") + "/").startswith(OMIT_FOLDERS)
            and not (path.startswith("references/装置绘图/模板/") and path.endswith((".png", ".blend"))))


def keep_package(path):
    if path.startswith(PREFIX):
        return keep_skill(path[len(PREFIX):])
    return not (path == "tests" or path.startswith("tests/") or path == "tools/make_paired.py")


def draw_text(path, data):
    """Replace only links to explicitly omitted files, never suppress a broken link."""
    def replace(match):
        _, label, url = match.groups()
        if url.startswith(("https://", "http://", "mailto:", "#")):
            return match.group()
        target = unquote(url.split("#", 1)[0].split("?", 1)[0])
        target = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
        if not keep_package(target):
            return (label or "配图") + "（仅完整版）"
        return match.group()

    if not path.endswith(".md"):
        return data
    text = LINK.sub(replace, data.decode("utf-8"))
    if path == "README.md":
        text = ("> **轻量绘图版 draw**　[安装与功能范围](docs/轻量安装.md)。"
                "预渲染图库、论文原图、离线书目及部分配套视图仅随完整版提供。\n\n" + text)
    return text.encode("utf-8")
