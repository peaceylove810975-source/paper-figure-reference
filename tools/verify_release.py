#!/usr/bin/env python3
"""Read-only, offline verifier for a Figure Skill directory or release ZIP.

Use a trusted copy of this script. Never import code from the package under test.
Python 3.9+, standard library only.
"""
import argparse
import ast
import hashlib
import json
import math
import os
import posixpath
import re
import stat
import struct
import sys
import zipfile
import zlib
from collections import Counter
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlsplit

NAME = "paper-figure-reference"
VERSION = "3.1.0"
RECEIPT = ".paper-figure-install.json"
DRAW_MARKER = "DRAW-EDITION.json"
DRAW_LIMIT = 15_000_000
LIBRARY = "references/案例索引.jsonl"
COLLECTION = "references/学科文献/"
COLLECTION_SHA = "8b26b464c5003a69dc6777e6158b0443352a34cc44a2f997f44607ed394b5433"
RENDERS = "assets/renders/"
STUDIO_WASM = "assets/cpu/studio.wasm"
STUDIO_30 = "assets/cpu/studio-3.0.wasm"
STUDIO_30_SHA = "1d75b19745c476f4fe88873c8e5d5d93b89fc15b017341a1251350441bcff8ba"
STUDIO_CODE = "scripts/studio_cpu.py"
STUDIO_SOURCE = "tools/studio.c"
BLUEPRINT = re.compile(r"examples/blueprints/[a-z0-9][a-z0-9_-]*\.json")
STUDIO_FILES = {
    STUDIO_WASM, STUDIO_CODE, "scripts/blueprint_measure.py", "scripts/studio.py",
    "scripts/studio_geometry.py", "scripts/studio_layout.py", "scripts/studio_glb.py", "scripts/studio_blender.py",
    "examples/blueprints/optical.json", "examples/blueprints/cutaway.json",
}
STUDIO_31 = {
    "scripts/glyph_match.py", "scripts/leader_measure.py", "scripts/studio_audit.py", "scripts/studio_foreground.py",
    "scripts/studio_catalog.py", "scripts/studio_fit.py", "scripts/studio_resume.py", "scripts/studio_bands.py",
    "scripts/studio_numbered.py", "scripts/studio_print.py",
}
DRAW_EXAMPLES = {
    "examples/paired/front.png", "examples/paired/side.png", "examples/paired/observations.json",
    "examples/flow/coil.json",
}
PACKAGE_CORE = {"VERSION", "install.py", "get_skill.py", "editions.py", "requirements.txt",
                STUDIO_SOURCE, "tools/build_studio.py", "tools/verify_release.py", "tools/build_release.py"}
BASE_VIEWS = ("standard", "side", "isometric")
EXTRA_VIEWS = ("section", "transparent", "exploded")
# A change in a published image, attribution, source or licence needs explicit review.
EVIDENCE = "id sha256 licence license_label authors rights doi guide preview url figure_url img".split()
EVIDENCE_SHA = "ce011079d6d5ad6ff9c3026115830fb0902b2662a03badfc7180ef2ffd74aa45"
CATALOG_SHA = "2bc246c7d641042cc8c131582a40526b77b64061a7b63acf94eaa8a921165c39"
PUBLIC_BINARIES = {
    "assets/gallery/new-stage.png": "a99ed1e2439a5acbb528c42bdc0ea526dbd306ac29c8187ebd3d9d4c8a7aa2b7",
    "examples/new-stage/scene.view.png": "fe2dd57c71a697fd2c1349d4893935a20bd1d2671cc73eae08e136679ce94452",
    "examples/new-stage/scene.view.json": "e9f48ed7feb8453d87f0db54ffec84911be56a06e78eaea4dacb0906e0274801",
    "references/装置绘图/模板/plate-cell.blend": "06a25c3a03b9ded06d0eeca600dde6b7264c09cf50f09e8d4d6710b35bd5efac",
    "assets/fonts/NotoSansCJKsc-Regular.otf": "2c76254f6fc379fddfce0a7e84fb5385bb135d3e399294f6eeb6680d0365b74b",
}
LICENCES = {
    "https://creativecommons.org/licenses/by/4.0/": "CC BY 4.0",
    "https://creativecommons.org/licenses/by/3.0/": "CC BY 3.0",
    "https://creativecommons.org/licenses/by-nc-nd/4.0/": "CC BY-NC-ND 4.0",
}
REQUIRED = {
    "SKILL.md", "agents/openai.yaml", LIBRARY, "references/README.md",
    "references/成稿核验.md", "references/专题索引.json", "references/期刊索引.md",
    "references/装置绘图/README.md", "assets/fonts/LICENSE", "examples/compose-job.json",
} | set(PUBLIC_BINARIES) | STUDIO_FILES | STUDIO_31 | DRAW_EXAMPLES
REQUIRED.update({
    STUDIO_30,
    "examples/annotate-job.json", "examples/annotate-source.png", "assets/gallery/annotate.png",
    "references/三维重建.md", "references/建模与验收.md", "references/same-canvas-edit.md",
    "scripts/figure.py", "scripts/find_figures.py", "scripts/literature.py",
    COLLECTION + "目录.json", COLLECTION + "主图索引.jsonl", COLLECTION + "README.md", "scripts/device_catalog.py",
    "scripts/device_geometry.py", "scripts/device_library.py", "scripts/device_materials.py",
    "scripts/figure_edit.py", "scripts/figure_overlay.py", "scripts/science_scene.py",
    "scripts/figure_compose.py", "scripts/compose_type.py", "scripts/compose_assets.py",
    "scripts/visible_anchors.py", "scripts/setup_blender.py", "scripts/figure_inspect.py",
    "scripts/figure_compare.py", "scripts/scene_validation.py", "scripts/render_finish.py",
    "scripts/figure_replay.py", "scripts/figure_bundle.py", "scripts/device_explode.py",
    "scripts/figure_auto.py", "scripts/figure_view.py", "scripts/figure_workflow.py",
    "examples/new-stage/draw.json", "examples/new-stage/scene.json", "references/自动出图与新装置.md",
})
# A separate, explicit contract. A missing file never changes a full package into draw.
FULL_ONLY = {
    LIBRARY, "references/专题索引.json", "references/专题选图.md", "references/期刊索引.md",
    "references/装置绘图/设备图谱.png", "examples/new-stage/scene.view.json",
    "examples/new-stage/scene.view.png", "references/装置绘图/模板/plate-cell.blend",
}
FULL_FOLDERS = (RENDERS, COLLECTION, "references/原图/", "references/图形分类/",
                "examples/device-library/", "assets/gallery/")


