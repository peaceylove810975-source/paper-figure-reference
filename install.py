#!/usr/bin/env python3
"""Install a local paper-figure-reference checkout or extracted release. Python 3.9+."""
from __future__ import annotations

import argparse
import ast
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
import zipfile

if __name__ == "__main__":
    # Leave the extracted, manifest-verified release unchanged even without -B.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import editions
    from get_skill import destination, install_state, VERSION as BOOTSTRAP_VERSION
except ImportError as exc:
    if __name__ != "__main__":
        raise
    raise SystemExit("安装文件不完整，请解压同一版本的整个 ZIP，保留 editions.py 和 get_skill.py。") from exc

NAME = "paper-figure-reference"
VERSION = "3.1.0"
COLLECTION = "references/学科文献/"
COLLECTION_SHA = "8b26b464c5003a69dc6777e6158b0443352a34cc44a2f997f44607ed394b5433"
FIGURE_COUNT = 191
RENDER_COUNT = 216
ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "skills" / NAME
RECEIPT = ".paper-figure-install.json"
PNG = b"\x89PNG\r\n\x1a\n"
# Exact historical trees from git archive, allowing only CRLF/LF differences.
LEGACY = {
    "f8523d41b98575ae17512ce7d4794693a3b8883db81f962bbfcbc18007f90a61": "2.0.0-c9df304",
    "43d6f81a8a3ef8ba630debf2205a4cb3d78b1fc84c1e93fdc9d73bafcdfeb5f3": "69c44b6",
    "7399eb3bb8ee7f3079f8d3ad46987992da84281c0c82c652d818a71a1cc5f660": "fc1a283",
    "6e8d8a1ee3140634937a55fda05e56548a725fce980e08e54fcb27ce8d57737d": "600cc5a",
}


# Verified releases that already support doctor/demo, including unmanaged copies.
PREVIOUS = {
    # Inventory normalizes 22 CRLF Markdown files in the original release.
    "4e2662f2c130e990a07b32919f18dbb0036687d4b9c07fdc8ad1f3e080b35b24": "3.0.0",
    "e90cb8d1713c3d1416d176204219f9463dbc7209af69dcae4c7ac9c19f6e4464": "3.0.0",
    "ca4f7a77f59c1f10fa23f73cc217584d3f0410b09d3858ee7daab2df2b2957b2": "2.3.0",
    "df4dad3c7075c5bad17552c90bd8bbf09f00452934ceab72db7fa58d0f91ea97": "2.3.0",
    "bc765f20484324daa6174fa6b6415651ca83d5f2b137dc63b80e3712ab9e6819": "2.2.0",
    "3ecec961fd43f6c1a6a7c997d654ccf018ff74a50fa3b4cf90fbff1cf2c362cf": "2.2.0",
    "c0b2fc9206bc2bfffb4ac9d5cb26da8f169a63b5610c393a8800fb9f0aca083e": "2.1.0",
    "8ef2d911237e21af21c6f54d4ade8774ffdb28001cfba41494b9c1db0cff1a5a": "2.1.0",
}

STUDIO_WASM = "assets/cpu/studio.wasm"
STUDIO_30 = "assets/cpu/studio-3.0.wasm"
STUDIO_30_SHA = "1d75b19745c476f4fe88873c8e5d5d93b89fc15b017341a1251350441bcff8ba"
CPU_VERSIONS = (VERSION, "3.0.0")
LIBRARY_VERSIONS = CPU_VERSIONS + ("2.3.0",)
STUDIO_EXAMPLE = "examples/blueprints/optical.json"
STUDIO_FILES = {
    STUDIO_WASM, STUDIO_EXAMPLE, "examples/blueprints/cutaway.json", "scripts/studio.py", "scripts/studio_cpu.py",
    "scripts/studio_geometry.py", "scripts/studio_layout.py", "scripts/studio_glb.py", "scripts/studio_blender.py",
    "scripts/blueprint_measure.py",
}
STUDIO_31 = {
    "scripts/glyph_match.py", "scripts/leader_measure.py", "scripts/studio_audit.py",
    "scripts/studio_catalog.py", "scripts/studio_fit.py", "scripts/studio_resume.py",
    "scripts/studio_numbered.py",
    "examples/paired/front.png", "examples/paired/side.png", "examples/paired/observations.json",
    "examples/flow/coil.json",
}
PACKAGES = ("Pillow", "resvg-py", "wasmtime")
DRAW_REQUIRED = {
    "SKILL.md", "agents/openai.yaml", "scripts/figure.py", "scripts/figure_auto.py",
    "scripts/figure_edit.py", "scripts/figure_overlay.py", "scripts/find_figures.py",
    "examples/annotate-job.json", "examples/annotate-source.png", "assets/gallery/annotate.png",
    "examples/compose-cell.json", "assets/fonts/LICENSE", "assets/fonts/NotoSansCJKsc-Regular.otf",
    "references/三维重建.md", "references/建模与验收.md", "references/same-canvas-edit.md", editions.MARKER,
}


def cache_dir():
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Caches"
    else:
        base = Path(os.getenv("XDG_CACHE_HOME") or Path.home() / ".cache")
    return base / NAME


def exists(path):
    return os.path.lexists(path)


