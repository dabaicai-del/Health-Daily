#!/usr/bin/env python3
"""Prepare a source-attributed public pet-video smoke-test manifest.

Downloads only explicitly listed public clips. It does not scrape search pages,
infer labels from titles, redistribute media, or use the clips for training.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path
from urllib.request import Request, urlopen


FIELDS = (
    "sample_id", "path", "label", "group_id", "species", "source_url",
    "license", "license_url", "reviewed", "sha256",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--download", action="store_true", help="download listed assets into --out/ clips")
    args = parser.parse_args()

    with args.manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        parser.error("清单没有样本")
    group_labels: dict[str, str] = {}
    for row in rows:
        required_fields = ("sample_id", "label", "group_id", "species", "source_url", "license", "license_url", "reviewed")
        missing = [key for key in required_fields if not row.get(key, "").strip()]
        if missing:
            parser.error(f"{row.get('sample_id', '(unknown)')} 缺字段: {', '.join(missing)}")
        if row["species"] not in {"cat", "dog"}:
            parser.error(f"{row['sample_id']} species 必须是 cat 或 dog")
        if row["reviewed"].lower() not in {"true", "false"}:
            parser.error(f"{row['sample_id']} reviewed 必须是 true 或 false")
        previous = group_labels.setdefault(row["group_id"], row["label"])
        if previous != row["label"]:
            parser.error(
                f"同一 group_id ({row['group_id']}) 有多个标签。按原视频分组时，先裁成单一主行为片段。"
            )

    args.out.mkdir(parents=True, exist_ok=True)
    clips_dir = args.out / "clips"
    output_rows = []
    hashes_by_group: dict[str, str] = {}
    for row in rows:
        target = clips_dir / f"{row['sample_id']}.mp4"
        if args.download and not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            request = Request(row["source_url"], headers={"User-Agent": "PawlogueEvaluation/1.0"})
            try:
                with urlopen(request, timeout=30) as response, target.open("wb") as output:
                    while chunk := response.read(1024 * 1024):
                        output.write(chunk)
            except Exception as error:
                target.unlink(missing_ok=True)
                raise SystemExit(f"下载失败 {row['sample_id']}: {type(error).__name__}: {error}")
        if target.exists():
            row["path"] = str(target.relative_to(args.out)).replace("\\", "/")
            row["sha256"] = sha256(target)
            previous_hash = hashes_by_group.setdefault(row["group_id"], row["sha256"])
            if previous_hash != row["sha256"]:
                parser.error(
                    f"同一 group_id ({row['group_id']}) 下载出不同视频内容，请检查 source_url 与分组。"
                )
        else:
            row["sha256"] = ""
        output_rows.append({key: row.get(key, "") for key in FIELDS})

    output = args.out / "manifest.csv"
    with output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(output_rows)
    print(f"清单已写入 {output}，素材数 {len(output_rows)}")
    if any(row["reviewed"].lower() != "true" for row in output_rows):
        print("注意：存在未人工复核样本。它们只能用于流程烟雾测试，不能报告为人工真值准确率。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
