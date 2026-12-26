"""Find candidate unstable patches in a local video. Writes diagnostics, never edits input."""
import argparse
import csv
import json
from pathlib import Path

import cv2 as cv
import numpy as np


def hard_cut(a, b):
    # An affine exposure change can have a large raw difference but similar structure.
    x, y = [cv.resize(im, (64, 36), interpolation=cv.INTER_AREA).astype("f") for im in (a, b)]
    diff = np.abs(x - y)
    if diff.mean() < 19 or (diff > 12).mean() < .45:
        return False
    x -= x.mean()
    y -= y.mean()
    std = float(x.std() * y.std())
    return (float((x * y).mean()) / std < .25) if std > 1 else diff.mean() > 55


def project(image, fwd, back, grid):
    x, y = grid[0] + fwd[..., 0], grid[1] + fwd[..., 1]
    h, w = image.shape
    # Only trust a surface if the round trip lands within half a proxy pixel.
    error = np.square(fwd + cv.remap(back, x, y, cv.INTER_LINEAR)).sum(axis=2)
    valid = (error < .25) & (x > 4) & (y > 4) & (x < w - 5) & (y < h - 5)
    mask = cv.erode(valid.astype("uint8"), np.ones((5, 5), "uint8")).astype(bool)
    return cv.remap(image, x, y, cv.INTER_LINEAR), mask


def measure(left, middle, right, prev_flow, next_flow, grid, original):
    a, ma = project(left, prev_flow[1], prev_flow[0], grid)
    b, mb = project(right, next_flow[0], next_flow[1], grid)
    kernel = np.ones((5, 5), "uint8")
    span = cv.dilate(middle, kernel) - cv.erode(middle, kernel)
    mask = ma & mb & (middle > 12) & (middle < 242) & (span < 82)
    flat, edge = mask & (span < 16), mask & (span >= 40)
    residual = middle - (a + b) * .5
    absolute = np.abs(residual)

    def mae(zone):
        return round(float(absolute[zone].mean()), 4) if zone.sum() >= 100 else None

    def box(arr):
        return cv.boxFilter(arr.astype("f"), -1, (19, 19), borderType=cv.BORDER_CONSTANT)

    # Find a coherent change, not the brightest single pixel.
    fraction = box(flat)
    change = np.abs(box(residual * flat)) / np.maximum(.01, fraction)
    change[fraction < .65] = -1
    _, peak, _, (x, y) = cv.minMaxLoc(change)
    w, h = original
    row = dict(coverage=round(float(mask.mean()), 5), flat_fraction=round(float(flat.mean()), 5),
               edge_fraction=round(float(edge.mean()), 5), flat_mae=mae(flat), edge_mae=mae(edge),
               patch_peak=None, x=None, y=None)
    if peak > 0:
        row.update(patch_peak=round(peak, 4), x=int((x + .5) * w / mask.shape[1]),
                   y=int((y + .5) * h / mask.shape[0]))
    elif peak == 0:
        row["patch_peak"] = 0.
    return row, (a, middle, b), (x, y)


def skip_range(value):
    try:
        lo, hi = map(int, value.split("-"))
        if 1 <= lo <= hi:
            return lo, hi
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("请用起止帧号，例如 101-150。")


