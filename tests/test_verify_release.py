"""Offline regression tests. All writable fixtures live under a temporary directory."""
from pathlib import Path
import json
import struct
import sys
import tempfile
import unittest
import zipfile
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import verify_release as vr

SKILL = ROOT / "skills" / vr.NAME
CATALOG = (SKILL / "scripts/device_catalog.py").read_text("utf-8-sig")

# A complete WebAssembly module exporting a no-op function with no imports.
MODULE = (b"\0asm\x01\0\0\0" + b"\x01\x04\x01\x60\0\0" + b"\x03\x02\x01\0"
          + b"\x07\x05\x01\x01f\0\0" + b"\x0a\x04\x01\x02\0\x0b")


def png(number=1):
    def chunk(tag, data):
        return (struct.pack(">I", len(data)) + tag + data
                + struct.pack(">I", zlib.crc32(tag + data)))
    header = struct.pack(">IIBBBBB", 2, 1, 8, 6, 0, 0, 0)
    pixels = bytes([0, number, 0, 0, 255, 0, 0, 0, 0])
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(pixels)) + chunk(b"IEND", b""))


def pair(device="stirred", view="standard", number=1):
    image = png(number)
    metadata = {"device": device, "view": view, "width": 2, "height": 1, "sha256": vr.sha(image),
                "parts": [{"id": "wall", "label": "外壁", "anchor_px": [0, 0], "visibility": "visible"},
                          {"id": "inner", "label": "内层", "anchor_px": None, "visibility": "hidden"}]}
    return image, metadata


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.tmp = Path(temp.name)
        self.skill = self.tmp / "skills" / vr.NAME
        self.skill.mkdir(parents=True)
        (self.skill / "SKILL.md").write_text("---\nname: paper-figure-reference\n---\n", "utf-8")

    def put(self, filename, data):
        path = self.skill / filename
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def indexed(self, path=None, source_only=False):
        audit = vr.Audit(source_only)
        audit.index(path or self.skill)
        if audit.archive:
            self.addCleanup(audit.archive.close)
        audit.inspect()
        return audit

    def test_reviewed_library_and_local_links(self):
        result = vr.Audit(source_only=True).run(SKILL)
        self.assertTrue(result["ok"], result["errors"][:5])
        counts = result["counts"]
        self.assertEqual(counts["legacy_images"], 191)
        self.assertEqual(counts["images"], 191 + counts["new_images"])
        self.assertEqual(counts["images"], 712)
        self.assertEqual(counts["papers"], 67664)
        self.assertEqual((counts["studio_modules"], counts["studio_imports"]), (1, 0))
        self.assertGreaterEqual(counts["blueprints"], 1)
        self.assertEqual((counts["fields"], counts["subfields"]), (26, 252))
        self.assertGreater(counts["illustrated_subfields"], 200)
        self.assertEqual(result["counts"]["devices"], 60)
        self.assertEqual(result["counts"]["priority"], 12)
        self.assertEqual(result["licences"], {"CC BY 4.0": 153 + counts["new_images"], "CC BY 3.0": 21, "CC BY-NC-ND 4.0": 17})
        self.assertGreater(result["counts"]["links"], 1000)

    def test_marker_is_explicit_and_never_silently_relaxes_full(self):
        full = vr.Audit(edition="draw").run(self.skill)
        self.assertFalse(full["ok"])
        self.assertEqual(full["edition"], "full")
        self.assertIn("selected edition", full["errors"][0])
        marker = {"schema": 1, "version": vr.VERSION, "name": vr.NAME, "edition": "draw"}
        self.put(vr.DRAW_MARKER, json.dumps(marker))
        mismatch = vr.Audit(edition="full").run(self.skill)
        self.assertFalse(mismatch["ok"])
        self.assertEqual(mismatch["edition"], "draw")
        self.assertIn("selected edition", mismatch["errors"][0])
        self.put("scripts/device_catalog.py", CATALOG)
        self.put(vr.RENDERS + "stirred/standard.png", png())
        self.put(vr.LIBRARY, "{}")
        result = vr.Audit(edition="draw").run(self.skill)
        self.assertFalse(result["ok"])
        self.assertEqual(result["counts"]["papers"], 0)
        self.assertEqual(result["counts"]["devices"], 60)
        self.assertEqual(sum("full-only" in e for e in result["errors"]), 2)
        self.assertTrue(any("annotate-source.png" in e for e in result["errors"]))
        self.assertTrue(any(vr.STUDIO_30 in e for e in result["errors"]))
        self.assertFalse(any("missing 216" in e for e in result["errors"]))
        for invalid in ({"schema": True}, {"edition": "full"}, {"version": "3.0.0"}, {"extra": 0}):
            with self.subTest(invalid=invalid):
                self.put(vr.DRAW_MARKER, json.dumps({**marker, **invalid}))
                self.assertTrue(any(vr.DRAW_MARKER in e for e in self.indexed().errors))

    def test_release_selection_matches_independent_resource_policy(self):
        sys.path.insert(0, str(ROOT))
        try:
            import editions
            for path in vr.REQUIRED | vr.EXAMPLES | vr.REFERENCE_ART | {
                "references/原图/PFD-01.jpg", "references/学科文献/文献/12.jsonl",
                "references/装置绘图/设备素材/pump.svg", "assets/renders/stirred/standard.png",
                "examples/paired/sample.png", "examples/flow/sample.json", "assets/cpu/studio-3.0.wasm",
            }:
                self.assertEqual(editions.keep_skill(path), not vr.only_full(path), path)
        finally:
            sys.path.pop(0)

    def test_paired_examples_require_matching_distinct_images_and_dimensions(self):
        first, second = png(1), png(2)
        self.put("examples/paired/front.png", first)
        self.put("examples/paired/side.png", second)
        file = "examples/paired/observations.json"
        record = {"observations": 1, "parts": [{"id": "pivot"}],
                  "reference": {"size_px": [2, 1], "source_sha256": vr.sha(first)},
                  "side": {"reference": {"size_px": [2, 1], "source_sha256": vr.sha(second)}}}
        self.put(file, json.dumps(record))
        audit = self.indexed()
        audit.paired()
        self.assertEqual(audit.counts["paired_views"], 2)
        record["reference"]["size_px"] = [1, 2]
        self.put(file, json.dumps(record))
        with self.assertRaisesRegex(ValueError, "dimensions"):
            self.indexed().paired()
        record["reference"]["size_px"] = [2, 1]
        self.put(file, json.dumps(record))
        self.put("examples/paired/side.png", first)
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.indexed().paired()
        record["side"]["reference"]["source_sha256"] = vr.sha(first)
        self.put(file, json.dumps(record))
        with self.assertRaisesRegex(ValueError, "checksum"):
            self.indexed().paired()

    def test_wasm_header_sections_and_import_rejection(self):
        vr.check_wasm(MODULE)
        imported = MODULE[:14] + b"\x02\x07\x01\x01m\x01f\0\0" + MODULE[14:]
        with self.assertRaisesRegex(ValueError, "imports"):
            vr.check_wasm(imported)
        for binary in (b"wrong", MODULE[:8], MODULE[:-1], MODULE + b"\0\x80",
                       MODULE + b"\0\xff\xff\xff\xff\x10", MODULE + b"\x01\x00"):
            with self.subTest(binary=binary), self.assertRaises(ValueError):
                vr.check_wasm(binary)

    def studio_fixture(self):
        source = "void fixture(void) {}\n"
        for name in vr.PACKAGE_CORE:
            path = self.tmp / name
            path.parent.mkdir(parents=True, exist_ok=True)
            text = f'VERSION = "{vr.VERSION}"\n'
            if name == "VERSION":
                text = vr.VERSION + "\n"
            elif name == vr.STUDIO_SOURCE:
                text = source
            elif name == "requirements.txt":
                text = (ROOT / name).read_text(encoding="utf-8")
            path.write_bytes(text.encode())
        for name in vr.STUDIO_FILES:
            if name == vr.STUDIO_WASM:
                self.put(name, MODULE)
            elif name == vr.STUDIO_CODE:
                self.put(name, (f'WASM_SHA256 = "{vr.sha(MODULE)}"\nC_SHA256 = "{vr.sha(source.encode())}"\n'
                                'raise AssertionError("must never execute")\n'))
            elif name.endswith(".json"):
                self.put(name, json.dumps({"blueprint": 1, "unit": "relative", "evidence": "Test fixture",
                                           "parts": [{"id": "sample"}]}))
            else:
                self.put(name, "# fixture")

    def test_studio_verifies_hash_pins_source_and_versions_without_imports(self):
        self.studio_fixture()
        audit = self.indexed(self.tmp)
        audit.studio()
        self.assertEqual(audit.counts["studio_sources"], 1)
        self.assertEqual(audit.counts["studio_modules"], 1)
        self.assertEqual(audit.counts["blueprints"], 2)
        for path, data, error in ((self.skill / vr.STUDIO_WASM, MODULE + b"\0", "checksum"),
                                  (self.tmp / vr.STUDIO_SOURCE, b"/* modified */", "checksum"),
                                  (self.tmp / "get_skill.py", b'VERSION="2.3.0"', "version"),
                                  (self.tmp / "requirements.txt", b"Pillow==13.0.0", "runtime")):
            with self.subTest(path=path.name):
                saved = path.read_bytes()
                path.write_bytes(data)
                with self.assertRaisesRegex(ValueError, error):
                    self.indexed(self.tmp).studio()
                path.write_bytes(saved)
        # Installed skills only carry the verified module, not the build toolchain.
        installed = self.indexed()
        installed.studio()
        self.assertIn("studio_modules", installed.counts)
        self.assertNotIn("studio_sources", installed.counts)

    def test_studio_rejects_other_binaries_and_non_blueprints(self):
        self.studio_fixture()
        for name in ("assets/cpu/other.wasm", "scripts/studio.dll", "examples/blueprints/hidden.png",
                     "examples/blueprints/nested/file.json"):
            self.put(name, MODULE)
        self.put("examples/blueprints/new-public.json", "{}")
        audit = self.indexed()
        summary = "\n".join(audit.errors)
        for name in ("other.wasm", "studio.dll", "hidden.png", "nested/file.json"):
            self.assertIn(name, summary)
        self.assertNotIn("new-public.json", summary)
        self.put("examples/blueprints/new-public.json", "[]")
        with self.assertRaisesRegex(ValueError, "blueprint"):
            self.indexed().studio()

    def test_corrupt_reference_and_missing_licence(self):
        lines = (SKILL / vr.LIBRARY).read_text("utf-8-sig").splitlines()
        rows = [json.loads(line) for line in lines[:2]]
        for row in rows:
            for field in ("preview", "guide"):
                filename = "references/" + row[field]
                self.put(filename, (SKILL / filename).read_bytes())
        self.put("references/" + rows[0]["preview"], b"damaged")
        del rows[1]["licence"]
        self.put(vr.LIBRARY, "\n".join(json.dumps(r) for r in rows))
        result = vr.Audit(source_only=True).run(self.skill)
        for line in (1, 2):
            self.assertTrue(any(f"{vr.LIBRARY}:{line}:" in e for e in result["errors"]))

    def test_catalog_must_be_literal_and_is_never_executed(self):
        ids, priority = vr.catalog(CATALOG + "\nraise AssertionError('must not execute')\n")
        self.assertEqual((len(ids), len(priority)), (60, 12))
        with self.assertRaises(ValueError):
            vr.catalog(CATALOG + "\nPRIORITY = set()\n")
        with self.assertRaises(ValueError):
            vr.catalog(CATALOG.replace("fixed_bed:", "invented:", 1))

    def test_all_216_pairs_in_release_zip(self):
        bundle = self.tmp / "fixture.zip"
        prefix = f"{vr.NAME}/skills/{vr.NAME}/"
        ids, priority = vr.catalog(CATALOG)
        number = 0
        with zipfile.ZipFile(bundle, "w") as archive:
            archive.writestr(prefix + "SKILL.md", (self.skill / "SKILL.md").read_bytes())
            archive.writestr(prefix + "scripts/device_catalog.py", CATALOG)
            for device in ids:
                for view in vr.BASE_VIEWS + (vr.EXTRA_VIEWS if device in priority else ()):
                    number += 1
                    image, metadata = pair(device, view, number)
                    stem = f"{prefix}{vr.RENDERS}{device}/{view}"
                    archive.writestr(stem + ".png", image)
                    archive.writestr(stem + ".json", json.dumps(metadata))
        audit = self.indexed(bundle)
        audit.renders()
        self.assertEqual(audit.counts["renders"], 216)
        self.assertFalse(any(vr.RENDERS in e for e in audit.errors))

    def test_source_mode_tolerates_absence_but_not_half_pairs(self):
        self.put("scripts/device_catalog.py", CATALOG)
        source = self.indexed(self.tmp, True)
        source.renders()
        self.assertFalse(any(vr.RENDERS in e for e in source.errors))
        strict = self.indexed()
        strict.renders()
        self.assertTrue(any("missing 216" in e for e in strict.errors))
        self.put(vr.RENDERS + "stirred/standard.png", png())
        partial = self.indexed(source_only=True)
        partial.renders()
        self.assertTrue(any("missing 1 PNG" in e for e in partial.errors))

    def test_invalid_render_dimensions_identity_hash_anchors_and_crc(self):
        image, metadata = pair()
        stem = vr.RENDERS + "stirred/standard"
        self.put(stem + ".png", image)
        self.put(stem + ".json", json.dumps(metadata))
        audit = self.indexed()
        for changes in ({"width": 3}, {"view": "side"}, {"device": "other"},
                        {"device_id": "other"}, {"png_sha256": "f" * 64},
                        {"sha256": "f" * 64}, {"parts": []},
                        {"bounds_px": [-1, 0, 2, 1]}, {"bounds_px": [0, 0, 2, 2]},
                        {"bounds_px": [1, 0, 1, 1]}, {"bounds_px": [False, 0, 2, 1]},
                        {"parts": [metadata["parts"][0], metadata["parts"][0]]},
                        {"parts": [{**metadata["parts"][0], "anchor_px": [2, 0]}]},
                        {"parts": [{**metadata["parts"][0], "anchor_px": None}]}):
            with self.subTest(changes=changes):
                audit.texts[stem + ".json"] = json.dumps({**metadata, **changes})
                with self.assertRaises(ValueError):
                    audit.render(stem, "stirred", "standard")
        for invalid in (image[:-1], image + b"trailing", image[:20] + b"x" + image[21:]):
            with self.assertRaises(ValueError):
                vr.check_png(invalid, 2, 1)

    def test_streamed_png_validates_filters_across_blocks_and_exact_output_size(self):
        def chunk(tag, data):
            return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

        width, height = 1007, 180
        header = struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0)
        row = b"\x04" + bytes(width * 4)

        def verify(raw):
            image = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            image += chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
            vr.check_png(image, width, height)

        data = row * height
        verify(data)
        for malformed in (data[:-1], data + b"\0", data[:-len(row)] + b"\x05" + row[1:]):
            with self.assertRaises(ValueError):
                verify(malformed)

    def test_aliases_and_offscreen_unconfirmed_parts(self):
        image, metadata = pair()
        metadata["device_id"] = metadata.pop("device")
        metadata["png_sha256"] = metadata.pop("sha256")
        metadata["parts"][1].update(visibility="unconfirmed", anchor_px=[-3, 5], in_frame=False)
        stem = vr.RENDERS + "stirred/standard"
        self.put(stem + ".png", image)
        self.put(stem + ".json", json.dumps(metadata))
        audit = self.indexed()
        audit.render(stem, "stirred", "standard")
        self.assertEqual(audit.counts["renders"], 1)

    def test_bad_links_private_paths_credentials_and_unexpected_files(self):
        self.put("references/link.md", "[bad](../absent.md)")
        self.put("references/local.md", "C:" + "/Users/" + "example-account/document.txt")
        self.put("references/token.md", "ghp_" + "q" * 36)
        self.put("scripts/debug.exe", b"unexpected")
        self.put("references/.env", b"ignored?")
        self.put("scripts/__pycache__/module.pyc", b"cache")
        audit = self.indexed()
        summary = "\n".join(audit.errors)
        for filename in ("link.md", "local.md", "token.md", "debug.exe", ".env"):
            self.assertIn(filename, summary)
        for text in ("example-account", "q" * 36, "module.pyc"):
            self.assertNotIn(text, summary)

    def test_manifest_requires_unique_complete_checksums(self):
        skill_md = f"skills/{vr.NAME}/SKILL.md"
        path = self.tmp / "SHA256SUMS.txt"
        line = vr.sha((self.skill / "SKILL.md").read_bytes()) + "  " + skill_md + "\n"
        path.write_text(line, "utf-8")
        valid = self.indexed(self.tmp)
        valid.manifest()
        self.assertEqual(valid.counts["manifest"], 1)
        path.write_text(line * 2, "utf-8")
        with self.assertRaises(ValueError):
            self.indexed(self.tmp).manifest()
        path.write_text(line, "utf-8")
        self.put("SKILL.md", "changed")
        self.put("scripts/extra.py", "pass")
        changed = self.indexed(self.tmp)
        changed.manifest()
        self.assertTrue(any("checksum mismatch" in e for e in changed.errors))
        self.assertTrue(any("extra.py" in e for e in changed.errors))

    def test_asset_allowlist_and_pinned_binaries(self):
        for path in vr.PUBLIC_BINARIES:
            self.put(path, b"wrong binary")
        for name in ("assets/gallery/cell.png", "assets/gallery/paired.png", "assets/gallery/coil.png",
                     "assets/gallery/random.png",
                     "examples/annotate-source.png", "examples/nested/unlisted.png",
                     "references/extra.png"):
            self.put(name, png())
        self.put("scripts/new_entry.py", "pass")
        summary = "\n".join(self.indexed().errors)
        self.assertEqual(summary.count("unexpected font or 3D template checksum"), len(vr.PUBLIC_BINARIES))
        for name in ("random.png", "unlisted.png", "extra.png"):
            self.assertIn(name, summary)
        for name in ("gallery/cell.png", "gallery/paired.png", "gallery/coil.png", "annotate-source.png", "new_entry.py"):
            self.assertNotIn(name, summary)

    def test_zip_rejects_traversal_and_windows_aliases(self):
        path = self.tmp / "unsafe.zip"
        for target in ("../escape", "/absolute", "scripts\\bad.py", "SKill.MD",
                       "scripts/file.txt:stream", "aux.txt", "file."):
            with self.subTest(target=target):
                with zipfile.ZipFile(path, "w") as archive:
                    archive.writestr("SKILL.md", "name: paper-figure-reference")
                    archive.writestr(target, "never extracted")
                if "\\" in target:
                    # The Windows writer normalizes slashes. Preserve the actual negative fixture.
                    raw = path.read_bytes()
                    path.write_bytes(raw.replace(target.replace("\\", "/").encode(), target.encode()))
                result = vr.Audit().run(path)
                self.assertFalse(result["ok"])
                self.assertTrue(any("unsafe" in e for e in result["errors"]))

    def test_install_receipt_is_permitted_in_install_but_not_in_zip(self):
        receipt = json.dumps({"name": vr.NAME, "version": "2.1.0", "fingerprint": "0" * 64})
        self.put(vr.RECEIPT, receipt)
        self.assertFalse(any(vr.RECEIPT in e for e in self.indexed().errors))
        path = self.tmp / "receipt.zip"
        with zipfile.ZipFile(path, "w") as archive:
            archive.writestr("SKILL.md", (self.skill / "SKILL.md").read_bytes())
            archive.writestr(vr.RECEIPT, receipt)
        self.assertTrue(any(vr.RECEIPT in e for e in self.indexed(path).errors))

    def test_receipt_normalizes_crlf_and_detects_post_install_changes(self):
        contents = b"---\nname: paper-figure-reference\n---\n"
        self.put("SKILL.md", contents.replace(b"\n", b"\r\n"))
        fingerprint = vr.sha(('{"SKILL.md":"' + vr.sha(contents) + '"}').encode())
        self.put(vr.RECEIPT, json.dumps({"name": vr.NAME, "version": "2.1.0",
                                         "fingerprint": fingerprint}))
        audit = self.indexed()
        audit.manifest()
        self.assertEqual(audit.counts["receipt"], 1)
        self.put("SKILL.md", contents + b"modified")
        with self.assertRaisesRegex(ValueError, "differ from receipt"):
            self.indexed().manifest()


if __name__ == "__main__":
    unittest.main()
