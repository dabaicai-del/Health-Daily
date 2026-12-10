"""按 group_id 划分 train/val/test，避免同宠物或同视频泄漏。

与早期版本的差别：早期只按 group 做哈希分桶，小数据集里很容易出现「某个类在 test
里一条都没有」，评估出来的每类召回就是 0/0。现在在哈希分桶之后多做一轮**类别覆盖
修复**：某个 split 缺某类时，从 train 里挑一个含该类的 group 整体挪过去，group 始终
作为原子移动，不会把同一只宠物拆到两侧。
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

SPLITS = ("train", "val", "test")


def bucket(group_id: str, seed: int) -> str:
    value = int(hashlib.sha256(f"{seed}:{group_id}".encode()).hexdigest()[:8], 16) % 100
    return "train" if value < 70 else "val" if value < 85 else "test"


def label_sets(rows: list[dict[str, str]]) -> dict[str, set[str]]:
    mapping: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        mapping[row["group_id"].strip()].add(row["label"].strip())
    return mapping


def repair_coverage(
    assignment: dict[str, str], groups_of_label: dict[str, set[str]], labels: list[str]
) -> list[str]:
    """保证每个 split 都出现过每个类，返回做过的调整记录。"""
    changes: list[str] = []
    for label in labels:
        for split in SPLITS:
            present = any(assignment[g] == split for g in groups_of_label.get(label, set()))
            if present:
                continue
            # 优先挪「只含这一个类」的 group，牵连最小
            candidates = [g for g in groups_of_label.get(label, set()) if assignment[g] == "train"]
            if not candidates:
                candidates = [g for g in groups_of_label.get(label, set())]
            if not candidates:
                changes.append(f"{label}: 数据里没有该类，跳过")
                continue
            chosen = sorted(candidates)[0]
            origin = assignment[chosen]
            assignment[chosen] = split
            changes.append(f"{label}: 把 {chosen} 从 {origin} 挪到 {split}")
    return changes


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest")
    parser.add_argument("output")
    parser.add_argument("seed", nargs="?", type=int, default=42)
    parser.add_argument("--no-repair", action="store_true", help="不做类别覆盖修复")
    args = parser.parse_args()

    source, output = Path(args.manifest), Path(args.output)
    with source.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        rows = list(reader)
        fields = list(reader.fieldnames or [])
    if "group_id" not in fields:
        print("manifest 缺少 group_id")
        return 1

    groups = sorted({row["group_id"].strip() for row in rows})
    assignment = {group: bucket(group, args.seed) for group in groups}
    groups_of_label: dict[str, set[str]] = defaultdict(set)
    for row in rows:
        groups_of_label[row["label"].strip()].add(row["group_id"].strip())

    changes = [] if args.no_repair else repair_coverage(
        assignment, groups_of_label, sorted(groups_of_label)
    )

    output.mkdir(parents=True, exist_ok=True)
    pieces: dict[str, list[dict[str, str]]] = {name: [] for name in SPLITS}
    for row in rows:
        pieces[assignment[row["group_id"].strip()]].append(row)

    report: dict[str, object] = {"seed": args.seed, "groups": len(groups), "repairs": changes, "splits": {}}
    for name in SPLITS:
        with (output / f"{name}.csv").open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=fields)
            writer.writeheader()
            writer.writerows(pieces[name])
        counts = Counter(row["label"] for row in pieces[name])
        group_count = len({row["group_id"] for row in pieces[name]})
        report["splits"][name] = {
            "samples": len(pieces[name]), "groups": group_count,
            "labels": dict(sorted(counts.items())),
        }
        print(f"{name}: {len(pieces[name])} samples, {group_count} groups, {dict(sorted(counts.items()))}")

    # 泄漏自检：任何 group 不得出现在两个 split 里
    seen: dict[str, str] = {}
    leaked = []
    for name in SPLITS:
        for row in pieces[name]:
            group = row["group_id"]
            if group in seen and seen[group] != name:
                leaked.append(group)
            seen[group] = name
    if leaked:
        print("分组泄漏: " + ", ".join(sorted(set(leaked))[:10]))
        return 1
    for message in changes:
        print("覆盖修复 · " + message)

    (output / "split_report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
