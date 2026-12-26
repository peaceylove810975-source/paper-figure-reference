"""Offline ruler and footer guard regression tests with synthetic shapes."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

try:
    from PIL import Image, ImageDraw
except ImportError:
    Image = None
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    from figure_inspect import inspect
    from figure_edit import process


@unittest.skipIf(Image is None, "Pillow is needed for raster inspection")
class InspectTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.src = self.folder / "图 1.png"
        self.proof = self.folder / "proof"
        self.out = self.folder / "result"
        self.image = Image.new("RGBA", (800, 600), "white")
        pen = ImageDraw.Draw(self.image)
        pen.rectangle((220, 22, 570, 402), fill="#369494")
        pen.line((10, 450, 790, 450), fill="black", width=1)
        for y in (492, 548):
            for x in range(150, 650, 30):
                pen.rectangle((x, y, x+8, y+14), fill="#323232")
        self.image.save(self.src)
        self.before = self.src.read_bytes()

    def test_measure_only(self):
        data = inspect(self.src, self.proof)
        self.assertIsNone(data["candidate"])
        self.assertTrue((self.proof/"rulers.png").is_file())
        self.assertFalse((self.proof/"draft.json").exists())
        self.assertEqual(data["size_px"], [800, 600])
        self.assertEqual(data["source_sha256"], hashlib.sha256(self.before).hexdigest())
        self.assertEqual(self.src.read_bytes(), self.before)
        with self.assertRaises(ValueError):
            inspect(self.src, self.proof)

    def test_measured_draft_requires_review_then_locks_source(self):
        data = inspect(self.src, self.proof, 2)
        self.assertEqual(data["candidate"]["ink_rows"], [[492,507],[548,563]])
        self.assertGreater(data["candidate"]["rect"][1], 450)
        draft = self.proof / "draft.json"
        with self.assertRaises(ValueError):
            process(draft, self.out)
        self.assertFalse(self.out.exists())
        task = json.loads(draft.read_text(encoding="utf-8"))
        task["apparatus_bbox"] = [220,22,571,403]
        task["legend_panel"].update(confirmed_text_only=True,reference="Synthetic two-line test footer")
        task["labels"] = [{"id":1,"zh":"入口"},{"id":2,"zh":"出口"}]
        draft.write_text(json.dumps(task), encoding="utf-8")
        actual = process(draft,self.out)
        self.assertEqual(actual["outside_changed_pixels"],0)
        self.assertEqual(self.src.read_bytes(), self.before)
        self.image.putpixel((0,0),(210,210,210,255))
        self.image.save(self.src)
        with self.assertRaisesRegex(ValueError, "changed since inspection"):
            process(draft, self.folder / "other")

    def test_ambiguous_footers_are_blocked(self):
        for name, color in [("scale", (10,40,90,255)),("alpha",(10,10,10,20))]:
            with self.subTest(name=name):
                im = self.image.copy()
                ImageDraw.Draw(im).rectangle((20,492,125,507),fill=color)
                im.save(self.src)
                target = self.folder / name
                result = inspect(self.src,target,2)
                self.assertIsNone(result["candidate"])
                self.assertTrue(result["reason"])
                self.assertFalse((target / "draft.json").exists())

    def test_wrong_line_count_and_noninteger(self):
        for i, n in enumerate([0, -1, 13, 2.0, True]):
            with self.assertRaises(ValueError):
                inspect(self.src,self.folder/str(i),n)
        self.assertIsNone(inspect(self.src,self.proof,3)["candidate"])


if __name__ == "__main__":
    unittest.main()
