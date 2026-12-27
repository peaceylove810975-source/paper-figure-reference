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
        self.assertGreater(counts["new_images"], 300)
        self.assertGreater(counts["papers"], 60000)
        self.assertEqual((counts["fields"], counts["subfields"]), (26, 252))
        self.assertGreater(counts["illustrated_subfields"], 200)
        self.assertEqual(result["counts"]["devices"], 60)
        self.assertEqual(result["counts"]["priority"], 12)
        self.assertEqual(result["licences"], {"CC BY 4.0": 153 + counts["new_images"], "CC BY 3.0": 21, "CC BY-NC-ND 4.0": 17})
        self.assertGreater(result["counts"]["links"], 1000)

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
        for name in ("assets/gallery/cell.png", "assets/gallery/random.png",
                     "examples/annotate-source.png", "examples/nested/unlisted.png",
                     "references/extra.png"):
            self.put(name, png())
        self.put("scripts/new_entry.py", "pass")
        summary = "\n".join(self.indexed().errors)
        self.assertEqual(summary.count("unexpected font or 3D template checksum"), len(vr.PUBLIC_BINARIES))
        for name in ("random.png", "unlisted.png", "extra.png"):
            self.assertIn(name, summary)
        for name in ("gallery/cell.png", "annotate-source.png", "new_entry.py"):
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
