"""Candidate contact sheets and evidence from actual decoded exports."""
import base64
import json
import shutil
import hashlib
import re
from html import escape
from io import BytesIO
from pathlib import Path
import subprocess as sp
import tempfile

import numpy as np
from PIL import Image

from movie import fresh
from timing import video_args, clock, evidence, ff, probe, save, thumbnails, ticks


def jpeg(im):
    im = im.copy()
    im.thumbnail((768,540), Image.Resampling.LANCZOS)
    buf = BytesIO()
    im.convert("RGB").save(buf, "JPEG", quality=91)
    return 'data:image/jpeg;base64,'+base64.b64encode(buf.getvalue()).decode("ascii")


def board(p, ids, candidates, mode, director=False):
    if candidates and len(ids) != 1:
        raise ValueError("多候选请指定一个镜号")
    cards = []
    names = []
    if candidates:
        for k, file in enumerate(candidates):
            old = re.match(re.escape(ids[0])+r"[A-Z](?:-v[0-9]+)?(?=$|[^A-Za-z0-9])",file.stem)
            names.append(old[0] if old else ids[0] + (chr(65+k) if k<26 else f"-{k+1}"))
        if len(set(names))!=len(names):
            raise ValueError("候选号重复，请保留唯一编号，例如 05D、05D-v2")
    if director:
        return desk(p, ids, list(zip(names, candidates or [])), mode)
    for i in ids:
        r = p.rows[i]
        for k, file in enumerate(candidates or [None]):
            label = names[k] if file else i
            shots = []
            for f in sorted(set([r["start"], (r["start"]+r["end"])//2, r["end"]-1])):
                plate = next(p.frames(f, f+1, "plate", file))
                mark = p.logo_at(r,f)
                mix = Image.alpha_composite(plate.convert("RGBA"),mark)
                black = Image.new("RGB",p.size,"#101115")
                black.paste(mark, mask=mark.getchannel("A"))
                imgs = "".join(f'<img alt="F{f} {name}" class="{name}" src="{jpeg(im)}">'
                               for name,im in (("plate",plate),("logo",black),("mix",mix)))
                shots.append(f'<figure>{imgs}<figcaption>F{f:04}</figcaption></figure>')
            master = p.rows[r["link"]] if r["link"] else r
            note = escape(r["anchor"] or master["anchor"] or r["note"])
            title = escape(file.name if file else master["plate"])
            cards.append(f'<article><h2>{label} <span>{title}</span></h2><div>{"".join(shots)}</div><p>{note}</p></article>')
    path = fresh(p.out/f"board-{ids[0]}-{ids[-1]}.html")
    path.write_text("""<!doctype html><html lang=zh-CN><meta charset=utf-8>
<meta name="viewport" content="width=device-width,initial-scale=1"><title>逐镜试叠</title>
<style>*{box-sizing:border-box}body{background:#101419;color:#edf3f4;margin:0 auto;width:min(96%,1400px);
font:16px/1.55 system-ui}header,div{display:flex;gap:12px}header{position:sticky;top:0;align-items:center;
background:#101419f5;padding:12px 0}h1{font-size:21px;margin:0 auto 0 0}button{border:1px solid #50606b;
border-radius:7px;background:transparent;color:inherit;padding:9px;cursor:pointer}button[aria-pressed=true]{
background:#b3eedf;color:#16211f}article{padding:10px 0 20px;border-top:1px solid #28353c}
span,figcaption,p{color:#b7c6cd;font-size:14px}span{margin-left:14px;overflow-wrap:anywhere}
h2{color:#b3eedf;font-size:18px}figure{flex:1;margin:0;max-width:860px}img{display:none;width:100%}
body.mix .mix,body.logo .logo,body.plate .plate{display:block}figcaption{font-family:monospace;margin:6px 0}
@media(max-width:650px){div{flex-direction:column}header{gap:5px}h1{font-size:17px}}</style>
<header><h1>逐镜试叠</h1><button data-mode=plate>底片</button><button data-mode=logo>Logo</button>
<button data-mode=mix>合成</button></header>""" + "".join(cards) + """
<script>const buttons=document.querySelectorAll('button');function show(s){document.body.className=s;
for (let b of buttons)b.setAttribute('aria-pressed',b.dataset.mode===s)}
for(let b of buttons)b.onclick=()=>show(b.dataset.mode);
show('""" + mode + """');</script></html>""",encoding="utf-8")
    print(path)


def same_pts(p, t):
    other = ticks(t)
    return len(p.pts) == len(other) and all(a*t["scale"] == b*p.scale for a,b in zip(p.pts, other))


def sound(path):
    data = probe(path,"-select_streams","a:0","-show_packets","-show_data_hash","sha256",
                 "-show_entries","packet=pts_time,duration_time,data_hash:stream=codec_name,duration")
    streams = data.get("streams")
    if not streams:
        return None
    packets = data.get("packets", [])
    hashes = "".join(k["data_hash"] for k in packets)
    return dict(count=len(packets),payload=hashlib.sha256(hashes.encode()).hexdigest(),
                seconds=streams[0].get("duration"),
                times=hashlib.sha256(str([(k.get("pts_time"),k.get("duration_time")) for k in packets]).encode()).hexdigest())


def check(p, video, before=None, changed=None):
    t = clock(video)
    images = thumbnails(video)
    peaks, _ = evidence(images, p.t.get("threshold",15))
    baseline = set(p.edges[1:-1])
    audio = sound(video)
    ref = sound(p.audio) if p.audio else None
    ok = (same_pts(p,t) and list(p.size)==t["size"] and len(images)==p.n and ref==audio)
    rec = dict(video=video.name, size=t["size"],frames=len(images),pts_match=same_pts(p,t),
               audio=audio, audio_matches_project=ref==audio, missing_cut_candidates=sorted(baseline-set(peaks)),
               extra_cut_candidates=sorted(set(peaks)-baseline),
               dark_candidate_frames=np.flatnonzero(images.mean(axis=(1,2,3))<1.0).tolist(),
               logo_auto_draft=getattr(p.logo, "auto", False),
               timing_needs_review=p.t.get("candidate",False),
               review_source=[i for i,r in p.rows.items() if not r["link"] and
                              (not r["source"] or not r["rights"] or "待核" in r["rights"])],
               music_rights=p.t.get("music_rights"), composition_sample_mae={})
    if len(images)==p.n:
        for i,r in p.rows.items():
            f = (r["start"]+r["end"])//2
            original = next(p.frames(f,f+1))
            reduced = np.asarray(original.resize((192,108),Image.Resampling.BOX), dtype=np.int16)
            rec["composition_sample_mae"][i] = round(float(np.abs(images[f]-reduced).mean()),3)
        # Test ambiguous transitions directly against each side, not just a contrast threshold.
        rec["boundary_samples"] = {}
        for f in rec["missing_cut_candidates"]:
            left,right = p.frames(f-1,f+1)
            ref_l,ref_r = [np.asarray(im.resize((192,108),Image.Resampling.BOX),dtype=np.int16)
                           for im in (left,right)]
            rec["boundary_samples"][f] = [[round(float(np.abs(images[k]-ref_im).mean()),3)
                                             for ref_im in (ref_l,ref_r)] for k in (f-1,f)]
    if before:
        linked = p.linked(p.ids(changed))
        prev = thumbnails(before)
        rec["allowed_changes"] = linked
        rec["before_timing_matches"] = same_pts(p,clock(before))
        rec["before_audio_matches"] = sound(before)==audio
        ok &= rec["before_timing_matches"] and rec["before_audio_matches"]
        if len(prev) == len(images) == p.n:
            unchanged = {}
            for i,r in p.rows.items():
                if i in linked:
                    continue
                error = [float(np.abs(images[f].astype(np.int16)-prev[f]).mean())
                         for f in range(r["start"],r["end"])]
                unchanged[i] = round(max(error),3)
            rec["max_mae_per_unchanged_shot"] = unchanged
            rec["review_unchanged"] = [k for k,v in unchanged.items() if v>3]
    rec["technical_match"] = bool(ok)
    report = fresh(p.out/f"{video.stem}-check.json")
    save(report,rec)
    print(report)
    if not ok:
        raise ValueError("画幅、帧时刻、总帧数或音频与基准不符，详见报告")
    print("需人工核对的切点",rec["missing_cut_candidates"],rec["extra_cut_candidates"],
          "未改镜差异",rec.get("review_unchanged", []))


def compare(p, left, right, width):
    if not all(same_pts(p, clock(v)) for v in (left,right)):
        raise ValueError("对照片与项目帧时刻不一致，先核对时间基")
    h = max(2,2*round(width*p.size[1]/p.size[0]/2))
    filt = f"setpts=PTS-STARTPTS,scale={width}:{h}:force_original_aspect_ratio=decrease,pad={width}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1"
    path = fresh(p.out/"compare.mp4")
    # A raw pipe ensures the final VFR sample keeps its own duration, not the average.
    with tempfile.TemporaryDirectory(dir=p.out) as tmp:
        start, mux = video_args(p.pts,p.scale,tmp)
        target = Path(tmp)/"compare.mp4"
        src = ff("-i",left,"-i",right,"-filter_complex",
                 f"[0:v:0]{filt}[a];[1:v:0]{filt}[b];[a][b]hstack=2[v]",
                 "-map","[v]","-fps_mode","passthrough","-enc_time_base","1:1000000",
                 "-pix_fmt","yuv420p","-f","rawvideo","-")
        dst = ff("-f","rawvideo","-s",f"{width*2}x{h}","-pix_fmt","yuv420p",*start,"-i","-",
                 "-i",right,"-map","0:v:0","-map","1:a:0?","-c:a","copy","-c:v","libx264",
                 "-crf",17,*mux,"-movflags","+faststart",target)
        with sp.Popen(src,stdout=sp.PIPE) as stack:
            try:
                sp.run(dst,stdin=stack.stdout,check=True)
            finally:
                stack.stdout.close()
            if stack.wait():
                raise ValueError("对照视频解码失败")
        if not same_pts(p,clock(target)):
            raise ValueError("对照视频的帧时刻有变化，请核对两侧视频的时间轴")
        target.rename(path)
    print(path)


def contact(table, output):
    """Build a portable, image-only shortlist without loading a project or any logo."""
    import csv
    from movie import inside, source
    if output.exists():
        raise FileExistsError(output)
    groups, labels = {},set()
    with table.open(encoding="utf-8-sig", newline="") as fp:
        for r in csv.DictReader(fp):
            i, tag = r["id"].strip(), r["option"].strip()
            if not i.isdigit() or not tag or i+tag in labels:
                raise ValueError("候选需有镜号与不重复的选项编号")
            frame = int(r.get("frame") or 0)
            if frame < 0:
                raise ValueError("候选帧号不能为负")
            labels.add(i+tag)
            path = inside(table.resolve().parent,r["file"])
            pic = jpeg(next(source(path,frame,1)))
            text = "".join(f"<p>{escape(str(r.get(k) or ''))}</p>" for k in ("anchor","source","rights"))
            groups.setdefault(i,[]).append(
                f'<article><img alt="{escape(i+tag)}" src="{pic}"><h3>{escape(i+tag)}　'
                f'<small>{escape(path.name)}</small></h3>{text}</article>')
    if not groups:
        raise ValueError("候选表为空")
    body = "".join(f'<h2>镜头 {escape(k)}</h2><section>{"".join(groups[k])}</section>'
                   for k in sorted(groups,key=int))
    output.write_text("""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>选材 · 原始候选</title>
<style>body{max-width:1460px;background:#121618;color:#f6f5f2;margin:auto;padding:3vw;font:16px/1.55 system-ui}
section{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(360px,100%),1fr));gap:1.5rem}
h2{border-top:1px solid #384147;padding-top:1rem}article{background:#1e252a;padding:1rem;overflow-wrap:anywhere}
h3{color:#f5ce84;margin:1rem 0 .4rem}small,p{font-weight:400;color:#bbc9cd;margin:.3rem 0}
p:first-of-type{color:#fff}img{width:100%;height:auto;display:block}</style>
<h1>选材 · 原始候选</h1>""" + body + "</html>", encoding="utf-8")
    print(output)


def desk(p, ids, options, mode):
    """An optional offline, full-canvas review copy. Inputs and edit decisions stay separate."""
    from movie import inside
    template = Path(__file__).with_name("director.html").read_text(encoding="utf-8")
    dest = fresh(p.out / f"director-{ids[0]}-{ids[-1]}")
    with tempfile.TemporaryDirectory(dir=p.out) as tmp:
        base = Path(tmp) / "desk"
        images = base / "frames"
        images.mkdir(parents=True)
        rows = []
        for i in ids:
            r = p.rows[i]
            master = p.rows[r["link"] or i]
            a,b = r["start"],r["end"]
            takes = [(i, None), *options]
            if options and (not master["plate"] or not inside(p.root, master["plate"]).exists()):
                takes = options  # It is valid to audition before a plate is assigned.
            for code, path in takes:
                for f, im in enumerate(p.frames(a,b,"plate",path),a):
                    im.save(images/f"{code}-{f}.jpg", quality=95, subsampling=0)
            for f in range(a,b):
                p.logo_at(r,f).save(images/f"{f}.png", compress_level=2)
            rows.append(dict(id=i,a=a,b=b,link=r["link"],ref=master["start"]+r["offset"]-a if r["link"] else 0,
                             related=p.linked([master["id"]]),anchor=r["anchor"] or master["anchor"],
                             note=r["note"],source=r["source"] or master["source"],
                             takes=[dict(code=code,name=path.name if path else Path(master["plate"]).name,
                                         base=path is None) for code,path in takes]))
        if p.audio:
            shutil.copyfile(p.audio,base/"music.m4a")
        data = dict(rows=rows, pts=p.pts, scale=p.scale, size=p.size, mode=mode, audio=bool(p.audio))
        digest = hashlib.sha256(json.dumps(data, sort_keys=True).encode())
        for item in sorted(images.iterdir()):
            digest.update(item.read_bytes())
        data["signature"] = digest.hexdigest()
        payload = json.dumps(data, ensure_ascii=False).replace("<",r"\u003c")
        (base/"index.html").write_text(template.replace("/*PROJECT*/", payload), encoding="utf-8")
        base.rename(dest)
    print(dest/"index.html")
