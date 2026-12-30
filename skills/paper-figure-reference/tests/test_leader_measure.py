"""Local-only, independently drawn strokes. IDs and words are never inferred."""
import hashlib
import json
import math
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:
    Image = None
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"scripts"))
    from blueprint_measure import measure
    from figure_overlay import SVG


@unittest.skipIf(Image is None, "Pillow is needed for raster measurements")
class LeaderTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.font = ImageFont.load_default(size=18)

    def canvas(self):
        im = Image.new("RGB", (588, 412), "white")
        ImageDraw.Draw(im).rectangle((170, 54, 408, 322), fill="#D2DADB")
        return im

    def stroke(self, im, name, start, tip, *, via=None, color="#2561C9", disk=True,
               line=None):
        pen = ImageDraw.Draw(im)
        x, y = start
        pen.text((x-25 if x < 294 else x+8, y-10), name, font=self.font, fill="black")
        points = [start, tip] if via is None else [start, via, tip]
        pen.line(points, width=2, fill=line or color)
        if disk:
            u, v = tip
            pen.ellipse((u-6, v-6, u+6, v+6), fill=color)

    def read(self, im, name="trial", jpeg=False):
        src = self.folder/(name+(".jpg" if jpeg else ".png"))
        im.save(src, quality=92)
        raw = src.read_bytes()
        output = self.folder/name
        result = measure(src, output)
        self.assertEqual(src.read_bytes(), raw)
        self.assertEqual(result["source_sha256"], hashlib.sha256(raw).hexdigest())
        self.assertEqual(result, json.loads((output/"measurement.json").read_bytes()))
        self.assertEqual(result["modified_pixels"], 0)
        root = ET.parse(output/"measurement.svg").getroot()
        traces = root.findall(f"{{{SVG}}}g[@id='candidate-leaders']/{{{SVG}}}polyline")
        self.assertEqual(len(traces), len(result["leaders"]))
        for p in result["leaders"]:
            self.assertEqual(p["outer"], p["path"][0])
            self.assertEqual(p["inner"], p["path"][-1])
            self.assertTrue(0 <= p["support"] <= 1)
            self.assertFalse({"number", "text", "part", "legend_id"}.intersection(p))
            if p["pin_id"]:
                pin = next(mark for mark in result["pins"] if mark["id"] == p["pin_id"])
                self.assertEqual(p["inner"], [pin["x"], pin["y"]])
        review = result["leader_review"]
        if review:
            with Image.open(output/review["file"]) as sheet:
                self.assertEqual(list(sheet.size), review["size_px"])
                self.assertEqual(len(review["rows"]), len(result["leaders"]))
                self.assertEqual(len(review["blocks"]), len(result["legend_blocks"]))
                for row in review["rows"]+review["blocks"]:
                    l, t, r, b = row["row_bbox"]
                    self.assertTrue(0 <= l < r <= sheet.width and 0 <= t < b <= sheet.height)
                    for field in ("outer_bbox", "inner_bbox", "label_bbox", "bbox"):
                        if row.get(field):
                            a, c, d, e = row[field]
                            self.assertTrue(0 <= a < d <= im.width and 0 <= c < e <= im.height)
                sheet.verify()
        return result

    def test_sides_and_elbows_independent_of_mark_order(self):
        im = self.canvas()
        self.stroke(im, "Y", (56, 93), (264, 156), via=(112, 93))
        self.stroke(im, "A", (526, 84), (331, 84), color="#A42082")
        self.stroke(im, "K", (517, 211), (294, 264), color="#078A46")
        pen = ImageDraw.Draw(im)
        for x, label in ((32, "K. Item"), (260, "Y. Block"), (432, "A. Unit")):
            pen.text((x, 365), label, font=self.font, fill="black")
        data = self.read(im)
        self.assertEqual(len(data["legend_blocks"]), 3)
        self.assertEqual(len(data["leaders"]), 3)
        self.assertEqual([p["pin_id"] for p in data["leaders"]], ["P2", "P1", "P3"])
        self.assertEqual([p["side"] for p in data["leaders"]], ["left", "right", "right"])
        self.assertGreaterEqual(len(data["leaders"][0]["path"]), 3)
        for p, r in zip(data["leaders"], data["leader_review"]["rows"]):
            self.assertTrue(p["label_bbox"])
            self.assertEqual(r["label_bbox"], p["label_bbox"])
            self.assertEqual(r["pin_id"], p["pin_id"])
            self.assertEqual(p["confidence"], "high")

    def test_dark_and_coloured_pins_are_not_duplicated(self):
        im = self.canvas()
        self.stroke(im, "J", (54, 113), (277, 145), color="#343738", via=(118, 113))
        self.stroke(im, "B", (531, 216), (314, 216), color="#148442", line="#191919")
        ImageDraw.Draw(im).ellipse((176, 230, 191, 245), fill="#111111")
        result = self.read(im)
        self.assertEqual(len(result["pins"]), 2)
        self.assertEqual(len(result["leaders"]), 2)
        self.assertEqual(len({p["pin_id"] for p in result["leaders"]}), 2)
        self.assertTrue(all(not p["flags"] for p in result["leaders"]))

    def test_crossing_and_gaps_have_review_flags(self):
        im = self.canvas()
        self.stroke(im, "F", (54, 82), (375, 228), via=(108, 82))
        self.stroke(im, "X", (54, 227), (375, 79), via=(108, 227))
        result = self.read(im, "cross")
        self.assertEqual(len(result["leaders"]), 2)
        for item in result["leaders"]:
            self.assertEqual(item["confidence"], "low")
            self.assertIn("crossing", item["flags"])
        for x, fill in ((96, "white"), (235, "#D2DADB")):
            im = self.canvas()
            self.stroke(im, "M", (42, 137), (319, 137))
            ImageDraw.Draw(im).rectangle((x, 134, x+12, 141), fill=fill)
            result = self.read(im, "gap"+str(x))
            self.assertEqual(len(result["leaders"]), 1)
            p = result["leaders"][0]
            self.assertEqual(p["confidence"], "low")
            self.assertIn("gap", p["flags"])
            self.assertGreaterEqual(p["max_gap_px"], 12)

    def test_shared_dot_is_not_a_unique_association(self):
        im = self.canvas()
        self.stroke(im, "M", (48, 78), (281, 162), via=(113, 78))
        self.stroke(im, "R", (521, 293), (281, 162), via=(461, 293))
        data = self.read(im)
        self.assertEqual([p["pin_id"] for p in data["leaders"]], ["P1", "P1"])
        for p in data["leaders"]:
            self.assertEqual(p["confidence"], "low")
            self.assertIn("shared_pin", p["flags"])

    def test_text_does_not_become_a_stroke_across_whitespace(self):
        im = self.canvas()
        pen = ImageDraw.Draw(im)
        pen.text((10, 117), "XYZ", font=self.font, fill="black")
        pen.line([(58, 127), (122, 127), (293, 172)], fill="#222222", width=2)
        pen.ellipse((286, 165, 300, 179), fill="#105F95")
        data = self.read(im)
        self.assertEqual(len(data["leaders"]), 1)
        item = data["leaders"][0]
        self.assertAlmostEqual(item["outer"][0], 58.5, delta=1)
        self.assertLess(item["label_bbox"][0], 14)
        self.assertGreater(item["label_bbox"][2], 37)
        self.assertEqual(item["confidence"], "high")

    def test_no_marker_or_no_stroke(self):
        im = self.canvas()
        self.stroke(im, "Z", (522, 167), (281, 167), disk=False)
        p = self.read(im, "bare")["leaders"][0]
        self.assertIsNone(p["pin_id"])
        self.assertIn("no_pin", p["flags"])
        self.assertEqual(p["confidence"], "low")
        self.assertAlmostEqual(p["inner"][0], 281.5, delta=2)
        im = self.canvas()
        d = ImageDraw.Draw(im)
        for y in (86, 153, 220):
            d.ellipse((249, y-6, 261, y+6), fill="#C42368")
            d.text((34, y), "No route", fill="black", font=self.font)
        data = self.read(im, "empty")
        self.assertEqual(len(data["pins"]), 3)
        self.assertEqual(data["leaders"], [])
        self.assertIsNone(data["leader_review"])
        self.assertFalse((self.folder/"empty"/"leader-review.png").exists())

    def test_scaled_jpeg_coordinates_and_pixel_crops(self):
        im = self.canvas()
        self.stroke(im, "G", (56, 124), (238, 170), via=(110, 124))
        source = im.resize((im.width*4, im.height*4), Image.Resampling.LANCZOS)
        result = self.read(source, jpeg=True)
        self.assertNotEqual(result["analysis_size_px"], result["size_px"])
        self.assertEqual(len(result["leaders"]), 1)
        p = result["leaders"][0]
        self.assertTrue(p["pin_id"])
        self.assertLess(math.dist(p["outer"], (226, 498)), 6)
        self.assertLess(math.dist(p["inner"], (954, 682)), 6)
        l, t, r, b = p["label_bbox"]
        self.assertTrue(100 < l < r < 225 and 430 < t < b < 560)


if __name__ == "__main__":
    unittest.main()
