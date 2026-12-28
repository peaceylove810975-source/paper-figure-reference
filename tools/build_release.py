"""Pack one committed Git tree, verify the full ZIP and publish its checksum locally."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import stat
import subprocess
from tempfile import TemporaryDirectory
import zipfile

from verify_release import Audit, safe_name, PACKAGE_CORE, PACKAGE_FILES, STUDIO_FILES, VERSION

ROOT = Path(__file__).resolve().parents[1]
NAME = "paper-figure-reference"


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
        if path=="SHA256SUMS.txt" or kind!="blob" or mode not in ("100644","100755") or not safe_name(path):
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


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir",type=Path,required=True)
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
    destination.parent.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory(dir=destination.parent,prefix=".figure-pack-") as temp:
        release=Path(temp)/"release"
        release.mkdir()
        path=release/f"{NAME}-v{version}-full.zip"
        manifest=[]
        with zipfile.ZipFile(path, "x", compresslevel=6) as output:
            for file,data in blobs(files):
                manifest.append(hashlib.sha256(data).hexdigest()+"  "+file+"\n")
                add(output,file,data)
            add(output, "SHA256SUMS.txt", "".join(manifest).encode())
        result=Audit().run(path)
        expected = {"manifest":len(manifest), "renders":216, "images":712, "papers":67664,
                    "studio_modules":1, "studio_imports":0, "studio_sources":1}
        if not result["ok"] or any(result["counts"].get(k) != v for k,v in expected.items()):
            raise RuntimeError(json.dumps(result,ensure_ascii=False,indent=2))
        with path.open("rb") as f:
            h=hashlib.sha256()
            for block in iter(lambda:f.read(2**20),b""):
                h.update(block)
        checksum=h.hexdigest()
        (release/(path.name+".sha256")).write_bytes((checksum+"  "+path.name+"\n").encode("ascii"))
        result.update(commit=commit,version=version,asset=path.name,size=path.stat().st_size,sha256=checksum)
        (release/"verification.json").write_text(json.dumps(result,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
        if destination.exists():
            raise FileExistsError(destination)
        release.rename(destination)
        print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
