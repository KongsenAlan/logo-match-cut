"""Shot links apply to the clean plate. A cover may also cite another logo frame."""
import csv
import math
import shutil
import subprocess as sp
import tempfile
from pathlib import Path

from PIL import Image, ImageOps

from mark import Mark, starter
from timing import ff, probe, read, save, ticks, timeline, validate, video_args

FIELDS = "id start end plate offset link logo_from x y zoom angle keys anchor source rights note".split()


def inside(root, name):
    item = (root/name).resolve()
    if not name or not item.is_relative_to(root) or Path(name).is_absolute():
        raise ValueError(f"素材须用工程内相对路径 {name!r}")
    return item


def fresh(path):
    for i in range(1, 10000):
        p = path if i == 1 else path.with_name(f"{path.stem}-{i:02}{path.suffix}")
        if not p.exists():
            return p
    raise FileExistsError(path)


def init(a):
    t = timeline(a)
    root = a.project.resolve()
    if root.exists():
        raise FileExistsError(f"路径已占用，已有工程请直接调用其脚本 {root}")
    with Image.open(a.logo) as im:
        art = im.convert("RGBA")
        if art.getchannel("A").getextrema() in [(255,255),(0,0)]:
            raise ValueError("请先准备真实透明的标志 PNG，保留负形")
    e = t["edges"]
    rows = []
    for i, (s, end) in enumerate(zip(e, e[1:])):
        r = dict(id=f"{i:02}", start=s, end=end, plate=f"plates/{i:02}.png", offset=0,
                 x=0, y=0, zoom=1, angle=0, rights="待核实")
        if t["basis"] == "xingyuan":
            if i == 0:
                r.update(plate="", link="01", offset=t["cover"]-e[1], logo_from=t["cover"], note="封面")
            if 17 <= i <= 32:
                r.update(plate="", link=f"{i-16:02}", offset=t["repeat"][i-17]-e[i-16], note="回闪")
        rows.append(r)
    root.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root.parent) as stage:
        p = Path(stage)/"project"
        for d in ("brand","plates","scripts","output"):
            (p/d).mkdir(parents=True)
        preset = Path(__file__).resolve().parents[1]/"references/时间轴-行远.json"
        if preset.is_file():
            (p/"references").mkdir()
            shutil.copyfile(preset,p/"references"/preset.name)
        for f in Path(__file__).parent.glob("*.py"):
            shutil.copyfile(f, p/"scripts"/f.name)
        template = Path(__file__).with_name("director.html")
        shutil.copyfile(template, p/"scripts"/template.name)
        art.save(p/"brand/master.png")
        save(p/"logo.json", starter("brand/master.png", e[-1]))
        t["audio"] = ""
        if a.music:
            dur = ticks(t)[-1]/t["scale"]
            # Source is explicitly supplied. Never pull sound from a reference by default.
            target = p/"brand/music.m4a"
            sp.run(ff("-ss", a.offset, "-i", a.music, "-map", "0:a:0", "-t", dur,
                      "-c:a", "aac", "-b:a", "256k", target), check=True)
            stream = probe(target, "-select_streams", "a:0", "-show_entries", "stream=duration")
            if not stream["streams"] or float(stream["streams"][0]["duration"]) < dur-.025:
                raise ValueError("所选音乐从入点到结尾不足，请换段或调整时间轴")
            t.update(audio="brand/music.m4a", music_source=a.music.name,
                     music_offset=a.offset, music_rights="待核实")
        save(p/"timeline.json", t)
        with (p/"shots.csv").open("w", encoding="utf-8-sig", newline="") as f:
            table = csv.DictWriter(f, fieldnames=FIELDS)
            table.writeheader()
            table.writerows(rows)
        Project(p)
        if root.exists():
            raise FileExistsError(root)
        p.rename(root)
    print(root, len(rows), "段", e[-1], "帧", "切点待试听复看" if t.get("candidate") else "")


def pose(row, root):
    if row["keys"]:
        keys = read(inside(root, row["keys"]))
    else:
        keys = [[0, *[float(row[k]) for k in ("x","y","zoom","angle")]]]
    last = -1
    for k, x, y, z, a in keys:
        if type(k) != int or k <= last or k >= row["end"]-row["start"] or z <= 0:
            raise ValueError(f'{row["id"]} 的背景关键帧不合法')
        if not all(math.isfinite(v) for v in (x,y,z,a)):
            raise ValueError("背景关键帧必须是有限数字")
        last = k
    if not keys or keys[0][0] != 0:
        raise ValueError("背景关键帧表起点应为镜内帧 0")
    return keys


