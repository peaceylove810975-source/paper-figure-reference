"""Declarative source measurements -> closed, independently editable solids.

World coordinates are right handed, Z up. An opening is the full angle of
the removed wedge about -Y. A profile winds counter-clockwise in (radius,z).
All dimensions describe an illustration, never recovered manufacturing data.
"""
import hashlib
import json
import math
import re
import struct
from dataclasses import dataclass, field
from math import pi, sin, cos, radians, sqrt

# sRGB, shader family, roughness, metallic. See also the portable studio.
PALETTE = {
    "enamel": ("236285", 1, .30, .28), "navy": ("23475d", 1, .32, .35),
    "teal": ("238a91", 1, .31, .25), "ochre": ("cf8037", 1, .37, .18),
    "silver": ("becad2", 2, .23, .90), "steel": ("8c9eae", 2, .25, .93),
    "copper": ("ca8659", 2, .27, .90), "brass": ("d0a359", 2, .25, .9),
    "dark_metal": ("384e60", 2, .29, .91), "white": ("f6f7f7", 3, .29, .04),
    "ceramic": ("f4f2ec", 3, .26, .03), "graphite": ("353e46", 4, .62, .13),
    "rubber": ("33404b", 0, .78, .01), "carbon": ("262f38", 4, .61, .12),
    "liquid": ("329eb1", 5, .12, .06), "water": ("378fc0", 5, .12, .05),
    "amber": ("de9447", 5, .14, .04), "refractory": ("d4b594", 6, .78, .01),
    "stone": ("c5c7c6", 6, .70, .02), "glass": ("7ac7cf", 7, .12, .16),
    "lens": ("3d8d9a", 7, .16, .22), "signal": ("e25140", 8, .41, .04),
    "matte": ("a7b5bf", 0, .55, .10), "ivory": ("f2ebdc", 0, .52, .01),
}
MAX_PARTS = 112
MAX_TRIS = 220_000
IDENT = re.compile(r"[a-zA-Z][a-zA-Z0-9_.-]{0,47}")
EPS = 1e-8


def keys(d, allowed, where):
    if not isinstance(d, dict):
        raise ValueError(f"{where} 需要对象")
    extra = set(d) - set(allowed.split())
    if extra:
        raise ValueError(f"{where} 不接受 {sorted(extra)}，可用字段 {allowed}")
    return d


def number(x, where, lo=-1e6, hi=1e6):
    if type(x) not in (int, float) or not lo <= x <= hi:
        raise ValueError(f"{where} 需要 {lo:g} 至 {hi:g} 的有限数值，收到 {str(x)[:60]}")
    return float(x)


def vector(x, n, where):
    if not isinstance(x, list) or len(x) != n:
        raise ValueError(f"{where} 需要长度为 {n} 的数组")
    return tuple(number(t, where) for t in x)


def string(x, where, length=300):
    if (not isinstance(x, str) or not x.strip() or len(x) > length or
            any(ord(c) < 32 or 0xd800 <= ord(c) <= 0xdfff or ord(c) in (65534,65535) for c in x)):
        raise ValueError(f"{where} 需要 1–{length} 字可见文字")
    return x.strip()


def plus(a,b):
    return (a[0]+b[0], a[1]+b[1], a[2]+b[2])


def sub(a,b):
    return (a[0]-b[0], a[1]-b[1], a[2]-b[2])


def mul(a,b):
    return (a[0]*b, a[1]*b, a[2]*b)


def dot(a,b):
    return a[0]*b[0]+a[1]*b[1]+a[2]*b[2]


def cross(a,b):
    return (a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0])


def unit(a):
    mag = sqrt(dot(a,a))
    if mag < 1.e-13:
        raise ValueError("长度为零的边或无效法向，请检查相邻点、厚度和路径折返")
    return mul(a, 1/mag)


def frame(w):
    u = unit(cross((0,1,0) if abs(w[1])<.96 else (0,0,1),w))
    return u, cross(w,u), w


def orient(basis,a):
    return plus(plus(mul(basis[0],a[0]),mul(basis[1],a[1])),mul(basis[2],a[2]))


def project(basis,p):
    return tuple(dot(axis,p) for axis in basis)


@dataclass
class Mesh:
    spec: dict
    vertices: list = field(default_factory=list)
    triangles: list = field(default_factory=list)
    bounds: tuple = ()
    _lookup: dict = field(default_factory=dict)

    def vertex(self, p):
        key = tuple(round(c, 9) for c in p)
        ix = self._lookup.get(key)
        if ix is None:
            ix = len(self.vertices)
            self._lookup[key] = ix
            self.vertices.append(p)
        return ix

    def tri(self, inds, surface, normals=None):
        a,b,c = inds
        if a == b or b == c or c == a:
            return
        A,B,C = (self.vertices[i] for i in inds)
        face = unit(cross(sub(B,A),sub(C,A)))
        self.triangles.append((inds, surface, normals or (face,)*3))

    def quad(self, inds, surface, normals=None):
        for slots in ((0,1,2),(0,2,3)):
            self.tri(tuple(inds[i] for i in slots),surface,
                     tuple(normals[i] for i in slots) if normals else None)

    def check(self):
        # Every oriented edge must have exactly one opposite. Normals split
        # at optical seams, but the welded topology must remain watertight.
        self._lookup.clear()
        edges = set()
        for (a,b,c), _, _ in self.triangles:
            for edge in ((a,b),(b,c),(c,a)):
                if edge in edges:
                    raise ValueError(f"{self.spec['id']} 存在重叠或反向面")
                edges.add(edge)
        if not edges or any((b,a) not in edges for a,b in edges):
            raise ValueError(f"{self.spec['id']} 存在未封闭的边")
        self.bounds = tuple(tuple(fn(p[i] for p in self.vertices) for i in (0,1,2)) for fn in (min,max))
        return self


