"""Synthetic tests for paired projections, evidence, scale, and local resumption."""
import copy
from argparse import Namespace
import importlib.util
import json
import math
from pathlib import Path
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from studio_fit import solve,read_job,references,starter
from studio_geometry import compile_scene,sha,canonical
from studio_glb import glb_bytes
from studio import read_blueprint,generate,resolve_candidates
from studio_audit import assess,difference,expectation,inverse
from studio_resume import checkpoint,restore
from studio_catalog import plan

PAIRED=ROOT/"examples"/"paired"
CAN_RASTER=importlib.util.find_spec("PIL") is not None


def example():
    return read_blueprint(PAIRED/"observations.json")


def minimal():
    return dict(blueprint=1,unit="relative",evidence="Synthetic cube",
                parts=[dict(id="fixture",kind="box",size=[4,3,2],center=[0,0,1])])


def args(**more):
    return Namespace(**(dict(no_blender=True,draft=True,model_required=False,blender=None,
                             reference=None,side_reference=None,threads=None)|more))


class Fit(unittest.TestCase):
    def test_real_orthographic_pair_and_glb_scale(self):
        data=solve(example())
        fit=data["reconstruction"]["fit"]
        self.assertEqual((len(fit["matched"]),fit["max_residual_px"]),(17,0))
        self.assertAlmostEqual(fit["mm_per_unit"],.5)
        s=compile_scene(data)
        self.assertAlmostEqual(s.meshes[0].spec["size"][1],300.)
        self.assertAlmostEqual(s.meshes[5].spec["xy"][1],-13.)
        self.assertAlmostEqual(s.meshes[8].spec["xy"][1],85.)
        scale=s.calibration["mm_per_unit"]
        self.assertAlmostEqual(s.meshes[0].spec["size"][2]*scale,21)
        g=glb_bytes(s)
        header=json.loads(g[20:20+struct.unpack_from("<I",g,12)[0]])
        self.assertEqual(header["extras"]["meters_per_unit"],.0005)
        # Surface tags are separate GLB primitives. A beveled base face
        # alone is narrower than the pedestal's complete outer envelope.
        spans=[header["accessors"][prim["attributes"]["POSITION"]]
               for prim in header["meshes"][0]["primitives"]]
        for i,size in enumerate((.26,.021,.15)):
            actual=max(a["max"][i] for a in spans)-min(a["min"][i] for a in spans)
            self.assertAlmostEqual(actual,size,places=6)

    @unittest.skipUnless(CAN_RASTER,"Pillow required")
    def test_reference_pair_binding(self):
        s=compile_scene(solve(example()))
        self.assertEqual(references(s,PAIRED/"front.png",PAIRED/"side.png"),"matched")
        with self.assertRaises(ValueError):
            references(s,PAIRED/"front.png",None)
        with self.assertRaises(ValueError):
            references(s,PAIRED/"front.png",PAIRED/"front.png")

    def test_conflicting_evidence(self):
        for i in range(10):
            doc=example()
            p=doc["parts"][5]
            view=doc["side"]
            if i==0: p["side_trace"]["top"]+=8
            if i==1: p["side_trace"]["width"]*=1.3
            if i==2: view["reference"]["source_sha256"]=doc["reference"]["source_sha256"]
            if i==3: view["azimuth"]=85
            if i==4: view["same_length_px"]=[75,100]
            if i==5: doc["reference"]["scale"]["b"][1]+=5
            if i==6: view["tolerance_px"]=True
            if i==7: p["trace"]["depth"]=60
            if i==8: doc["parts"][0]["depth_size"]=30
            if i==9: view["reference"]["scale"]["mm"]=-5
            with self.subTest(i=i),self.assertRaises(ValueError):
                solve(doc)

    def test_front_without_scale_and_solved_input_tamper(self):
        j=example()
        j.pop("side")
        j["reference"].pop("scale")
        p=j["parts"][5]
        p.pop("side_trace")
        p["trace"]["depth"]=-13
        j["parts"]=[p]
        j.pop("relations")
        sol=solve(j)
        self.assertEqual(sol["reconstruction"]["fit"]["unpaired"],["left_post"])
        self.assertNotIn("mm_per_unit",compile_scene(sol).calibration)
        sol["parts"][0]["trace"]["depth"]=22.4
        with self.assertRaisesRegex(ValueError,"重算"):
            compile_scene(sol)

    def test_canted_left_view_and_linked_bend(self):
        data=example()
        data.pop("relations")
        doc=data["side"]
        doc.update(azimuth=-90,elevation=15)
        xyz=[(-92,-18,120),(-92,-18,224),(36,52,294)]
        def project(x,y,z,side):
            a=math.radians(15 if side else 16)
            u,v=((-y,-x) if side else (x,-y))
            return [260+.75*u,454+.75*(math.sin(a)*v-math.cos(a)*z)] if side else [
                370+u,592+math.sin(a)*v-math.cos(a)*z]
        p=dict(id="link",kind="pipe",wall=1.1,bend=22,
               trace=dict(points=[project(*pt,False) for pt in xyz],width=8),
               side_trace=dict(points=[project(*pt,True) for pt in xyz],width=6))
        data["parts"]=[p]
        sc=compile_scene(solve(data))
        self.assertAlmostEqual(sc.meshes[0].spec["inner"],2.9)
        for true,found in zip(xyz,sc.meshes[0].spec["points"]):
            self.assertLess(math.dist(true,found),1.e-8)
        p["side_trace"]["points"].reverse()
        with self.assertRaisesRegex(ValueError,"重投影"):
            solve(data)

    def test_t_binding_requires_exclusive_measured_association(self):
        sample=dict(format="measure-1",reference=example()["reference"],pins={"P4":[10,20]},
                    leaders=[dict(id="T7",pin_id="P4",confidence="high",side="left")],
                    elevation=10,traces=dict(R1=dict(x=40,top=50,bottom=120,width=7)))
        trial=starter(sample)
        self.assertTrue(trial["unreviewed"])
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"candidates.json"
            path.write_bytes(canonical(sample))
            trial["parts"][0]["label"]=dict(text="post",pin="T7")
            model=solve(resolve_candidates(copy.deepcopy(trial),path))
            self.assertEqual(model["parts"][0]["label"],dict(text="post",pin=[10,20],side="left"))
            with patch("figure.windows_memory",return_value=None):
                with self.assertRaisesRegex(ValueError,"草图|轮廓"):
                    generate(args(draft=False),Path(d)/"bad",model)
            sample["leaders"].append(dict(sample["leaders"][0],id="T8"))
            path.write_bytes(canonical(sample))
            with self.assertRaisesRegex(ValueError,"多条"):
                resolve_candidates(copy.deepcopy(trial),path)
            sample["leaders"][0]["confidence"]="low"
            path.write_bytes(canonical(sample))
            with self.assertRaisesRegex(ValueError,"不确定"):
                resolve_candidates(copy.deepcopy(trial),path)


