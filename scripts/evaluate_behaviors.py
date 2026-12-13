"""行为评测驱动：把「端侧模型」「云端 VLM」「两者融合」统一成同一份口径。

三个动词，各自只做一件事，产物是 CSV / JSON / Markdown —— 任何一步都能单独重跑：

  edge    跑本机模型（ImageFolder 或回归清单 + 视频），产出统一预测 CSV
  cloud   把云端 VLM 的回归记录转成同一份 CSV（拒识如实标成弃权）
  report  读若干份 CSV，出逐类 P/R/F1、宏 F1 + bootstrap 区间、拒识率、覆盖表、融合对照

为什么不做成一个"总报告脚本"：
  抽帧、推理、对齐标签是三件会各自失败的事（缺 ffmpeg、缺 torch、少一列标签）。
  拆开后，失败点能定位到具体一步，中间产物也留在盘上可供复核 —— 这正是
  `docs/behavior-baseline-2026-12-10.md` 里「只有脚本、从未跑通」那次的教训。

跑法（见 docs/eval-protocol.md「半小时复现」）：

  python scripts/evaluate_behaviors.py edge --data data/behavior/processed/prs3-native/test \
      --model models/behavior-prs3-native/model.pt --out runs/behavior/eval/pred-edge-prs3.csv

  python scripts/evaluate_behaviors.py report \
      --series edge=runs/behavior/eval/pred-edge-prs3.csv \
      --out-dir runs/behavior/eval
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import eval_core as core  # noqa: E402


# ---------------------------------------------------------------- 依赖定位


def resolve_ffmpeg(explicit: str | None = None) -> str | None:
    """按桌面壳同一顺序找 ffmpeg：参数 → PATH → 仓库内置 → 常见安装位。

    本机 ffmpeg 只在 `desktop/node_modules/@ffmpeg-installer/` 下，不在 PATH，
    所以必须有这一段，否则文档里"跑一下就好"的命令在干净机器上直接失败。
    """
    if explicit:
        return explicit
    found = shutil.which("ffmpeg")
    if found:
        return found
    root = Path(__file__).resolve().parent.parent
    candidates = [
        root / "desktop" / "node_modules" / "@ffmpeg-installer" / "win32-x64" / "ffmpeg.exe",
        root / "desktop" / "node_modules" / "@ffmpeg-installer" / "darwin-x64" / "ffmpeg",
        root / "desktop" / "node_modules" / "@ffmpeg-installer" / "linux-x64" / "ffmpeg",
        root / "desktop" / "bin" / "ffmpeg.exe",
        Path("C:/ffmpeg/bin/ffmpeg.exe"),
    ]
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    return None


def build_model(bundle: dict, nn, models):
    """按模型包里记录的 architecture 重建网络，与训练脚本保持一致。"""
    arch = bundle.get("architecture", "mobilenet_v3_small")
    classes = bundle["classes"]
    if arch == "mobilenet_v3_small":
        model = models.mobilenet_v3_small(weights=None)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    elif arch == "mobilenet_v3_large":
        model = models.mobilenet_v3_large(weights=None)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    elif arch == "resnet18":
        model = models.resnet18(weights=None)
        model.fc = nn.Linear(model.fc.in_features, len(classes))
    else:
        raise ValueError(f"不支持的 architecture: {arch}")
    return model


# ---------------------------------------------------------------- edge 动词


def predict_frames(torch, transforms, Image, model, classes, size, mean, std, images: list[Path]):
    """一段片段的多帧 → 每帧概率。返回 tensor[帧数, 类数]。"""
    tf = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(mean, std),
    ])
    rows = []
    with torch.no_grad():
        for image in images:
            tensor = tf(Image.open(image).convert("RGB")).unsqueeze(0)
            rows.append(model(tensor).softmax(1)[0])
    return torch.stack(rows) if rows else None


def aggregate(stack, mode: str) -> tuple[int, float]:
    """帧 → 片段。默认 vote：与 docs/behavior-baseline 的结论一致（投票比概率平均更抗单帧噪声）。

    `first` / `center` 是**单帧基线**，专门用来做「单帧 vs 片段」消融：
    没有这条基线，"片段级更准"就只是一句话，不是实验结果。
    """
    if mode == "first":
        frame = stack[0]
        return int(frame.argmax()), round(float(frame.max()), 4)
    if mode == "center":
        frame = stack[stack.shape[0] // 2]
        return int(frame.argmax()), round(float(frame.max()), 4)
    if mode == "vote":
        votes = stack.new_zeros(stack.shape[1])
        for index in stack.argmax(dim=1).tolist():
            votes[index] += 1
        chosen = int(votes.argmax())
    else:
        chosen = int(stack.mean(dim=0).argmax())
    return chosen, round(float(stack.mean(dim=0)[chosen]), 4)


def load_predictor(model_path: str):
    """统一推理入口：单帧分类器与片段级时序模型都返回 (classes, 每帧概率 (T,C))。

    这样下游的聚合与指标只认一种输入，两个模型才能在同一个测试集上直接比。
    """
    torch, transforms, Image, nn, models = _torch_parts()
    path = Path(model_path)
    if not path.exists():
        raise SystemExit(
            f"模型不存在：{path}\n"
            "  · 复现别人的数字：python scripts/fetch_assets.py --base-url <发布地址>\n"
            "  · 自己训练：见 models/README.md 的「重新训练」\n"
            "（模型权重不进版本库，所以新 clone 下来要先取一次）"
        )
    bundle = torch.load(path, map_location="cpu", weights_only=True)
    if bundle.get("sequence"):
        import sequence_model as sm

        model, sequence_bundle = sm.load_bundle(path, "cpu")
        classes = sequence_bundle["classes"]

        def predict_sequence(images: list[Path]):
            return classes, sm.predict_probs(model, sequence_bundle, images, "cpu")

        return predict_sequence

    classes = bundle["classes"]
    size = int(bundle.get("input_size", 224))
    mean = bundle.get("mean", [0.485, 0.456, 0.406])
    std = bundle.get("std", [0.229, 0.224, 0.225])
    model = build_model(bundle, nn, models)
    model.load_state_dict(bundle["state_dict"])
    model.eval()

    def predict_single(images: list[Path]):
        return classes, predict_frames(torch, transforms, Image, model, classes, size, mean, std, images)

    return predict_single


def collect_folder(root: Path) -> tuple[dict[str, list[Path]], dict[str, str]]:
    """ImageFolder 布局：`<label>/<clip>_<nn>.jpg`，真值就是目录名。"""
    grouped: dict[str, list[Path]] = {}
    truth: dict[str, str] = {}
    for folder in sorted(path for path in root.iterdir() if path.is_dir()):
        for image in sorted(folder.glob("*.jpg")):
            key = core.clip_of(image.stem)
            grouped.setdefault(key, []).append(image)
            truth[key] = folder.name
    return grouped, truth


def read_metadata(path: Path, columns: list[str]) -> dict[str, str]:
    """从清单里读分组元数据：片段标识 → `lighting/camera` 之类的分组键。

    域内集的元数据（光照、机位）只存在于采集清单里，帧目录里没有。
    没有这段，`--group-columns lighting camera` 就只是空转。
    """
    if not columns:
        return {}
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        mapping: dict[str, str] = {}
        for row in csv.DictReader(handle):
            sample = (row.get("sample_id") or row.get("clip_id") or "").strip()
            if not sample:
                continue
            key = group_of(row, columns)
            if key:
                mapping[sample] = key
        return mapping


def edge_from_folder(args) -> list[core.Record]:
    root = Path(args.data)
    if not root.is_dir():
        raise SystemExit(f"目录不存在：{root}")
    grouped, truth = collect_folder(root)
    if not grouped:
        raise SystemExit(f"{root} 下没有找到 *.jpg")

    metadata = read_metadata(Path(args.metadata), args.group_columns) if args.metadata else {}
    predict = load_predictor(args.model)
    records = []
    for key in sorted(grouped):
        classes, probabilities = predict(grouped[key])
        chosen, confidence = aggregate(probabilities, args.aggregate)
        records.append(core.Record(key, truth[key], classes[chosen], confidence,
                                   metadata.get(key, ""), f"{probabilities.shape[0]}帧"))
    return records


def group_of(row: dict, columns: list[str]) -> str:
    """把若干元数据列拼成一个分组键；列缺失或为空时不臆造，返回空串。

    光照 / 机位是评委最常问的两个切面，但它们只存在于域内采集清单里，
    跨域公开数据没有这两列 —— 所以这里按列名取，取不到就留空，
    由报告如实写"未产出"，而不是编一个分组。
    """
    parts = [str(row.get(column, "") or "").strip() for column in columns]
    parts = [part for part in parts if part]
    return "/".join(parts)


def edge_from_manifest(args) -> list[core.Record]:
    """回归清单 + 视频：真值取 `project_use`（选题桶），预测映射到同一桶空间。"""
    manifest = Path(args.manifest)
    if not manifest.exists():
        raise SystemExit(f"清单不存在：{manifest}")
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row.get("sample_id")]
    if not rows:
        raise SystemExit(f"{manifest} 没有数据行")

    frames_dir = Path(args.frames_dir)
    video_dir = Path(args.video_dir) if args.video_dir else None
    ffmpeg = resolve_ffmpeg(args.ffmpeg)

    missing = [row["sample_id"] for row in rows
               if not list((frames_dir / row["project_use"]).glob(f"{row['sample_id']}_*.jpg"))]
    if missing:
        if not video_dir:
            raise SystemExit(
                f"缺少 {len(missing)} 段帧（例如 {missing[0]}），且未提供 --video-dir。"
                "请先按 docs/eval-protocol.md 用 prepare_behavior_frames.py 抽帧。"
            )
        if not ffmpeg:
            raise SystemExit(
                "缺少帧，且找不到 ffmpeg。本机通常在 desktop/node_modules/@ffmpeg-installer/ 下，"
                "用 --ffmpeg 指定或 winget install Gyan.FFmpeg。"
            )
        print(f"[抽帧] 缺 {len(missing)} 段，用 {ffmpeg} 现场补齐到 {frames_dir}")
        from prepare_behavior_frames import duration_of, extract

        positions = tuple((index + 1) / (args.frames + 1) for index in range(args.frames))
        for row in rows:
            target_dir = frames_dir / row["project_use"]
            existing = list(target_dir.glob(f"{row['sample_id']}_*.jpg"))
            if existing:
                continue
            source = video_dir / f"{row['sample_id']}.mp4"
            if not source.exists():
                print(f"[抽帧] 缺视频，跳过：{source}")
                continue
            extract(ffmpeg, shutil.which("ffprobe"), source, target_dir, row["sample_id"],
                    args.frames, positions, args.size, args.native)

    predict = load_predictor(args.model)
    records = []
    for row in rows:
        clip = row["sample_id"]
        images = sorted((frames_dir / row["project_use"]).glob(f"{clip}_*.jpg"))
        if not images:
            print(f"[推理] 跳过无帧样本：{clip}")
            continue
        classes, probabilities = predict(images)
        chosen, confidence = aggregate(probabilities, args.aggregate)
        upstream = classes[chosen]
        bucket = core.EDGE_TO_BUCKET.get(upstream, core.ABSTAIN)
        records.append(core.Record(clip, row["project_use"], bucket, confidence,
                                   group_of(row, args.group_columns) or row.get("dog_id", ""), upstream))
    return records


def _torch_parts():
    try:
        import torch
        from PIL import Image
        from torch import nn
        from torchvision import models, transforms
    except ImportError:
        raise SystemExit("缺少训练依赖，请安装 backend/requirements-train.txt")
    return torch, transforms, Image, nn, models


# ---------------------------------------------------------------- cloud 动词


def cloud_from_csv(path: Path, group_columns: list[str] | None = None) -> list[core.Record]:
    """云端 VLM 回归记录 → 统一口径。状态码 4100/4101 一律是弃权，不是错判。"""
    group_columns = group_columns or ["group_id"]
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        rows = [row for row in csv.DictReader(handle) if row.get("sample_id")]
    records = []
    for row in rows:
        status = str(row.get("status", "")).strip()
        predicted = (row.get("predicted_behavior") or "").strip()
        confidence = (row.get("confidence") or "").strip()
        if status not in ("0", "200") or not predicted or predicted == "unknown":
            bucket = core.ABSTAIN
        else:
            bucket = core.VLM_TO_BUCKET.get(predicted, core.ABSTAIN)
        records.append(core.Record(
            clip=row["sample_id"],
            truth=(row.get("project_use") or "").strip(),
            predicted=bucket,
            confidence=float(confidence) if confidence else None,
            group=group_of(row, group_columns),
            note=f"{row.get('provider', '')}:{status}",
        ))
    return records


# ---------------------------------------------------------------- report 动词


def build_report(
    series: dict[str, list[core.Record]],
    *,
    labels,
    tau,
    negatives,
    sweep,
    fuse_pair,
    out_dir: Path,
) -> dict:
    out_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, dict] = {}
    sections: list[str] = []

    sections.append("# 行为评测报告\n")
    sections.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M')}\n")
    sections.append(
        "口径见 `docs/eval-protocol.md`：**弃权不算错判，但在逐类召回里算漏**；"
        "`accuracy_answered` 与 `accuracy_end_to_end` 必须一起看，单独汇报前者会把拒识藏起来；"
        "宏 F1 只对有真值样本的**正类**平均，负例（不该产出事件的片段）单列误报率；"
        "所有区间都是对片段做 bootstrap 重采样得到的 95% 区间。\n"
    )

    for name, records in series.items():
        summary = core.summarize(records, labels, tau=tau, negatives=negatives)
        payload[name] = summary
        sections.append(f"## {name}\n")
        sections.append(core.render_series(name, summary) + "\n")
        grouped = core.group_summaries(records, labels, tau=tau, negatives=negatives)
        if grouped:
            rows = [[group, item["n_total"], f"{item['reject_rate']:.1%}",
                     f"{item['accuracy_answered']:.3f}", f"{item['macro_f1']:.3f}"]
                    for group, item in grouped.items()]
            sections.append("按分组键（由 `--group-columns` 决定；切分与分组都应按宠物，"
                            "避免同一只宠物跨组；每格样本少时只作稳定性观察）：\n\n"
                            + core.md_table(["分组", "片段", "拒识率", "作答准确率", "宏 F1"], rows) + "\n")
        else:
            sections.append("分组指标：本批数据没有分组元数据，**未产出**（不臆造）。\n")

    if sweep:
        for name, records in series.items():
            rows = []
            for value in sweep:
                item = core.summarize(records, labels, tau=value, resamples=200, negatives=negatives)
                rows.append([f"{value:.2f}", item["n_answered"], f"{item['reject_rate']:.1%}",
                             f"{item['accuracy_answered']:.3f}", f"{item['accuracy_end_to_end']:.3f}",
                             f"{item['macro_f1']:.3f}"])
            sections.append(f"### {name} · 置信度阈值扫描\n")
            sections.append("阈值越高弃权越多；产品侧 `PAWNEWS_LOCAL_VISION_MIN` 默认 0.8。"
                            "挑工作点要看 `端到端准确率`，不能只看作答那部分。\n\n"
                            + core.md_table(["阈值", "作答", "拒识率", "作答准确率", "端到端准确率", "宏 F1"],
                                            rows) + "\n")

    if fuse_pair:
        edge_name, cloud_name = fuse_pair
        fused, conflicts = core.fuse(series[edge_name], series[cloud_name])
        summary = core.summarize(fused, labels, tau=None, negatives=negatives)
        payload["fusion"] = summary
        payload["fusion_conflicts"] = conflicts
        sections.append("## 端云融合（端侧高置信采信，否则云端，两边都拿不准即弃权）\n")
        sections.append(core.render_series("融合", summary) + "\n")
        sections.append(f"两边都作答但结论不一致：{len(conflicts)} 段"
                        + (f"（{', '.join(conflicts)}）" if conflicts else "") + "\n")
        overlap = len({r.clip for r in series[edge_name]} & {r.clip for r in series[cloud_name]})
        reasons: dict[str, int] = {}
        for record in fused:
            reasons[record.note] = reasons.get(record.note, 0) + 1
        sections.append(f"融合只覆盖两端都有预测的 {overlap} 段（端侧 {len(series[edge_name])} 段、"
                        f"云端 {len(series[cloud_name])} 段）。判定来源分布："
                        + "、".join(f"`{key}` {value} 段" for key, value in sorted(reasons.items())) + "。\n")
        if overlap < 30:
            sections.append(
                f"> **样本不足提示**：{overlap} 段的 95% 区间宽度大于不同策略之间的差异，"
                "本表只用于验证融合机制与口径，**不得作为能力结论引用**。\n"
            )

    union: list[core.Record] = []
    for records in series.values():
        union.extend(records)
    coverage_rows = core.coverage(union)
    status_text = {"measured": "已实测", "labeled_only": "仅标注", "unmeasured": "**未覆盖**"}
    sections.append("## 八类行为码的评测覆盖\n")
    sections.append(core.md_table(
        ["行为码", "中文", "可产出链路", "已标注片段", "本批产出次数", "状态"],
        [[row["code"], row["cn"], "、".join(row["sources"]) or "—", row["n_labeled"],
          row["n_emitted"], status_text[row["status"]]] for row in coverage_rows],
    ) + "\n")
    sections.append("未覆盖的行为码没有数字，**不是 0 分，是没有测**。逐条原因：\n\n"
                    + "\n".join(f"- `{row['code']}`：{row['note']}" for row in coverage_rows
                                if row["status"] != "measured") + "\n")
    payload["coverage"] = coverage_rows

    (out_dir / "metrics.json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    (out_dir / "report.md").write_text("\n".join(sections), encoding="utf-8")
    return payload


# ---------------------------------------------------------------- CLI


def main() -> int:
    parser = argparse.ArgumentParser(description="行为评测：端侧 / 云端 / 融合，同一份口径")
    sub = parser.add_subparsers(dest="verb", required=True)

    edge = sub.add_parser("edge", help="跑本机模型，产出统一预测 CSV")
    edge.add_argument("--model", required=True)
    edge.add_argument("--data", help="ImageFolder 目录（真值=子目录名）")
    edge.add_argument("--metadata", help="配合 --data：采集清单 csv，用来补 lighting/camera 分组")
    edge.add_argument("--manifest", help="回归清单 csv（真值=project_use）")
    edge.add_argument("--video-dir", help="配合 --manifest，缺帧时现场抽")
    edge.add_argument("--frames-dir", default="data/behavior/processed/prs-regression-24-frames")
    edge.add_argument("--frames", type=int, default=5)
    edge.add_argument("--size", type=int, default=256)
    edge.add_argument("--native", action="store_true")
    edge.add_argument("--ffmpeg")
    edge.add_argument("--aggregate", choices=("vote", "mean", "first", "center"), default="vote",
                      help="帧聚合方式；first/center 是单帧基线，用于「单帧 vs 片段」消融")
    edge.add_argument("--group-columns", nargs="*", default=[],
                      help="分组元数据列，如 lighting camera；缺列则留空并在报告里写「未产出」")
    edge.add_argument("--out", required=True)

    cloud = sub.add_parser("cloud", help="云端 VLM 回归记录 → 统一预测 CSV")
    cloud.add_argument("--input", required=True)
    cloud.add_argument("--group-columns", nargs="*", default=["group_id"])
    cloud.add_argument("--out", required=True)

    report = sub.add_parser("report", help="读若干预测 CSV，出指标与覆盖表")
    report.add_argument("--series", action="append", required=True, metavar="NAME=PATH")
    report.add_argument("--labels", nargs="*", help="标签空间；省略则按真值与预测的并集推断")
    report.add_argument("--negative", nargs="*", default=[], help="负例标签：单列误报率，不参与宏 F1")
    report.add_argument("--tau", type=float, help="置信度低于该值视为弃权；省略则不做阈值处理")
    report.add_argument("--sweep", nargs="*", type=float, help="额外产出这些阈值下的工作点表")
    report.add_argument("--fuse", metavar="EDGE,CLOUD", help="额外产出一份融合结果")
    report.add_argument("--out-dir", required=True)

    args = parser.parse_args()

    if args.verb == "edge":
        if not (args.data or args.manifest):
            raise SystemExit("edge 需要 --data 或 --manifest 二选一")
        records = edge_from_folder(args) if args.data else edge_from_manifest(args)
        core.write_predictions(Path(args.out), records)
        print(f"写出 {len(records)} 段预测 → {args.out}")
        for record in records:
            print(f"  {record.clip:<22} 真值 {record.truth:<26} 预测 {record.predicted:<26} "
                  f"置信 {record.confidence if record.confidence is not None else '—'} {record.note}")
        return 0

    if args.verb == "cloud":
        records = cloud_from_csv(Path(args.input), args.group_columns)
        core.write_predictions(Path(args.out), records)
        abstained = sum(1 for r in records if r.abstained)
        print(f"写出 {len(records)} 段云端预测 → {args.out}（其中弃权 {abstained} 段）")
        return 0

    series: dict[str, list[core.Record]] = {}
    for item in args.series:
        if "=" not in item:
            raise SystemExit(f"--series 需要 NAME=PATH 形式：{item}")
        name, path = item.split("=", 1)
        series[name] = core.read_predictions(Path(path))

    fuse_pair = None
    if args.fuse:
        pair = [part.strip() for part in args.fuse.split(",")]
        missing = [part for part in pair if part not in series]
        if missing:
            raise SystemExit(f"--fuse 引用了不存在的序列：{missing}")
        fuse_pair = (pair[0], pair[1])

    build_report(series, labels=args.labels, tau=args.tau, negatives=tuple(args.negative),
                 sweep=args.sweep, fuse_pair=fuse_pair, out_dir=Path(args.out_dir))
    print(f"报告已写出 → {args.out_dir}\\report.md 与 metrics.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
