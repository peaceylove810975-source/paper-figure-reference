#!/usr/bin/env python3
"""Generate a wholly synthetic, generic diagram, two input images, and runnable v2 jobs."""
import argparse
import json
from pathlib import Path
from PIL import Image, ImageDraw

W,H=1500,840
PARTS=[
  ("进液口","Inlet","inlet",(533,106)), ("压力表","Gauge","gauge",(605,182)),
  ("阀门","Valve","valve",(500,264)), ("旁路","Bypass","bypass",(518,341)),
  ("泵体","Pump","pump",(531,454)), ("底座","Base","base",(530,601)),
  ("排气口","Vent","vent",(876,105)), ("液罐","Vessel","vessel",(977,213)),
  ("液面","Level","level",(950,314)), ("出口","Outlet","outlet",(1043,403)),
  ("支脚","Foot","foot",(937,560)),
]


def make(folder):
    folder=Path(folder)
    if folder.exists() and any(folder.iterdir()): raise ValueError("Use a new or empty fixture directory")
    folder.mkdir(parents=True,exist_ok=True)
    white="#fff"; steel="#355369"; fill="#dce9ed"; water="#78b6ba"
    im=Image.new("RGB",(W,H),white); d=ImageDraw.Draw(im)
    def line(points,c=steel,w=6): d.line(points,fill=c,width=w,joint="curve")
    line([(533,106),(641,106),(641,241),(777,241)]); line([(527,95),(527,117)],w=4)
    line([(605,202),(605,241),(641,241)])
    d.ellipse((586,162,625,202),fill=white,outline=steel,width=5);line([(606,183),(617,172)],w=3)
    line([(500,264),(500,454),(601,454),(601,514),(782,514),(782,432)])
    d.polygon([(489,248),(511,248),(489,280),(511,280)], fill=water,outline=steel)
    line([(500,341),(543,341),(543,406),(500,406)],w=4)
    d.ellipse((505,428,557,480),fill=fill,outline=steel,width=5);d.polygon([(523,442),(523,466),(543,454)],fill=steel)
    d.rounded_rectangle((754,162,981,461),31,fill=fill,outline=steel,width=7)
    d.rectangle((762,314,973,425),fill="#d1e9e7"); line([(762,314),(973,314)],water,w=4)
    line([(876,162),(876,104),(909,104)]);line([(905,96),(905,112)],w=3)
    line([(981,403),(1043,403)]);line([(1043,392),(1043,414)],w=4)
    for x in (794,937): line([(x,461),(x,591)],w=10)
    d.rounded_rectangle((490,591,1018,609),5,fill=steel)
    im.save(folder/"clean.png"); old=im.copy(); od=ImageDraw.Draw(old)
    for j in range(11):
        x=34+(j%6)*245; y=690+(j//6)*70
        od.rectangle((x,y,x+111,y+13),fill=("#999" if j%2 else "#777"))
    old.save(folder/"flat.png")
    labels=[{"id":i,"zh":zh,"en":en,"component":part,"anchor":list(xy),"side":"left" if i<=6 else "right"} for i,(zh,en,part,xy) in enumerate(PARTS,1)]
    j={"mode":"preserve","source":"flat.png","clean_source":"clean.png","restore":"clean","regions":[[0,660,1500,830]],
       "legend_rect":[20,665,1480,820],"labels":labels,"layout":"two_rows","language":"bilingual","style":{"font_size":20}}
    for mode,extras in (("legend",{}),("numbered",{"regions":[[0,40,1500,830]],"layout":"numbered","columns":4,"callout_rect":[95,65,1400,630]}),
                            ("direct",{"source":"clean.png","restore":"none","clean_source":None,"layout":"direct","regions":[[0,40,1500,640]],"callout_rect":[95,65,1400,630]})):
        pending={k:v for k,v in dict(j,**extras).items() if v is not None}
        (folder/(mode+".json")).write_text(json.dumps(pending,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__);p.add_argument("directory",type=Path);make(p.parse_args().directory)