class Resume(unittest.TestCase):
    def test_low_commit_is_resumable(self):
        with tempfile.TemporaryDirectory() as d:
            now=Path(d)/"pause"
            job=minimal()
            params=args(draft=False)
            with patch("figure.windows_memory",return_value={"commit_available_mib":220}),\
                    patch("studio._generate") as start:
                res=generate(params,now,job)
            self.assertEqual(res["status"],"resources_busy")
            self.assertFalse(start.called)
            self.assertEqual(sorted(p.name for p in now.iterdir()),["auto.json","blueprint.json","resume.json"])
            self.assertEqual(restore(now,params),job)
            (now/"blueprint.json").write_bytes(canonical(dict(job,evidence="another input")))
            with self.assertRaisesRegex(ValueError,"蓝图"):
                restore(now,params)

    def test_required_blender_defers_before_allocating_cpu_scene(self):
        with tempfile.TemporaryDirectory() as d:
            job=minimal()
            for value in (900,1850,2559):
                dest=Path(d)/str(value)
                with self.subTest(commit=value), patch("figure.windows_memory",return_value={"commit_available_mib":value}), \
                        patch("studio._generate") as begin:
                    res=generate(args(no_blender=False,draft=False,model_required=True),dest,job)
                    self.assertEqual(res["status"],"resources_busy")
                    self.assertIn("Blender",res["reason"])
                    begin.assert_not_called()
                    retry=args(no_blender=False,draft=False)
                    self.assertEqual(restore(dest,retry),job)
                    self.assertTrue(retry.model_required)
            # CPU generation stays available when a blend file is optional.
            with patch("figure.windows_memory",return_value={"commit_available_mib":900}), \
                    patch("studio._generate",return_value="cpu") as begin:
                self.assertEqual(generate(args(draft=False),Path(d)/"cpu",job),"cpu")
                begin.assert_called_once()

    def test_blender_preflight_handles_concurrent_pressure(self):
        with tempfile.TemporaryDirectory() as d:
            job=minimal()
            dest=Path(d)/"resume"
            with patch("figure.windows_memory",side_effect=[{"commit_available_mib":3000},
                                                             {"commit_available_mib":915}]), \
                    patch("figure_auto.find_blender") as probe:
                result=generate(args(no_blender=False,draft=False,model_required=True),dest,job)
                probe.assert_not_called()
                self.assertEqual(result["status"],"resources_busy")
                self.assertIn("Blender",result["reason"])
                self.assertTrue((dest/"resume.json").is_file())
            with patch("figure.windows_memory",return_value={"commit_available_mib":2560}), \
                    patch("figure_auto.find_blender",return_value={"status":"unavailable","supports_workflow":False}):
                record=generate(args(no_blender=False,draft=False,model_required=True),Path(d)/"missing",job)
            self.assertEqual(record["status"],"needs_blender")

    def test_no_executable_or_arbitrary_destination_in_checkpoint(self):
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/"saved"
            job=minimal()
            checkpoint(dest,job,args())
            state=read_blueprint(dest/"resume.json")
            self.assertEqual(set(state),{"format","blueprint_sha256","draft","model_required","no_blender"})
            state["run"]="tool"
            (dest/"resume.json").write_bytes(canonical(state))
            with self.assertRaisesRegex(ValueError,"不接受"):
                restore(dest,args())
            with self.assertRaisesRegex(ValueError,"独立"):
                generate(args(checkpoint=dest),dest/"out",job)


