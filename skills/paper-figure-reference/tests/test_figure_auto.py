"""Offline acceptance tests using the same inputs a recipient receives."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
import figure
import figure_auto as auto
import figure_view
import figure_workflow
import setup_blender
from figure_bundle import verify

EX=ROOT/"examples"
STAGE=EX/"new-stage"
SAVED=STAGE/"scene.json"


class Routes(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.out=self.root/"output"
        p=argparse.ArgumentParser()
        auto.parser(p.add_subparsers())
        self.parser=p

    def dispatch(self,*args):
        args=self.parser.parse_args(["auto",*map(str,args),"--outdir",str(self.out)])
        result=auto.auto(args)
        saved=figure.read_json(self.out/"auto.json")
        self.assertEqual(result,{**saved,"outdir":str(self.out)})
        return result

    def clone(self):
        target=self.root/"data"
        shutil.copytree(STAGE,target)
        return target/"scene.json"

    def test_unknown_is_not_guessed_and_does_not_launch(self):
        with patch.object(auto,"find_blender",side_effect=AssertionError):
            report=self.dispatch("--device","自研特种转台","--view","section")
        self.assertEqual(report["status"],"needs_structure")
        self.assertIsNone(report["figure"])
        self.assertEqual([p.name for p in self.out.iterdir()],["auto.json"])

    def test_partial_template_does_not_borrow_the_standard_view(self):
        info=self.dispatch("--device","压力表","--view","section","--no-blender")
        self.assertEqual(info["status"],"needs_structure")
        self.assertFalse(info["png"])

    def test_name_collision_in_composition_never_substitutes(self):
        data=figure.read_json(EX/"compose-job.json")
        data["devices"][1]["device"]="custom_apparatus"
        figure.save(self.root/"job.json",data)
        info=self.dispatch("--job",self.root/"job.json","--no-blender")
        self.assertEqual(info["status"],"needs_structure")
        self.assertFalse((self.out/"figure.svg").exists())

    @unittest.skipUnless((ROOT/"assets/renders/graphite_cup/standard.png").exists(),"full atlas only")
    def test_no_blender_chooses_exact_verified_library_view(self):
        with patch.object(auto,"find_blender",side_effect=AssertionError):
            data=self.dispatch("--device","石墨坩埚","--no-blender")
        self.assertEqual(data["source"],"prerender")
        self.assertEqual(data["metrics"]["fallback_count"],0)
        self.assertEqual(figure.read_json(self.out/"check.json")["assets"][0]["device"],"graphite_cup")

    def test_missing_asset_never_creates_vector_substitute(self):
        with patch("compose_assets.ASSETS", self.root), patch("device_library.svg",side_effect=AssertionError):
            data=self.dispatch("--device","管式炉","--no-blender")
        self.assertEqual(data["status"],"needs_renderer")
        self.assertTrue((self.out/"draw.json").is_file())
        self.assertFalse((self.out/"figure.svg").exists())

    def test_requires_model_saves_checked_inputs_without_substituting(self):
        data=self.dispatch("--job",STAGE/"draw.json","--model-required","--no-blender")
        self.assertEqual(data["status"],"needs_renderer")
        self.assertFalse(data["model"])
        self.assertNotIn("portable",data)
        self.assertEqual(figure.read_json(self.out/"scene.json"),figure.read_json(SAVED))
        self.assertEqual(figure.read_json(self.out/"draw.json"),figure.read_json(STAGE/"draw.json"))
        self.assertFalse((self.out/"figure.png").exists())

    def test_no_download_when_blender_absent(self):
        with patch.object(auto,"find_blender",return_value={"supports_workflow":False,"status":"unavailable"}), \
                patch.object(auto,"hardware",return_value={"cpu_count":8}), \
                patch.object(setup_blender,"download",side_effect=AssertionError), \
                patch.object(auto.platform,"system",return_value="Windows"), \
                patch.object(auto.platform,"machine",return_value="AMD64"):
            data=self.dispatch("--job",EX/"science-scene.json")
        self.assertTrue(data["portable"]["requires_consent"])
        self.assertFalse(data["portable"]["downloaded"])
        self.assertEqual(data["status"],"needs_renderer")

    def test_low_commit_defers_even_with_a_model_request(self):
        with patch.object(auto,"hardware",return_value={"cpu_count":8,"commit_available_mib":640}), \
                patch.object(auto,"find_blender",side_effect=AssertionError):
            data=self.dispatch("--job",EX/"render-job.json","--model-required")
        self.assertEqual(data["status"],"resources_busy")
        self.assertFalse((self.out/"model.blend").exists())

    def test_renderer_failure_cannot_create_a_fake_model(self):
        failure=subprocess.CalledProcessError(7,["blender"])
        with patch.object(auto,"renderer",return_value=(Path("blender"),{"threads":2})), \
                patch.object(figure,"render_scene",side_effect=failure):
            data=self.dispatch("--job",STAGE/"draw.json","--model-required")
        self.assertEqual(data["status"],"render_failed")
        self.assertFalse(data["model"])
        self.assertFalse(data["png"])

    def test_bad_and_ambiguous_data_never_select_a_binary(self):
        for i,doc in enumerate(({"scene":"x","blender":"anything"},{"scene":"x","source":"y"},
                                {"scene":"x","command":"go"},{"devices":[]},{"parts":[]})):
            path=self.root/(str(i)+".json")
            figure.save(path,doc)
            with self.subTest(doc=doc),patch.object(auto,"find_blender",side_effect=AssertionError):
                with self.assertRaises(ValueError):
                    self.dispatch("--job",path)
                self.assertFalse(self.out.exists())

    def test_existing_dir_never_overwritten(self):
        self.out.mkdir()
        (self.out/"keep").write_text("keep")
        with self.assertRaises(FileExistsError):
            self.dispatch("--device","管式炉","--no-blender")
        self.assertEqual((self.out/"keep").read_text(),"keep")

    @unittest.skipUnless(figure.importlib.util.find_spec("PIL"),"requires Pillow")
    def test_annotations_bypass_blender_and_protect_source(self):
        with patch.object(auto,"find_blender",side_effect=AssertionError):
            data=self.dispatch("--job",EX/"annotate-job.json","--blender","invalid")
        self.assertEqual(data["route"],"annotate")
        self.assertEqual(data["metrics"]["outside_changed_pixels"],0)
        self.assertEqual(data["metrics"]["labels"],11)

    @unittest.skipUnless(figure.importlib.util.find_spec("PIL"),"requires Pillow")
    def test_source_is_only_inspected(self):
        with patch.object(auto,"find_blender",side_effect=AssertionError):
            data=self.dispatch("--source",EX/"annotate-source.png","--footer-lines","2")
        self.assertEqual(data["status"],"inspection_only")
        self.assertEqual(data["modified_pixels"],0)
        self.assertTrue((self.out/"inspect.json").is_file())
        self.assertFalse((self.out/"figure.png").exists())

    def test_prepared_view_can_be_relabelled_without_a_renderer(self):
        source=self.clone()
        scene=figure.read_json(source)
        item=next(v for v in scene["parts"] if v["id"]=="ram")
        item["label"]="Loading rod"
        source.write_text(json.dumps(scene),"utf-8")
        with patch.object(auto,"find_blender",side_effect=AssertionError):
            data=self.dispatch("--job",source.parent/"draw.json","--no-blender")
        self.assertEqual(data["route"],"reuse_view")
        self.assertFalse(data["model"])
        self.assertFalse((self.out/"model.blend").exists())
        self.assertEqual((self.out/"model.png").read_bytes(),(STAGE/"scene.view.png").read_bytes())
        svg=ET.parse(self.out/"figure.svg")
        self.assertIn("Loading rod",[n.text for n in svg.iter()])
        self.assertEqual(verify(self.out)["automatic"],"pass")
        (self.out/"scene.view.png").write_bytes(b"damaged")
        self.assertEqual(verify(self.out)["automatic"],"fail")

    def test_matching_requirements_include_camera_and_appearance(self):
        scene=figure.read_json(SAVED)
        key=figure_view.scene_id(scene)
        for patcher in (
            lambda x:x["parts"][1].update(material="steel"),
            lambda x:x["parts"][0].update(position=[0,0,0]),
            lambda x:x["render"].update(view_direction=[-1,-1,1]),
            lambda x:x["render"].update(samples=1),
            lambda x:x.update(unit="m"),
            lambda x:x.update(evidence="New assembly")
        ):
            instance=json.loads(json.dumps(scene))
            patcher(instance)
            self.assertNotEqual(key,figure_view.scene_id(instance))
            with self.assertRaisesRegex(ValueError,"场景参数"):
                figure_view.load(SAVED,instance)

    def test_changed_camera_will_not_use_a_saved_view(self):
        path=self.clone()
        scene=figure.read_json(path)
        scene["render"]["view_direction"][0]*=-1
        path.write_text(json.dumps(scene),"utf8")
        data=self.dispatch("--job",path.parent/"draw.json","--no-blender")
        self.assertEqual(data["status"],"needs_renderer")
        self.assertIn("旧视图",data["detail"])
        self.assertFalse((self.out/"figure.svg").exists())

    def test_reject_corrupt_or_partial_portable_record(self):
        src=self.clone()
        scene=figure.read_json(src)
        header,pixels=figure_view.companions(src)
        pixels.write_bytes(b"corrupt")
        with self.assertRaisesRegex(ValueError,"PNG"):
            figure_view.load(src,scene)
        record=figure.read_json(header)
        record["projection"]["parts"][0]["anchor_px"]=[1,2]
        header.write_text(json.dumps(record),"utf8")
        with self.assertRaisesRegex(ValueError,"记录摘要"):
            figure_view.load(src,scene)
        header.unlink()
        with self.assertRaisesRegex(ValueError,"缺失"):
            figure_view.load(src,scene)

    def test_not_possible_to_substitute_a_new_label_id(self):
        job={"scene":str(SAVED),"label_ids":["missing_part"]}
        figure.save(self.root/"job.json",job)
        with self.assertRaisesRegex(ValueError,"label_ids"):
            self.dispatch("--job",self.root/"job.json","--no-blender")

    @unittest.skipUnless(figure.importlib.util.find_spec("PIL"),"requires alpha readback")
    def test_direct_layout_clears_projected_fasteners(self):
        scene=figure.read_json(SAVED)
        pixels,meta,_=figure_view.load(SAVED,scene)
        wish=figure.read_json(STAGE/"draw.json")["label_ids"]
        parts={p["id"]:p for p in meta["parts"]}
        _,_,report=figure_view.direct(pixels,dict(meta,parts=[parts[k] for k in wish]),meta["parts"])
        line=next(a for a in report["anchors"] if a["target"]=="scene.right_block")
        left=report["source_bbox_svg"][0]
        for key in ("rf_drive","rb_drive","rf_fastener","rb_fastener"):
            x,y=parts[key]["anchor_px"]
            self.assertGreater(figure_view.line_distance([x+left,y],*line["path"][-2:]),32)
        self.assertFalse(report["warnings"])
        self.assertEqual(report["label_count"],6)

    def test_cli_emits_json_with_exit_code_two_if_no_model(self):
        run=subprocess.run([sys.executable,"-B","-X","utf8",str(ROOT/"scripts/figure.py"),
                            "auto","--job",str(STAGE/"draw.json"),"--no-blender","--model-required",
                            "--outdir",str(self.out)],capture_output=True,timeout=40)
        self.assertEqual(run.returncode,2,run.stderr[:500])
        self.assertEqual(json.loads(run.stdout)["status"],"needs_renderer")


class Discovery(unittest.TestCase):
    def test_incompatible_path_does_not_hide_working_install(self):
        a,b=Path("first"),Path("second")
        def version(path):
            return {"status":"available","path":path,
                    "version":"Blender 3.6.0" if path=="first" else "Blender 4.5.18 LTS"}
        with patch.object(setup_blender,"candidate_paths",return_value=iter((a,b))), \
                patch.object(setup_blender,"portable_candidate",return_value=None), \
                patch.object(figure_workflow,"executable",side_effect=version), \
                patch.object(setup_blender,"smoke") as verify:
            result=figure_workflow.find_blender(verify_startup=True)
        self.assertTrue(result["supports_workflow"])
        self.assertEqual(result["path"],"second")
        verify.assert_called_once_with(b,workflow=True)

    def test_working_version_but_no_cycles_is_not_usable(self):
        with patch.object(setup_blender,"candidate_paths",return_value=iter((Path("build"),))), \
                patch.object(setup_blender,"portable_candidate",return_value=None), \
                patch.object(figure_workflow,"executable",
                    return_value={"version":"Blender 4.5.18 LTS","status":"available"}), \
                patch.object(setup_blender,"smoke",side_effect=ValueError("no cycles")):
            self.assertFalse(figure_workflow.find_blender(verify_startup=True)["supports_workflow"])

    def test_explicit_program_must_be_absolute(self):
        with patch.object(figure_workflow,"executable",side_effect=AssertionError):
            self.assertFalse(figure_workflow.find_blender(Path("blender"))["supports_workflow"])

    def test_candidate_path_does_not_trust_current_directory(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp).resolve()
            for folder in ("job","install"):
                binary=base/folder/"blender.exe"
                binary.parent.mkdir()
                binary.write_bytes(b"fixture")
            paths=os.pathsep.join(map(str,[base/"job",base/"install"]))
            with patch.object(setup_blender.platform,"system",return_value="Windows"), \
                    patch.object(Path,"cwd",return_value=base/"job"), \
                    patch.dict(os.environ,{"PATH":paths,"ProgramFiles":"","ProgramW6432":"","ProgramFiles(x86)":""}):
                self.assertEqual(list(setup_blender.candidate_paths(None)),[base/"install"/"blender.exe"])


if __name__=="__main__":
    unittest.main()