def turn(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1]) - (b[1]-a[1])*(c[0]-a[0])


def polygon(points, where):
    if not isinstance(points, list) or not 3 <= len(points) <= 96:
        raise ValueError(f"{where} 需要 3–96 个不同的轮廓点，无需重复首点")
    p = [vector(q,2,where) for q in points]
    if len(p)!=len(set(p)):
        raise ValueError(f"{where} 轮廓点重复")
    for i,b in enumerate(p):
        a = p[i-1]
        for j,d in enumerate(p[:i]):
            if j == i-1 or (j==0 and i==len(p)-1):
                continue
            c = p[j-1]
            if (all(max(min(a[k],b[k]),min(c[k],d[k])) <= min(max(a[k],b[k]),max(c[k],d[k])) for k in (0,1))
                and turn(a,b,c)*turn(a,b,d)<=0 and turn(c,d,a)*turn(c,d,b)<=0):
                raise ValueError(f"{where} 轮廓不可自交")
    area = sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(p[-1:]+p[:-1],p))
    if abs(area)<1e-10:
        raise ValueError(f"{where} 面积过小")
    return p if area>0 else p[::-1]


def ears(p):
    idx = list(range(len(p)))
    while len(idx)>2:
        for j,b in enumerate(idx):
            a,c = idx[j-1],idx[(j+1)%len(idx)]
            if turn(p[a],p[b],p[c])<=1e-13:
                continue
            if any(min(turn(p[a],p[b],p[u]),turn(p[b],p[c],p[u]),turn(p[c],p[a],p[u]))>=-1e-13
                   for u in idx if u not in (a,b,c)):
                continue
            yield a,b,c
            idx.pop(j)
            break
        else:
            raise ValueError("轮廓退化，无法封闭切面")


def rounded_profile(p, bevel):
    out, normals = [], []
    for i,b in enumerate(p):
        a,c = p[i-1],p[(i+1)%len(p)]
        if not bevel or b[0] < EPS or abs(turn(a,b,c)) < 1.e-11:
            out.append(b)
            normals.append(None)
            continue
        ba,bc = math.dist(a,b),math.dist(b,c)
        r = min(bevel,.39*ba,.39*bc)
        q0 = tuple(b[k]+r*(a[k]-b[k])/ba for k in (0,1))
        q1 = tuple(b[k]+r*(c[k]-b[k])/bc for k in (0,1))
        for t in (0.,.25,.5,.75,1.):
            u = 1-t
            out.append(tuple(q0[k]*u*u+2*b[k]*u*t+q1[k]*t*t for k in (0,1)))
            dr,dz = (u*(b[k]-q0[k])+t*(q1[k]-b[k]) for k in (0,1))
            m = math.hypot(dr,dz)
            normals.append((dz/m,-dr/m))
    return out,normals

def lathe(mesh,origin,basis,p,opening,bevel,segments,ns=None,section_line=False):
    if ns is None:
        p,ns = rounded_profile(p,bevel)
    if min(r for r,_ in p)<0:
        raise ValueError("旋转轮廓半径不能小于零")
    if len(p)*segments > 60000:
        raise ValueError("轮廓过密，请减少径向分段或轮廓点")
    gap = radians(opening)
    start = -.5*pi + .5*gap
    count = max(12,round(segments*(1-gap/(2*pi))))
    dirs = [plus(mul(basis[0], cos(t)),mul(basis[1],sin(t)))
            for t in (start + (2*pi-gap)*i/count for i in range(count+int(gap>0)))]
    ids = [[mesh.vertex(plus(origin,plus(mul(d,r),mul(basis[2],z)))) for d in dirs] for r,z in p]
    for i,(r,z) in enumerate(p):
        k = (i+1)%len(p)
        rr,zz = p[k]
        if r == rr == 0:
            continue
        dr,dz = rr-r,zz-z
        m = math.hypot(dr,dz)
        face = dz/m,-dr/m
        label = ("top" if dr<0 else "base") if abs(dr)>abs(dz) else ("outer" if dz>0 else "inner")
        def normal(j):
            nr,nz = ns[j] or face
            return [plus(mul(d,nr),mul(basis[2],nz)) for d in dirs]
        ni,nk = normal(i),normal(k)
        for j in range(count):
            f = (j+1)%len(dirs)
            mesh.quad((ids[i][j],ids[i][f],ids[k][f],ids[k][j]),label,
                      (ni[j],ni[f],nk[f],nk[j]))
    if section_line:
        # Split the existing cut faces. No extra object, floating stroke, new interface
        # height, z fighting or change to the external volume or top surface.
        for tag, corners in (("cut",(0,1,2,5)),("edge",(5,2,3,4))):
            mesh.quad(tuple(ids[i][0] for i in corners),tag)
            mesh.quad(tuple(ids[i][-1] for i in reversed(corners)),tag)
    elif gap:
        for a,b,c in ears(p):
            mesh.tri((ids[a][0],ids[b][0],ids[c][0]),"cut")
            mesh.tri((ids[c][-1],ids[b][-1],ids[a][-1]),"cut")