class Indexed(unittest.TestCase):
    def test_closed_tetrahedron(self):
        doc=minimal()
        p=doc["parts"][0]=dict(id="tetra",kind="mesh",
                 vertices=[[0,0,0],[1,0,0],[0,1,0],[0,0,1]],
                 faces=[[0,2,1],[0,1,3],[1,2,3],[2,0,3]])
        self.assertEqual(compile_scene(doc).triangles,4)
        for faces in ([v[::-1] for v in p["faces"]],p["faces"][:-1],p["faces"]+[[0,1,7]],
                      p["faces"]+[[0,1,1]],p["faces"]+[[0,1,2,3]]):
            bad=copy.deepcopy(doc)
            bad["parts"][0]["faces"]=faces
            with self.assertRaises(ValueError):
                compile_scene(bad)

    def test_catalog_reads_actual_original_components(self):
        doc=plan("graphite_cup","standard")
        self.assertGreater(compile_scene(doc).triangles,500)
        doc["parts"][0]["geometry_sha256"]="f"*64
        with self.assertRaisesRegex(ValueError,"摘要"):
            compile_scene(doc)
        with self.assertRaisesRegex(ValueError,"透明"):
            plan("fixed_bed","transparent")


class Audit(unittest.TestCase):
    def setUp(self):
        self.cal=dict(axis_x=30,origin_y=100,size_px=[160,120],source_sha256="0"*64)
        expected=dict(reference_sha256="0"*64,labels=[
            dict(number=3,text="Sleeve",pin=[48,54]),
            dict(number=4,text="Stem",pin=[54,69])],
            deltas=[dict(a=4,b=3,end="bottom",min_px=12,max_px=14)])
        self.wanted,self.deltas=expectation(expected,self.cal)
        self.image=dict(draft=False,labels=[dict(number=i,text=row["text"],actual_px=row["pin"],
            part="a"+str(i),kind="tube",side="left",placement_error_px=.23,
            axis_px=dict(top=8,bottom=64 if i==3 else 77,x=55,width=10)) for i,row in self.wanted.items()])

    def test_inverse(self):
        view=dict(scale=2,center=[9,-34,0],width=240,height=270)
        self.assertEqual(inverse(view,self.cal,130,140),[44.,68.5])

    def test_wrong_pin_swapped_number_and_flush(self):
        good=assess(self.image,self.wanted,self.deltas,3,True)
        self.assertEqual(self.image["issues"],[])
        shot=copy.deepcopy(self.image)
        shot["labels"][0]["actual_px"],shot["labels"][1]["actual_px"]=[
            self.image["labels"][i]["actual_px"] for i in (1,0)]
        shot["labels"][1]["axis_px"]["bottom"]=64
        wrong=assess(shot,self.wanted,self.deltas,3,True)
        self.assertEqual([r["code"] for r in shot["issues"]],["source_pin","source_pin","delta"])
        self.assertEqual([i["level"] for i in difference(good,wrong,3)],["conflict","conflict"])
        self.assertIn("bottom",difference(good,wrong,3)[1]["changes"])
        shot["labels"][1]["number"]=6
        assess(shot,self.wanted,self.deltas,3,True)
        self.assertIn("missing",[r["code"] for r in shot["issues"]])
        self.assertIn("unexpected",[r["code"] for r in shot["issues"]])

    def test_hints_never_establish_absence(self):
        assess(self.image,{},[],3,False)
        self.assertTrue(self.image["issues"])
        self.assertTrue(all(i["level"]=="review" for i in self.image["issues"]))


