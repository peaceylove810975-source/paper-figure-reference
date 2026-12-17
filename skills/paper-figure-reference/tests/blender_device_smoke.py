"""Blender --background --factory-startup --python-exit-code 1 --python tests/blender_device_smoke.py -- ABSENT_OR_EMPTY_OUT
Render all original public templates with fresh scenes. Small thumbnails test geometry, not 4800px print quality.
"""
import json,sys,hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import bpy
from device_library import INDEX,PRIORITY,scene,svg
from science_scene import assemble,validate
def main():
    dest=Path(sys.argv[sys.argv.index('--')+1]);dest.mkdir(parents=True,exist_ok=True)
    if any(dest.iterdir()):raise FileExistsError(dest)
    result=[]
    for key in INDEX:
        mode='section' if key in PRIORITY else 'material'
        cfg=scene(key,mode,device='cpu');validate(cfg);folder=dest/key;folder.mkdir()
        (folder/'device.svg').write_bytes(svg(cfg,key))
        cfg['render'].update(width=240,height=192,samples=16)
        sc,m=assemble(cfg);sc.render.filepath='//scene.png'
        ids=[p['id'] for p in cfg['parts']]
        assert len(m['parts'])==len(ids) and all(bpy.data.objects.get(i) for i in ids)
        for i in ids:
            mesh=bpy.data.objects[i].data
            assert not mesh.validate(verbose=False),('Blender corrected invalid mesh',key,i)
        assert 'FINISHED' in bpy.ops.wm.save_as_mainfile(filepath=str(folder/'scene.blend'),compress=True)
        sc.render.filepath=str(folder/'scene.png')
        assert 'FINISHED' in bpy.ops.render.render(write_still=True)
        image=bpy.data.images.load(str(folder/'scene.png'));assert tuple(image.size)==(240,192)
        pixels=list(image.pixels);alpha=pixels[3::4];assert max(alpha)>.95 and min(alpha)<.01
        result.append(dict(id=key,name=INDEX[key][1],style=mode,parts=len(ids),width=240,height=192,blender=bpy.app.version_string,sha256=hashlib.sha256((folder/'scene.png').read_bytes()).hexdigest()))
        (dest/'checks.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
    assert len({r['sha256'] for r in result})==60
    print('ALL_60_3D_RENDER_OK')
if __name__=='__main__':main()