def only_full(path):
    return (path in FULL_ONLY or (path.startswith(FULL_FOLDERS) and path != "assets/gallery/annotate.png")
            or (path.startswith("tests/") and path != "tests/test_studio.py")
            or (path.startswith("references/装置绘图/模板/") and path.endswith((".png", ".blend"))))


DRAW_REQUIRED = {name for name in REQUIRED if not only_full(name)} | {DRAW_MARKER, "tests/test_studio.py"}
REFERENCE_ART = {"references/装置绘图/设备图谱.png", "references/装置绘图/设备图谱.svg"} | {
    "references/装置绘图/模板/" + name for name in (
        "assembled.png", "cutaway.png", "exploded.png", "isometric.png", "loop.png",
        "transparent.png", "cutaway.svg", "isometric.svg", "loop.svg",
    )
}
EXAMPLES = DRAW_EXAMPLES | {"examples/" + name for name in (
    "compose-job.json", "detail-panel.json", "make_edit_example.py", "overlay.json",
    "render-job.json", "review-example.json", "science-scene.json", "device-library/atlas-60.png",
    "annotate-job.json", "annotate-source.png", "compose-cell.json",
    "new-stage/draw.json", "new-stage/scene.json",
)} | {"assets/gallery/" + name for name in (
    "cell.png", "workflow.png", "annotate.png", "devices.jpg", "views.jpg", "compare.png",
    "optical.png", "cutaway.png", "paired.png", "coil.png",
)}
TEXT = {".md", ".txt", ".json", ".jsonl", ".py", ".yaml", ".yml", ".svg", ".csv", ".tsv", ".c"}
ALLOWED = {
    "agents": {".yaml"},
    "tests": {".py", ".json"},
    "references": {".md", ".json", ".jsonl"},
    "assets/fonts": {".txt", ".md", ".json"},
    "assets/renders": {".png", ".json"},
}
PACKAGE_FILES = {"README.md", "CHANGELOG.md", "VERSION", "install.py", "get_skill.py", "editions.py", "requirements.txt",
                 "SHA256SUMS.txt", "LICENSE", "LICENSE.md", "LICENSE.txt"}
PRIVATE = re.compile(
    r"(?i)(?:\b[a-z]:[\\/]+(?:users|documents and settings|[^\\/\s<>]{2,})[\\/]"
    r"|/(?:users|home|mnt/[a-z])/[^\s/]+/|file:/{2,3}[^/\s]+"
    r"|-----BEGIN [A-Z ]*PRIVATE KEY-----|(?:gh[pousr]_|github_pat_|sk-)[A-Za-z0-9_-]{25,}"
    r"|(?:api[_-]?key|access[_-]?token|password)[\"']?\s*[:=]\s*[\"'][A-Za-z0-9_./+=-]{12,}"
    r"|(?:仅限内部|禁止对外|不得对外)(?:使用|发布|公开)|confidential\s*[-:]\s*internal)"
)
DISALLOWED = re.compile(
    r"(?i)(?:^|/)(?:\.|__pycache__(?:/|$)|node_modules(?:/|$)|"
    r"(?:private|confidential|secrets?|credentials?|backup|tmp|私密|机密)(?:[-_. /]|$))"
    r"|(?:[.~]bak|~|\.orig|\.tmp|\.log|\.pyc|\.blend[0-9]+)$"
)
LINK = re.compile(r"\]\(\s*<?([^)\s>]+)>?(?:\s+[\"'][^)\n]+[\"'])?\s*\)")
HEX = re.compile(r"[0-9a-f]{64}")


def sha(data):
    return hashlib.sha256(data).hexdigest()


def safe_name(name):
    """Reject traversal and Windows aliases before examining an archive member."""
    return (isinstance(name, str) and bool(name)
            and not re.search(r'[\\:<>"|?*\x00-\x1f]', name)
            and all(s and s not in (".", "..") and not s.endswith((" ", "."))
                    and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?", s)
                    for s in name.split("/")))


def is_link(path):
    # Windows junctions also redirect outside the verified tree.
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & 0x400)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def constants(code, names):
    """Only inspect module-level string literals. Never execute the inspected module."""
    values = {}
    for node in ast.parse(code).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            key = getattr(node.targets[0], "id", None)
            if key in names:
                require(key not in values and isinstance(node.value, ast.Constant)
                        and isinstance(node.value.value, str), "expected unique string literal")
                values[key] = node.value.value
    require(values.keys() == set(names), "missing version or checksum declaration")
    return values


