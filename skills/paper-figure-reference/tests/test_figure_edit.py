import hashlib
import importlib.util
import math
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from xml.etree import ElementTree as ET
from PIL import Image, ImageChops, ImageFont

SKILL=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SKILL/"examples"))
from make_edit_example import make


class SameCanvasTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d=Path(self.tmp.name)
        make(self.d)
        self.n=0

    def run_job(self, name="legend", **patch):
        j=json.loads((self.d/(name+".json")).read_text(encoding="utf-8")); j.update(patch)
        self.n+=1
        p=self.d/f"j{self.n}.json"; p.write_text(json.dumps(j,ensure_ascii=False),encoding="utf-8")
        dest=self.d/f"out{self.n}"
        r=subprocess.run([sys.executable,str(SKILL/"scripts/figure_edit.py"),"--job",str(p),"--outdir",str(dest)],capture_output=True,text=True)
        return r,dest

    def test_01_legend_is_genuinely_same_canvas_and_11_labels(self):
        before=(self.d/"flat.png").read_bytes()
        r,out=self.run_job()
        self.assertEqual(r.returncode,0,r.stderr)
        with Image.open(out/"figure.png") as a, Image.open(self.d/"flat.png") as b:
            self.assertEqual(a.size,b.size)
            image=b.convert("RGBA")
            self.assertEqual(a.crop((0,0,1500,660)).tobytes(),image.crop((0,0,1500,660)).tobytes())
            self.assertEqual(a.crop((0,830,1500,840)).tobytes(),image.crop((0,830,1500,840)).tobytes())
            self.assertNotEqual(a.crop((0,660,1500,830)).tobytes(),image.crop((0,660,1500,830)).tobytes())
        q=json.loads((out/"edit-check.json").read_text())
        self.assertEqual(q["outside_changed_pixels"],0)
        self.assertEqual(q["protected_pixels"],1500*(840-170))
        self.assertEqual([e["id"] for e in q["component_map"]],list(range(1,12)))
        svg=ET.parse(out/"annotations.svg");texts=svg.findall(".//{*}text")
        self.assertEqual(len(texts),11); self.assertEqual(len(set(e.get("y") for e in texts)),2)
        self.assertEqual(len(svg.findall(".//{*}image")),0)
        self.assertEqual(before,(self.d/"flat.png").read_bytes())

    def test_02_missing_clean_refuses_and_names_blocker(self):
        r,d=self.run_job(clean_source=None)
        self.assertNotEqual(r.returncode,0); self.assertIn("registered clean base",r.stderr);self.assertFalse(d.exists())

    def test_03_wrong_registration_refuses(self):
        wrong=Image.open(self.d/"clean.png").convert("RGB"); wrong.putpixel((10,10),(1,2,3));wrong.save(self.d/"wrong.png")
        r,d=self.run_job(clean_source="wrong.png");self.assertIn("differs outside",r.stderr);self.assertFalse(d.exists())

    def test_04_direct_and_numbered(self):
        for kind in ("numbered","direct"):
            r,out=self.run_job(kind)
            self.assertEqual(r.returncode,0,r.stderr)
            q=json.loads((out/"edit-check.json").read_text());self.assertEqual((q["leaders"],q["crossings"],q["overlaps"]),(11,0,0))
            self.assertEqual(len(ET.parse(out/"annotations.svg").findall(".//{*}polyline")),11)

    def test_05_english_chinese_and_columns(self):
        for lang in ("zh","en"):
            r,out=self.run_job(language=lang,layout="columns",columns=4)
            self.assertEqual(r.returncode,0,r.stderr);self.assertEqual(len(ET.parse(out/"annotations.svg").findall(".//{*}text")),11)

    def test_06_bad_numbers_and_missing_translation(self):
        j=json.loads((self.d/"legend.json").read_text())
        j["labels"][1]["id"]=1
        self.assertIn("complete and unique",self.run_job(labels=j["labels"])[0].stderr)
        j["labels"][1]["id"]=2; del j["labels"][1]["zh"]
        self.assertIn("text",self.run_job(labels=j["labels"])[0].stderr)

    def test_07_protected_alpha_and_color_are_both_checked(self):
        a=Image.open(self.d/"flat.png").convert("RGBA"); b=Image.open(self.d/"clean.png").convert("RGBA")
        a.putpixel((5,5),(2,4,8,0)); b.putpixel((5,5),(5,4,8,0))
        a.save(self.d/"aa.png");b.save(self.d/"bb.png")
        r,d=self.run_job(source="aa.png",clean_source="bb.png");self.assertIn("differs outside",r.stderr)

    def test_08_no_clipping_or_out_of_scope_write(self):
        r,d=self.run_job(legend_rect=[0,650,1500,670],style={"font_size":18,"minimum_font_size":18})
        self.assertNotEqual(r.returncode,0);self.assertFalse(d.exists())
        r,d=self.run_job("direct",regions=[[350,60,1300,615],[2,2,70,40]])
        self.assertNotEqual(r.returncode,0);self.assertFalse(d.exists())

    def test_09_no_synthetic_erasure_and_mode_isolation(self):
        r,d=self.run_job(mode="reconstruct"); self.assertIn("3D reconstruction is separate",r.stderr)
        r,d=self.run_job(palette={"#ffffff":"#fafafa"}); self.assertIn("illustrations only",r.stderr)
        r,d=self.run_job(mode="visual_optimize",illustration_confirmed=True,palette={"#ffffff":"#f9f9f9"})
        self.assertEqual(r.returncode,0,r.stderr)

    def test_10_mask_and_clear_only(self):
        m=Image.new("L",(1500,840),0);m.paste(255,(0,660,1500,830));m.save(self.d/"m.png")
        j=json.loads((self.d/"legend.json").read_text()); del j["regions"];j["mask"]="m.png"
        (self.d/"regionless.json").write_text(json.dumps(j),encoding="utf-8")
        r,d=self.run_job("regionless",labels=[],layout="none")
        self.assertEqual(r.returncode,0,r.stderr)
        self.assertEqual(Image.open(d/"figure.png").convert("RGB").tobytes(),Image.open(self.d/"clean.png").convert("RGB").tobytes())

    def test_11_source_magnification_and_bounds(self):
        r,d=self.run_job("direct",source="clean.png",mode="visual_optimize",illustration_confirmed=True,
                         layout="none",labels=[],regions=[[35,200,235,400]],apparatus_bbox=[480,90,1050,610],
                         inset={"source_rect":[810,280,910,380],"target_rect":[35,200,235,400]})
        self.assertEqual(r.returncode,0,r.stderr)
        q=json.loads((d/"edit-check.json").read_text());self.assertEqual(q["outside_changed_pixels"],0)
        self.assertEqual(q["apparatus"]["margins_ltrb_px"],[480,90,450,230])
        self.assertTrue(any(n.get("id")=="detail-inset" for n in ET.parse(d/"figure.svg").findall(".//{*}image")))

    @unittest.skipUnless(shutil.which("inkscape") or importlib.util.find_spec("resvg_py"),"Independent SVG renderer not installed")
    def test_12_independent_svg_render_protected_pixels(self):
        r,d=self.run_job(); self.assertEqual(r.returncode,0,r.stderr)
        if shutil.which("inkscape"):
            p=subprocess.run(["inkscape",str(d/"figure.svg"),"--export-filename="+str(d/"svg-test.png")],capture_output=True,text=True)
            self.assertEqual(p.returncode,0,p.stderr)
        else:
            from resvg_py import svg_to_bytes
            font = SKILL/"assets/fonts/NotoSansCJKsc-Regular.otf"
            (d/"svg-test.png").write_bytes(bytes(svg_to_bytes(svg_path=str(d/"figure.svg"),
                font_files=[str(font)], skip_system_fonts=True, font_family="Noto Sans CJK SC")))
        im=Image.open(d/"svg-test.png").convert("RGB"); orig=Image.open(self.d/"flat.png").convert("RGB")
        self.assertEqual(im.crop((0,0,1500,660)).tobytes(),orig.crop((0,0,1500,660)).tobytes())
        self.assertNotEqual(im.crop((0,660,1500,830)).tobytes(),orig.crop((0,660,1500,830)).tobytes())

    def test_13_explicit_footer_retypeset_not_recovery(self):
        spec={"confirmed_text_only":True,"reference":"Synthetic template defines an isolated legend","old_row_count":2,"color":"#ffffff"}
        j=json.loads((self.d/"legend.json").read_text());del j["clean_source"]; j["restore"]="legend_panel";j["apparatus_bbox"]=[480,90,1050,610];j["legend_panel"]=spec
        (self.d/"footer.json").write_text(json.dumps(j),encoding="utf-8")
        r,d=self.run_job("footer");self.assertEqual(r.returncode,0,r.stderr)
        q=json.loads((d/"edit-check.json").read_text());self.assertIn("not_recovered",q["footer_review"]["status"])
        self.assertEqual(q["outside_changed_pixels"],0)
        self.assertIn("MANUAL FOOTER REVIEW",(d/"check.md").read_text())
        tx=ET.parse(d/"annotations.svg").findall(".//{*}text")
        self.assertEqual(len(tx),11)
        self.assertEqual(tx[0].get("x"),tx[6].get("x"))
        self.assertLess(int(tx[0].get("y")),int(tx[6].get("y")))
        # Measure every gap, since two different labels can have the same advance.
        font=ImageFont.truetype(str(SKILL/"assets/fonts/NotoSansCJKsc-Regular.otf"),q["font_px"])
        self.assertEqual(font.getname()[0],q["font_family"])
        for row in [tx[:6],tx[6:]]:
            self.assertEqual(len({t.get("y") for t in row}),1)
            for a,b in zip(row,row[1:]):
                self.assertEqual(int(b.get("x"))-int(a.get("x")),
                                 math.ceil(font.getlength(a.text))+max(8,q["font_px"]))
        r,d=self.run_job("footer",legend_panel={**spec,"old_row_count":4});self.assertNotEqual(r.returncode,0);self.assertFalse(d.exists())

    def test_14_missing_font_is_not_passed(self):
        r,d=self.run_job(style={"font":"absent-non-existent.otf"})
        self.assertIn("No installed font",r.stderr);self.assertFalse(d.exists())


if __name__=="__main__": unittest.main()
