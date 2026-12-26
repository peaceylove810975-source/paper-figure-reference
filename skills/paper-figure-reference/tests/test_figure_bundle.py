import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from PIL import Image

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import figure_bundle as bundle
from figure_edit import process
from figure_compose import compose
from figure import single_device


class BundleTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dest=Path(temp.name)/"result"

    def test_edit_roundtrip_and_one_pixel_damage(self):
        process(ROOT/"examples/annotate-job.json",self.dest)
        result=bundle.verify(self.dest)
        self.assertEqual(result["automatic"],"pass",result)
        self.assertEqual(result["metrics"]["outside_changed_pixels"],0)
        qa=self.dest/"edit-check.json"
        data=json.loads(qa.read_text(encoding="utf-8"))
        output=self.dest/"figure.png"
        with Image.open(output) as raw:
            im=raw.convert("RGBA")
        im.putpixel((0,0),(255,255,255,254))
        im.save(output)
        # Even if the new file hash is supplied, recompute the protected pixels.
        data["result_sha256"]=data["files"]["figure.png"]=bundle.digest(output)
        qa.write_text(json.dumps(data),encoding="utf-8")
        result=bundle.verify(self.dest)
        self.assertEqual(result["status"],"fail")
        self.assertIn("像素",result["reason"])

    def test_composition_integrity(self):
        compose(single_device("mass_flow","standard"),self.dest)
        result=bundle.verify(self.dest)
        self.assertEqual(result["automatic"],"pass",result)
        path=self.dest/"figure.svg"
        path.write_bytes(path.read_bytes()+b" ")
        self.assertEqual(bundle.verify(self.dest)["status"],"fail")

    def test_directory_traversal(self):
        self.dest.mkdir()
        (self.dest.parent/"sensitive").write_text("outside")
        with self.assertRaises(ValueError):
            bundle.member(self.dest,"../sensitive")


if __name__=="__main__":
    unittest.main()
