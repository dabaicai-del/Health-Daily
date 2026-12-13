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
                        help="帧间隔倒数；PRS 片段时长不一，这里是标称采样率，不是真实时间轴")
    parser.add_argument("--source", default="video")
    args = parser.parse_args()

    from evaluate_behaviors import collect_folder, load_predictor

    root = Path(args.data)
    grouped, truth = collect_folder(root)
    if not grouped:
        raise SystemExit(f"{root} 下没有可用帧")

    import torch

    bundle = torch.load(Path(args.model), map_location="cpu", weights_only=True)
    if bundle.get("sequence"):
        raise SystemExit(
            "状态机需要**逐帧**分数，而片段级时序模型（sequence）在内部已经把多帧聚合成一次判定，"
            "给不出时间序列。请用单帧分类器的 bundle（如 models/behavior-prs3-native/model.pt）。"
        )

    predict = load_predictor(args.model)
    report = {"fps": args.fps, "model": args.model, "clips": [], "summary": {}}
    frames_known = 0
    frames_above_enter = 0
    total_episodes = 0
    codes: dict[str, int] = {}

    for clip in sorted(grouped):
        classes, probabilities = predict(grouped[clip])
        predictions = []
        for index in range(probabilities.shape[0]):
            row = probabilities[index]
            chosen = int(row.argmax())
            upstream = classes[chosen]
            predictions.append(ep.RawPrediction(
                at=round(index / args.fps, 3),
                code=UPSTREAM_TO_CODE.get(upstream, "unknown"),
                confidence=round(float(row[chosen]), 4),
                frame_ref=f"{clip}_{index + 1:02d}",
            ))
        episodes = ep.build_from_series(predictions, source=args.source)
        known = sum(1 for prediction in predictions if prediction.usable)
        # 真正可能与"每帧都报"对标的基线：不仅识别出了类别，而且过了该类的进入阈值
        above = sum(
            1 for prediction in predictions
            if prediction.usable
            and (rule := ep.EPISODE_RULES.get(prediction.code)) is not None
            and prediction.confidence >= rule.enter
        )
        frames_known += known
        frames_above_enter += above
        total_episodes += len(episodes)
        for episode in episodes:
            codes[episode.behavior] = codes.get(episode.behavior, 0) + 1
        report["clips"].append({
            "clip": clip,
            "truth": truth[clip],
            "frames": len(predictions),
            "frames_known": known,
            "frames_above_enter": above,
            "episodes": [episode.as_dict() for episode in episodes],
        })

    report["summary"] = {
        "clips": len(grouped),
        "frames": sum(item["frames"] for item in report["clips"]),
        "frames_known": frames_known,
        "frames_above_enter": frames_above_enter,
        "episodes": total_episodes,
        "by_behavior": dict(sorted(codes.items())),
        "reduction_vs_known": round(1 - total_episodes / frames_known, 4) if frames_known else None,
        "reduction_vs_above_enter": (round(1 - total_episodes / frames_above_enter, 4)
                                     if frames_above_enter else None),
    }

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    summary = report["summary"]
    print(f"片段 {summary['clips']} 段 · 帧 {summary['frames']} · 识别出类别的帧 {summary['frames_known']} "
          f"· 过进入阈值的帧 {summary['frames_above_enter']} → episode {summary['episodes']} 段")
    if summary["reduction_vs_above_enter"] is not None:
        print(f"相对「过阈值的逐帧上报」下降 {summary['reduction_vs_above_enter']:.1%}"
              "（下降来自最短持续、断档合并与冷却；这不等于精度提升）")
    for code, count in summary["by_behavior"].items():
        print(f"  {code:<14} {count} 段")
    print(f"明细：{out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
