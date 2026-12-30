"""Direct, offline device assembly and strict indexed-surface import.

The lightweight edition ships the same original procedural geometry as the
full skill. Opaque illustrations can be rebuilt without the large raster atlas.
No executable code, filenames or paths are accepted as components.
"""
from functools import lru_cache
import math

from studio_geometry import (cross, sub, plus, mul, dot, unit, vector, number, string, sha, canonical)


def surface(mesh,vertices,faces,*,external,shift=(0,0,0),gain=(1,1,1),degrees=0):
    """An imported part must be one consistently oriented, closed shell."""
    if (not isinstance(vertices,list) or not 4<=len(vertices)<=8192 or
        not isinstance(faces,list) or not 4<=len(faces)<=16384):
        raise ValueError("单个网格需要 4–8192 个顶点与 4–16384 个面")
    points=[]
    for p in vertices:
        xyz=vector(p,3,"vertex")
        points.append(tuple(v*s+off for v,s,off in zip(xyz,gain,shift)))
    raw=[]
    n=len(points)
    for face in faces:
        if (not isinstance(face,list) or not 3<=len(face)<=(4 if external else 256)
                or any(type(k)!=int or not 0<=k<n for k in face) or len(set(face))!=len(face)):
            raise ValueError("面索引须互异，从零起算。自带网格只接受三角面或凸平面四边形")
        if external and len(face)==4:
            a,b,c,d=(points[i] for i in face)
            normal=unit(cross(sub(b,a),sub(c,a)))
            if abs(dot(sub(d,a),normal))>1.e-6*max(1.,math.dist(a,b),math.dist(a,c)):
                raise ValueError("四边形不共面，请先三角化")
            v=[a,b,c,d]
            for i in range(4):
                if dot(normal,cross(sub(v[i-1],v[i-2]),sub(v[i],v[i-1])))<=0:
                    raise ValueError("四边形非凸，请先三角化")
        for j in range(1,len(face)-1):
            raw.append((face[0],face[j],face[j+1]))
    indices=[mesh.vertex(p) for p in points]
    if len(mesh.vertices)!=n:
        raise ValueError("存在重合顶点，请焊接并核对拓扑")
    neighbours=[set() for _ in points]
    normals=[]
    links=[[] for _ in points]
    volume=0.
    origin=points[0]
    for i,face in enumerate(raw):
        a,b,c=(points[k] for k in face)
        normal=unit(cross(sub(b,a),sub(c,a)))
        normals.append(normal)
        volume+=dot(sub(a,origin),cross(sub(b,origin),sub(c,origin)))
        for j,k in enumerate(face):
            neighbours[k].add(face[j-1])
            links[k].append(i)
    if volume<=0:
        raise ValueError("表面方向必须朝外且体积为正")
    if external:
        seen={0}
        stack=[0]
        while stack:
            new=neighbours[stack.pop()]-seen
            stack.extend(new)
            seen.update(new)
        if len(seen)!=n:
            raise ValueError("请移除闲置顶点并将每个互不相连的实体拆为一个零件")
        # Each vertex link must form one cycle. An edge-count check alone
        # cannot distinguish a pinched (bow-tie) vertex.
        for k,around in enumerate(links):
            ring={}
            for fi in around:
                t=raw[fi]
                j=t.index(k)
                ring[t[j-1]]=t[(j+1)%3]
            if len(ring)!=len(around) or not ring:
                raise ValueError("网格的顶点邻域非流形")
            x=next(iter(ring))
            trail=set()
            while x in ring and x not in trail:
                trail.add(x)
                x=ring[x]
            if len(trail)!=len(around) or x!=next(iter(ring)):
                raise ValueError("网格顶点相接异常，检查开口、边方向和重叠实体")
    threshold=math.cos(math.radians(number(degrees,"smooth",0,80)))
    if degrees and max(map(len,links))>256:
        raise ValueError("单点相邻面过多，先简化网格或将 smooth 设为 0")
    def smooth(k,normal):
        total=(0,0,0)
        for other in links[k]:
            current=normals[other]
            if dot(normal,current)>=threshold:
                total=plus(total,current)
        return unit(total) if dot(total,total)>1.e-16 else normal
    for face,normal in zip(raw,normals):
        ns=tuple(smooth(k,normal) for k in face) if degrees else (normal,)*3
        mesh.tri(tuple(indices[k] for k in face),"outer",ns)


def material_for(preset):
    from device_materials import SPEC
    hexcode,metal,rough,*_=SPEC[preset]
    name={"stainless_steel":"silver","brushed_steel":"steel","aluminum":"silver",
          "copper":"copper","tungsten":"dark_metal","platinum":"silver",
          "graphite":"graphite","alumina":"ceramic","boron_nitride":"ceramic",
          "quartz":"glass","refractory_brick":"refractory","insulation_wool":"stone",
          "glass":"glass","frosted_glass":"glass","acrylic":"lens","water":"water",
          "molten_salt":"amber","electrolyte":"liquid","oil":"amber","rubber":"rubber",
          "plastic":"matte","ptfe":"white","ceramic_adhesive":"ceramic","powder_coated_metal":"enamel"}[preset]
    return dict(finish=name,color="#"+hexcode,roughness=rough,metallic=metal)


@lru_cache(maxsize=1)
def parts(key,style):
    from device_catalog import INDEX,PRIORITY
    from device_library import scene
    if key not in INDEX or (style not in ("material","section","exploded")
                             or (style!="material" and key not in PRIORITY)):
        raise ValueError("未核对的设备或样式，不能以相近部件替代")
    data=scene(key,style=style,device="cpu")
    return {p["id"]:(p,sha(canonical(p))) for p in data["parts"]}


def component(mesh,spec):
    key=string(spec.get("device"),"device",48)
    style=string(spec.get("style"),"style",24)
    name=string(spec.get("component"),"component",48)
    data=parts(key,style)
    if name not in data or data[name][1]!=spec.get("geometry_sha256"):
        raise ValueError("随包组件缺失或几何摘要不符。请核对安装版本")
    p=data[name][0]
    gain=vector(spec.get("stretch",[1,1,1]),3,"stretch")
    offset=vector(spec.get("translate",[0,0,0]),3,"translate")
    if not all(.01<=k<=100 for k in gain):
        raise ValueError("stretch 超过范围")
    surface(mesh,p["vertices"],p["faces"],external=False,shift=plus(p["position"],offset),
            gain=gain,degrees=spec.get("smooth",38))


def plan(key,view):
    from figure_auto import DIRECTIONS
    from device_catalog import INDEX
    if view=="transparent":
        raise ValueError("透明视图需要核验过的透明底图或 Blender")
    style=view if view in ("section","exploded") else "material"
    data=parts(key,style)
    x,y,z=DIRECTIONS[view]
    az=math.degrees(math.atan2(x,-y))
    el=math.degrees(math.atan2(z,math.hypot(x,y)))
    pieces=[dict(id=name,kind="component",device=key,style=style,component=name,geometry_sha256=code,
                 material=material_for(item["material"])) for name,(item,code) in data.items()]
    return dict(blueprint=1,unit="relative",view=dict(azimuth=az,elevation=el),
                evidence="随包原创通用装置示意。"+INDEX[key][1]+"，视图 "+view+"。",
                assumptions=["仅用于展示通用结构。相对尺寸、颜色、表面和示意性开口不能代替具体设备资料。",
                             "以不透明着色表现表面。透明、折射或对内部结构的判断需要额外证据。"],
                parts=pieces)
