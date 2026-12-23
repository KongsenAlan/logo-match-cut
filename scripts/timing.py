"""Reference PTS, cut candidates and music-based drafts. Frame ranges are half open."""
import json
import subprocess as sp
from fractions import Fraction
from pathlib import Path

import numpy as np


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def save(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def probe(path, *args):
    return json.loads(sp.check_output(["ffprobe", "-v", "error", *args, "-of", "json", str(path)]))


def ff(*args):
    return ["ffmpeg", "-nostdin", "-v", "error", *map(str, args)]


def ticks(t):
    if "pts" in t:
        return t["pts"]
    step = Fraction(t["scale"]) / Fraction(t["rate"])
    if step.denominator != 1:
        raise ValueError("时间基不能精确表示帧率")
    return [i * int(step) for i in range(t["edges"][-1] + 1)]


def validate(t):
    e = t["edges"]
    if len(e) < 2 or e[0] != 0 or any(type(i) != int for i in e) or sorted(set(e)) != e:
        raise ValueError("边界需包含 0 和片尾，按帧递增且不重复")
    w, h = t["size"]
    if any(type(v) != int or v <= 0 or v % 2 for v in (w, h)):
        raise ValueError("画幅需为正偶数宽高")
    if Fraction(t["rate"]) <= 0 or type(t["scale"]) != int or t["scale"] <= 0:
        raise ValueError("帧率或时间基有误")
    p = ticks(t)
    if (len(p) != e[-1]+1 or p[0] != 0 or any(type(i) != int for i in p)
            or any(a >= b for a, b in zip(p, p[1:]))):
        raise ValueError("PTS 必须逐帧递增，含零起点和片尾")
    return t


def clock(path):
    data = probe(path, "-select_streams", "v:0", "-show_entries",
                 "stream=width,height,time_base,duration_ts,avg_frame_rate:stream_side_data=rotation:"
                 "frame=best_effort_timestamp,pkt_duration,duration")
    if not data.get("streams") or not data.get("frames"):
        raise ValueError(f"没有可读视频帧 {path}")
    track = data["streams"][0]
    w, h = track["width"], track["height"]
    if any(int(d.get("rotation", 0)) % 180 for d in track.get("side_data_list", [])):
        w, h = h, w
    unit = Fraction(track["time_base"])
    frames = data["frames"]
    first = int(frames[0]["best_effort_timestamp"])
    pts = [(int(f["best_effort_timestamp"]) - first) * unit.numerator for f in frames]
    end = int(track.get("duration_ts", 0)) * unit.numerator
    if end <= pts[-1]:
        step = int(frames[-1].get("duration") or frames[-1].get("pkt_duration") or 0)
        end = pts[-1] + (step*unit.numerator or (pts[-1]-pts[-2] if len(pts)>1 else 0))
    if end <= pts[-1]:
        raise ValueError("无法可靠取得视频末帧时长")
    pts.append(end)
    avg = Fraction(len(frames)*unit.denominator, end)
    return validate(dict(basis="reference", size=[w, h], scale=unit.denominator,
                         rate=str(avg), pts=pts, edges=[0, len(frames)]))


def thumbnails(path, width=192, height=108):
    raw = sp.check_output(ff("-i", path, "-map", "0:v:0", "-vf", f"scale={width}:{height}:flags=area",
                             "-fps_mode", "passthrough", "-enc_time_base", "-1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"))
    return np.frombuffer(raw, np.uint8).reshape(-1, height, width, 3)


def evidence(images, threshold=15):
    d = [0.] + [round(float(np.abs(b.astype(np.int16) - a).mean()), 3)
                for a, b in zip(images, images[1:])]
    peaks = [i for i, score in enumerate(d) if score > threshold and
             score > 1.6 * max(d[max(0, i-1):i] + d[i+1:i+2], default=0)]
    return peaks, d


def scan(path, threshold):
    t = clock(path)
    peaks, diff = evidence(thumbnails(path), threshold)
    if len(diff) != t["edges"][-1]:
        raise ValueError("参考片的显示时间戳和解码帧数不一致")
    t.update(edges=[0, *peaks, len(diff)], threshold=threshold, candidate=True, difference=diff)
    return t


def music_draft(path, offset, target=2.0):
    """Propose accents near a target spacing. A person still checks phrases and sync."""
    audio = sp.check_output(ff("-ss", offset, "-i", path, "-map", "0:a:0", "-ac", "1",
                               "-ar", 8000, "-f", "f32le", "-"))
    x = np.frombuffer(audio, "<f4")
    if not len(x) or np.max(np.abs(x)) < 1e-5:
        raise ValueError("音乐为空或近乎静音，请指定有效音乐或手写切点")
    if target < 0.25:
        raise ValueError("候选镜长过短，可用手写时间表指定快闪")
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(x, (128,128)), 256)[::80]
    spectrum = np.log1p(np.abs(np.fft.rfft(windows*np.hanning(256))))
    onset = np.maximum(0, np.diff(spectrum, axis=0)).sum(axis=1)
    length = len(x)/8000
    count = max(1, round(length/target))
    cuts = [0.]
    for i in range(1, count):
        a, b = (round((i+j)*length/count*100) for j in (-.32, .32))
        cuts.append((a+1+int(np.argmax(onset[a:b])))/100)
    return [*cuts, length]


def timeline(args):
    if args.timeline:
        t = read(args.timeline)
        t.pop("difference", None)
    elif args.reference:
        t = scan(args.reference, args.threshold)
        t.pop("difference", None)
    elif args.cuts or (args.music and not args.preset):
        rate = Fraction(args.fps or "30")
        sec = read(args.cuts) if args.cuts else music_draft(args.music, args.offset, args.spacing)
        if not sec or sec[0] != 0:
            raise ValueError("秒数数组从 0 开始，末项为片尾")
        t = dict(basis="cuts" if args.cuts else "music", scale=rate.numerator,
                 size=[1920,1080], rate=str(rate), candidate=not args.cuts,
                 edges=[round(Fraction(str(n))*rate) for n in sec])
    else:
        t = read(Path(__file__).resolve().parents[1] / "references/时间轴-行远.json")
    if args.fps and t["basis"] not in ("cuts", "music"):
        raise ValueError("指定的时间轴已确定帧率，请移除 --fps 或用 --cuts 重排")
    if args.size:
        t["size"] = list(map(int, args.size.lower().split("x")))
    return validate(t)


def video_args(pts, scale, temp):
    """Use exact integer presentation times, also for nonuniform references."""
    delta = np.diff(pts)
    last = int(delta[-1])
    before = ["-framerate", str(Fraction(scale, last))]
    out = ["-fps_mode", "passthrough", "-video_track_timescale", str(scale)]
    if min(delta) != max(delta):
        starts = [0] + (np.nonzero(np.diff(delta))[0] + 1).tolist()
        def tree(lo, hi):
            if hi-lo == 1:
                i = starts[lo]
                return f"{pts[i]-pts[0]}+(N-{i})*{delta[i]}"
            m = (lo+hi)//2
            return f"if(lt(N,{starts[m]}),{tree(lo,m)},{tree(m,hi)})"
        script = Path(temp)/"pts.txt"
        script.write_text(f"settb=1/{scale},setpts='{tree(0,len(starts))}'", encoding="ascii")
        out += ["-filter_script:v", str(script), "-enc_time_base", f"1:{scale}", "-bf", "0"]
    return before, out
