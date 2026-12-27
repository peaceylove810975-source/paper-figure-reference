"""Installer regression tests. Run python -m unittest discover -s tests from the repo."""
import contextlib
import io
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install

# A tiny, offline CLI verifies which installed copy and interpreter the installer runs.
FIXTURE = '''
from pathlib import Path
import json, sys
assert Path.cwd().resolve() == Path(__file__).resolve().parents[1]
if sys.argv[1] == "doctor":
    print(json.dumps({"write_readback": True, "image_decode": "unavailable"}))
elif sys.argv[1] == "demo":
    out = Path(sys.argv[sys.argv.index("--outdir") + 1])
    out.mkdir()
    (out / "figure.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"><rect width="10" height="10"/></svg>')
    print(json.dumps({"outdir": str(out)}))
else:
    raise SystemExit(1)
'''


class CollectionTests(unittest.TestCase):
    def test_current_collection_pin(self):
        files = install.inventory(install.SOURCE)
        install.check_literature(install.SOURCE, files)
        image = next(k for k in files if k.startswith(install.COLLECTION + "原图/"))
        for name in ("scripts/literature.py", install.COLLECTION + "文献/11.jsonl",
                     install.COLLECTION + "主图索引.jsonl", image):
            with self.subTest(name=name):
                partial = files.copy()
                del partial[name]
                with self.assertRaisesRegex(ValueError, "跨学科文献库"):
                    install.check_literature(install.SOURCE, partial)
        with self.assertRaisesRegex(ValueError, "跨学科文献库"):
            install.check_literature(install.SOURCE, {**files, image: "0" * 64})


class InstallTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="test-figure-")
        self.addCleanup(scratch.cleanup)
        base = Path(scratch.name) / "安装 测试"
        self.root = base
        self.dest = base / "client" / "skills"
        self.cache = base / "cache"
        self.target = self.dest / install.NAME
        source = base / "checkout" / "skills" / install.NAME
        self.source = source
        self.entry = source / "scripts" / "figure.py"
        self.entry.parent.mkdir(parents=True)
        self.entry.write_text(FIXTURE, encoding="utf-8")
        (self.entry.parent / "device_catalog.py").write_text(
            "GROUPS=[('test','pump:Pump')]\nPRIORITY=[]\n", encoding="utf-8")
        (self.entry.parent / "find_figures.py").write_text('print("XRD-04")', encoding="utf-8")
        (source / "SKILL.md").write_text(f"---\nname: {install.NAME}\ndescription: Test\n---\n", encoding="utf-8")
        refs = source / "references"
        (refs / "原图").mkdir(parents=True)
        (refs / "guide.md").write_text("Guide", encoding="utf-8")
        with (refs / "案例索引.jsonl").open("w", encoding="utf-8") as index:
            for n in range(3):
                data = install.PNG + str(n).encode()
                path = f"原图/{n}.png"
                (refs / path).write_bytes(data)
                row = {"id": str(n), "preview": path, "guide": "guide.md", "sha256": install.digest(data)}
                print(json.dumps(row), file=index)
        for patch in (mock.patch.object(install, "SOURCE", source),
                      mock.patch.object(install, "FIGURE_COUNT", 3),
                      mock.patch.object(install, "check_literature", return_value=None),
                      mock.patch.object(install, "RENDER_COUNT", 3),
                      mock.patch.object(install, "runtime", return_value=Path(sys.executable))):
            patch.start()
            self.addCleanup(patch.stop)

    def run_install(self, *flags, ok=True):
        log = io.StringIO()
        with contextlib.redirect_stderr(log), contextlib.redirect_stdout(log):
            result = install.main(["--dest", str(self.dest), "--cache-dir", str(self.cache),
                                   "--offline", *map(str, flags)])
        self.assertEqual(result, 0 if ok else 1, log.getvalue())
        return log.getvalue()

    def change_source(self, label):
        (self.source / "references/guide.md").write_text(label, encoding="utf-8")

    def test_offline_install_and_repeat(self):
        self.run_install()
        receipt = self.target / install.RECEIPT
        original = receipt.stat().st_mtime_ns
        metadata = install.read_json(receipt)
        self.assertEqual(metadata["fingerprint"], install.fingerprint(install.inventory(self.target)))
        self.assertNotIn(str(self.root), str(metadata))
        record = install.read_json(self.cache / "runtime.json")
        self.assertEqual(record["client_skill_activation"], "unverified")
        self.assertEqual(record["skill"], str(self.target.resolve()))
        self.assertTrue((Path(record["demo"]) / "figure.svg").is_file())
        self.assertFalse(record["png"])
        summary = install.read_json(Path(record["share_check"]))
        self.assertEqual(summary["samples"]["annotate"], {"status": "not_compared"})
        self.assertEqual(summary["samples"]["cell"], {"status": "not_compared"})
        self.assertNotIn("安装 测试", str(summary))
        self.assertIn("复用", self.run_install())
        self.assertEqual(original, receipt.stat().st_mtime_ns)
        self.assertNotEqual(record["demo"], install.read_json(self.cache / "runtime.json")["demo"])
        self.assertEqual(list(self.dest.iterdir()), [self.target])

    def test_share_summary_omits_paths_and_free_text(self):
        marker = "personal-directory"
        info = {"python": "3.12.4", "packages": {"Pillow": "13.0.0", "resvg-py": marker},
                "workspace": marker, "render_asset_pairs": 216, "blender": {"path": marker}}
        proofs = {"cell": {"status": "different", "changed_pixels": 57, "reason": marker},
                  "annotate": {"status": "identical", "changed_pixels": 0, "actual": marker},
                  "custom": {"reason": marker}}
        edit = {"texts": 11, "protected_pixels": 45, "outside_changed_pixels": 0, "source": marker}
        summary = install.share_check(info, proofs, "prerender", edit)
        self.assertNotIn(marker, str(summary))
        self.assertEqual(summary["render_asset_pairs"], 216)
        self.assertEqual(summary["cell_source"], "prerender")
        self.assertEqual(summary["packages"], {"Pillow": "13.0.0", "resvg-py": None})
        self.assertEqual(summary["samples"]["cell"], {"status": "different", "changed_pixels": 57})
        self.assertEqual(summary["samples"]["annotate"]["outside_changed_pixels"], 0)
        self.assertEqual(summary["samples"]["annotate"]["protected_pixels"], 45)
        self.assertEqual(set(summary["samples"]), {"cell", "annotate"})

    def test_share_summary_never_converts_missing_data_to_pass(self):
        summary = install.share_check({"render_asset_pairs": False}, {"cell": {
            "status": "unexpected", "changed_pixels": "0"}}, "other-source", {})
        self.assertEqual(summary["cell_source"], "unknown")
        self.assertNotIn("render_asset_pairs", summary)
        for row in summary["samples"].values():
            self.assertEqual(row, {"status": "not_compared"})

    def test_upgrade_backups_and_two_rollbacks(self):
        self.run_install()
        guide = self.target / "references/guide.md"
        self.change_source("second")
        self.assertIn("--upgrade", self.run_install(ok=False))
        self.assertEqual(guide.read_text(), "Guide")
        self.run_install("--upgrade")
        self.change_source("third")
        self.run_install("--upgrade")
        self.assertEqual(guide.read_text(), "third")
        self.assertEqual(len(list(self.dest.rglob("SKILL.md"))), 1)
        self.run_install("--rollback")
        self.assertEqual(guide.read_text(), "second")
        self.run_install("--rollback")
        self.assertEqual(guide.read_text(), "Guide")
        self.run_install("--rollback", ok=False)

    def test_modified_and_unmanaged_content_protected(self):
        self.target.mkdir(parents=True)
        private = self.target / "notes.md"
        private.write_text("mine")
        self.run_install("--upgrade", ok=False)
        self.assertEqual(private.read_text(), "mine")
        self.assertFalse((self.target / "SKILL.md").exists())
        private.unlink()
        self.target.rmdir()
        self.run_install()
        private.write_text("new")
        self.assertIn("本地修改", self.run_install("--upgrade", ok=False))
        self.run_install("--rollback", ok=False)
        self.assertEqual(private.read_text(), "new")

    def test_failed_demo_restores_previous_version(self):
        self.run_install()
        before = install.inventory(self.target)
        self.entry.write_text(FIXTURE.replace('out.mkdir()', 'raise SystemExit(5)'), encoding="utf-8")
        self.assertIn("退出 5", self.run_install("--upgrade", ok=False))
        self.assertEqual(install.inventory(self.target), before)
        self.run_install("--rollback", ok=False)

    def test_incomplete_library_or_invalid_svg_rejected(self):
        image = self.source / "references/原图/2.png"
        data = image.read_bytes()
        image.write_bytes(b"truncated")
        self.assertIn("校验失败", self.run_install(ok=False))
        image.write_bytes(data)
        self.entry.write_text(FIXTURE.replace("<rect ", '<image href="external.png" '), encoding="utf-8")
        self.assertIn("外部资源", self.run_install(ok=False))
        self.assertFalse(self.target.exists())

    def test_untrusted_archive_paths_and_incomplete_pairs(self):
        archive = self.root / "renders.zip"
        for name in ["../escape.png", "assets/renders/x/../../evil.py", "assets/renders/x/test.png"]:
            with zipfile.ZipFile(archive, "w") as z:
                z.writestr(name, b"data")
            self.run_install("--renders-zip", archive, ok=False)
        self.assertFalse(self.target.exists())
        self.assertFalse(list(self.root.rglob("escape.png")))
        self.assertFalse(list(self.root.rglob("evil.py")))

    def make_archive(self, **changes):
        def chunk(kind, body):
            return (struct.pack(">I", len(body)) + kind + body +
                    struct.pack(">I", zlib.crc32(kind + body)))

        png = (install.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)) +
               chunk(b"IDAT", zlib.compress(b"\0\0\0\0\0")) + chunk(b"IEND", b""))
        archive = self.root / "renders.zip"
        with zipfile.ZipFile(archive, "w") as z:
            for view in ("standard", "isometric", "side"):
                key = f"assets/renders/pump/{view}"
                meta = {"device": "pump", "view": view, "width": 1, "height": 1,
                        "parts": [{"id": "rim"}], "sha256": install.digest(png)}
                if view == "side":
                    meta.update(changes)
                z.writestr(key + ".png", png)
                z.writestr(key + ".json", json.dumps(meta))
        return archive

    def test_mismatched_asset_metadata_is_rejected(self):
        for changes in ({"device": "other"}, {"view": "wrong"}, {"sha256": "0" * 64}, {"height": 2}):
            with self.subTest(changes=changes):
                archive = self.make_archive(**changes)
                self.assertIn("不符", self.run_install("--renders-zip", archive, ok=False))
                self.assertFalse(self.target.exists())

    def test_renders_zip_and_repeat_from_basic_source(self):
        archive = self.make_archive()
        self.run_install("--renders-zip", archive)
        self.assertIn("复用", self.run_install())
        self.assertEqual(install.check_renders(self.target, install.inventory(self.target)), 3)
        self.change_source("new release")
        self.assertIn("完整发布包", self.run_install("--upgrade", ok=False))

    def test_pre_installer_legacy_content_and_crlf(self):
        shutil.copytree(self.source, self.target)
        key = install.fingerprint(install.inventory(self.source))
        skill = self.target / "SKILL.md"
        skill.write_bytes(skill.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        self.change_source("new release")
        with mock.patch.dict(install.LEGACY, {key: "legacy-commit"}):
            self.run_install("--upgrade")
            self.assertIn("XRD-04", self.run_install("--rollback"))
            self.assertFalse((self.target / install.RECEIPT).exists())


class RoutingTests(unittest.TestCase):
    def test_deepseek_alternate_agents_home(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Path, "home", return_value=Path(tmp)):
            home = Path(tmp).resolve()
            config = {"DSH_AGENTS_HOME":str(home/"agents-custom"), "DSH_HOME":str(home/"dsh-custom")}
            with mock.patch.dict(os.environ, config, clear=True):
                shared = home/"agents-custom"/"skills"/install.NAME
                personal = home/"dsh-custom"/"skills"/install.NAME
                self.assertEqual(install.destination("deepseek", None), shared)
                self.assertEqual(install.destination("auto", None), shared)
                self.assertEqual(install.destination("codex", None), home/".agents"/"skills"/install.NAME)
                personal.mkdir(parents=True)
                self.assertEqual(install.destination("deepseek", None), personal)
                shared.mkdir(parents=True)
                with self.assertRaises(ValueError):
                    install.destination("deepseek", None)

    def test_client_roots_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(Path, "home", return_value=Path(tmp)):
            home = Path(tmp).resolve()
            shared = home / ".agents/skills" / install.NAME
            claude = home / ".claude/skills" / install.NAME
            for name in ("auto", "codex", "deepseek", "opencode"):
                self.assertEqual(install.destination(name, None), shared)
            self.assertEqual(install.destination("claude", None), claude)
            os.environ["CLAUDECODE"] = "1"
            self.assertEqual(install.destination("auto", None), claude)
            existing = home / ".codex/skills" / install.NAME
            existing.mkdir(parents=True)
            self.assertEqual(install.destination("codex", None), existing)
            shared.mkdir(parents=True)
            with self.assertRaises(ValueError):
                install.destination("codex", None)
            self.assertEqual(install.destination("codex", shared.parent), shared)
            with self.assertRaises(ValueError):
                install.destination("auto", shared)

    def test_offline_is_default_and_wheels_do_not_use_pypi(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(install, "usable", return_value=False), \
                mock.patch.object(install, "execute") as execute, contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            cache = Path(tmp)
            args = mock.Mock(online=False, wheel_dir=None)
            install.runtime(args, cache)
            execute.assert_not_called()
            args.wheel_dir = cache
            install.runtime(args, cache)
            command = execute.call_args.args[0]
            self.assertIn("--require-virtualenv", command)
            self.assertIn("--no-index", command)
            self.assertIn("--find-links", command)
            self.assertIn("--no-deps", command)
            self.assertIn("--only-binary=:all:", command)
            self.assertNotEqual(str(command[0]), sys.executable)

    def test_online_install_only_invokes_pip_in_cache_venv(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(install, "usable", side_effect=[False, False, True]), \
                mock.patch.object(install, "execute") as execute, contextlib.redirect_stdout(io.StringIO()):
            cache = Path(tmp)
            python = install.runtime(mock.Mock(online=True, wheel_dir=None), cache)
            self.assertIn(cache / "venvs", python.parents)
            self.assertEqual(execute.call_count, 2)
            create, pip = (call.args[0] for call in execute.call_args_list)
            self.assertIn("venv", create)
            self.assertEqual(pip[0], python)
            self.assertIn("--require-virtualenv", pip)
            self.assertNotIn("--no-index", pip)

    def test_subprocess_timeout_is_finite(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("doctor", 2)) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                install.execute(["doctor"], 2, cwd=Path.cwd())
            self.assertEqual(run.call_args.kwargs["timeout"], 2)


if __name__ == "__main__":
    unittest.main()
