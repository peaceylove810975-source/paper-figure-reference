"""Portable parameterized exterior and interior geometry in illustrative design units."""
from math import cos,sin,pi,sqrt
from device_materials import SPEC
def add(a,b): return tuple(x+y for x,y in zip(a,b))
def sub(a,b): return tuple(x-y for x,y in zip(a,b))
def mul(a,k): return tuple(v*k for v in a)
def dot(a,b): return sum(i*j for i,j in zip(a,b))
def cross(a,b): return (a[1]*b[2]-a[2]*b[1],a[2]*b[0]-a[0]*b[2],a[0]*b[1]-a[1]*b[0])
def norm(a): return sqrt(dot(a,a))
def unit(a): return mul(a,1/norm(a))
CUT_FRONT=(.5,-1,.45)
CUT_HALF_ANGLE=pi*.30


def in_removed_arc(x,y):
    """True on the front sector removed from a vertical shell."""
    ax,ay,_=CUT_FRONT
    return x*ax+y*ay > cos(CUT_HALF_ANGLE)*sqrt((x*x+y*y)*(ax*ax+ay*ay))


def ringmesh(a,b,r1,r2,wall=0,cut=False,n=96):
    # Winding defined along the local axis. Longitudinal slot is explicitly capped.
    uz=unit(sub(b,a)); ux=unit(cross((0,1,0) if abs(uz[1])<.85 else (0,0,1),uz));uy=cross(uz,ux)
    # Remove an arc facing the camera, projected perpendicular to this part's axis.
    from math import atan2
    front=CUT_FRONT; phi=atan2(dot(front,uy),dot(front,ux))
    k=n+1 if cut else n
    st=phi+CUT_HALF_ANGLE if cut else 0; span=pi*1.4 if cut else 2*pi
    angles=[st+span*i/n for i in range(k)]
    def ring(o,r):return [add(o,add(mul(ux,r*cos(t)),mul(uy,r*sin(t)))) for t in angles]
    verts=ring(a,r1)+ring(b,r2);faces=[]
    def quad(i,j,p,q):faces.append([i,j,p,q])
    for i in range(n):
        j=(i+1)%k;quad(i,j,k+j,k+i)
    if wall>0:
        if wall>=min(r1,r2): raise ValueError('wall must leave a bore')
        verts+=ring(a,r1-wall)+ring(b,r2-wall)
        for i in range(n):
            j=(i+1)%k
            quad(2*k+j,2*k+i,3*k+i,3*k+j);quad(j,i,2*k+i,2*k+j);quad(k+i,k+j,3*k+j,3*k+i)
        if cut:
            quad(0,k,3*k,2*k);quad(n,2*k+n,3*k+n,k+n)
    else:
        faces+=[list(reversed(range(k))),list(range(k,2*k))]
    return verts,faces
def pouring_rim(z0,z1,outer,wall,cut=False):
    """Flare the top of the crucible rim outward into an open pouring channel."""
    points,faces=ringmesh((0,0,z0),(0,0,z1),outer,outer,wall,cut,n=240)
    for i,(x,y,z) in enumerate(points):
        if z!=z1 or x<=0:continue
        radius=sqrt(x*x+y*y)
        # The channel is widest at the inside edge. Keep the bottom collar
        # circular to join the tapered vessel without any overlapping boxes.
        inner=radius<outer-.5*wall
        width=.238 if inner else .284
        u=y/(radius*width)
        if abs(u)>=1:continue
        blend=(1-u*u)**2
        scale=1+(.260 if inner else .224)*blend/radius
        points[i]=(x*scale,y*scale,z-(z1-z0)*.46*blend)
    return points,faces


def ellipsoidmesh(center,radii,n=20,m=12):
    """Closed, smooth marker with a single vertex at each pole."""
    rx,ry,rz=radii
    points=[add(center,(0,0,-rz))]
    for i in range(1,m):
        phi=pi*(i/m-.5)
        for j in range(n):
            angle=2*pi*j/n
            points.append(add(center,(rx*cos(phi)*cos(angle),ry*cos(phi)*sin(angle),rz*sin(phi))))
    north=len(points)
    points.append(add(center,(0,0,rz)))
    faces=[]
    for j in range(n):
        cur,nxt=1+j,1+(j+1)%n
        faces.append([0,nxt,cur])
        for _ in range(m-2):
            faces.append([cur,nxt,nxt+n,cur+n])
            cur+=n
            nxt+=n
        faces.append([cur,nxt,north])
    return points,faces


def boxmesh(center,dims):
    dx,dy,dz=[x/2 for x in dims]
    return ([add(center,(x*dx,y*dy,z*dz)) for x,y,z in ((-1,-1,-1),(1,-1,-1),(1,1,-1),(-1,1,-1),(-1,-1,1),(1,-1,1),(1,1,1),(-1,1,1))],
            [[3,2,1,0],[4,5,6,7],[0,1,5,4],[1,2,6,5],[2,3,7,6],[3,0,4,7]])
