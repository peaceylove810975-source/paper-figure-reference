#!/usr/bin/env python3
"""Resolve Blender 4.5 LTS without system installation or modifying PATH."""
from __future__ import annotations
import argparse
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import platform
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import urllib.request
import zipfile

VERSION = "4.5.18"
OFFICIAL = "https://download.blender.org/release/Blender4.5/"
CHECKSUM_SOURCE = OFFICIAL + f"blender-{VERSION}.sha256"
MAX_MEMBERS = 90_000
MAX_EXPANDED = 5 * 1024**3


@dataclass(frozen=True)
class Package:
    target: str
    kind: str
    binary: str
    length: int
    sha256: str

    @property
    def root(self):
        return f"blender-{VERSION}-{self.target}"

    @property
    def filename(self):
        return self.root + (".zip" if self.kind == "zip" else ".tar.xz")

    @property
    def url(self):
        return OFFICIAL + self.filename


PACKAGES = {
    "linux": Package("linux-x64", "tar", "blender", 377791068,
        "1109ac2261edee8d1074283ddefc6f150a7590e1d6c73ac00144ce64cc81ffad"),
    "windows": Package("windows-x64", "zip", "blender.exe", 398359975,
        "a30713554b8fe83e92114d7792a75cbc5204333b6edd886852c82195572a6c34"),
}


def demand(condition, message):
    if not condition:
        raise ValueError(message)


def sha256(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024**2), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_archive(path, p):
    demand(path.is_file() and not path.is_symlink(), "Archive must be a regular local file")
    demand(path.stat().st_size == p.length, "Archive length does not match the pinned official package")
    demand(sha256(path) == p.sha256, "Archive SHA-256 does not match the pinned official package")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError(f"Official download unexpectedly returned HTTP redirect {code}")


def download(p, path):
    demand(p in PACKAGES.values(), "Only the built-in pinned official archives can be downloaded")
    _fetch_ranges(p, path, 2 * 1024**2)


