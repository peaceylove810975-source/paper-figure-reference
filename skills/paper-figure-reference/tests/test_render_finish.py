"""PNG handoff and filter selection require no installed Blender."""
from pathlib import Path
import struct
import sys
import unittest
from unittest.mock import patch
import zlib

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import render_finish as finish


def block(kind, payload):
    return (struct.pack(">I", len(payload)) + kind + payload
            + struct.pack(">I", zlib.crc32(kind + payload)))


class RenderFinishTests(unittest.TestCase):
    def test_pixels_preserved_metadata_removed(self):
        start = b"\x89PNG\r\n\x1a\n" + block(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0))
        payload = block(b"IDAT", zlib.compress(b"\x00\x83\x49\x02\xac")) + block(b"IEND", b"")
        color = block(b"sRGB", b"\x00")
        notes = (block(b"tEXt", b"File\0sample.blend") + block(b"iTXt", b"Time\0example")
                 + block(b"eXIf", b"image metadata") + block(b"zTXt", b"Camera\0\0example"))
        cleaned = finish.publishable_png(start + notes + color + payload)
        self.assertEqual(cleaned, start + color + payload)
        self.assertEqual(finish.publishable_png(cleaned), cleaned)
        for bad in (cleaned[:-1], cleaned + b"invalid", b"non-image",
                    (start + notes + payload).replace(b"sample", b"change")):
            with self.assertRaises(ValueError):
                finish.publishable_png(bad)

    def test_explicit_modes_and_optional_library(self):
        with patch.object(finish, "oidn_api", side_effect=RuntimeError("unavailable")) as probe:
            self.assertEqual(finish.choose_filter("off"), "off")
            self.assertEqual(finish.choose_filter("bilateral"), "bilateral")
            probe.assert_not_called()
            self.assertEqual(finish.choose_filter("auto"), "bilateral")
            with self.assertRaisesRegex(RuntimeError, "OIDN"):
                finish.choose_filter("bounded")
        with patch.object(finish, "oidn_api", return_value=object()):
            self.assertEqual(finish.choose_filter("auto"), "bounded")
            self.assertEqual(finish.choose_filter("bounded"), "bounded")
            with self.assertRaises(ValueError):
                finish.choose_filter("unknown")


if __name__ == "__main__":
    unittest.main()