@unittest.skipUnless(CAN_RASTER,"Pillow required")
class Glyph(unittest.TestCase):
    def trial(self,repeat=False,blur=False):
        from glyph_match import match_indices
        from PIL import Image,ImageDraw,ImageFont,ImageFilter
        font=ImageFont.truetype(str(ROOT/"assets"/"fonts"/"NotoSansCJKsc-Regular.otf"),size=35)
        pic=Image.new("RGB",(460,360),"white")
        pen=ImageDraw.Draw(pic)
        leaders=[]
        blocks=[]
        for i,n in enumerate((4,3,11)):
            title=str(n)
            y=6+i*63
            pen.text((6,y),title,fill="black",font=font)
            leaders.append(dict(id=f"T{i+1}",label_bbox=list(pen.textbbox((6,y),title,font=font)),
                                pin_id=f"P{i+1}",confidence="high"))
        for i,n in enumerate((11,4,4 if repeat else 3)):
            title=f"{n}.  Part"
            y=6+i*63
            pen.text((170,y),title,fill="black",font=font)
            blocks.append(dict(id=f"B{i+1}",bbox=list(pen.textbbox((170,y),title,font=font))))
        if blur:
            pic=pic.filter(ImageFilter.GaussianBlur(8))
        return match_indices(pic,dict(leaders=leaders,legend_blocks=blocks))

    def test_shuffled_and_ambiguous(self):
        self.assertEqual([(x["leader_id"],x["block_id"],x["number_hint"]) for x in self.trial()],
                         [("T1","B2",4),("T2","B3",3),("T3","B1",11)])
        self.assertNotIn("T1",[x["leader_id"] for x in self.trial(repeat=True)])
        self.assertFalse(self.trial(blur=True))


if __name__=="__main__":
    unittest.main()
