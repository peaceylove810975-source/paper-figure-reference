"""Object-ID-guided callouts. All leaders and words remain SVG objects."""
import base64
import html
import math
from pathlib import Path
import re

from studio_geometry import sha, turn

INK = "#172f3f"
BLUE = "#315568"
ACCENT = "#116878"
FONT = "Noto Sans CJK SC"
CJK = Path(__file__).resolve().parents[1]/"assets"/"fonts"/"NotoSansCJKsc-Regular.otf"


def q(value):
    return f"{value:.2f}"


def esc(s):
    return html.escape(str(s),quote=True)


def measure_text(font,s):
    return font.getlength(s)/font.size


def wrap(font,s):
    if measure_text(font,s)<=9.8:
        return [s]
    breaks = [k for k in range(1,len(s)) if s[k-1].isspace() or
              (ord(s[k])>=0x3000 and s[k] not in "）】。；，、：") or s[k-1] in "/-–"]
    best = min(breaks or [len(s)],key=lambda k:abs(measure_text(font,s[:k])-measure_text(font,s[k:])))
    rows = [t.strip() for t in (s[:best],s[best:]) if t.strip()]
    if max(measure_text(font,t) for t in rows)>13:
        raise ValueError(f"请缩短图中文字，把解释移到图注中。当前 {s}")
    return rows


def nearest(region,x,y):
    """Find an actual pixel, including in an annular or disconnected mask."""
    w,h = region.size
    x,y = round(x-.5),round(y-.5)
    x0,x1 = max(0,min(w-1,x)),max(0,min(w-1,x))
    y0 = max(0,min(h-1,y))
    if region.getpixel((x0,y0)):
        return x0+.5,y0+.5
    # Distance to the nearest occupied span, bounded by the best row so far.
    best,point = float('inf'),None
    for row in sorted(range(h),key=lambda j:abs(j-y)):
        if (row-y)**2>best:
            break
        if region.getpixel((x0,row)):
            xs = [x0]
        else:
            before = region.crop((0,row,x0,row+1)).getbbox()
            after = region.crop((x1+1,row,w,row+1)).getbbox()
            xs = ([before[2]-1] if before else [])+([after[0]+x1+1] if after else [])
        for col in xs:
            d = (col-x)**2+(row-y)**2
            if d<best:
                best,point = d,(col+.5,row+.5)
    if not point:
        raise ValueError("没有可见像素")
    return point


def pixel_for_pin(cal,view,pin):
    x = pin[0]-cal["axis_x"]
    y = pin[1]-cal["origin_y"]
    return (view["width"]/2+view["scale"]*(x-view["center"][0]),
            view["height"]/2+view["scale"]*(y-view["center"][1]))


def closest(mask,part_id,bounds,goal,mode):
    from PIL import ImageFilter
    x0,y0,x1,y1 = bounds
    region = mask.crop(bounds).point([255 if i==part_id else 0 for i in range(256)])
    # Put callouts just inside the object. Retain the original mask for a
    # subpixel-thin part or for a pin standing on its corresponding rim.
    size = 3 if mode else 5
    inset = region.filter(ImageFilter.MinFilter(size))
    b = inset.getbbox()
    if b and b[2]-b[0]>2:
        g = nearest(inset,goal[0]-x0,goal[1]-y0)
        if math.dist((g[0]+x0,g[1]+y0),goal)<.05*max(mask.size):
            return g[0]+x0,g[1]+y0
    x,y = nearest(region,goal[0]-x0,goal[1]-y0)
    return x+x0,y+y0