def cuboid(mesh, origin, size, angle, bevel):
    if any(q<=0 for q in size) or 2*bevel>=min(size):
        raise ValueError("box 尺寸须为正数，圆角小于最短边的一半")
    angle = radians(angle)
    cs,sn = cos(angle),sin(angle)
    def rotate(p):
        return (cs*p[0]-sn*p[1],sn*p[0]+cs*p[1],p[2])
    core = [s*.5-bevel for s in size]
    def levels(k):
        mm = [core[k]+bevel*q for q in ((0,.3333333,.6666667,1) if bevel else (0,))]
        return [-t for t in mm[::-1]]+mm
    for k in range(3):
        a,b = (k+1)%3,(k+2)%3
        for side in (1,-1):
            rows = []
            for v in levels(b):
                row = []
                for u in levels(a):
                    p = [0.,0.,0.]
                    p[k],p[a],p[b] = side*size[k]*.5,u*side,v
                    if bevel:
                        center = tuple(max(-r,min(r,x)) for x,r in zip(p,core))
                        n = unit(sub(p,center))
                        p = plus(center,mul(n,bevel))
                    else:
                        n = tuple(float(side if i==k else 0) for i in range(3))
                    row.append((mesh.vertex(plus(rotate(p),origin)),rotate(n)))
                rows.append(row)
            tag = ("top" if side>0 else "base") if k==2 else "outer"
            for row,up in zip(rows,rows[1:]):
                for i in range(len(row)-1):
                    ids,ns = zip(row[i],row[i+1],up[i+1],up[i])
                    mesh.quad(ids,tag,ns)


def prism(mesh,p,z0,z1):
    base,top = ([mesh.vertex((x,y,z)) for x,y in p] for z in (z0,z1))
    for i in range(len(p)):
        mesh.quad((base[i-1],base[i],top[i],top[i-1]),"outer")
    for a,b,c in ears(p):
        mesh.tri((top[a],top[b],top[c]),"top")
        mesh.tri((base[c],base[b],base[a]),"base")


def sweep(mesh,points,r,segments,bend,inner=0):
    if not isinstance(points,list) or not 2<=len(points)<=80:
        raise ValueError("path 需要 2–80 个三维点")
    path = [vector(p,3,"points") for p in points]
    smooth = [path[0]]
    for a,b,c in zip(path,path[1:],path[2:]):
        ba,bc = sub(a,b),sub(c,b)
        u,v = unit(ba),unit(bc)
        if dot(u,v)>.98:
            raise ValueError("路径不可在同一点折返")
        d = min(math.dist(a,b)*.45,math.dist(b,c)*.45,bend)
        if d and dot(u,v)>-.99999:
            for i in range(9):
                t = i/8
                smooth.append(plus(b,plus(mul(u,d*(1-t)**2),mul(v,d*t*t))))
        else:
            smooth.append(b)
    smooth.append(path[-1])
    swept_wall(mesh,smooth,r,inner,segments)


def coil(mesh,spec,xy,r,inner,segments):
    bottom,top=span(spec)
    turns=number(spec.get("turns"),"turns",.125,64)
    R=number(spec.get("coil_radius"),"coil_radius",r+.0001)
    advance=(top-bottom)/turns
    if turns>=1 and advance<2.01*r:
        raise ValueError("相邻线圈可能相交，请增大螺距或减小管半径")
    direction=spec.get("hand","right")
    if direction not in ("right","left"):
        raise ValueError("hand 应为 right 或 left")
    phase=radians(number(spec.get("start_angle",0),"start_angle",-360,360))
    steps=spec.get("steps_per_turn",48)
    if type(steps)!=int or not 16<=steps<=192:
        raise ValueError("steps_per_turn 应为 16–192 的整数")
    count=math.ceil(steps*turns)
    if (count+1)*segments*(4 if inner else 2)>MAX_TRIS:
        raise ValueError("线圈细分过密，请降低 segments 或 steps_per_turn")
    # Reflect a single tessellation. Rebuilding transport frames in the
    # opposite direction can change the diagonals of nonplanar wall quads.
    arc=2*pi*turns
    path=[]
    frames=[]
    for i in range(count+1):
        t=i/count
        angle=arc*t
        path.append((R*cos(angle),R*sin(angle),bottom+t*(top-bottom)))
        frames.append(((cos(angle),sin(angle),0.),
                       unit((-R*arc*sin(angle),R*arc*cos(angle),top-bottom))))
    swept_wall(mesh,path,r,inner,segments,frames)
    sign=1 if direction=="right" else -1
    def orient_coil(v):
        x,y,z=v
        return (x*cos(phase)-sign*y*sin(phase),x*sin(phase)+sign*y*cos(phase),z)
    mesh.vertices=[plus((*xy,0),orient_coil(v)) for v in mesh.vertices]
    mesh.triangles=[(face[::sign],tag,tuple(orient_coil(n) for n in ns[::sign]))
                    for face,tag,ns in mesh.triangles]


