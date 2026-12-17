"""实验性端侧边车：本机抽帧、猫行为分类、容器检测，并可提交结构化事件。

用法：
  python scripts/edge_runner.py --source video.mp4                 # 只推理，不写事件
  python scripts/edge_runner.py --source rtsp://... --post         # 实际提交事件

实验模型只提供 active/eating/resting/grooming。当前产品行为码只自动接收
active/eating，因此 resting 与 grooming 只记录预测，不会提交为产品事件。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Iterator

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from app import behavior_veto  # noqa: E402
from evaluate_behaviors import build_model, resolve_ffmpeg  # noqa: E402

PRODUCT_BEHAVIOR = {"active": "active", "eating": "eating"}
EXPERIMENTAL_LABELS = {"grooming", "resting"}
BOWL_CLASSES = {"bowl", "cup"}
ANIMAL_CLASSES = {"cat"}
MIN_ANIMAL_BOWL_IOU = 0.02


def intersection_over_union(left: list[float], right: list[float]) -> float:
    left_x1, left_y1, left_x2, left_y2 = left
    right_x1, right_y1, right_x2, right_y2 = right
    x1, y1 = max(left_x1, right_x1), max(left_y1, right_y1)
    x2, y2 = min(left_x2, right_x2), min(left_y2, right_y2)
    intersection = max(0.0, x2 - x1) * max(0.0, y2 - y1)
    if not intersection:
        return 0.0
    left_area = max(0.0, left_x2 - left_x1) * max(0.0, left_y2 - left_y1)
    right_area = max(0.0, right_x2 - right_x1) * max(0.0, right_y2 - right_y1)
    return intersection / max(1e-6, left_area + right_area - intersection)


def event_behavior(model_behavior: str) -> str | None:
    """Return only labels that have a supported product behavior code."""
    return PRODUCT_BEHAVIOR.get(model_behavior)


def product_behavior_if_cat_detected(model_behavior: str, has_cat: bool) -> str | None:
    """Fail closed for automatic behavior events when the detector sees no cat."""
    return event_behavior(model_behavior) if has_cat else None


def should_submit(behavior: str | None, last_submitted: str | None, *, rearm: bool = False) -> bool:
    """Submit once per behavior episode. A neutral frame rearms the same class."""
    return behavior is not None and (behavior != last_submitted or rearm)


class EpisodeGate:
    """Require temporal evidence before an event and suppress brief class flicker."""

    def __init__(self, *, min_frames: int = 3, gap_frames: int = 1):
        self.min_frames = max(1, int(min_frames))
        self.gap_frames = max(0, int(gap_frames))
        self.candidate: str | None = None
        self.candidate_frames = 0
        self.gap = 0
        self.current: str | None = None
        self.last_submitted: str | None = None
        self.last_finished: str | None = None
        self.retry_pending: str | None = None

    def observe(self, behavior: str | None) -> str | None:
        if behavior is None:
            if self.current is not None:
                self.gap += 1
                if self.gap > self.gap_frames:
                    self.last_finished = self.current
                    self.current = None
                    self.gap = 0
                    self.last_submitted = None
            return None

        if behavior == self.current:
            self.gap = 0
            self.candidate = None
            self.candidate_frames = 0
            if self.retry_pending == behavior:
                self.retry_pending = None
                self.last_submitted = behavior
                return behavior
            return None

        if behavior == self.candidate:
            self.candidate_frames += 1
        else:
            self.candidate = behavior
            self.candidate_frames = 1

        if self.candidate_frames < self.min_frames:
            return None

        previous = self.current
        self.current = behavior
        self.gap = 0
        self.candidate = None
        self.candidate_frames = 0
        if previous is not None and previous != behavior:
            self.last_finished = previous
        if behavior == self.last_submitted:
            return None
        self.last_submitted = behavior
        return behavior

    def finish(self) -> None:
        if self.current is not None:
            self.last_finished = self.current
        self.current = None
        self.gap = 0
        self.candidate = None
        self.candidate_frames = 0

    def rearm_after_rejection(self, behavior: str) -> None:
        if self.last_submitted == behavior:
            self.last_submitted = None
            self.retry_pending = behavior


def load_models(model_path: Path, detector_min_score: float):
    import torch
    from PIL import Image
    from torch import nn
    from torchvision import models, transforms
    from torchvision.models.detection import (
        FasterRCNN_MobileNet_V3_Large_320_FPN_Weights,
        fasterrcnn_mobilenet_v3_large_320_fpn,
    )
    from torchvision.transforms import functional as TF

    bundle = torch.load(model_path, map_location="cpu", weights_only=True)
    classes = bundle["classes"]
    size = int(bundle.get("input_size", 224))
    mean = bundle.get("mean", [0.485, 0.456, 0.406])
    std = bundle.get("std", [0.229, 0.224, 0.225])
    classifier = build_model(bundle, nn, models)
    classifier.load_state_dict(bundle["state_dict"])
    classifier.eval()
    classifier_transform = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])

    detector_weights = FasterRCNN_MobileNet_V3_Large_320_FPN_Weights.DEFAULT
    detector = fasterrcnn_mobilenet_v3_large_320_fpn(weights=detector_weights).eval()
    category_names = detector_weights.meta["categories"]

    def infer(frame_path: Path) -> tuple[str, float, bool, bool]:
        with Image.open(frame_path) as source_image:
            image = source_image.convert("RGB")
            classifier_input = classifier_transform(image).unsqueeze(0)
            detector_input = TF.pil_to_tensor(image).float().div(255.0)
        with torch.inference_mode():
            probabilities = classifier(classifier_input).softmax(dim=1)[0]
            detection = detector([detector_input])[0]

        best = int(probabilities.argmax())
        behavior = str(classes[best])
        confidence = float(probabilities[best])
        animal_boxes: list[list[float]] = []
        bowl_boxes: list[list[float]] = []
        for box, label, score in zip(
            detection["boxes"].tolist(),
            detection["labels"].tolist(),
            detection["scores"].tolist(),
        ):
            if score < detector_min_score or label >= len(category_names):
                continue
            category = category_names[label]
            if category in ANIMAL_CLASSES:
                animal_boxes.append(box)
            elif category in BOWL_CLASSES:
                bowl_boxes.append(box)
        container_near_animal = any(
            intersection_over_union(animal_box, bowl_box) >= MIN_ANIMAL_BOWL_IOU
            for animal_box in animal_boxes
            for bowl_box in bowl_boxes
        )
        return behavior, confidence, bool(animal_boxes), container_near_animal

    return infer


def ffmpeg_frames(source: str, ffmpeg: str, fps: float) -> Iterator[Path]:
    """Yield complete JPEG frames as ffmpeg creates them, including live RTSP input."""
    with tempfile.TemporaryDirectory(prefix="pawnews-edge-") as temp_dir:
        frame_dir = Path(temp_dir)
        frame_pattern = str(frame_dir / "%08d.jpg")
        command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y"]
        command += ["-i", source, "-vf", f"fps={fps}", "-q:v", "3", frame_pattern]
        process = subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        next_number = 1
        try:
            while True:
                frame = frame_dir / f"{next_number:08d}.jpg"
                if frame.exists():
                    first_size = frame.stat().st_size
                    time.sleep(0.05)
                    if frame.exists() and frame.stat().st_size == first_size:
                        yield frame
                        next_number += 1
                        continue
                if process.poll() is not None and not frame.exists():
                    break
                time.sleep(0.05)
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
        if process.returncode not in (0, None):
            raise RuntimeError(f"ffmpeg 退出，状态码 {process.returncode}。请检查输入地址与编码。")


def api_call(base_url: str, path: str, token: str | None = None, body: dict | None = None) -> dict:
    data = None if body is None else json.dumps(body).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(
        base_url.rstrip("/") + "/api/v1" + path,
        data=data,
        headers=headers,
        method="POST" if body is not None else "GET",
    )
    with urllib.request.urlopen(request, timeout=15) as response:
        return json.loads(response.read().decode("utf-8"))


def acquire_token(base_url: str) -> str:
    result = api_call(base_url, "/auth/demo-login", body={})
    token = ((result.get("data") or {}).get("access_token"))
    if result.get("code") != 0 or not token:
        raise RuntimeError(f"后端演示登录失败：{result.get('message', '无 token')}")
    return token


def main() -> int:
    parser = argparse.ArgumentParser(description="实验性 Python 端侧推理边车")
    parser.add_argument("--source", required=True, help="本地视频文件或 RTSP/HTTP 视频流")
    parser.add_argument("--api", default="http://127.0.0.1:8000")
    parser.add_argument("--fps", type=float, default=2.0)
    parser.add_argument("--model", type=Path, default=ROOT / "models/behavior-cat4-cpu/model.pt")
    parser.add_argument("--detector-min-score", type=float, default=0.35)
    parser.add_argument("--max-frames", type=int, default=0, help="测试时限制帧数，0 表示不限制")
    parser.add_argument("--min-episode-frames", type=int, default=3,
                        help="提交事件前同一行为至少连续出现的采样帧数，默认 3 帧")
    parser.add_argument("--gap-frames", type=int, default=1,
                        help="行为片段内允许的短暂拒识帧数，默认 1 帧")
    parser.add_argument("--allow-experimental-events", action="store_true",
                        help="允许上报舔毛/休息实验结果；仅限内部验证，默认关闭")
    parser.add_argument("--post", action="store_true", help="提交事件到后端，默认只推理并输出")
    args = parser.parse_args()
    if (args.fps <= 0 or not 0 <= args.detector_min_score <= 1
            or args.min_episode_frames < 1 or args.gap_frames < 0):
        parser.error("fps 必须大于 0，检测置信度需在 0 到 1 之间，最短片段至少 1 帧，gap 帧不能为负数")
    if not args.model.is_file():
        parser.error(f"猫模型文件不存在：{args.model}")
    ffmpeg = resolve_ffmpeg(None)
    if not ffmpeg:
        parser.error("找不到 ffmpeg，请安装桌面依赖或设置 PAWNEWS_FFMPEG")

    print(f"加载分类器 {args.model}")
    print("加载 COCO Faster R-CNN（首次运行可能需要下载 torchvision 权重）")
    infer = load_models(args.model, args.detector_min_score)
    token = acquire_token(args.api) if args.post else None
    source_kind = "rtsp" if args.source.lower().startswith(("rtsp://", "rtsps://")) else "video"
    if token:
        status = api_call(args.api, "/ai/status", token=token)
        veto = ((status.get("data") or {}).get("behavior_veto") or {})
        print(f"后端食盆门控阈值 {veto.get('threshold', '未知')} · {veto.get('rule', '')}")
        sources = api_call(args.api, "/media/sources", token=token)
        available = {item.get("source") for item in (sources.get("data") or {}).get("items", [])}
        if source_kind not in available:
            parser.error(f"后端尚未启用来源 {source_kind}。若该来源已停用，可重置演示数据后重试；重置会恢复账号初始状态")
    elif os.getenv(behavior_veto.THRESHOLD_ENV):
        print(f"本地预览门控阈值 {behavior_veto.configured_threshold()}（提交时以服务端配置为准）")

    gate = EpisodeGate(min_frames=args.min_episode_frames, gap_frames=args.gap_frames)
    rejected_without_container = False
    processed = 0
    for frame_path in ffmpeg_frames(args.source, ffmpeg, args.fps):
        behavior, confidence, has_cat, has_container = infer(frame_path)
        product_behavior = product_behavior_if_cat_detected(behavior, has_cat)
        candidate = product_behavior
        if args.allow_experimental_events and behavior in EXPERIMENTAL_LABELS and has_cat:
            candidate = behavior
        if candidate == "eating" and not has_container and confidence < behavior_veto.configured_threshold():
            candidate = None
        if rejected_without_container and candidate == "eating" and not has_container:
            candidate = None
        if not has_cat:
            candidate = None
        submitted_behavior = gate.observe(candidate)
        should_send = submitted_behavior is not None or (
            candidate == "eating" and rejected_without_container and has_container
            and gate.current == "eating" and gate.last_submitted is None
        )
        if product_behavior != "eating" or candidate != "eating":
            rejected_without_container = False
        decision = "状态持续，跳过重复提交"
        if not has_cat:
            decision = "no_animal，跳过提交"
        elif behavior in EXPERIMENTAL_LABELS:
            decision = (f"{behavior}（实验观察），默认不提交照护事件" if not args.allow_experimental_events
                        else f"{behavior}（实验提交）")
        elif product_behavior is None:
            decision = "当前类别不支持自动事件，不提交"

        if candidate == "eating" and not has_container and confidence < behavior_veto.configured_threshold():
            decision = "no_container，等待后续画面复核"
            rejected_without_container = True

        if should_send:
            rejected_without_container = False
            event_behavior = submitted_behavior or "eating"
            payload = {
                "origin": "edge",
                "source": source_kind,
                "hint": event_behavior,
                "confidence": confidence,
                "has_cat": has_cat,
                "has_container": has_container,
                "experimental": behavior in EXPERIMENTAL_LABELS,
            }
            if token:
                try:
                    response = api_call(args.api, "/events/detect", token=token, body=payload)
                    data = response.get("data") or {}
                    decision = f"HTTP 业务码 {response.get('code')} · {data.get('reason', response.get('message', ''))}"
                    if data.get("experimental"):
                        decision = f"实验观察已接收（未写入记录） · {data.get('reason', '')}"
                    rejected_without_container = response.get("code") == 4100 and data.get("reason") == "no_container"
                    if data.get("experimental"):
                        rejected_without_container = False
                    elif rejected_without_container:
                        gate.rearm_after_rejection("eating")
                    elif response.get("code") != 0:
                        gate.rearm_after_rejection(event_behavior)
                except (urllib.error.URLError, TimeoutError, OSError) as error:
                    decision = f"提交失败：{error}"
                    gate.rearm_after_rejection(event_behavior)
            else:
                decision = "dry-run，未提交"

        print(
            f"帧 {processed + 1:05d} · {behavior} {confidence:.3f} · "
            f"检测到猫={has_cat} · 邻近容器={has_container} · {decision}"
        )
        processed += 1
        if args.max_frames and processed >= args.max_frames:
            break

    if not processed:
        print("没有从输入中抽取到画面")
        return 1
    gate.finish()
    print(f"完成：处理 {processed} 帧")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
