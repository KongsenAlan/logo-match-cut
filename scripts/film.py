"""Build an editable logo-led film, or inspect just one shot without changing project inputs."""
import argparse
import subprocess as sp
from pathlib import Path

from movie import Project, encode, fresh, init
from review import board, check, compare
from timing import save, scan


def cli():
    parser = argparse.ArgumentParser(description="独立 Logo 动画、试叠、按镜号剪辑与复核")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan",help="测量参考片时间戳，提取候选硬切")
    s.add_argument("video",type=Path)
    s.add_argument("output",type=Path)
    s.add_argument("--threshold",type=float,default=15)
    choose = sub.add_parser("select",help="在工程外按镜号生成纯素材候选页")
    choose.add_argument("table",type=Path)
    choose.add_argument("output",type=Path)
    new = sub.add_parser("init",help="新建独立项目，默认采用《行远》节奏")
    new.add_argument("project",type=Path)
    new.add_argument("--logo",required=True,type=Path)
    group = new.add_mutually_exclusive_group()
    for k in ("reference","timeline","cuts"):
        group.add_argument("--"+k,type=Path)
    group.add_argument("--preset",choices=["xingyuan"])
    new.add_argument("--threshold",type=float,default=15)
    new.add_argument("--music",type=Path)
    new.add_argument("--offset",type=float,default=0)
    new.add_argument("--spacing",type=float,default=2.)
    new.add_argument("--size",help="宽x高")
    new.add_argument("--fps",help="如 25 或 30000/1001，适用于按音乐或秒数生成的时间轴")
    for cmd, desc in [("logo","独立动画"), ("board","底片、标志、试叠三态选镜"),
                      ("preview","指定镜号预览"),("render","另存成片并复核"),
                      ("check","复核导出或对照旧版"),("compare","两片合成同步对照视频")]:
        p = sub.add_parser(cmd,help=desc)
        p.add_argument("project",type=Path)
        if cmd in ("preview","board","logo"):
            p.add_argument("ids",nargs="+" if cmd=="preview" else "*")
        if cmd == "board":
            p.add_argument("--candidates",nargs="+",type=Path)
            p.add_argument("--director",action="store_true",help="输出双屏逐帧导演台，默认仍为轻量三帧板")
            p.add_argument("--view",choices=["mix","plate","logo"],default="mix")
        if cmd == "logo":
            p.add_argument("--rgba",action="store_true",help="导出透明 PNG 序列")
        if cmd in ("preview","logo","compare"):
            p.add_argument("--width",type=int,default=768 if cmd=="compare" else None)
        if cmd == "preview":
            p.add_argument("--context",type=int,default=0)
            p.add_argument("--slow",type=int,default=1)
            p.add_argument("--plate",action="store_true")
            p.add_argument("--candidate",type=Path)
        if cmd == "compare":
            p.add_argument("left",type=Path)
            p.add_argument("right",type=Path)
        if cmd == "check":
            p.add_argument("video",type=Path)
        if cmd in ("check","render"):
            p.add_argument("--before",type=Path)
            p.add_argument("--changed",nargs="+")
    a = parser.parse_args()
    if getattr(a,"width",None) is not None and (a.width<=0 or a.width%2):
        parser.error("宽度应为正偶数")
    if getattr(a,"offset",0) < 0 or (getattr(a,"offset",0) and not a.music):
        parser.error("--offset 对应音乐的非负入点")
    if bool(getattr(a,"before",None)) != bool(getattr(a,"changed",None)):
        parser.error("--before 和 --changed 需要同时使用")
    if a.cmd == "select":
        from review import contact
        return contact(a.table,a.output)
    if a.cmd == "scan":
        if a.output.exists():
            raise FileExistsError(a.output)
        t = scan(a.video,a.threshold)
        save(a.output,t)
        print(a.output, t["edges"])
        return
    if a.cmd=="init":
        return init(a)
    p = Project(a.project)
    p.out.mkdir(exist_ok=True)
    ids = p.ids(getattr(a,"ids",None))
    if a.cmd=="board":
        return board(p,ids,a.candidates,a.view,a.director)
    if a.cmd=="logo":
        if a.ids and len(ids)>1:
            parser.error("指定一个镜号或不指定以查看全片")
        s,e = p.span(ids,0)
        label = "logo" if not a.ids else f"logo-{ids[0]}"
        if a.rgba:
            if a.width:
                parser.error("透明序列保留工程画幅，请移除 --width")
            dest = fresh(p.out/label)
            dest.mkdir()
            for k,im in enumerate(p.frames(s,e,"logo"),s):
                im.save(dest/f"{k:06}.png")
            print(dest)
        else:
            encode(p,fresh(p.out/f"{label}.mp4"),s,e,"logo",width=a.width)
    elif a.cmd=="preview":
        if a.context < 0 or a.slow < 1:
            parser.error("上下文镜头数应非负，慢放倍数至少为 1")
        if a.candidate and (a.context or len(ids)>1):
            parser.error("临时候选只用于单镜，不会替换相邻镜头")
        for i in ids:
            s,e = p.span([i],a.context)
            print("复用关系",*p.linked([i]))
            encode(p,fresh(p.out/f"preview-{i}.mp4"),s,e,"plate" if a.plate else "mix",
                   a.slow,a.candidate,a.width)
    elif a.cmd=="compare":
        compare(p,a.left,a.right,a.width)
    else:
        if a.changed:
            p.ids(a.changed)
        if a.cmd=="render":
            a.video = fresh(p.out/"film.mp4")
            encode(p,a.video,0,p.n)
        check(p,a.video,a.before,a.changed)


if __name__=="__main__":
    try:
        cli()
    except (ValueError, OSError, KeyError, TypeError, sp.CalledProcessError) as exc:
        raise SystemExit(f"未完成 · {exc}") from exc