class Assembly:
    def __init__(self): self.parts=[]
    def push(self,name,mat,geom,role):
        if mat not in SPEC:raise KeyError(mat)
        if any(p[0]==name for p in self.parts):raise ValueError(name)
        self.parts.append((name,mat,geom,role))
    def box(self,name,dims,c,mat='stainless_steel',role='structure'):
        self.push(name,mat,('box',c,dims),role)
    def rod(self,name,a,b,r,mat='stainless_steel',role='structure',r2=None,wall=0):
        self.push(name,mat,('lathe',a,b,r,r2 if r2 is not None else r,wall),role)
    def cyl(self,n,r,z1,z2,mat='stainless_steel',xy=(0,0),role='structure',r2=None,wall=0):
        self.rod(n,(*xy,z1),(*xy,z2),r,mat,role,r2,wall)
    def shell(self,n,r,z1,z2,m='stainless_steel',xy=(0,0),w=.10):
        self.cyl(n,r,z1,z2,m,xy,'shell',wall=w)
    def port(self,n,a,b,r=.16,m='stainless_steel'):
        # The tube and collar meet at a shoulder. Overlapping their bores or
        # coincident end caps produces dark, speckled rims in a path tracer.
        axis=sub(b,a)
        shoulder=sub(b,mul(unit(axis),min(.065,norm(axis)*.35)))
        self.rod(n,a,shoulder,r,m,'port',wall=r*.22)
        self.rod(n+'_lip',shoulder,b,r*1.25,m,'port',wall=r*.47)
    def case(self,n,w,d,h,z=0,m='powder_coated_metal'):
        t=min(w,d,h)*.065
        self.box(n+'_floor',(w,d,t),(0,0,z+t/2),m)
        # Butt joints keep the external envelope and avoid coplanar panels.
        mid=z+(h+t)/2
        self.box(n+'_back',(w,t,h-t),(0,d/2-t/2,mid),m)
        for tag,s in [('l',-1),('r',1)]:
            self.box(n+'_'+tag,(t,d-2*t,h-t),(s*(w/2-t/2),0,mid),m,'shell')
        self.box(n+'_front',(w,t,h-t),(0,-d/2+t/2,mid),m,'panel')
    def foot(self,x=2.5,y=1.7,z=.08):self.box('base',(x,y,z),(0,0,z/2),'powder_coated_metal')
    def shaft(self,z1,z2,mat='brushed_steel'):self.cyl('drive_shaft',.09,z1,z2,mat,role='internal')
    def display(self,x=0,z=1.0,y=-.76):
        self.box('display_bezel',(.92,.09,.48),(x,y,z),'rubber','control')
        self.box('readout',(.76,.04,.33),(x,y-.053,z),'acrylic','control')
    def coil(self,n,r,z1,z2,turns,wire,mat='copper',xy=(0,0)):
        pts=[]; step=24
        for i in range(step*turns+1):
            a=2*pi*i/step;pts.append((xy[0]+r*cos(a),xy[1]+r*sin(a),z1+(z2-z1)*i/(step*turns)))
        self.push(n,mat,('path',pts,wire),'internal')
    def plates(self,n,count,w,d,z1,z2,m='aluminum'):
        for i in range(count):self.box(n+str(i+1),(w,d,.08),(0,0,z1+(z2-z1)*i/max(count-1,1)),m,'internal')
    def disk(self,n,r,z,m='stainless_steel',xy=(0,0)):self.cyl(n,r,z,z+.07,m,xy,'internal')
    def bank(self,n,coords,z1,z2,r,m='brushed_steel',hollow=False):
        for i,(x,y) in enumerate(coords): self.cyl(n+str(i+1),r,z1,z2,m,(x,y),'internal',wall=(r*.21 if hollow else 0))
    def mesh(self,geom,cut=False):
        if geom[0]=='box': return boxmesh(*geom[1:])
        if geom[0]=='pour_rim':return pouring_rim(*geom[1:],cut=cut)
        if geom[0]=='ellipsoid':return ellipsoidmesh(*geom[1:])
        if geom[0]=='lathe':return ringmesh(*geom[1:],cut=cut and geom[-1]>0)
        # Connected swept tube, shared rings and clean caps at both ends.
        pts,r=geom[1:]; v=[]; f=[]; nn=16
        for i,p in enumerate(pts):
            t=unit(sub(pts[min(i+1,len(pts)-1)],pts[max(i-1,0)]))
            a=unit(cross((0,0,1) if abs(t[2])<.9 else (0,1,0),t));b=cross(t,a)
            v += [add(p,add(mul(a,r*cos(j*2*pi/nn)),mul(b,r*sin(j*2*pi/nn)))) for j in range(nn)]
            if i:
                for j in range(nn):
                    k=(j+1)%nn;o=(i-1)*nn;f.append([o+j,o+k,o+nn+k,o+nn+j])
        f.extend([list(reversed(range(nn))), list(range(len(v)-nn,len(v)))])
        return v,f
