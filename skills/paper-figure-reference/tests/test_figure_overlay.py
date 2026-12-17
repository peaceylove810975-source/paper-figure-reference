import base64
import hashlib
import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
import zlib

ROOT = Path(__file__).resolve().parents[1]


def png():
    width, height = 160, 100
    def chunk(kind, value):
        return (struct.pack(">I", len(value)) + kind + value
                + struct.pack(">I", zlib.crc32(kind + value)))
    row = b"\0" + b"\x32\x66\x80" * 80 + b"\xf0\xb0\x75" * 80
    return (b"\x89PNG\r\n\x1a\n"
            + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(row * height)) + chunk(b"IEND", b""))


class OverlayTests(unittest.TestCase):
    def test_cli_preserves_source_and_reports_actual_conflicts(self):
        with tempfile.TemporaryDirectory() as work:
            root = Path(work)
            source = root / "input.png"
            spec = root / "labels.json"
            out = root / "overlay.svg"
            report = root / "overlay.qa.json"
            source.write_bytes(png())
            spec.write_text(json.dumps({
                "mode": "preserve",
                "labels": [{"id": "A", "text": "Probe", "xy": [.3, .3], "side": "left"},
                           {"id": "B", "text": "Probe B", "xy": [.3, .3], "side": "right"}],
                "protected_rects": [[.25, .25, .35, .35]],
            }), encoding="utf-8")
            cmd = [sys.executable, str(ROOT / "scripts/figure_overlay.py"), "--source", str(source),
                   "--spec", str(spec), "--out", str(out), "--report", str(report)]
            subprocess.run(cmd, check=True, capture_output=True)
            tree = ET.parse(out)
            embedded = tree.getroot().find("{http://www.w3.org/2000/svg}image")
            href = embedded.attrib["{http://www.w3.org/1999/xlink}href"]
            self.assertEqual(base64.b64decode(href.split(",", 1)[1]), png())
            self.assertEqual(source.read_bytes(), png())
            result = json.loads(report.read_text())
            self.assertEqual(result["source_sha256"], hashlib.sha256(png()).hexdigest())
            self.assertEqual(result["label_count"], 2)
            warning_types = {w["type"] for w in result["warnings"]}
            self.assertTrue({"anchors_too_close", "protected_region_touched"} <= warning_types)
            before = out.read_bytes()
            self.assertNotEqual(subprocess.run(cmd, capture_output=True).returncode, 0)
            self.assertEqual(out.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()
