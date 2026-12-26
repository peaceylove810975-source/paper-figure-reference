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
    def test_no_detached_groups_in_assembled_catalogue(self):
        # Broad-phase check only. Touching bounding boxes still need visual review.
        from device_catalog import build
        for key in INDEX:
            with self.subTest(device=key):
                model = build(key)
                bounds = {}
                for name, _, shape, _ in model.parts:
                    points, _ = model.mesh(shape)
                    bounds[name] = [(min(axis), max(axis)) for axis in zip(*points)]
                def near(a, b):
                    gaps = (max(0, la - hb, lb - ha)
                            for (la, ha), (lb, hb) in zip(bounds[a], bounds[b]))
                    return sum(delta ** 2 for delta in gaps) < .012 ** 2
                unseen = set(bounds)
                queue = [unseen.pop()]
                while queue:
                    part = queue.pop()
                    neighbours = {other for other in unseen if near(part, other)}
                    unseen.difference_update(neighbours)
                    queue.extend(neighbours)
                self.assertFalse(unseen, "check supports or isolated parts: " + repr(sorted(unseen)))

    def test_cut_removes_detached_baffles_and_keeps_impeller_clear(self):
        from math import hypot
        from device_catalog import build
        model=build('stirred')
        shapes={name:g for name,_,g,_ in model.parts}
        part_ids={p['id'] for p in scene('stirred','section')['parts']}
        self.assertNotIn('wall_baffle_3',part_ids)
        self.assertTrue({'wall_baffle_0','wall_baffle_1','wall_baffle_2',
                         'shaft_seal','removable_cover','drive_pedestal'} <= part_ids)
        self.assertTrue({'lid_stud_6','lid_stud_7'}.isdisjoint(part_ids))
        self.assertIn('wall_baffle_3',shapes)
        for i in range(4):
            paddle=model.mesh(shapes['impeller_arm_'+str(i)])[0]
            _,center,dims=shapes['wall_baffle_'+str(i)]
            near=hypot(*[max(0,abs(center[j])-dims[j]/2) for j in range(2)])
            far=hypot(*[abs(center[j])+dims[j]/2 for j in range(2)])
            self.assertGreater(far,.90)
            self.assertLess(far,1.0)
            self.assertLess(max(hypot(x,y) for x,y,z in paddle)+.08,near)

    def test_cutaway_heads_and_continuous_bed(self):
        from device_catalog import build
        for key in ('fixed_bed','bubble','distill'):
            parts={p['id'] for p in scene(key,'section')['parts']}
            self.assertTrue({'upper_head','lower_head','overhead','bottom_product'}<=parts)
            self.assertFalse(any(k.startswith('inspection_') for k in parts))
        solids={name:g for name,_,g,_ in build('fixed_bed').parts}
        top=solids['bed_support'][2][2]
        for layer in range(7):
            group=[g for name,g in solids.items() if name.startswith('packing_layer_'+str(layer)+'_')]
            self.assertEqual(len(group),8)
            for g in group:
                self.assertAlmostEqual(g[1][2],top)
            top=group[0][2][2]
        self.assertAlmostEqual(top,solids['retainer_screen'][1][2])

    def test_section_ports_are_on_retained_end_plates(self):
        for key in ('plate_hx','flow_cell'):
            parts={p['id']:p for p in scene(key,'section')['parts']}
            for name in ('endplate_front','endplate_rear'):
                part=parts[name]
                self.assertAlmostEqual(min(v[1]+part['position'][1] for v in part['vertices']),0)
            for i in range(4):
                for name in ('tie_bolt_'+str(i),'circuit_port_'+str(i),'circuit_port_'+str(i)+'_lip'):
                    self.assertEqual(name in parts, i in (1,3))
        faces={p['id'] for p in scene('shell_tube','section')['parts']}
        self.assertTrue({'in_channel_cover','out_channel_cover','tube_in','tube_out'}<=faces)
        well={p['id'] for p in scene('well_furnace','section')['parts']}
        self.assertTrue({'lid_seat','removable_lid','probe_entry','lid_bushing'}<=well)

    def test_bubbles_are_separate_and_below_the_liquid_surface(self):
        from math import dist,hypot
        from device_catalog import build
        shapes={name:g for name,_,g,_ in build('bubble').parts}
        _,lo,hi,radius,_,_=shapes['liquid_phase']
        bubbles=[g for name,g in shapes.items() if name.startswith('bubble_marker_')]
        self.assertEqual(len(bubbles),20)
        for i,(kind,center,radii) in enumerate(bubbles):
            self.assertEqual(kind,'ellipsoid')
            x,y,z=center
            self.assertLess(hypot(x,y)+max(radii[:2]),radius)
            self.assertLess(lo[2],z-radii[2])
            self.assertLess(z+radii[2],hi[2])
            for _,other,axes in bubbles[:i]:
                self.assertGreater(dist(center,other),max(radii)+max(axes))

    def test_tubular_jacket_fits_and_has_two_exposed_ports(self):
        from device_catalog import build
        shapes={name:g for name,_,g,_ in build('tubular').parts}
        _,lo,hi,radius,_,wall=shapes['thermal_jacket']
        tube=shapes['reaction_tube']
        for i in range(2):
            ring=shapes['jacket_ring_'+str(i)]
            self.assertAlmostEqual(ring[3]-ring[5],tube[3])
            self.assertAlmostEqual(ring[2-i][0],(lo,hi)[i][0])
        section={p['id'] for p in scene('tubular','section')['parts']}
        for name,direction in (('jacket_supply',-1),('jacket_return',1)):
            self.assertTrue({name,name+'_lip'}<=section)
            _,start,shoulder,r,_,_=shapes[name]
            self.assertTrue(lo[0]<start[0]-r<start[0]+r<hi[0])
            self.assertTrue(radius-wall<direction*(start[2]-lo[2])<radius)
            self.assertGreater(direction*(shoulder[2]-lo[2]),radius)
            self.assertEqual(shoulder,shapes[name+'_lip'][1])

    def test_open_pouring_channel_meets_graphite_crucible_wall(self):
        from math import hypot
        from device_catalog import build
        model=build('graphite_cup')
        parts={name:g for name,_,g,_ in model.parts}
        kind,z0,z1,r,wall=parts['rim']
        body=parts['tapered_wall']
        self.assertEqual(kind,'pour_rim')
        self.assertAlmostEqual(z0,body[2][2])
        self.assertAlmostEqual(r-wall,body[4]-body[5])
        for cut in (False,True):
            vertices,_=model.mesh(parts['rim'],cut=cut)
            base=[hypot(x,y) for x,y,z in vertices if z==z0]
            self.assertAlmostEqual(min(base),r-wall)
            self.assertAlmostEqual(max(base),r)
            lip=[(x,z) for x,y,z in vertices if z>z0 and x>0 and abs(y)<.021]
            self.assertTrue(lip)
            self.assertGreater(min(x for x,z in lip),r)
            self.assertLess(max(z for x,z in lip),z1-.03)
            self.assertGreater(min(z for x,z in lip),z0+.04)

    def test_exploded_groups_do_not_tear_rigid_subassemblies(self):
        from math import hypot
        for key in PRIORITY:
            parts={p['id']:p for p in scene(key,'exploded')['parts']}
            intact={p['id']:p for p in scene(key,'material')['parts']}
            self.assertEqual(parts.keys(),intact.keys())
            shifts={}
            for name,p in parts.items():
                self.assertEqual(p['vertices'],intact[name]['vertices'])
                self.assertEqual(p['faces'],intact[name]['faces'])
                shifts[name]=tuple(round(v,5) for v in sub(p['position'],intact[name]['position']))
            self.assertGreater(len(set(shifts.values())),1)
            for name in shifts:
                if name.endswith('_lip') and name[:-4] in shifts:
                    self.assertEqual(shifts[name],shifts[name[:-4]],(key,name))
            if key=='stirred':
                for name in shifts:
                    if name.startswith('motor_rib_'):
                        self.assertEqual(shifts[name],shifts['motor'])
                    if name.startswith('impeller_'):
                        self.assertEqual(shifts[name],shifts['drive_shaft'])
                self.assertGreater(hypot(*shifts['drive_shaft'][:2]),1.7)
                self.assertGreater(hypot(*shifts['jacket'][:2]),2.29)
            if key in ('fixed_bed','bubble'):
                prefixes=('packing_layer_','inner_bed_') if key=='fixed_bed' else ('liquid_phase','bubble_marker_')
                group={shifts[n] for n in shifts if n.startswith(prefixes)}
                self.assertEqual(len(group),1)
                self.assertGreater(hypot(*group.pop()[:2]),1.7)
            if key=='distill':
                for i in range(5):
                    travel=shifts['tray_'+str(i)]
                    self.assertEqual(shifts['downcomer_'+str(i)],travel)
                    self.assertEqual(shifts['bubble_cap_'+str(i)+'_0'],travel)
                    self.assertGreater(hypot(*travel[:2]),1.6)
            if key=='shell_tube':
                self.assertGreater(hypot(*shifts['tube_0'][1:]),1.3)
                self.assertEqual(shifts['tube_0'],shifts['baffle_2'])
            if key in ('plate_hx','flow_cell'):
                for name in shifts:
                    if name.startswith(('gasket_', 'channel_indicator_')):
                        level=name.split('_')[1 if name.startswith('gasket') else 2]
                        self.assertEqual(shifts[name],shifts['layer_'+level])
                self.assertGreater(shifts['circuit_port_0'][0],shifts['endplate_front'][0])
            if key=='conductivity':
                self.assertEqual(shifts['electrode_0'],shifts['feedthrough_0'])
                self.assertGreater(hypot(*shifts['electrode_0'][:2]),1.5)

    def test_translucent_furnace_keeps_heating_elements_solid(self):
        for key in ('tube_furnace','well_furnace'):
            parts=scene(key,'transparent')['parts']
            heaters=[p for p in parts if p['id'].startswith(('heater_loop_', 'heater_turn_'))]
            walls=[p for p in parts if p['role']=='shell' and p not in heaters]
            self.assertEqual(len(heaters),6)
            self.assertGreaterEqual(len(walls),3)
            self.assertTrue(all(p['opacity']==1 for p in heaters))
            self.assertTrue(all(0<p['opacity']<.2 for p in walls))

    def test_electrolyzer_plates_fit_within_tank(self):
        from device_catalog import build
        model = build("electrolyzer")
        panels = {name: model.mesh(shape)[0] for name, _, shape, _ in model.parts}
        y0 = max(point[1] for point in panels["tank_front"])
        y1 = min(point[1] for point in panels["tank_back"])
        for i in range(6):
            self.assertTrue(all(y0 < y < y1 for x, y, z in panels["lamella_" + str(i)]))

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
    def test_portable_utf8_job_with_windows_bom(self):
        import subprocess
        with tempfile.TemporaryDirectory() as d:
            task=Path(d)/'参数.json'
            task.write_text('{"stretch":[1,1,1]}', encoding="utf-8-sig")
            dest=Path(d)/'设备输出'
            cp=subprocess.run([sys.executable,'-B','-X','utf8=0',str(scripts/'device_library.py'),
                               '--id','pressure','--edit',str(task),'--outdir',str(dest)],
                              capture_output=True,timeout=45)
            self.assertEqual(cp.returncode,0,cp.stderr[-320:])
            data=json.loads((dest/'device.json').read_text(encoding='utf-8'))
            self.assertEqual(data['name'],INDEX['pressure'][1])
            cfg=json.loads((dest/'scene-input.json').read_text(encoding='utf-8'))
            self.assertEqual(len(cfg['parts']),data['editable_parts'])

    def test_six_graphically_different_svg_drawings(self):
        pictures=set()
        for st in STYLES:
            c=scene('stirred',st);doc=ET.fromstring(svg(c,'stirred'))
            # Other SVG modules can register a default XML namespace. Test the
            # drawn faces themselves, independently of serializer prefixes.
            faces = [tuple(poly.get(k) for k in ("points", "fill", "stroke", "opacity"))
                     for poly in doc.findall("{http://www.w3.org/2000/svg}polygon")]
            self.assertGreater(len(faces), 20)
            pictures.add(hashlib.sha256(json.dumps(faces).encode()).digest())
        self.assertEqual(len(pictures),6)
        for q,(expected,_) in QUALITIES.items(): self.assertEqual(scene('stirred',quality=q)['render']['width'],expected)
if __name__=='__main__':unittest.main()
