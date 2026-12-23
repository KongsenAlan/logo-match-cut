"""Build an original six-second, silent match-cut example. No downloads or private assets."""
import argparse
import csv
import json
import random
import subprocess
import sys
import tempfile
from math import sqrt
from pathlib import Path

from PIL import Image, ImageColor, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
W, H, SS = 640, 360, 3
RIDGE = [(156, 208), (278, 76), (344, 149), (396, 100), (484, 208)]
ARCH = [(x, round(570 - sqrt(365**2 - (x-320)**2), 2)) for x in range(160,481,4)]
MINT, SUN = "#51dbbe", "#ffb35b"
INK = "#0b1f2a"


class Art:
    def __init__(self, bg):
        self.im = Image.new("RGBA", (W*SS,H*SS), bg)
        self.pen = ImageDraw.Draw(self.im)

    def gradient(self, y0, y1, top, bottom):
        a,b = map(ImageColor.getrgb,(top,bottom))
        for y in range(y0*SS,y1*SS):
            f = (y/SS-y0)/(y1-y0)
            self.pen.line((0,y,W*SS,y), tuple(round(u*(1-f)+v*f) for u,v in zip(a,b)))

    def path(self, points, color, width=0):
        xy = [(round(x*SS),round(y*SS)) for x,y in points]
        if width:
            self.pen.line(xy, fill=color, width=round(width*SS), joint="curve")
        else:
            self.pen.polygon(xy, fill=color)

    def disk(self, x,y,r,color):
        self.pen.ellipse(tuple(round(v*SS) for v in (x-r,y-r,x+r,y+r)),fill=color)

    def save(self, path):
        self.im.resize((W,H),Image.Resampling.LANCZOS).save(path)


def mark():
    art = Art((0,0,0,0))
    for points,c in ((RIDGE,MINT),(ARCH,SUN)):
        art.path(points,c,10)
        for x,y in [points[0],points[-1]]:
            art.disk(x,y,5,c)
    return art


def hills(art, points, color):
    art.path([*points,(W,H),(0,H)],color)


def mountain():
    art = Art(INK)
    art.gradient(0,250,"#553f64","#ffaf72")
    art.disk(442,103,41,"#ffd489")
    hills(art,[(0,138),(57,112),(130,152),(172,120),(218,146),(280,130),
               (358,168),(423,139),(464,156),(533,104),(604,149),(640,128)],"#bc7266")
    hills(art,[(0,184),(99,141),(146,182),(205,168),(278,76),(350,169),
               (396,100),(510,189),(540,156),(640,174)],"#62405a")
    hills(art,[(0,188),(88,156),*RIDGE,(586,156),(640,177)],"#26324c")
    for p in [[(156,208),(278,76),(252,143),(255,154),(186,225)],
              [(344,149),(396,100),(377,146),(392,153),(362,187)]]:
        art.path(p,"#db7861")
    art.path([(278,76),(267,148),(305,178),(293,141),(344,149)],"#453959")
    art.path([(396,100),(400,155),(461,188)],"#60415b")
    hills(art,[(0,176),(96,205),(143,237),(260,195),(361,223),(451,205),(590,162),(640,177)],"#172a3f")
    hills(art,[(0,243),(79,225),(169,257),(283,251),(404,275),(513,236),(640,235)],"#101f30")
    for x,y in [(80,84),(98,76),(113,90)]:
        art.path([(x-6,y-2),(x,y+1),(x+5,y-3)],INK,1)
    return art


def bridge():
    art = Art(INK)
    art.gradient(0,255,"#0c3048","#6bb8bc")
    art.gradient(255,H,"#28788c","#0b3447")
    rng = random.Random(48)
    for x in range(0,W,13):
        top = rng.randrange(164,228)
        art.path([(x,255),(x,top),(x+11,top),(x+11,255)],"#327384")
        for y in range(top+7,248,10):
            if rng.random()<.4:
                art.path([(x+2,y),(x+6,y)],"#ffd99b",1)
    for _ in range(150):
        x,y = rng.randrange(W),rng.randrange(259,H)
        art.path([(x,y),(x+rng.randrange(3,19),y)],rng.choice(["#60a4ae","#154355"]),.7)
    for x,y in [RIDGE[1],RIDGE[3]]:
        art.path([(x-7,272),(x-4,y-8),(x+4,y-8),(x+7,272)],"#102536")
        art.path([(x+1,y-8),(x+2,263)],"#e79256",2)
        art.path([(x-17,272),(x+17,272)],"#142737",7)
        for sign in (-1,1):
            for n in range(1,9):
                art.path([(x+sign*3,y+6*n),(x+sign*15*n,209)],"#bed5ca",1.1)
    art.path(RIDGE,"#142c3e",17)
    art.path([(0,209),(W,209)],INK,11)
    art.path([(0,204),(W,204)],"#f3ab61",2)
    for x,y in ARCH[::4]:
        art.path([(x,210),(x,y+3)],"#132c3e",3)
    art.path(ARCH,"#102638",18)
    for x in [160,480]:
        art.path([(x,210),(x,267)],INK,13)
    for x in range(20,W,38):
        art.path([(x,205),(x,193)],INK,1)
        art.disk(x,192,1.8,"#ffda90")
    return art


def main():
    arg = argparse.ArgumentParser(description="双峰与桥拱 · 生成 6 秒无声试片和可编辑工程")
    arg.add_argument("project",type=Path,help="一个尚不存在的工程目录")
    p = arg.parse_args().project.resolve()
    if p.exists():
        arg.error("请使用新的目录名，已有工程将保留")
    def run(script,*args):
        subprocess.run([sys.executable,str(script),*map(str,args)],check=True)
    with tempfile.TemporaryDirectory() as tmp:
        cutfile = Path(tmp)/"cuts.json"
        cutfile.write_text("[0, 2, 4.8, 6]",encoding="utf-8")
        original = Path(tmp)/"original.png"
        mark().save(original)
        run(ROOT/"scripts/film.py","init",p,"--logo",original,"--cuts",cutfile,"--fps",25,"--size","640x360")
    motion = {
        "source":"brand/master.png", "fit":1, "center":[.5,.5], "lock":[120,130],
        "layers":[{"frames":[0,0],"path":[RIDGE[0],(217,142)],"width":10},
                  {"frames":[0,77],"path":[(217,142),*RIDGE[1:]],"width":10},
                  {"frames":[74,115],"path":ARCH,"width":10}]
    }
    (p/"logo.json").write_text(json.dumps(motion,indent=2),encoding="utf-8")
    film = p/"scripts/film.py"
    run(film,"logo",p)
    with (p/"shots.csv").open(encoding="utf-8-sig",newline="") as f:
        rows = list(csv.DictReader(f))
    anchors = ["山脊与第一折重合","桥塔、斜索与拱圈分别对应折线和圆弧","原色标志停留"]
    for row,art,anchor in zip(rows,[mountain(),bridge(),Art(INK)],anchors):
        art.save(p/row["plate"])
        row.update(anchor=anchor,source="examples/demo.py",rights="MIT")
    with (p/"shots.csv").open("w",encoding="utf-8-sig",newline="") as f:
        writer = csv.DictWriter(f,fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)
    run(film,"board",p)
    run(film,"board",p,"--director")
    run(film,"render",p)
    out = p/"output"
    run(film,"compare",p,out/"logo.mp4",out/"film.mp4","--width",640)


if __name__ == "__main__":
    main()
