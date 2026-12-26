"""Generate a wholly original public figure + registered legend-replacement exercise.

This original illustration uses only paths, gradients and the bundled Noto font.
Run from an authoring environment with Pillow and resvg-py. Takes no private inputs.
"""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
import sys

from resvg_py import svg_to_bytes
from PIL import Image

ROOT = Path(__file__).resolve().parents[1] / "skills" / "paper-figure-reference"
sys.path.insert(0, str(ROOT/"scripts"))
from figure_edit import process

# Key, original English term, replacement Chinese term, leader endpoint, outer lane.
LABELS = [
    ("motor", "Drive", "驱动电机", (464,80), 64),
    ("inlet", "Feed", "进料口", (362,136), 142),
    ("flange", "Flange", "法兰", (327,224), 220),
    ("probe", "Probe", "测温探头", (399,344), 316),
    ("jacket", "Jacket", "换热夹套", (330,408), 408),
    ("impeller", "Impeller", "搅拌桨", (444,478), 505),
    ("vent", "Vent", "排气口", (637,119), 119),
    ("cover", "Lid", "釜盖", (592,183), 200),
    ("shaft", "Shaft", "转轴", (500,294), 282),
    ("liquid", "Liquid", "液相", (587,394), 385),
    ("drain", "Drain", "排液口", (500,581), 561),
]


def source():
    out = ['<svg xmlns="http://www.w3.org/2000/svg" width="2400" height="1920" viewBox="0 0 1000 800">',
           '<rect width="1000" height="800" fill="#fff"/>', '<defs>']
    def grad(name, colors):
        out.append(f'<linearGradient id="{name}">')
        for i,c in enumerate(colors):
            out.append(f'<stop offset="{i/(len(colors)-1)}" stop-color="#{c}"/>')
        out.append('</linearGradient>')
    grad("alloy", ["7b929d","cedee3","f5f8f8","c2d2da","94abb7","f4f9fa","8ca2ae"])
    grad("blue", ["204d62","41758b","467e8e","316176","173349"])
    grad("shell", ["7394a4","d0e4ed","e4f2f8","a1c3d3","7291a7"])
    grad("fluid", ["2e949e","60b4b7","a2d9d3","70c3bd","39989d"])
    grad("shaft", ["557282","e4ecee","b5cbcf","81979d","426173"])
    out.extend(['</defs>', '<g stroke="#405d6c" stroke-width="1.6" stroke-linejoin="round" stroke-linecap="round">'])
    def rect(x,y,w,h,r,col):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="url(#{col})"/>')
    def shape(path,col):
        out.append(f'<path d="{path}" fill="{col}"/>')

    # Glass-lined stirred vessel, a deliberately schematic front section.
    for x in (348,617):
        rect(x,499,35,94,3,"alloy")
        rect(x-14,589,63,10,2,"blue")
    rect(484,525,32,72,3,"alloy")
    rect(471,586,58,9,1.5,"alloy")
    for x in (478,515):
        rect(x,595,7,6,.8,"shaft")
    shape("M315 222 H685 V457 Q685 553 500 553 Q315 553 315 457 Z","url(#shell)")
    shape("M345 223 H655 V447 Q655 527 500 527 Q345 527 345 447 Z","#f7fbfc")
    shape("M355 225 H645 V445 Q645 516 500 516 Q355 516 355 445 Z","#eef6f6")
    shape("M355 365 Q427 356 501 365 T645 365 V445 Q645 516 500 516 Q355 516 355 445 Z","url(#fluid)")
    out.append('<path d="M356 365 Q427 356 501 365 T644 365" fill="none" stroke="#15838e" stroke-width="2"/>')
    for x in (321,661):
        for y in (264,307,350,393,436):
            rect(x,y,18,16,3,"blue")
    for x in (289,684):
        rect(x,266 if x==289 else 431,27,14,1,"alloy")
        rect(x-4 if x==289 else x+22,260 if x==289 else 425,8,26,1,"shaft")
    # Inlet and vent, flanged cover and bolts.
    for x,y in ((348,109),(623,93)):
        rect(x,y,28,92,1,"alloy")
        rect(x-8,y,44,10,1.6,"alloy")
    shape("M316 218 Q340 155 500 155 Q660 155 684 218 Z","url(#alloy)")
    rect(311,208,378,33,3,"alloy")
    rect(311,222,378,5,1,"blue")
    for x in (319,666):
        rect(x,199,11,52,1,"shaft")
        rect(x-3,198,17,10,1.5,"alloy")
        rect(x-3,240,17,10,1.5,"alloy")
    # Thermowell seated in the cover and extending into the vessel.
    rect(393,190,12,232,5,"shaft")
    rect(387,169,24,25,1.5,"alloy")
    rect(382,156,34,19,3,"blue")
    # Motor, coupling and a two-blade impeller.
    rect(491,112,18,378,3,"shaft")
    rect(471,129,58,30,3,"alloy")
    rect(457,149,86,13,2,"blue")
    rect(454,48,92,76,6,"blue")
    rect(458,36,84,16,6,"blue")
    for x in range(471,538,11):
        out.append(f'<path d="M{x} 55 V111" stroke="#9abbc6" stroke-width="2" opacity=".75"/>')
    rect(447,115,106,12,2,"blue")
    shape("M493 468 L411 450 L411 479 L493 492 Z","url(#alloy)")
    shape("M507 468 L589 450 L589 479 L507 492 Z","url(#alloy)")
    rect(482,460,36,36,4,"shaft")
    out.append("</g>")
    for i, (_,_,_,(x,y),level) in enumerate(LABELS,1):
        left=i<=6
        cx = 166 if left else 834
        start = cx + (18 if left else -18)
        mid = 252 if left else 748
        for color,weight in (("#fff",5),("#284f62",1.65)):
            out.append(f'<path d="M{start} {level} H{mid} L{x} {y}" fill="none" stroke="{color}" stroke-width="{weight}" stroke-linejoin="round"/>')
        out.append(f'<circle cx="{x}" cy="{y}" r="4.3" fill="#174b5e" stroke="white" stroke-width="1.5"/>')
        out.append(f'<circle cx="{cx}" cy="{level}" r="16.7" fill="#17475a"/>')
        out.append(f'<text x="{cx}" y="{level+6.1}" text-anchor="middle" fill="#fff" font-size="17">{i}</text>')
    out.append('<path d="M46 628 H954" fill="none" stroke="#cedde2" stroke-width="1.5"/>')
    for j, row in enumerate((LABELS[:6], LABELS[6:])):
        words = "　".join(f"{i}. {item[1]}" for i,item in enumerate(row,1+6*j))
        out.append(f'<text x="500" y="{694+63*j}" font-size="20" fill="#344046" text-anchor="middle">{escape(words)}</text>')
    out.append("</svg>")
    font = str(ROOT/"assets/fonts/NotoSansCJKsc-Regular.otf")
    return bytes(svg_to_bytes(svg_string="".join(out), font_files=[font], skip_system_fonts=True,
                              font_family="Noto Sans CJK SC", sans_serif_family="Noto Sans CJK SC"))