def is_link(path):
    return path.is_symlink() or (os.name == "nt" and exists(path) and
                                 bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT))


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_json(path, obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, encoding="utf-8",
                                     delete=False, prefix=".writing-") as f:
        json.dump(obj, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")
    try:
        os.replace(f.name, path)
    finally:
        Path(f.name).unlink(missing_ok=True)


def inventory(folder, *, project_draw=False):
    """Use the same inventory for copy, local change detection and release comparison."""
    if is_link(folder) or not folder.is_dir():
        raise ValueError(f"需要普通目录，拒绝替换文件或链接：{folder}")
    files = {}
    todo = [folder]
    while todo:
        with os.scandir(todo.pop()) as entries:
            for item in entries:
                if item.is_symlink() or (os.name == "nt" and
                        item.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                    raise ValueError(f"技能中不允许链接或目录联接：{item.path}")
                if item.is_dir(follow_symlinks=False):
                    if project_draw and not editions.keep_skill(Path(item.path).relative_to(folder).as_posix()):
                        # Keep the annotation baseline inside assets/gallery.
                        if Path(item.path).relative_to(folder).as_posix() != "assets/gallery":
                            continue
                    todo.append(item.path)
                    continue
                if not item.is_file(follow_symlinks=False):
                    raise ValueError(f"技能中存在非常规文件：{item.path}")
                p = Path(item.path)
                name = p.relative_to(folder).as_posix()
                if name == RECEIPT or p.suffix in (".pyc", ".pyo"):
                    continue
                if project_draw and not editions.keep_skill(name):
                    continue
                if name.endswith((".md", ".json", ".jsonl", ".svg", ".py", ".yaml", ".yml", ".txt")):
                    data = p.read_bytes()
                    if project_draw and name.endswith(".md"):
                        data = editions.draw_text(editions.PREFIX + name, data)
                    files[name] = digest(data.replace(b"\r\n", b"\n"))
                else:
                    h = hashlib.sha256()
                    with p.open("rb") as stream:
                        for chunk in iter(lambda: stream.read(256 * 1024), b""):
                            h.update(chunk)
                    files[name] = h.hexdigest()
    if project_draw:
        files[editions.MARKER] = digest(editions.marker(VERSION))
    return files


def fingerprint(files):
    return digest(json.dumps(files, sort_keys=True, separators=(",", ":")).encode())


def check_skill_name(folder):
    if not re.search(rf"(?m)^name:\s*{NAME}\s*$", (folder / "SKILL.md").read_text(encoding="utf-8-sig")):
        raise ValueError(f"SKILL.md 名称不符：{folder}")


def check_draw(folder, files):
    missing = DRAW_REQUIRED - files.keys()
    if missing:
        raise ValueError(f"轻量绘图组件不完整，缺少 {sorted(missing)[0]}")
    check_skill_name(folder)
    if (files[editions.MARKER] != digest(editions.marker(VERSION))
            or not all(editions.keep_skill(path) for path in files)):
        raise ValueError("轻量包版本或资源范围不符，请重新获取 draw 发布包")
    if files["assets/fonts/NotoSansCJKsc-Regular.otf"] != (
            "2c76254f6fc379fddfce0a7e84fb5385bb135d3e399294f6eeb6680d0365b74b"):
        raise ValueError("轻量包中文字体校验失败")


def check_library(folder, files):
    if not {"SKILL.md", "scripts/find_figures.py", "references/案例索引.jsonl"} <= files.keys():
        raise ValueError(f"目录不是完整的 {NAME} 技能：{folder}")
    check_skill_name(folder)
    rows = (folder / "references/案例索引.jsonl").read_text(encoding="utf-8-sig").splitlines()
    records = [json.loads(row) for row in rows if row.strip()]
    if any(n != FIGURE_COUNT for n in (len(records), len({r["id"] for r in records}),
                                        len({r["preview"] for r in records}))):
        raise ValueError("原有案例库不完整，应包含 191 幅不同的论文原图")
    for row in records:
        if ("references/" + row["guide"] not in files or
                files.get("references/" + row["preview"]) != row["sha256"]):
            raise ValueError(f"分类页缺失或原图校验失败：{row['id']}")


def check_literature(folder, files):
    items = {path: key for path, key in files.items() if path.startswith(COLLECTION)}
    if "scripts/literature.py" not in files or fingerprint(items) != COLLECTION_SHA:
        raise ValueError(f"跨学科文献库缺少文件或校验失败，请重新获取完整发布包：{folder}")


def check_studio(folder, files, version=VERSION):
    required = STUDIO_FILES | STUDIO_31 if version == VERSION else STUDIO_FILES
    missing = required - files.keys()
    if missing:
        raise ValueError(f"三维绘图组件不完整，缺少 {sorted(missing)[0]}")
    if version == VERSION and files.get(STUDIO_30) != STUDIO_30_SHA:
        raise ValueError("3.0 回放内核 SHA-256 校验失败")
    for path in files:
        if path != STUDIO_WASM and not (version == VERSION and path == STUDIO_30) and (path.startswith("assets/cpu/") or
                path.lower().endswith((".wasm", ".exe", ".dll", ".pyd", ".so", ".dylib", ".whl"))):
            raise ValueError(f"不允许额外的二进制组件：{path}")
    code = (folder / "scripts/studio_cpu.py").read_text(encoding="utf-8-sig")
    pins = re.findall(r'(?m)^WASM_SHA256\s*=\s*"([0-9a-f]{64})"\s*$', code)
    if pins != [files[STUDIO_WASM]]:
        raise ValueError("三维绘图模块 SHA-256 校验失败")
    if version == VERSION and re.findall(r'(?m)^LEGACY_SHA256\s*=\s*"([0-9a-f]{64})"\s*$', code) != [STUDIO_30_SHA]:
        raise ValueError("3.0 回放内核版本声明异常")


def current_version(folder, files, incoming=None):
    key = fingerprint(files)
    marker = folder / RECEIPT
    if marker.is_file():
        meta = read_json(marker)
        if (isinstance(meta, dict) and meta.get("name") == NAME and
                meta.get("fingerprint") == key and isinstance(meta.get("version"), str)):
            if meta["version"] not in {VERSION, *PREVIOUS.values(), *LEGACY.values()}:
                raise ValueError("已安装的版本不受此安装器支持，可能更新或过旧。请保留原目录并核对安装器版本")
            return meta["version"]
        raise ValueError(f"检测到本地修改，已保护原目录。请另行保存并核对：{folder}")
    if key in PREVIOUS:
        return PREVIOUS[key]
    if key in LEGACY:
        return LEGACY[key]
    if key == incoming:
        return VERSION
    raise ValueError(f"现有目录无可核验的安装记录或含用户文件，拒绝覆盖：{folder}")


def add_renders(archive, stage):
    """Only unpack two bounded data formats, never scripts, links or arbitrary paths."""
    with zipfile.ZipFile(archive) as bundle:
        total = 0
        seen = set()
        for member in bundle.infolist():
            path = member.filename
            if stat.S_ISLNK(member.external_attr >> 16):
                raise ValueError("素材 ZIP 不能包含链接")
            if member.is_dir() and re.fullmatch(r"assets/(?:renders/(?:[\w-]+/)?)?", path):
                continue
            if not re.fullmatch(r"assets/renders/[\w-]+/[\w-]+\.(?:png|json)", path):
                raise ValueError(f"素材 ZIP 含不支持的路径：{path}")
            total += member.file_size
            if member.flag_bits & 1 or len(seen) >= 2 * RENDER_COUNT:
                raise ValueError("素材 ZIP 不应加密或含额外文件")
            if path.casefold() in seen or member.file_size > 64 * 1024**2 or total > 2 * 1024**3:
                raise ValueError(f"素材 ZIP 含重复或过大的文件：{path}")
            seen.add(path.casefold())
            output = stage / path
            output.parent.mkdir(parents=True, exist_ok=True)
            with bundle.open(member) as src, output.open("xb") as out:
                shutil.copyfileobj(src, out)


def expected_renders(folder):
    """Read catalogue constants without importing or running any package code."""
    source = (folder / "scripts/device_catalog.py").read_text(encoding="utf-8-sig")
    values = {}
    for node in ast.parse(source).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", None)
            if name in ("GROUPS", "PRIORITY"):
                values[name] = ast.literal_eval(node.value)
    devices = {s.split(":")[0] for _, row in values["GROUPS"] for s in row.split()}
    base = ("standard", "isometric", "side")
    extra = ("section", "transparent", "exploded")
    return {(key, view) for key in devices
            for view in (base + extra if key in values["PRIORITY"] else base)}


def check_renders(folder, files):
    prefix = "assets/renders/"
    actual = {p for p in files if p.startswith(prefix)}
    if not actual:
        return 0
    pairs = expected_renders(folder)
    expected = {f"{prefix}{key}/{view}.{ext}" for key, view in pairs for ext in ("png", "json")}
    if len(pairs) != RENDER_COUNT or actual != expected:
        raise ValueError("预渲染资源应与设备目录的 216 组 PNG 与 JSON 一一对应")
    for key, view in pairs:
        stem = f"{prefix}{key}/{view}"
        path = stem + ".png"
        with (folder / path).open("rb") as f:
            head = f.read(26)
        meta = read_json(folder / (stem + ".json"))
        if not isinstance(meta, dict) or len(head) != 26 or head[:8] != PNG or head[12:16] != b"IHDR":
            raise ValueError(f"预渲染文件头或元数据无效：{stem}")
        width, height = int.from_bytes(head[16:20], "big"), int.from_bytes(head[20:24], "big")
        ids = [meta[k] for k in ("device", "device_id") if k in meta]
        hashes = [meta[k] for k in ("sha256", "png_sha256") if k in meta]
        if not ids or any(device != key for device in ids) or meta.get("view") != view:
            raise ValueError(f"预渲染设备或视图不符：{stem}")
        if not hashes or any(h != files[path] for h in hashes):
            raise ValueError(f"预渲染 PNG 摘要不符：{stem}")
        if not 0 < width * height <= 48_000_000 or (width, height) != (meta.get("width"), meta.get("height")):
            raise ValueError(f"预渲染 PNG 尺寸不符：{stem}")
        if not isinstance(meta.get("parts"), list) or not meta["parts"]:
            raise ValueError(f"预渲染文件缺少部件：{stem}")
    return len(pairs)


def prepare(stage, files, archive, *, project_draw=False):
    stage.mkdir()
    for parent in {(stage / name).parent for name in files}:
        parent.mkdir(parents=True, exist_ok=True)

    def copy_file(name):
        # Do not carry read-only flags or other checkout metadata into a user install.
        if project_draw and name == editions.MARKER:
            (stage / name).write_bytes(editions.marker(VERSION))
        elif project_draw and name.endswith(".md"):
            (stage / name).write_bytes(editions.draw_text(editions.PREFIX + name, (SOURCE / name).read_bytes()))
        else:
            shutil.copyfile(SOURCE / name, stage / name)

    with ThreadPoolExecutor(max_workers=2) as pool:
        list(pool.map(copy_file, files))
    if archive:
        if check_renders(stage, files):
            raise ValueError("安装包已带预渲染资源，请省略 --renders-zip")
        add_renders(archive, stage)
    copied = inventory(stage)
    if any(copied.get(k) != v for k, v in files.items()):
        raise ValueError("复制到暂存目录时文件发生变化，请重试")
    count = check_renders(stage, copied)
    if archive and not count:
        raise ValueError("素材 ZIP 为空")
    key = fingerprint(copied)
    save_json(stage / RECEIPT, {"name": NAME, "version": VERSION, "fingerprint": key})
    return key, count


def execute(cmd, timeout, *, cwd, env=None, expected=0):
    proc = subprocess.run([str(x) for x in cmd], cwd=cwd, env=env, timeout=timeout,
                          text=True, encoding="utf-8", errors="replace",
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if proc.returncode != expected:
        detail = (proc.stderr.strip() or proc.stdout.strip())[-1500:]
        raise ValueError(f"命令退出 {proc.returncode}：{detail}")
    return proc.stdout


PROBE = r"""
import json, sys
from importlib import metadata
if sys.path[0:1] == [""]:
    sys.path.pop(0)
ready = []
try:
    from PIL import Image
    if Image.new("RGB", (1, 1), (1, 2, 3)).getpixel((0, 0)) == (1, 2, 3):
        ready.append("Pillow")
except Exception:
    pass
try:
    from resvg_py import svg_to_bytes
    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="2" height="2"><rect width="1" height="1"/></svg>'
    if bytes(svg_to_bytes(svg_string=svg, skip_system_fonts=True)).startswith(b"\x89PNG\r\n\x1a\n"):
        ready.append("resvg-py")
except Exception:
    pass
try:
    sys.path.insert(0,sys.argv[2])
    from studio_cpu import load_wasmtime
    wasmtime = load_wasmtime()
    if metadata.version("wasmtime") == sys.argv[1]:
        config = wasmtime.Config()
        config.parallel_compilation = False
        with wasmtime.Engine(config) as engine:
            with wasmtime.Module(engine, b"\0asm\x01\0\0\0"):
                ready.append("wasmtime")
except Exception:
    pass
print(json.dumps(ready))
"""


def requirements():
    groups = {key: [] for key in PACKAGES}
    for row in (ROOT / "requirements.txt").read_text(encoding="utf-8-sig").splitlines():
        row = row.strip()
        if not row or row.startswith("#"):
            continue
        name = row.partition("==")[0]
        if name not in groups or not re.fullmatch(
                r'[\w-]+==\d+\.\d+\.\d+(?:\s*;\s*python_version\s*(?:>=|==)\s*"3\.\d+")?', row):
            raise ValueError("可选依赖清单无效")
        groups[name].append(row)
    if not all(groups.values()) or len(groups["wasmtime"]) != 1:
        raise ValueError("可选依赖清单不完整")
    return groups


def capabilities(python, cache, wasm_version):
    if not python.is_file():
        return frozenset()
    try:
        answer = execute([python, "-B", "-X", "utf8", "-c", PROBE, wasm_version, str(SOURCE / "scripts")], 45, cwd=cache)
        return frozenset(json.loads(answer)).intersection(PACKAGES)
    except (TypeError, ValueError, OSError, subprocess.TimeoutExpired):
        return frozenset()


def runtime(args, cache, version=VERSION):
    current = Path(sys.executable).absolute()  # resolving symlinks can bypass an active venv
    tag = f"py{sys.version_info.major}{sys.version_info.minor}-"
    venv = cache / "venvs" / (tag + VERSION)
    exe = "Scripts/python.exe" if os.name == "nt" else "bin/python"
    python = venv / exe
    if is_link(venv.parent) or is_link(venv):
        raise ValueError(f"拒绝使用链接作为专用环境目录：{venv}")
    if exists(venv) and not (venv / "pyvenv.cfg").is_file():
        raise ValueError(f"缓存环境异常，拒绝执行或写入：{venv}")
    pins = requirements()
    wasm_version = pins["wasmtime"][0].split("==")[1]
    wanted = PACKAGES if version in CPU_VERSIONS else PACKAGES[:2]
    options = {}

    def probe(path):
        options[path] = capabilities(path, cache, wasm_version)
        return set(wanted) <= options[path]

    def best():
        # Keep annotation and PNG export usable even when the 3D wheel is absent.
        return max(options, key=lambda p: (tuple(k in options[p] for k in wanted), p == current))

    # A rollback should prefer its own working environment. Never modify an older venv.
    if version in PREVIOUS.values():
        previous = venv.parent / (tag + version)
        if not is_link(previous) and (previous / "pyvenv.cfg").is_file() and probe(previous / exe):
            return best()
    if probe(python) or probe(current):
        return best()
    # An offline upgrade may only have the previous two-wheel venv. Never modify it.
    for old in sorted(set(PREVIOUS.values()), reverse=True):
        previous = venv.parent / (tag + old)
        if (previous / exe not in options and not is_link(previous)
                and (previous / "pyvenv.cfg").is_file() and probe(previous / exe)):
            return best()
    if not (args.wheel_dir or args.online):
        return best()
    wheels = args.wheel_dir.expanduser().resolve() if args.wheel_dir else None
    if wheels and not wheels.is_dir():
        raise ValueError(f"离线 wheel 目录不存在：{wheels}")
    try:
        print(f"正在准备独立 Python 环境 {venv}", flush=True)
        if not python.is_file():
            execute([current, "-I", "-m", "venv", venv], 420, cwd=cache)
        elif not (venv / ("Scripts/pip.exe" if os.name == "nt" else "bin/pip")).is_file():
            # A cancelled venv bootstrap can leave an interpreter with no pip.
            execute([python, "-I", "-m", "ensurepip", "--upgrade", "--default-pip"], 420, cwd=cache)
        # Suppress user/system pip sources and optional pip version checks in offline mode.
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PIP_")}
        env["PIP_CONFIG_FILE"] = os.devnull
        cmd = [python, "-I", "-m", "pip", "--require-virtualenv", "--no-cache-dir",
               "--disable-pip-version-check", "--no-input",
               "install", "--only-binary=:all:", "--no-deps", "--no-compile", "--retries", "3", "--timeout", "30"]
        if not args.online:
            cmd += ["--no-index"]
        if wheels:
            cmd += ["--find-links", wheels]
        for name in wanted:
            if name in options[python]:
                continue
            if name == "wasmtime" and not args.online and not any(
                    p.name.lower().startswith("wasmtime-") for p in wheels.glob("*.whl")):
                print("当前离线目录没有 wasmtime wheel，继续核验原图标注与组合图。")
                continue
            # A missing CPU runtime must not cancel a compatible image-only install.
            try:
                print(f"正在独立环境安装 {name}（{'允许联网' if args.online else '仅本地 wheel'}）。", flush=True)
                execute(cmd + pins[name], 300, cwd=cache, env=env)
            except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
                print(f"可选依赖 {name} 未安装成功。{exc}", file=sys.stderr)
        probe(python)
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        print(f"可选环境未就绪，继续检测现有 Python。{exc}", file=sys.stderr)
    return best()


def share_check(doctor, proofs, route, edit, version=VERSION):
    """Only public demo measurements. Never copy paths, runtime notes or client input."""
    def package_version(value):
        return value if isinstance(value, str) and re.fullmatch(r"\d{1,3}(?:\.\d{1,3}){1,3}", value) else None

    def numbers(data, keys):
        return {key: data[key] for key in keys if type(data.get(key)) is int and data[key] >= 0}

    out = {"skill": NAME, "version": package_version(version), "scope": "public_examples_only",
           "platform": sys.platform, "python": package_version(doctor.get("python")),
           "packages": {key: package_version(doctor.get("packages", {}).get(key))
                        for key in PACKAGES},
           "cell_source": route if route in ("prerender", "vector_fallback") else "unknown",
           "bundled_cjk": doctor.get("bundled_cjk") is True,
           "client_skill_activation": "unverified", "samples": {}}
    out.update(numbers(doctor, ("render_asset_pairs",)))
    for key in ("cell", "annotate"):
        proof = proofs.get(key, {})
        status = proof.get("status")
        row = numbers(proof, ("changed_pixels", "compared_pixels", "max_channel_delta"))
        row["status"] = status if status in ("identical", "different") else "not_compared"
        out["samples"][key] = row
    out["samples"]["annotate"].update(numbers(edit, ("protected_pixels", "outside_changed_pixels", "texts")))
    return out


def mesh_triangles(path, *, blueprint_sha256=None):
    """Check the generated GLB's actual vertices and embedded triangle indices."""
    with path.open("rb") as stream:
        header = stream.read(20)
        if len(header) != 20:
            raise ValueError("三维自检 GLB 文件头不完整")
        magic, version, total, size, chunk = struct.unpack("<4sIII4s", header)
        if ((magic, version, total, chunk) != (b"glTF", 2, path.stat().st_size, b"JSON")
                or size % 4 or not 0 < size <= min(total - 28, 8 * 1024**2)):
            raise ValueError("三维自检 GLB 文件头或长度无效")
        data = json.loads(stream.read(size))
        binary = stream.read(8)
    if blueprint_sha256 is not None and data.get("extras", {}).get("blueprint_sha256") != blueprint_sha256:
        raise ValueError("三维自检 GLB 与本次蓝图摘要不符")
    if (data["asset"]["version"] != "2.0" or len(binary) != 8
            or struct.unpack("<I4s", binary) != (total - size - 28, b"BIN\0")
            or len(data["buffers"]) != 1 or "uri" in data["buffers"][0]
            or data["buffers"][0]["byteLength"] != total - size - 28):
        raise ValueError("三维自检 GLB 内嵌数据无效")

    def span(accessor, kind, component, stride):
        record = data["accessors"][accessor]
        view = data["bufferViews"][record["bufferView"]]
        start, n = view.get("byteOffset", 0), record["count"]
        if (record["type"] != kind or record["componentType"] != component
                or record.get("byteOffset", 0) != 0 or view["buffer"] != 0
                or view.get("byteStride", stride) != stride
                or type(n) is not int or n <= 0 or type(start) is not int or start < 0
                or view["byteLength"] != n * stride or start + n * stride > total - size - 28):
            raise ValueError("三维自检 GLB 的顶点或索引区间无效")
        return start + size + 28, n

    count, geometry = 0, False
    with path.open("rb") as stream:
        for mesh in data["meshes"]:
            for primitive in mesh["primitives"]:
                vertex_offset, vertices = span(primitive["attributes"]["POSITION"], "VEC3", 5126, 12)
                index_offset, n = span(primitive["indices"], "SCALAR", 5125, 4)
                if n % 3 or primitive.get("mode", 4) != 4:
                    raise ValueError("三维自检 GLB 索引不是三角形")
                stream.seek(index_offset)
                for _ in range(n // 3):
                    ids = struct.unpack("<III", stream.read(12))
                    if max(ids) >= vertices:
                        raise ValueError("三维自检 GLB 索引超出顶点范围")
                    if not geometry and len(set(ids)) == 3:
                        resume = stream.tell()
                        points = []
                        for i in ids:
                            stream.seek(vertex_offset + i * 12)
                            points.append(struct.unpack("<fff", stream.read(12)))
                        stream.seek(resume)
                        if any(not math.isfinite(x) for p in points for x in p):
                            raise ValueError("三维自检 GLB 含无效顶点")
                        u, v = ([a-b for a, b in zip(p, points[0])] for p in points[1:])
                        geometry = any(u[i]*v[i-1] != u[i-1]*v[i] for i in range(3))
                count += n // 3
    if not geometry:
        raise ValueError("三维自检 GLB 没有可见面积的三角形")
    return count


def verify_studio(entry, folder, output, env):
    """Generate new geometry from a public blueprint, then re-open the actual result."""
    execute(entry + ["auto", "--job", folder / STUDIO_EXAMPLE, "--no-blender", "--draft",
                     "--outdir", output], 240, cwd=folder, env=env)
    route = read_json(output / "auto.json")
    count = route["metrics"]["triangles"]
    if (route["route"] != "studio_cpu" or route["source"] != "mesh_cpu"
            or route["status"] != "generated_pending_review" or route["automatic"] != "pass"
            or route["mesh"] is not True or route["model"] is not False or route["png"] is not True
            or type(count) is not int or count <= 0):
        raise ValueError("三维自检没有生成新的 CPU 渲染和网格模型")
    job = read_json(output / "blueprint.json")
    quality = read_json(output / "quality.json")
    if not isinstance(job, dict) or not isinstance(quality, dict):
        raise ValueError("三维自检蓝图或验收记录无效")
    key = digest(json.dumps(job, sort_keys=True, ensure_ascii=False, separators=(",", ":"),
                            allow_nan=False).encode("utf-8"))
    if quality["geometry"]["blueprint_sha256"] != key:
        raise ValueError("三维自检验收记录与本次蓝图摘要不符")
    if mesh_triangles(output / "model.glb", blueprint_sha256=key) != count or quality["geometry"]["triangles"] != count:
        raise ValueError("三维自检 GLB 的三角形数与渲染记录不符")
    for name in ("model.png", "figure.png"):
        with (output / name).open("rb") as stream:
            head = stream.read(24)
            if len(head) != 24 or head[:8] != PNG or head[12:16] != b"IHDR" or min(struct.unpack(">II", head[16:])) <= 1:
                raise ValueError(f"三维自检图像无效：{name}")
    if ET.parse(output / "figure.svg").getroot().tag.split("}")[-1] != "svg":
        raise ValueError("三维自检 SVG 无效")
    checked = json.loads(execute(entry + ["check", "--bundle", output], 120,
                                 cwd=folder, env=env, expected=2))
    if checked["automatic"] != "pass" or checked["status"] != "pending":
        raise ValueError("三维自检目录未通过自动复核")
    return count


def diagnose(entry, folder, run_dir, env, version, full):
    command = ["doctor", "--workspace", run_dir] + (["--verify-assets"] if full else [])

    def readback():
        report = json.loads(execute(entry + command, 120, cwd=folder, env=env))
        if not isinstance(report, dict) or report.get("write_readback") is not True:
            raise ValueError("doctor 的读写检查未通过")
        return report

    doctor = readback()
    available = doctor.get("available", {})
    if (version in CPU_VERSIONS and available.get("studio_cpu") is False and available.get("compose_png")
            and doctor.get("bundled_cjk") and doctor.get("packages", {}).get("wasmtime")):
        # A native runtime may temporarily fail to initialise even when installed.
        # Retain the first diagnosis. Never mark CPU ready until the real demo passes.
        save_json(run_dir / "doctor-initial.json", doctor)
        print("已检测到绘图依赖，但 CPU 内核首次检查未通过。正在独立复查一次。", flush=True)
        doctor = readback()
    return doctor


def verify_demo(folder, version, python, cache, *, require_cpu=False):
    """The real installed entry point must work, independently of skill discovery."""
    runs = cache / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    run_dir = Path(tempfile.mkdtemp(prefix="test-", dir=runs))
    env = dict(os.environ, PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")
    entry = [python, "-B", "-X", "utf8", folder / "scripts/figure.py"]
    draw = (folder / editions.MARKER).is_file()
    require_cpu = draw or require_cpu
    result = {"python": str(python), "skill": str(folder), "version": version,
              "edition": "draw" if draw else "full",
              "client_skill_activation": "unverified"}
    if version in LIBRARY_VERSIONS and not draw and (folder / COLLECTION / "目录.json").is_file():
        find = [*entry[:4], folder / "scripts/find_figures.py", "--json", "--limit", "1"]
        stats = json.loads(execute(find + ["--stats"], 60, cwd=folder, env=env))
        linked = json.loads(execute(find + ["--papers", "--field", "医学", "--plot", "森林图"],
                                    60, cwd=folder, env=env))["results"]
        education = json.loads(execute(find + ["--papers", "--subfield", "3304", "--source", "openalex"],
                                       60, cwd=folder, env=env))["results"]
        pair = json.loads(execute([*find[:-1], "2", "--subfield", "1208", "--distinct-papers"],
                                  60, cwd=folder, env=env))["results"]
        if (len({r["doi"].lower() for r in pair}) != 2 or not all("1208" in r["subfields"] for r in pair)
                or stats["min_figure_papers_per_subfield"] < 2 or stats["papers"] != 67664
                or stats["figures"] != 712
                or not linked or not linked[0]["figures"] or not education or
                "3304" not in education[0]["subfields"] or stats["fields"] != 26 or stats["subfields"] != 252):
            raise ValueError("跨学科原图或书目检索未通过")
        result["literature"] = stats
        print(f"已核验 {stats['fields']} 个学科、{stats['subfields']} 个细分方向、"
              f"{stats['papers']} 篇文献和 {stats['figures']} 幅论文原图。")
    if version in LEGACY.values():
        search = [*entry[:4], folder / "scripts/find_figures.py", "XRD-04"]
        output = execute(search, 60, cwd=folder, env=env)
        if "XRD-04" not in output:
            raise ValueError("旧版离线检索未命中 XRD-04")
        result["legacy_search"] = "XRD-04"
        print("已恢复旧版，离线检索命中 XRD-04。此版本没有新版 demo。")
    else:
        auto_entry = (folder / "scripts/figure_auto.py").is_file()
        full = auto_entry and (folder / "assets/renders").is_dir() and any((folder / "assets/renders").glob("*/*.png"))
        doctor = diagnose(entry, folder, run_dir, env, version, full)
        if (run_dir / "doctor-initial.json").is_file():
            result["doctor_initial"] = str(run_dir / "doctor-initial.json")
        if not doctor.get("blender", {}).get("supports_workflow"):
            print("当前未检测到可用的 Blender，未验证 .blend 输出。")
        report = run_dir / "doctor.json"
        save_json(report, doctor)
        if doctor.get("edition", result["edition"]) != result["edition"]:
            raise ValueError("doctor 检测到的包型与安装内容不一致")
        available = doctor.get("available", {})
        if require_cpu and available.get("studio_cpu") is not True:
            missing = [key for key in PACKAGES if not doctor.get("packages", {}).get(key)]
            reason = ("缺少 " + "、".join(missing) if missing else
                      "请检查 Pillow、resvg-py、wasmtime 版本、字体及系统环境")
            raise ValueError(f"CPU 三维自检未就绪，{reason}。请用 --online 或 --offline --wheel-dir <目录> "
                             f"补齐依赖后重试。环境检测记录 {report}")
        demo = run_dir / "demo"
        routes = {}
        if auto_entry:
            result["auto_entry"] = str(folder / "scripts/figure.py")
            result["auto_routes"] = routes
            if full and doctor["atlas"]["status"] != "verified":
                raise ValueError("三维素材复核未通过")
        if full:
            run = execute(entry + ["auto", "--job", folder/"examples/compose-cell.json",
                                   "--outdir", demo], 120, cwd=folder, env=env)
            route = json.loads(run)
            if route["route"] != "compose" or route["source"] != "prerender" or route["metrics"]["fallback_count"]:
                raise ValueError("公开样例没有走完整的三维组合路径")
            routes["cell"] = route["route"]
        else:
            execute(entry + ["demo", "--outdir", demo], 120, cwd=folder, env=env)
        svg = demo / "figure.svg"
        root = ET.parse(svg).getroot()
        if root.tag.split("}")[-1] != "svg" or not len(root):
            raise ValueError("demo 缺少可用的 SVG 内容")
        for node in root.iter():
            for k, v in node.attrib.items():
                if k.split("}")[-1] == "href" and not v.startswith(("#", "data:")):
                    raise ValueError(f"样图包含外部资源引用：{v[:120]}")
        png = demo / "figure.png"
        if version in CPU_VERSIONS:
            result["packages"] = {key: doctor.get("packages", {}).get(key) for key in PACKAGES}
            result["studio_cpu"] = "unavailable"
            if available.get("studio_cpu") is not True:
                missing = [key for key in PACKAGES if not result["packages"][key]]
                if missing:
                    print("未检测到可选依赖 " + "、".join(missing) + "。")
                if not available.get("annotate_raster"):
                    print("原图像素标注未就绪，请检查 Pillow。")
                if not available.get("compose_png"):
                    print("组合图 PNG 输出未就绪，请检查 Pillow 和 resvg-py。")
                failure = doctor.get("studio_kernel", {}).get("failure")
                if result["packages"]["wasmtime"] and failure:
                    print(f"CPU 内核检查失败，错误类型 {failure}。")
                print("CPU 三维绘图未就绪，请查看环境检测记录并核对 wasmtime。"
                      "可用 --offline --wheel-dir <目录> 或经授权后用 --online 补齐依赖。")
        if available.get("compose_png", doctor.get("image_decode") == "verified"
                         and doctor.get("svg_render", {}).get("engine") == "resvg-py"):
            if not png.is_file() or not (demo / "check.md").is_file():
                raise ValueError("图像依赖可用，但 demo 未生成 PNG 或验收记录")
            if read_json(demo / "check.json").get("status") == "fail":
                raise ValueError("demo 验收结果为 fail")
        if png.is_file():
            with png.open("rb") as f:
                if f.read(8) != PNG:
                    raise ValueError("demo PNG 文件头损坏")
        result.update(doctor=str(report), demo=str(demo), png=png.is_file(),
                      render_asset_pairs=doctor.get("render_asset_pairs",0))
        if (demo/"check.json").is_file():
            stats = read_json(demo/"check.json")
            if stats.get("status") == "fail":
                raise ValueError("demo 验收未通过")
            if result["render_asset_pairs"] == RENDER_COUNT and not any(
                    v.get("data-source") == "prerender" and v.get("data-device") == "conductivity"
                    for v in root.iter()):
                raise ValueError("完整版的样图没有使用预渲染电导池")
        qa = {}
        exercise=folder/"examples"/"annotate-job.json"
        if exercise.is_file() and available.get("annotate_raster"):
            edit=run_dir/"annotation"
            run = execute(entry+["auto" if auto_entry else "annotate","--job",exercise,"--outdir",edit],
                          120,cwd=folder,env=env)
            if auto_entry:
                route = json.loads(run)
                if route["route"]!="annotate" or route["source"]!="original_pixels":
                    raise ValueError("图例样例没有使用原始像素")
                routes["annotate"]=route["route"]
            qa=read_json(edit/"edit-check.json")
            if (qa.get("outside_changed_pixels") != 0 or qa.get("protected_pixels",0) <= 0 or
                    qa.get("texts") != 11 or qa.get("changed_pixels",0) <= 0 or
                    not (edit/"figure.svg").is_file() or not (edit/"figure.png").is_file()):
                raise ValueError("保真标注样例未通过，检查原图保护区和 11 项图例")
            result.update(annotation=str(edit),outside_changed_pixels=0)
            print(f"保真样图：{edit / 'figure.png'}，11 项图例，保护区变化 0 像素。")
        if draw and not qa:
            raise ValueError("轻量包原图保真标注未通过，请检查 Pillow 和标注样例")
        if not draw and auto_entry and available.get("compose_png"):
            fixture = run_dir/"new-stage"
            run = execute(entry+["auto","--job",folder/"examples/new-stage/draw.json","--no-blender",
                                 "--outdir",fixture],120,cwd=folder,env=env)
            route = json.loads(run)
            if (route["route"]!="reuse_view" or route.get("model") or not route.get("png")
                    or route["automatic"]!="pass" or route["layout_warnings"] or route["unconfirmed_labels"]):
                raise ValueError("库外夹具复用核对未通过")
            routes["new_stage"] = route["route"]
            result["new_stage"]=str(fixture)
            print(f"新装置样图：{fixture / 'figure.png'}，已复用配套视图，无需 Blender。")
        if version in CPU_VERSIONS and available.get("studio_cpu") is True:
            studio = run_dir / "studio"
            print("正在禁用 Blender，从示例蓝图新建网格并核对 GLB 和成图。", flush=True)
            triangles = verify_studio(entry, folder, studio, env)
            routes["studio_cpu"] = "studio_cpu"
            result.update(studio_cpu="verified", studio_demo=str(studio), studio_triangles=triangles)
            print(f"已用 CPU 新建并渲染 {triangles} 个三角形，自动复核通过，图意待人工核对。"
                  f"\n三维样图：{studio / 'figure.png'}\n网格模型：{studio / 'model.glb'}")
        print(f"环境检测：{report}\n离线样图：{svg}")
        print(f"PNG：{png}" if png.is_file() else "本次仅生成 SVG，未验证 PNG 输出。")
        # A different renderer or font engine can change a PNG. Keep useful
        # installations and report every difference, including small ones.
        proofs = {}
        for sample, field in (("cell", "demo"), ("annotate", "annotation")):
            baseline = folder / "assets" / "gallery" / (sample + ".png")
            if (field not in result or not baseline.is_file() or
                    not (Path(result[field]) / "figure.png").is_file() or
                    doctor.get("image_decode") != "verified"):
                proofs[sample] = {"status": "not_compared"}
                continue
            proc = subprocess.run([str(i) for i in entry] + ["compare", "--example", sample,
                                  "--bundle", result[field]], cwd=folder, env=env,
                                  capture_output=True, encoding="utf-8", timeout=150)
            if proc.returncode not in (0, 2) or not proc.stdout.strip():
                raise ValueError(f"内置样例像素核对无法完成 {sample}。{proc.stderr[:250]}")
            comparison = json.loads(proc.stdout)
            if comparison.get("sample") != sample or comparison.get("exact") is not (proc.returncode == 0):
                raise ValueError("样例的逐像素复核记录异常")
            proofs[sample] = comparison
            if comparison["exact"]:
                print(f"{sample} 样例与发布基准像素完全一致。")
            else:
                difference = comparison.get("changed_pixels", comparison.get("reason"))
                print(f"{sample} 样例存在差异，请打开图像复核。变化像素或原因 {difference}")
        result["sample_comparison"] = proofs
        route = next((v.get("data-source") for v in root.iter()
                      if v.get("data-device") == "conductivity" and v.get("data-source")), None)
        summary = run_dir / "share-check.json"
        public = share_check(doctor, proofs, route, qa, version)
        if auto_entry:
            public["auto_routes"] = routes
        for field in ("edition", "studio_cpu", "studio_triangles"):
            if field in result:
                public[field] = result[field]
        save_json(summary, public)
        result["share_check"] = str(summary)
        print(f"可转发的公开样例验收摘要：{summary}")
    save_json(cache / "runtime.json", result)


@contextmanager
def lock(state):
    if is_link(state):
        raise ValueError(f"拒绝使用符号链接作为安装记录目录：{state}")
    state.mkdir(parents=True, exist_ok=True)
    path = state / "install.lock"
    try:
        path.mkdir()
    except FileExistsError:
        raise ValueError(f"安装锁已存在，请检查是否有安装进程正在运行：{path}") from None
    try:
        yield
    finally:
        path.rmdir()


def activate(candidate, target, old_files, backup, version, python, cache, *, require_cpu=False):
    """Same-volume rename. Retain the old tree if verification or activation fails."""
    if old_files is not None:
        if inventory(target) != old_files:
            raise ValueError("安装期间已有文件变化，请先核对")
        backup.parent.mkdir(exist_ok=True)
        if is_link(backup.parent):
            raise ValueError(f"备份目录不能是链接：{backup.parent}")
        target.rename(backup)
    try:
        if exists(target):
            raise ValueError(f"安装期间目标位置被占用：{target}")
        candidate.rename(target)
        try:
            verify_demo(target, version, python, cache, require_cpu=require_cpu)
        except BaseException:
            target.rename(candidate)
            raise
    except BaseException:
        if old_files is not None and not exists(target):
            backup.rename(target)
        raise
    if old_files is not None:
        print(f"已保留前一份副本：{backup}")


def install(args):
    target = destination(args.client, args.dest)
    cache = (args.cache_dir or cache_dir()).expanduser().resolve()
    if (target == SOURCE or SOURCE in target.parents or target in SOURCE.parents or
            target == cache or target in cache.parents or SOURCE == cache or SOURCE in cache.parents):
        raise ValueError("技能源、缓存和安装目标不可相互覆盖")
    if is_link(target):
        raise ValueError(f"目标是链接，请核对实际目录：{target}")
    state = install_state(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    serial = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
    with lock(state), tempfile.TemporaryDirectory(dir=state, prefix="staging-") as stage:
        old_files = inventory(target) if exists(target) else None
        backup = state / "backups" / serial
        if args.rollback:
            if old_files is None:
                raise ValueError("找不到当前安装")
            current_version(target, old_files)
            choices = sorted((state / "backups").glob("[0-9]*-*"))
            if not choices or is_link(state / "backups"):
                raise ValueError("没有可回滚的备份")
            candidate = choices[-1]
            files = inventory(candidate)
            version = current_version(candidate, files)
            draw = editions.MARKER in files
            if draw:
                check_draw(candidate, files)
            else:
                check_library(candidate, files)
                if version in LIBRARY_VERSIONS:
                    check_literature(candidate, files)
            if version in CPU_VERSIONS:
                check_studio(candidate, files, version)
            backup = state / "replaced" / serial
            count = check_renders(candidate, files)
            action = "已回滚"
        else:
            candidate = Path(stage) / NAME
            version = VERSION
            source_draw = exists(SOURCE / editions.MARKER)
            if source_draw and args.edition == "full":
                raise ValueError("此 ZIP 仅含 draw。补齐离线库请下载 full 并用 --upgrade 安装")
            draw = source_draw or args.edition == "draw"
            if draw and args.renders_zip:
                raise ValueError("draw 不接受 --renders-zip。补齐离线库请使用完整发布包 --upgrade")
            if draw and old_files is not None and editions.MARKER not in old_files:
                raise ValueError("已保护现有目录，禁止用 draw 覆盖完整版。升级请使用 full --upgrade")
            project_draw = draw and not source_draw
            files = inventory(SOURCE, project_draw=project_draw)
            if draw:
                check_draw(SOURCE, files)
            else:
                check_library(SOURCE, files)
                check_literature(SOURCE, files)
            check_studio(SOURCE, files)
            if "scripts/figure.py" not in files:
                raise ValueError("安装包缺少 scripts/figure.py")
            if args.renders_zip:
                key, count = prepare(candidate, files, args.renders_zip)
            else:
                key, count = fingerprint(files), check_renders(SOURCE, files)
            action = "已安装"
            if old_files is not None:
                core = {p: h for p, h in old_files.items() if not p.startswith("assets/renders/")}
                same = fingerprint(old_files) == key or (not count and fingerprint(core) == key)
                current = current_version(target, old_files, fingerprint(old_files) if same else key)
                if same and current == VERSION:
                    candidate = None
                    count = check_renders(target, old_files)
                    action = "已安装相同版本，复用现有文件"
                elif not args.upgrade:
                    raise ValueError(f"已安装 {current}，内容与安装包不同。保留原目录，确认更新时加 --upgrade")
                elif not count and old_files != core:
                    raise ValueError("已安装完整预渲染资源，请使用完整发布包或 --renders-zip 升级")
                else:
                    old_kind = "draw" if editions.MARKER in old_files else "full"
                    action = f"已从 {current} {old_kind} " + ("补齐为" if old_kind == "draw" and not draw else "更新为")
            if candidate is not None and not args.renders_zip:
                prepared, copies = prepare(candidate, files, None, project_draw=project_draw)
                if (prepared, copies) != (key, count):
                    raise ValueError("暂存副本与安装包文件清单不一致")
        python = runtime(args, cache, version)
        if candidate is None:
            verify_demo(target, version, python, cache, require_cpu=args.require_cpu)
        else:
            activate(candidate, target, old_files, backup, version, python, cache, require_cpu=args.require_cpu)
    print(f"{action} {version} {'draw' if draw else 'full'}：{target}")
    if draw:
        print("轻量绘图版已验证 CPU 新建模型与原图标注。未附离线论文库、预渲染图库和部分对照视图。"
              "如需补齐，请用完整版 --upgrade。")
    else:
        print(f"已核验 {count} 组预渲染资源。" if count else "未附高清预渲染资源，本次使用基础包。")
    print(f"Python：{python}\n运行记录：{cache / 'runtime.json'}")
    print("客户端加载状态未核验。请在当前客户端显式调用 paper-figure-reference 并核对实际路径。")


def main(argv=None):
    parser = argparse.ArgumentParser(description="安装本地目录或已解压的科研绘图技能包，默认不联网。", allow_abbrev=False)
    parser.add_argument("--version", action="version", version=f"{NAME} {VERSION}")
    parser.add_argument("--client", choices=("auto", "codex", "deepseek", "claude", "opencode"), default="auto")
    parser.add_argument("--dest", type=Path, help="指定技能父目录，例如 ~/.agents/skills")
    parser.add_argument("--cache-dir", type=Path, help="独立 Python 环境、检测记录和样图存放目录")
    parser.add_argument("--edition", choices=("full", "draw"),
                        help="默认与源包一致。可从完整包或源码单独安装 draw，轻量包不能补出 full")
    parser.add_argument("--require-cpu", action="store_true",
                        help="要求 CPU 三维实际出图和模型核验通过，否则取消安装。draw 始终要求")
    parser.add_argument("--renders-zip", type=Path, help="本地素材包，ZIP 内以 assets/renders/ 开头")
    net = parser.add_mutually_exclusive_group()
    net.add_argument("--online", action="store_true", help="授权从 PyPI 下载可选的 Pillow、resvg-py 和 wasmtime 二进制包")
    net.add_argument("--offline", action="store_true", help="禁止联网，默认行为")
    parser.add_argument("--wheel-dir", type=Path, help="本地依赖 wheel 文件目录")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upgrade", action="store_true", help="仅更新可验证且未被修改的副本，保留旧版本")
    mode.add_argument("--rollback", action="store_true", help="恢复最近一次升级前的备份")
    args = parser.parse_args(argv)
    if args.rollback and (args.renders_zip or args.edition or args.require_cpu):
        parser.error("--rollback 使用备份原有版本和包型，不接受 --renders-zip、--edition 或 --require-cpu")
    try:
        if sys.version_info < (3, 9):
            raise ValueError("需要 Python 3.9 或更高版本")
        if BOOTSTRAP_VERSION != VERSION or (ROOT / "VERSION").read_text(encoding="ascii").strip() != VERSION:
            raise ValueError("安装器和发布包版本不一致，请重新解压同一版本")
        install(args)
    except (OSError, ValueError, KeyError, IndexError, TypeError, SyntaxError, struct.error, ET.ParseError, zipfile.BadZipFile,
            subprocess.TimeoutExpired) as exc:
        print(f"安装未完成：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
