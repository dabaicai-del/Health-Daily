"""行为评测内核：标签空间、混淆矩阵、逐类指标、拒识、分组与报告渲染。

纯标准库、不依赖 torch —— 指标本身必须能被单测覆盖，也必须在没装训练依赖的机器上能跑。
训练相关的部分（读模型、抽帧推理）在 `evaluate_behaviors.py` 里，与这里分开。

## 三条口径（改动前先改 docs/eval-protocol.md）

1. **拒识不是错误，但也不等于正确。** 弃权单独计入 `reject_rate`；在逐类召回里按
   「未命中」处理 —— 对一次真实的 `alert` 弃权，等于漏掉，不该被算成"模型没判错"。
2. **精确率只在已作答的正例上算，召回率的分母是该类全部真值。** 两者分母不同是
   有意的：产品关心的是"弃权也算漏"。同时给 `accuracy_end_to_end`（弃权算错），
   避免用 `accuracy_answered` 单独汇报把拒识藏起来。
3. **宏 F1 只在有真值样本的类上平均，并给 bootstrap 95% 区间。** 样本少于 30 段时
   区间宽度通常大于指标差异，不得据此宣称"提升"。
"""

from __future__ import annotations

import csv
import random
import re
from dataclasses import dataclass
from pathlib import Path

# ---------------------------------------------------------------- 标签空间

ABSTAIN = "__abstain__"

#: 产品契约里的八类行为码（docs/api.md 3.5）。评测只认这八个名字。
PRODUCT_CODES: tuple[str, ...] = (
    "drinking",
    "eating",
    "active",
    "low_activity",
    "scratching",
    "near_hazard",
    "vomiting",
    "unknown",
)

CODE_LABEL: dict[str, str] = {
    "drinking": "饮水",
    "eating": "进食",
    "active": "活动中",
    "low_activity": "活动减少",
    "scratching": "频繁挠抓",
    "near_hazard": "靠近危险区",
    "vomiting": "疑似呕吐",
    "unknown": "未确认",
}

#: 每个行为码**目前**有没有任何一条链路可能产出它。这是声明，不是指标；
#: 改动它必须同时改 docs/eval-protocol.md 的覆盖表，否则报告会说谎。
CODE_CAPABILITY: dict[str, dict] = {
    "drinking": {
        "sources": [],
        "note": "上游 eating_drinking 不分进食与饮水，本机三分类同样合并；暂无可拆分链路",
    },
    "eating": {
        "sources": ["local_baseline", "vlm"],
        "note": "本机三分类的 eating_drinking 与 VLM 的 eating 均**合并**了饮水，未拆分",
        "merged_with": "drinking",
    },
    "active": {"sources": ["local_baseline", "vlm"], "note": "唯一在跨域测试集上有实测数字的行为码"},
    "low_activity": {
        "sources": [],
        "note": "需要多日个人基线与时间窗聚合，单帧分类器给不出；当前由规则序列兜底",
    },
    "scratching": {"sources": [], "note": "挠抓靠重复动作的周期性，需要运动特征与时序模型，尚未建模"},
    "near_hazard": {"sources": [], "note": "依赖危险区域标定与检测框重叠时长，当前仅有模拟事件"},
    "vomiting": {"sources": [], "note": "短时高置信事件，需要时序模型 + 人工复核，尚未建模"},
    "unknown": {"sources": ["local_baseline", "vlm", "rules"], "note": "证据不足的兜底输出（4100），不是识别结果"},
}

#: 上游 / 选题桶标签 → 产品行为码。`None` 表示该标签在产品契约里没有对应码，
#: 这样它不会污染覆盖表（例如 resting 不等于 low_activity，见 behavior-baseline 文档）。
LABEL_TO_CODE: dict[str, str | None] = {
    "walking_run": "active",
    "active": "active",
    "eating_drinking": "eating",
    "eating": "eating",
    "eating_or_drinking_review": "eating",
    "drinking": "drinking",
    "lying_sleeping": None,
    "resting": None,
    "resting_candidate": None,
    "standing": "unknown",
    "sitting": "unknown",
    "playing_alone": "unknown",
    "unknown_negative": "unknown",
    "unknown": "unknown",
}

#: 本机三分类 → 选题桶（用于与云端 VLM 在同一空间比较）
EDGE_TO_BUCKET: dict[str, str] = {
    "active": "active",
    "resting": "resting_candidate",
    "eating_drinking": "eating_or_drinking_review",
}

#: 云端 VLM 输出的产品行为码 → 选题桶
VLM_TO_BUCKET: dict[str, str] = {
    "active": "active",
    "resting": "resting_candidate",
    "eating": "eating_or_drinking_review",
    "drinking": "eating_or_drinking_review",
}

