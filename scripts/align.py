"""Fit and report a background-only similarity. Never edit the original footage or logo."""
import argparse
import json
import math

import numpy as np

from timing import read


def fit(data):
    w,h = data["canvas"]
    sw,sh = data["source"]
    pairs = np.asarray(data["pairs"], dtype=float)
    if (min(w,h,sw,sh)<=0 or pairs.ndim!=2 or pairs.shape[1]!=4 or len(pairs)<2
            or not np.all(np.isfinite(pairs))):
        raise ValueError("填写画布、底片尺寸和至少两组 [底片x,底片y,目标x,目标y]")
    a,b = pairs[:,:2],pairs[:,2:]
    if (np.any(a<0) or np.any(a>[sw,sh]) or np.any(b<0) or np.any(b>[w,h])):
        raise ValueError("锚点超出输入或输出画面，请核对尺寸和坐标系")
    u,v = a-a.mean(axis=0), b-b.mean(axis=0)
    d = np.sum(u*u)
    if d < 1e-9:
        raise ValueError("底片锚点重合，无法估计角度和尺度")
    c = np.sum(u*v)/d
    s = np.sum(u[:,1]*v[:,0]-u[:,0]*v[:,1])/d
    scale = math.hypot(c,s)
    if scale < 1e-9:
        raise ValueError("目标点重合或对应关系异常")
    rot = np.array([[c,-s],[s,c]])
    move = b.mean(axis=0) - a.mean(axis=0)@rot
    x,y = np.array([sw/2,sh/2])@rot+move-[w/2,h/2]
    errors = np.linalg.norm(a@rot+move-b,axis=1)
    corners = (np.array([[0,0],[w,0],[0,h],[w,h]])-move)@rot.T/(scale*scale)
    return dict(x=float(x),y=float(y),zoom=scale/max(w/sw,h/sh),angle=math.degrees(math.atan2(s,c)),
                source_to_output_scale=scale,upscaled=scale>1+1e-9,
                residual_px=errors.round(3).tolist(),rms_px=round(float(np.sqrt(np.mean(errors**2))),3),
                exposes_edge=bool(np.any(corners< -1e-5) or np.any(corners>[sw+1e-5,sh+1e-5])))


def steady(data, radius=3):
    """Estimate additive screen-space translations for one shot of background tracks."""
    pts = np.asarray(data["track"], dtype=float)
    if pts.ndim == 2:
        pts = pts[:, None, :]
    if (pts.ndim != 3 or not pts.size or pts.shape[-1] != 2
            or not np.isfinite(pts).all()):
        raise ValueError("track 需逐帧填写 [x,y] 或顺序固定的多组 [[x,y],…]，坐标用输出画布像素")
    if type(radius) is not int or radius < 1:
        raise ValueError("--radius 需为正整数")
    n = len(pts)
    times = np.asarray(data.get("times", np.arange(n)), dtype=float)
    if times.shape != (n,) or not np.isfinite(times).all() or np.any(np.diff(times) <= 0):
        raise ValueError("times 需与 track 等长，时间戳严格递增")
    # 每条轨迹分别拟合。首尾用同镜内的单边采样，匀速移动时也不拖慢。
    radius = min(radius, n-1)
    delta = np.zeros((n, 2))
    for i in range(n):
        start = max(0, i-radius)
        end = min(n, i+radius+1)
        if end-start < 3:
            continue
        dt = times[start:end] - times[i]
        dt /= np.max(np.abs(dt))
        weights = radius+1 - np.abs(np.arange(start, end)-i)
        # 局部线性回归在 dt=0 处的截距。相对当前帧计算，直接给出补偿方向。
        k = weights * (1 - dt * ((weights @ dt) / (weights @ (dt*dt))))
        residuals = pts[start:end] - pts[i]
        shift = np.einsum("t,tpc->pc", k/k.sum(), residuals)
        delta[i] = np.median(shift, axis=0)
    return dict(radius=radius, peak_px=round(float(np.linalg.norm(delta, axis=1).max()), 3),
                correction_px=[[i, *xy] for i,xy in enumerate(delta.round(3).tolist())])


if __name__=="__main__":
    parser=argparse.ArgumentParser(description="由底片与标志锚点求取景参数，只输出建议")
    parser.add_argument("points", help="单帧锚点或单镜背景跟踪 JSON")
    parser.add_argument("--steady", action="store_true", help="根据 track 给出镜内逐帧平移增量，不写入工程")
    parser.add_argument("--radius", type=int, help="防抖拟合在当前帧前后各取几帧，默认 3")
    parser.add_argument("--output", help="另存建议 JSON，已有文件不会覆盖。省略时输出到终端")
    args = parser.parse_args()
    if args.radius is not None and not args.steady:
        parser.error("--radius 仅用于 --steady")
    try:
        data = read(args.points)
        result = steady(data, 3 if args.radius is None else args.radius) if args.steady else fit(data)
        report = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        if args.output:
            with open(args.output, "x", encoding="utf-8") as fp:
                print(report, file=fp)
        else:
            print(report)
    except FileExistsError:
        raise SystemExit("建议文件已存在，请更换 --output 文件名") from None
    except (ValueError,TypeError,KeyError,OSError) as exc:
        raise SystemExit(f"无法对位 · {exc}") from exc
