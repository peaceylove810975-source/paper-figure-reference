"""Compare printed index shapes in the same image. Never treat detector order as a label.

Only propose pairs supported in *both* directions. Number hints use the bundled
font as a separate, optional cross-check, not a transcription of the legend.
"""
from functools import lru_cache
from pathlib import Path


def crop_ink(patch):
    from PIL import Image
    if patch.mode=="RGBA":
        white=Image.new("RGB",patch.size,"white")
        white.paste(patch,mask=patch.getchannel("A"))
        patch=white
    # This estimator is deliberately limited to dark text on a light field.
    mono=patch.convert("L")
    dark,light=mono.getextrema()
    if light<180 or light-dark<75:
        return None
    table=[round(255*min(1,max(0,(light-i)/(light-dark)))) for i in range(256)]
    return mono.point(table)


def glyphs(ink,*,prefix=False):
    """Return cropped digit-sized glyphs. Stop before punctuation and legend words."""
    if ink is None or min(ink.size)<5 or ink.width*ink.height>1_000_000:
        return []
    solid=ink.point([0]*102+[255]*154)
    bounds=solid.getbbox()
    if not bounds or bounds[3]-bounds[1]<7:
        return []
    height=bounds[3]-bounds[1]
    xs=solid.getprojection()[0]
    glyph=[]
    last=None
    for x in range(ink.width):
        if not xs[x] or (x and xs[x-1]):
            continue
        if last is not None and x-last>height*.30:
            if not prefix:
                return []
            break
        end=x+1
        while end<len(xs) and xs[end]:
            end+=1
        left,top,right,bottom=solid.crop((x,0,end,ink.height)).getbbox()
        h=bottom-top
        if h<height*.60 or not .065<=(right-left)/h<=.91:
            if not prefix:
                return []
            break
        glyph.append(ink.crop((x+left,top,x+right,bottom)))
        if len(glyph)>3:
            return []
        last=end
    return glyph


def normalize(img):
    from PIL import Image, ImageFilter
    return (img.width/img.height, img.resize((20,32),Image.Resampling.BILINEAR)
            .filter(ImageFilter.GaussianBlur(.68)))


def distance(a,b):
    from PIL import ImageChops,ImageStat
    diff=ImageChops.difference(a[1],b[1])
    return ImageStat.Stat(diff).mean[0]/255+.12*abs(a[0]-b[0])


@lru_cache(maxsize=1)
def references():
    from PIL import Image, ImageFont, ImageDraw
    font=ImageFont.truetype(str(Path(__file__).resolve().parents[1]/"assets"/"fonts"/
                               "NotoSansCJKsc-Regular.otf"),size=58)
    patterns=[]
    for n in range(10):
        im=Image.new("L",(96,114))
        ImageDraw.Draw(im).text((8,2),str(n),font=font,fill=255)
        patterns.append(normalize(im.crop(im.getbbox())))
    return patterns


def digits(group):
    code=""
    for pattern in group:
        # Sans-serif "1" often lacks the baseline on the CJK font's glyph.
        # Require a raised flag, a narrow vertical stem and no lower hook.
        aspect,image=pattern
        shape=image.point([0]*115+[255]*141)
        head=shape.crop((0,0,20,10)).getbbox()
        stem=shape.crop((0,10,20,30)).getbbox()
        if (.18<=aspect<=.50 and head and stem and head[0]<=2 and stem[0]>=5 and
                stem[2]>=17 and stem[3]-stem[1]==20 and
                all(any(shape.getpixel((x,y)) for x in range(10,20)) for y in range(10,30))):
            code+="1"
            continue
        score=sorted((distance(pattern,ref),str(i)) for i,ref in enumerate(references()))
        if score[0][0]>.218 or score[1][0]-score[0][0]<.026:
            return None
        code+=score[0][1]
    return int(code) if code and not code.startswith("0") else None


def match_indices(image,report):
    """A missed/duplicate/uncertain match must not silently assign a number."""
    def token(box,prefix):
        if not box:
            return []
        x,y,r,b=box
        if not (0<=x<r<=image.width and 0<=y<b<=image.height and (r-x)*(b-y)<=1_000_000):
            return []
        return [normalize(g) for g in glyphs(crop_ink(image.crop(tuple(box))),prefix=prefix)]
    heads={d["id"]:token(d.get("label_bbox"),False) for d in report.get("leaders",[])[:72]
           if d.get("pin_id") and d.get("confidence") in ("medium","high")}
    blocks={d["id"]:token(d.get("bbox"),True) for d in report.get("legend_blocks",[])[:96]}
    ranks=[]
    for i,head in heads.items():
        for j,body in blocks.items():
            if head and len(head)==len(body):
                score=max(distance(a,b) for a,b in zip(head,body))
                ranks.append((score,i,j))
    ranks.sort()
    matches=[]
    for score,i,j in ranks:
        if score>.185:
            break
        # Require unique nearest neighbours for both label and legend.
        alt=min((s for s,k,l in ranks if (i==k) != (j==l)),default=1.)
        if alt-score<.040:
            continue
        try:
            a,b=digits(heads[i]),digits(blocks[j])
        except OSError:
            a=b=None
        if score>.155 and (a is None or b!=a):
            continue
        matches.append(dict(leader_id=i,block_id=j,number_hint=a if a==b else None,
                            shape_difference=round(score,5),next_margin=round(alt-score,5),
                            review="required"))
    return sorted(matches,key=lambda r:r["leader_id"])


def suggest(source,report):
    if not report.get("leaders") or not report.get("legend_blocks"):
        return []
    from PIL import Image
    import hashlib
    from io import BytesIO
    raw=source.read_bytes()
    if hashlib.sha256(raw).hexdigest()!=report["source_sha256"]:
        raise ValueError("测量期间原图已发生变化")
    with Image.open(BytesIO(raw)) as image:
        if list(image.size)!=report["size_px"]:
            raise ValueError("测量图与字形核对图尺寸不同")
        return match_indices(image,report)
