"""Synthetic diagrams. Test light direction independently of geometry and text layout."""
import copy
import importlib.util
import io
import json
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from studio_geometry import compile_scene
from studio_fit import solve
from studio_glb import glb_bytes
from studio_numbered import resolve_positions

RENDER=all(importlib.util.find_spec(s) for s in ("PIL","wasmtime"))


def inputs():
    ref=dict(axis_x=300,origin_y=230,size_px=[600,480],source_sha256="1"*64)
    m=dict(pins={"P1":[240,230],"P2":[360,230]},reference=ref,
           leaders=[dict(id="T5",pin_id="P1",confidence="high",label_bbox=[22,160,42,182],
                         side="left",path=[[60,171],[126,171],[240,230]]),
                    dict(id="T8",pin_id="P2",confidence="medium",label_bbox=[550,268,567,290],
                         side="right",path=[[535,279],[476,279],[360,230]])],
           index_pairs=[dict(leader_id="T8",block_id="B1",number_hint=2),
                        dict(leader_id="T5",block_id="B2",number_hint=17)],
           legend_blocks=[dict(id="B1",bbox=[32,405,157,428]),dict(id="B2",bbox=[339,405,489,428])])
    parts=[dict(id="part"+str(i),kind="cylinder",xy=[x,0],z=[-70,70],radius=29,material="enamel",
                label=dict(text=t,number=num,pin=m["pins"][pid]))
           for i,(x,t,num,pid) in enumerate([(-60,"左轴",17,"P1"),(60,"右轴",2,"P2")])]
    job=dict(blueprint=1,unit="relative",evidence="two synthetic rollers",reference=ref,view={"elevation":0},
             parts=parts,legend=dict(positions="measured"))
    return job,m


def ready():
    job,m=inputs()
    job["legend"]["positions"]=resolve_positions(job,m)
    return job


class Options(unittest.TestCase):
    def test_index_is_not_detection_order(self):
        spec=ready()
        self.assertEqual(spec["legend"]["positions"][0]["box"],[550,268,567,290])
        self.assertEqual(spec["parts"][1]["label"]["side"],"right")
        self.assertEqual(spec["legend"]["positions"][1]["footer"][0],339)
        compile_scene(spec)

    def test_deny_ambiguous_or_disagreeing_pair(self):
        for mode in ("side","number","duplicate","fallback","shifted","confidence"):
            job,m=inputs()
            if mode=="side":job["parts"][0]["label"]["side"]="right"
            if mode=="number":m["index_pairs"][1]["number_hint"]=71
            if mode=="duplicate":m["leaders"].append(m["leaders"][0])
            if mode=="fallback":m["index_pairs"].clear()
            if mode=="shifted":job["parts"][0]["label"]["pin"]=[240,250]
            if mode=="confidence":m["leaders"][0]["confidence"]="low"
            with self.subTest(error=mode),self.assertRaises(ValueError):
                resolve_positions(job,m)

    def test_invalid_positions_colors_and_lights(self):
        for opt in ({"positions":"measured"},{"columns":True},{"columns":3},{"columns":0},
                    {"stroke":"999"},{"ink":"#ffffff"},{"stroke":"url(https://invalid)"},{"link":1}):
            with self.subTest(opt=opt),self.assertRaises(ValueError):
                compile_scene(dict(ready(),legend=opt))
        for light in ({"mirror":1},{"balance":True},{"balance":float("nan")},{"balance":-.501},{"angle":1}):
            with self.subTest(light=light),self.assertRaises(ValueError):
                compile_scene(dict(ready(),lighting=light))
        for key,value in (("box",[-1,0,10,12]),("path",[[1000,30]]),("footer",[8,5,7,4]),("number",17)):
            job=ready()
            job["legend"]["positions"][0][key]=value
            with self.assertRaises(ValueError):compile_scene(job)
        job=ready()
        del job["parts"][0]["label"]["pin"]
        with self.assertRaises(ValueError):compile_scene(job)

    def test_paired_input_retains_rig(self):
        data=json.loads((ROOT/"examples/paired/observations.json").read_bytes())
        data["lighting"]=dict(mirror=True,balance=-.25)
        job=solve(data)
        self.assertEqual(job["lighting"],data["lighting"])
        scene=compile_scene(job)
        raw=glb_bytes(scene)
        meta=json.loads(raw[20:20+struct.unpack_from("<I",raw,12)[0]])
        self.assertEqual(meta["extras"]["lighting"],job["lighting"])