def swept_wall(mesh,smooth,r,inner,segments,frames=None):
    if len(smooth)*segments*(4 if inner else 2)>MAX_TRIS:
        raise ValueError("路径细分过密，请降低 segments")
    tangents = [unit(sub(b,a)) for a,b in zip(smooth,smooth[1:])]
    if inner:
        for j,(a,b,c) in enumerate(zip(smooth,smooth[1:],smooth[2:])):
            # The local bend radius must clear the outside of a hollow tube.
            sine=math.sqrt(max(0.,1.-min(1.,dot(tangents[j],tangents[j+1])**2)))
            if math.dist(a,c)<=2*r*sine:
                raise ValueError("中空弯管的局部弯曲半径不足，请增大 bend 或增大相邻点间隔")
    inside=None
    u = frame(tangents[0])[0]
    ring = None
    for i,pos in enumerate(smooth):
        if frames:
            u,t=frames[i]
        else:
            t = unit(plus(tangents[max(0,i-1)],tangents[min(i,len(tangents)-1)]))
            u = unit(sub(u,mul(t,dot(t,u))))
        v = cross(t,u)
        normals = [plus(mul(u,cos(q)),mul(v,sin(q))) for q in (2*pi*j/segments for j in range(segments))]
        ids = [mesh.vertex(plus(pos,mul(n,r))) for n in normals]
        if ring:
            pr,pn = ring
            for j in range(segments):
                mesh.quad((pr[j-1],pr[j],ids[j],ids[j-1]),"outer",
                          (pn[j-1],pn[j],normals[j],normals[j-1]))
        if inner:
            inner_ids=[mesh.vertex(plus(pos,mul(n,inner))) for n in normals]
            inward=[mul(n,-1.) for n in normals]
            for j in range(segments):
                if inside:
                    pr,pn=inside
                    mesh.quad((pr[j],pr[j-1],inner_ids[j-1],inner_ids[j]),"inner",
                              (pn[j],pn[j-1],inward[j-1],inward[j]))
                if i==0 or i==len(smooth)-1:
                    face=(inner_ids[j-1],inner_ids[j],ids[j],ids[j-1])
                    mesh.quad(face if i==0 else face[::-1],"base" if i==0 else "top")
            inside=inner_ids,inward
        elif i==0 or i==len(smooth)-1:
            cap = mesh.vertex(pos)
            for j in range(segments):
                mesh.tri((cap,ids[j],ids[j-1]) if i==0 else (cap,ids[j-1],ids[j]),"base" if i==0 else "top")
        ring = ids,normals


def tank(mesh,spec):
    """Flat-bottom rectangular vessel. Weld exposed cells across the rim."""
    center=vector(spec.get("center"),3,"center")
    w,d,h=vector(spec.get("size"),3,"size")
    wall=number(spec.get("wall"),"wall",.0001,.5*min(w,d)-.0001)
    floor=number(spec.get("floor"),"floor",.0001,h-.0001)
    angle=radians(number(spec.get("yaw",0),"yaw",-360,360))
    cut=spec.get("cut_front",False)
    if type(cut)!=bool:
        raise ValueError("cut_front 应为布尔值")
    X=[-w*.5,-w*.5+wall,w*.5-wall,w*.5]
    Y=[-d*.5,-d*.5+wall,d*.5-wall,d*.5]
    Z=[-h*.5,-h*.5+floor,h*.5]
    if cut:
        Y[1]=0
    def solid(x,y,z):
        return (0<=x<3 and int(cut)<=y<3 and 0<=z<2 and
                (z==0 or x!=1 or y!=1))
    def vertex(x,y,z):
        a,b=X[x],Y[y]
        return mesh.vertex(plus(center,(a*cos(angle)-b*sin(angle),
                                        a*sin(angle)+b*cos(angle),Z[z])))
    for x in range(3):
        for y in range(int(cut),3):
            for z in range(2):
                if not solid(x,y,z):
                    continue
                for axis in range(3):
                    for delta in (-1,1):
                        cell=[x,y,z]
                        cell[axis]+=delta
                        if solid(*cell):
                            continue
                        tag="inner" if cell==[1,1,1] else "outer"
                        if axis==2:
                            tag="base" if delta==-1 else ("inner" if z==0 else "top")
                        if axis==1 and cut and y==1 and delta==-1:
                            tag="cut"
                        face=[]
                        for u,v in ((0,0),(1,0),(1,1),(0,1)):
                            coord=[x,y,z]
                            coord[axis]+=int(delta==1)
                            coord[(axis+1)%3]+=u
                            coord[(axis+2)%3]+=v
                            face.append(vertex(*coord))
                        mesh.quad(face if delta==1 else face[::-1],tag)


@dataclass
class Camera:
    elevation: float
    azimuth: float
    basis: tuple
    center: tuple = ()
    span: tuple = ()

    def fit(self, meshes):
        lo,hi = [1e20]*3,[-1e20]*3
        for m in meshes:
            for v in m.vertices:
                for i,q in enumerate(project(self.basis,v)):
                    lo[i] = min(lo[i],q)
                    hi[i] = max(hi[i],q)
        self.center = mul(plus(lo,hi),.5)
        self.span = sub(hi,lo)
        if min(self.span)<1.e-6 or max(self.span)>1.e4*min(self.span):
            raise ValueError("三维范围过小或长宽比过大")
        return self


