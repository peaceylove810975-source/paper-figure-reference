"""Optional numbered rails and bottom key. Never copies pixels from a source.
All measured positions are expanded into the saved blueprint for offline replay.
"""
import base64
import math
import re
from statistics import median

from studio_geometry import keys,vector
from studio_layout import (arrange,circle,conflicts,intersect,measure_text,pixel_for_pin,
                           polyline,q,separation,words)


def require(ok,why):
    if not ok:
        raise ValueError(why)


def one(items,key,value,what):
    require(isinstance(items,list) and all(isinstance(a,dict) for a in items),"缺少"+what+"记录")
    matches=[a for a in items if a.get(key)==value]
    require(len(matches)==1 and value is not None,what+"缺失或重复，核实位置后填写 positions，或改用 columns")
    return matches[0]


def resolve_positions(job,measured):
    """Join via the explicitly chosen anchor, then independently check the numeral."""
    result=[]
    for part in job["parts"]:
        if "label" not in part:
            continue
        label=part["label"]
        require(isinstance(label,dict) and isinstance(measured.get("pins"),dict),"需提供已确认的编号和原图落点")
        pin=vector(label.get("pin"),2,"label.pin")
        choices=[k for k,v in measured["pins"].items() if math.dist(vector(v,2,"pin"),pin)<=1.]
        require(len(choices)==1,"未找到唯一对应点，核对 pin 或用 columns 另排")
        lead=one(measured.get("leaders"),"pin_id",choices[0],"引线")
        pair=one(measured.get("index_pairs"),"leader_id",lead.get("id"),"编号配对")
        n=label.get("number")
        require(type(n)==int and type(pair.get("number_hint"))==int and pair["number_hint"]==n,
                f"编号 {n} 与字形候选未吻合，请核对原图和图例后明确填写 positions")
        require(lead.get("confidence") in ("high","medium") and lead.get("side") in ("left","right"),
                f"编号 {n} 的引线不确定，请核实")
        if label.get("side","auto")=="auto":
            label["side"]=lead["side"]
        require(label["side"]==lead["side"],f"编号 {n} 位于不同侧，请核实")
        block=one(measured.get("legend_blocks"),"id",pair.get("block_id"),"底栏文字框")
        path=lead.get("path")
        require(isinstance(path,list) and 2<=len(path)<=9 and math.dist(vector(path[-1],2,"path"),pin)<=1.,
                f"编号 {n} 引线末端不明")
        path=path[:-1]
        # Avoid treating a tiny kink at the boundary of a detected dot as an intended elbow.
        if len(path)>2 and math.dist(vector(path[-1],2,"path"),pin)<.014*max(measured["reference"]["size_px"]):
            path=path[:-1]
        result.append(dict(number=n,box=lead.get("label_bbox"),path=path,footer=block.get("bbox")))
    return sorted(result,key=lambda r:r["number"])


def validate(job,cal,labels,nums):
    opt=keys(job["legend"],"positions columns stroke ink","legend")
    require(labels and len(nums)==labels,"底栏排版要求每个 label 有独立 number")
    require("detail" not in job,"底栏和局部放大请分图输出")
    for k in ("stroke","ink"):
        if k in opt:
            c=opt[k]
            require(isinstance(c,str) and re.fullmatch(r"#[0-9a-fA-F]{6}",c),"图例颜色须为 #RRGGBB")
            rgb=[int(c[i:i+2],16) for i in (1,3,5)]
            require(sum(x*a for x,a in zip(rgb,(.21,.72,.07)))<=187,"图例颜色在白底上对比过低")
    if "positions" not in opt:
        n=opt.get("columns",1)
        require(type(n)==int and 1<=n<=min(labels,4),"columns 须为 1–4 且不超过标注总数")
        return
    require("columns" not in opt,"positions 与 columns 二选一")
    slots=opt["positions"]
    require(slots!="measured","positions=measured 需要原图的 --candidates")
    require(cal and isinstance(slots,list) and len(slots)==len(nums),"positions 需逐项匹配原图和编号")
    w,h=cal["size_px"]
    seen=set()
    for row in slots:
        keys(row,"number box path footer","positions")
        n=row.get("number")
        require(type(n)==int and n in nums and n not in seen,"positions 编号重复或缺失")
        seen.add(n)
        for k in ("box","footer"):
            x,y,r,b=vector(row.get(k),4,"positions."+k)
            require(0<=x<r<=w and 0<=y<b<=h and r-x>=2 and b-y>=3,"文字框越界或过小")
        path=row.get("path")
        require(isinstance(path,list) and 1<=len(path)<=8,"path 需给出起点和可选的折点，不含目标点")
        prev=None
        for p in path:
            x,y=vector(p,2,"positions.path")
            require(0<=x<w and 0<=y<h and (x,y)!=prev,"引线坐标越界或重复")
            prev=x,y
    for part in job["parts"]:
        if "label" in part:
            require("pin" in part["label"],"按原图排版需要每项的原图 pin")


