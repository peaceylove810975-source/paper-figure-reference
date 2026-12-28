"""Offline developer rebuild. Compiler used for v3 is the ziglang 0.17.1 wheel."""
import argparse
import hashlib
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT/"tools"/"studio.c"
ASSET = ROOT/"skills"/"paper-figure-reference"/"assets"/"cpu"/"studio.wasm"


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--zig",default="zig")
    p.add_argument("--check",action="store_true",help="Rebuild in a temporary directory and compare bytes")
    args = p.parse_args()
    version = subprocess.check_output([args.zig,"version"],text=True).strip()
    print("zig",version)
    with tempfile.TemporaryDirectory() as d:
        out = Path(d)/"studio.wasm"
        subprocess.run([args.zig,"cc","--target=wasm32-freestanding","-std=c11","-ffreestanding","-O3",
              "-fno-builtin","-nostdlib","-Wl,--no-entry","-Wl,--export-memory","-Wl,--export=start",
              "-Wl,--export=paint","-Wl,--strip-all","-Wl,--max-memory=402653184",
              "studio.c","-o",str(out)],check=True,cwd=SOURCE.parent)
        payload = out.read_bytes()
        if args.check:
            if payload != ASSET.read_bytes():
                raise SystemExit("Byte comparison failed. Check toolchain and line endings.")
        else:
            ASSET.parent.mkdir(parents=True,exist_ok=True)
            ASSET.write_bytes(payload)
        for name,data in (("WASM",payload),("C",SOURCE.read_bytes())):
            print(f'{name}_SHA256 = "{hashlib.sha256(data).hexdigest()}"')


if __name__=="__main__":
    main()
