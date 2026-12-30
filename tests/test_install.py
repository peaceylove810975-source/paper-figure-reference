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
        module = b"\x00asm\x01\x00\x00\x00"
        baseline = install.SOURCE / install.STUDIO_30
        legacy = source / install.STUDIO_30
        legacy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(baseline, legacy)
        for name in install.STUDIO_FILES | install.STUDIO_31:
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if name == install.STUDIO_WASM:
                path.write_bytes(module)
            elif name == "scripts/studio_cpu.py":
                path.write_text(f'WASM_SHA256 = "{install.digest(module)}"\n'
                                f'LEGACY_SHA256 = "{install.STUDIO_30_SHA}"\n', encoding="utf-8")
            else:
                path.write_text("{}" if name.endswith(".json") else "# fixture", encoding="utf-8")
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
        self.assertEqual(record["studio_cpu"], "unavailable")
        self.assertNotIn("studio_demo", record)
        summary = install.read_json(Path(record["share_check"]))
        self.assertEqual(summary["samples"]["annotate"], {"status": "not_compared"})
        self.assertEqual(summary["samples"]["cell"], {"status": "not_compared"})
        self.assertNotIn("安装 测试", str(summary))
        self.assertIn("复用", self.run_install())
        self.assertEqual(original, receipt.stat().st_mtime_ns)
        self.assertNotEqual(record["demo"], install.read_json(self.cache / "runtime.json")["demo"])
        self.assertEqual(list(self.dest.iterdir()), [self.target])

    def test_projection_matches_archive_rules_without_removing_drawing_docs(self):
        import editions
        links = "[图](原图/0.png) [模板](装置绘图/模板/cutaway.svg) [失效](absent.md)"
        self.change_source(links)
        gallery = self.source / "assets/gallery"
        gallery.mkdir()
        (gallery / "annotate.png").write_bytes(install.PNG)
        (gallery / "cell.png").write_bytes(install.PNG)
        projected = install.inventory(self.source, project_draw=True)
        self.assertIn("assets/gallery/annotate.png", projected)
        self.assertNotIn("assets/gallery/cell.png", projected)
        self.assertNotIn("references/案例索引.jsonl", projected)
        self.assertNotIn("references/原图/0.png", projected)
        self.assertIn(install.STUDIO_30, projected)
        self.assertIn(install.STUDIO_WASM, projected)
        self.assertEqual(projected[editions.MARKER], install.digest(editions.marker(install.VERSION)))
        stage = self.root / "draw"
        key, count = install.prepare(stage, projected, None, project_draw=True)
        self.assertEqual((key, count), (install.fingerprint(projected), 0))
        self.assertEqual(install.inventory(stage), projected)
        text = (stage / "references/guide.md").read_text(encoding="utf8")
        self.assertEqual(text, "图（仅完整版） [模板](装置绘图/模板/cutaway.svg) [失效](absent.md)")

    def test_draw_upgrades_to_full_and_rollback_restores_edition(self):
        from editions import MARKER
        # File movement only. The fixture has no CPU and cannot pass the real drawing self-test.
        with mock.patch.object(install, "check_draw"), mock.patch.object(install, "verify_demo"):
            self.run_install("--edition", "draw")
            draw = install.inventory(self.target)
            self.assertIn(MARKER, draw)
            self.assertNotIn("references/案例索引.jsonl", draw)
            self.assertIn("--upgrade", self.run_install("--edition", "full", ok=False))
            self.run_install("--edition", "full", "--upgrade")
            full = install.inventory(self.target)
            self.assertNotIn(MARKER, full)
            self.assertIn("references/案例索引.jsonl", full)
            self.assertIn("禁止", self.run_install("--edition", "draw", "--upgrade", ok=False))
            self.assertEqual(install.inventory(self.target), full)
            self.run_install("--rollback")
            self.assertEqual(install.inventory(self.target), draw)

    def test_draw_marker_does_not_hide_missing_components_or_grant_full(self):
        from editions import marker, MARKER
        (self.source / MARKER).write_bytes(marker(install.VERSION))
        self.assertIn("补齐", self.run_install("--edition", "full", ok=False))
        self.assertIn("轻量绘图组件", self.run_install(ok=False))
        self.assertIn("--renders-zip", self.run_install("--renders-zip", self.make_archive(), ok=False))
        self.assertFalse(self.target.exists())

    def test_real_cpu_requirement_is_fatal_for_an_svg_only_environment(self):
        log = self.run_install("--require-cpu", ok=False)
        self.assertIn("CPU", log)
        self.assertIn("--wheel-dir", log)
        self.assertIn("--online", log)
        self.assertFalse(self.target.exists())
        self.assertFalse((self.cache / "runtime.json").exists())
        report = next((self.cache / "runs").glob("*/doctor.json"))
        self.assertTrue(install.read_json(report)["write_readback"])

    def test_unknown_receipt_version_never_downgrades_or_changes_files(self):
        self.run_install()
        before = install.inventory(self.target)
        receipt = self.target / install.RECEIPT
        info = install.read_json(receipt)
        for version in ("9.9.9", "1.0.0", "unknown"):
            with self.subTest(version=version):
                install.save_json(receipt, {**info, "version": version})
                self.assertIn("不受此安装器支持", self.run_install("--upgrade", ok=False))
                self.assertEqual(before, install.inventory(self.target))
                self.assertEqual(install.read_json(receipt)["version"], version)

    def test_unmanaged_30_rollback_uses_only_the_original_cpu_module(self):
        shutil.copytree(self.source, self.target)
        (self.target / install.STUDIO_30).unlink()
        for name in install.STUDIO_31:
            (self.target / name).unlink()
        cpu = self.target / "scripts/studio_cpu.py"
        cpu.write_text(cpu.read_text(encoding="utf8").splitlines()[0] + "\n", encoding="utf8")
        old = install.inventory(self.target)
        with mock.patch.dict(install.PREVIOUS, {install.fingerprint(old): "3.0.0"}):
            self.assertIn("3.0.0", self.run_install("--upgrade"))
            self.assertTrue((self.target / install.STUDIO_30).is_file())
            self.run_install("--rollback")
            self.assertEqual(old, install.inventory(self.target))
            result = install.read_json(self.cache / "runtime.json")
            self.assertEqual(result["version"], "3.0.0")
            self.assertEqual(result["studio_cpu"], "unavailable")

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
        self.assertEqual(summary["packages"], {"Pillow": "13.0.0", "resvg-py": None, "wasmtime": None})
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

    def test_unmanaged_23_upgrade_and_rollback_does_not_require_30_assets(self):
        shutil.copytree(self.source, self.target)
        for name in install.STUDIO_FILES:
            (self.target / name).unlink()
        old = install.inventory(self.target)
        with mock.patch.dict(install.PREVIOUS, {install.fingerprint(old): "2.3.0"}):
            self.assertIn("2.3.0", self.run_install("--upgrade"))
            self.assertTrue((self.target / install.STUDIO_WASM).is_file())
            self.run_install("--rollback")
            self.assertEqual(old, install.inventory(self.target))
            record = install.read_json(self.cache / "runtime.json")
            self.assertEqual(record["version"], "2.3.0")
            self.assertNotIn("studio_cpu", record)
            self.assertEqual(install.read_json(Path(record["share_check"]))["version"], "2.3.0")

    def test_missing_or_damaged_cpu_module_and_extra_binary_refused(self):
        module = self.source / install.STUDIO_WASM
        data = module.read_bytes()
        module.unlink()
        self.assertIn("缺少", self.run_install(ok=False))
        module.write_bytes(data + b"trailing")
        self.assertIn("SHA-256", self.run_install(ok=False))
        module.write_bytes(data)
        legacy = self.source / install.STUDIO_30
        original = legacy.read_bytes()
        legacy.write_bytes(original + b"trailing")
        self.assertIn("回放内核", self.run_install(ok=False))
        legacy.write_bytes(original)
        for name in ("other.wasm", "other.dll", "assets/cpu/unexpected.txt"):
            path = self.source / name
            path.write_bytes(data)
            self.assertIn("额外", self.run_install(ok=False))
            path.unlink()
        self.assertFalse(self.target.exists())

    def test_cpu_self_test_requires_generated_mesh_and_verified_bundle(self):
        demo = self.root / "studio-test"
        demo.mkdir()
        data = {"route": "studio_cpu", "source": "mesh_cpu", "status": "generated_pending_review",
                "automatic": "pass", "mesh": True, "model": False, "png": True,
                "metrics": {"triangles": 42}}
        install.save_json(demo / "auto.json", data)
        install.save_json(demo / "blueprint.json", {"fixture": True})
        key = install.digest(b'{"fixture":true}')
        install.save_json(demo / "quality.json", {"geometry": {"blueprint_sha256": key, "triangles": 42}})
        for name in ("model.png", "figure.png"):
            (demo / name).write_bytes(install.PNG + struct.pack(">I4sII", 13, b"IHDR", 32, 32))
        (demo / "figure.svg").write_text("<svg><rect/></svg>", encoding="utf-8")
        vertices = struct.pack("<9f", 0, 0, 0, 1, 0, 0, 0, 1, 0)
        binary = vertices + struct.pack("<III", 0, 1, 2) * 42
        gltf = {"asset": {"version": "2.0"}, "buffers": [{"byteLength": len(binary)}],
                "extras": {"blueprint_sha256": key},
                "meshes": [{"primitives": [{"indices": 0, "attributes": {"POSITION": 1}}]}],
                "bufferViews": [{"buffer": 0, "byteLength": 42*3*4, "byteOffset": len(vertices)},
                                {"buffer": 0, "byteLength": len(vertices)}],
                "accessors": [{"count": 42 * 3, "type": "SCALAR", "componentType": 5125, "bufferView": 0},
                              {"count": 3, "type": "VEC3", "componentType": 5126, "bufferView": 1}]}
        encoded = json.dumps(gltf).encode("utf8")
        encoded += b" " * (-len(encoded) % 4)
        header = struct.pack("<4sIII4s", b"glTF", 2, 28 + len(encoded) + len(binary), len(encoded), b"JSON")
        (demo / "model.glb").write_bytes(header + encoded + struct.pack("<I4s", len(binary), b"BIN\0") + binary)

        def check(automatic="pass"):
            checked = json.dumps({"status": "pending", "automatic": automatic})
            with mock.patch.object(install, "execute", side_effect=["", checked]) as run:
                count = install.verify_studio(["figure.py"], self.source, demo, {})
                generate, reread = run.call_args_list
                self.assertIn("--no-blender", generate.args[0])
                self.assertIn("--draft", generate.args[0])
                self.assertEqual(reread.args[0][-3:], ["check", "--bundle", demo])
                self.assertEqual(reread.kwargs["expected"], 2)
                return count

        self.assertEqual(check(), 42)
        with self.assertRaisesRegex(ValueError, "自动复核"):
            check("fail")
        for wrong in ({"source": "prerender"}, {"mesh": False}, {"metrics": {"triangles": False}}):
            install.save_json(demo / "auto.json", {**data, **wrong})
            with self.assertRaisesRegex(ValueError, "网格模型"):
                check()
        install.save_json(demo / "auto.json", {**data, "metrics": {"triangles": 99}})
        with self.assertRaisesRegex(ValueError, "三角形数"):
            check()
        install.save_json(demo / "auto.json", data)
        glb = demo / "model.glb"
        valid = glb.read_bytes()
        glb.write_bytes(valid.replace(key.encode(), b"0"*64))
        with self.assertRaisesRegex(ValueError, "蓝图摘要"):
            check()
        glb.write_bytes(valid[:-len(binary)] + bytes(len(binary)))
        with self.assertRaisesRegex(ValueError, "面积"):
            check()
        glb.write_bytes(valid[:-4] + struct.pack("<I", 3))
        with self.assertRaisesRegex(ValueError, "顶点范围"):
            check()
        (demo / "model.glb").write_bytes(b"empty")
        with self.assertRaisesRegex(ValueError, "GLB"):
            check()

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
    def test_kernel_retry_preserves_first_diagnosis_and_skips_missing_dependencies(self):
        initial = {"write_readback": True, "bundled_cjk": True, "packages": {"wasmtime": "51.0.0"},
                   "available": {"compose_png": True, "studio_cpu": False}}
        ready = {**initial, "available": {"compose_png": True, "studio_cpu": True}}
        missing = {**initial, "packages": {"wasmtime": None}}
        for first, last, count in ((initial, ready, 2), (initial, initial, 2),
                                   (missing, missing, 1), (ready, ready, 1)):
            with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), \
                    mock.patch.object(install, "execute", side_effect=[json.dumps(first), json.dumps(last)]) as run:
                folder = Path(tmp)
                result = install.diagnose(["figure.py"], folder, folder, {}, install.VERSION, True)
                self.assertEqual(result, last)
                self.assertEqual(run.call_count, count)
                self.assertTrue(all("--verify-assets" in call.args[0] for call in run.call_args_list))
                path = folder / "doctor-initial.json"
                self.assertEqual(path.exists(), count == 2)
                if path.exists():
                    self.assertEqual(install.read_json(path), first)

    def test_deepseek_alternate_agents_home(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(Path, "home", return_value=Path(tmp)):
            home = Path(tmp).resolve()
            config = {"DSH_AGENTS_HOME":str(home/"agents-custom"), "DSH_HOME":str(home/"dsh-custom")}
            with mock.patch.dict(os.environ, config, clear=True):
                shared = home/"agents-custom"/"skills"/install.NAME
                personal = home/"dsh-custom"/"skills"/install.NAME
                self.assertEqual(install.destination("deepseek", None), shared)
                self.assertEqual(install.destination("auto", None), shared)
                self.assertEqual(install.destination("codex", None), home/".codex"/"skills"/install.NAME)
                personal.mkdir(parents=True)
                self.assertEqual(install.destination("deepseek", None), personal)
                shared.mkdir(parents=True)
                with self.assertRaises(ValueError):
                    install.destination("deepseek", None)

    def test_codex_first_install_and_existing_shared(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(Path, "home", return_value=Path(tmp)):
            home = Path(tmp).resolve()
            shared = home / ".agents/skills" / install.NAME
            os.environ["CODEX_THREAD_ID"] = "test"
            self.assertEqual(install.destination("auto", None), home/".codex"/"skills"/install.NAME)
            del os.environ["CODEX_THREAD_ID"]
            custom = home / "other" / "codex"
            os.environ["CODEX_HOME"] = str(custom)
            self.assertEqual(install.destination("auto", None), custom/"skills"/install.NAME)
            os.environ["DSH_HOME"] = str(home/".dsh")
            self.assertEqual(install.destination("auto", None), shared)
            shared.mkdir(parents=True)
            self.assertEqual(install.destination("codex", None), shared)
            (custom/"skills"/install.NAME).mkdir(parents=True)
            with self.assertRaises(ValueError):
                install.destination("codex", None)

    def test_client_roots_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, {}, clear=True), \
                mock.patch.object(Path, "home", return_value=Path(tmp)):
            home = Path(tmp).resolve()
            shared = home / ".agents/skills" / install.NAME
            claude = home / ".claude/skills" / install.NAME
            for name in ("auto", "deepseek", "opencode"):
                self.assertEqual(install.destination(name, None), shared)
            self.assertEqual(install.destination("codex", None), home/".codex"/"skills"/install.NAME)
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
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(install, "capabilities", return_value=set()), \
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
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(install, "capabilities", side_effect=[set(), set(), set(install.PACKAGES)]), \
                mock.patch.object(install, "execute") as execute, contextlib.redirect_stdout(io.StringIO()):
            cache = Path(tmp)
            python = install.runtime(mock.Mock(online=True, wheel_dir=None), cache)
            self.assertIn(cache / "venvs", python.parents)
            self.assertEqual(execute.call_count, 4)
            create, *calls = (call.args[0] for call in execute.call_args_list)
            self.assertIn("venv", create)
            for pip in calls:
                self.assertEqual(pip[0], python)
                self.assertIn("--require-virtualenv", pip)
                self.assertNotIn("--no-index", pip)
                self.assertIn("--only-binary=:all:", pip)
            self.assertIn("wasmtime==51.0.0", calls[-1])

    def test_offline_image_only_wheels_do_not_disable_annotation(self):
        image = set(install.PACKAGES[:2])
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(install, "capabilities", side_effect=[set(), set(), image]), \
                mock.patch.object(install, "execute", side_effect=["", "", ""]) as execute, \
                contextlib.redirect_stdout(io.StringIO()) as log:
            cache = Path(tmp)
            python = install.runtime(mock.Mock(online=False, wheel_dir=cache), cache)
            self.assertIn(cache / "venvs", python.parents)
            self.assertIn("wasmtime", log.getvalue())
            self.assertEqual(execute.call_count, 3)
            for call in execute.call_args_list[1:]:
                self.assertIn("--no-index", call.args[0])
                self.assertEqual(call.kwargs["env"]["PIP_CONFIG_FILE"], os.devnull)

    def test_broken_cpu_wheel_leaves_image_environment_available(self):
        image = set(install.PACKAGES[:2])
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(install, "capabilities", side_effect=[set(), set(), image]), \
                mock.patch.object(install, "execute", side_effect=["", "", "", ValueError("bad wheel")]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()) as log:
            cache = Path(tmp)
            (cache / "wasmtime-51.0.0-broken.whl").touch()
            python = install.runtime(mock.Mock(online=False, wheel_dir=cache), cache)
            self.assertIn(cache / "venvs", python.parents)
            self.assertIn("bad wheel", log.getvalue())

    def test_offline_preserves_previous_private_environment(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(install, "execute") as execute:
            cache = Path(tmp)
            tag = f"py{sys.version_info.major}{sys.version_info.minor}-2.3.0"
            old = cache / "venvs" / tag
            old.mkdir(parents=True)
            (old / "pyvenv.cfg").write_text("home = example\n")
            with mock.patch.object(install, "capabilities", side_effect=[set(), set(), set(install.PACKAGES[:2])]):
                python = install.runtime(mock.Mock(online=False, wheel_dir=None), cache)
            self.assertIn(old, python.parents)
            execute.assert_not_called()

    def test_rollback_prefers_working_30_cache_without_modifying_it(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(install, "execute") as execute:
            cache = Path(tmp)
            old = cache / "venvs" / f"py{sys.version_info.major}{sys.version_info.minor}-3.0.0"
            old.mkdir(parents=True)
            (old / "pyvenv.cfg").write_text("home = example\n")
            args = mock.Mock(online=True, wheel_dir=None)
            with mock.patch.object(install, "capabilities", return_value=set(install.PACKAGES)) as probe:
                python = install.runtime(args, cache, "3.0.0")
            self.assertIn(old, python.parents)
            self.assertEqual(probe.call_count, 1)
            execute.assert_not_called()

    def test_interrupted_cache_without_pip_is_repaired_offline(self):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(install, "execute") as execute, \
                contextlib.redirect_stdout(io.StringIO()):
            cache = Path(tmp)
            tag = f"py{sys.version_info.major}{sys.version_info.minor}-{install.VERSION}"
            venv = cache / "venvs" / tag
            python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            python.parent.mkdir(parents=True)
            python.touch()
            (venv / "pyvenv.cfg").write_text("home = example\n")
            args = mock.Mock(online=False, wheel_dir=cache)
            with mock.patch.object(install, "capabilities", side_effect=[set(), set(), set(install.PACKAGES[:2])]):
                result = install.runtime(args, cache)
            self.assertEqual(result, python)
            bootstrap, *pip = execute.call_args_list
            self.assertEqual(bootstrap.args[0][0], python)
            self.assertIn("ensurepip", bootstrap.args[0])
            self.assertEqual(len(pip), 2)
            for call in pip:
                self.assertIn("--no-index", call.args[0])

    def test_stale_bootstrap_stops_before_touching_target(self):
        with mock.patch.object(install, "BOOTSTRAP_VERSION", "3.0.0"), \
                mock.patch.object(install, "install") as action, contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(install.main(["--offline"]), 1)
            self.assertIn("版本不一致", err.getvalue())
            action.assert_not_called()

    def test_subprocess_timeout_is_finite(self):
        with mock.patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired("doctor", 2)) as run:
            with self.assertRaises(subprocess.TimeoutExpired):
                install.execute(["doctor"], 2, cwd=Path.cwd())
            self.assertEqual(run.call_args.kwargs["timeout"], 2)


if __name__ == "__main__":
    unittest.main()