#: 选题桶的四类（本轮唯一有真值标签的空间）
BUCKETS: tuple[str, ...] = ("active", "resting_candidate", "eating_or_drinking_review", "unknown_negative")


def clip_of(stem: str) -> str:
    """从 `<clip_id>_<帧号>` 还原片段名；没有帧号后缀时整名即片段。"""
    matched = re.match(r"^(.*?)_\d{2}$", stem)
    return matched.group(1) if matched else stem


# ---------------------------------------------------------------- 数据结构


@dataclass(frozen=True)
class Record:
    """一段片段（或一张帧）的一次判定。`predicted` 为 ABSTAIN 表示弃权。"""

    clip: str
    truth: str
    predicted: str
    confidence: float | None = None
    group: str = ""
    note: str = ""

    @property
    def abstained(self) -> bool:
        return self.predicted in (ABSTAIN, "", "unknown_abstain")


def _answered(records: list[Record]) -> list[Record]:
    return [r for r in records if not r.abstained]


def apply_threshold(records: list[Record], tau: float | None) -> list[Record]:
    """置信度低于 tau 一律弃权。tau=None 表示不做阈值处理。"""
    if tau is None:
        return records
    out = []
    for r in records:
        confidence = r.confidence if r.confidence is not None else 1.0
        if not r.abstained and confidence < tau:
            out.append(Record(r.clip, r.truth, ABSTAIN, r.confidence, r.group, r.note))
        else:
            out.append(r)
    return out


# ---------------------------------------------------------------- 指标


def confusion(records: list[Record], labels: tuple[str, ...] | list[str]) -> list[list[int]]:
    """行=真值，列=预测，只统计已作答的记录。"""
    index = {label: i for i, label in enumerate(labels)}
    matrix = [[0] * len(labels) for _ in labels]
    for r in _answered(records):
        if r.truth not in index:
            raise KeyError(f"真值 {r.truth!r} 不在标签空间里：{list(labels)}")
        if r.predicted not in index:
            raise KeyError(f"预测 {r.predicted!r} 不在标签空间里：{list(labels)}")
        matrix[index[r.truth]][index[r.predicted]] += 1
    return matrix


def per_class(
    records: list[Record],
    labels: tuple[str, ...] | list[str],
    negatives: tuple[str, ...] = (),
) -> list[dict]:
    """逐类指标。召回分母含弃权（弃权算漏），精确率分母只含已作答的正例。

    `negatives` 里的类别是"不该产出事件"的负例：单列误报率，不参与宏 F1 ——
    否则一个永远学不会输出的类会把所有方案的宏 F1 一起拉平，看不出差别。
    """
    matrix = confusion(records, labels)
    rows = []
    for i, label in enumerate(labels):
        support = sum(1 for r in records if r.truth == label)   # 真值总数，含被弃权的
        committed = sum(1 for r in _answered(records) if r.truth == label)
        tp = matrix[i][i]
        predicted_positive = sum(row[i] for row in matrix)
        precision = tp / predicted_positive if predicted_positive else 0.0
        recall = tp / support if support else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) else 0.0
        rows.append({
            "label": label,
            "support": support,
            "committed": committed,
            "precision": round(precision, 4),
            "recall": round(recall, 4),
            "f1": round(f1, 4),
            "negative": label in negatives,
        })
    return rows


def macro_f1(
    records: list[Record],
    labels: tuple[str, ...] | list[str],
    negatives: tuple[str, ...] = (),
) -> tuple[float, int]:
    """只在有真值样本、且不是负例的类上平均；返回 (宏F1, 参与平均的类数)。"""
    scored = [row["f1"] for row in per_class(records, labels, negatives)
              if row["support"] and not row["negative"]]
    return (sum(scored) / len(scored) if scored else 0.0), len(scored)


def bootstrap_macro_f1(
    records: list[Record],
    labels: tuple[str, ...] | list[str],
    resamples: int = 1000,
    seed: int = 42,
    negatives: tuple[str, ...] = (),
) -> tuple[float, float]:
    """对片段做有放回重采样，返回宏 F1 的 95% 区间。样本越少区间越宽 —— 这是要给评委看的。"""
    if not records:
        return (0.0, 0.0)
    rng = random.Random(seed)
    values: list[float] = []
    for _ in range(max(1, resamples)):
        sample = [records[rng.randrange(len(records))] for _ in records]
        score, used = macro_f1(sample, labels, negatives)
        if used:
            values.append(score)
    if not values:
        return (0.0, 0.0)
    values.sort()
    lo = values[int(0.025 * (len(values) - 1))]
    hi = values[int(0.975 * (len(values) - 1))]
    return (round(lo, 4), round(hi, 4))