def interpolate(keys, frame):
    for left, right in zip(keys, keys[1:]):
        if frame <= right[0]:
            t = (frame-left[0])/(right[0]-left[0])
            return [a+(b-a)*t for a, b in zip(left[1:],right[1:])]
    return keys[-1][1:]


def place(im, size, values):
    """Inverse map from output to source. Positive angle rotates the plate CCW."""
    w,h = size
    sw,sh = im.size
    x,y,z,angle = values
    if values == [0,0,1,0]:
        return im if size == im.size else ImageOps.fit(im, size, method=Image.Resampling.LANCZOS)
    q = max(w/sw,h/sh)*z
    c = math.cos(math.radians(angle))/q
    s = math.sin(math.radians(angle))/q
    tx = sw/2 - c*(w/2+x) + s*(h/2+y)
    ty = sh/2 - s*(w/2+x) - c*(h/2+y)
    for u,v in [(0,0),(0,h),(w,0),(w,h)]:
        if not (-1e-5 <= c*u-s*v+tx <= sw+1e-5 and -1e-5 <= s*u+c*v+ty <= sh+1e-5):
            raise ValueError("移动或旋转底片后露边，请放大底片或重新取景")
    return im.transform(size, Image.Transform.AFFINE, (c,-s,tx,s,c,ty), Image.Resampling.BICUBIC)


def source(path, start, count):
    if path.is_dir():
        for n in range(start, start+count):
            item = path/f"{n:06}.png"
            if item.is_symlink():
                raise ValueError(f"底片序列含符号链接 {item}")
            with Image.open(item) as im:
                yield im.convert("RGB")
        return
    if not path.is_file():
        raise FileNotFoundError(path)
    if path.suffix.lower() in {".jpg",".jpeg",".png",".webp",".tif",".tiff",".bmp"}:
        with Image.open(path) as im:
            still = ImageOps.exif_transpose(im).convert("RGB")
        for _ in range(count):
            yield still
        return
    info = probe(path, "-select_streams", "v:0", "-show_entries",
                 "stream=width,height:stream_side_data=rotation")["streams"]
    if not info:
        raise ValueError(f"无法读取视频 {path}")
    w,h = info[0]["width"],info[0]["height"]
    if any(int(d.get("rotation",0))%180 for d in info[0].get("side_data_list",[])):
        w,h = h,w
    cmd = ff("-i", path, "-map", "0:v:0", "-vf", f"trim=start_frame={start}:end_frame={start+count}",
             "-fps_mode", "passthrough", "-enc_time_base", "-1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-")
    with sp.Popen(cmd, stdout=sp.PIPE) as proc:
        try:
            for n in range(count):
                rgb = proc.stdout.read(w*h*3)
                if len(rgb) != w*h*3:
                    raise ValueError(f"{path.name} 缺少源帧 {start+n}，请先准备足长底片")
                yield Image.frombytes("RGB", (w,h), rgb)
        except BaseException:
            proc.kill()
            raise
        finally:
            proc.stdout.close()
        if proc.wait():
            raise ValueError(f"解码失败 {path.name}")


