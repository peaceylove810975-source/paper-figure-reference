"""Compare generated tiny examples. No external renderer or corpus needed."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import figure_compare

try:
    from PIL import Image
except ImportError:
    Image = None


@unittest.skipIf(Image is None, "PNG comparison needs Pillow")
class CompareTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.bundle = root / "run"
        self.bundle.mkdir()
        self.ref = root / "cell.png"
        self.target = self.bundle / "figure.png"
        self.img = Image.new("RGBA", (80, 104), (15,40,60,0))
        self.img.save(self.ref, compress_level=1)
        self.img.save(self.target, compress_level=9)
        ref = patch.object(figure_compare,"REFERENCE",root)
        ref.start()
        self.addCleanup(ref.stop)

    def test_same_pixels_different_compression(self):
        data = figure_compare.compare(self.bundle,"cell")
        self.assertTrue(data["exact"])
        self.assertEqual(data["changed_pixels"],0)
        self.assertNotEqual(data["actual"]["sha256"],data["reference"]["sha256"])

    def test_checks_rgb_under_alpha_and_alpha(self):
        self.img.putpixel((79,103),(16,40,60,0))
        self.img.putpixel((0,0),(15,40,60,255))
        self.img.save(self.target)
        data = figure_compare.compare(self.bundle,"cell")
        self.assertFalse(data["exact"])
        self.assertEqual(data["changed_pixels"],2)
        self.assertEqual(data["pixels_delta_ge_32"],1)
        self.assertEqual(data["max_channel_delta"],255)
        self.assertEqual(data["mean_max_delta"],256/(80*104))

    def test_no_rescaling_or_custom_reference(self):
        self.img.crop((0,0,79,104)).save(self.target)
        data = figure_compare.compare(self.bundle,"cell")
        self.assertFalse(data["exact"])
        self.assertIn("reason",data)
        with self.assertRaises(ValueError):
            figure_compare.compare(self.bundle,"../cell")


if __name__ == "__main__":
    unittest.main()
