"""Offline measurements from generated geometry only."""
import base64
import hashlib
import json
import math
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree as ET

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from blueprint_measure import inspect_detail, measure
    from figure_overlay import SVG, XLINK


@unittest.skipIf(Image is None, "Pillow is needed for raster measurements")
class MeasureTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.src = self.folder/"图 1.png"
        self.out = self.folder/"review"

    def test_ellipse_and_white_space(self):
        for i, (cx, radius, rise) in enumerate(((180, 95, 17), (373, 142, 56), (238, 108, 61))):
            with self.subTest(radius=radius):
                image = Image.new("RGB", (600, 460), "white")
                pen = ImageDraw.Draw(image)
                for y in (110, 311):
                    pen.ellipse((cx-radius, y-rise, cx+radius, y+rise), fill="#6395a2")
                pen.rectangle((cx-radius, 110, cx+radius, 311), fill="#6395a2")
                pen.line((cx, 208, 541, 55), fill="black", width=1)
                pen.text((545, 48), "A", fill="black")
                pen.text((56, 403), "A sample caption along the lower margin.", fill="black")
                image.save(self.src)
                result = measure(self.src, self.folder/str(i))
                self.assertEqual(result["objects_bbox"], [cx-radius, 110-rise, cx+radius+1, 312+rise])
                self.assertAlmostEqual(result["axis_x"], cx+.5, delta=.5)
                self.assertAlmostEqual(result["radius_px"], radius+.5, delta=1)
                angle = math.degrees(math.asin(rise/radius))
                self.assertAlmostEqual(result["elevation_deg"], angle, delta=1)
                self.assertEqual(result["pins"], [])
                self.assertEqual(len(result["arcs"]), 2)

    def test_components_layers_sections_and_repeated_marks(self):
        im = Image.new("RGB", (640, 470), "white")
        d = ImageDraw.Draw(im)
        d.rectangle((145, 65, 444, 379), fill="#dddcdc")
        d.rectangle((190, 85, 399, 324), fill="#c4b5a3")
        d.rectangle((231, 119, 243, 282), fill="#343338")
        d.line((192, 183, 397, 183), fill="black")
        for x, y, color in ((188, 245, "#3163dc"), (272, 273, "#1e8d52"), (395, 160, "#b52157")):
            d.line((x, y, 571, y-33), fill=color, width=2)
            d.ellipse((x-7, y-7, x+7, y+7), fill=color)
        im.save(self.src)
        result = measure(self.src, self.out)
        self.assertEqual(result["objects_bbox"], [145, 65, 445, 380])
        self.assertEqual(result["axis_x"], 295)
        self.assertIsNone(result["elevation_deg"])
        self.assertTrue(any(abs(v["ratio"]-.7) < .015 for v in result["layers"]))
        self.assertTrue(any(abs(v["x"]-237.5) < 1 and abs(v["width_px"]-13) <= 1
                            and abs(v["y0"]-119) <= 1 and abs(v["y1"]-283) <= 1
                            for v in result["rods"]))
        self.assertTrue(any(abs(v["y"]-183) <= 2 for v in result["sections"]))
        self.assertEqual(len(result["pins"]), 3)
        for pin, (x, y) in zip(result["pins"], [(395, 160), (188, 245), (272, 273)]):
            self.assertAlmostEqual(pin["x"], x+.5, delta=1)
            self.assertAlmostEqual(pin["y"], y+.5, delta=1)

    def test_outline_transparency_and_embedded_sheet(self):
        image = Image.new("RGBA", (500, 330), (8, 7, 6, 0))
        ImageDraw.Draw(image).rectangle((104, 71, 319, 244), outline="#333333")
        image.save(self.src)
        original = self.src.read_bytes()
        result = measure(self.src, self.out)
        self.assertEqual(result, json.loads((self.out/"measurement.json").read_text("utf8")))
        self.assertEqual(result["source_sha256"], hashlib.sha256(original).hexdigest())
        self.assertEqual(result["size_px"], [500, 330])
        self.assertEqual(result["modified_pixels"], 0)
        self.assertEqual(result["semantic_review"], "required")
        self.assertEqual(result["objects_bbox"], [104, 71, 320, 245])
        self.assertAlmostEqual(result["axis_x"], 212, delta=1)
        root = ET.parse(self.out/"measurement.svg").getroot()
        self.assertIsNotNone(root.find(f"{{{SVG}}}g[@id='rulers']"))
        link = root.find(f"{{{SVG}}}image").get(f"{{{XLINK}}}href")
        self.assertTrue(link.startswith("data:image/png;base64,"))
        self.assertEqual(base64.b64decode(link.split(",")[1]), original)
        with self.assertRaises(ValueError):
            measure(self.src, self.out)
        self.assertEqual(original, self.src.read_bytes())

    def test_shaft_can_project_outside_body_without_extending_it_to_leaders(self):
        image = Image.new("RGB", (460, 370), "white")
        pen = ImageDraw.Draw(image)
        pen.rectangle((125, 125, 362, 296), fill="#737373")
        pen.rectangle((192, 56, 195, 194), fill="#112111")
        pen.line((211, 157, 432, 86), fill="#be1250", width=4)
        pen.ellipse((206, 152, 216, 162), fill="#be1250")
        image.save(self.src)
        data = measure(self.src, self.out)
        self.assertLessEqual(abs(data["objects_bbox"][2]-363), 2)
        self.assertTrue(any(s["x"] == 194 and s["y0"] == 56 and s["y1"] == 195
                            for s in data["rods"]))
        self.assertEqual(len(data["pins"]), 1)
        self.assertEqual(data["pins"][0]["confidence"], "low")

    def test_angular_sensitivity_and_conflicting_projections(self):
        for i, (r, top, bottom) in enumerate(((34, 14, 14), (95, 19, 56))):
            image = Image.new("RGB", (370, 350), "white")
            draw = ImageDraw.Draw(image)
            for y, rise in ((85, top), (243, bottom)):
                draw.ellipse((167-r, y-rise, 167+r, y+rise), fill="gray")
            draw.rectangle((167-r, 85, 167+r, 243), fill="gray")
            image.save(self.src)
            data = measure(self.src, self.folder/str(i))
            self.assertEqual(data["confidence"], "low")
            self.assertEqual(len(data["arcs"]), 2)
            if i == 0:
                lo, hi = data["elevation_sensitivity_deg"]
                self.assertLess(lo, data["elevation_deg"])
                self.assertGreater(hi, data["elevation_deg"])
            else:
                self.assertIsNone(data["elevation_deg"])
                self.assertIsNone(data["elevation_sensitivity_deg"])

    def test_round_outlier_preserved_separately_from_repeated_symbols(self):
        image = Image.new("RGB", (680, 600), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((105, 122, 487, 494), fill="#AAAAAA")
        for x in (161, 223, 287, 351):
            draw.ellipse((x-5, 160, x+5, 170), fill="#3245CD")
        draw.ellipse((203, 300, 249, 346), fill="#BB3344")
        image.save(self.src)
        data = measure(self.src, self.out)
        self.assertEqual(len(data["pins"]), 4)
        self.assertEqual(len(data["other_round_marks"]), 1)
        self.assertEqual(data["other_round_marks"][0]["id"], "Q1")

    def test_scaled_jpeg_maps_to_native_pixels(self):
        image = Image.new("RGB", (2500, 1200), "white")
        ImageDraw.Draw(image).rectangle((476, 195, 1595, 966), fill="#727272")
        src = self.folder/"large.jpg"
        image.save(src, quality=95)
        data = measure(src, self.out)
        self.assertNotEqual(data["analysis_size_px"], data["size_px"])
        self.assertAlmostEqual(data["axis_x"], 1036, delta=3)
        for actual, expected in zip(data["objects_bbox"], [476, 195, 1596, 967]):
            self.assertAlmostEqual(actual, expected, delta=4)
        self.assertTrue(data["warnings"])

    def test_blank_nonpaper_texture_and_multiple_bodies(self):
        blank = Image.new("RGB", (480, 280), "white")
        dark = Image.new("RGB", blank.size, "#665544")
        texture = blank.copy()
        noise = random.Random(13).randbytes(240*180*3)
        texture.paste(Image.frombytes("RGB", (240, 180), noise), (130, 50))
        pair = blank.copy()
        for x in (60, 280):
            ImageDraw.Draw(pair).rectangle((x, 55, x+125, 201), fill="#756675")
        for image, reason in ((blank, "insufficient_ink"), (dark, "background"),
                              (texture, "texture"), (pair, "multiple_bodies")):
            with self.subTest(reason=reason):
                image.save(self.src)
                data = measure(self.src, self.folder/reason)
                self.assertEqual(data["reason"], reason)
                self.assertEqual(data["confidence"], "low")
                self.assertIsNone(data["objects_bbox"])
                self.assertIsNone(data["axis_x"])
                self.assertIsNone(data["elevation_deg"])
                self.assertTrue(data["warnings"])
                self.assertEqual(data["leaders"], [])
                self.assertEqual(data["legend_blocks"], [])
                self.assertIsNone(data["leader_review"])
                self.assertFalse((self.folder/reason/"leader-review.png").exists())

    def test_native_rows_columns_and_nearest_neighbour_zoom(self):
        im = Image.new("RGBA", (22, 13), (6, 5, 4, 0))
        ImageDraw.Draw(im).rectangle((5, 4, 9, 6), fill=(1, 2, 3, 127))
        im.save(self.src)
        original = self.src.read_bytes()
        data = inspect_detail(self.src, self.out, rows=[5], columns=[6], crop=[3, 2, 14, 11], zoom=3)
        self.assertEqual(data["rows"][0]["runs"], [
            [3, 5, "#06050400"], [5, 10, "#0102037f"], [10, 14, "#06050400"]])
        self.assertEqual(data["columns"][0]["runs"][1], [4, 7, "#0102037f"])
        with Image.open(self.out/"detail.png") as patch:
            self.assertEqual(patch.size, (33, 27))
            for y in range(patch.height):
                for x in range(patch.width):
                    self.assertEqual(patch.getpixel((x, y)), im.getpixel((3+x//3, 2+y//3)))
        self.assertEqual(data, json.loads((self.out/"detail.json").read_text("utf8")))
        self.assertEqual(self.src.read_bytes(), original)

    def test_invalid_detail_and_source_leave_no_output(self):
        Image.new("L", (900, 600), 255).save(self.src)
        for options in ({}, {"rows": [True]}, {"columns": [-1]}, {"crop": [2, 2, 2, 4]},
                        {"crop": [5, 2, 12, 40], "rows": [45]}, {"rows": [0]*170},
                        {"crop": [0, 0, 900, 600], "zoom": 12}):
            with self.subTest(options=options):
                with self.assertRaises(ValueError):
                    inspect_detail(self.src, self.out, **options)
                self.assertFalse(self.out.exists())
        self.src.write_bytes(b"<svg/>")
        with self.assertRaises(ValueError):
            measure(self.src, self.out)
        self.assertFalse(self.out.exists())


if __name__ == "__main__":
    unittest.main()
