"""从每段视频均匀抽取三帧，输出 ImageFolder 兼容目录。需要系统 ffmpeg。"""
from __future__ import annotations

import csv
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 4:
        print("用法: python scripts/prepare_behavior_frames.py split.csv dataset_root output_dir")
        return 2
    manifest, root, output = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        print("找不到 ffmpeg，请安装后重试")
        return 1
    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    failures = 0
    for row in rows:
        source = root / row["path"]
        target = output / row["label"] / row["sample_id"]
        target.mkdir(parents=True, exist_ok=True)
        if not source.exists():
            print(f"缺少视频: {source}")
            failures += 1
            continue
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-i", str(source),
            "-vf", "fps=3,scale=256:256:force_original_aspect_ratio=decrease,pad=256:256:(ow-iw)/2:(oh-ih)/2",
            "-frames:v", "3", str(target / "%02d.jpg"),
        ]
        if subprocess.run(command, check=False).returncode != 0:
            print(f"抽帧失败: {source}")
            failures += 1
    print(f"完成 {len(rows) - failures}/{len(rows)} 段")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
