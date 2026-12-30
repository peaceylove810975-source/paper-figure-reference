#!/usr/bin/env python3
"""Download the named public release, verify its SHA-256, then run the local installer.

Review this file first. Use an ordinary user account. This client downloads
only from this project's GitHub release and GitHub's HTTPS asset storage.
For a completely offline install, unpack either ZIP and use install.py.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import os
from http.client import HTTPException, IncompleteRead
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
from urllib.error import HTTPError
import urllib.request
import zipfile

VERSION = "3.1.0"
NAME = "paper-figure-reference"
REPOSITORY = "peaceylove810975-source/" + NAME
BASE = f"https://github.com/{REPOSITORY}/releases/download/v{VERSION}/"
ASSETS = {kind: f"{NAME}-v{VERSION}-{kind}.zip" for kind in ("full", "draw")}
ASSET = ASSETS["full"]
URL = BASE + ASSET
HOSTS = {"github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com"}
LIMIT = 1536 * 1024**2
DRAW_LIMIT = 15_000_000


def destination(client, dest):
    if dest is not None:
        root = dest.expanduser().resolve()
        if root.name == NAME or (root / "SKILL.md").exists():
            raise ValueError("--dest 应为 skills 父目录，不要包含技能名")
        return root / NAME
    home = Path.home()
    shared = home / ".agents" / "skills"
    claude = Path(os.getenv("CLAUDE_CONFIG_DIR") or home / ".claude") / "skills"
    roots = {
        "claude": [claude],
        # New Codex installs remain discoverable outside the current project.
        # Reuse a sole existing shared install and never create a second copy here.
        "codex": [Path(os.getenv("CODEX_HOME") or home / ".codex") / "skills", shared],
        "deepseek": [Path(os.getenv("DSH_AGENTS_HOME") or home / ".agents") / "skills",
                     Path(os.getenv("DSH_HOME") or home / ".dsh") / "skills"],
        "opencode": [shared, Path(os.getenv("XDG_CONFIG_HOME") or home / ".config") / "opencode" / "skills", claude],
    }
    if client == "auto":
        for flag, key in (("CLAUDECODE", "claude"), ("CLAUDE_CODE_ENTRYPOINT", "claude"),
                          ("CODEX_THREAD_ID", "codex"), ("OPENCODE", "opencode"),
                          ("DSH_HOME", "deepseek"), ("DSH_AGENTS_HOME", "deepseek"),
                          ("CODEX_HOME", "codex")):
            if os.getenv(flag):
                client = key
                break
        else:
            roots["auto"] = [shared, *(path for options in roots.values() for path in options)]
    options = list(dict.fromkeys(root.expanduser().resolve() / NAME for root in roots[client]))
    installed = [p for p in options if os.path.lexists(p)]
    if len(installed) > 1:
        raise ValueError("发现多个同名目录，请用 --dest 指定一个技能父目录：\n" + "\n".join(map(str, installed)))
    return installed[0] if installed else options[0]


def require(condition, why):
    if not condition:
        raise ValueError(why)


def install_state(target):
    """A sibling of the skills directory stays outside client discovery paths."""
    return target.parent.parent / f".{target.parent.name}-{NAME}"


def choose_edition(args):
    """Route the download only. install.py checks the actual inventory under lock."""
    if getattr(args, "rollback", False):
        target = destination(args.client, args.dest)
        backups = install_state(target) / "backups"
        require((target / "SKILL.md").is_file() and any(backups.glob("[0-9]*-*")),
                "未发现当前安装或可回滚的备份。请核对最初使用的 --dest 或 --client")
        print("仅获取轻量包中的安装器。回滚会使用备份原来的版本和包型。", flush=True)
        return "draw"
    if args.edition == "draw":
        target = destination(args.client, args.dest)
        if ((target / "SKILL.md").is_file() and (target / "references/案例索引.jsonl").is_file()
                and not (target / "DRAW-EDITION.json").exists()):
            require(args.upgrade, "已有完整版，未下载。更新请用 --edition full --upgrade")
            print("已有完整版，将下载 full 保留离线资源。安装前仍会核对本地修改。", flush=True)
            return "full"
    return args.edition


def trusted_url(url):
    try:
        parts = urlsplit(url)
        return (parts.scheme == "https" and parts.hostname in HOSTS and parts.port in (None,443)
                and parts.username is None and parts.password is None)
    except ValueError:
        return False


class AssetRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(trusted_url(newurl), "拒绝来自非 GitHub 地址的重定向")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url, offset=None, end=None):
    require(trusted_url(url), "需要 GitHub HTTPS 下载地址")
    headers = {"User-Agent": NAME+"/"+VERSION, "Accept-Encoding": "identity"}
    if offset is not None:
        headers["Range"] = f"bytes={offset}-{end}"
    req = urllib.request.Request(url, headers=headers)
    return urllib.request.build_opener(AssetRedirects()).open(req, timeout=60)


def initial_request(url, consume, block=None):
    """Retry disconnects while opening the connection or reading its first response."""
    for attempt in range(3):
        try:
            response = request(url) if block is None else request(url, 0, block - 1)
            with response:
                require(trusted_url(response.geturl()), "下载地址异常")
                return consume(response)
        except HTTPError as exc:
            exc.close()
            if exc.code == 416 and block is not None:
                block = None
            elif exc.code not in (408, 429, 500, 502, 503, 504) or attempt == 2:
                raise
        except (OSError, HTTPException):
            if attempt == 2:
                raise
        time.sleep(.5 * (attempt + 1))
    raise ValueError("无法建立下载连接，请检查 GitHub Releases 是否可访问")


def checksums(edition="full"):
    asset = ASSETS[edition]

    def read(response):
        data = response.read(301)
        require(response.status == 200 and len(data) <= 300, "发布包校验文件异常")
        if int(response.headers.get("Content-Length", len(data))) != len(data):
            raise IncompleteRead(data)
        line = re.fullmatch(r"([0-9a-f]{64})[ \t]+" + re.escape(asset) + r"\r?\n?", data.decode("ascii"))
        require(line, "发布包校验文件异常")
        return line[1]

    return initial_request(BASE + asset + ".sha256", read)


class RangeIgnored(Exception):
    """A proxy served a full body for a subsequent byte range."""


def download(path, expected, block=4*1024**2, *, edition="full"):
    """Support ordinary HTTP and bounded partial retries on interrupt-prone connections."""
    stream = path.open("x+b")
    try:
        with stream:
            transfer(stream, expected, block, edition)
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def transfer(dest, expected, block, edition="full"):
    start = time.monotonic()
    url = BASE + ASSETS[edition]
    limit = DRAW_LIMIT if edition == "draw" else LIMIT

    def first(response):
        # A retry of a full-body response must never retain bytes from the previous attempt.
        dest.seek(0)
        dest.truncate()
        if response.status == 200:
            length = response.headers.get("Content-Length")
            if length is not None:
                require(0 < int(length) <= limit, "压缩包长度异常")
            while True:
                part=response.read(block)
                if not part:
                    break
                require(time.monotonic()-start<2400 and dest.tell()+len(part)<=limit, "包过大或下载超时")
                dest.write(part)
            total=dest.tell()
            if length is not None and int(length) != total:
                raise IncompleteRead(b"")
        else:
            match=re.fullmatch(r"bytes 0-(\d+)/(\d+)",response.headers.get("Content-Range",""))
            require(response.status == 206 and match, "下载响应异常")
            end,total=map(int,match.groups())
            require(0<total<=limit and end==min(block,total)-1, "异常的起始文件段")
            buf=response.read(end+2)
            if len(buf) != end + 1:
                raise IncompleteRead(b"")
            dest.write(buf)
        # Reuse the final expiring URL for this download only, without logging it.
        return total, response.geturl()

    total, location = initial_request(url, first, block)
    offset = dest.tell()

    def part_at(i):
        last=min(i+block,total)-1
        for attempt in range(4):
            require(time.monotonic()-start < 2400,"下载超时，请重试")
            try:
                with request(location if attempt<2 else url,i,last) as r:
                    require(trusted_url(r.geturl()), "下载地址异常")
                    if r.status == 200:
                        raise RangeIgnored
                    if r.status != 206 or r.headers.get("Content-Range") != f"bytes {i}-{last}/{total}":
                        raise OSError("错误的下载区间")
                    data=r.read(last-i+2)
                    if len(data) == last-i+1:
                        return i,data
            except HTTPError as exc:
                exc.close()
                if exc.code == 416:
                    raise RangeIgnored from exc
            except (OSError,HTTPException):
                pass
            if attempt < 3:
                time.sleep(.3 * (attempt+1))
        raise RangeIgnored

    try:
        with ThreadPoolExecutor(2) as pool:
            for group in range(offset,total,4*block):
                batch=[pool.submit(part_at,i) for i in range(group,min(group+4*block,total),block)]
                for result in as_completed(batch):
                    pos,data=result.result()
                    dest.seek(pos)
                    dest.write(data)
                print(f"已下载 {min(group+4*block,total)*100//total}%", flush=True)
    except RangeIgnored:
        print("下载分段持续中断或服务器不支持分段，正在重试整包下载。", flush=True)
        total, _ = initial_request(url, first)
    require(dest.seek(0, 2) == total and total > 0, "压缩包长度异常")
    dest.seek(0)
    h=hashlib.sha256()
    for buf in iter(lambda:dest.read(1024**2), b""):
        h.update(buf)
    require(h.hexdigest()==expected, "SHA-256 不符，已停止，未执行安装")


def extract(path,dest,edition="full"):
    """Reject ambiguous names, symlinks, duplicates, special files and oversized archives."""
    with zipfile.ZipFile(path) as z:
        names=set()
        items=z.infolist()
        unpack_limit = 128 * 1024**2 if edition == "draw" else 2 * LIMIT
        require(0<len(items)<=5000 and sum(m.file_size for m in items)<=unpack_limit,"包中文件数量或解压体积异常")
        for m in items:
            raw=m.orig_filename
            parts=raw.split("/")
            require(raw==m.filename and len(parts)>1 and parts[0]==NAME and
                    not m.is_dir() and not m.flag_bits&1 and stat.S_ISREG(m.external_attr>>16)
                    and not PurePosixPath(raw).is_absolute() and m.file_size<=128*1024**2,
                    "压缩包中存在异常文件")
            for s in parts:
                require(s not in ("",".","..") and not s.endswith((" ",".")) and
                        not re.search(r'[\\:<>"|?*\x00-\x1f]',s) and
                        not re.match(r"^(aux|con|prn|nul|com[0-9]|lpt[0-9])(?:\.|$)",s,re.I),
                        "压缩包中存在异常路径")
            require(raw.casefold() not in names,"压缩包中存在重复路径")
            names.add(raw.casefold())
            output=dest.joinpath(*parts)
            require(dest.resolve() in output.resolve().parents,"压缩包中存在越界路径")
            output.parent.mkdir(parents=True, exist_ok=True)
            with z.open(m) as src, output.open("xb") as out:
                shutil.copyfileobj(src,out,1024**2)
    root=dest/NAME
    require((root/"VERSION").read_text(encoding="ascii").strip()==VERSION,"发布包版本不符")
    marker = root / "skills" / NAME / "DRAW-EDITION.json"
    require(marker.is_file() == (edition == "draw"), "下载内容与选定版本不符")
    require((root/"install.py").is_file() and (root/"tools/verify_release.py").is_file(),"安装包缺少入口")
    return root


def main():
    parser=argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--version",action="version",version=f"{NAME} {VERSION}")
    parser.add_argument("--edition", choices=tuple(ASSETS),
                        help="full 含离线素材和论文库（默认），draw 仅绘图。升级已有完整版时保留 full")
    net = parser.add_mutually_exclusive_group()
    net.add_argument("--online",action="store_true",help="同时授权在缓存 venv 安装 Pillow、resvg-py 和 wasmtime")
    net.add_argument("--offline",action="store_true",help="仅下载发布包，不联网安装 Python 依赖（默认）")
    parser.add_argument("--require-cpu",action="store_true",help="CPU 实际出图失败时取消安装")
    parser.add_argument("--wheel-dir",type=Path,help="下载技能后使用本地 wheel 安装绘图依赖")
    parser.add_argument("--client",choices=["auto","deepseek","codex","claude","opencode"],default="auto")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--upgrade",action="store_true",help="升级未被修改的旧副本并备份")
    mode.add_argument("--rollback",action="store_true",help="下载轻量安装器，恢复本地最近备份的原版本和包型")
    parser.add_argument("--dest",type=Path,help="自定义 skills 父目录")
    parser.add_argument("--cache-dir",type=Path)
    args=parser.parse_args()
    if sys.version_info<(3,9):
        parser.error("需要 Python 3.9 或更新版本")
    if args.rollback and (args.edition or args.require_cpu):
        parser.error("--rollback 使用备份的原版本和包型，不接受 --edition 或 --require-cpu")
    args.edition = args.edition or "full"
    try:
        edition = choose_edition(args)
    except (OSError, ValueError) as exc:
        print(f"未下载或安装，{exc}", file=sys.stderr)
        return 1
    try:
        asset = ASSETS[edition]
        print(f"下载 {REPOSITORY} 的 {asset}，核验 SHA-256 后安装。",flush=True)
        with TemporaryDirectory(prefix="pfr-") as folder:
            work=Path(folder)
            path=work/asset
            digest=checksums(edition)
            download(path,digest,edition=edition)
            print("已核验 SHA-256",digest,flush=True)
            root=extract(path,work,edition)
            python=[sys.executable,"-B","-X","utf8"]
            subprocess.run(python+["-I",str(root/"tools/verify_release.py"),str(root),"--edition",edition],check=True)
            command=python+[str(root/"install.py"),"--client",args.client,
                            "--online" if args.online else "--offline"]
            if args.rollback:
                command.append("--rollback")
            else:
                command.extend(["--edition",edition])
                if args.upgrade:
                    command.append("--upgrade")
                if args.require_cpu or args.edition == "draw":
                    command.append("--require-cpu")
            for key,value in [("--dest",args.dest),("--cache-dir",args.cache_dir),("--wheel-dir",args.wheel_dir)]:
                if value is not None:
                    command.extend((key,str(value)))
            return subprocess.run(command).returncode
    except (OSError,ValueError,HTTPException,zipfile.BadZipFile,subprocess.CalledProcessError) as exc:
        detail = (f"HTTP {exc.code}" if isinstance(exc, HTTPError) else
                  str(exc) if isinstance(exc, ValueError) else type(exc).__name__)
        print(f"安装未完成，{detail}。如网络不稳定，可手动下载 {ASSETS[edition]} 及同名 .sha256，"
              "核对摘要再解压运行 install.py。",file=sys.stderr)
        return 1


if __name__=="__main__":
    sys.exit(main())
