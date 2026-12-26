"""Export an original, editable illustration of a scientific apparatus. No external dependencies."""
import argparse,json,math,os,sys
from pathlib import Path
from xml.etree import ElementTree as ET
from device_catalog import INDEX,PRIORITY,build
from device_explode import offset as explosion_offset
from device_geometry import add,sub,mul,dot,cross,unit,norm,in_removed_arc
from device_materials import SPEC
STYLES=('flat','isometric','material','transparent','section','exploded')
QUALITIES={'preview':(1600,16),'standard':(3200,48),'fine':(4800,96)}
NOTE='Original illustrative template. Geometry, ports, layers, dimensions and colors are design assumptions, not experimental evidence or an engineering specification.'
def arr(v):return [round(x,6) for x in v]
def check_edit(e,known):
    if not isinstance(e,dict) or set(e)-{'parts','stretch','colors'}:raise ValueError('edits: expected parts/stretch/colors')
    def trip(v,positive=False):
        if not isinstance(v,list) or len(v)!=3 or any(type(n) not in (float,int) or not math.isfinite(n) or abs(n)>1000 or (positive and n<=0) for n in v):raise ValueError('bad edit vector')
    trip(e.get('stretch',[1,1,1]),True)
    for k,val in e.get('colors',{}).items():
        import re
        if k not in SPEC or not isinstance(val,str) or not re.fullmatch('[0-9A-Fa-f]{6}',val):raise ValueError('bad material color')
    for n,opts in e.get('parts',{}).items():
        if n not in known or not isinstance(opts,dict) or set(opts)-{'translate','scale','material','hide'}:raise ValueError('unknown part or edit')
        trip(opts.get('translate',[0]*3));trip(opts.get('scale',[1]*3),True)
        if opts.get('material','glass') not in SPEC or type(opts.get('hide',False)) is not bool:raise ValueError('bad material or hide value')
def scene(key,style='isometric',quality='preview',scale=1,edits=None,device='auto'):
    if key not in INDEX or style not in STYLES or quality not in QUALITIES or device not in ('cpu','auto') or not .001<=scale<=1000:raise ValueError('invalid template options')
    a=build(key);edits=edits or {};check_edit(edits,{p[0] for p in a.parts})
    stretch=edits.get('stretch',[1]*3);parts=[]
    for name,mat,geom,role in a.parts:
        edit=edits.get('parts',{}).get(name,{})
        if edit.get('hide'):continue
        cut=style=='section' and role=='shell'
        if style=='section':
            # A section must remove the fittings supported by the excised
            # piece, while retaining the material carrying surviving ports.
            if key in ('flow_cell','plate_hx'):
                if geom[0]=='box':
                    _,c,d=geom
                    geom=('box',(c[0],c[1]+d[1]*.25,c[2]),(d[0],d[1]*.5,d[2]))
                elif geom[0]=='lathe' and geom[1][1]<0:
                    continue
            elif key=='shell_tube' and role=='panel':
                cut=True
            elif role=='panel' and not name.startswith('clamp_bolt_'):
                continue
            if key in ('stirred','fixed_bed','bubble','distill'):
                if name.startswith(('lid_stud_', 'wall_baffle_', 'clamp_bolt_', 'inspection_')):
                    if in_removed_arc(*geom[1][:2]):continue
        verts,faces=a.mesh(geom,cut)
        center=[(min(v[j] for v in verts)+max(v[j] for v in verts))/2 for j in range(3)]
        mov=edit.get('translate',[0]*3);sz=edit.get('scale',[1]*3)
        disp=[0,0,0]
        if style=='exploded':
            disp=explosion_offset(key,name,role,center)
        pos=arr([(center[j]+mov[j]+disp[j])*stretch[j]*scale for j in range(3)])
        vd=[arr([(v[j]-center[j])*sz[j]*stretch[j]*scale for j in range(3)]) for v in verts]
        opacity=1.0
        if style=='transparent' and role in ('shell','panel'):
            # Heater rings are sectioned with the casing, but are the part a
            # translucent furnace should reveal through its three wall layers.
            if key in ('tube_furnace','well_furnace'):
                if not name.startswith(('heater_loop_','heater_turn_')):
                    opacity=.14
            else:
                opacity=.18
        parts.append(dict(id=name,label=name.replace('_',' '),shape='mesh',material=edit.get('material',mat),
            position=pos,vertices=vd,faces=faces,role=role,evidence=NOTE,
            opacity=opacity))
    if not parts:raise ValueError('cannot hide all parts')
    w,samples=QUALITIES[quality]
    return dict(schema_version=1,unit='cm',evidence=NOTE,parts=parts,render=dict(style=style,width=w,height=round(w*.8),samples=samples,device=device,transparent=True,material_colors=edits.get('colors',{})))