def camera(job):
    view = keys(job.get("view",{}),"azimuth elevation","view")
    elev = number(view.get("elevation",18),"elevation",-89,89)
    az = number(view.get("azimuth",0),"azimuth",-360,360)
    s,c,a,b = sin(radians(elev)),cos(radians(elev)),sin(radians(az)),cos(radians(az))
    return Camera(elev,az,((b,a,0.),(a*s,-b*s,-c),(a*c,-b*c,s)))


def calibration(job,cam):
    if "reference" not in job:
        return None
    info = keys(job["reference"],"axis_x origin_y size_px source_sha256 scale","reference")
    w,h = vector(info.get("size_px"),2,"size_px")
    if cam.azimuth!=0 or min(w,h)<8 or max(w,h)>60000 or not (w.is_integer() and h.is_integer()):
        raise ValueError("图面校准要求正面投影 azimuth=0 及有效的原图像素尺寸")
    if not re.fullmatch("[a-f0-9]{64}",str(info.get("source_sha256",""))):
        raise ValueError("校准图请填写 measure 返回的 source_sha256")
    cx = number(info.get("axis_x"),"axis_x",0,w)
    base = number(info.get("origin_y"),"origin_y",0,h)
    if not isinstance(info["source_sha256"],str):
        raise ValueError("原图摘要必须是小写十六进制文本")
    cal = dict(axis_x=cx,origin_y=base,size_px=[int(w),int(h)],source_sha256=info["source_sha256"])
    if "scale" in info:
        scale=keys(info["scale"],"a b mm evidence","reference.scale")
        a,b=(vector(scale.get(k),2,"比例尺端点") for k in ("a","b"))
        if not all(0<=x<w and 0<=y<h for x,y in (a,b)) or abs(a[1]-b[1])>.5 or abs(a[0]-b[0])<5:
            raise ValueError("比例尺必须是图内至少 5 像素的已知水平长度，不能以透视斜边标定")
        mm=number(scale.get("mm"),"scale.mm",1.e-6)
        cal.update(scale=dict(a=list(a),b=list(b),mm=mm,evidence=string(scale.get("evidence"),"scale.evidence",400)),
                   mm_per_unit=mm/abs(b[0]-a[0]))
    return cal


def calibrate(spec,cal,cam):
    if not cal:
        raise ValueError("trace 需要 reference 原图坐标系")
    t = keys(spec["trace"],"x depth top bottom width left right y diameter","trace")
    if any(k in spec for k in ("xy","z","radius","start","end")):
        raise ValueError("trace 已负责尺寸换算，不能再填 xy/z/radius/start/end")
    w,h = cal["size_px"]
    x0,y0 = cal["axis_x"],cal["origin_y"]
    depth = number(t.get("depth",0),"depth",-2*w,2*w)
    def z(y):
        return (y0-number(y,"y",0,h)+depth*cam.basis[1][1])/(-cam.basis[1][2])
    if "left" in t or "right" in t:
        keys(t,"depth left right y diameter","横向 trace")
        x1 = number(t.get("left"),"left",0,w)
        x2 = number(t.get("right"),"right",x1+EPS,w)
        cy = z(t.get("y"))
        return dict(spec,start=[x1-x0,depth,cy],end=[x2-x0,depth,cy],
                    radius=number(t.get("diameter"),"diameter",.01,h)*.5)
    keys(t,"x depth top bottom width","竖向 trace")
    x = number(t.get("x",x0),"x",0,w)-x0
    return dict(spec,xy=[x,depth],z=[z(t.get("bottom")),z(t.get("top"))],
                radius=number(t.get("width"),"width",.01,w)*.5)

COMMON = "id kind material surfaces label "
ROT = "xy z start end radius trace opening segments bevel "
TYPES = {
    "cylinder": ROT, "tube": ROT+"inner ", "vessel": ROT+"inner floor ",
    "liquid": ROT+"meniscus edge_width ", "profile": "xy profile opening segments bevel",
    "sphere": "center radius segments opening", "box":"center size yaw bevel",
    "prism": "points z", "path":"points radius segments bend",
    "mesh":"vertices faces smooth",
    "component":"device style component geometry_sha256 stretch translate smooth",
    "pipe":"points radius inner segments bend", "tank":"center size floor wall cut_front yaw",
    "helix":"xy z radius inner coil_radius turns hand start_angle steps_per_turn segments",
}


def span(d):
    a,b = vector(d.get("z"),2,"z")
    if b-a < 1.e-5:
        raise ValueError("z 必须为 [底部,顶部]，trace 的 top 必须高于 bottom")
    return a,b


