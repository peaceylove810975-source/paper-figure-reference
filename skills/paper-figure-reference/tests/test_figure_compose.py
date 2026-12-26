import base64
import hashlib
import json
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET
import zlib

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import compose_assets
import compose_type
from figure_compose import compose, demo_job, Diagram
from figure_overlay import SVG, XLINK, image_size


def png_bytes(n=64):
    """A synthetic square on a transparent canvas, produced entirely with stdlib."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    row = b"\0" + b"\0" * 32 + b"\x1a\x64\x77\xff" * (n - 16) + b"\0" * 32
    empty = bytes(1 + n * 4)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(empty * 8 + row * (n - 16) + empty * 8)) + chunk(b"IEND", b""))


class CompositionTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.dest = self.base / "delivery"
        directory = patch.object(compose_assets, "ASSETS", self.base)
        directory.start()
        self.addCleanup(directory.stop)

    def example(self):
        return json.loads((ROOT / "examples" / "compose-job.json").read_text(encoding="utf-8"))

    def prerender(self):
        base = self.base / "renders" / "conductivity"
        base.mkdir(parents=True, exist_ok=True)
        png = png_bytes()
        (base / "section.png").write_bytes(png)
        metadata = {"device": "conductivity", "view":"section", "width": 64, "height": 64, "sha256": hashlib.sha256(png).hexdigest(),
                    "parts": [{"id": "electrode_0", "label": "Electrode",
                               "visibility": "visible", "anchor_px": [24, 32]}]}
        path = base / "section.json"
        path.write_text(json.dumps(metadata), encoding="utf-8")
        job = {"size": [1600, 1000], "language": "en", "require_renders": True,
               "devices": [{"id": "cell", "device": "conductivity",
                            "view": "section", "box": [400, 100, 800, 800]}],
               "labels": [{"target": "cell.electrode_0", "en": "Electrode", "side": "left"}]}
        return job, path, metadata, png

    def test_device_identity_and_side_anchors(self):
        _, path, meta, _ = self.prerender()
        for wrong in (dict(meta,device="analyzer"),dict(meta,device_id="mass_flow"),
                      dict(meta,view="standard"),{k:v for k,v in meta.items() if k!="device"}):
            path.write_text(json.dumps(wrong), encoding="utf-8")
            with self.assertRaisesRegex(ValueError,"标识"):
                compose_assets.load_asset("conductivity","section")
        part=meta["parts"][0]
        part["side_anchors_px"]={"left":[12,36]}
        path.write_text(json.dumps(meta),encoding="utf-8")
        a=compose_assets.load_asset("conductivity","section")
        self.assertEqual(a.point("electrode_0","left"),(12,36))
        self.assertEqual(a.point("electrode_0","right"),(24,32))
        part["side_anchors_px"]={"left":[70,36]}
        path.write_text(json.dumps(meta),encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"越界"):
            compose_assets.load_asset("conductivity","section")

    def test_published_bounds_keep_leaders_stable_without_pillow(self):
        job, path, meta, _ = self.prerender()
        meta["bounds_px"] = [8, 8, 56, 56]
        path.write_text(json.dumps(meta), encoding="utf-8")
        diagram = Diagram(job)
        with patch.dict(sys.modules, {"PIL": None, "resvg_py": None}):
            std = Diagram(job)
            self.assertEqual(std.devices["cell"]["bounds"], (500, 200, 1100, 800))
            self.assertIsNone(std.devices["cell"]["asset"].alpha)
            self.assertEqual(diagram.parts, std.parts)
            for bad in ([8, 8, 24, 56], [9.5, 1, 56, 56], [8, 8, 56, 65], [56, 8, 8, 56]):
                path.write_text(json.dumps(dict(meta, bounds_px=bad)), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "边界"):
                    Diagram(job)
        if diagram.devices["cell"]["asset"].alpha is not None:
            path.write_text(json.dumps(dict(meta, bounds_px=[0, 0, 64, 64])), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "前景边界与 PNG 不符"):
                Diagram(job)

    def test_stdlib_projection_and_no_overwrite(self):
        with patch.dict(sys.modules, {"resvg_py": None, "PIL": None}):
            result = compose(demo_job(), self.dest)
            self.assertIsNone(result["png"])
            self.assertEqual(result["fallback_count"], 1)
            self.assertFalse((self.dest / "figure.png").exists())
            doc = ET.parse(result["svg"])
            self.assertTrue(doc.findall(f".//{{{SVG}}}polygon[@data-part]"))
            self.assertEqual(len(doc.findall(f".//{{{SVG}}}circle")), 6)
            self.assertFalse(doc.findall(f".//{{{SVG}}}title"))
            report = json.loads(Path(result["check"]).read_text(encoding="utf-8"))
            self.assertEqual(report["status"], "pending")
            self.assertFalse(report["glyphs_checked"])
            self.assertEqual(len(report["labels"]), 6)
            self.assertIn("vector_fallback", (self.dest / "check.md").read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                compose(demo_job(), self.dest)

    def test_prerender_anchor_transform_embedded_png_and_replay(self):
        job, _, _, png = self.prerender()
        with patch.dict(sys.modules, {"resvg_py": None}):
            result = compose(job, self.dest)
        doc = ET.parse(result["svg"])
        embedded = doc.find(f".//{{{SVG}}}image").get(f"{{{XLINK}}}href")
        self.assertEqual(base64.b64decode(embedded.split(",")[1]), png)
        report = json.loads(Path(result["check"]).read_text(encoding="utf-8"))
        self.assertEqual(report["fallback_count"], 0)
        self.assertEqual(report["labels"][0]["anchor"], [700, 500])
        self.assertEqual(json.loads((self.dest / "job.json").read_text(encoding="utf-8")), job)
        for name, digest in report["files"].items():
            self.assertEqual(hashlib.sha256((self.dest / name).read_bytes()).hexdigest(), digest)

    def test_requires_every_supplied_digest_to_match(self):
        job, path, meta, _ = self.prerender()
        digest = meta.pop("sha256")
        for fields in ({"sha256": digest}, {"png_sha256": digest},
                       {"sha256": digest, "png_sha256": digest}):
            with self.subTest(fields=fields):
                path.write_text(json.dumps(dict(meta, **fields)), encoding="utf-8")
                self.assertEqual(compose_assets.load_asset("conductivity", "section").kind, "prerender")
        for fields in ({}, {"sha256": None}, {"png_sha256": "wrong"}, {"sha256": "wrong"},
                       {"sha256": digest, "png_sha256": "wrong"},
                       {"sha256": "wrong", "png_sha256": digest}):
            with self.subTest(fields=fields):
                path.write_text(json.dumps(dict(meta, **fields)), encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "摘要"):
                    compose(job, self.dest)
                self.assertFalse(self.dest.exists())

    def test_missing_incomplete_bad_dimensions_and_bad_anchors(self):
        with self.assertRaisesRegex(ValueError, "缺少预渲染"):
            compose(dict(demo_job(), require_renders=True), self.dest)
        job, path, metadata, _ = self.prerender()
        for bad in [dict(metadata, height=18), dict(metadata, png_sha256="wrong"),
                    dict(metadata, device_id="analyzer"), dict(metadata, view="side"),
                    dict(metadata, parts=metadata["parts"] * 2),
                    dict(metadata, parts=[dict(metadata["parts"][0], visibility="hidden")]),
                    dict(metadata, parts=[dict(metadata["parts"][0], anchor_px=[64, 15])])]:
            with self.subTest(bad=bad):
                path.write_text(json.dumps(bad), encoding="utf-8")
                with self.assertRaises(ValueError):
                    compose(job, self.dest)
                self.assertFalse(self.dest.exists())
        path.unlink()
        with self.assertRaisesRegex(ValueError, "不完整"):
            compose(job, self.dest)

    def test_device_ports_and_arrows(self):
        job = self.example()
        with patch.dict(sys.modules, {"resvg_py": None}):
            result = compose(job, self.dest)
        self.assertEqual(result["fallback_count"], 3)
        report = json.loads(Path(result["check"]).read_text(encoding="utf-8"))
        self.assertEqual([link["from"] for link in report["links"]], ["controller.outlet", "furnace.gas_out"])
        doc = ET.parse(result["svg"])
        self.assertEqual(len(doc.findall(f".//{{{SVG}}}g[@id='pipes']//{{{SVG}}}polygon")), 2)
        job["links"][0]["from"] = "controller.electronic_head"
        with self.assertRaisesRegex(ValueError, "端口"):
            Diagram(job)

    def test_bad_layout_and_missing_parts(self):
        job, _, _, _ = self.prerender()
        for change, reason in [
            ({"target": "cell.guess"}, "找不到设备部件"),
            ({"via": [[-10, 200]]}, "越界"),
            ({"at": [5, 10]}, "越界"),
            ({"side": "top"}, "side"),
            ({"at": [900, 60]}, "空间不足"),
        ]:
            with self.subTest(change=change):
                invalid = dict(job, labels=[dict(job["labels"][0], **change)])
                with self.assertRaisesRegex(ValueError, reason):
                    compose(invalid, self.dest)
                self.assertFalse(self.dest.exists())
        with self.assertRaisesRegex(ValueError, "重复"):
            Diagram(dict(job, devices=job["devices"] * 2))
        with self.assertRaisesRegex(ValueError, "未知设备"):
            Diagram(dict(job, devices=[dict(job["devices"][0], device="../conductivity")]))

    def test_leader_crossing_and_label_collision(self):
        job, path, meta, _ = self.prerender()
        meta["parts"].append({"id": "lead_0", "visibility": "visible", "anchor_px": [24, 16]})
        path.write_text(json.dumps(meta), encoding="utf-8")
        job["labels"][0]["at"] = [380, 200]
        job["labels"].append({"target": "cell.lead_0", "side": "left", "en": "Lead", "at": [380, 700]})
        with self.assertRaisesRegex(ValueError, "相交"):
            Diagram(job)
        job["labels"][1]["at"] = [380, 200]
        with self.assertRaisesRegex(ValueError, "文字重叠"):
            Diagram(job)

    def test_no_cjk_font_uses_supplied_english(self):
        with patch.object(compose_type, "font_candidates", return_value=[]):
            drawing = Diagram(demo_job())
            self.assertEqual(drawing.type.lang, "en")
            self.assertTrue(any("英文标注" in warning for warning in drawing.warnings))
            self.assertTrue(all(line["lang"] == "en" for line in drawing.type.lines))

    def test_png_and_font_readback_when_available(self):
        try:
            import resvg_py
            import PIL
        except ImportError:
            self.skipTest("resvg-py and Pillow not installed")
        result = compose(demo_job(), self.dest)
        report = json.loads(Path(result["check"]).read_text(encoding="utf-8"))
        self.assertEqual(image_size(Path(result["png"]).read_bytes()), ("image/png", 3200, 1920))
        self.assertTrue(report["render"]["pixels_checked"])
        if report["language"] == "bilingual":
            self.assertEqual(report["render"]["nonempty_text_rows"], 12)
            self.assertIn("铂电极", Path(result["svg"]).read_text(encoding="utf-8"))
        job, path, metadata, _ = self.prerender()
        from PIL import Image
        raster = compose(job, self.base / "raster")
        with Image.open(raster["png"]) as image:
            self.assertEqual(image.convert("RGB").getpixel((900, 500)), (26, 100, 119))
            self.assertEqual(image.convert("RGB").getpixel((410, 110)), (255, 255, 255))
        metadata["parts"][0]["anchor_px"] = [1, 1]
        path.write_text(json.dumps(metadata), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "透明区"):
            Diagram(job)


if __name__ == "__main__":
    unittest.main()
