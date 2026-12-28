"""Original geometric fixtures. No private equipment or study data."""
import copy
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"scripts"))
from studio_geometry import compile_scene, dot, sub, cross, project, orient
from studio_glb import glb_bytes
from studio import read_blueprint, resolve_candidates, propose, validate_reference
from studio_layout import conflicts, nearest, pack
from figure_bundle import verify

PIL_OK = bool(importlib.util.find_spec("PIL"))
STUDIO_OK = PIL_OK and all(importlib.util.find_spec(s) for s in ("resvg_py","wasmtime"))


def blueprint(*parts,**extra):
    return dict(blueprint=1,unit="relative",evidence="Original test geometry",parts=list(parts)) | extra


def pin():
    return dict(id="pin",kind="cylinder",radius=1,z=[1,9],material="steel",segments=20)


def ring():
    return dict(id="guide",kind="tube",radius=4,inner=1.2,z=[3,8],opening=91,segments=26)


def setup_scene():
    return blueprint(pin(),ring(),relations=[
        dict(a="pin",b="guide",rule="coaxial"),dict(a="pin",b="guide",rule="in_bore"),
        dict(a="pin",b="guide",rule="below",min=1.99,max=2.01)])


class Geometry(unittest.TestCase):
    def test_every_primitive_is_sealed_and_outward(self):
        objects = [pin(),ring(),
           dict(id="elbow",kind="path",radius=.06,bend=.3,points=[[0,1,4],[0,1,1],[1,1,1]]),
           dict(id="prism",kind="prism",z=[0,1],points=[[0,0],[3,0],[1,1],[0,3]]),
           dict(id="jaw",kind="box",center=[1,2,3],size=[3,1.5,2],yaw=37,bevel=.3),
           dict(id="ball",kind="sphere",center=[0,1,3],radius=2,opening=48,segments=40),
           dict(id="charge",kind="liquid",z=[2,3],radius=2,opening=120),
           dict(id="bowl",kind="vessel",z=[0,4],radius=3,inner=2.01,floor=1,opening=120),
           dict(id="tool",kind="profile",profile=[[0,1],[2,1],[2,3],[1,3],[1,4],[0,4]],
                bevel=.024,opening=110,segments=36)]
        scene = compile_scene(blueprint(*objects))
        self.assertEqual(len(scene.meshes),9)
        for mesh in scene.meshes:
            volume = 0
            for face,tag,ns in mesh.triangles:
                a,b,c = (mesh.vertices[i] for i in face)
                volume += dot(a,cross(b,c))/6
                normal = cross(sub(b,a),sub(c,a))
                for n in ns:
                    self.assertAlmostEqual(dot(n,n),1,places=6)
                    self.assertGreater(dot(n,normal),-1e-7,mesh.spec["id"])
            self.assertGreater(volume,0,mesh.spec["id"])

    def test_projection_inverse(self):
        scene = compile_scene(blueprint(pin(),view=dict(azimuth=39,elevation=23)))
        p = (7,-12,3)
        self.assertLess(math.dist(orient(scene.camera.basis,project(scene.camera.basis,p)),p),1e-12)

    def test_tilted_member_and_pbr(self):
        p = pin()
        del p["z"]
        p.update(start=[0,0,0],end=[2,4,0],material=dict(finish="copper",color="#AA8055",roughness=.47))
        scene = compile_scene(blueprint(p))
        data = glb_bytes(scene)
        magic,version,size,l,kind = struct.unpack_from("<4sIIII",data)
        meta = json.loads(data[20:20+l])
        self.assertEqual((magic,version,size,kind),(b"glTF",2,len(data),0x4e4f534a))
        self.assertEqual(meta["buffers"],[{"byteLength":len(data)-28-l}])
        self.assertTrue(all(m["pbrMetallicRoughness"]["roughnessFactor"]==.47 for m in meta["materials"]))
        self.assertEqual(sum(meta["accessors"][s["indices"]]["count"]//3 for m in meta["meshes"]
                            for s in m["primitives"]),scene.triangles)
        self.assertEqual(meta["nodes"][0]["name"],"pin")
        self.assertEqual(data,glb_bytes(compile_scene(blueprint(p))))

    def test_material_surface_override(self):
        s = compile_scene(blueprint(dict(ring(),surfaces={"inner":"teal","cut":"silver"})))
        self.assertEqual(s.materials[0]["cut"][1],2)
        self.assertEqual(s.materials[0]["inner"][1],1)
        with self.assertRaises(ValueError):
            compile_scene(blueprint(dict(pin(),surfaces={"inner":"teal"})))

    def test_extension_does_not_pass_if_flush_or_reversed(self):
        j = setup_scene()
        self.assertEqual(len(compile_scene(j).checks),3)
        for y in (3,4):
            j["parts"][0]["z"][0] = y
            with self.assertRaisesRegex(ValueError,"below"):
                compile_scene(j)

    def test_radial_intersection_and_floor(self):
        j = setup_scene()
        j["relations"] = [dict(a="pin",b="guide",rule="in_bore")]
        j["parts"][1].update(kind="vessel",z=[0,8],floor=1.5)
        with self.assertRaises(ValueError):
            compile_scene(j)
        j["parts"][1]["floor"] = .5
        compile_scene(j)
        j["parts"][0]["radius"] = 1.7
        with self.assertRaises(ValueError):
            compile_scene(j)

    def test_immersion_range(self):
        j = blueprint(pin(),dict(id="bath",kind="liquid",radius=8,z=[0,3],segments=32),
                      relations=[dict(a="pin",b="bath",rule="immersed",min=1,max=3)])
        self.assertEqual(compile_scene(j).checks[0]["value"],2.)
        for change in (dict(z=[3,8]),dict(z=[-1,8]),dict(xy=[8,0])):
            j["parts"][0] = dict(pin(),**change)
            with self.assertRaises(ValueError):
                compile_scene(j)

    def test_malformed_and_executable_fields_rejected(self):
        for j in (blueprint(dict(pin(),radius=float("inf"))),blueprint(dict(pin(),id="../../path")),
                  blueprint(pin(),pin()),blueprint(ring(),command="remote"),blueprint(pin(),unit="px"),
                  blueprint(dict(pin(),segments=9999)),blueprint(dict(pin(),opening=-20)),
                  blueprint(dict(ring(),inner=5)),blueprint(dict(pin(),material={"file":"untrusted"})),
                  blueprint(dict(pin(),label={"text":"a","anchor":[-.2,0]})),
                  blueprint(dict(pin(),kind="profile",profile=[[0,0],[3,2],[4,0],[0,2]]))):
            with self.subTest(job=j),self.assertRaises(ValueError):
                compile_scene(j)

    def test_no_duplicate_keys(self):
        with tempfile.TemporaryDirectory() as d:
            src = Path(d)/"source.json"
            src.write_text('{"parts":[],"parts":[]}',encoding="utf8")
            with self.assertRaises(ValueError):
                read_blueprint(src)

    def test_candidate_binding_and_trace(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            s = dict(size_px=[400,300],axis_x=202,objects_bbox=[40,10,310,250],source_sha256="a"*64,
                elevation_deg=30,layers=[],rods=[dict(x=210,y0=40,y1=190,width_px=20)],
                pins=[dict(id="P2",x=210,y=100)],warnings=[],confidence="medium")
            report = propose(s,root)
            self.assertEqual(report["traces"],1)
            j = blueprint(dict(id="p",kind="tube",match="R1",inner=8,
                              trace=dict(bottom=200,depth=10),label=dict(text="Guide",pin="P2")),
                              dict(id="q",kind="cylinder",trace=dict(left=5,right=56,y=64,diameter=5)),
                              reference="measured")
            scene = compile_scene(resolve_candidates(j,root/"candidates.json"))
            p = scene.meshes[0].spec
            self.assertEqual((p["xy"],p["radius"],p["label"]["pin"]),([8.,10.],10,[210,100]))
            self.assertAlmostEqual(p["z"][0],45/math.cos(math.radians(30)))
            self.assertEqual(scene.meshes[1].spec["start"][0],-197.)
            with self.assertRaises(ValueError):
                validate_reference(scene,None)
            with self.assertRaises(ValueError):
                validate_reference(scene,root/"candidates.json")

    def test_layout_intersection_and_spacings(self):
        self.assertEqual(conflicts([dict(id="a",points=[(0,0),(9,9)]),
                                    dict(id="b",points=[(0,9),(9,0)])]),[("b","a")])
        rows = [dict(height=25,goal=t) for t in (10,15,20,80)]
        y = pack(rows,0,100)
        self.assertEqual(y,[12.5,37.5,62.5,87.5])
        self.assertIsNone(pack(rows,0,99))

    def test_demo_jobs_are_self_contained(self):
        for name in ("optical","cutaway"):
            scene = compile_scene(read_blueprint(ROOT/"examples"/"blueprints"/(name+".json")))
            self.assertGreater(len(scene.meshes),12)
            self.assertGreater(scene.triangles,20000)
            self.assertGreater(len(scene.checks),1)


@unittest.skipUnless(PIL_OK,"Pillow")
class Pixels(unittest.TestCase):
    def test_point_on_disconnected_mask(self):
        from PIL import Image
        mask = Image.new("L",(13,17),0)
        mask.putpixel((2,15),255)
        mask.putpixel((12,11),255)
        self.assertEqual(nearest(mask,9,6),(12.5,11.5))
        self.assertEqual(nearest(mask,0,15),(2.5,15.5))


@unittest.skipUnless(STUDIO_OK,"requires the three optional packages")
class Rendering(unittest.TestCase):
    @unittest.skipUnless(sys.platform=="win32" and struct.calcsize("P")==8,"Windows 64-bit")
    def test_missing_windows_architecture_is_scoped_to_import(self):
        # Fresh process because an earlier probe may already have imported Wasmtime.
        code = """
import platform, sys
sys.path.insert(0, sys.argv[1])
def blank():
    return ""
platform.machine = blank
from studio_cpu import runtime
store, api = runtime()
assert 0 < api["start"](store)
assert platform.machine is blank
del api, store
"""
        cp = subprocess.run([sys.executable,"-B","-X","utf8","-c",code,str(ROOT/"scripts")],
                            capture_output=True,encoding="utf8",timeout=60)
        self.assertEqual(cp.returncode,0,cp.stderr)

    def run_figure(self,*args,expected=0):
        p = subprocess.run([sys.executable,"-B","-X","utf8",str(ROOT/"scripts"/"figure.py"),
                           *map(str,args)],stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                           encoding="utf-8",timeout=150)
        self.assertEqual(p.returncode,expected,p.stderr)
        return p

    def test_render_bundle_and_mutations(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as d:
            home = Path(d)
            j = setup_scene()
            j["parts"][0]["label"] = dict(text="定位杆",number=2,side="left",anchor=[.5,.72])
            j["parts"][1]["label"] = dict(text="Guide & bush",number=1,side="right")
            j["detail"] = dict(part="pin",at="bottom",title="端部",width=.19)
            job = home/"blueprint.json"
            job.write_text(json.dumps(j),"utf8")
            out = home/"first"
            res = json.loads(self.run_figure("auto","--no-blender","--draft","--job",job,"--outdir",out).stdout)
            self.assertEqual(res["route"],"studio_cpu")
            self.assertEqual(res["metrics"]["labels"],2)
            self.assertFalse(res["model"])
            self.assertTrue(res["mesh"])
            qa = verify(out)
            self.assertEqual((qa["automatic"],qa["status"]),("pass","pending"))
            second = home/"second"
            again = json.loads(self.run_figure("replay","--bundle",out,"--outdir",second).stdout)
            self.assertEqual(again["changed_pixels"],0)
            self.assertTrue(again["exact"] and all(again["file_matches"].values()))
            self.assertEqual(verify(second)["automatic"],"pass")
            info = read_blueprint(out/"quality.json")
            with Image.open(out/"parts.png") as mask:
                for tag in info["layout"]["labels"]:
                    x,y = tag["points"][-1]
                    self.assertEqual(mask.getpixel((int(x),int(y))),tag["part_id"])
            with Image.open(out/"figure.png") as pic:
                self.assertIsNotNone(pic.getbbox())
                self.assertEqual(list(pic.size),res["metrics"]["size_px"])
            for filename in ("model.glb","parts.png","figure.svg","figure.png"):
                f = out/filename
                payload = f.read_bytes()
                f.write_bytes(payload+b"x")
                self.assertEqual(verify(out)["automatic"],"fail")
                f.write_bytes(payload)
            info["layout"]["labels"][0]["part_id"] = 9
            (out/"quality.json").write_text(json.dumps(info),"utf8")
            self.assertEqual(verify(out)["automatic"],"fail")
            self.run_figure("auto","--draft","--no-blender","--job",job,"--outdir",out,expected=2)

    def test_unseen_labeled_part_is_blocked(self):
        j = blueprint(dict(pin(),label="Pin"),dict(ring(),kind="cylinder",opening=0,z=[0,14]))
        del j["parts"][1]["inner"]
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            job = root/"job.json"
            job.write_text(json.dumps(j),"utf8")
            cp = self.run_figure("auto","--draft","--no-blender","--job",job,"--outdir",root/"out",expected=2)
            self.assertIn("可见像素",cp.stderr)
            self.assertFalse((root/"out").exists())

    def test_private_input_stays_out(self):
        from PIL import Image,ImageDraw
        with tempfile.TemporaryDirectory() as d:
            base = Path(d)
            original = base/"private-input.png"
            im = Image.new("RGB",(450,500),"white")
            ImageDraw.Draw(im).rectangle((165,60,285,440),fill="#32638a")
            im.save(original)
            digest = hashlib.sha256(original.read_bytes()).hexdigest()
            self.run_figure("measure","--source",original,"--outdir",base/"measure")
            self.assertEqual(read_blueprint(base/"measure"/"candidates.json")["reference"]["source_sha256"],digest)
            j = blueprint(dict(id="p",kind="cylinder",trace=dict(width=120,top=60,bottom=440),
                               label=dict(text="Pin",pin=[240,170])),
                          reference=dict(axis_x=225,origin_y=440,size_px=[450,500],source_sha256=digest),
                          view=dict(elevation=0))
            src = base/"plan.json"
            src.write_text(json.dumps(j),"utf8")
            out = base/"out"
            self.run_figure("auto","--job",src,"--draft","--reference",original,"--no-blender","--outdir",out)
            for p in out.iterdir():
                self.assertNotIn(b"private-input.png",p.read_bytes())
                self.assertNotIn(original.read_bytes(),p.read_bytes())
            self.assertEqual(verify(out)["metrics"]["reference"],"matched")
            Image.new("RGB",(450,500),"black").save(original)
            self.run_figure("validate-blueprint","--job",src,"--reference",original,expected=2)


if __name__=="__main__":
    unittest.main()