def svg(cfg,key):
    style=cfg['render']['style'];cam=unit((0,-1,0) if style=='flat' else ((1,-1,1) if style=='isometric' else (.43,-1,.60)))
    # Proper orthonormal camera basis, z goes up.
    axis_x=unit(cross((0,0,1),mul(cam,-1)));axis_x=mul(axis_x,-1) if axis_x[0]<0 else axis_x
    axis_y=unit(cross(cam,axis_x)); faces=[];u=[];v=[]
    shade=unit((-.39,-.65,.91))
    for part in cfg['parts']:
        pts=[add(p,part['position']) for p in part['vertices']]
        p2=[(dot(p,axis_x),dot(p,axis_y)) for p in pts]
        u.extend(p[0] for p in p2);v.extend(p[1] for p in p2)
        color=cfg['render']['material_colors'].get(part['material'],SPEC[part['material']][0])
        for face in part['faces']:
            poly=[pts[i] for i in face];normal=cross(sub(poly[1],poly[0]),sub(poly[2],poly[0]))
            if norm(normal)<1.e-11 or dot(normal,cam)<=1.e-9:continue
            n=unit(normal);s=1 if style=='flat' else (0.75+0.1*round((dot(n,shade)+1)*2) if style=='isometric' else min(1.15,.70+.43*max(-.28,dot(n,shade))))
            rgb=[int(max(0,min(255,int(color[k:k+2],16)*s))) for k in (0,2,4)]
            faces.append((sum(dot(p,cam) for p in poly)/len(poly),part['id'],[p2[i] for i in face],('#%02x%02x%02x'%tuple(rgb)),part['opacity']))
    W,H=800,640;m=51;sc=min((W-2*m)/max(max(u)-min(u),.001),(H-2*m)/max(max(v)-min(v),.001));cx=(max(u)+min(u))/2;cy=(max(v)+min(v))/2
    doc=ET.Element('svg',{'xmlns':'http://www.w3.org/2000/svg','viewBox':f'0 0 {W} {H}','width':str(cfg['render']['width']),'height':str(cfg['render']['height']),'role':'img'})
    ET.SubElement(doc,'title').text=INDEX[key][1]+' · '+style
    ET.SubElement(doc,'desc').text=NOTE+' SVG surface depth uses polygon sorting, not ray-traced transparency.'
    # Retain object identities and surface normals in .blend/scene JSON. SVG faces have stable part attributes.
    for _,pid,poly,color,opacity in sorted(faces,key=lambda s:s[0]):
        ET.SubElement(doc,'polygon',{'data-part':pid,'points':' '.join(f'{W/2+(x-cx)*sc:.2f},{H/2-(y-cy)*sc:.2f}' for x,y in poly),'fill':color,'stroke':color,'stroke-width':'.35','stroke-linejoin':'round','opacity':str(opacity)})
    return ET.tostring(doc,encoding='utf-8',xml_declaration=True)
def export(key,style,quality,scale,edits,device,dest):
    cfg=scene(key,style,quality,scale,edits,device)
    dest=Path(dest)
    if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):raise FileExistsError('output directory must be new or empty')
    drawing=svg(cfg,key);dest.mkdir(parents=True,exist_ok=True)
    (dest/'device.svg').write_bytes(drawing)
    (dest/'scene-input.json').write_text(json.dumps(cfg,separators=(',',':'),ensure_ascii=False)+'\n', encoding='utf-8')
    info={'device':key,'name':INDEX[key][1],'category':INDEX[key][0],'priority_cutaway':key in PRIORITY,'quality':quality,'style':style,'editable_parts':len(cfg['parts']),'ports':[p['id'] for p in cfg['parts'] if p['role']=='port' and not p['id'].endswith('_lip')],'unit':cfg['unit'],'evidence':NOTE}
    # For apparatus without pipe ports, identify the physical sample, electrical or mechanical interface.
    # Do not invent a gas nozzle on a crucible or a pump connection on a benchtop instrument.
    manual={'h_cell':['electrode_0','electrode_1','junction_membrane'],'sample_bottle':['mouth'],'alumina_cup':['rim'],'graphite_cup':['rim'],
            'well_furnace':['hot_face_liner'],'box_furnace':['handle'],'rde':['rotating_disk'],
            'ball_mill':['mill_jar'],'centrifuge':['sample_tube_0'],'stir_plate':['ceramic_top','speed_knob'],
            'hydrothermal':['liner','compression_cap'],'bubble':['sparger_plate'],'conductivity':['electrode_0','electrode_1']}
    declared=set(info['ports']+manual.get(key,[]))
    if not declared:declared={p['id'] for p in cfg['parts'] if p['role'] in ('control','port')}
    info['interfaces']=[dict(part=p['id'],anchor=p['position']) for p in cfg['parts'] if p['id'] in declared]
    (dest/'device.json').write_text(json.dumps(info,ensure_ascii=False,indent=2)+'\n', encoding='utf-8')
def main():
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group(required=True);g.add_argument('--list',action='store_true');g.add_argument('--id',choices=INDEX)
    p.add_argument('--style',choices=STYLES,default='isometric');p.add_argument('--quality',choices=QUALITIES,default='preview');p.add_argument('--scale',type=float,default=1);p.add_argument('--edit',type=Path,help='JSON: stretch, per-part translate/scale/material/hide, material colors');p.add_argument('--device',choices=('cpu','auto'),default='auto');p.add_argument('--outdir',type=Path)
    a=p.parse_args()
    if a.list:
        print(json.dumps([dict(id=k,category=v[0],name=v[1],priority=k in PRIORITY) for k,v in INDEX.items()],ensure_ascii=False,indent=2));return
    if not a.outdir:p.error('--id requires --outdir')
    export(a.id,a.style,a.quality,a.scale,json.loads(a.edit.read_text(encoding='utf-8-sig')) if a.edit else {},a.device,a.outdir)
if __name__=='__main__':main()