def endpoint_marker(mask,pid,box,xy,view,spec):
    """Scale markers to local cross section, not the span of a cutaway.

    Keep very thin targets visible through a hollow ring. A tiny advance
    along a tube protects its open end. It must stay on the same visible
    component, and is accounted for in the reported reprojection error.
    """
    x,y = xy
    w,h = mask.size
    f = max(w,h)*(.032 if w<1.4*h else .0265)
    x0,y0,x1,y1 = box
    px = mask.load()
    # A rim in an orthographic view may occupy an ellipse on the cap.
    if spec.get("kind")=="tube":
        side = min(x1-x0,y1-y0)
        if side<.84*f and max(x1-x0,y1-y0)>1.6*side:
            vertical = y1-y0 > x1-x0
            lo,hi,n = (y0,y1,y) if vertical else (x0,x1,x)
            delta = min(.40*side,.22*f)-min(n-lo,hi-n)
            step = 1 if n-lo < hi-n else -1
            for _ in range(max(0,round(min(delta,.117*f)))):
                a,b = (x,y+step) if vertical else (x+step,y)
                if not (0<=a<w and 0<=b<h and px[int(a),int(b)]==pid):
                    break
                x,y = a,b
    def extent(dx,dy):
        for k in range(1,math.ceil(.9*f)+2):
            a,b = int(x)+k*dx,int(y)+k*dy
            if not (0<=a<w and 0<=b<h and px[a,b]==pid):
                return k-1
        return k
    width = 1+min(extent(-1,0)+extent(1,0),extent(0,-1)+extent(0,1))
    thin = width < .32*f
    radius = (.123*f if thin else max(.091*f,min(.142*f,.214*width)))
    return x,y,dict(style="ring" if thin else "dot",radius=round(radius,3),
                    local_span_px=width,shift_px=round(math.dist(xy,(x,y)),3))


def collect(scene,mask,view,font):
    pcount = mask.histogram()
    labels,coverage = [],{}
    w,h = mask.size
    for pid,mesh in enumerate(scene.meshes,1):
        spec = mesh.spec
        name = spec["id"]
        label = spec.get("label")
        entry = coverage[name] = dict(part_id=pid,pixels=pcount[pid],visible=bool(pcount[pid]))
        needed = label or scene.job.get("detail",{}).get("part")==name
        if not needed:
            continue
        if pcount[pid]<4:
            raise ValueError(f"{name} 在当前视角没有足够可见像素，调整开角、遮挡或视角后再标注")
        bounds = mask.point([255 if i==pid else 0 for i in range(256)]).getbbox()
        entry["bounds"] = bounds
        if not label:
            continue
        x0,y0,x1,y1 = bounds
        side = label.get("side","auto")
        if side=="auto":
            side = "left" if x0+x1<w else "right"
        if "pin" in label:
            target = pixel_for_pin(scene.calibration,view,label["pin"])
        else:
            u,v = label.get("anchor",[.23 if side=="left" else .77,.48])
            target = x0+(x1-x0)*u,y0+(y1-y0)*v
        x,y = closest(mask,pid,bounds,target,"pin" in label)
        marker = None
        if view.get("studio_version"):
            x,y,marker = endpoint_marker(mask,pid,bounds,(x,y),view,spec)
        if mask.getpixel((int(x),int(y)))!=pid:
            raise ValueError(f"{name} 引线端点不在零件上")
        if "pin" in label:
            dist = math.dist((x,y),target)/view["scale"]
            entry.update(reference_pin=label["pin"],pin_error_px=round(dist,3))
            if dist>.047*max(scene.calibration["size_px"]):
                raise ValueError(f"{name} 锚点距离原图标记 {dist:.1f} px，需核对坐标、深度和遮挡")
        if marker:
            entry["marker"] = marker
        text = label["text"].strip()
        lines = wrap(font,text)
        labels.append(dict(part_id=pid,id=name,x=x,y=y,side=side,text=text,lines=lines,
                           number=label.get("number"),length=max(measure_text(font,t) for t in lines)))
        if marker:
            labels[-1]["marker"] = marker
    return labels,coverage


def pack(rows,top,bottom):
    """Least-squares label spacing with ordered, nonoverlapping text boxes."""
    heights = [r["height"] for r in rows]
    spare = bottom-top-sum(heights)
    if spare<-.001:
        return None
    used,pools,centers = 0.,[],[]
    for i,(row,h) in enumerate(zip(rows,heights)):
        center = top+used+.5*h
        centers.append(center)
        pools.append((row["goal"]-center,1))
        while len(pools)>1 and pools[-2][0]/pools[-2][1]>pools[-1][0]/pools[-1][1]:
            b,v = pools.pop()
            a,u = pools.pop()
            pools.append((a+b,u+v))
        used += h
    shifts = [min(max(b/m,0),spare) for b,m in pools for _ in range(m)]
    return [x+y for x,y in zip(centers,shifts)]


