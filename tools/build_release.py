"""Build and independently verify full and draw ZIPs from a single committed Git tree."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import zipfile

from verify_release import Audit, safe_name, PACKAGE_CORE, PACKAGE_FILES, STUDIO_FILES, VERSION

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import editions

NAME = editions.NAME


def git(*args):
    return subprocess.check_output(["git","-C",str(ROOT),*args])


def entries(commit):
    raw = git("ls-tree","-r","-z",commit)
    for record in sorted(raw.split(b"\0")):
        if not record:
            continue
        meta, filename = record.split(b"\t",1)
        mode, kind, digest = meta.decode().split()
        path = filename.decode("utf-8")
        if path not in PACKAGE_FILES and not path.startswith(("skills/"+NAME+"/","docs/","tools/","tests/")):
            continue
        if (path in {"SHA256SUMS.txt", editions.PREFIX + editions.MARKER}
                or kind!="blob" or mode not in ("100644","100755") or not safe_name(path)):
            raise ValueError(f"refusing invalid Git file: {path}")
        yield (path,digest)


def blobs(files):
    with subprocess.Popen(["git","-C",str(ROOT),"cat-file","--batch"],
                          stdin=subprocess.PIPE,stdout=subprocess.PIPE) as git_proc:
        for path,sha in files:
            git_proc.stdin.write((sha+"\n").encode("ascii"))
            git_proc.stdin.flush()
            header = git_proc.stdout.readline().decode().split()
            if len(header)!=3 or header[:2] != [sha,"blob"] or not 0 < int(header[2]) <= 128*1024**2:
                raise ValueError("unexpected Git object")
            buf = git_proc.stdout.read(int(header[2]))
            if len(buf)!=int(header[2]) or git_proc.stdout.read(1)!=b"\n":
                raise ValueError("incomplete Git object")
            yield path,buf
        git_proc.stdin.close()
        if git_proc.wait():
            raise ValueError("could not read committed files")


def add(archive, path, data):
    info = zipfile.ZipInfo(NAME+"/"+path, date_time=(2026,1,1,0,0,0))
    info.create_system = 3
    info.external_attr = (stat.S_IFREG|0o644)<<16
    info.compress_type = (zipfile.ZIP_STORED if path.lower().endswith((".png",".jpg"))
                          else zipfile.ZIP_DEFLATED)
    archive.writestr(info,data)


def selected(path, edition):
    return edition == "full" or editions.keep_package(path)


def build(release, commit, edition, content):
    """Write the manifest last, then inspect the archive independently of the source."""
    path = release / f"{NAME}-v{VERSION}-{edition}.zip"
    manifest = []
    with zipfile.ZipFile(path, "x", compresslevel=6) as output:
        def append(file, data):
            manifest.append(hashlib.sha256(data).hexdigest() + "  " + file + "\n")
            add(output, file, data)

        for file, data in content:
            if not selected(file, edition):
                raise ValueError("unexpected file outside selected edition")
            append(file, editions.draw_text(file, data) if edition == "draw" else data)
        if edition == "draw":
            append(editions.PREFIX + editions.MARKER, editions.marker(VERSION))
        add(output, "SHA256SUMS.txt", "".join(manifest).encode())

    result = Audit(edition=edition).run(path)
    expected = {"manifest": len(manifest), "studio_modules": 1, "studio_legacy_modules": 1, "paired_views": 2,
                "studio_imports": 0, "studio_sources": 1}
    expected.update(dict(renders=216, images=712, papers=67664) if edition == "full"
                    else dict(renders=0, images=0, papers=0))
    if not result["ok"] or any(result["counts"].get(k) != v for k, v in expected.items()):
        raise RuntimeError(json.dumps(result, ensure_ascii=False, indent=2))
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(2**20), b""):
            h.update(block)
    checksum = h.hexdigest()
    (release / (path.name + ".sha256")).write_bytes((checksum + "  " + path.name + "\n").encode("ascii"))
    result.update(commit=commit, version=VERSION, asset=path.name, size=path.stat().st_size, sha256=checksum)
    record = "verification.json" if edition == "full" else "verification-draw.json"
    (release / record).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir",type=Path,required=True)
    parser.add_argument("--edition", choices=("both", "full", "draw"), default="both")
    args=parser.parse_args()
    destination=args.outdir.resolve()
    if destination.exists() or destination.is_symlink() or ROOT in destination.parents:
        parser.error("output must be new, outside the repository")
    commit=git("rev-parse","--verify","HEAD^{commit}").decode().strip()
    version=git("show",commit+":VERSION").decode("ascii").strip()
    if not re.fullmatch(r"\d+\.\d+\.\d+",version) or version != VERSION:
        parser.error("committed VERSION must match this release verifier")
    files = sorted(entries(commit))
    required = PACKAGE_CORE | {f"skills/{NAME}/{name}" for name in STUDIO_FILES}
    missing = required - {name for name, _ in files}
    if missing:
        parser.error("missing committed release files: " + ", ".join(sorted(missing)))
    for name in ("editions.py", "tools/build_release.py", "tools/verify_release.py"):
        local = (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        if local != git("show", commit + ":" + name).replace(b"\r\n", b"\n"):
            parser.error("release tooling differs from the selected commit: " + name)
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent,prefix=".figure-pack-") as temp:
        release=Path(temp)/"release"
        release.mkdir()
        kinds = ("draw", "full") if args.edition == "both" else (args.edition,)
        records = {}
        for kind in kinds:
            selected_files = [(name, key) for name, key in files if selected(name, kind)]
            records[kind] = build(release, commit, kind, blobs(selected_files))
        if destination.exists():
            raise FileExistsError(destination)
        release.rename(destination)
        if len(records) == 2:
            draw = records["draw"]
            print(f"Verified {draw['asset']} ({draw['size']} bytes), see verification-draw.json", file=sys.stderr)
        print(json.dumps(records["full"] if "full" in records else records["draw"], ensure_ascii=False, indent=2))


if __name__=="__main__":
    main()
