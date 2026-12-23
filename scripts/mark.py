"""Independent, seekable Logo layer. All geometry is in the original artwork space."""
import json
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageColor, ImageDraw


def starter(filename: str, count: int) -> dict:
    """Return a rough alpha reveal. Replace the layers after studying the mark."""
    if type(count) is not int or count < 1:
        raise ValueError("总帧数必须为正整数")
    return {"source": filename, "center": [.5, .5], "fit": .68,
            "motion": [[0, 1, 0]], "layers": "auto",
            "lock": [round(.84*(count-1)), round(.91*(count-1))]}


def _ok(condition, message):
    if not condition:
        raise ValueError(message)


def _numbers(seq, lengths, name):
    _ok(isinstance(seq, list) and len(seq) in lengths and all(
        type(x) in (int, float) and math.isfinite(x) for x in seq), f"{name} 数值或长度无效")
    return seq


def _phase(f, a, b):
    if f < a:
        return 0.
    if f >= b:
        return 1.
    # Accelerate and brake briefly. Keep the middle of long strokes at constant speed.
    v = (f-a)/(b-a)
    k = .15
    if v < k:
        return v*v/(2*k*(1-k))
    if v > 1-k:
        return 1-(1-v)**2/(2*k*(1-k))
    return (v-k/2)/(1-k)


def _trace(layer):
    if "arc" in layer:
        x, y, r, a, b = _numbers(layer["arc"], {5}, "arc")
        _ok(r > 0 and 0 < abs(b-a) <= 360, "arc 需要正半径与不超过一周的非零角差")
        # Subdivide so a whole circle never needs hand-authored stair steps.
        n = min(4096, max(2, math.ceil(abs(b-a) * max(1, math.sqrt(r)/24))))
        pts = [(x+r*math.cos(t), y+r*math.sin(t))
               for t in np.linspace(math.radians(a), math.radians(b), n+1)]
    else:
        _ok(isinstance(layer["path"], list), "path 应为点列")
        pts = [_numbers(p, {2}, "path 点") for p in layer["path"]]
    lengths = [math.dist(a, b) for a, b in zip(pts, pts[1:])]
    total = sum(lengths)
    _ok(total > 0, "path 至少要有两个不同的点")
    return pts, lengths, total


def _stroke(canvas, geometry, progress, width, color, scale):
    pts, lengths, length = geometry
    left = length * progress
    sample = [pts[0]]
    for a, b, d in zip(pts, pts[1:], lengths):
        if left >= d:
            sample.append(b)
            left -= d
        else:
            sample.append([x+(y-x)*left/d for x, y in zip(a, b)])
            break
    xy = [(round(x*scale), round(y*scale)) for x, y in sample]
    pen = ImageDraw.Draw(canvas)
    thick = max(1, round(width*scale))
    pen.line(xy, fill=color, width=thick, joint="curve")
    radius = thick/2
    for x, y in (xy[0], xy[-1]):
        pen.ellipse((x-radius, y-radius, x+radius, y+radius), fill=color)


