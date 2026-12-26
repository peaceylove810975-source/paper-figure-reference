import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PYTHON = [sys.executable, "-X", "utf8"]

def call(script, *args):
    return subprocess.run([*PYTHON, str(ROOT / "scripts" / script), *args], check=False,
                          text=True, capture_output=True)

class EntryTests(unittest.TestCase):
    def test_isolated_python_entry_has_local_scripts_and_diagnoses_missing_pillow(self):
        with tempfile.TemporaryDirectory() as d:
            entry = [sys.executable, "-I", "-B", "-S", "-X", "utf8",
                     str(ROOT / "scripts/figure.py")]
            catalog = subprocess.run([*entry, "catalog"], cwd=d, capture_output=True, encoding="utf-8")
            self.assertEqual(catalog.returncode, 0, catalog.stderr)
            self.assertEqual(json.loads(catalog.stdout)["devices"], 60)
            dest = Path(d) / "annotation"
            edit = subprocess.run([*entry, "annotate", "--job", str(ROOT / "examples/annotate-job.json"),
                                   "--outdir", str(dest)], cwd=d, capture_output=True, encoding="utf-8")
            self.assertEqual(edit.returncode, 2)
            self.assertIn("Pillow", edit.stderr)
            self.assertNotIn("Traceback", edit.stderr)
            self.assertFalse(dest.exists())

    def test_strict_composition_does_not_make_a_vector_substitute(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "unused"
            r = call("figure.py", "compose", "--device", "取样瓶", "--view", "section",
                     "--require-renders", "--outdir", str(dest))
            self.assertEqual(r.returncode, 2)
            self.assertIn("sample_bottle/section", r.stderr)
            self.assertFalse(dest.exists())

    def test_optional_atlas_diagnostic_reports_incomplete_and_damaged_pairs(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        self.addCleanup(sys.path.remove, str(ROOT / "scripts"))
        from figure import check_atlas
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            empty = check_atlas(root)
            self.assertEqual((empty["status"], empty["expected"]), ("missing", 216))
            folder = root/"conductivity"
            folder.mkdir()
            (folder/"section.json").write_text("{}", encoding="utf-8")
            half = check_atlas(root, True)
            self.assertEqual(half["incomplete_pairs"], ["conductivity/section"])
            (folder/"section.png").write_bytes(b"broken image")
            self.assertIsNone(check_atlas(root)["verified"])
            broken = check_atlas(root, True)
            self.assertEqual(broken["invalid_pairs"], ["conductivity/section"])
            self.assertEqual((broken["status"],broken["paired"],broken["verified"]), ("invalid",1,0))

    def test_actual_capability_checks_are_not_agent_certification(self):
        with tempfile.TemporaryDirectory() as d:
            r = call("figure.py", "doctor", "--workspace", d)
            self.assertEqual(r.returncode, 0, r.stderr)
            result = json.loads(r.stdout)
            self.assertTrue(result["write_readback"])
            self.assertEqual(result["client_skill_activation"], "unverified")
            self.assertEqual(result["model_vision"], "unverified")
            self.assertNotIn("blocked",result["route"])
            self.assertTrue(result["available"]["compose_svg"])
            self.assertFalse(result["requires_blender"]["annotate"])
            self.assertFalse(result["requires_blender"]["compose"])
            self.assertFalse(result["requires_blender"]["validate-scene"])
            if sys.platform == "win32":
                snapshot = result["memory_snapshot"]
                self.assertGreater(snapshot["physical_total_mib"], 0)
                self.assertGreaterEqual(snapshot["commit_available_mib"], 0)
                self.assertLessEqual(snapshot["physical_available_mib"], snapshot["physical_total_mib"])

    def test_invalid_threads_do_not_start_renderer(self):
        with tempfile.TemporaryDirectory() as d:
            dest = Path(d) / "never-created"
            r = call("figure.py","render","--job",str(ROOT / "examples/render-job.json"),
                     "--outdir",str(dest),"--threads","0")
            self.assertNotEqual(r.returncode,0)
            self.assertIn("--threads", r.stderr)
            self.assertFalse(dest.exists())

    def test_device_catalog_and_preview(self):
        result = call("figure.py","catalog")
        self.assertEqual(result.returncode,0,result.stderr)
        data = json.loads(result.stdout)
        self.assertEqual(data["devices"],60)
        self.assertEqual(data["default_views"],["standard","side","isometric"])
        self.assertEqual(data["extended_views"],["section","transparent","exploded"])
        result = call("figure.py","catalog","--device","高温电导池","--view","section")
        self.assertEqual(result.returncode,0,result.stderr)
        self.assertIn("electrode_0",json.loads(result.stdout)["visible_parts"])
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)/"flow"
            result = call("figure.py","compose","--device","质量流量控制器","--outdir",str(out))
            self.assertEqual(result.returncode,0,result.stderr)
            self.assertTrue((out/"figure.svg").is_file())
            self.assertEqual(json.loads((out/"job.json").read_text(encoding="utf8"))["devices"][0]["device"],"mass_flow")
        self.assertNotEqual(call("figure.py","catalog","--device","../conductivity").returncode,0)

    def test_unified_check_rejects_invalid_preview(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "bad.svg").write_text("<bad/>")
            job = root / "job.json"
            job.write_text(json.dumps({"figure": "bad.svg", "outdir": "audit"}))
            r = call("figure.py", "check", "--job", str(job))
            self.assertEqual(r.returncode, 1)
            self.assertEqual(json.loads(r.stdout)["status"], "fail")
            self.assertTrue((root / "audit" / "check.md").is_file())

    def test_high_temperature_topics_and_existing_hits(self):
        cases = [
            (["电导率"], ["HTEC-01", "HTEC-02"]),
            (["坩埚"], ["HTEC-01"]),
            (["--topic", "高温电化学", "毛细管"], ["HTEC-02"]),
            (["molten", "salt", "conductivity"], ["HTEC-01", "HTEC-02"]),
            (["XRD-04"], ["XRD-04", "10.1002/anie.202509209"]),
            (["XRD-NONEXISTENT-573"], ["未命中"]),
        ]
        for args, expected in cases:
            with self.subTest(args=args):
                r = call("find_figures.py", *args)
                self.assertEqual(r.returncode, 0, r.stderr)
                for x in expected:
                    self.assertIn(x, r.stdout)
                if "坩埚" in args:
                    self.assertNotIn("HTEC-02", r.stdout)
                if args[0].startswith("XRD"):
                    self.assertNotIn("HTEC-", r.stdout)

    def test_original_191_images_match_local_index(self):
        ref = ROOT / "references"
        rows = [json.loads(line) for line in (ref / "案例索引.jsonl").read_text(encoding="utf-8-sig").splitlines() if line]
        self.assertEqual(len(rows), 191)
        for row in rows:
            with self.subTest(case=row["id"]):
                self.assertTrue((ref / row["guide"]).is_file())
                self.assertEqual(hashlib.sha256((ref / row["preview"]).read_bytes()).hexdigest(), row["sha256"])

if __name__ == "__main__":
    unittest.main()
