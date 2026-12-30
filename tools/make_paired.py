"""Build the original paired-view calibration fixture, from dimensions alone.

No existing drawing, private scan, web request, Blender file or model is an
input. The analytic construction and the solver use separate projections.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
from xml.sax.saxutils import escape

ROOT=Path(__file__).resolve().parents[1]/"skills"/"paper-figure-reference"
FONT=ROOT/"assets"/"fonts"/"NotoSansCJKsc-Regular.otf"

# All lengths below use a virtual grid. One tick on the drawing is 0.5 mm.
parts=[]
def add(name,x,y,b,t,width,material,depth=0,label=None):
    entry=dict(id=name,kind="box" if depth else "cylinder",material=material)
    if label:
        n,text,side=label
        entry["label"]=dict(number=n,text=text,side=side)
        anchors={3:[.45,.25],6:[.72,.79],7:[.72,.78]}
        if n in anchors:
            entry["label"]["anchor"]=anchors[n]
    if depth:
        entry["bevel"]=round(min(4,(t-b)*.15),2)
    parts.append((entry,x,y,b,t,width,depth or width))

add("base",0,0,0,42,520,"navy",300,(7,"底座","right"))
add("deck",0,0,42,53,512,"steel",292)
add("seat",0,36,53,78,193,"steel",136,(6,"承压台","right"))
add("seat_face",0,36,78,88,157,"silver")
for stem,x,y in (("left",-174,-13),("right",174,85)):
    add(stem+"_foot",x,y,53,74,58,"dark_metal")
    add(stem+"_post",x,y,74,390,27,"silver",label=(3,"导柱","left") if x<0 else None)
    add(stem+"_cap",x,y,390,403,47,"dark_metal")
add("beam",0,36,403,449,438,"enamel",172,(1,"上横梁","left"))
add("drive",0,36,449,492,109,"navy",label=(2,"驱动座","right"))
add("collar",0,36,372,403,96,"dark_metal")
add("bearing",0,36,353,372,65,"brass")
add("shaft",0,36,236,353,38,"silver",label=(4,"压杆","right"))
add("platen",0,36,208,236,211,"enamel",132,(5,"上压板","left"))
add("contact",0,36,195,208,158,"steel")
SWATCH={"navy":"284b63","enamel":"42829c","silver":"d9e1e4","dark_metal":"516671",
        "brass":"d8a469","steel":"9db2bb"}


def sheet(side,dest):
    import resvg_py
    w,h,ox,oy,pitch,factor=(520,548,260,454,0.,.75) if side else (740,712,370,592,16.,1.)
    s=math.sin(math.radians(pitch))
    c=math.cos(math.radians(pitch))
    traces={}
    entries=[]
    for spec,x,y,z0,z1,width,depth in parts:
        u=ox+factor*(y if side else x)
        v0=oy-factor*(z0*c+s*y)
        v1=oy-factor*(z1*c+s*y)
        size=factor*(depth if side else width)
        traces[spec["id"]]=dict(x=u,top=round(v1,7),bottom=round(v0,7),width=size)
        r=size*.5
        rise=s*depth/2
        paint="#"+SWATCH[spec["material"]]
        top=f'<ellipse cx="{u}" cy="{v1}" rx="{r}" ry="{rise}" fill="#d9e5e8"/>'
        if spec["kind"]=="box":
            body=f'<rect x="{u-r}" y="{v1+rise}" width="{size}" height="{v0-v1}"/>'
            top=f'<rect x="{u-r}" y="{v1-rise}" width="{size}" height="{2*rise}" fill="#e5eef1"/>'
        else:
            if rise:
                body=(f'<path d="M {u-r} {v1} V {v0} a {r} {rise} 0 0 0 {size} 0 V {v1}Z"/>')
            else:
                body=f'<rect x="{u-r}" y="{v1}" width="{size}" height="{v0-v1}"/>'
        entries.append(((z0 if not side else x),f'<g fill="{paint}">{body}{top if rise else ""}</g>'))
    doc=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}">',
         '<rect width="100%" height="100%" fill="#fff"/>',
         '<g stroke="#274454" stroke-width="1.1" stroke-linejoin="round">']
    doc.extend(text for _,text in sorted(entries,key=lambda item:item[0]))
    doc.append('</g><g font-family="Noto Sans CJK SC" fill="#274454">')
    title="SIDE   /   +90°" if side else "FRONT   /   16°"
    doc.append(f'<text x="30" y="35" font-size="17" font-weight="500">{escape(title)}</text>')
    # Endplate centers mark measurable end planes on both views. A red
    # center cross is a drafting mark, never a part or a load reading.
    for t in traces.values():
        for y in (t["top"],t["bottom"]):
            doc.append(f'<path d="M {t["x"]-3} {y}h6 m-3 -3 v6" stroke="#af4d2d" stroke-width="1.4"/>')
    length=100*factor
    doc.append(f'<path d="M 40 {h-34} h{length} m0 -5 v10 m-{length} 0 v-10" stroke="#274454" stroke-width="2"/>')
    doc.append(f'<text x="{length+51}" y="{h-28}" font-size="16">50 mm</text></g></svg>')
    raw=resvg_py.svg_to_bytes(svg_string="".join(doc),font_files=[str(FONT)],
              font_family="Noto Sans CJK SC",skip_system_fonts=True)
    name="side" if side else "front"
    (dest/(name+".png")).write_bytes(raw)
    cal=dict(axis_x=ox,origin_y=oy,source_sha256=hashlib.sha256(raw).hexdigest(),
             size_px=[w,h],scale=dict(a=[40,h-34],b=[40+length,h-34],mm=50,
                                    evidence="Original fixture, 50 mm horizontal scale bar"))
    return cal,traces


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--outdir",type=Path,required=True,help="New, empty output location")
    dest=p.parse_args().outdir
    dest.mkdir(exist_ok=False,parents=True)
    front,front_traces=sheet(False,dest)
    side,side_traces=sheet(True,dest)
    items=[dict(p,trace=front_traces[p["id"]],side_trace=side_traces[p["id"]]) for p,*_ in parts]
    job=dict(observations=1,evidence="原创双柱压台教学模型。两幅独立的正交投影，十字标示端面中心，底部为共同标尺。",
             assumptions=["仅示意。局部圆角及表面材质用于区分组件，无试验数据。"],
             reference=front,view=dict(elevation=16),side=dict(reference=side,azimuth=90,
                 elevation=0,same_length_px=[100,75],tolerance_px=.02,evidence="同一坐标原点与水平比例尺，侧视图取 +90°"),
             parts=items,relations=[dict(a=a,b=b,rule="rests_on") for a,b in
                 (("deck","base"),("seat","deck"),("seat_face","seat"),("beam","left_cap"),
                  ("beam","right_cap"),("drive","beam"),("shaft","platen"),("collar","bearing"))])
    (dest/"observations.json").write_bytes((json.dumps(job,ensure_ascii=False,indent=2)+"\n").encode("utf-8"))


if __name__=="__main__":
    main()