def summarize(
    records: list[Record],
    labels: tuple[str, ...] | list[str] | None = None,
    *,
    tau: float | None = None,
    resamples: int = 1000,
    seed: int = 42,
    negatives: tuple[str, ...] = (),
) -> dict:
    """一次完整汇总。labels=None 时按真值+预测的并集推断。"""
    records = apply_threshold(records, tau)
    if labels is None:
        seen = {r.truth for r in records} | {r.predicted for r in _answered(records)}
        labels = tuple(sorted(label for label in seen if label != ABSTAIN))
    labels = tuple(labels)

    total = len(records)
    rejected = sum(1 for r in records if r.abstained)
    answered = total - rejected
    matrix = confusion(records, labels)
    correct = sum(matrix[i][i] for i in range(len(labels)))
    f1, used = macro_f1(records, labels, negatives)

    negative_rows = []
    for label in negatives:
        support = sum(1 for r in records if r.truth == label)
        if not support:
            continue
        answered_negatives = sum(1 for r in _answered(records) if r.truth == label)
        negative_rows.append({
            "label": label,
            "support": support,
            "answered": answered_negatives,
            "false_alarm": answered_negatives,
            "false_alarm_rate": round(answered_negatives / support, 4),
        })

    by_truth: dict[str, dict] = {}
    for label in labels:
        support = sum(1 for r in records if r.truth == label)
        if support:
            rejected_here = sum(1 for r in records if r.truth == label and r.abstained)
            by_truth[label] = {
                "support": support,
                "rejected": rejected_here,
                "exposed_rate": round(rejected_here / support, 4),
            }

    return {
        "labels": list(labels),
        "negatives": list(negatives),
        "n_total": total,
        "n_answered": answered,
        "n_rejected": rejected,
        "reject_rate": round(rejected / total, 4) if total else 0.0,
        "tau": tau,
        "accuracy_answered": round(correct / answered, 4) if answered else 0.0,
        "accuracy_end_to_end": round(correct / total, 4) if total else 0.0,
        "macro_f1": round(f1, 4),
        "macro_f1_classes": used,
        "macro_f1_ci95": list(bootstrap_macro_f1(records, labels, resamples, seed, negatives)),
        "per_class": per_class(records, labels, negatives),
        "negative_metrics": negative_rows,
        "confusion": matrix,
        "by_truth": by_truth,
    }


def group_summaries(records: list[Record], labels, *, tau=None, negatives=()) -> dict[str, dict]:
    """按 `group` 字段分组各算一份。没有分组信息时返回空字典，由调用方如实说明。"""
    buckets: dict[str, list[Record]] = {}
    for r in records:
        buckets.setdefault(r.group or "未标注", []).append(r)
    if set(buckets) <= {"未标注"}:
        return {}
    return {name: summarize(items, labels, tau=tau, resamples=200, negatives=negatives)
            for name, items in sorted(buckets.items())}


# ---------------------------------------------------------------- 融合


def fuse(edge: list[Record], cloud: list[Record], *, high: float = 0.8) -> tuple[list[Record], list[str]]:
    """端云融合：端侧高置信直接采信，否则用云端；两边都拿不准就弃权（4100）。

    这里有一条容易写错、写错就虚高的规则：**端侧置信低于阈值、云端又弃权时，必须弃权**。
    早期版本在这种情况回退到端侧的低置信结论，结果融合变成了"永不弃权"，准确率凭空抬高
    —— 那是在用不被信任的判定冒充结论。产品侧对应的是返回 4100，评测必须与之一致。
    """
    cloud_by_clip = {r.clip: r for r in cloud}
    fused: list[Record] = []
    conflicts: list[str] = []
    for e in edge:
        c = cloud_by_clip.get(e.clip)
        confidence = e.confidence if e.confidence is not None else 0.0
        if not e.abstained and confidence >= high:
            fused.append(Record(e.clip, e.truth, e.predicted, e.confidence, e.group, "edge_high_conf"))
            continue
        if c is None:
            fused.append(Record(e.clip, e.truth, ABSTAIN, None, e.group, "no_cloud"))
            continue
        if c.abstained:
            fused.append(Record(e.clip, e.truth, ABSTAIN, None, e.group, "edge_low_and_cloud_abstain"))
            continue
        if e.abstained:
            fused.append(Record(e.clip, e.truth, c.predicted, c.confidence, e.group, "edge_abstain_cloud"))
            continue
        if e.predicted != c.predicted:
            conflicts.append(e.clip)
            fused.append(Record(e.clip, e.truth, c.predicted, c.confidence, e.group, "conflict_cloud_wins"))
        else:
            fused.append(Record(e.clip, e.truth, c.predicted, c.confidence, e.group, "agree"))
    return fused, sorted(conflicts)