def run(args):
    if not args.video.is_file():
        raise ValueError("只接受本地视频文件。")
    if args.out.exists():
        raise ValueError("输出目录已存在。请换一个目录名，保留之前的报告。")
    if args.width < 64 or any(c < 1 for c in args.cuts):
        raise ValueError("分析宽度至少 64 像素，帧号从 1 开始。")
    cv.setNumThreads(1)
    cv.ocl.setUseOpenCL(False)
    opts = [cv.CAP_PROP_N_THREADS, 1] if hasattr(cv, "CAP_PROP_N_THREADS") else []
    cap = cv.VideoCapture(str(args.video), cv.CAP_FFMPEG, opts)
    if not cap.isOpened():
        cap = cv.VideoCapture(str(args.video))
    if not cap.isOpened():
        raise ValueError("无法打开输入，请检查视频编码或改用本地 H.264 副本。")
    fps = cap.get(cv.CAP_PROP_FPS)
    total = int(cap.get(cv.CAP_PROP_FRAME_COUNT))
    flow = cv.DISOpticalFlow_create(cv.DISOPTICAL_FLOW_PRESET_FAST)
    flow.setFinestScale(1)
    idx = 0
    previous = pair = None
    rows, auto, shots = [], [], 0
    best = 0.
    try:
        while True:
            ok, image = cap.read()
            if not ok:
                break
            idx += 1
            if idx == 1:
                h, w = image.shape[:2]
                width = min(w, args.width)
                height = round(width * h / w)
                if min(height, width) < 32:
                    raise ValueError("图像过窄，请增大 --width 或换一段较大的视频。")
                y, x = np.indices((height, width), dtype="f")
                grid = (x, y)
            if image.shape[:2] != (h, w):
                raise ValueError("检测到帧尺寸改变。请按固定尺寸分段处理。")
            if any(lo <= idx <= hi for lo, hi in args.skip):
                previous = pair = None
                continue
            gray = cv.cvtColor(cv.resize(image, (width, height), interpolation=cv.INTER_AREA),
                               cv.COLOR_BGR2GRAY)
            now = cv.GaussianBlur(gray.astype("f"), (5, 5), .825)
            if idx in args.cuts:
                previous = pair = None
            elif previous is not None and not args.no_auto_cuts and hard_cut(previous, gray):
                auto.append(idx)
                previous = pair = None
            if previous is None:
                shots += 1
            else:
                next_pair = (flow.calc(previous, gray, None), flow.calc(gray, previous, None))
                if pair is not None:
                    row, panels, center = measure(left, middle, now, pair, next_pair, grid, (w, h))
                    rows.append(dict(frame=idx - 1, segment=shots, **row))
                    if (row["patch_peak"] or 0) > best:
                        best = row["patch_peak"]
                        panel = np.hstack(panels).clip(0, 255).astype("uint8")
                        preview = cv.cvtColor(panel, cv.COLOR_GRAY2BGR)
                        for i in range(3):
                            cx, cy = center[0] + i * width, center[1]
                            cv.rectangle(preview, (cx-10, cy-10), (cx+10, cy+10), (0, 180, 255), 1)
                pair = next_pair
                left = middle
            middle, previous = now, gray
    finally:
        cap.release()
    if not rows:
        raise ValueError("没有可用的连续三帧。请检查解码、切点或排除区间。")

    def stats(key):
        vals = [r[key] for r in rows if r[key] is not None]
        return {"frames": len(vals), "mean": round(float(np.mean(vals)), 4) if vals else None}

    candidates = sorted((r for r in rows if r["patch_peak"]), key=lambda r: -r["patch_peak"])
    summary = dict(decoded=idx, container_frame_hint=total, fps_hint=fps if np.isfinite(fps) and fps > 0 else None,
                   source_wh=[w, h], analysis_wh=[width, height], auto_cuts=auto, manual_cuts=args.cuts,
                   auto_enabled=not args.no_auto_cuts, skip=args.skip, center_frames=len(rows),
                   coverage=stats("coverage"), flat=stats("flat_mae"), edge=stats("edge_mae"),
                   strongest=candidates[:5])
    args.out.mkdir(parents=True, exist_ok=False)
    with (args.out / "frames.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    if best > 0 and not cv.imwrite(str(args.out / "peak.png"), preview):
        raise ValueError("写入预览失败，请检查输出目录。")
    (args.out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                           encoding="utf-8")
    if total > 0 and total != idx:
        print("提示：实际解码帧数与容器标注不一致，请核对完整性。")
    if summary["flat"]["frames"] == 0:
        print("提示：没有足够的可信平坦区，不要把空值当成零闪烁。")
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="用双向光流对齐三帧，定位局部亮度波动。只读取输入文件。")
    parser.add_argument("video", type=Path)
    parser.add_argument("--out", required=True, type=Path, help="新建报告目录")
    parser.add_argument("--width", type=int, default=640, help="分析宽度，默认 640，不放大")
    parser.add_argument("--cuts", type=int, nargs="+", default=[], help="每个新镜头的第一帧，从 1 开始")
    parser.add_argument("--no-auto-cuts", action="store_true", help="关闭明显硬切检测")
    parser.add_argument("--skip", nargs="+", type=skip_range, default=[], help="排除闭区间，如 71-95")
    try:
        run(parser.parse_args())
    except (ValueError, cv.error, OSError) as error:
        parser.error(str(error))