def generate(folder):
    folder.mkdir(exist_ok=True,parents=True)
    (folder/"annotate-source.png").write_bytes(source())
    job = {"source":"annotate-source.png","mode":"preserve","restore":"legend_panel",
           "regions":[[75,1536,2325,1900]],"apparatus_bbox":[320,60,2080,1470],
           "legend_panel":{"confirmed_text_only":True,"old_row_count":2,"color":"#ffffff",
                           "reference":"Original public illustration. Only two rows of English names appear below the pale rule."},
           "legend_rect":[95,1550,2305,1885],"layout":"two_rows","language":"zh",
           "style":{"font_size":55,"minimum_font_size":48,"color":"#173b49"},
           "labels":[{"id":i,"component":key,"zh":zh,"en":en,"anchor":[round(x*2.4),round(y*2.4)]}
                     for i,(key,en,zh,(x,y),_) in enumerate(LABELS,1)]}
    path = folder/"annotate-job.json"
    path.write_text(json.dumps(job,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    with TemporaryDirectory() as tmp:
        dest = Path(tmp)/"annotated"
        process(path,dest)
        metrics = json.loads((dest/"edit-check.json").read_text(encoding="utf-8"))
        if metrics["outside_changed_pixels"] or metrics["texts"] != 11:
            raise ValueError("annotation regression")
        return (dest/"figure.png").read_bytes()


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir",type=Path,required=True,help="New authoring folder to review before publishing")
    dest=parser.parse_args().outdir
    if dest.exists():
        parser.error("Choose a new directory")
    png=generate(dest)
    (dest/"annotate.png").write_bytes(png)
    # Build the public comparison from the two actual outputs, with matching scale.
    comparison = Image.new("RGB", (2400, 960), "white")
    for i, name in enumerate(("annotate-source.png", "annotate.png")):
        with Image.open(dest/name) as im:
            if im.size != (2400, 1920):
                raise ValueError("unexpected example canvas")
            comparison.paste(im.resize((1200,960), Image.Resampling.LANCZOS), (i*1200,0))
    comparison.save(dest/"compare.png")