def intersect(a,b,c,d):
    if (max(a[0],b[0])+1e-5<min(c[0],d[0]) or max(c[0],d[0])+1e-5<min(a[0],b[0]) or
        max(a[1],b[1])+1e-5<min(c[1],d[1]) or max(c[1],d[1])+1e-5<min(a[1],b[1])):
        return False
    return turn(a,b,c)*turn(a,b,d)<=0 and turn(c,d,a)*turn(c,d,b)<=0


def conflicts(lines):
    found = []
    for i,r in enumerate(lines):
        for s in lines[:i]:
            if any(intersect(a,b,c,d) for a,b in zip(r["points"],r["points"][1:])
                   for c,d in zip(s["points"],s["points"][1:])):
                found.append((r["id"],s["id"]))
    return found

def ordered_rows(group,f):
    """Break near-ties by the numbering trend along the same margin."""
    group = sorted(group,key=lambda r:r["y"])
    numbered = [r for r in group if r["number"]]
    if len(numbered)>1:
        trend = sum(1 if a["number"]<b["number"] else -1
                    for j,a in enumerate(numbered) for b in numbered[j+1:] if b["y"]-a["y"]>.25*f)
        if trend:
            for j in range(len(group)-1):
                a,b = group[j:j+2]
                if (a["number"] and b["number"] and abs(b["y"]-a["y"])<.14*f
                        and (a["number"]-b["number"])*trend>0 and abs(a["x"]-b["x"])>1.6*f):
                    group[j],group[j+1] = b,a
    return group


def steer(row,line,objects,edge,f):
    # A short leader close to the end of a neighbouring thin tube can look
    # like an extra connection. Try a clear path past the nearer end.
    goal = row["goal"]
    sign = 1 if edge else -1
    x0 = edge+sign*f*.2
    for other in line:
        if row is other:
            continue
        a,t,b,u = objects[other["id"]]["bounds"]
        if b-a>.85*f or u-t<2*f:
            continue
        fraction = ((a+b)*.5-x0)/(row["x"]-x0)
        if not .1<fraction<.91:
            continue
        y = goal+(row["y"]-goal)*fraction
        near = min((t,u),key=lambda z:abs(y-z))
        if abs(y-near)>.84*f or abs(row["y"]-near)>1.3*f:
            continue
        safe = near+(.57*f if near==u else -.57*f)
        suggestion = row["y"]+(safe-row["y"])/(1-fraction)
        if abs(suggestion-row["y"])<4.25*f:
            goal = suggestion
    return goal


def separation(lines,f):
    """Distance of each leader to *other* endpoints, in unscaled SVG units."""
    near=[]
    for i,r in enumerate(lines):
        for j,s in enumerate(lines):
            if i==j:
                continue
            x,y=s["points"][-1]
            radius=s["marker"]["radius"]
            required=radius+.242*f
            gap=math.inf
            for (a,b),(c,d) in zip(r["points"],r["points"][1:]):
                u,v=c-a,d-b
                t=max(0.,min(1.,((x-a)*u+(y-b)*v)/max(1.e-12,u*u+v*v)))
                gap=min(gap,math.hypot(a+t*u-x,b+t*v-y))
            if gap<required:
                near.append((i,j,required-gap))
    return near


