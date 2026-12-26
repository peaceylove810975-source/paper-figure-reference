"""Repeat the prior public or synthetic job exactly. All results stay in temporary folders."""
import importlib.util
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "examples")]
from figure import single_device
from figure_bundle import digest, verify
from figure_compose import compose
from figure_edit import process
from figure_replay import replay
from make_edit_example import make


class ReproductionTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.old = self.root / "原任务"
        self.fresh = self.root / "复现 结果"

    def edit(self, font=False):
        src = self.root / "src"
        make(src)
        task = src / "legend.json"
        if font:
            data = json.loads(task.read_bytes())
            data["style"]["font"] = str(ROOT / "assets/fonts/NotoSansCJKsc-Regular.otf")
            task.write_text(json.dumps(data), encoding="utf-8")
        process(task, self.old)

    def test_portable_edit_after_moving(self):
        self.edit()
        moved = self.root / "another" / "fixture"
        shutil.copytree(self.old, moved)
        fingerprint = {f: digest(f) for f in moved.rglob("*") if f.is_file()}
        report = replay(moved, self.fresh)
        self.assertEqual(report["status"], "identical")
        self.assertEqual(report["compared_pixels"], 1500 * 840)
        self.assertEqual(report["outside_changed_pixels"], 0)
        self.assertEqual(report["protected_pixels"], 1500 * 670)
        self.assertEqual(report, json.loads((self.fresh / "replay.json").read_bytes()))
        self.assertEqual(verify(self.fresh)["automatic"], "pass")
        self.assertEqual(fingerprint, {f: digest(f) for f in moved.rglob("*") if f.is_file()})

    def test_legacy_without_manifest_must_be_reviewed_first(self):
        self.edit()
        record = self.old / "edit-check.json"
        meta = json.loads(record.read_bytes())
        meta.pop("files")
        record.write_text(json.dumps(meta), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "annotate"):
            replay(self.old, self.fresh)
        self.assertFalse(self.fresh.exists())

    def test_changed_clean_image_is_not_used(self):
        self.edit()
        (self.old / "inputs/clean_source.png").write_bytes((self.old / "inputs/source.png").read_bytes())
        self.assertEqual(verify(self.old)["automatic"], "fail")
        with self.assertRaisesRegex(ValueError, "摘要"):
            replay(self.old, self.fresh)
        self.assertFalse(self.fresh.exists())

    def test_custom_font_requires_local_choice(self):
        self.edit(font=True)
        with self.assertRaisesRegex(ValueError, "font"):
            replay(self.old, self.fresh)
        self.assertFalse(self.fresh.exists())
        report = replay(self.old, self.fresh, ROOT / "assets/fonts/NotoSansCJKsc-Regular.otf")
        self.assertTrue(report["exact"])

    def test_guarded_inputs_and_destinations(self):
        self.edit()
        with self.assertRaises(ValueError):
            replay(self.old, self.old / "nested")
        self.fresh.mkdir()
        with self.assertRaises(ValueError):
            replay(self.old, self.fresh)
        task = self.old / "job.json"
        job = json.loads(task.read_bytes())
        job["source"] = "../src/flat.png"
        task.write_text(json.dumps(job), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "inputs"):
            replay(self.old, self.root / "unsafe")
        self.assertFalse((self.root / "unsafe").exists())

    def test_difference_is_measured_against_previous_output(self):
        self.edit()
        png = self.old / "figure.png"
        with Image.open(png) as image:
            prior = image.convert("RGBA")
        # Change one previously unchanged pixel inside the authorised panel.
        self.assertEqual(prior.getpixel((3, 669)), (255,255,255,255))
        prior.putpixel((3, 669), (247,255,255,255))
        prior.save(png)
        record = self.old / "edit-check.json"
        meta = json.loads(record.read_bytes())
        meta["result_sha256"] = meta["files"]["figure.png"] = digest(png)
        meta["changed_pixels"] += 1
        record.write_text(json.dumps(meta), encoding="utf-8")
        report = replay(self.old, self.fresh)
        self.assertFalse(report["exact"])
        self.assertEqual(report["changed_pixels"], 1)
        self.assertEqual(report["max_channel_delta"], 8)
        self.assertEqual(report["outside_changed_pixels"], 0)

    @unittest.skipUnless(importlib.util.find_spec("resvg_py") and
                         (ROOT / "assets/renders/mass_flow/standard.png").is_file(),
                         "requires resvg-py and the original sample asset")
    def test_compose_exact_and_decline_vector_substitution(self):
        compose(single_device("mass_flow", "standard"), self.old)
        report = replay(self.old, self.fresh)
        self.assertTrue(report["exact"])
        self.assertEqual(report["fallback_count"], 0)
        self.assertEqual(report["devices"], 1)
        path = self.old / "check.json"
        record = json.loads(path.read_bytes())
        record["assets"][0]["source"] = "vector_fallback"
        path.write_text(json.dumps(record), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "预渲染"):
            replay(self.old, self.root / "different")

    def test_no_blender_job_execution(self):
        self.old.mkdir()
        (self.old / "job.json").write_text('{"mode":"rebuild"}', encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "仅支持"):
            replay(self.old, self.fresh)
        self.assertFalse(self.fresh.exists())


if __name__ == "__main__":
    unittest.main()