def _fetch_ranges(p, path, block):
    """Read a bounded set of byte ranges directly from the pinned host, then verify_archive."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from http.client import IncompleteRead
    deadline = time.monotonic() + 1200

    def get(offset):
        end = min(offset + block, p.length) - 1
        headers = {"User-Agent": "paper-figure-reference/2.1", "Accept-Encoding": "identity",
                   "Range": f"bytes={offset}-{end}"}
        request = urllib.request.Request(p.url, headers=headers)
        for attempt in range(4):
            demand(time.monotonic() <= deadline, "Official download timed out")
            try:
                with urllib.request.build_opener(NoRedirect()).open(request, timeout=35) as src:
                    demand(src.geturl() == p.url, "Unexpected archive location")
                    if offset == 0 and src.status == 200:
                        # A proxy may ignore Range. Permit a complete response only once.
                        left = p.length
                        with path.open("xb") as target:
                            while left:
                                demand(time.monotonic() <= deadline, "Official download timed out")
                                buf = src.read(min(block, left))
                                demand(buf, "Official download is incomplete")
                                target.write(buf)
                                left -= len(buf)
                            demand(not src.read(1), "Official response exceeds pinned archive size")
                        return None
                    demand(src.status == 206 and src.headers.get("Content-Range") ==
                           f"bytes {offset}-{end}/{p.length}", "Wrong official archive range")
                    data = src.read(end - offset + 2)
                    if len(data) != end - offset + 1:
                        raise IncompleteRead(data)
                    return offset, data
            except (OSError, IncompleteRead):
                if attempt == 3 or (offset == 0 and path.exists()):
                    raise ValueError("Official archive transfer failed. Supply a verified file with --archive.")
                time.sleep(.5 * (attempt + 1))

    first = get(0)
    if first is None:
        return
    with path.open("xb") as stream, ThreadPoolExecutor(max_workers=4) as jobs:
        stream.write(first[1])
        # Bound memory on slow disks. Only the coordinator writes file offsets.
        for start in range(block, p.length, 12 * block):
            batch = [jobs.submit(get, k) for k in range(start, min(start+12*block, p.length), block)]
            for future in as_completed(batch):
                offset, data = future.result()
                stream.seek(offset)
                stream.write(data)


def component(name):
    demand(not any(ord(c) < 32 or c in '\\:<>|?*"' for c in name)
           and not name.endswith((" ", ".")) and not re.fullmatch(
               r"(?:con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³])(?:[.].*)?",name,re.I),
           f"Unsafe archive path component {name!r}")
    return name


def parts(name, root):
    demand(isinstance(name,str) and len(name)<=2048 and not name.startswith("/"), "Unsafe archive path")
    v=name.removesuffix("/").split("/")
    demand(v and v[0]==root and all(s and s not in (".","..") for s in v), f"Archive escapes expected top folder: {name!r}")
    return tuple(component(s) for s in v)


def link_parts(name, target, root, relative):
    demand(bool(target) and not target.startswith("/") and "\\" not in target, "Absolute or malformed link target")
    if not relative:
        return parts(target,root)
    v=list(name[:-1])
    for token in target.split("/"):
        if token == "..":
            demand(len(v)>1,"Symlink target escapes archive root")
            v.pop()
        elif token not in ("","."):
            v.append(component(token))
    return tuple(v)


@dataclass
class Member:
    path: tuple
    kind: str
    byte_length: int
    mode: int
    info: object
    target: tuple | None = None


@contextmanager
def opened(archive,p):
    if p.kind == "zip":
        with zipfile.ZipFile(archive) as r:
            def members():
                for x in r.infolist():
                    mode=(x.external_attr>>16)&0xffff
                    demand(stat.S_IFMT(mode) in (0,stat.S_IFREG,stat.S_IFDIR), "ZIP links or special entries are not allowed")
                    demand(not (x.flag_bits & 1), "Encrypted ZIP entries are not allowed")
                    yield Member(parts(x.orig_filename,p.root),"dir" if x.is_dir() else "file",x.file_size,mode,x)
            yield members(),r.open
    else:
        with tarfile.open(archive, "r:xz") as r:
            def members():
                for x in r:
                    path=parts(x.name,p.root)
                    if x.isdir(): kind,target="dir",None
                    elif x.isreg(): kind,target="file",None
                    elif x.issym() or x.islnk():
                        kind="link"
                        target=link_parts(path,x.linkname,p.root,x.issym())
                    else: raise ValueError("Tar contains devices, FIFOs or unsupported entries")
                    yield Member(path,kind,x.size,x.mode,x,target)
            yield members(),r.extractfile


def extract(archive, target, p):
    """Write only to a new stage; never let an archive resolve destinations."""
    with opened(archive,p) as (items,read):
        known={}
        cases={}
        size=0
        for item in items:
            demand(len(known)<MAX_MEMBERS and item.path not in known,"Too many or duplicate archive entries")
            size+=item.byte_length
            demand(0<=item.byte_length and size<=MAX_EXPANDED,"Archive exceeds unpacked size limits")
            for i in range(1,len(item.path)+1):
                pre=item.path[:i]; fold=tuple(k.casefold() for k in pre)
                demand(cases.setdefault(fold,pre)==pre,"Case-folded archive paths collide")
            known[item.path]=item
        binary=(p.root,p.binary)
        demand(binary in known and known[binary].kind=="file","Pinned archive lacks its expected Blender executable")
        directories={k[:j] for k in known for j in range(1,len(k))}
        directories.update(k for k,v in known.items() if v.kind=="dir")
        for k,v in known.items():
            demand(len(k)>1 or v.kind=="dir","Archive root must be a directory")
            demand(k not in directories or v.kind=="dir","Archive file/link overlaps a directory")

        def final_link(path, trail):
            # Resolve all path components against the manifest before touching
            # the filesystem. Support the official .so chain / shared data dirs.
            for i in range(1,len(path)+1):
                here=path[:i]
                item=known.get(here)
                if item and item.kind=="link":
                    demand(here not in trail and len(trail)<32,"Archive contains a cyclic or excessive link chain")
                    return final_link(item.target+path[i:],trail|{here})
                if i<len(path):
                    demand(here in directories,"Link traverses a non-directory")
            demand(path in directories or path in known and known[path].kind=="file","Archive link target is missing")
            return path

        resolved={k:final_link(v.target,{k}) for k,v in known.items() if v.kind=="link"}
        for i in known.values():
            out=target.joinpath(*i.path)
            if i.kind=="dir":
                out.mkdir(parents=True,exist_ok=True)
            elif i.kind=="file":
                out.parent.mkdir(parents=True,exist_ok=True)
                with read(i.info) as f, out.open("xb") as dst:
                    shutil.copyfileobj(f,dst,length=2*1024**2)
                demand(out.stat().st_size==i.byte_length,"Extracted file length mismatch")
                if p.kind=="tar": out.chmod(0o700 if i.mode&0o111 else 0o600)
        for i in known.values():
            if i.kind=="link":
                out=target.joinpath(*i.path)
                out.parent.mkdir(parents=True,exist_ok=True)
                linked=resolved[i.path]
                out.symlink_to(os.path.relpath(target.joinpath(*linked),out.parent),target_is_directory=linked in directories)
    return target.joinpath(*binary)


def smoke(binary, pin=False, *, workflow=False):
    """Read version and start actual Blender, with no user Blender state."""
    demand(binary.is_file(),"Blender executable is not a file")
    if binary.is_symlink(): binary=binary.resolve(strict=True)
    with tempfile.TemporaryDirectory(prefix="blender-probe-") as d:
        env=os.environ.copy()
        for key in ("HOME","XDG_CONFIG_HOME","XDG_DATA_HOME","XDG_CACHE_HOME","APPDATA","LOCALAPPDATA","BLENDER_USER_RESOURCES",
                    "BLENDER_USER_CONFIG","BLENDER_USER_SCRIPTS","BLENDER_USER_DATAFILES","BLENDER_USER_EXTENSIONS"):
            env[key]=d
        def run(*args):
            return subprocess.run([str(binary),*args], cwd=d,env=env,capture_output=True,text=True,
                                  encoding="utf-8",errors="replace",timeout=45,check=True).stdout
        version=re.search(r"^Blender (4\.[345]\.\d+)\b",run("--version"),re.M)
        demand(version and (workflow or version.group(1).startswith("4.5.")) and
               (not pin or version.group(1)==VERSION),"No compatible Blender build")
        call=run("--background","--factory-startup","--disable-autoexec","--python-exit-code","73","--python-expr",
                 "import bpy; assert bpy.app.version[:2] in ((4,3),(4,4),(4,5)); "
                 "assert bpy.app.build_options.cycles; assert len(bpy.data.scenes); "
                 "print('FIGURE_BLENDER_SMOKE_OK')")
        demand("FIGURE_BLENDER_SMOKE_OK" in call.splitlines(),"Blender Python smoke test did not finish")
        return version.group(1)


def candidate_paths(explicit):
    if explicit:
        yield explicit.resolve(strict=True)
        return
    # A project folder or attachment must never supply the auto-selected program.
    system=platform.system()
    exe="blender.exe" if system=="Windows" else "blender"
    roots=[Path(v.strip('"')) for v in os.environ.get("PATH","").split(os.pathsep) if v]
    if system=="Windows":
        for key in ("ProgramFiles","ProgramW6432","ProgramFiles(x86)"):
            if os.getenv(key):
                base=Path(os.environ[key])/"Blender Foundation"
                roots.extend(base/("Blender "+v) for v in ("4.5","4.4","4.3"))
    elif system=="Darwin":
        for folder in (Path("/Applications"),Path.home()/"Applications"):
            roots.extend(folder/("Blender"+v+".app")/"Contents"/"MacOS"
                         for v in (""," 4.5"," 4.4"," 4.3"))
    elif system=="Linux":
        roots.extend(Path(v) for v in ("/usr/bin","/usr/local/bin","/snap/bin","/opt/blender"))
    seen=set()
    for base in roots:
        if not base.is_absolute():
            continue
        try:
            candidate=base/exe
            if not candidate.is_file() or (system!="Windows" and not os.access(candidate,os.X_OK)):
                continue
            real=candidate.resolve(strict=True)
            if real in seen or any(Path.cwd() in path.parents for path in (candidate,real)):
                continue
            seen.add(real)
            yield candidate
        except (OSError,RuntimeError):
            continue


def portable_candidate():
    """Inspect only the designated cache. Never unpack, download or install when probing."""
    p=PACKAGES.get(platform.system().lower())
    if not p or platform.machine().lower() not in ("amd64","x86_64","x64"):
        return None
    if platform.system()=="Windows":
        root=Path(os.getenv("LOCALAPPDATA") or Path.home()/"AppData"/"Local")
    else:
        root=Path(os.getenv("XDG_CACHE_HOME") or Path.home()/".cache")
    cache=root/"paper-figure-reference"/"blender"
    target=cache/p.root
    if not cache.is_absolute() or not target.is_dir():
        return None
    binary=target/p.binary
    receipt=target/".figure-blender.json"
    demand(not any(i.is_symlink() for i in (cache,target,binary,receipt))
           and binary.is_file() and receipt.is_file() and receipt.stat().st_size<65536,
           "Portable Blender cache is incomplete or linked")
    meta=json.loads(receipt.read_text(encoding="utf-8"))
    demand(isinstance(meta,dict) and meta.get("archive_sha256")==p.sha256 and
           meta.get("binary_sha256")==sha256(binary),"Portable Blender receipt differs")
    return binary


def response(binary, version, source):
    return {"status":"ready","executable":str(binary.resolve()),"version":version,
            "source":source,"verified":"background bpy smoke","path_modified":False}


def prepare(cache, explicit=None, archive=None, allow_download=False):
    seen=[]
    for binary in candidate_paths(explicit):
        try:
            version=smoke(binary)
            return response(binary,version,"existing")
        except (OSError,ValueError,subprocess.SubprocessError) as ex:
            if explicit:
                raise ValueError(f"Explicit Blender did not pass the smoke test: {ex}") from ex
            seen.append("Installed Blender found but incompatible or failed the startup test")
    p=PACKAGES.get(platform.system().lower()) if platform.machine().lower() in ("amd64","x86_64","x64") else None
    if p is None:
        return {"status":"unsupported_portable_platform","note":"Supply --blender with a working 4.5 LTS, or stay in 2D.","checks":seen}
    demand(not cache.is_symlink(),"Do not use a symlink for the Blender cache")
    cache=cache.resolve()
    target=cache/p.root
    local=cache/p.filename
    demand(not target.is_symlink() and not local.is_symlink(),"Cache entry must not be a symlink")
    if target.exists():
        check_path=target/".figure-blender.json"
        binary=target/p.binary
        demand(check_path.is_file() and not check_path.is_symlink() and binary.is_file() and not binary.is_symlink(),
               "Existing cache directory lacks a verified Blender receipt; choose a new cache directory")
        meta=json.loads(check_path.read_text(encoding="utf-8"))
        demand(meta.get("archive_sha256")==p.sha256 and meta.get("binary_sha256")==sha256(binary),
               "Existing portable Blender cache differs from its receipt; use a new cache directory")
        return response(binary,smoke(binary,pin=True),"verified_cache")
    if not archive and not local.exists() and not allow_download:
        return {"status":"portable_consent_required","version":VERSION,"official_archive":p.url,
                "download_bytes":p.length,"archive_sha256":p.sha256,"checks":seen,
                "choices":["confirm network download with --allow-download", "supply official archive with --archive", "stay in 2D"]}
    if archive is not None:
        demand(not archive.is_symlink(),"Do not use a symlink for the archive")
        verify_archive(archive,p)
    elif local.exists():
        verify_archive(local,p)
    cache.mkdir(parents=True,exist_ok=True)
    demand(shutil.disk_usage(cache).free >= (1400*1024**2+p.length),
           "Insufficient space for the archive and isolated staging (allow at least 1.8 GB)")
    with tempfile.TemporaryDirectory(prefix=".figure-blender-stage-",dir=cache) as work:
        stage=Path(work)
        # Decode only a private, checksum-verified copy; avoid checking one
        # caller-controlled file and extracting a later revision of that file.
        payload=stage/p.filename
        if archive is not None or local.exists():
            shutil.copyfile(archive or local,payload)
            source="official_archive"
        else:
            download(p,payload)
            source="official_download"
        verify_archive(payload,p)
        binary=extract(payload,stage,p)
        version=smoke(binary,pin=True)
        (stage/p.root/".figure-blender.json").write_text(json.dumps(
            {"archive_sha256":p.sha256,"binary_sha256":sha256(binary),"version":version},
            indent=2)+"\n",encoding="utf-8")
        demand(not target.exists(),"Another job populated the cache; retry")
        (stage/p.root).rename(target)
    return response(target/p.binary,version,source)


def main():
    ps=argparse.ArgumentParser(description=__doc__)
    ps.add_argument("--cache-dir",type=Path,required=True,
                    help="Trusted user-owned directory for a standalone portable copy")
    ps.add_argument("--blender",type=Path,help="Explicit trusted Blender binary")
    source=ps.add_mutually_exclusive_group()
    source.add_argument("--archive",type=Path,help="Pinned official ZIP or TAR.XZ already available")
    source.add_argument("--allow-download",action="store_true",help="Opt in once to downloading the shown official archive")
    a=ps.parse_args()
    try:
        out=prepare(a.cache_dir,a.blender,a.archive,a.allow_download)
        print(json.dumps(out,ensure_ascii=False,indent=2))
        return 0 if out["status"]=="ready" else 2
    except (OSError,ValueError,TypeError,tarfile.TarError,zipfile.BadZipFile,subprocess.SubprocessError) as ex:
        print(json.dumps({"status":"not_ready","reason":str(ex)},ensure_ascii=False),file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