def check_wasm(data):
    """Inspect the section table offline, independently of the optional WASM engine."""
    require(data.startswith(b"\0asm\x01\0\0\0") and len(data) <= 8 * 1024**2,
            "invalid WebAssembly header or size")

    def uint(pos, end):
        value = 0
        for shift in range(0, 35, 7):
            require(pos < end, "truncated WebAssembly integer")
            byte = data[pos]
            pos += 1
            value |= (byte & 127) << shift
            if byte < 128:
                require(value < 2**32, "invalid WebAssembly integer")
                return value, pos
        raise ValueError("invalid WebAssembly integer")

    offset = 8
    seen = set()
    while offset < len(data):
        tag = data[offset]
        require(tag <= 13 and (not tag or tag not in seen), "invalid WebAssembly section")
        seen.add(tag)
        size, start = uint(offset + 1, len(data))
        offset = start + size
        require(offset <= len(data), "truncated WebAssembly section")
        if tag == 2:
            count, end = uint(start, offset)
            require(count == 0 and end == offset, "WebAssembly host imports are not allowed")
        elif tag == 10:
            count, end = uint(start, offset)
            require(count > 0 and end < offset, "empty WebAssembly code")
    require({1, 3, 7, 10} <= seen, "missing WebAssembly definitions, exports or code")


def parse_json(data):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON field")
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=unique)


def raise_walk_error(error):
    raise error


def check_png(data, width, height):
    """Validate chunk CRCs and bounded decompression for the 8-bit render format."""
    require(data.startswith(b"\x89PNG\r\n\x1a\n"), "invalid PNG signature")
    require(0 < width <= 8192 and 0 < height <= 8192 and width * height <= 24_000_000,
            "unsupported image size")
    offset, payload, stride = 8, bytearray(), None
    while offset + 12 <= len(data):
        size, tag = struct.unpack_from(">I4s", data, offset)
        end = offset + 8 + size
        require(end + 4 <= len(data), "truncated PNG")
        require(zlib.crc32(data[offset + 4:end]) == struct.unpack_from(">I", data, end)[0],
                "PNG chunk checksum mismatch")
        chunk = data[offset + 8:end]
        if tag == b"IHDR":
            require(offset == 8 and size == 13, "bad PNG header")
            w, h, depth, color, compression, filtering, interlace = struct.unpack(">IIBBBBB", chunk)
            require((w, h) == (width, height), "PNG dimensions differ from JSON")
            require(depth == 8 and color == 6 and not (compression or filtering or interlace),
                    "expected non-interlaced RGBA PNG")
            stride = width * 4 + 1
        elif tag in (b"tEXt", b"iTXt"):
            require(not PRIVATE.search(chunk.decode("utf-8", "replace")), "private PNG metadata")
        elif tag == b"IDAT":
            require(stride, "missing PNG header")
            payload.extend(chunk)
        elif tag == b"IEND":
            require(size == 0 and end + 4 == len(data) and payload, "invalid PNG ending")
            decoder = zlib.decompressobj()
            # Verify large images without allocating a second, uncompressed image.
            decoded = 0
            while not decoder.eof:
                block = decoder.decompress(payload, 256 * 1024)
                payload = decoder.unconsumed_tail
                require((block or decoder.eof) and decoded + len(block) <= stride * height,
                        "invalid PNG pixel stream")
                first = (-decoded) % stride
                require(max(block[first::stride], default=0) <= 4, "invalid PNG row filter")
                decoded += len(block)
            require(not decoder.unused_data and decoded == stride * height, "invalid PNG pixel stream")
            return
        offset = end + 4
    raise ValueError("missing PNG end")


def catalog(code):
    # Read only literals. Executing the downloaded device_catalog.py would be unsafe.
    values = {}
    for n in ast.parse(code).body:
        if isinstance(n, ast.Assign) and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name):
            key = n.targets[0].id
            if key in ("GROUPS", "PRIORITY"):
                require(key not in values, "repeated catalog declaration")
                values[key] = ast.literal_eval(n.value)
    groups, priority = values["GROUPS"], set(values["PRIORITY"])
    require(len(groups) == 10 and all(len(row.split()) == 6 for _, row in groups),
            "expected ten groups of six devices")
    ids = [item.split(":")[0] for _, row in groups for item in row.split()]
    require(len(set(ids)) == 60 and len(priority) == 12 and priority <= set(ids),
            "incorrect device or priority count")
    identity = "\n".join(sorted(ids)) + "\n\n" + "\n".join(sorted(priority))
    require(sha(identity.encode()) == CATALOG_SHA, "catalog differs from reviewed device list")
    return ids, priority