def measured(scene,rows,view,font,w,h):
    opt=scene.job["legend"]
    slots={i["number"]:i for i in opt["positions"]}
    scale=view["scale"]
    ref=scene.calibration
    def local(x,y):
        return pixel_for_pin(ref,view,(x,y))
    dx,dy=(-v for v in local(0,0))
    ww,hh=(v*scale for v in ref["size_px"])
    require(dx>=-6 and dy>=-6 and dx+w<=ww+6 and dy+h<=hh+6,"模型超出原图，核实投影或改用 columns")
    def em(key):
        return scale*median(s[key][3]-s[key][1] for s in slots.values())
    f=em("box")*1.12
    ff=em("footer")*.94
    footer=[]
    placed=[]
    for r in rows:
        a=slots[r["number"]]
        path=[local(*pt) for pt in a["path"]]
        side=r["side"]
        require((path[0][0]<r["x"])==(side=="left"),"引线起点侧别与指定位置不符")
        require(math.dist(path[-1],(r["x"],r["y"]))>r["marker"]["radius"],"引线末段过短，请略去目标点")
        x,y,b,t=a["box"]
        nx,ny=local(.5*(x+b),.5*(y+t))
        half=measure_text(font,str(r["number"]))*f*.5
        if side=="left":
            nx=min(nx,path[0][0]-half-.16*f)
        else:
            nx=max(nx,path[0][0]+half+.16*f)
        placed.append(dict(r,points=path+[(r["x"],r["y"])],number_at=[nx,ny],label_y=ny))
        x,y,b,t=a["footer"]
        lx,ly=local(x,.5*(y+t))
        footer.append(dict(number=r["number"],x=lx,y=ly,text=key_text(r)))
    # Keep the chosen anchors and column origins when text is translated.
    # Reduce the common font only slightly, otherwise require an explicit reflow.
    widths=[]
    for k in footer:
        end=min([ww-dx-.28*ff]+[j["x"]-.5*ff for j in footer
                   if j["x"]>k["x"] and abs(j["y"]-k["y"])<ff*1.08])
        widths.append((end-k["x"])/measure_text(font,k["text"]))
    actual=min([ff]+widths)
    require(actual>=ff*.8 and actual*70>=max(ww,hh),"底栏过密或字号过小，请改用 columns 或拆图")
    return placed,footer,dx,dy,ww,hh,f,actual


def key_text(r):
    return f'{r["number"]}.\u2002{r["text"]}'


