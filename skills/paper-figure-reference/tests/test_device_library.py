import hashlib,json,sys,tempfile,unittest
from pathlib import Path
from xml.etree import ElementTree as ET
scripts=Path(__file__).resolve().parents[1]/'scripts';sys.path.insert(0,str(scripts))
from device_library import INDEX,PRIORITY,STYLES,QUALITIES,scene,svg,export
from device_materials import SPEC,ALIASES,preset
from device_geometry import norm,cross,sub
class LibraryTests(unittest.TestCase):
    def test_inventory_distinct(self):
        from collections import Counter
        self.assertEqual(list(Counter(v[0] for v in INDEX.values()).values()),[6]*10)
        fingerprints=set()
        for k in INDEX:
            c=scene(k)
            shape=sorted([(p['shape'],p['position'],p['vertices']) for p in c['parts']])
            fingerprints.add(hashlib.sha256(json.dumps(shape).encode()).digest())
            self.assertGreaterEqual(len(c['parts']),4)
            self.assertEqual(len({p['id'] for p in c['parts']}),len(c['parts']))
        self.assertEqual(len(fingerprints),60)
    def test_closed_meshes_and_evidence_all_styles(self):
        from collections import Counter
        for k in INDEX:
            for style in ('isometric','section','exploded'):
                for p in scene(k,style)['parts']:
                    self.assertIn('not experimental',p['evidence'])
                    v=p['vertices']; edges=Counter();orient=Counter()
                    for f in p['faces']:
                        self.assertTrue(all(0<=i<len(v) for i in f),(k,p['id']))
                        self.assertGreater(norm(cross(sub(v[f[1]],v[f[0]]),sub(v[f[2]],v[f[0]]))),1e-8,(k,p['id']))
                        for x,y in zip(f,f[1:]+f[:1]):
                            edge=tuple(sorted((x,y)));edges[edge]+=1;orient[edge]+=1 if x<y else -1
                    self.assertTrue(all(n==2 for n in edges.values()),(k,p['id'],'boundary'))
                    self.assertFalse(any(orient.values()),(k,p['id'],'winding'))
    def test_twelve_priority_cutaways(self):
        self.assertEqual(len(PRIORITY),12)
        for k in PRIORITY:
            a=scene(k);b=scene(k,'section');self.assertNotEqual(a['parts'],b['parts'],k)
            self.assertTrue(any(p['role'] in ('internal','shell') for p in b['parts']))
    def test_materials_including_backwards_aliases(self):
        self.assertEqual(len(SPEC),24)
        for k in [*SPEC,*ALIASES]:
            rgb,m,r,t,i,c=preset(k);self.assertTrue(all(0<=v<=1 for v in (*rgb,m,r,t,c)))
    def test_edit_and_guard(self):
        base=scene('stirred');p=base['parts'][0];name=p['id']
        modified=scene('stirred',edits={'stretch':[1,2,1],'parts':{name:{'material':'copper','translate':[1,0,0]}}})
        self.assertEqual(modified['parts'][0]['material'],'copper');self.assertAlmostEqual(modified['parts'][0]['position'][0],p['position'][0]+1)
        with self.assertRaises(ValueError):scene('stirred',edits={'parts':{'typo':{}}})
        with self.assertRaises(ValueError):scene('stirred',edits={'stretch':[float('nan'),1,1]})
        with tempfile.TemporaryDirectory() as d:
            dest=Path(d)/'out';export('stirred','flat','preview',1,{},'cpu',dest)
            with self.assertRaises(FileExistsError):export('stirred','flat','preview',1,{},'cpu',dest)
    def test_six_graphically_different_svg_drawings(self):
        pictures=set()
        for st in STYLES:
            c=scene('stirred',st);doc=ET.fromstring(svg(c,'stirred'))
            pictures.add(hashlib.sha256(ET.tostring(doc)[ET.tostring(doc).find(b'<ns0:polygon'):]).digest())
        self.assertEqual(len(pictures),6)
        for q,(expected,_) in QUALITIES.items(): self.assertEqual(scene('stirred',quality=q)['render']['width'],expected)
if __name__=='__main__':unittest.main()