class Audit:
    def __init__(self, source_only=False, *, edition=None):
        self.source_only = source_only
        self.expected_edition = edition
        self.edition = None
        self.archive = None
        self.members = {}
        self.errors = []
        self.digests = {}
        self.normalized = {}
        self.texts = {}
        self.counts = Counter(images=0, devices=0, renders=0, links=0, manifest=0)
        self.licences = Counter()

    def problem(self, name, message):
        # Report the failing relative file only, never excerpts, credentials or home paths.
        self.errors.append(f"{'[redacted]' if PRIVATE.search(name) else name}: {message}")

    def index(self, root):
        names = set()

        def add(name, item, size):
            require(safe_name(name) and name.casefold() not in names, "unsafe or duplicate path")
            names.add(name.casefold())
            require(size <= 128 * 1024**2 and len(names) <= 5000, "package limits exceeded")
            self.members[name] = item
            return size

        total = 0
        if root.is_file():
            self.archive = zipfile.ZipFile(root)
            for info in self.archive.infolist():
                require(info.orig_filename == info.filename, "unsafe ZIP filename normalization")
                mode = info.external_attr >> 16
                require(not stat.S_ISLNK(mode) and not info.flag_bits & 1, "linked or encrypted ZIP member")
                if info.is_dir():
                    require(safe_name(info.filename[:-1]), "unsafe ZIP directory")
                    continue
                total += add(info.filename, info, info.file_size)
        else:
            require(root.is_dir(), "directory or ZIP not found")
            # Detect an installation parent or the release wrapper without scanning other skills.
            for prefix in ("", f"skills/{NAME}", NAME, f"{NAME}/skills/{NAME}"):
                candidate = root / prefix
                if (candidate / "SKILL.md").is_file():
                    break
            else:
                raise ValueError("cannot locate SKILL.md")
            for ancestor in (candidate, *candidate.parents):
                require(not is_link(ancestor), "linked skill root")
                if ancestor == root:
                    break
            repository = None
            if prefix.startswith(NAME + "/") and (root / NAME / "SHA256SUMS.txt").is_file():
                root = root / NAME
            elif not (root / "SHA256SUMS.txt").is_file():
                # A checkout has no release manifest. Include just the release entry
                # points and C source, without walking .git or local build directories.
                if prefix == f"skills/{NAME}" and (root / "VERSION").is_file():
                    repository = root
                root = candidate
            staged = (root / "SHA256SUMS.txt").is_file()
            for directory, dirs, files in os.walk(root, onerror=raise_walk_error):
                for child in dirs + files:
                    file = Path(directory) / child
                    require(not is_link(file), "symbolic links and junctions are not allowed")
                if not staged and "__pycache__" in dirs:
                    dirs.remove("__pycache__")
                for child in files:
                    file = Path(directory) / child
                    require(file.is_file(), "non-regular package file")
                    total += add(file.relative_to(repository or root).as_posix(), file, file.stat().st_size)
            if repository:
                for name in sorted(PACKAGE_CORE):
                    file = repository / name
                    require(file.is_file() and not is_link(file) and not is_link(file.parent),
                            "missing or linked package entry point")
                    total += add(name, file, file.stat().st_size)
        require(total <= 1024**3, "package larger than 1 GiB")
        roots = [s[:-len("SKILL.md")] for s in self.members if s.split("/")[-1] == "SKILL.md"]
        require(len(roots) == 1, "expected one SKILL.md")
        prefix = roots[0]
        if prefix.endswith(f"skills/{NAME}/"):
            wrapper = prefix[:-len(f"skills/{NAME}/")]
        else:
            wrapper = prefix
        require(wrapper.count("/") <= 1 and all(s.startswith(wrapper) for s in self.members),
                "files outside release root")
        self.members = {n[len(wrapper):]: item for n, item in self.members.items()}
        self.prefix = prefix[len(wrapper):]
        self.files = {n[len(self.prefix):] for n in self.members if n.startswith(self.prefix)}
        self.staged = bool(self.archive) or "SHA256SUMS.txt" in self.members
        self.counts["files"] = len(self.members)
        self.edition = "draw" if DRAW_MARKER in self.files else "full"
        require(self.expected_edition in (None, self.edition), "selected edition does not match package")
        if self.archive:
            label = re.fullmatch(re.escape(f"{NAME}-v{VERSION}-") + r"(full|draw)\.zip", root.name)
            require(not label or label[1] == self.edition, "ZIP filename does not match edition")
        if self.edition == "draw" and self.archive:
            require(root.stat().st_size < DRAW_LIMIT, "draw ZIP exceeds the 15 MB budget")

    def read(self, name):
        item = self.members[name]
        return self.archive.read(item) if self.archive else item.read_bytes()

    def digest(self, name):
        if name not in self.digests:
            item = self.members[name]
            stream = self.archive.open(item) if self.archive else item.open("rb")
            result = hashlib.sha256()
            with stream:
                for chunk in iter(lambda: stream.read(256 * 1024), b""):
                    result.update(chunk)
            self.digests[name] = result.hexdigest()
        return self.digests[name]

    def skill_text(self, name):
        return self.texts[self.prefix + name]

    def inspect(self):
        if self.edition == "draw":
            required = DRAW_REQUIRED | {p for p in REFERENCE_ART if not only_full(p)}
            for rel in sorted(filter(only_full, self.files)):
                self.problem(rel, "full-only resource in draw edition")
            if self.prefix and self.staged and "docs/轻量安装.md" not in self.members:
                self.problem("docs/轻量安装.md", "missing drawing edition guide")
        else:
            required = REQUIRED | REFERENCE_ART
        for rel in sorted(required - self.files):
            self.problem(rel, "missing required file")
        for rel, digest in PUBLIC_BINARIES.items():
            if rel in self.files and self.digest(self.prefix + rel) != digest:
                self.problem(rel, "unexpected font or 3D template checksum")
        for name in sorted(self.members):
            ext = PurePosixPath(name).suffix.lower()
            rel = name[len(self.prefix):] if name.startswith(self.prefix) else None
            if rel == RECEIPT and not self.staged:
                allowed = True
            elif rel is not None:
                group = "/".join(rel.split("/")[:2]) if rel.startswith("assets/") else rel.split("/")[0]
                allowed = (rel in PUBLIC_BINARIES or rel in REFERENCE_ART or rel in EXAMPLES
                           or rel in (STUDIO_WASM, STUDIO_30, DRAW_MARKER)
                           or BLUEPRINT.fullmatch(rel)
                           or re.fullmatch(r"scripts/[A-Za-z0-9_]+\.py", rel)
                           or re.fullmatch(r"references/学科文献/原图/L[123]\d-\d{2,3}\.(?:jpg|png)", rel)
                           or re.fullmatch(r"references/原图/[A-Z0-9]+-\d+\.(?:jpg|png)", rel)
                           or re.fullmatch(r"references/装置绘图/设备素材/[a-z0-9-]+\.svg", rel)
                           or rel in ("SKILL.md", "README.md", "LICENSE", "LICENSE.md", "VERSION",
                                   "requirements.txt", "assets/fonts/LICENSE")
                           or ext in ALLOWED.get(group, set()))
            else:
                folder = name.split("/")[0]
                allowed = (name in PACKAGE_FILES or name == STUDIO_SOURCE
                           or ext in {"docs": {".md", ".svg", ".json"},
                           "tools": {".py", ".md"}, "tests": {".py", ".json"}}.get(folder, set()))
            if (not allowed or (rel != RECEIPT and DISALLOWED.search(name)) or PRIVATE.search(name)):
                self.problem(name, "unexpected file or private filename")
                continue
            if (rel and (rel in EXAMPLES or rel.startswith("examples/")) and ext == ".png"
                    and not self.read(name).startswith(b"\x89PNG\r\n\x1a\n")):
                self.problem(name, "invalid example PNG signature")
            if ext not in TEXT and not name.endswith(("LICENSE", "VERSION")):
                continue
            try:
                data = self.read(name)
                text = data.decode("utf-8-sig")
                if not text.strip() or "\x00" in text:
                    self.problem(name, "empty or non-text file")
                if rel == "assets/fonts/LICENSE" and "SIL OPEN FONT LICENSE" not in text.upper():
                    self.problem(name, "missing font licence text")
                if PRIVATE.search(text) or ("%" in text and PRIVATE.search(unquote(text))):
                    self.problem(name, "possible secret, private marker or personal path")
                if not (rel and rel.startswith(COLLECTION + "文献/")):
                    self.texts[name] = text
                self.digests[name] = sha(data)
                if ext in TEXT - {".csv", ".tsv"} and b"\r\n" in data:
                    self.normalized[name] = sha(data.replace(b"\r\n", b"\n"))
                if ext == ".json":
                    entry = parse_json(text)
                    if rel == DRAW_MARKER:
                        require(entry == {"name": NAME, "schema": 1, "version": VERSION, "edition": "draw"}
                                and type(entry["schema"]) is int, "invalid edition marker")
                    if rel == RECEIPT:
                        require(isinstance(entry, dict) and set(entry) == {"name", "version", "fingerprint"}
                                and entry["name"] == NAME and isinstance(entry["version"], str)
                                and entry["version"].strip() and HEX.fullmatch(entry["fingerprint"]),
                                "invalid install receipt")
            except (ValueError, TypeError):
                self.problem(name, "invalid UTF-8, JSON or installation receipt")
        if not re.search(r"(?m)^name:\s*['\"]?paper-figure-reference['\"]?\s*$",
                         self.texts.get(self.prefix + "SKILL.md", "")):
            self.problem("SKILL.md", "incorrect skill name")
        for name, text in self.texts.items():
            if not name.endswith(".md"):
                continue
            for target in LINK.findall(text):
                if target.startswith(("https://", "http://", "mailto:", "#")):
                    continue
                path = unquote(target.split("#", 1)[0].split("?", 1)[0])
                dest = posixpath.normpath(posixpath.join(posixpath.dirname(name), path))
                if self.source_only and dest.startswith(self.prefix + RENDERS):
                    continue
                if dest not in self.members and not any(n.startswith(dest + "/") for n in self.members):
                    self.problem(name, "broken local link" + (f" -> {path}" if safe_name(path) and not PRIVATE.search(path) else ""))
                self.counts["links"] += 1

    def studio(self):
        pins = constants(self.skill_text(STUDIO_CODE), {"WASM_SHA256", "C_SHA256"})
        require(all(HEX.fullmatch(v) for v in pins.values()), "invalid studio checksum")
        binary = self.prefix + STUDIO_WASM
        require(self.digest(binary) == pins["WASM_SHA256"], "WebAssembly checksum mismatch")
        check_wasm(self.read(binary))
        self.counts.update(studio_modules=1, studio_imports=0)
        if STUDIO_30 in self.files:
            legacy = self.prefix + STUDIO_30
            old_pin = constants(self.skill_text(STUDIO_CODE), {"LEGACY_SHA256"})["LEGACY_SHA256"]
            require(self.digest(legacy) == old_pin == STUDIO_30_SHA, "legacy WebAssembly checksum mismatch")
            check_wasm(self.read(legacy))
            self.counts["studio_legacy_modules"] = 1
        jobs = [n for n in self.files if BLUEPRINT.fullmatch(n) or n == "examples/flow/coil.json"]
        require(jobs, "missing 3D blueprint")
        for name in jobs:
            job = parse_json(self.skill_text(name))
            require(isinstance(job, dict) and type(job.get("blueprint")) is int and job["blueprint"] == 1
                    and job.get("unit") in ("relative", "mm") and isinstance(job.get("evidence"), str)
                    and job["evidence"].strip() and isinstance(job.get("parts"), list) and job["parts"],
                    "invalid 3D blueprint")
        self.counts["blueprints"] = len(jobs)
        if self.prefix:
            require(PACKAGE_CORE <= self.members.keys(), "incomplete release tools or C source")
            require((self.normalized.get(STUDIO_SOURCE) or self.digest(STUDIO_SOURCE)) == pins["C_SHA256"],
                    "studio C source checksum mismatch")
            self.counts["studio_sources"] = 1
            require(self.texts["VERSION"].strip() == VERSION and all(
                constants(self.texts[name], {"VERSION"})["VERSION"] == VERSION
                for name in ("install.py", "get_skill.py", "tools/verify_release.py")),
                "inconsistent release version")
            dependencies = self.texts["requirements.txt"].splitlines()
            require([row for row in dependencies if row.startswith("wasmtime")] == ["wasmtime==51.0.0"]
                    and all(any(row.startswith(key + "==") for row in dependencies)
                            for key in ("Pillow", "resvg-py")), "missing or unpinned image or CPU runtime")

    def paired(self):
        """Bind each observed projection to its own PNG without executing any drawing code."""
        record = parse_json(self.skill_text("examples/paired/observations.json"))
        require(type(record.get("observations")) is int and record["observations"] == 1
                and isinstance(record.get("parts"), list) and record["parts"],
                "invalid paired observations")
        seen = set()
        for view, point in (("front", record["reference"]), ("side", record["side"]["reference"])):
            payload = self.read(self.prefix + f"examples/paired/{view}.png")
            digest = sha(payload)
            require(digest == point["source_sha256"] and digest not in seen,
                    "paired view image checksum mismatch")
            size = point["size_px"]
            require(isinstance(size, list) and len(size) == 2 and all(type(i) is int and i > 0 for i in size)
                    and len(payload) >= 33 and payload[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
                    and struct.unpack_from(">II", payload, 16) == tuple(size), "paired view dimensions mismatch")
            seen.add(digest)
        self.counts["paired_views"] = len(seen)

    def manifest(self):
        if RECEIPT in self.files and not self.staged:
            # Independently reproduce install.py's inventory, including Windows newline rules.
            files = {}
            for path in self.files - {RECEIPT}:
                member = self.prefix + path
                files[path] = self.normalized.get(member) or self.digest(member)
            value = sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
            receipt = parse_json(self.skill_text(RECEIPT))
            require(value == receipt["fingerprint"], "installed files differ from receipt")
            self.counts["receipt"] = len(files)
        name = "SHA256SUMS.txt"
        if name not in self.members:
            require(not (self.archive and self.prefix), "release ZIP is missing SHA256SUMS.txt")
            return
        entries = {}
        for line in self.texts[name].splitlines():
            match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
            require(match, "malformed SHA256SUMS.txt")
            digest, path = match.groups()
            require(safe_name(path) and path not in entries, "unsafe or duplicate entry in manifest")
            entries[path] = digest
        for path in sorted((set(self.members) - {name}) ^ set(entries)):
            self.problem(path, "manifest and actual files differ")
        for path in sorted(set(entries) & set(self.members)):
            if entries[path] != self.digest(path):
                self.problem(path, "release checksum mismatch")
            else:
                self.counts["manifest"] += 1

    def references(self):
        evidence, ids, previews = [], set(), set()
        for i, line in enumerate(self.skill_text(LIBRARY).splitlines(), 1):
            try:
                r = parse_json(line)
                require(all(r[k] for k in EVIDENCE), "missing reference field")
                ident = r["id"]
                require(re.fullmatch(r"[A-Z0-9]+-\d+", ident) and ident not in ids,
                        "invalid or duplicate reference ID")
                ids.add(ident)
                require(r["preview"] in (f"原图/{ident}.png", f"原图/{ident}.jpg")
                        and r["guide"].startswith("图形分类/") and safe_name(r["guide"]),
                        "unexpected local reference path")
                preview = "references/" + r["preview"]
                previews.add(preview)
                require(preview in self.files and self.digest(self.prefix + preview) == r["sha256"],
                        "missing image or SHA-256 mismatch")
                guide = self.skill_text("references/" + r["guide"])
                require(ident in guide and r["preview"] in guide, "missing case in classification guide")
                require(LICENCES.get(r["licence"]) == r["license_label"]
                        and isinstance(r["authors"], list) and all(isinstance(s, str) and s.strip() for s in r["authors"]),
                        "invalid licence or attribution")
                for key in ("url", "figure_url", "img"):
                    url = urlsplit(r[key])
                    require(url.scheme == "https" and url.hostname, "invalid reference URL")
                evidence.append([r[k] for k in EVIDENCE])
                self.licences[r["license_label"]] += 1
                self.counts["images"] += 1
            except (KeyError, TypeError, ValueError, AttributeError) as exc:
                detail = str(exc) if type(exc) is ValueError and len(str(exc)) < 80 else "invalid record or missing file"
                self.problem(f"{LIBRARY}:{i}", detail)
        if previews != {n for n in self.files if n.startswith("references/原图/")}:
            self.problem(LIBRARY, "unindexed or missing image files")
        raw = json.dumps(sorted(evidence), ensure_ascii=False, separators=(",", ":")).encode()
        require(len(evidence) == 191 and sha(raw) == EVIDENCE_SHA,
                "expected 191 reviewed image, attribution and licence records")


    def literature(self):
        """Check the full collection without running the downloaded skill."""
        files = {}
        for rel in self.files:
            if rel.startswith(COLLECTION):
                name = self.prefix + rel
                files[rel] = self.normalized.get(name) or self.digest(name)
        signature = sha(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())
        require(signature == COLLECTION_SHA, "literature file list or checksum mismatch")

        def doc(name):
            return parse_json(self.skill_text(COLLECTION + name))

        def entries(name):
            # Read one shard at a time. Large JSONL files are not cached by inspect().
            data = self.read(self.prefix + COLLECTION + name)
            for record in data.splitlines():
                yield parse_json(record.decode("utf-8"))

        catalog = doc("目录.json")
        summary = catalog["summary"]
        fields = {f["id"]: f for f in catalog["fields"]}
        subfields = {s["id"]: s for f in fields.values() for s in f["subfields"]}
        topics = doc("主题.json")
        require(catalog["schema"] == 1 and len(fields) == len(catalog["fields"]) == 26
                and len(subfields) == 252 and sorted(fields) == [str(i) for i in range(11, 37)],
                "unexpected subject taxonomy")
        require(all(s["id"][:2] == k and s["zh"] and s["en"]
                    for k, f in fields.items() for s in f["subfields"]), "wrong subfield parent")
        linked, previews, images = {}, set(), set()
        for line in self.skill_text(LIBRARY).splitlines():
            old = parse_json(line)
            linked[old["id"]] = old["doi"]
            images.add(old["sha256"])
        self.counts["legacy_images"] = self.counts["images"]
        count = Counter()
        sub_sources = {k: set() for k in subfields}
        field_sources, derived_subs = Counter(), Counter()
        for r in entries("主图索引.jsonl"):
            ident = r["id"]
            require(all(r[k] for k in EVIDENCE + ["source_xml_sha256", "observation", "takeaway",
                                                 "caution", "title", "journal", "fig", "subfields"]),
                    "missing figure evidence")
            require(re.fullmatch(r"L[123]\d-\d{2,3}", ident) and ident not in linked
                    and ident[1:3] in fields and r["sha256"] not in images, "duplicate or invalid figure")
            require(all(x in subfields for x in r["subfields"]) and r["field_ids"] ==
                    list(dict.fromkeys(x[:2] for x in r["subfields"])) and ident[1:3] == r["field_ids"][0],
                    "inconsistent figure field labels")
            require(r["preview"] in [f"学科文献/原图/{ident}.{ext}" for ext in ("jpg", "png")] and
                    r["guide"] == f"学科文献/学科/{ident[1:3]}.md", "unexpected gallery path")
            name = "references/" + r["preview"]
            guide = self.skill_text("references/" + r["guide"])
            require(name in files and files[name] == r["sha256"] and ident in guide and
                    f"../原图/{ident}." in guide and r["doi"] in guide, "missing image or guide evidence")
            require(r["license_label"] == LICENCES.get(r["licence"]) == "CC BY 4.0"
                    and isinstance(r["authors"], list) and all(isinstance(x, str) and x for x in r["authors"])
                    and HEX.fullmatch(r["source_xml_sha256"]), "gallery licence or attribution mismatch")
            for key in ("url", "img", "figure_url"):
                url = urlsplit(r[key])
                require(url.scheme == "https" and url.hostname in
                        {"journals.plos.org", "pmc.ncbi.nlm.nih.gov", "pmc-oa-opendata.s3.amazonaws.com"},
                        "unrecognized gallery source")
            linked[ident] = r["doi"]
            images.add(r["sha256"])
            previews.add(name)
            count.update(r["subfields"])
            for sub in r["subfields"]:
                sub_sources[sub].add(r["doi"])
            self.licences[r["license_label"]] += 1
        require(previews == {k for k in files if k.startswith(COLLECTION + "原图/")},
                "unindexed gallery image")
        self.counts["new_images"] = len(previews)
        self.counts["images"] += len(previews)
        seen, found, topic_ids = set(), set(), set()
        primary, per_field, per_sub, sources = Counter(), Counter(), Counter(), Counter()
        shards = {k: set() for k in fields}
        oa_count = 0
        for field in fields:
            for row in entries(f"文献/{field}.jsonl"):
                doi, origin = row["doi"], row["source"]
                require(doi == doi.lower() and re.fullmatch(r"10\.\d{4,9}/\S+", doi)
                        and doi not in seen and origin in {"figure", "openalex", "crossref"},
                        "invalid or duplicate paper DOI")
                require(type(row["year"]) is int and 2000 <= row["year"] <= 2026 and row["journal"]
                        and row["title"] and isinstance(row["authors"], list) and row["authors"]
                        and all(isinstance(n, str) and n.strip() for n in row["authors"]),
                        "incomplete citation")
                fs, ss = row["field_ids"], row["subfields"]
                require(fs[0] == field and len(fs) == len(set(fs)) and len(ss) == len(set(ss))
                        and all(k in fields for k in fs) and all(k in subfields and k[:2] in fs for k in ss),
                        "inconsistent subject or shard")
                if origin == "figure":
                    require(row["cases"] and row["oa"] is True, "missing figure link")
                    field_sources.update(fs)
                    derived_subs.update(ss)
                    require(all(doi in sub_sources[k] for k in ss), "unrelated subject on a figure paper")
                    for case in row["cases"]:
                        require(case not in found and linked[case] == doi, "figure DOI mismatch")
                        found.add(case)
                else:
                    require(len(fs) == len(ss) == 1 and row["issn"] and not row.get("cases"),
                            "unsupported bibliographic origin")
                    if origin == "openalex":
                        topic_ids.add(row["topic"])
                        require(topics[row["topic"]][1] == ss[0] and type(row["oa"]) is bool
                                and re.fullmatch(r"W\d+", row["work"]), "invalid OpenAlex link")
                    else:
                        require(row["query"] and row["oa"] is None, "invalid Crossref title query")
                seen.add(doi)
                oa_count += int(row["oa"] is True)
                primary[field] += 1
                sources[origin] += 1
                per_field.update(fs)
                per_sub.update(ss)
                for fid in fs:
                    shards[fid].add(field)
        require(found == set(linked) and topic_ids == set(topics), "unlinked cases or topics")
        require(all(f["papers"] == per_field[k] and f["primary_papers"] == primary[k]
                    and f["figure_papers"] == field_sources[k]
                    and f["shards"] == sorted(shards[k]) for k, f in fields.items()),
                "incorrect subject counts or shard routing")
        require(all(0 < s["papers"] == per_sub[k] and s["figures"] == count[k]
                    and s["figure_papers"] == derived_subs[k] == len(sub_sources[k]) >= 2
                    for k, s in subfields.items()), "incorrect subfield coverage")
        require(summary["min_figure_papers_per_subfield"] == min(derived_subs.values())
                and summary["min_papers_per_subfield"] == min(per_sub.values()), "incorrect coverage floor")
        require(summary["papers"] == len(seen) and summary["source_counts"] == dict(sources)
                and summary["figures"] == len(linked) and summary["new_figures"] == len(previews)
                and summary["figure_papers"] == sources["figure"] and summary["topics"] == len(topic_ids)
                and summary["fields"] == len(fields) and summary["subfields"] == len(subfields)
                and summary["oa_known"] == oa_count and summary["illustrated_subfields"] == len(count),
                "collection totals do not match")
        self.counts.update(papers=len(seen), figure_papers=sources["figure"], fields=len(fields),
                           subfields=len(subfields), illustrated_subfields=len(count), topics=len(topics),
                           min_figure_papers_per_subfield=min(derived_subs.values()))

    def render(self, stem, device, view):
        item = parse_json(self.skill_text(stem + ".json"))
        devices = [item[k] for k in ("device", "device_id") if k in item]
        require(devices and all(key == device for key in devices) and item["view"] == view,
                "wrong render device or view")
        w, h = item["width"], item["height"]
        require(type(w) is int and type(h) is int, "invalid width or height")
        limits = item.get("bounds_px", [0, 0, w, h])
        require(isinstance(limits, list) and len(limits) == 4 and all(type(n) is int for n in limits)
                and 0 <= limits[0] < limits[2] <= w and 0 <= limits[1] < limits[3] <= h,
                "invalid render bounds")
        l, t, r, b = limits
        parts, ids, visible = item["parts"], set(), 0
        require(isinstance(parts, list) and parts, "missing parts")
        for part in parts:
            ident = part["id"]
            require(isinstance(ident, str) and ident.strip() and ident not in ids,
                    "invalid or duplicate part id")
            ids.add(ident)
            require(all(isinstance(part[k], str) and part[k].strip() for k in ("label", "visibility")),
                    "missing part label or visibility")
            point = part.get("anchor_px")
            if part["visibility"] == "visible":
                visible += 1
                require(point is not None, "visible part without anchor")
            if point is not None:
                sides = part.get("side_anchors_px", {})
                require(isinstance(sides, dict) and set(sides) <= {"left", "right"},
                        "invalid side anchor keys")
                for coords in sides.values():
                    require(isinstance(coords, list) and len(coords) == 2
                            and all(type(v) in (int, float) and math.isfinite(v) for v in coords)
                            and l <= coords[0] < r and t <= coords[1] < b, "invalid side anchor")
                require(isinstance(point, list) and len(point) == 2
                        and all(type(v) in (int, float) and math.isfinite(v) for v in point),
                        "invalid pixel anchor")
                if part["visibility"] == "visible":
                    require(l <= point[0] < r and t <= point[1] < b
                            and part.get("in_frame", True) is True, "visible anchor outside frame")
        require(visible, "render has no visible anchor")
        png = self.prefix + stem + ".png"
        data = self.read(png)
        self.digests[png] = sha(data)
        hashes = [item[k] for k in ("sha256", "png_sha256") if k in item]
        require(hashes and all(h == self.digests[png] for h in hashes), "render SHA-256 mismatch")
        check_png(data, w, h)
        self.counts["renders"] += 1

    def renders(self):
        ids, priority = catalog(self.skill_text("scripts/device_catalog.py"))
        self.counts["devices"] = len(ids)
        self.counts["priority"] = len(priority)
        if self.edition == "draw":
            self.counts["papers"] = 0
            return
        expected = set()
        missing = []
        for device in ids:
            for view in BASE_VIEWS + (EXTRA_VIEWS if device in priority else ()):
                stem = f"{RENDERS}{device}/{view}"
                pair = {stem + ".json", stem + ".png"}
                expected.update(pair)
                if self.source_only and not pair & self.files:
                    continue
                if not pair <= self.files:
                    missing.append(stem)
                    continue
                try:
                    self.render(stem, device, view)
                except (ValueError, TypeError, KeyError, AttributeError, OverflowError, zlib.error) as exc:
                    detail = str(exc) if type(exc) is ValueError else "bad metadata or PNG"
                    self.problem(stem, detail)
        if missing:
            self.problem(RENDERS, f"missing {len(missing)} PNG/JSON pairs, first {missing[0]}")
        for name in sorted(n for n in self.files if n.startswith(RENDERS) and n not in expected):
            self.problem(name, "unexpected render device, view or file")
        if not self.source_only and self.counts["renders"] != 216:
            self.problem(RENDERS, "expected 216 verified render pairs")

    def run(self, root):
        try:
            self.index(root)
            self.inspect()
            library = (self.references, self.literature) if self.edition == "full" else ()
            for action in (self.studio, self.paired, *library, self.renders, self.manifest):
                try:
                    action()
                except (ValueError, KeyError, TypeError, SyntaxError, AttributeError, IndexError) as exc:
                    detail = str(exc) if type(exc) is ValueError else "invalid structure or missing file"
                    self.problem(action.__name__, detail)
        except (OSError, ValueError, RuntimeError, OverflowError, zipfile.BadZipFile, zlib.error,
                TypeError, KeyError, AttributeError, EOFError) as exc:
            self.problem("package", str(exc) if type(exc) is ValueError else type(exc).__name__)
        finally:
            if self.archive:
                self.archive.close()
        return {
            "ok": not self.errors, "mode": "source-only" if self.source_only else "release", "edition": self.edition,
            "counts": dict(self.counts), "licences": dict(self.licences), "errors": self.errors,
        }


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("root", type=Path, help="installed skill, repository, release directory or ZIP")
    cli.add_argument("--source-only", action="store_true",
                     help="allow absent generated assets in source, still check any included render pairs")
    cli.add_argument("--edition", choices=("draw", "full"), help="require this package edition")
    cli.add_argument("--json", action="store_true", help="machine-readable result on stdout")
    args = cli.parse_args(argv)
    result = Audit(args.source_only, edition=args.edition).run(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(("PASS" if result["ok"] else "FAIL"), result["mode"], result["edition"],
              *[f"{k}={v}" for k, v in result["counts"].items()])
        for err in result["errors"][:30]:
            print("-", err)
        if len(result["errors"]) > 30:
            print("Use --json for all errors.")
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
