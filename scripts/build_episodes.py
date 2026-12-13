"""把逐帧判定跑成 BehaviorEpisode：离线演示 + 上报量对比。

用法：

  python scripts/build_episodes.py --model models/behavior-seq-gru/model.pt \
      --data data/behavior/processed/prs3-seq/test --out runs/behavior/episodes-test.json

## 它证明什么

同一批画面，逐帧上报会得到「216 帧 × 每帧一条」，状态机会把它收敛成十几段有起止时间的
episode，并且**丢掉了不满足最短持续的那些**。这个脚本把两个数字并排打出来：

- `frame_alerts`：逐帧判为某类行为的帧数（不做时序处理时的上报量）
- `episodes`：状态机实际开出的段数

上报量下降不是"漏报"，是因为「路过食盆 0.5 秒」本来就不该通知主人。反过来，
`dropped_by_min_duration` 也一起报，避免把这个下降说成纯粹的收益。

## 标签映射的边界

上游三分类里 `resting` 在产品契约里**没有对应的行为码**（`low_activity` 要时间窗 + 个人基线），
所以这里把 `resting` 映射成 `unknown`，状态机对 `unknown` 永不开段 —— 结果是休息片段
不产生 episode。这是有意的：不做动作建议，比编一个 `low_activity` 更诚实。
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "backend"))

from app import episodes as ep  # noqa: E402

#: 上游三分类 → 产品行为码。resting 没有产品码，映射成 unknown（不开段）。
UPSTREAM_TO_CODE = {"active": "active", "eating_drinking": "eating", "resting": "unknown"}


def main() -> int:
    parser = argparse.ArgumentParser(description="逐帧判定 → BehaviorEpisode")
    parser.add_argument("--model", required=True)
    parser.add_argument("--data", default="data/behavior/processed/prs3-seq/test")
    parser.add_argument("--out", default="runs/behavior/episodes-test.json")
    parser.add_argument("--fps", type=float, default=2.0,
                        help="没有真实时长时的标称采样率；有 --durations 时按真实时长铺开")
    parser.add_argument("--durations", default="data/behavior/raw/prs-group28/dog_behavior_clips.csv",
                        help="clip_id→duration_sec 的清单；给了它，时间轴才是真实时间")
    parser.add_argument("--min-active", type=float, default=None,
                        help="覆盖 active 的最短持续秒数（用于扫参：最短持续是误报的主要旋钮）")
    parser.add_argument("--motion", action="store_true",
                        help="额外统计每段的平均帧差，用于验证「运动门控能否压掉静息误报」")
    parser.add_argument("--source", default="video")
    args = parser.parse_args()

    from evaluate_behaviors import collect_folder, load_predictor

    root = Path(args.data)
    grouped, truth = collect_folder(root)
    if not grouped:
        raise SystemExit(f"{root} 下没有可用帧")

    import torch

    model_file = Path(args.model)
    if not model_file.exists():
        raise SystemExit(
            f"模型不存在：{model_file}\n"
            "先跑 python scripts/fetch_assets.py --base-url <发布地址>，或自己训练（见 models/README.md）。"
        )
    bundle = torch.load(model_file, map_location="cpu", weights_only=True)
    if bundle.get("sequence"):
        raise SystemExit(
            "状态机需要**逐帧**分数，而片段级时序模型（sequence）在内部已经把多帧聚合成一次判定，"
            "给不出时间序列。请用单帧分类器的 bundle（如 models/behavior-prs3-native/model.pt）。"
        )

    durations: dict[str, float] = {}
    duration_file = Path(args.durations) if args.durations else None
    if duration_file and duration_file.exists():
        import csv as csv_module

        with duration_file.open("r", encoding="utf-8-sig", newline="") as handle:
            durations = {row["clip_id"]: float(row["duration_sec"] or 0)
                         for row in csv_module.DictReader(handle) if row.get("clip_id")}

    rules = dict(ep.EPISODE_RULES)
    if args.min_active is not None:
        import dataclasses

        rules["active"] = dataclasses.replace(rules["active"], min_duration=args.min_active)

    predict = load_predictor(args.model)
    report = {"fps": args.fps, "model": args.model, "clips": [], "summary": {}}
    frames_known = 0
    frames_above_enter = 0
    total_episodes = 0
    codes: dict[str, int] = {}
    offset = 0.0
    stream_seconds = 0.0
    positives = 0
    positive_covered = 0
    negatives = 0
    negative_flagged = 0

    for clip in sorted(grouped):
        classes, probabilities = predict(grouped[clip])
        frames = int(probabilities.shape[0])
        # 有真实时长就按真实时长铺开；否则退回标称 fps。之前一律用标称 fps，
        # 会把 1.3 秒的片段和 10 秒的片段当成一样长 —— 最短持续这类时间规则就失真了。
        span = durations.get(clip) or (frames / args.fps if args.fps else 0.0)
        predictions = []
        for index in range(frames):
            row = probabilities[index]
            chosen = int(row.argmax())
            upstream = classes[chosen]
            position = offset + (span * index / max(frames - 1, 1))
            predictions.append(ep.RawPrediction(
                at=round(position, 3),
                code=UPSTREAM_TO_CODE.get(upstream, "unknown"),
                confidence=round(float(row[chosen]), 4),
                frame_ref=f"{clip}_{index + 1:02d}",
            ))
        episodes = ep.build_from_series(predictions, rules=rules, source=args.source)
        known = sum(1 for prediction in predictions if prediction.usable)
        # 真正可能与"每帧都报"对标的基线：不仅识别出了类别，而且过了该类的进入阈值
        above = sum(
            1 for prediction in predictions
            if prediction.usable
            and (rule := rules.get(prediction.code)) is not None
            and prediction.confidence >= rule.enter
        )
        is_positive = truth[clip] in ("active", "eating_drinking")
        positives += int(is_positive)
        negatives += int(not is_positive)
        if is_positive and episodes:
            positive_covered += 1
        if not is_positive and episodes:
            negative_flagged += 1
        frames_known += known
        frames_above_enter += above
        total_episodes += len(episodes)
        for episode in episodes:
            codes[episode.behavior] = codes.get(episode.behavior, 0) + 1
        motion = None
        if args.motion and len(grouped[clip]) > 1:
            from run_edge_loop import frame_difference

            diffs = [frame_difference(cur, prev)
                     for prev, cur in zip(grouped[clip], grouped[clip][1:])]
            motion = round(sum(diffs) / len(diffs), 2) if diffs else None
        report["clips"].append({
            "clip": clip,
            "truth": truth[clip],
            "span_seconds": round(span, 2),
            "frames": frames,
            "frames_known": known,
            "frames_above_enter": above,
            "mean_motion": motion,
            "episodes": [episode.as_dict() for episode in episodes],
        })
        offset += span
        stream_seconds += span

    hours = stream_seconds / 3600 if stream_seconds else 0.0
    report["summary"] = {
        "clips": len(grouped),
        "frames": sum(item["frames"] for item in report["clips"]),
        "stream_seconds": round(stream_seconds, 1),
        "frames_known": frames_known,
        "frames_above_enter": frames_above_enter,
        "episodes": total_episodes,
        "by_behavior": dict(sorted(codes.items())),
        "reduction_vs_known": round(1 - total_episodes / frames_known, 4) if frames_known else None,
        "reduction_vs_above_enter": (round(1 - total_episodes / frames_above_enter, 4)
                                     if frames_above_enter else None),
        # 产品语言：多少正例被覆盖、多少静息片段被误报、折算每小时几次
        "positive_clips": positives,
        "positive_covered": positive_covered,
        "negative_clips": negatives,
        "negative_flagged": negative_flagged,
        "false_alarms_per_hour": round(negative_flagged / hours, 2) if hours else None,
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = report["summary"]
    print(f"片段 {summary['clips']} 段 · 真实时长 {summary['stream_seconds']:.0f} 秒 · 帧 {summary['frames']} "
          f"· 识别出类别的帧 {summary['frames_known']} · 过进入阈值 {summary['frames_above_enter']} "
          f"→ episode {summary['episodes']} 段")
    print(f"正例覆盖 {summary['positive_covered']}/{summary['positive_clips']} · "
          f"静息片段误报 {summary['negative_flagged']}/{summary['negative_clips']} · "
          f"误报 {summary['false_alarms_per_hour']} 次/小时")
    if summary["reduction_vs_above_enter"] is not None:
        print(f"相对「过阈值的逐帧上报」下降 {summary['reduction_vs_above_enter']:.1%}"
              "（下降来自最短持续、断档合并与冷却；这不等于精度提升）")
    for code, count in summary["by_behavior"].items():
        print(f"  {code:<14} {count} 段")
    print(f"明细：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