def flowed(scene,rows,objects,font,w,h):
    columns=scene.job["legend"].get("columns",min(3,len(rows)))
    f=max(w,h)*(.040 if w<1.4*h else .032)
    ff=.83*f
    for r in rows:
        r["lines"]=[r["text"]]
        r["length"]=max(.25,measure_text(font,str(r["number"]))-.7)
    placed,spaces,ypad=arrange(rows,None,w,h,f,objects)
    for r in placed:
        sign=-1 if r["side"]=="left" else 1
        r["number_at"]=[r["points"][0][0]+sign*(.35+measure_text(font,str(r["number"]))/2)*f,r["label_y"]]
    ordered=sorted(placed,key=lambda r:r["number"])
    lengths=[max(measure_text(font,key_text(r)) for r in ordered[i::columns])*ff for i in range(columns)]
    minimum=sum(lengths)+1.2*ff*(columns-1)+2*f
    ww=max(minimum,w+sum(spaces.values())+1.65*f)
    dx=(ww-w+spaces["left"]-spaces["right"])*.5
    dy=ypad+.85*f
    # Balance short keys on a broad sheet rather than pushing to the two margins.
    gap=min((ww-sum(lengths)-2*f)/max(1,columns-1),max(5*ff,ww/(columns+1)*.82))
    origin=(ww-sum(lengths)-gap*(columns-1))*.5
    footer=[]
    top=h+ypad+1.45*f
    for i,r in enumerate(ordered):
        j=i%columns
        x=origin+sum(lengths[:j])+j*gap-dx
        footer.append(dict(number=r["number"],text=key_text(r),x=x,y=top+(i//columns)*1.53*ff))
    hh=footer[-1]["y"]+dy+1.18*ff
    require(70*ff>=max(ww,hh),"图例太密，请减少列数、缩短文字或拆图")
    return placed,footer,dx,dy,ww,hh,f,ff


def guard(placed,footer,mask,font,dx,dy,ww,hh,f,ff):
    # All coordinates use model pixels until the final SVG transform.
    boxes=[]
    floor=mask.getbbox()[3]
    def box(x,y,glyphs,size,middle=False):
        wt=measure_text(font,glyphs)*size
        x-=wt*.5 if middle else 0
        a,b,c,d=x,y-.55*size,x+wt,y+.55*size
        require(a+dx>=0 and c+dx<=ww and b+dy>=0 and d+dy<=hh,"文字超出画布，请改用 columns")
        require(not any(a<g and c>e and b<j and d>k for e,k,g,j in boxes),"文字重叠，请改用 columns")
        left,top,right,bottom=max(0,int(a)),max(0,int(b)),min(mask.width,math.ceil(c)),min(mask.height,math.ceil(d))
        if left<right and top<bottom:
            require(mask.crop((left,top,right,bottom)).getbbox() is None,"文字遮挡模型，请移到空白处或改用 columns")
        boxes.append((a,b,c,d))
    for r in placed:
        box(*r["number_at"],str(r["number"]),f,True)
    for r in footer:
        require(r["y"]-.55*ff>floor,"底栏遮住模型，请改用 columns")
        box(r["x"],r["y"],r["text"],ff)
    for r in placed:
        for x,y,u,v in boxes:
            edges=[(x,y),(u,y),(u,v),(x,v),(x,y)]
            for a,b in zip(r["points"],r["points"][1:]):
                require(not (x<=a[0]<=u and y<=a[1]<=v) and not any(
                    intersect(a,b,c,d) for c,d in zip(edges,edges[1:])),"引线穿过文字，请改用 columns")
    require(not conflicts(placed),"原引线交叉，请调整折点或改用 columns")


def compose_numbered(scene,rows,objects,view,font,image_bytes,mask):
    opts=scene.job["legend"]
    w,h=view["width"],view["height"]
    fixed="positions" in opts
    if fixed:
        result=measured(scene,rows,view,font,w,h)
    else:
        result=flowed(scene,rows,objects,font,w,h)
    placed,footer,dx,dy,ww,hh,f,ff=result
    guard(placed,footer,mask,font,dx,dy,ww,hh,f,ff)
    scl=min(1.,(1450 if view["draft"] else 3600)/max(ww,hh))
    W,H=round(ww*scl),round(hh*scl)
    require(min(W,H)>=32 and 0<ww<=1.e6 and 0<hh<=1.e6,"画布比例异常")
    img=base64.b64encode(image_bytes).decode("ascii")
    stroke=opts.get("stroke","#C82921")
    ink=opts.get("ink","#17232C")
    body=['<?xml version="1.0" encoding="UTF-8"?>',
          f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="{W}" height="{H}" viewBox="0 0 {q(ww)} {q(hh)}">',
          '<rect width="100%" height="100%" fill="white"/>',
          f'<g transform="translate({q(dx)} {q(dy)})">',
          f'<image id="model" width="{w}" height="{h}" xlink:href="data:image/png;base64,{img}"/>']
    for r in placed:
        x,y=r["points"][-1]
        points=r["points"]
        ring=r["marker"]["style"]=="ring"
        radius=max(.115*f,min(.181*f,1.28*r["marker"]["radius"]))
        r["marker"]["radius"]=round(radius,3)
        require(radius<=x+dx<=ww-radius and radius<=y+dy<=hh-radius,"标记超出边界，请改用 columns")
        if ring:
            a,b=points[-2]
            t=min(.98,radius/max(.01,math.dist((x,y),(a,b))))
            points=points[:-1]+[(x+(a-x)*t,y+(b-y)*t)]
        body.extend([f'<g id="callout-{r["id"]}">',polyline(points,stroke,.056*f),
                     circle(x,y,radius,"none" if ring else stroke,stroke,.046*f if ring else 0),
                     words(*r["number_at"],r["number"],f,"middle",ink),"</g>"])
    body.append('<g id="legend">')
    for k in sorted(footer,key=lambda x:x["number"]):
        body.extend([f'<g id="legend-{k["number"]}">',words(k["x"],k["y"],k["text"],ff,fill=ink),"</g>"])
    body.extend(["</g>","</g>","</svg>"])
    info=dict(size_px=[W,H],model_origin=[dx,dy],svg_units=[ww,hh],font_size=round(f*scl,2),
              visible_parts=sum(int(c["visible"]) for c in objects.values()),
              hidden_parts=[s for s,c in objects.items() if not c["visible"]],
              objects=objects,labels=placed,crossings=[],detail=None,
              legend=dict(mode="source" if fixed else "columns",items=footer,font_size=round(ff*scl,2)),
              near_markers=[dict(leader=placed[i]["id"],near=placed[j]["id"],shortfall_px=round(gap*scl,2))
                            for i,j,gap in separation(placed,f)])
    return ("\n".join(body)+"\n").encode("utf8"),info
