"""Generate the optional index proof from 60 real rendered thumbnails. Original renders only.
python tests/render_device_atlas.py --renders smoke-output --font CJK-FONT --out atlas.png
Pillow required only for this contact sheet; core catalog/SVG have no external dependencies.
"""
import argparse,sys
from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from device_catalog import GROUPS
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--renders',type=Path,required=True);p.add_argument('--font',required=True);p.add_argument('--out',type=Path,required=True);args=p.parse_args()
    def font(n):return ImageFont.truetype(args.font,n)
    # Test different Chinese characters against the missing-glyph box. Never claim CJK if tofu.
    f=font(24);tofu=bytes(f.getmask(chr(0x10ffff)))
    if any(bytes(f.getmask(c))==tofu for c in '科研反应釜'):raise ValueError('Supply a font containing Chinese glyphs')
    im=Image.new('RGB',(1440,1754),'#f5f7f8');d=ImageDraw.Draw(im)
    d.text((25,17),'科研设备图谱   /   60 种原创示意模型',font=font(28),fill='#183440')
    d.text((26,62),'Blender 4.5 LTS · 12 种重点设备显示局部剖面 · 模板不代替实验数据',font=font(18),fill='#52656b')
    for no,(cat,items) in enumerate(GROUPS):
        top=103+165*no;d.text((22,top),cat,font=font(16),fill='#214f61')
        for col,obj in enumerate(items.split()):
            key,nm=obj.split(':')
            with Image.open(args.renders/key/'scene.png') as src:pic=src.convert('RGBA')
            pic.thumbnail((198,119),Image.Resampling.LANCZOS)
            x=10+col*238;d.rounded_rectangle((x,top+24,x+229,top+157),radius=7,fill='white')
            im.paste(pic,(x+(229-pic.width)//2,top+24),pic)
            d.text((x+115,top+140),nm,anchor='mm',font=font(16),fill='#24383e')
    if args.out.exists():raise FileExistsError(args.out)
    im.save(args.out,optimize=True)
if __name__=='__main__':main()