@unittest.skipUnless(RENDER,"CPU renderer not installed")
class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from studio_cpu import render
        cls.baseline=ready()
        cls.scene=compile_scene(cls.baseline)
        cls.pic,cls.mask,cls.view=render(cls.scene,draft=True)
        buf=io.BytesIO()
        cls.pic.save(buf,"PNG")
        cls.content=buf.getvalue()

    @classmethod
    def tearDownClass(cls):
        cls.pic.close()
        cls.mask.close()

    def test_light_can_change_without_moving_one_target_pixel(self):
        from studio_cpu import render
        other=compile_scene(dict(self.baseline,lighting={"mirror":True,"balance":-.3}))
        pic,mask,view=render(other,draft=True)
        self.assertEqual(view["lighting"]["balance"],-.3)
        self.assertEqual(self.mask.tobytes(),mask.tobytes())
        self.assertEqual(self.pic.getchannel("A").tobytes(),pic.getchannel("A").tobytes())
        self.assertNotEqual(self.pic.tobytes(),pic.tobytes())
        pic.close()
        mask.close()

    def test_measured_and_flowed(self):
        from studio_layout import compose
        for opt,mode in ((self.baseline["legend"],"source"),({"columns":2},"columns"),({},"columns")):
            scene=compile_scene(dict(self.baseline,legend=opt))
            svg,layout=compose(scene,self.mask,self.view,self.content)
            self.assertEqual(layout["legend"]["mode"],mode)
            self.assertEqual(layout["crossings"],[])
            root=ET.fromstring(svg)
            self.assertEqual(len(list(root.iter("{http://www.w3.org/2000/svg}image"))),1)
            text="".join(root.itertext())
            for t in ("左轴","右轴"):
                self.assertEqual(text.count(t),1)
            for row in layout["labels"]:
                self.assertEqual(self.mask.getpixel(tuple(map(int,row["points"][-1]))),row["part_id"])
            if mode=="source":
                self.assertAlmostEqual(layout["svg_units"][0]/layout["svg_units"][1],600/480)

    def test_projection_iou_is_foreground_only_and_uses_numerals(self):
        from studio_audit import overlap
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            folders=[Path(d)/n for n in "ab"]
            shots=[]
            for i,p in enumerate(folders):
                p.mkdir()
                mask=Image.new("L",(64,32))
                mask.paste(1+i,(16,8,32,24))
                mask.save(p/"parts.png")
                shots.append(dict(viewport=dict(width=64,height=32,scale=1.,center=[0,0]),
                                  calibration=dict(axis_x=0,origin_y=0),labels=[dict(part_id=i+1,number=9)]))
            info=overlap(folders,shots)
            self.assertEqual(info["iou"],1.)
            self.assertEqual(info["numbered"][0]["iou"],1.)
            shots[1]["calibration"]["axis_x"]=16
            self.assertEqual(overlap(folders,shots)["iou"],0.)
            shots[1]["calibration"]["axis_x"]=8
            self.assertAlmostEqual(overlap(folders,shots)["iou"],1/3,delta=.003)
            shots[1]["labels"][0]["number"]=7
            self.assertEqual([x["iou"] for x in overlap(folders,shots)["numbered"]],[0.,0.])

    def test_reject_overlap_instead_of_obscuring_parts(self):
        from studio_layout import compose
        for box in ([32,405,157,428],[196,216,303,239]):
            job=copy.deepcopy(self.baseline)
            job["legend"]["positions"][1]["footer"]=box
            scene=compile_scene(job)
            with self.assertRaises(ValueError):
                compose(scene,self.mask,self.view,self.content)


if __name__=="__main__":
    unittest.main()
