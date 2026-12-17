import base64
import hashlib
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import figure_workflow as flow


class WorkflowTests(unittest.TestCase):
    def test_select_routes_without_guessing_model_capabilities(self):
        with patch.object(flow, "executable", return_value={"status": "unavailable"}):
            self.assertEqual(flow.probe("rebuild", "scene")["route"], "blocked-no-compatible-blender")
            self.assertEqual(flow.probe("rebuild", "layout")["route"], "vector-apparatus")
            self.assertEqual(flow.probe("preserve", "raster")["route"], "raster-overlay")
            self.assertEqual(flow.probe("preserve", "svg")["route"], "manual-vector-edit-on-copy")
            self.assertEqual(flow.probe("preserve", "none")["route"], "needs-compatible-input")
            self.assertEqual(flow.probe("preserve", "raster")["model_vision"], "unverified")

    def test_incompatible_blender_is_not_selected(self):
        with patch.object(flow, "executable", return_value={"status": "available", "version": "Blender 3.6.0"}):
            self.assertEqual(flow.probe("rebuild", "scene")["route"], "blocked-no-compatible-blender")

    def test_review_never_equates_valid_svg_with_scientific_acceptance(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "test.svg"
            source.write_text('<svg width="10" height="10"><circle cx="5" cy="5" r="2"/></svg>')
            self.assertEqual(flow.review(source, {})["status"], "pending")
            with self.assertRaisesRegex(ValueError, "必须提供"):
                flow.review(source, {"occlusion": {"status": "pass"}})
            failed = flow.review(source, {"occlusion": {"status": "fail", "evidence": "P1 covered"}})
            self.assertEqual(failed["status"], "fail")
            provided = {key: {"status": "pass", "evidence": f"synthetic test: {key}"} for key in flow.CHECKLIST}
            self.assertEqual(flow.review(source, provided)["status"], "fail")
            provided["figure_sha256"] = hashlib.sha256(source.read_bytes()).hexdigest()
            self.assertEqual(flow.review(source, provided)["status"], "pass")
            source.write_text('<svg width="10" height="10"><defs/></svg>')
            self.assertEqual(flow.review(source, provided)["status"], "fail")
            source.write_text('<svg width="10" height="10">')
            self.assertEqual(flow.review(source, provided)["status"], "fail")

    def test_projected_coordinates_and_bounds(self):
        scene = {"coordinate_origin": "top-left", "width": 200, "height": 100,
                 "parts": [{"id": "A", "label": "实验件", "anchor_px": [50, 75], "in_frame": True}]}
        self.assertEqual(flow.labels_from_scene(scene)["labels"][0]["xy"], [.25, .75])
        scene["parts"][0]["in_frame"] = False
        with self.assertRaisesRegex(ValueError, "超出画布"):
            flow.labels_from_scene(scene)

    def test_embedded_source_byte_check(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = Path(tmp) / "source.png"
            out = Path(tmp) / "out.svg"
            original.write_bytes(b"fixture")
            embedded = base64.b64encode(original.read_bytes()).decode()
            out.write_text('<svg width="5" height="5"><image id="source" href="data:image/png;base64,'
                           + embedded + '"/></svg>')
            self.assertEqual(flow.review(out, {}, original)["checks"][1]["status"], "pass")
            original.write_bytes(b"different")
            self.assertEqual(flow.review(out, {}, original)["status"], "fail")

    @unittest.skipUnless(importlib.util.find_spec("PIL"), "Pillow not installed")
    def test_flat_and_nonflat_png(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp) / "figure.png"
            im = Image.new("RGBA", (20, 20), (0, 0, 0, 0))
            im.save(file)
            self.assertEqual(flow.review(file, {})["status"], "fail")
            im.putpixel((10, 10), (0, 0, 0, 255))
            im.save(file)
            self.assertEqual(flow.review(file, {})["status"], "pending")
            self.assertFalse(flow.review(file, {})["metrics"]["flat"])


if __name__ == "__main__":
    unittest.main()
