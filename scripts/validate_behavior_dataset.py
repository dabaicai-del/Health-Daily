"""校验行为数据清单，阻止标签、许可和分组泄漏问题进入训练。

允许的标签分两档：
  * 产品契约标签：drinking / eating / active / low_activity / scratching
  * 公开数据可支撑的粗类：resting / eating_drinking / other

粗类不是产品契约的一部分，而是「公开短视频只能标注到这一层」的现实产物。
把它们混进同一个清单时，`--strict` 只放行产品标签，用于发布前的最终检查。
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter, defaultdict
from pathlib import Path

PRODUCT_LABELS = {"drinking", "eating", "active", "low_activity", "scratching"}
COARSE_LABELS = {"resting", "eating_drinking", "other"}
REQUIRED = {"sample_id", "path", "label", "group_id", "species", "source_url", "license", "reviewed"}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest")
    parser.add_argument("--min-per-class", type=int, default=40)
    parser.add_argument("--min-groups", type=int, default=10)
    parser.add_argument("--labels", nargs="*", help="只放行这些标签")
    parser.add_argument("--strict", action="store_true", help="只放行产品契约五类")
    args = parser.parse_args()

    manifest = Path(args.manifest).resolve()
    if not manifest.exists():
        print(f"清单不存在: {manifest}")
        return 2
    allowed = set(args.labels) if args.labels else (PRODUCT_LABELS if args.strict else PRODUCT_LABELS | COARSE_LABELS)

    errors: list[str] = []
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            print("缺少列: " + ", ".join(sorted(missing)))
            return 1
        rows = list(reader)

    ids: set[str] = set()
    counts: Counter[str] = Counter()
    groups: dict[str, set[str]] = defaultdict(set)
    for index, row in enumerate(rows, start=2):
        sid = row["sample_id"].strip()
        label = row["label"].strip()
        group = row["group_id"].strip()
        if not sid or sid in ids:
            errors.append(f"第 {index} 行 sample_id 为空或重复: {sid!r}")
        ids.add(sid)
        if label not in allowed:
            errors.append(f"第 {index} 行标签不合法: {label!r}")
        if not group:
            errors.append(f"第 {index} 行缺少 group_id")
        if row["species"].strip() not in {"cat", "dog"}:
            errors.append(f"第 {index} 行 species 只能是 cat/dog")
        if not row["source_url"].strip() or not row["license"].strip():
            errors.append(f"第 {index} 行缺少来源或许可")
        if row["reviewed"].strip().lower() not in {"true", "false"}:
            errors.append(f"第 {index} 行 reviewed 只能是 true/false")
        counts[label] += 1
        groups[label].add(group)

    all_groups = set().union(*groups.values()) if groups else set()
    thin = {k: v for k, v in counts.items() if v < args.min_per_class}
    report = {
        "samples": len(rows),
        "class_counts": dict(sorted(counts.items())),
        "group_counts": {k: len(v) for k, v in sorted(groups.items())},
        "labels": sorted(allowed),
        "ready_for_pilot": not thin and not errors and len(all_groups) >= args.min_groups,
        "below_threshold": thin,
        "errors": errors[:40],
        "error_count": len(errors),
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
