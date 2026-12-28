"""Network-free bootstrap exercises. No installed user skills are read or changed."""
import hashlib
import io
from pathlib import Path
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import get_skill as entry


class Response(io.BytesIO):
    def __init__(self, data, status=200, headers=None):
        super().__init__(data)
        self.headers = headers or {}
        self.status = status

    def geturl(self):
        return entry.URL


class BootstrapTests(unittest.TestCase):
    def setUp(self):
        temp=TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base=Path(temp.name)
        self.archive=self.base/"download.zip"

    def test_only_github_https_assets(self):
        self.assertTrue(entry.trusted_url(entry.URL))
        self.assertTrue(entry.trusted_url("https://release-assets.githubusercontent.com/one?name=test"))
        for url in ("http://github.com/thing","https://github.com.bad.invalid/a",
                    "https://github.com:400/a","https://github.com:bad/a",
                    "https://name@github.com/a","file" + ":///example"):
            self.assertFalse(entry.trusted_url(url))

    def test_upgrade_and_local_wheels_forwarded_after_verification(self):
        root = self.base / entry.NAME
        wheels = self.base / "wheels"
        with patch.object(sys, "argv", ["get_skill.py", "--upgrade", "--client", "opencode",
                                        "--wheel-dir", str(wheels)]), \
                patch.object(entry, "checksums", return_value="a" * 64), patch.object(entry, "download"), \
                patch.object(entry, "extract", return_value=root), \
                patch.object(entry.subprocess, "run", return_value=subprocess.CompletedProcess([], 0)) as run:
            self.assertEqual(entry.main(), 0)
        verifier, installer = run.call_args_list
        self.assertIn(str(root / "tools/verify_release.py"), verifier.args[0])
        self.assertTrue(verifier.kwargs["check"])
        command = installer.args[0]
        self.assertIn("--upgrade", command)
        self.assertIn("--offline", command)
        self.assertNotIn("--online", command)
        self.assertEqual(command[command.index("--client") + 1], "opencode")
        self.assertEqual(command[command.index("--wheel-dir") + 1], str(wheels))

    def test_ranges_retry_and_digest(self):
        src=bytes(range(191))*10
        retries=[]
        def response(url,start,end):
            if start==100 and not retries:
                retries.append(start)
                raise OSError("interrupted")
            return Response(src[start:end+1],206,{"Content-Range":f"bytes {start}-{end}/{len(src)}"})
        with patch.object(entry,"request",side_effect=response),patch.object(entry.time,"sleep"):
            entry.download(self.archive,hashlib.sha256(src).hexdigest(),100)
        self.assertEqual(retries,[100])
        self.assertEqual(self.archive.read_bytes(),src)

    def test_first_connection_interrupted(self):
        src = b"verified"
        expected = hashlib.sha256(src).hexdigest()
        checksum = Response((expected + "  " + entry.ASSET + "\n").encode())
        steps = [OSError("dropped"), checksum, TimeoutError(), Response(src)]
        with patch.object(entry, "request", side_effect=steps), patch.object(entry.time, "sleep") as delay:
            entry.download(self.archive, entry.checksums())
        self.assertEqual(delay.call_count, 2)
        self.assertEqual(self.archive.read_bytes(), src)

    def test_range_refused_retries_plain_request(self):
        first = entry.HTTPError(entry.URL, 416, "Range Not Satisfiable", {}, None)
        src = b"only-full-downloads"
        with patch.object(entry, "request", side_effect=[first, Response(src)]) as call, \
                patch.object(entry.time, "sleep"):
            entry.download(self.archive, hashlib.sha256(src).hexdigest(), 7)
        self.assertEqual(call.call_args_list[0].args, (entry.URL, 0, 6))
        self.assertEqual(call.call_args_list[1].args, (entry.URL,))
        self.assertEqual(self.archive.read_bytes(), src)

    def test_resets_a_truncated_body_and_checks_first_range(self):
        src = b"verified"
        expected = hashlib.sha256(src).hexdigest()
        truncated = Response(b"unfinished-body", headers={"Content-Length": "21"})
        short_range = Response(b"half", 206, {"Content-Range": "bytes 0-7/8"})
        with patch.object(entry, "request", side_effect=[truncated, short_range, Response(src)]), \
                patch.object(entry.time, "sleep") as delay:
            entry.download(self.archive, expected)
        self.assertEqual(delay.call_count, 2)
        self.assertEqual(self.archive.read_bytes(), src)

    def test_proxy_drops_subsequent_ranges_restarts_without_range(self):
        src = b"verified"
        partial = Response(src[:4], 206, {"Content-Range": "bytes 0-3/8"})
        with patch.object(entry, "request", side_effect=[partial, Response(src), Response(src)]) as request:
            entry.download(self.archive, hashlib.sha256(src).hexdigest(), 4)
        self.assertEqual(request.call_args_list[1].args, (entry.URL, 4, 7))
        self.assertEqual(request.call_args_list[2].args, (entry.URL,))
        self.assertEqual(self.archive.read_bytes(), src)

    def test_retries_truncated_checksum_and_rejects_trailing_content(self):
        valid = ("a" * 64 + "  " + entry.ASSET + "\r\n").encode()
        short = Response(valid[:37], headers={"Content-Length": str(len(valid))})
        with patch.object(entry, "request", side_effect=[short, Response(valid), Response(valid + b" " * 300)]), \
                patch.object(entry.time, "sleep"):
            self.assertEqual(entry.checksums(), "a" * 64)
            with self.assertRaises(ValueError):
                entry.checksums()

    def test_bounded_interrupts_leave_no_partial_file_and_preserve_existing_one(self):
        with patch.object(entry, "request", side_effect=TimeoutError()) as request, \
                patch.object(entry.time, "sleep"):
            with self.assertRaises(TimeoutError):
                entry.download(self.archive, "a"*64)
            self.assertEqual(request.call_count, 3)
            self.assertFalse(self.archive.exists())
            self.archive.write_bytes(b"old")
            with self.assertRaises(FileExistsError):
                entry.download(self.archive, "a"*64)
            self.assertEqual(request.call_count, 3)
            self.assertEqual(self.archive.read_bytes(), b"old")

    def test_missing_release_does_not_loop_or_install(self):
        missing = entry.HTTPError(entry.URL, 404, "Not Found", {}, None)
        with patch.object(entry, "request", side_effect=missing) as call:
            with self.assertRaises(entry.HTTPError):
                entry.download(self.archive, "0" * 64)
        self.assertEqual(call.call_count, 1)
        self.assertFalse(self.archive.exists())

    def test_rejects_wrong_hash(self):
        with patch.object(entry,"request",return_value=Response(b"broken")):
            with self.assertRaisesRegex(ValueError,"SHA-256"):
                entry.download(self.archive,"0"*64)
        self.assertFalse(self.archive.exists())

    def test_rejects_foreign_filename(self):
        with patch.object(entry,"request",return_value=Response(("f"*64+"  other.zip\n").encode())):
            with self.assertRaises(ValueError):
                entry.checksums()

    def small(self, extra=None, aslink=False):
        with zipfile.ZipFile(self.archive,"w") as z:
            for name,data in [("VERSION",entry.VERSION),("install.py","pass"),("tools/verify_release.py","pass")]:
                info=zipfile.ZipInfo(entry.NAME+"/"+name)
                info.external_attr=(stat.S_IFREG|0o644)<<16
                z.writestr(info,data)
            if extra:
                info=zipfile.ZipInfo(entry.NAME+"/"+extra)
                info.external_attr=((stat.S_IFLNK if aslink else stat.S_IFREG)|0o644)<<16
                z.writestr(info,b"outside")

    def test_nested_wrapper(self):
        self.small()
        self.assertEqual(entry.extract(self.archive,self.base),self.base/entry.NAME)

    def test_rejects_bad_archive_paths_and_links(self):
        for i,name in enumerate(["../bad","a/../../bad","nul.txt","a/CON","C:" + "/evil","a//b","INSTALL.py","end. ","linked"]):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.small(name,name=="linked")
                entry.extract(self.archive,self.base/str(i))
        self.assertFalse((self.base/"bad").exists())


if __name__=="__main__":
    unittest.main()