class Mark:
    def __init__(self, root: Path, size: tuple[int, int], count: int):
        self.root = Path(root).resolve()
        self.size = tuple(size)
        _ok(len(self.size) == 2 and all(type(x) is int and x > 0 for x in size), "尺寸无效")
        self.count = count
        base = starter("brand/master.png", count)
        cfg = json.loads(self._path("logo.json").read_text(encoding="utf-8-sig"))
        _ok(isinstance(cfg, dict), "logo.json 顶层应为对象")
        self.sequence = "sequence" in cfg
        if self.sequence:
            q = cfg["sequence"]
            _ok(len(cfg) == 1 and isinstance(q, dict)
                and set(q) <= {"directory", "first", "digits"}, "sequence 不与原稿配置混用")
            self.directory = q.get("directory")
            self.first, self.digits = q.get("first", 0), q.get("digits", 6)
            _ok(type(self.first) is int and self.first >= 0 and type(self.digits) is int
                and 1 <= self.digits <= 12 and self._path(self.directory).is_dir(),
                "sequence 目录或编号格式有误")
            return
        _ok(set(cfg) <= set(base), "logo.json 有未知字段，请检查原稿与等比动画参数")
        cfg = {**base, **cfg}
        self.master = self._png(cfg["source"])
        self.sw, self.sh = self.master.size
        self.alpha = self.master.getchannel("A")
        lo, hi = self.alpha.getextrema()
        _ok(lo < 255 and hi > 0, "原稿需要可见图案和透明背景，请提供已去底的 PNG")
        self.center = _numbers(cfg["center"], {2}, "center")
        _ok(all(0 <= x <= 1 for x in self.center), "center 按画幅比例填写")
        fit = _numbers([cfg["fit"]], {1}, "fit")[0]
        _ok(fit > 0, "fit 应大于零")
        self.scale = fit * min(size[0]/self.sw, size[1]/self.sh)
        self.lock = self._frames(cfg["lock"], "lock")
        self.motion = []
        _ok(isinstance(cfg["motion"], list) and cfg["motion"], "motion 不能为空")
        for key in cfg["motion"]:
            frame, zoom, angle, *alpha = _numbers(key, {3, 4}, "motion")
            opacity = alpha[0] if alpha else 1.
            _ok(type(frame) is int and 0 <= frame < count and zoom > 0 and 0 <= opacity <= 1
                and (not self.motion or self.motion[-1][0] < frame),
                "motion 的帧号应递增且在片内，缩放应为正数，透明度应在 0 至 1")
            self.motion.append((frame, zoom, angle, opacity))
        self.layers = []
        self.auto = cfg["layers"] == "auto"
        if self.auto:
            y, x = np.ogrid[:self.sh, :self.sw]
            dist = np.hypot((y+.5-self.sh/2).astype("f"), (x+.5-self.sw/2).astype("f"))
            visible = dist[np.asarray(self.alpha) > 0]
            self.rank = (dist-visible.min()) / max(float(np.ptp(visible)), 1.)
        else:
            _ok(isinstance(cfg["layers"], list) and cfg["layers"], "layers 应为非空数组或 auto")
            for layer in cfg["layers"]:
                self._layer(layer)

    def _path(self, name):
        _ok(isinstance(name, str) and name and not Path(name).is_absolute(),
            "标志文件路径必须相对于工程目录")
        path = (self.root / name).resolve()
        _ok(path.is_relative_to(self.root), f"标志文件超出工程目录 {name}")
        return path

    def _png(self, name):
        with Image.open(self._path(name), formats=["PNG"]) as im:
            _ok("A" in im.getbands() or "transparency" in im.info, f"{name} 缺少透明通道")
            return im.convert("RGBA")

    def _frames(self, rng, name):
        a, b = _numbers(rng, {2}, name)
        _ok(type(a) is int and type(b) is int and 0 <= a <= b < self.count,
            f"{name} 请填写片内起止帧")
        return a, b

    def _layer(self, item):
        _ok(isinstance(item, dict), "layers 每项应为对象")
        rng = self._frames(item.get("frames"), "frames")
        types = set(item) & {"path", "arc", "box", "mask"}
        _ok(len(types) == 1, "每层仅指定 path、arc、box 或 mask 之一")
        kind = types.pop()
        stroke = kind in ("arc", "path")
        _ok(set(item) <= {kind, "color", "frames"} | ({"width"} if stroke else set()),
            f"{kind} 有未知字段")
        color = item.get("color", "#ffffff")
        _ok(isinstance(color, str), "color 需要颜色字符串")
        if stroke or color != "source":
            color = ImageColor.getcolor(color, "RGBA")
        if stroke:
            width = _numbers([item.get("width")], {1}, "width")[0]
            _ok(width > 0, "width 需要正数")
            self.layers.append((rng, _trace(item), width, color))
            return
        if kind == "box":
            x, y, r, b = _numbers(item["box"], {4}, "box")
            _ok(all(type(n) is int for n in item["box"]) and 0 <= x < r <= self.sw
                and 0 <= y < b <= self.sh, "box 应填写原图内整数 [左,上,右,下]")
            mask = Image.new("L", self.master.size)
            mask.paste(self.alpha.crop((x, y, r, b)), (x, y))
        else:
            with Image.open(self._path(item["mask"]), formats=["PNG"]) as im:
                _ok(im.size == self.master.size and im.mode == "L", "mask 需为与原稿等尺寸的灰度 PNG")
                mask = ImageChops.multiply(self.alpha, im)
        image = self.master.copy() if color == "source" else Image.new("RGBA", self.master.size, color)
        if color != "source" and color[3] < 255:
            mask = mask.point(lambda x: x*color[3]/255)
        image.putalpha(mask)
        self.layers.append((rng, image, None, None))

    def _pose(self, f):
        if f <= self.motion[0][0]:
            return self.motion[0][1:]
        for a, b in zip(self.motion, self.motion[1:]):
            if f < b[0]:
                u = (f-a[0]) / (b[0]-a[0])
                t = u*u*(3-2*u)
                return [v+t*(w-v) for v, w in zip(a[1:], b[1:])]
        return self.motion[-1][1:]

    def _draw(self, f):
        mix = _phase(f, *self.lock)
        if mix >= 1:
            return self.master
        if self.auto:
            progress = _phase(f, 0, self.lock[0])
            m = np.clip((1.035*progress-self.rank)/.035, 0, 1)
            artwork = Image.new("RGBA", self.master.size, "white")
            artwork.putalpha(Image.fromarray(np.rint(m*np.asarray(self.alpha)).astype("uint8")))
        else:
            artwork = Image.new("RGBA", self.master.size)
            scale = 2 if max(self.master.size) <= 1400 else 1
            buf = None
            for rng, payload, width, color in self.layers:
                t = _phase(f, *rng)
                if not t:
                    continue
                if width is not None:
                    if buf is None:
                        buf = Image.new("RGBA", (self.sw*scale, self.sh*scale))
                    _stroke(buf, payload, t, width, color, scale)
                else:
                    if buf is not None:
                        artwork.alpha_composite(buf.resize(self.master.size, Image.Resampling.LANCZOS))
                        buf = None
                    layer = payload.copy()
                    if t < 1:
                        layer.putalpha(payload.getchannel("A").point(lambda x: x*t))
                    artwork.alpha_composite(layer)
            if buf is not None:
                artwork.alpha_composite(buf.resize(self.master.size, Image.Resampling.LANCZOS))
        if mix > 0:
            artwork = Image.blend(artwork.convert("RGBa"), self.master.convert("RGBa"), mix).convert("RGBA")
        return artwork

    def frame(self, f: int) -> Image.Image:
        _ok(type(f) is int and 0 <= f < self.count, f"标志帧号越界 {f}")
        if self.sequence:
            path = f"{self.directory}/{self.first+f:0{self.digits}d}.png"
            frame = self._png(path)
            _ok(frame.size == self.size, f"{path} 不是工程画幅，不能拉伸标志")
            return frame
        zoom, angle, opacity = self._pose(f)
        r = math.radians(angle)
        c, s = math.cos(r)/(zoom*self.scale), math.sin(r)/(zoom*self.scale)
        cx, cy = (a*b for a, b in zip(self.size, self.center))
        # Prefilter when shrinking. Undo the rounded prefilter sizes in the
        # inverse map, leaving one effective scale for both axes.
        art = self._draw(f)
        if zoom*self.scale < .75:
            dims = tuple(max(1, round(x * zoom * self.scale * 1.25)) for x in art.size)
            art = art.resize(dims, Image.Resampling.LANCZOS)
        rx, ry = art.width/self.sw, art.height/self.sh
        mat = (rx*c, -rx*s, rx*(self.sw/2-c*cx+s*cy),
               ry*s, ry*c, ry*(self.sh/2-s*cx-c*cy))
        if self.size == art.size and mat == (1, 0, 0, 0, 1, 0):
            frame = art.copy()
        else:
            frame = art.transform(self.size, Image.Transform.AFFINE, mat, Image.Resampling.BICUBIC)
        if opacity < 1:
            frame.putalpha(frame.getchannel("A").point(lambda x: x*opacity))
        return frame
