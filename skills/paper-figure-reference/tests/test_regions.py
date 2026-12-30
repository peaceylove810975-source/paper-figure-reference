"""No real memory pressure or Blender installation is required by these tests."""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SCRIPTS = Path(__file__).resolve().parents[1]/"scripts"
sys.path.insert(0, str(SCRIPTS))
from studio_bands import assemble, ranges, run_local, segment_count, validate
from studio_geometry import build_part, finishes
from studio_resume import guard


class Regions(unittest.TestCase):
    def test_partition_and_halo(self):
        for h in (16, 383, 384, 719, 1591, 1949, 1950):
            for n in (1,5,8):
                plan = list(ranges(h,n))
                self.assertEqual(list(range(h)),[i for a,b,*_ in plan for i in range(a,b)])
                for a,b,lo,hi in plan:
                    self.assertTrue(0 <= lo <= a < b <= hi <= h)
                    self.assertEqual(a-lo,min(80,a))
                    self.assertEqual(hi-b,min(80,h-b))
        for h,c in ((1,5),(1951,8),(384,True),(1950,10)):
            with self.assertRaises(ValueError):
                list(ranges(h,c))

    def test_memory_selection(self):
        self.assertEqual(segment_count({},False),1)
        self.assertEqual(segment_count({"commit_available_mib":2800},False),8)
        self.assertEqual(segment_count({"commit_available_mib":4300},False),5)
        self.assertEqual(segment_count({"commit_available_mib":6800,"physical_available_mib":88},False),5)
        self.assertEqual(segment_count({"commit_available_mib":9800},False),1)
        self.assertEqual(segment_count({"commit_available_mib":3000},True),1)
        with patch("figure.windows_memory",return_value={"commit_available_mib":1950}):
            self.assertRaises(MemoryError,guard,False,blender=True)
            guard(True,blender=True)
            guard(False)

    def test_png_rows_no_seams_or_inversion(self):
        from PIL import Image
        h,w=1950,33
        with tempfile.TemporaryDirectory() as folder, Image.new("RGBA",(w,h)) as expected:
            root=Path(folder)
            for y in range(h):
                expected.paste((y%256,y//256,173,128+y%97),(0,y,w,y+1))
            for i,(a,b,lo,hi) in enumerate(ranges(h,8)):
                with expected.crop((0,h-hi,w,h-lo)) as part:
                    # The output must not contain a single pixel from either corrupted overlap.
                    part.paste((255,0,0,0),(0,0,w,hi-b))
                    part.paste((255,0,0,0),(0,hi-a,w,hi-lo))
                    part.save(root/f"strip-{i:02d}.png")
            meta=dict(size_px=[w,h],samples=24,regions=8,overlap_px=80)
            assemble(root,meta,False,8)
            with Image.open(root/"cycles.png") as rendered:
                self.assertEqual(rendered.tobytes(),expected.tobytes())

    def test_bad_record_refused(self):
        standard=dict(size_px=[1621,1950],samples=24)
        self.assertEqual(len(validate(standard,False,1)),1)  # v3.0 companion
        for field,value in (("size_px",[150,149]),("samples",5),("regions",3),("overlap_px",9)):
            with self.assertRaises(ValueError):
                validate(dict(standard,**{field:value}),False,1)
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(OSError):
                assemble(Path(d),dict(standard,regions=5,overlap_px=80),False,5)
            self.assertFalse((Path(d)/"cycles.png").exists())

    def test_watch_only_own_process(self):
        # The child is disposable and does not allocate memory to provoke a real shortage.
        argv=[sys.executable,"-c","import time; time.sleep(15)"]
        with self.assertRaises(MemoryError):
            run_local(argv,lambda:{"commit_available_mib":300},timeout=10)
        self.assertRaises(subprocess.TimeoutExpired,run_local,argv,lambda:None,timeout=0)
        run_local([sys.executable,"-c","pass"],lambda:None)
        with self.assertRaisesRegex(ValueError,"Blender"):
            run_local([sys.executable,"-c","raise SystemExit(7)"],lambda:None)


class LiquidEdge(unittest.TestCase):
    def mesh(self, **overrides):
        base=dict(id="test",kind="liquid",xy=[3,4],z=[1,11],radius=4,
                  opening="section",segments=32,bevel=0,meniscus=0)
        return build_part(dict(base,**overrides),None,None,92)

    def test_same_volume_no_duplicate_mesh(self):
        def volume(mesh):
            total=0.
            for tri,_,_ in mesh.triangles:
                (a,b,c),(d,e,f),(g,h,i)=[mesh.vertices[j] for j in tri]
                total+=a*(e*i-f*h)+b*(f*g-d*i)+c*(d*h-e*g)
            return total/6
        old=self.mesh()
        edge=self.mesh(edge_width=.115)
        self.assertEqual(edge.bounds,old.bounds)
        self.assertGreater(volume(edge),0)
        self.assertAlmostEqual(volume(old),volume(edge),places=8)
        self.assertNotIn("edge",dict(finishes(old)))
        self.assertIn("edge",dict(finishes(edge)))
        extra=[tri for tri,tag,normals in edge.triangles if tag=="edge"]
        self.assertEqual(len(extra),4)
        self.assertEqual({round(edge.vertices[i][2],5) for tri in extra for i in tri},{10.885,11.0})

    def test_reject_without_flat_exposed_top(self):
        for spec in (dict(meniscus=.01),dict(bevel=.5),dict(opening=0),dict(edge_width=2),
                     dict(edge_width=True),dict(edge_width=0),dict(kind="cylinder")):
            with self.assertRaises(ValueError):
                self.mesh(**dict({"edge_width":.1},**spec))
        self.assertRaises(ValueError,lambda:dict(finishes(self.mesh(surfaces={"edge":"matte"}))))
        edge=self.mesh(edge_width=.05,surfaces={"edge":{"finish":"signal","color":"#0020ff"}})
        self.assertEqual(dict(finishes(edge))["edge"][0],(0.,32/255,1.))


if __name__ == "__main__":
    unittest.main()