def build_part(raw,cal,cam,global_opening):
    kind = raw.get("kind")
    if not isinstance(kind,str) or kind not in TYPES:
        raise ValueError(f"kind 可用 {', '.join(TYPES)}")
    keys(raw,COMMON+TYPES[kind],raw["id"])
    spec = calibrate(raw,cal,cam) if "trace" in raw else dict(raw)
    mesh = Mesh(spec)
    op = spec.get("opening",0)
    opening = global_opening if op=="section" else number(op,"opening",0,290)
    if 0 < opening < 1:
        raise ValueError("opening 用角度表示，剖开时至少 1°")
    count = spec.get("segments",32 if kind in ("path","pipe","helix") else (88 if kind=="sphere" else 128))
    if type(count)!=int or not 12<=count<=256:
        raise ValueError("segments 需要 12–256 的整数")
    r = number(spec.get("radius",None if "radius" in TYPES[kind] else 1),"radius",.0001)
    xy = vector(spec.get("xy",[0,0]),2,"xy")
    origin,axes = (*xy,0.),frame((0.,0.,1.))
    if kind=="mesh":
        from studio_catalog import surface
        surface(mesh,spec.get("vertices"),spec.get("faces"),external=True,degrees=spec.get("smooth",0))
    elif kind=="component":
        from studio_catalog import component
        component(mesh,spec)
    elif kind=="sphere":
        center = vector(spec.get("center"),3,"center")
        n = max(12,count//2)
        ns = [(cos(a),sin(a)) for a in (pi*(k/n-.5) for k in range(n+1))]
        ns[0],ns[-1] = (0.,-1.),(0.,1.)
        lathe(mesh,center,axes,[(nr*r,nz*r) for nr,nz in ns],opening,0,count,ns)
    elif kind=="box":
        size = vector(spec.get("size"),3,"size")
        cuboid(mesh,vector(spec.get("center"),3,"center"),size,number(spec.get("yaw",0),"yaw"),
               number(spec.get("bevel",.045*min(size)),"bevel",0))
    elif kind=="prism":
        prism(mesh,polygon(spec.get("points"),"points"),*span(spec))
    elif kind=="tank":
        tank(mesh,spec)
    elif kind in ("path","pipe","helix"):
        inner=number(spec.get("inner"),"inner",.0001,r-.0001) if "inner" in spec or kind=="pipe" else 0
        if kind=="helix":
            coil(mesh,spec,xy,r,inner,count)
        else:
            sweep(mesh,spec.get("points"),r,count,number(spec.get("bend",r*3),"bend",0),inner)
    elif kind=="profile":
        lathe(mesh,origin,axes,polygon(spec.get("profile"),"profile"),opening,
              number(spec.get("bevel",0),"bevel",0),count)
    else:
        if "start" in spec or "end" in spec:
            if "xy" in spec or "z" in spec:
                raise ValueError("start/end 与 xy/z 不能并用")
            origin = vector(spec.get("start"),3,"start")
            end = vector(spec.get("end"),3,"end")
            axes = frame(unit(sub(end,origin)))
            low,high = 0.,math.dist(origin,end)
        else:
            low,high = span(spec)
        thickness = high-low
        if kind in ("tube","vessel"):
            ri = number(spec.get("inner"),"inner",.0001,r-.0001)
            if kind=="vessel":
                floor = number(spec.get("floor"),"floor",.0001,high-low-.0001)
                shape = [(0.,low),(r,low),(r,high),(ri,high),(ri,low+floor),(0.,low+floor)]
                thickness = min(thickness,floor)
            else:
                shape = [(ri,low),(r,low),(r,high),(ri,high)]
            thickness = min(thickness,r-ri)
        elif kind=="liquid":
            m = number(spec.get("meniscus",min(.018*r,.03*thickness)),"meniscus",0,.20*min(r,thickness))
            shape = [(0.,low),(r,low),(r,high+m)]
            if m:
                for i in range(1,9):
                    t = i/8
                    shape.append((r-2*m*t,high+m*(1-t)**4))
            shape.append((0.,high))
        else:
            shape = [(0.,low),(r,low),(r,high),(0.,high)]
        bevel = number(spec.get("bevel",0 if kind=="liquid" else min(.026*r,.085*thickness)),"bevel",0)
        line = "edge_width" in spec
        if line:
            width = number(spec["edge_width"],"edge_width",.00001,.12*thickness)
            if not opening or m or bevel:
                raise ValueError("edge_width 只适用于剖开的平液面，请设置 meniscus=0 和 bevel=0")
            shape = [(0.,low),(r,low),(r,high-width),(r,high),(0.,high),(0.,high-width)]
        lathe(mesh,origin,axes,shape,opening,bevel,count,section_line=line)
    spec["opening_deg"] = opening
    return mesh.check()


def material(value):
    if isinstance(value,str):
        value = {"finish":value}
    keys(value,"finish color roughness metallic","material")
    preset = value.get("finish")
    if not isinstance(preset,str) or preset not in PALETTE:
        raise ValueError("finish 应取 "+", ".join(PALETTE))
    hex_,fam,rough,metal = PALETTE[preset]
    color = value.get("color","#"+hex_)
    if not isinstance(color,str) or not re.fullmatch("#[a-fA-F0-9]{6}",color):
        raise ValueError("color 需要 #RRGGBB")
    return (tuple(int(color[i:i+2],16)/255 for i in (1,3,5)), fam,
            number(value.get("roughness",rough),"roughness",.04,1),
            number(value.get("metallic",metal),"metallic",0,1))


def finishes(mesh):
    spec = mesh.spec
    base = material(spec.get("material","liquid" if spec["kind"]=="liquid" else "matte"))
    styles = keys(spec.get("surfaces",{}),"inner outer top cut base edge","surfaces")
    tags = sorted(set(t for idx,t,n in mesh.triangles))
    if set(styles)-set(tags):
        raise ValueError(f"{spec['id']} 指定的表面不存在，可用 {tags}")
    for tag in tags:
        rgb,family,rough,metal = base
        if tag in styles:
            rgb,family,rough,metal = material(styles[tag])
        elif tag=="edge":
            rgb,family,rough,metal = material(dict(finish="signal",color="#383D41",roughness=.84,metallic=0))
        elif family==4:
            k = dict(inner=.76,top=1.19,cut=.91,base=.82,outer=1.)[tag]
            rgb = tuple(min(1,c*k) for c in rgb)
        elif tag=="cut" and family not in (5,7):
            rough = max(.44,rough)
        yield tag,(rgb,family,rough,metal)


def validate_label(label,cal):
    if isinstance(label,str):
        label = dict(text=label)
    keys(label,"text number side pin anchor","label")
    string(label.get("text"),"label.text",64)
    if label.get("side","auto") not in ("left","right","auto"):
        raise ValueError("side 需要 left/right/auto")
    if "number" in label and (type(label["number"])!=int or not 1<=label["number"]<=999):
        raise ValueError("number 需要 1–999 的整数")
    if "pin" in label and "anchor" in label:
        raise ValueError("pin 为参考图像素，anchor 为相对位置，二选一")
    if "pin" in label:
        if cal is None:
            raise ValueError("使用 pin 需要 reference")
        p = vector(label["pin"],2,"pin")
        if not all(0<=a<b for a,b in zip(p,cal["size_px"])):
            raise ValueError("pin 超出原图")
    if "anchor" in label and any(a<0 or a>1 for a in vector(label["anchor"],2,"anchor")):
        raise ValueError("anchor 取零到一的部件局部宽高比例")
    return label


def canonical(job):
    return json.dumps(job,sort_keys=True,ensure_ascii=False,separators=(",",":"),allow_nan=False).encode("utf8")


def sha(data):
    return hashlib.sha256(data).hexdigest()

def relationships(job,by_id):
    items = job.get("relations",[])
    if not isinstance(items,list) or len(items)>256:
        raise ValueError("relations 需要最多 256 条关系")
    results = []
    for i,row in enumerate(items):
        keys(row,"a b rule min max tolerance","relations")
        a,b = (string(row.get(q),q,48) for q in ("a","b"))
        test = row.get("rule")
        if a==b or a not in by_id or b not in by_id:
            raise ValueError(f"关系 {i+1} 的 a 和 b 需引用两个不同且已存在的零件")
        A,B = by_id[a],by_id[b]
        sa,sb = A.spec,B.spec
        def bound(m):
            return m.spec["z"] if "z" in m.spec else [q[2] for q in m.bounds]
        al,ah = bound(A)
        bl,bh = bound(B)
        tol = number(row.get("tolerance",1e-5),"tolerance",0)
        lo,hi = number(row.get("min",0),"min"),number(row.get("max",1e6),"max")
        strict = False
        if test in ("coaxial","in_bore","contained","immersed"):
            if not all("z" in p and "radius" in p for p in (sa,sb)):
                raise ValueError(f"{test} 要求两件都是竖直圆形件")
            dr = math.dist(sa.get("xy",(0,0)),sb.get("xy",(0,0)))
        if test=="coaxial":
            val,hi = dr,tol
        elif test=="below":
            val,strict = bl-al,True
        elif test=="above":
            val,strict = ah-bh,True
        elif test=="aligned_bottom":
            val,hi = abs(al-bl),tol
        elif test=="aligned_top":
            val,hi = abs(ah-bh),tol
        elif test=="rests_on":
            val,hi = abs(al-bh),tol
        elif test=="gap":
            val = al-bh
        elif test in ("in_bore","contained"):
            if "inner" not in sb or min(ah,bh)-max(al,bl)<EPS:
                raise ValueError(f"{a} 与 {b} 没有有效腔体重叠")
            val = sb["inner"]-dr-sa["radius"]
            if (sb.get("floor") and al<bl+sb["floor"]-tol) or (test=="contained" and (ah>bh+tol or al<bl-tol)):
                raise ValueError(f"{a} 穿过 {b} 的底部或超出容器")
        elif test=="immersed":
            if sb["kind"]!="liquid" or al<bl-tol or ah<bh-tol or dr+sa["radius"]>sb["radius"]+tol:
                raise ValueError(f"{a} 末端未处在 {b} 的可用液体范围")
            val,strict = bh-al,True
        else:
            raise ValueError("未知 rule。可用 below/above/aligned_bottom/aligned_top/rests_on/gap/coaxial/in_bore/contained/immersed")
        if ((strict and val<=0) or val<lo-EPS or val>hi+EPS):
            raise ValueError(f"关系未通过 {a} {test} {b}，实测 {val:.6g}，允许 {lo:.6g}~{hi:.6g}"+(" 且须大于 0" if strict else ""))
        results.append(dict(rule=test,a=a,b=b,value=round(val,7),passed=True))
    return results


@dataclass
class Scene:
    job: dict
    camera: Camera
    calibration: dict
    meshes: list
    materials: list
    checks: list
    triangles: int
    warnings: list

    def summary(self):
        return dict(blueprint_sha256=sha(canonical(self.job)),unit=self.job["unit"],
                    closed_shells=len(self.meshes),triangles=self.triangles,
                    parts=[dict(id=m.spec["id"],kind=m.spec["kind"],bounds=m.bounds,
                                triangles=len(m.triangles),opening=m.spec["opening_deg"],
                                surfaces=sorted(f)) for m,f in zip(self.meshes,self.materials)],
                    source_sha256=(self.calibration or {}).get("source_sha256"),
                    relations=self.checks,warnings=self.warnings)


def compile_scene(job):
    keys(job,"blueprint unit evidence assumptions reference view opening parts relations detail language reconstruction lighting legend","blueprint")
    if "lighting" in job:
        rig=keys(job["lighting"],"mirror balance","lighting")
        if type(rig.get("mirror",False))!=bool:
            raise ValueError("lighting.mirror 应为布尔值")
        number(rig.get("balance",0),"lighting.balance",-.5,.5)
    if "reconstruction" in job:
        from studio_fit import verify_solution
        verify_solution(job)
    if type(job.get("blueprint"))!=int or job["blueprint"]!=1:
        raise ValueError("blueprint 格式版本须为整数 1")
    if job.get("unit") not in ("relative","mm"):
        raise ValueError("unit 需为 relative 或有明确尺寸依据的 mm")
    string(job.get("evidence"),"evidence",1000)
    if job.get("language","zh") not in ("zh","en"):
        raise ValueError("language 需为 zh/en")
    notes = job.get("assumptions",[])
    if not isinstance(notes,list) or len(notes)>64:
        raise ValueError("assumptions 需使用字符串列表")
    for note in notes:
        string(note,"assumptions",500)
    cam = camera(job)
    cal = calibration(job,cam)
    if cal and job["unit"]!="relative":
        raise ValueError("像素校准示意使用 relative，不把像素当作毫米")
    opening = number(job.get("opening",84),"opening",1,290)
    parts = job.get("parts")
    if not isinstance(parts,list) or not 1<=len(parts)<=MAX_PARTS:
        raise ValueError(f"parts 需要 1–{MAX_PARTS} 个零件")
    total,labels,by_id,styles,nums,warnings = 0,0,{},[],set(),[]
    for i,raw in enumerate(parts):
        ident = raw.get("id") if isinstance(raw,dict) else None
        if not isinstance(ident,str) or not IDENT.fullmatch(ident) or ident in by_id:
            raise ValueError(f"零件 {i+1} 的 id 应唯一，以英文字母开头，限字母数字和 ._-")
        try:
            mesh = build_part(raw,cal,cam,opening)
            styles.append(dict(finishes(mesh)))
            if "label" in raw:
                labels += 1
                label = validate_label(raw["label"],cal)
                mesh.spec["label"] = label
                if "number" in label:
                    if label["number"] in nums:
                        raise ValueError("编号重复")
                    nums.add(label["number"])
        except ValueError as e:
            raise ValueError(f"零件 {ident}，{e}") from e
        by_id[ident] = mesh
        total += len(mesh.triangles)
        if total > MAX_TRIS:
            raise ValueError(f"三角面数超过 {MAX_TRIS}，请降低小零件的 segments")
    if sum(map(len,styles))>512:
        raise ValueError("材质表面数量超过 512，请拆分组件")
    if labels>24:
        raise ValueError("单图引线最多 24 条。请按子组件拆图")
    if "legend" in job:
        from studio_numbered import validate
        validate(job,cal,labels,nums)
    if "detail" in job:
        d = keys(job["detail"],"part at width title side","detail")
        if string(d.get("part"),"detail.part") not in by_id:
            raise ValueError("detail 应指向可见零件")
        if d.get("at","bottom") not in ("top","center","bottom"):
            raise ValueError("detail.at 取 top/center/bottom")
        number(d.get("width",.2),"detail.width",.04,.48)
        string(d.get("title"),"detail.title",34)
        if d.get("side","right") not in ("left","right"):
            raise ValueError("detail.side 取 left/right")
    checks = relationships(job,by_id)
    if cal and not checks and len(by_id)>1:
        warnings.append("尚无独立关系约束，请对照原图核查端点、遮挡和间隙")
    meshes = list(by_id.values())
    # Flag coaxial solids that would be inaccessible behind an uncut sleeve.
    for a in meshes:
        pa = a.spec
        if "z" not in pa or "radius" not in pa:
            continue
        for b in meshes:
            pb = b.spec
            if (pa["kind"] not in ("cylinder","tube") or pb["kind"]!="tube" or "z" not in pb or pa["radius"]>pb["inner"] or
                math.dist(pa.get("xy",(0,0)),pb.get("xy",(0,0)))>.05*pb["inner"]):
                continue
            if (pb["z"][1]-pb["z"][0])<2*pb["radius"]:
                continue
            if min(pa["z"][1],pb["z"][1])<=max(pa["z"][0],pb["z"][0]):
                continue
            if not any({r["a"],r["b"]}=={pa["id"],pb["id"]} and r["rule"] in ("below","aligned_bottom","above")
                       for r in checks):
                warnings.append(f"{pa['id']} 与 {pb['id']} 套合，原图端部伸出或齐平需单独确认")
    return Scene(job,cam.fit(meshes),cal,meshes,styles,checks,total,warnings)