class Project:
    def __init__(self, root):
        self.root = root.resolve()
        self.t = validate(read(root/"timeline.json"))
        self.size = tuple(self.t["size"])
        self.edges = self.t["edges"]
        self.n = self.edges[-1]
        self.pts = ticks(self.t)
        self.scale = self.t["scale"]
        self.audio = inside(self.root,self.t["audio"]) if self.t.get("audio") else None
        self.logo = Mark(self.root, self.size, self.n)
        with (root/"shots.csv").open(encoding="utf-8-sig", newline="") as fp:
            rows = list(csv.DictReader(fp))
        if len(rows) != len(self.edges)-1:
            raise ValueError("镜头行数与时间轴不一致")
        self.rows = {}
        for i,r in enumerate(rows):
            if not set(FIELDS).issubset(r) or None in r or None in r.values():
                raise ValueError("请核对 shots.csv 列名及列数")
            for k in ("start","end","offset"):
                r[k] = int(r[k])
            if r["id"] != f"{i:02}" or [r["start"],r["end"]] != self.edges[i:i+2] or r["offset"]<0:
                raise ValueError(f"镜号、帧区间或底片入点不匹配 {r['id']}")
            if r["logo_from"] and not 0 <= int(r["logo_from"]) <= self.n-(r["end"]-r["start"]):
                raise ValueError("logo_from 超出全片")
            self.rows[r["id"]] = r
        for r in rows:
            if r["link"]:
                orig = self.rows.get(r["link"])
                if not orig or orig["link"] or r["plate"] or r["offset"]+r["end"]-r["start"]>orig["end"]-orig["start"]:
                    raise ValueError(f'{r["id"]} 关联无效，需直接指向主镜且截取范围不能越界')
                if r["keys"] or [float(r[k]) for k in ("x","y","zoom","angle")] != [0,0,1,0]:
                    raise ValueError("关联镜继承主镜取景，独立修改需先解除 link")
        self.out = self.root/"output"

    def ids(self, choices):
        if not choices:
            return list(self.rows)
        result = list(dict.fromkeys(f"{int(k):02}" for k in choices))
        if not set(result) <= self.rows.keys():
            raise ValueError("未找到镜号")
        return result

    def linked(self, ids):
        return [i for i,r in self.rows.items() if i in ids or r["link"] in ids]

    def span(self, ids, context):
        i = max(0, min(map(int,ids))-context)
        j = min(len(self.rows), max(map(int,ids))+context+1)
        return self.edges[i], self.edges[j]

    def logo_at(self, r, f):
        return self.logo.frame(int(r["logo_from"])+f-r["start"] if r["logo_from"] else f)

    def frames(self, start, end, mode="mix", candidate=None):
        for r in self.rows.values():
            a,b = max(r["start"],start), min(r["end"],end)
            if a >= b:
                continue
            master = self.rows[r["link"]] if r["link"] else r
            local = a-r["start"]+(r["offset"] if r["link"] else 0)
            if mode != "logo":
                path = candidate if candidate else inside(self.root, master["plate"])
                keys = pose(master, self.root)
                seq = source(path, local+master["offset"], b-a)
            for f in range(a,b):
                if mode == "logo":
                    yield self.logo_at(r,f)
                    continue
                try:
                    im = place(next(seq), self.size, interpolate(keys,local+f-a))
                except (ValueError,OSError) as exc:
                    raise ValueError(f'{r["id"]} F{f} 底片错误 {exc}') from exc
                if mode == "plate":
                    yield im
                else:
                    mark = self.logo_at(r,f)
                    yield Image.alpha_composite(im.convert("RGBA"),mark).convert("RGB")
            if mode != "logo":
                next(seq, None)


def encode(p, path, start, end, mode="mix", slow=1, candidate=None, width=None):
    size = p.size
    if width:
        size = (width, max(2, 2*round(width*p.size[1]/p.size[0]/2)))
    pt = [i*slow for i in p.pts[start:end+1]]
    with tempfile.TemporaryDirectory(dir=path.parent) as tmp:
        src, mux = video_args(pt, p.scale, tmp)
        cmd = ff("-f","rawvideo","-s", f"{size[0]}x{size[1]}", "-pix_fmt", "rgb24", *src, "-i", "-")
        audio = []
        if p.audio and mode != "logo" and slow == 1:
            if (start,end) == (0,p.n):
                cmd += ["-i", str(p.audio)]
                audio = ["-map", "1:a:0","-c:a","copy"]
            else:
                cmd += ["-ss", str(pt[0]/p.scale), "-t", str((pt[-1]-pt[0])/p.scale), "-i", str(p.audio)]
                audio = ["-map","1:a:0","-c:a","aac","-b:a","192k"]
        dest = Path(tmp)/"video.mp4"
        cmd += ["-map","0:v:0", *audio, "-c:v","libx264","-crf","16","-preset","fast",
                "-pix_fmt","yuv420p",*mux,"-movflags","+faststart",str(dest)]
        with sp.Popen(cmd, stdin=sp.PIPE) as proc:
            try:
                for im in p.frames(start,end,mode,candidate):
                    if mode == "logo":
                        bg = Image.new("RGB",p.size,"#101115")
                        bg.paste(im,mask=im.getchannel("A"))
                        im = bg
                    if size != p.size:
                        im = im.resize(size,Image.Resampling.LANCZOS)
                    proc.stdin.write(im.tobytes())
                proc.stdin.close()
                if proc.wait():
                    raise ValueError("FFmpeg 编码失败")
            except BaseException:
                proc.kill()
                raise
        if path.exists():
            raise FileExistsError(path)
        dest.rename(path)
    print(path)