def clear_markers(lines,detail,ypad,h,f):
    """Move rails, keeping every measured endpoint and inset fixed."""
    initial=list(lines)
    def cost(rows):
        near=separation(rows,f)
        return (len(conflicts(rows)),len(near),sum(gap**2 for _,_,gap in near),
                sum((r["label_y"]-q["label_y"])**2 for r,q in zip(rows,initial)))
    for _ in range(min(6,len(lines))):
        near=separation(lines,f)
        if not near:
            break
        trials=[(cost(lines),lines)]
        for i in sorted({p[0] for p in near}):
            row=lines[i]
            yc=row["label_y"]
            lo,hi=-ypad,h+ypad
            obstacles=[(s["label_y"],s["height"]) for j,s in enumerate(lines)
                       if i!=j and row["side"]==s["side"]]
            if detail and row["side"]==detail["side"]:
                obstacles.append((detail["mid"],detail["height"]))
            for y,height in obstacles:
                if y<yc:
                    lo=max(lo,y+.5*height)
                else:
                    hi=min(hi,y-.5*height)
            lo+=row["height"]*.5
            hi-=row["height"]*.5
            for k in (.38,-.38,.65,-.65,1.,-1.,1.5,-1.5,2.25,-2.25):
                y=max(lo,min(hi,yc+k*f))
                if abs(y-yc)<.03*f:
                    continue
                points=[(px,y) for px,_ in row["points"][:2]]+row["points"][2:]
                candidate=lines[:i]+[dict(row,label_y=y,points=points)]+lines[i+1:]
                trials.append((cost(candidate),candidate))
        best=min(trials,key=lambda v:v[0])[1]
        if best is lines:
            break
        lines=best
    return lines


def arrange(rows,detail,w,h,f,objects):
    # Coordinates relative to the model. Preserve the vertical order at every
    # rail. Try a second elbow before rejecting an unavoidable intersection.
    sides = ("left","right")
    ordered = {s:ordered_rows([r for r in rows if r["side"]==s],f) for s in sides}
    for r in rows:
        r["height"] = f*(1.78+1.17*(len(r["lines"])-1))
    for s in sides:
        for i,r in enumerate(ordered[s]):
            r["goal"] = .80*r["y"]+.20*h*(i+.5)/len(ordered[s])
            ideal = steer(r,ordered[s],objects,w if s=="right" else 0.,f)
            r["avoids_tip"] = abs(ideal-r["goal"])>.50*f
            r["goal"] = ideal
    total = max([h]+[sum(r["height"] for r in ordered[s])+
                        (detail["height"] if detail and s==detail["side"] else 0) for s in sides])
    ypad = (total-h)*.5
    chosen,spaces = [],{}
    for s in sides:
        line = ordered[s]
        sign = -1 if s=="left" else 1
        edge = 0. if sign<0 else w
        has = detail and detail["side"]==s
        extra = max([0]+[r["length"]+(1.62 if r["number"] else 0.) for r in line])
        spaces[s] = max((extra+1.85)*f if line else 0.,detail["width"]+.75*f if has else 0.)
        choices = []
        for k in range(len(line)+1 if has else 1):
            trial = line[:k]+([detail] if has else [])+line[k:]
            centers = pack(trial,-ypad,h+ypad)
            if centers is None:
                continue
            for mode in range(4):
                cost = 0.
                candidates = []
                for row,y in zip(trial,centers):
                    cost += (y-row["goal"])**2*(.42 if row is detail else 1.)
                    if row is detail:
                        continue
                    x0 = edge+sign*f*1.48
                    elbow = edge+sign*f*(.2+.28*mode)
                    start = (x0,y)
                    end = row["x"],row["y"]
                    points = [start,(elbow,y),end]
                    if mode>=2:
                        points = [start,(edge+sign*f*1.15,y),(edge+sign*.1*f,row["y"]),end]
                    candidates.append(dict(row,points=points,label_y=y))
                cross = conflicts(candidates)
                choices.append(((len(cross),cost+mode*f*f),candidates,centers[k] if has else None))
        if not choices:
            raise ValueError("排版空间不足，建议减少单图标注")
        _,placed,mid = min(choices,key=lambda t:t[0])
        chosen.extend(placed)
        if has:
            detail["mid"] = mid
    if chosen and "marker" in chosen[0]:
        chosen=clear_markers(chosen,detail,ypad,h,f)
    if conflicts(chosen):
        raise ValueError(f"引线交叉 {conflicts(chosen)}，请更换 side 或 anchor，优先保留正确落点")
    return chosen,spaces,ypad


