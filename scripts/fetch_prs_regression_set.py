#!/usr/bin/env python3
"""Download the small PRS behaviour regression subset listed in the repo.

The selected CSV is committed, while downloaded videos stay under the ignored
data/behavior/raw directory. Video rights remain subject to each original
source recorded by the PRS manifest; use this helper for local research only.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
from pathlib import Path
from urllib.request import urlopen


BASE_URL = (
    "https://huggingface.co/datasets/melodyyyyy123/PRS-Group28-data/"
    "resolve/main/data/dog_behavior/{clip_id}.mp4?download=true"
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    parser = argparse.ArgumentParser(description="下载 PRS 24 段本地回归样本")
    parser.add_argument(
        "--manifest",
        default="data/behavior/prs-regression-24.csv",
        help="仓库内的候选清单",
    )
    parser.add_argument(
        "--output",
        default="data/behavior/raw/prs-group28/regression-24",
        help="本地视频目录（默认被 gitignore）",
    )
    args = parser.parse_args()

    manifest = Path(args.manifest)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    with manifest.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))

    downloaded = 0
    for index, row in enumerate(rows, 1):
        clip_id = row["sample_id"]
        target = output / f"{clip_id}.mp4"
        if target.exists() and target.stat().st_size > 0:
            print(f"[{index:02d}/{len(rows)}] 已存在 {target.name}")
            continue

        print(f"[{index:02d}/{len(rows)}] 下载 {target.name}")
        with urlopen(BASE_URL.format(clip_id=clip_id), timeout=60) as response:
            target.write_bytes(response.read())
        downloaded += 1

    hash_file = output / "sha256.csv"
    with hash_file.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(["sample_id", "sha256", "bytes"])
        for video in sorted(output.glob("*.mp4")):
            writer.writerow([video.stem, sha256(video), video.stat().st_size])

    print(f"完成：新增 {downloaded} 段，共 {len(list(output.glob('*.mp4')))} 段")
    print(f"哈希清单：{hash_file}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
