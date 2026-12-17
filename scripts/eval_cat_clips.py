"""批量评估"自家猫"素材：对一组带标签的片段跑边车同一套模型，输出门控决策统计。

用法：
    python scripts/eval_cat_clips.py --dir <素材根目录> [--max-frames 8] [--fps 2]

目录结构（**标签就是子目录名**，需要你自己看视频标注）：
    <根目录>/grooming/*.mp4    舔毛
    <根目录>/eating/*.mp4      进食（最好有碗）
    <根目录>/active/*.mp4      活动
    <根目录>/resting/*.mp4     休息
    <根目录>/none/*.mp4        画面里没有猫

为什么要有这个脚本：`edge_runner.py` 一次跑一段；真正的验收需要"10-20 段、每段按标签汇总"。
这里把决策逻辑（`edge_runner` 与 `behavior_veto` 同一套）应用到整批，输出每段的决策分布。

决策分类（逐帧）：
    post            会提交为产品事件
    no_container    判成 eating 但没有容器 → 门控拒绝（不打扰）
    no_animal       没检测到猫 → no_animal（不打扰）
    experimental    模型判成 grooming/resting → 仅实验标签，不作为产品事件
"""
from __future__ import annotations

import argparse
import csv
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))
sys.path.insert(0, str(ROOT / "scripts"))

from evaluate_behaviors import resolve_ffmpeg  # noqa: E402
from edge_runner import (  # noqa: E402
    event_behavior,
    ffmpeg_frames,
    load_models,
    product_behavior_if_cat_detected,
)
from app import behavior_veto  # noqa: E402

LABELS = ("grooming", "eating", "active", "resting", "none")
SOURCE_LICENSES = {
    "pexels": "Pexels License; page/source URL must be retained per clip",
    "coverr": "Coverr license; verify the individual asset and current license terms before reuse",
    "mixkit": "Mixkit license; verify the individual asset and current license terms before reuse",
}


def classify(behavior: str, confidence: float, has_cat: bool, has_container: bool,
             threshold: float) -> str:
    """逐帧决策，与边车/后端门控同口径。"""
    if not has_cat:
        return "no_animal"
    if behavior not in ("active", "eating"):
        return "experimental"
    if behavior == "eating" and not has_container and confidence < threshold:
        return "no_container"
    return "post"


def simulate_submits(frames, threshold: float) -> int:
    """按边车的状态机模拟"会提交几次"。

    帧级 post 计数是**上界**：边车只在行为状态开始变化、或 eating 被拒后首次看到容器时提交；
    同一状态持续的后续帧不重复提交。所以舔毛片里"有 1 帧置信度 >= 0.7"不会真的建事件。
    """
    last_behavior = None
    last_submitted = None
    rejected_without_container = False
    submits = 0
    for behavior, confidence, has_cat, has_container in frames:
        product = product_behavior_if_cat_detected(behavior, has_cat)
        if product != last_behavior:
            last_submitted = None
            rejected_without_container = False
        should_send = (product is not None and product != last_submitted) or (
            product == "eating" and rejected_without_container and has_container
        )
        if not should_send:
            continue
        decision = classify(behavior, confidence, has_cat, has_container, threshold)
        if decision == "post":
            submits += 1
            rejected_without_container = False
        else:
            # 被门控/无猫挡住：记下"没容器被拒"，供后续出现容器时重试
            rejected_without_container = decision == "no_container"
        if product is not None:
            last_submitted = product
            last_behavior = product
    return submits


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dir", type=Path, required=True, help="素材根目录（子目录名=标签）")
    parser.add_argument("--model", type=Path, default=ROOT / "models/behavior-cat4-cpu/model.pt")
    parser.add_argument("--fps", type=float, default=2.0)
    parser.add_argument("--max-frames", type=int, default=8)
    parser.add_argument("--threshold", type=float, default=behavior_veto.configured_threshold())
    parser.add_argument("--manifest", type=Path, help="可选素材清单 CSV，输出中记录来源和许可字段")
    args = parser.parse_args()

    if not args.dir.is_dir():
        parser.error(f"素材目录不存在：{args.dir}")
    if not math.isfinite(args.fps) or args.fps <= 0:
        parser.error("fps 必须是大于 0 的有限数")
    if args.max_frames < 0:
        parser.error("max-frames 不能小于 0")
    if not math.isfinite(args.threshold) or not 0 <= args.threshold <= 1:
        parser.error("threshold 必须在 0 到 1 之间")
    if not args.model.is_file():
        parser.error(f"猫模型文件不存在：{args.model}")

    infer = load_models(args.model, 0.35)
    ffmpeg = resolve_ffmpeg(None)
    if not ffmpeg:
        parser.error("找不到 ffmpeg，请安装桌面依赖或设置 PAWNEWS_FFMPEG")

    rows = []
    source_rows = {}
    if args.manifest:
        with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
            source_rows = {row.get("sample_id", ""): row for row in csv.DictReader(handle)}
    for label in LABELS:
        folder = args.dir / label
        if not folder.is_dir():
            continue
        for clip in sorted(folder.glob("*.mp4")):
            frames = []
            for index, frame in enumerate(ffmpeg_frames(str(clip), ffmpeg, args.fps)):
                if args.max_frames and index >= args.max_frames:
                    break
                frames.append(infer(frame))
            decisions = Counter(classify(*f, args.threshold) for f in frames)
            submits = simulate_submits(frames, args.threshold)
            source = source_rows.get(clip.stem, {})
            rows.append((label, clip.name, decisions, submits, source))
            detail = ", ".join(f"{k}:{v}" for k, v in sorted(decisions.items()))
            if source:
                detail += f"  来源={source.get('source_url', '')}  许可={source.get('license', '')}  复核={source.get('reviewed', '')}"
            print(f"{label:<9} {clip.name:<28} {detail}  会建事件={submits}")

    if not rows:
        print("没有找到素材：请在 <目录>/{grooming,eating,active,resting,none}/ 放 mp4 并重试")
        return 1

    print(f"\n按标签汇总（阈值 {args.threshold}，会建事件=状态机模拟）：")
    print(f"{'标签':<10}{'片段':>4}{'post帧':>7}{'no_container':>13}{'no_animal':>10}"
          f"{'experimental':>13}{'会建事件':>9}")
    by_label: dict[str, list[tuple[Counter, int]]] = defaultdict(list)
    for label, _name, decisions, submits, _source in rows:
        by_label[label].append((decisions, submits))
    for label in LABELS:
        items = by_label.get(label)
        if not items:
            continue
        post = sum(d["post"] for d, _ in items)
        no_container = sum(d["no_container"] for d, _ in items)
        no_animal = sum(d["no_animal"] for d, _ in items)
        experimental = sum(d["experimental"] for d, _ in items)
        submits = sum(s for _, s in items)
        print(f"{label:<10}{len(items):>4}{post:>7}{no_container:>13}{no_animal:>10}"
              f"{experimental:>13}{submits:>9}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