# ---------------------------------------------------------------- 覆盖表


def coverage(records: list[Record]) -> list[dict]:
    """八类行为码的评测覆盖：有没有链路可能产出它、已标注多少、实测多少次。

    `n_labeled` 为 0 的行为码一律标 `unmeasured` —— 不写 0.0，避免被读成"准确率为零"。
    有标签但没有任何一条链路能产出它，标 `labeled_only`，意思是"测的是它不会出现"。
    """
    rows = []
    for code in PRODUCT_CODES:
        capability = CODE_CAPABILITY[code]
        # 同一片段会在多条序列里各出现一次，标注数按片段去重，不能按记录数累加
        labeled_clips = {(r.clip, r.truth) for r in records if LABEL_TO_CODE.get(r.truth) == code}
        n_labeled = len(labeled_clips)
        n_emitted = sum(1 for r in _answered(records) if LABEL_TO_CODE.get(r.predicted) == code)
        if not n_labeled:
            status = "unmeasured"
        elif n_emitted:
            status = "measured"
        else:
            status = "labeled_only"
        rows.append({
            "code": code,
            "cn": CODE_LABEL[code],
            "sources": capability["sources"],
            "n_labeled": n_labeled,
            "n_emitted": n_emitted,
            "status": status,
            "note": capability["note"],
        })
    return rows


# ---------------------------------------------------------------- 渲染


def md_table(headers: list[str], rows: list[list]) -> str:
    lines = ["| " + " | ".join(str(h) for h in headers) + " |",
             "|" + "|".join("---" for _ in headers) + "|"]
    for row in rows:
        lines.append("| " + " | ".join("" if cell is None else str(cell) for cell in row) + " |")
    return "\n".join(lines)


def render_series(name: str, summary: dict) -> str:
    """一份汇总渲染成 markdown 小节。"""
    ci = summary["macro_f1_ci95"]
    head = (
        f"**{name}** · n={summary['n_total']} · 作答 {summary['n_answered']} · "
        f"拒识率 {summary['reject_rate']:.1%} · 宏 F1 {summary['macro_f1']:.3f} "
        f"(95% CI {ci[0]:.3f}–{ci[1]:.3f}) · 作答准确率 {summary['accuracy_answered']:.3f} · "
        f"端到端准确率 {summary['accuracy_end_to_end']:.3f}"
    )
    if summary.get("negatives"):
        head += f" · 宏 F1 只算 {summary['macro_f1_classes']} 个正类（负例单列误报率）"
    rows = []
    for row in summary["per_class"]:
        label = row["label"] + ("（负例）" if row.get("negative") else "")
        star = "" if row["support"] else "（无样本）"
        rows.append([label + star, row["support"], row["committed"],
                     f"{row['precision']:.3f}", f"{row['recall']:.3f}", f"{row['f1']:.3f}"])
    matrix = summary["confusion"]
    labels = summary["labels"]
    body = md_table(["类别", "真值", "作答", "P", "R", "F1"], rows)
    confusion_rows = [[labels[i], *matrix[i]] for i in range(len(labels))]
    text = f"{head}\n\n{body}\n\n混淆矩阵（行=真值，列=预测，不含弃权）：\n\n{md_table(['真值', *labels], confusion_rows)}"
    negatives = summary.get("negative_metrics") or []
    if negatives:
        rows = [[row["label"], row["support"], row["answered"], f"{row['false_alarm_rate']:.1%}"]
                for row in negatives]
        text += ("\n\n负例误报（负例 = 不该产出事件的片段；作答即误报，弃权不算）：\n\n"
                 + md_table(["负例", "真值", "作答", "误报率"], rows))
    return text


def write_predictions(path: Path, records: list[Record]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["clip", "truth", "predicted", "confidence", "group", "note"])
        writer.writeheader()
        for r in records:
            writer.writerow({
                "clip": r.clip,
                "truth": r.truth,
                "predicted": r.predicted,
                "confidence": "" if r.confidence is None else r.confidence,
                "group": r.group,
                "note": r.note,
            })


def read_predictions(path: Path) -> list[Record]:
    with Path(path).open("r", encoding="utf-8-sig", newline="") as handle:
        out = []
        for row in csv.DictReader(handle):
            confidence = row.get("confidence") or ""
            out.append(Record(
                clip=(row.get("clip") or "").strip(),
                truth=(row.get("truth") or "").strip(),
                predicted=(row.get("predicted") or "").strip() or ABSTAIN,
                confidence=float(confidence) if confidence not in ("", None) else None,
                group=(row.get("group") or "").strip(),
                note=(row.get("note") or "").strip(),
            ))
        return out
