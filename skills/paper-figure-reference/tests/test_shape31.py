"""Original hollow path, coil, tank and marker regression fixtures."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from studio_geometry import compile_scene, dot, cross, sub
from studio_glb import glb_bytes
from studio_layout import endpoint_marker, draw_callout


def part(**item):
    return compile_scene({"blueprint":1,"unit":"relative","evidence":"Generic numerical fixture",
                          "parts":[dict(id="obj",**item)]})


class Solid(unittest.TestCase):
    def volume(self,scene):
        answer=0
        m=scene.meshes[0]
        for face,tag,ns in m.triangles:
            a,b,c=[m.vertices[i] for i in face]
            answer+=dot(a,cross(b,c))/6
            normal=cross(sub(b,a),sub(c,a))
            for n in ns:
                self.assertAlmostEqual(dot(n,n),1,places=6)
                self.assertGreaterEqual(dot(normal,n),-1.e-8)
        self.assertGreater(answer,0)
        self.assertEqual(glb_bytes(scene)[:4],b"glTF")
        return answer

    def test_hollow_pipe_has_annular_caps(self):
        s=part(kind="pipe",points=[[0,0,0],[1,2,4]],radius=.5,inner=.2,segments=64)
        self.assertEqual(set(s.materials[0]),{"inner","outer","base","top"})
        self.assertAlmostEqual(self.volume(s),math.pi*math.sqrt(21)*(.25-.04),delta=.006)

    def test_bent_conduit(self):
        s=part(kind="pipe",points=[[0,0,0],[0,0,3],[4,0,3],[4,5,3]],
               radius=.23,inner=.16,bend=.8,segments=20)
        self.assertGreater(self.volume(s),.8)

    def test_tank_volume(self):
        for cut in (True,False):
            scene=part(kind="tank",center=[5,2,1],size=[8,5,3],wall=.25,floor=.37,cut_front=cut,yaw=-23)
            self.assertAlmostEqual(self.volume(scene),(8*5*3-7.5*4.5*2.63)*(.5 if cut else 1.),places=6)
            self.assertEqual("cut" in scene.materials[0],cut)

    def test_helix_direction_and_annular_section(self):
        v=[]
        for hand in ("left","right"):
            s=part(kind="helix",radius=.2,inner=.14,coil_radius=1.8,z=[1,5],turns=4,
                   segments=18,steps_per_turn=32,start_angle=-17,hand=hand)
            v.append(self.volume(s))
        self.assertAlmostEqual(v[0],v[1],places=5)
        self.assertAlmostEqual(v[0],math.hypot(4,8*math.pi*1.8)*math.pi*(.04-.14**2),delta=.12)

    def test_invalid_geometry(self):
        for data in (dict(kind="pipe",points=[[0,0,0],[0,0,4]],radius=.2,inner=.2),
                     dict(kind="pipe",points=[[0,0,0],[0,0,1],[2,0,1]],radius=.3,inner=.1,bend=.02),
                     dict(kind="helix",coil_radius=2,radius=.45,z=[1,2],turns=4),
                     dict(kind="helix",coil_radius=2,radius=.1,z=[1,29],turns=54,segments=256),
                     dict(kind="tank",size=[3,5,2],center=[0,0,0],wall=1.5,floor=.4)):
            with self.subTest(data=data),self.assertRaises(ValueError):
                part(**data)


class Mark(unittest.TestCase):
    def test_small_tube_clearance_and_wire(self):
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow required")
        mask=Image.new("L",(200,600))
        mask.paste(1,(80,10,91,500))
        a,b,marker=endpoint_marker(mask,1,(80,10,91,500),(85.5,10.5),{},{"kind":"tube"})
        self.assertEqual(a,85.5)
        self.assertGreater(b,10.5)
        self.assertLessEqual(marker["shift_px"],3)
        mask.paste(2,(45,0,47,450))
        x,y,marker=endpoint_marker(mask,2,(45,0,47,450),(45.5,100.5),{},{"kind":"cylinder"})
        self.assertEqual(marker["style"],"ring")
        tags=draw_callout(dict(side="left",points=[(-80,110),(-1,110),(x,y)],marker=marker,
                                id="thin",number=3,lines=["wire"]),19.2)
        self.assertIn('fill="none"',"\n".join(tags))


if __name__=="__main__":
    unittest.main()
