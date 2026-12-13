"""端侧常驻循环的离线实测：2 fps 一直看，只有触发帧才可能上云。

它回答的是这一个问题：

> 把「60 秒抽样看一次」换成「端侧 2 fps 常驻 + 触发式上云」之后，
> 云端调用量涨了多少倍，端侧覆盖时长涨了多少倍？

## 做法

把测试集里的片段**首尾相接**成一条连续流（真实部署是 24 小时连续流，这里用约 100 秒的
活动密集片段当代理），按 2 fps 抽帧，逐帧跑端侧模型，喂给 `EdgeGate` 拿触发决定，
统计上云帧数与推理延迟。

三点必须说在前面，否则数字会被读错：

1. **没有真的调用云端。** `frames_sent_cloud` 是"会被送云的帧数"，不是实际 API 调用；
   要真调用得配 Key，而这里要证明的是成本结构，不是云端准确率。
2. **这条流是活动密集的**（PRS 测试集全是"走跑/进食/趴卧"片段），触发率显著高于真实的
   24 小时家庭画面。所以它是**上界**，不是平均值。
3. **帧差、置信度、状态切换都是端侧自己算的**，不上云。

## 跑法

  python scripts/run_edge_loop.py --budget 6      # 产品默认预算
  python scripts/run_edge_loop.py --budget 1000   # 去掉预算，看"触发有多频繁"
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import edge as eg  # noqa: E402
from evaluate_behaviors import build_model, resolve_ffmpeg  # noqa: E402


def read_manifest(path: Path, exclude: tuple[str, ...]) -> list[dict]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return [row for row in csv.DictReader(handle) if row.get("label") not in exclude]


def read_durations(path: Path) -> dict[str, float]:
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        return {row["clip_id"]: float(row["duration_sec"] or 0) for row in csv.DictReader(handle)}


def extract_frames(ffmpeg: str, video: Path, target: Path, fps: float) -> int:
    """按固定帧率抽帧。已经抽过就直接数文件，不重复解码。"""
    existing = sorted(target.glob("*.jpg")) if target.exists() else []
    if existing:
        return len(existing)
    target.mkdir(parents=True, exist_ok=True)
    import subprocess

    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-y",
        "-i", str(video),
        "-vf", f"fps={fps}", "-q:v", "3",
        str(target / "%04d.jpg"),
    ]
    subprocess.run(command, check=False, capture_output=True)
    return len(sorted(target.glob("*.jpg")))


def frame_difference(current: Path, previous: Path) -> float:
    """两帧的灰度平均绝对差（0–255）。缩到 64×64 再算，够用且快。"""
    from PIL import Image, ImageChops, ImageStat

    with Image.open(current) as now, Image.open(previous) as before:
        left = now.convert("L").resize((64, 64))
        right = before.convert("L").resize((64, 64))
        return float(ImageStat.Stat(ImageChops.difference(left, right)).mean[0])


def build_predictor(model_path: Path):
    """单帧预测器：transform 只构一次，否则延迟里会混进无关开销。"""
    import torch
    from PIL import Image
    from torch import nn
    from torchvision import models, transforms

    bundle = torch.load(model_path, map_location="cpu", weights_only=True)
    classes = bundle["classes"]
    size = int(bundle.get("input_size", 224))
    model = build_model(bundle, nn, models)
    model.load_state_dict(bundle["state_dict"])
    model.eval()
    transform = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(bundle.get("mean", [0.485, 0.456, 0.406]),
                             bundle.get("std", [0.229, 0.224, 0.225])),
    ])

    def predict(image_path: Path):
        with Image.open(image_path) as image:
            tensor = transform(image.convert("RGB")).unsqueeze(0)
        with torch.no_grad():
            probabilities = model(tensor).softmax(1)[0]
        index = int(probabilities.argmax())
        return classes[index], float(probabilities[index])

    return predict, classes, size


def main() -> int:
    parser = argparse.ArgumentParser(description="端侧常驻循环：2fps + 触发式上云")
    parser.add_argument("--manifest", default="data/behavior/splits-prs/test.csv")
    parser.add_argument("--durations", default="data/behavior/raw/prs-group28/dog_behavior_clips.csv")
    parser.add_argument("--video-dir", default="data/behavior/raw/prs-group28/all-clips")
    parser.add_argument("--model", default="models/behavior-prs3-native/model.pt")
    parser.add_argument("--fps", type=float, default=2.0)
    parser.add_argument("--budget", type=int, default=6, help="每分钟最多上云几次")
    parser.add_argument("--heartbeat", type=float, default=30.0)
    parser.add_argument("--frame-diff", type=float, default=6.0)
    parser.add_argument("--low-confidence", type=float, default=0.55)
    parser.add_argument("--frames-dir", default="runs/behavior/edge-loop/frames")
    parser.add_argument("--out", default="")
    parser.add_argument("--post", help="把快照 POST 给后端，例如 http://127.0.0.1:8000")
    parser.add_argument("--exclude", nargs="*", default=["other"])
    args = parser.parse_args()

    ffmpeg = resolve_ffmpeg(None)
    if not ffmpeg:
        raise SystemExit("找不到 ffmpeg：装一个或用 PAWNEWS_FFMPEG 指定")

    rows = read_manifest(Path(args.manifest), tuple(args.exclude))
    durations = read_durations(Path(args.durations))
    predict, classes, size = build_predictor(Path(args.model))

    gate = eg.EdgeGate(eg.TriggerPolicy(
        frame_diff=args.frame_diff,
        low_confidence=args.low_confidence,
        heartbeat=args.heartbeat,
        max_per_minute=args.budget,
    ))
    metrics = eg.EdgeMetrics(model_version=f"{Path(args.model).parent.name}:{size}")
    metrics.frames_in = 0

    offset = 0.0
    previous: Path | None = None
    seen = 0
    for row in rows:
        clip = row["sample_id"]
        video = Path(args.video_dir) / f"{clip}.mp4"
        if not video.exists():
            print(f"[跳过] 缺视频 {video}")
            continue
        frames = sorted((Path(args.frames_dir) / clip).glob("*.jpg"))
        if not frames:
            extract_frames(ffmpeg, video, Path(args.frames_dir) / clip, args.fps)
            frames = sorted((Path(args.frames_dir) / clip).glob("*.jpg"))
        if not frames:
            print(f"[跳过] 抽不到帧 {clip}")
            continue

        for index, image in enumerate(frames):
            at = offset + index / args.fps
            started = time.perf_counter()
            code, confidence = predict(image)
            infer_ms = (time.perf_counter() - started) * 1000
            difference = frame_difference(image, previous) if previous is not None else 255.0
            observation = eg.FrameObservation(
                at=at, code=code, confidence=confidence,
                frame_diff=difference, frame_ref=f"{clip}_{index + 1:04d}",
            )
            metrics.observe(observation, gate.consider(observation), infer_ms)
            previous = image
            seen += 1

        offset += durations.get(clip, len(frames) / args.fps)

    if not seen:
        raise SystemExit("没有可跑的画面")

    snapshot = metrics.snapshot()
    snapshot["classes"] = classes
    snapshot["budget_per_minute"] = args.budget
    snapshot["stream_seconds"] = round(offset, 1)
    snapshot["clips"] = len(rows)
    snapshot["zone_overrides"] = gate.zone_overrides
    snapshot["silence_overrides"] = gate.silence_overrides
    # 现网基线：api.md 写的连续观察 = 每轮 3 帧、识别后等 60 秒 → 3 帧/分钟
    snapshot["baseline_frames_per_minute"] = 3.0
    snapshot["cloud_frames_per_day"] = round(snapshot["cloud_frames_per_minute"] * 1440, 0)
    snapshot["baseline_frames_per_day"] = 3.0 * 1440

    print(f"连续流 {snapshot['stream_seconds']:.0f} 秒 · {snapshot['clips']} 段 · 帧 {snapshot['frames_in']}")
    print(f"端侧 {snapshot['edge_fps']:.1f} fps · 推理 p50 {snapshot['p50_infer_ms']}ms / p95 {snapshot['p95_infer_ms']}ms")
    print(f"上云 {snapshot['frames_sent_cloud']} 帧（{snapshot['cloud_frames_per_minute']:.1f} 帧/分钟）"
          f" · 被预算压掉 {snapshot['suppressed']} 次 · 危险区越权 {snapshot['zone_overrides']} 次"
          f" · 静默越权 {snapshot['silence_overrides']} 次")
    print(f"云端最长静默 {snapshot['max_send_gap_seconds']:.1f} 秒（承诺上限 heartbeat_grace，默认 45 秒）")
    print(f"触发分布：{snapshot['triggers']}")
    print(f"按 24 小时折算：上云约 {snapshot['cloud_frames_per_day']:.0f} 帧/天；"
          f"现网抽样基线 3 帧/分钟 = {snapshot['baseline_frames_per_day']:.0f} 帧/天")

    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"明细：{out}")

    if args.post:
        posted = post_snapshot(args.post, snapshot)
        print(f"已上报 {args.post}：{posted}")
    return 0


def post_snapshot(base: str, snapshot: dict) -> str:
    """上报给后端，让手机打开 /metrics/edge 能看到同一组数字。失败不抛，只回报。"""
    import urllib.error
    import urllib.request

    def call(path: str, body: dict | None = None) -> dict:
        payload = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(
            base.rstrip("/") + "/api/v1" + path,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST" if body is not None else "GET",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            return json.loads(response.read().decode("utf-8"))

    try:
        token = ((call("/auth/demo-login", {}) or {}).get("data") or {}).get("access_token", "")
        if not token:
            return "演示登录失败，未上报"
        request = urllib.request.Request(
            base.rstrip("/") + "/api/v1/metrics/edge",
            data=json.dumps(snapshot).encode(),
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {token}"},
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=10) as response:
            result = json.loads(response.read().decode("utf-8"))
        return "ok" if result.get("code") == 0 else str(result.get("message"))
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        return f"未上报（{error}）"


if __name__ == "__main__":
    raise SystemExit(main())