def words(x,y,s,f,align="start",fill=INK):
    # Coordinates are the optical centre of a one-line CJK/Latin label.
    return (f'<text x="{q(x)}" y="{q(y+.354*f)}" font-size="{q(f)}" font-family="{FONT}" '
            f'text-anchor="{align}" fill="{fill}">{esc(s)}</text>')


def polyline(points,color,width):
    d = " ".join(q(x)+","+q(y) for x,y in points)
    return f'<polyline points="{d}" fill="none" stroke="{color}" stroke-linecap="round" stroke-linejoin="round" stroke-width="{q(width)}"/>'


def circle(x,y,r,fill,edge,stroke):
    return (f'<circle cx="{q(x)}" cy="{q(y)}" r="{q(r)}" fill="{fill}" '
            f'stroke="{edge}" stroke-width="{q(stroke)}"/>')


def draw_callout(row,f):
    sign = -1 if row["side"]=="left" else 1
    points = row["points"]
    x,y = points[0]
    nx,ny = points[-1]
    marker = row.get("marker")
    out = [f'<g id="callout-{row["id"]}">']
    if marker:
        r = marker["radius"]
        hollow = marker["style"]=="ring"
        edge_width = min(.048*f,.43*r)
        if hollow:
            # The audited point is the center. Do not draw through the hole.
            ex,ey = points[-2]
            length = math.dist((ex,ey),(nx,ny))
            t = min(.98,r/max(length,1.e-7))
            points = points[:-1]+[(nx+(ex-nx)*t,ny+(ey-ny)*t)]
        out.extend([polyline(points,"#ffffff",.108*f),polyline(points,BLUE,.052*f)])
        if hollow:
            out.extend([circle(nx,ny,r,"none","#ffffff",.080*f),
                        circle(nx,ny,r,"none",BLUE,edge_width)])
        else:
            out.append(circle(nx,ny,r,BLUE,"#ffffff",edge_width))
    else:
        out.extend([polyline(points,"#ffffff",.124*f),
                    polyline(points,BLUE,.058*f),circle(nx,ny,.146*f,BLUE,"#ffffff",.058*f)])
    if row["number"]:
        x += sign*.82*f
        out.extend([circle(x,y,.595*f,ACCENT,"#ffffff",.045*f),
                    words(x,y,row["number"],f*(.56 if row["number"]>=100 else .71),"middle","#ffffff")])
        x += sign*.61*f
    x += .31*f*sign
    for i,text in enumerate(row["lines"]):
        yy = y+(i-.5*(len(row["lines"])-1))*f*1.17
        out.append(words(x,yy,text,f,"end" if sign<0 else "start"))
    out.append("</g>")
    return out


def inset(scene,mask,info,f,font):
    if "detail" not in scene.job:
        return None
    spec = scene.job["detail"]
    item = info[spec["part"]]
    x0,y0,x1,y1 = item["bounds"]
    gy = {"bottom":y1,"top":y0,"center":(y0+y1)*.5}[spec.get("at","bottom")]
    x,y = closest(mask,item["part_id"],item["bounds"],((x0+x1)*.5,gy),True)
    size = min(min(mask.size),max(mask.size)*spec.get("width",.2))
    left = max(0,min(x-.5*size,mask.width-size))
    top = max(0,min(y-.5*size,mask.height-size))
    crop = (left,top,size,size)
    width = f*max(8.35,measure_text(font,spec["title"])*.84+1.2)
    if width>12*f or width>.65*mask.height:
        raise ValueError("局部图标题过长或画面过矮，建议缩短标题或另做细节图")
    return dict(width=width,height=width+2.55*f,goal=y,crop=crop,part=spec["part"],
                title=spec["title"],side=spec.get("side","right"))


