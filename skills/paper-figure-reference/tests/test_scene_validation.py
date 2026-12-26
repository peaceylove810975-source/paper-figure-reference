"""The same parameter validation is usable from a plain Python interpreter."""
from pathlib import Path
import json
import sys
import unittest

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL / "scripts"))
from scene_validation import inspect_scene
from device_library import scene


class SceneSchemaTests(unittest.TestCase):
    def test_sample_scene_without_render(self):
        job = json.loads((SKILL/"examples/science-scene.json").read_text(encoding="utf-8"))
        result = inspect_scene(job)
        self.assertFalse(result["rendered"])
        self.assertEqual(result["part_count"], len(job["parts"]))
        self.assertEqual(result["materials"], sorted({p["material"] for p in job["parts"]}))

    def test_cutaway_and_ports(self):
        job = scene("tube_furnace",style="section")
        result = inspect_scene(job)
        self.assertTrue({"gas_in","gas_out"} <= set(result["declared_ports"]))
        self.assertEqual(result["render"]["style"], "section")

    def test_invalid_scene_inputs(self):
        for key in ("material","index","view","id"):
            job = scene("conductivity")
            first = job["parts"][0]
            if key=="material":
                first["material"] = "unknown-material"
            elif key=="index":
                first["faces"][0][0] = len(first["vertices"])
            elif key=="id":
                job["parts"][1]["id"] = first["id"]
            else:
                job["render"]["view_direction"] = [0,0,0]
            with self.subTest(case=key), self.assertRaises(ValueError):
                inspect_scene(job)


if __name__=="__main__":
    unittest.main()
