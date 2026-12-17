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
    def test_actual_capability_checks_are_not_agent_certification(self):
        with tempfile.TemporaryDirectory() as d:
            r = call("figure.py", "doctor", "--workspace", d)
            self.assertEqual(r.returncode, 0, r.stderr)
            result = json.loads(r.stdout)
            self.assertTrue(result["write_readback"])
            self.assertEqual(result["client_skill_activation"], "unverified")
            self.assertEqual(result["model_vision"], "unverified")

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