def draw_inset(detail,w,spaces,f):
    x0,y0,dx,dy = detail["crop"]
    side = detail["side"]
    size = detail["width"]
    left = -spaces[side]/2-size/2 if side=="left" else w+spaces[side]/2-size/2
    y = detail["mid"]-.5*size+.5*f
    items = ['<g id="detail">']
    for x,y1,a,b in ((x0,y0,1,1),(x0+dx,y0,-1,1),(x0,y0+dy,1,-1),(x0+dx,y0+dy,-1,-1)):
        pts = [(x+a*.16*dx,y1),(x,y1),(x,y1+b*.16*dy)]
        items += [polyline(pts,"white",.135*f),polyline(pts,ACCENT,.069*f)]
    items.append(f'<svg x="{q(left)}" y="{q(y)}" width="{q(size)}" height="{q(size)}" overflow="hidden" '
                 f'viewBox="{q(x0)} {q(y0)} {q(dx)} {q(dy)}"><use xlink:href="#model"/></svg>')
    items.append(f'<rect x="{q(left)}" y="{q(y)}" width="{q(size)}" height="{q(size)}" fill="none" stroke="#55858d" stroke-width="{q(.047*f)}"/>')
    items += [words(left+size*.5,y-.8*f,detail["title"],.84*f,"middle",ACCENT),"</g>"]
    return items

def compose(scene,mask,view,image_bytes):
    from PIL import ImageFont
    if mask.size!=(view["width"],view["height"]) or mask.mode!="L":
        raise ValueError("可见性掩膜与画布不匹配")
    font = ImageFont.truetype(str(CJK),size=128)
    rows,objects = collect(scene,mask,view,font)
    if "legend" in scene.job:
        from studio_numbered import compose_numbered
        return compose_numbered(scene,rows,objects,view,font,image_bytes,mask)
    w,h = mask.size
    f = max(w,h)*(.032 if w<1.4*h else .0265)
    detail = inset(scene,mask,objects,f,font)
    placed,spaces,ypad = arrange(rows,detail,w,h,f,objects)
    if detail:
        minimum = max(6.25,measure_text(font,detail["title"])*.84+.76)*f
        while detail["width"]>minimum and any(
                r["side"]==detail["side"] and r["avoids_tip"] and abs(r["label_y"]-r["goal"])>.7*f
                for r in placed):
            detail["width"] = max(minimum,detail["width"]-.52*f)
            detail["height"] = detail["width"]+2.12*f
            placed,spaces,ypad = arrange(rows,detail,w,h,f,objects)
    margin = f*.9
    dx,dy = margin+spaces["left"],margin+ypad
    ww,hh = w+sum(spaces.values())+2*margin,h+2*dy
    scl = min(1.,(1450 if view["draft"] else 3600)/max(ww,hh))
    W,H = round(ww*scl),round(hh*scl)
    img = base64.b64encode(image_bytes).decode("ascii")
    body = ['<?xml version="1.0" encoding="UTF-8"?>',
            f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
            f'width="{W}" height="{H}" viewBox="0 0 {q(ww)} {q(hh)}">',
            f'<defs><image id="model" x="0" y="0" width="{w}" height="{h}" '
            f'xlink:href="data:image/png;base64,{img}"/></defs>',
            '<rect width="100%" height="100%" fill="white"/>',
            f'<g transform="translate({q(dx)} {q(dy)})">',
            '<use xlink:href="#model"/>']
    if detail:
        body += draw_inset(detail,w,spaces,f)
    for row in placed:
        body += draw_callout(row,f)
    body += ["</g>","</svg>"]
    layout = dict(size_px=[W,H],model_origin=[dx,dy],svg_units=[ww,hh],font_size=round(f*scl,2),
                  visible_parts=sum(int(c["visible"]) for c in objects.values()),
                  hidden_parts=[s for s,c in objects.items() if not c["visible"]],
                  objects=objects,labels=placed,crossings=conflicts(placed),detail=detail)
    if view.get("studio_version"):
        layout["near_markers"]=[dict(leader=placed[i]["id"],near=placed[j]["id"],
                                     shortfall_px=round(gap*scl,2)) for i,j,gap in separation(placed,f)]
    return ("\n".join(body)+"\n").encode("utf8"),layout
