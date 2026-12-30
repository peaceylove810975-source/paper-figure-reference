"""Projection tests using only synthetic, independently specified foreground shapes."""
from pathlib import Path
from types import SimpleNamespace
import sys
import tempfile
import unittest
from PIL import Image

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import studio_foreground as fg


class ReferenceComparison(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root=Path(temp.name)
        self.src=self.root/"source.png"
        self.mask=self.root/"foreground.png"
        self.model=self.root/"model.png"
        with Image.new("RGB",(96,80),"white") as im:
            im.paste((15,43,61),(20,10,60,70))
            im.save(self.src)
        with Image.new("L",(96,80)) as im:
            im.paste(255,(20,10,60,70))
            im.save(self.mask)
        # View represents source x=10..90 and y=0..80 at two samples per source pixel.
        with Image.new("RGBA",(160,160)) as model:
            model.paste((12,82,218,255),(20,20,100,140))
            model.save(self.model)
        self.shot=dict(viewport=dict(width=160,height=160,scale=2,center=[1,-3]),
                       calibration=dict(axis_x=49,origin_y=43,size_px=[96,80]),issues=[])
        self.box=(13,6,90,76)

    def compare(self,**options):
        return fg.compare(SimpleNamespace(reference=self.src,**options),[self.root],[self.shot],self.root)

    def test_white_source_ignores_paper(self):
        r=self.compare(white_box=self.box,min_source_overlap=1)
        self.assertEqual(r["method"],"white_background_estimate")
        t=r["trials"][0]
        self.assertFalse(t["clipped"])
        self.assertFalse(t["below_limit"])
        self.assertEqual([i["threshold"] for i in t["scores"]],[195,210,225,235])
        for row in t["scores"]:
            self.assertEqual(row["intersection"],40*60)
            self.assertEqual(row["union"],40*60)
            self.assertEqual(row["iou"],1)

    def test_two_reconstructions_can_both_miss_same_part(self):
        with Image.open(self.src) as im:
            im.paste("black",(70,20,80,60))
            im.save(self.root/"modified.png")
        args=SimpleNamespace(reference=self.root/"modified.png",white_box=self.box,min_source_overlap=.9)
        shots=[dict(self.shot,issues=[]) for _ in range(2)]
        r=fg.compare(args,[self.root,self.root],shots,self.root)
        self.assertEqual([t["file"] for t in r["trials"]],["silhouette-A.png","silhouette-B.png"])
        fg.explain(r,shots)
        for entry,shot in zip(r["trials"],shots):
            self.assertEqual(entry["scores"][0]["missing"],400)
            self.assertEqual(entry["minimum"],round(6/7,6))
            self.assertEqual(shot["issues"][0]["code"],"source_below_limit")
            self.assertTrue((self.root/entry["file"]).is_file())

    def test_ignored_rows_not_in_score(self):
        with Image.open(self.mask) as im:
            im.paste(128,(20,10,21,70))
            im.paste(0,(21,10,22,70))
            im.save(self.root/"partial.png")
        r=self.compare(source_mask=self.root/"partial.png")
        self.assertEqual(r["ignored_samples"],60)
        score=r["trials"][0]["scores"][0]
        self.assertEqual([score[k] for k in ("extra","missing","union")],[60,0,2340])

    def test_red_leader_requires_explicit_option(self):
        with Image.open(self.src) as im:
            im.paste("red",(60,40,85,41))
            im.save(self.root/"line.png")
        self.src=self.root/"line.png"
        self.assertLess(self.compare(white_box=self.box)["trials"][0]["minimum"],1.)
        r=self.compare(white_box=self.box,ignore_red=True)
        self.assertEqual(r["ignored_samples"],29*5)
        self.assertEqual(r["trials"][0]["minimum"],1.)

    def test_warm_surface_is_not_red_ink(self):
        with Image.open(self.src) as im:
            im.paste((171,123,88),(20,10,60,70))
            im.paste((125,68,40),(24,16,52,55))
            im.paste((255,0,0),(60,40,85,41))
            im.save(self.root/"warm.png")
        self.src=self.root/"warm.png"
        result=self.compare(white_box=self.box,ignore_red=True)
        self.assertEqual(result["ignored_samples"],29*5)
        self.assertEqual(result["trials"][0]["scores"][0]["intersection"],40*60-10)

    def test_cutoff_cannot_earn_a_pass(self):
        r=self.compare(white_box=(24,0,90,80))
        fg.explain(r,[self.shot])
        self.assertEqual(r["trials"][0]["outside_px"],4.)
        self.assertEqual(self.shot["issues"][0]["code"],"source_clipped")

    def test_bad_mask_or_missing_evidence(self):
        self.assertIsNone(self.compare())
        for bad in (dict(white_box=(-1,0,80,40)),dict(white_box=(80,20,79,40)),
                    dict(min_source_overlap=0),dict(white_box=self.box,min_source_overlap=float("nan")),
                    dict(source_mask=self.src),dict(source_mask=self.mask,ignore_red=True),
                    dict(white_box=self.box,source_mask=self.mask)):
            with self.assertRaises(ValueError):
                self.compare(**bad)
        for value in (0,128,255,3):
            with Image.new("L",(96,80),value) as im:
                im.save(self.mask)
            with self.assertRaises(ValueError):
                self.compare(source_mask=self.mask)


if __name__=="__main__":
    unittest.main()
