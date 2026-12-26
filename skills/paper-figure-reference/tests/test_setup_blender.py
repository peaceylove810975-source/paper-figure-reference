from dataclasses import replace
import io
import json
from pathlib import Path
import stat
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import setup_blender as s


class PortableBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.work=tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.p=Path(self.work.name)
        self.win=s.PACKAGES["windows"]
        self.lin=s.PACKAGES["linux"]

    def test_resumed_ranges_have_exact_offsets_and_roundtrip(self):
        payload = bytes(range(147))
        p = replace(self.win, length=len(payload), sha256=s.hashlib.sha256(payload).hexdigest())
        calls = []
        class MockHTTP:
            def open(this, request, timeout):
                a,b = map(int,request.headers["Range"][6:].split("-"))
                calls.append(a)
                if a==14 and calls.count(a)==1:
                    raise OSError("interrupted")
                src = io.BytesIO(payload[a:b+1])
                src.status = 206
                src.headers = {"Content-Range": f"bytes {a}-{b}/{len(payload)}"}
                src.geturl = lambda: p.url
                return src
        target = self.p / "ranges.zip"
        with patch.object(s.urllib.request,"build_opener",return_value=MockHTTP()), patch.object(s.time,"sleep"):
            s._fetch_ranges(p,target,7)
        s.verify_archive(target,p)
        self.assertEqual(calls.count(14),2)
        self.assertEqual(target.read_bytes(),payload)

    def test_range_rejects_wrong_base_offset(self):
        src=io.BytesIO(b"1234")
        src.status=206
        src.headers={"Content-Range":f"bytes 4-7/{self.win.length}"}
        src.geturl=lambda:self.win.url
        with patch.object(s.urllib.request,"build_opener") as op:
            op.return_value.open.return_value=src
            with self.assertRaisesRegex(ValueError,"Wrong official archive range"):
                s._fetch_ranges(self.win,self.p/"ranges.zip",4)
        self.assertFalse((self.p/"ranges.zip").exists())

    def zip(self,label,entries):
        z=self.p/(label+".zip")
        with zipfile.ZipFile(z,"w",compression=zipfile.ZIP_DEFLATED) as f:
            f.writestr(self.win.root+"/blender.exe",b"not a real Blender binary")
            for n,b in entries:
                f.writestr(n,b)
        return z

    def tar(self,entries):
        z=self.p/"case.tar.xz"
        with tarfile.open(z,"w:xz") as f:
            for n,mode,data in entries:
                td=tarfile.TarInfo(n); td.mode=0o755
                if mode=="file":
                    td.size=len(data); f.addfile(td,io.BytesIO(data))
                else:
                    td.type=tarfile.SYMTYPE if mode=="link" else tarfile.FIFOTYPE
                    td.linkname=data or ""
                    f.addfile(td)
        return z

    def patched_target(self,p):
        return (patch.object(s.platform,"system",return_value=p.target.split("-")[0]),
                patch.object(s.platform,"machine",return_value="x86_64"),
                patch.object(s,"PACKAGES",{p.target.split("-")[0]:p}),
                patch.object(s,"candidate_paths",return_value=iter(())))

    def test_01_consent_check_neither_downloads_nor_creates_cache(self):
        with patch.object(s.platform,"system",return_value="Windows"), patch.object(s.platform,"machine",return_value="AMD64"), patch.object(s,"candidate_paths",return_value=iter(())), patch.object(s,"download") as dlo:
            out=s.prepare(self.p/"new-cache")
            self.assertEqual(out["status"],"portable_consent_required")
            self.assertEqual(out["download_bytes"],398359975)
            dlo.assert_not_called()
            self.assertFalse((self.p/"new-cache").exists())

    def test_02_architecture_mismatch_is_safe(self):
        with patch.object(s.platform,"system",return_value="Darwin"), patch.object(s,"candidate_paths",return_value=iter(())), patch.object(s,"download") as d:
            self.assertEqual(s.prepare(self.p/"new-cache",allow_download=True)["status"],"unsupported_portable_platform")
            d.assert_not_called()

    def test_03_safe_zip_and_expected_binary(self):
        z=self.zip("valid",[(self.win.root+"/4.5/example",b"case")])
        out=s.extract(z,self.p/"out",self.win)
        self.assertEqual(out.name,"blender.exe"); self.assertEqual(out.parent.name,self.win.root)
        self.assertEqual(out.parent.joinpath("4.5/example").read_bytes(),b"case")

    def test_04_zip_slip_and_nt_reserved_paths_are_refused(self):
        for j,name in enumerate(["../escaped","/absolute",self.win.root+"/../escaped",self.win.root+"/nested\\..\\escape",
                                 self.win.root+"/NUL.data",self.win.root+"/trailing.","C:/drive"]):
            z=self.zip("bad"+str(j),[(name,b"escape")])
            with self.assertRaisesRegex(ValueError,"[Uu]nsafe|escapes"):
                s.extract(z,self.p/f"out{j}",self.win)
            self.assertFalse((self.p/"escaped").exists())

    def test_05_zip_links_are_refused(self):
        link=zipfile.ZipInfo(self.win.root+"/problem")
        link.create_system=3;link.external_attr=(stat.S_IFLNK|0o777)<<16
        with self.assertRaisesRegex(ValueError,"ZIP links"):
            s.extract(self.zip("link",[(link,"/tmp/x")]),self.p/"out",self.win)

    def test_06_file_directory_and_casefold_collisions_fail(self):
        r=self.win.root
        for ix,entries in enumerate([[(r+"/A",b"first"),(r+"/a/sub",b"second")],
                                    [(r+"/same",b"first"),(r+"/same/sub",b"second")]]):
            with self.assertRaisesRegex(ValueError,"collide|overlaps"):
                s.extract(self.zip(str(ix),entries),self.p/"out",self.win)

    @unittest.skipIf(sys.platform=="win32","Windows ZIP path forbids links by design")
    def test_07_tar_internal_links_are_safe_but_escape_is_refused(self):
        r=self.lin.root
        good=self.tar([(r+"/blender","file",b"synthetic"),(r+"/lib/name","file",b"l"),(r+"/lib/sub/link","link","../name")])
        b=s.extract(good,self.p/"out",self.lin)
        self.assertEqual((b.parent/"lib/sub/link").read_bytes(),b"l")
        o=self.tar([(r+"/blender","file",b"synthetic"),(r+"/lib/link","link","../../outside")])
        with self.assertRaisesRegex(ValueError,"escapes"):
            s.extract(o,self.p/"no",self.lin)

    @unittest.skipIf(sys.platform=="win32","Windows ZIP path forbids links by design")
    def test_13_tar_resolves_official_library_chain_and_refuses_cycle(self):
        r=self.lin.root
        core=[(r+"/blender","file",b"synthetic"),(r+"/lib/impl.so","file",b"lib")]
        z=self.tar(core+[(r+"/lib/major.so","link","impl.so"),(r+"/lib/name.so","link","major.so"),
                         (r+"/libalias","link","lib")])
        b=s.extract(z,self.p/"out",self.lin)
        self.assertEqual((b.parent/"lib/name.so").read_bytes(),b"lib")
        self.assertEqual((b.parent/"libalias/name.so").read_bytes(),b"lib")
        z=self.tar(core+[(r+"/lib/major.so","link","name.so"),(r+"/lib/name.so","link","major.so")])
        with self.assertRaisesRegex(ValueError,"cyclic"):
            s.extract(z,self.p/"cycle",self.lin)

    def test_08_missing_blender_executable_and_tar_devices_fail(self):
        r=self.lin.root
        for e,err in [([(r+"/notblender","file",b"x")],"expected Blender"), ([(r+"/blender","fifo",None)],"devices")]:
            with self.assertRaisesRegex(ValueError,err): s.extract(self.tar(e),self.p/"out",self.lin)

    def test_09_known_bad_hash_never_reaches_unpacking(self):
        z=self.zip("incorrect",[]); p=replace(self.win,length=z.stat().st_size)
        a,b,c,d=self.patched_target(p)
        with a,b,c,d,patch.object(s,"extract") as ex:
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                s.prepare(self.p/"new-cache",archive=z)
            ex.assert_not_called()
        self.assertFalse((self.p/"new-cache").exists())

    def test_10_cached_reuse_refuses_changed_binary(self):
        z=self.zip("ready",[(self.win.root+"/folder/data",b"x")])
        p=replace(self.win,length=z.stat().st_size,sha256=s.sha256(z))
        a,b,c,d=self.patched_target(p)
        with a,b,c,d,patch.object(s,"smoke",return_value=s.VERSION),patch.object(s,"download") as dlo:
            one=s.prepare(self.p/"cache",archive=z)
            two=s.prepare(self.p/"cache")
            self.assertEqual((one["source"],two["source"]),("official_archive","verified_cache"))
            self.assertEqual(one["executable"],two["executable"])
            Path(two["executable"]).write_bytes(b"unexpected")
            with self.assertRaisesRegex(ValueError,"differs from its receipt"):
                s.prepare(self.p/"cache")
            dlo.assert_not_called()

    def test_11_installed_blender_wins_without_network_or_cache_touch(self):
        existing=self.p/"blender"
        with patch.object(s,"candidate_paths",return_value=iter([existing])), patch.object(s,"smoke",return_value="4.5.9"),patch.object(s,"download") as dl:
            got=s.prepare(self.p/"new-cache",allow_download=True)
            self.assertEqual(got["source"],"existing"); dl.assert_not_called()
            self.assertTrue(not (self.p/"new-cache").exists())

    def test_12_smoke_gate_fails_if_version_only_looks_good(self):
        from subprocess import CompletedProcess
        exe=self.p/"blender"; exe.touch()
        with patch.object(s.subprocess,"run",side_effect=[CompletedProcess([],0,"Blender 4.5.18\n"),CompletedProcess([],0,"did not initialize bpy\n")]) as run:
            with self.assertRaisesRegex(ValueError,"smoke"):
                s.smoke(exe,pin=True)
            self.assertIn("--disable-autoexec",run.call_args.args[0])
            self.assertNotEqual(run.call_args.kwargs["env"].get("HOME"),str(Path.home()))


if __name__=="__main__":
    unittest.main()
