"""Independent size arithmetic for generated SVG figures."""
from argparse import Namespace
from pathlib import Path
import hashlib
import importlib.util
import tempfile
import math
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from studio_print import evaluate, sizes


def geometry():
    root = ET.fromstring("""
    <svg xmlns="http://www.w3.org/2000/svg" width="1200" height="600" viewBox="0 0 2400 1200">
      <g transform="translate(200 120)">
        <g id="callout-post">
          <polyline stroke-width="9"/>
          <polyline stroke-width="4"/>
          <text font-size="70">1</text>
          <text font-size="90">Fixture</text>
        </g>
        <g id="legend"><g id="legend-1"><text font-size="60">1. Fixture</text></g></g>
        <g id="detail">
          <polyline stroke-width="1"/>
          <svg width="500" height="500" viewBox="25 25 100 100"/>
          <text font-size="80">Magnified</text>
        </g>
      </g>
    </svg>""")
    return sizes(root)


class PrintSize(unittest.TestCase):
    def test_size_and_magnification(self):
        info = evaluate(geometry(), [101.6, 50.8], {}, False)
        self.assertEqual(info["status"], "measured")
        self.assertNotIn("width_range_mm", info)
        large, small = info["measurements"]
        self.assertEqual(large["native_ppi"], {"png": 300, "model": 600, "detail": 120})
        self.assertEqual(large["effective_ppi"], 120)
        self.assertEqual(large["min_font_by_group_pt"], {"labels": 8.4, "detail": 9.6, "legend": 7.2})
        self.assertEqual(large["font_pt"], 7.2)
        self.assertEqual(large["line_pt"], 0.48)
        self.assertEqual(large["height_mm"], 50.8)
        self.assertEqual(small["font_pt"], 3.6)
        self.assertEqual(small["effective_ppi"], 240)

    def test_limits_are_directional_and_do_not_round_before_comparing(self):
        a = evaluate(geometry(), [101.6], dict(font_pt=7.2, line_pt=.48, ppi=120), False)
        self.assertEqual(a["status"], "within_limits")
        self.assertEqual(a["width_range_mm"], dict(minimum=101.6, maximum=101.6, feasible=True))
        b = evaluate(geometry(), [101.6], dict(font_pt=7.20001, line_pt=.49, ppi=121), False)
        self.assertEqual(b["status"], "review")
        self.assertFalse(b["width_range_mm"]["feasible"])
        self.assertEqual(b["measurements"][0]["below"], ["font_pt", "line_pt", "ppi"])
        self.assertIn("advice", b)

    def test_no_text_or_leader_is_not_a_verified_font(self):
        info = evaluate(dict(geometry(), fonts={}, line=None, detail_zoom=None), [101.6],
                        dict(font_pt=7, line_pt=.5, ppi=300), False)
        self.assertEqual(info["status"], "review")
        self.assertEqual(info["missing"], ["font_pt", "line_pt"])
        self.assertEqual(info["measurements"][0]["effective_ppi"], 300)
        self.assertIsNone(info["measurements"][0]["line_pt"])

    def test_draft_and_multiple_columns(self):
        report = evaluate(geometry(), [101.6], {"ppi": 60}, True)
        self.assertEqual(report["status"], "review")
        self.assertIn("warning", report)
        info = evaluate(geometry(), [50.8, 101.6], {"font_pt": 6}, False)
        self.assertEqual(info["status"], "review")
        self.assertEqual(info["measurements"][0]["below"], ["font_pt"])
        self.assertFalse(info["measurements"][1]["below"])

    def test_invalid_values(self):
        for w in (0, -1, True, math.inf, math.nan):
            with self.subTest(value=w), self.assertRaises(ValueError):
                evaluate(geometry(), [w], {}, False)
            with self.subTest(limit=w), self.assertRaises(ValueError):
                evaluate(geometry(), [85], {"font_pt": w}, False)
        with self.assertRaises(ValueError):
            evaluate(geometry(), [], {}, False)

    def test_rounded_viewport_and_image_upscaling(self):
        root = ET.fromstring("""
          <svg xmlns="http://www.w3.org/2000/svg" width="801" height="300" viewBox="0 0 400 150">
            <g id="callout-column"><text font-size="10">A</text></g>
          </svg>""")
        src = sizes(root)
        self.assertEqual(src["fit"], 2)
        r = evaluate(src, [25.4], {"ppi": 401}, False)["measurements"][0]
        self.assertEqual(r["effective_ppi"], 400.5)
        self.assertEqual(r["below"], ["ppi"])


@unittest.skipUnless(all(importlib.util.find_spec(m) for m in ("PIL","wasmtime","resvg_py")),
                     "needs the optional CPU renderer")
class BundleTest(unittest.TestCase):
    def test_trial_reflow_does_not_replace_original_or_mark_draft_as_final(self):
        from studio import generate
        from studio_print import measure
        def options(bundle):
            return Namespace(bundle=bundle, width_mm=[85], min_font_pt=7, min_line_pt=None,
                             min_ppi=None, strict=True, try_columns=True)

        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "generated"
            job = dict(blueprint=1, unit="relative", evidence="Two synthetic cylinders",
                       legend=dict(columns=2), parts=[
                           dict(id=key, kind="cylinder", xy=[x, 0], z=[-70, 70], radius=27,
                                label=dict(text=key, number=n))
                           for key,x,n in [("left",-65,2), ("right",65,23)]])
            flags = Namespace(no_blender=True, model_required=False, draft=True, blender=None,
                              reference=None, threads=None, checkpoint=None)
            generate(flags, out, job)
            def signature():
                return {p.name: hashlib.sha256(p.read_bytes()).digest() for p in out.iterdir()}
            before = signature()
            results = measure(options(out))
            self.assertEqual(results["status"], "review")
            candidates = results["alternatives"]["candidates"]
            self.assertEqual([p["columns"] for p in candidates], [1, 2])
            self.assertTrue(all(p["status"] == "review" for p in candidates))
            for k, v in candidates[-1]["measurements"][0].items():
                self.assertEqual(v, results["measurements"][0][k])
            self.assertEqual(before, signature())
            (out / "figure.svg").write_text("different", encoding="utf8")
            with self.assertRaisesRegex(ValueError, "记录|SVG"):
                measure(options(out))

    def test_incomplete_or_unbounded_strict_request(self):
        from studio_print import measure
        with tempfile.TemporaryDirectory() as tmp:
            args = Namespace(bundle=Path(tmp), min_font_pt=None, min_line_pt=None,
                             min_ppi=None, strict=True)
            with self.assertRaisesRegex(ValueError, "strict"):
                measure(args)
            args.strict = False
            with self.assertRaisesRegex(ValueError, "蓝图"):
                measure(args)


if __name__ == "__main__":
    unittest.main()
