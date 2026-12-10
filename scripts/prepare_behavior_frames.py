"""按时间位置从每段视频抽固定数量的帧，输出 ImageFolder 兼容目录。

产出结构是两层 `output/<label>/<sample_id>_<n>.jpg`，这是 ImageFolder 直接可读
的布局，也让 train_behavior_baseline.py 的计数逻辑能数到图。

抽帧位置默认取时长的 30% / 50% / 70%，与《行为数据采集说明》里「中间帧、1/3 帧、
2/3 帧各一张」一致；早期实现用 `fps=3 -frames:v 3`，实际只截到开头 1 秒，
会把片段中最有代表性的部分丢掉。

需要系统 ffmpeg 与 ffprobe。
"""

from __future__ import annotations

import argparse
import csv
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path


def duration_of(ffmpeg: str, ffprobe: str | None, path: Path) -> float:
    """取视频时长（秒）。优先 ffprobe，没有就解析 ffmpeg 的 stderr，读不到返回 0。"""
    if ffprobe:
        command = [
            ffprobe, "-v", "error", "-show_entries", "format=duration",
            "-of", "default=noprint_wrappers=1:nokey=1", str(path),
        ]
        result = subprocess.run(command, capture_output=True, text=True, check=False)
        try:
            return float(result.stdout.strip())
        except (TypeError, ValueError):
            pass
    # 没有 ffprobe 时退回解析 `ffmpeg -i` 的元数据输出；这条路径不需要输出文件
    probe = subprocess.run(
        [ffmpeg, "-hide_banner", "-i", str(path)], capture_output=True, text=True, check=False
    )
    match = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", probe.stderr)
    if not match:
        return 0.0
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def extract(
    ffmpeg: str, ffprobe: str | None, source: Path, target_dir: Path, sample_id: str,
    count: int, positions: tuple[float, ...], size: int, native: bool = False,
) -> int:
    """从一个视频抽 count 张帧，返回成功写出的张数。"""
    target_dir.mkdir(parents=True, exist_ok=True)
    total = duration_of(ffmpeg, ffprobe, source)
    written = 0
    for index in range(count):
        ratio = positions[min(index, len(positions) - 1)]
        # 时长为 0（读不到元数据）时退回按帧序号顺序抽，至少不产出空目录
        seek = ["-ss", f"{total * ratio:.3f}"] if total > 0 else ["-vf", f"select=eq(n\\,{index * 10})"]
        # native 保留原始分辨率：先裁到主体再缩放，比整幅压到 256 保留更多主体像素
        scale = [] if native else [
            "-vf", f"scale={size}:{size}:force_original_aspect_ratio=decrease,"
                   f"pad={size}:{size}:(ow-iw)/2:(oh-ih)/2",
        ]
        command = [
            ffmpeg, "-hide_banner", "-loglevel", "error", "-y", *seek, "-i", str(source),
            "-frames:v", "1", *scale,
            str(target_dir / f"{sample_id}_{index + 1:02d}.jpg"),
        ]
        if subprocess.run(command, check=False, capture_output=True).returncode == 0:
            written += 1
    return written


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("manifest", help="切分后的 csv（需含 path / label / sample_id）")
    parser.add_argument("root", help="数据集根目录，path 列相对它解析")
    parser.add_argument("output", help="输出目录，产出 <label>/<sample_id>_<n>.jpg")
    parser.add_argument("--frames", type=int, default=3)
    parser.add_argument("--size", type=int, default=256)
    parser.add_argument("--native", action="store_true",
                        help="保留原始分辨率，不做缩放与补边；配合 crop_behavior_frames 使用")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--exclude", nargs="*", default=[], help="跳过这些类别，如 other")
    parser.add_argument("--ffmpeg", help="ffmpeg 可执行文件路径；PATH 里没有时用它")
    args = parser.parse_args()

    manifest, root, output = Path(args.manifest), Path(args.root), Path(args.output)
    ffmpeg = args.ffmpeg or shutil.which("ffmpeg")
    ffprobe = shutil.which("ffprobe")
    if not ffmpeg:
        print("找不到 ffmpeg，请安装或用 --ffmpeg 指定路径")
        return 1
    if not ffprobe:
        print("提示：未找到 ffprobe，改用 ffmpeg 元数据解析时长")

    with manifest.open("r", encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))

    # 均匀落在片段内部：3 帧 -> 25%/50%/75%，5 帧 -> 17%~83%，避免取到片头黑场
    positions = tuple((index + 1) / (args.frames + 1) for index in range(args.frames))
    done = failed = empty = 0
    empty_ids: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        jobs = {}
        for row in rows:
            if row["label"] in args.exclude:
                continue
            source = root / row["path"]
            if not source.exists():
                print(f"缺少视频: {source}")
                failed += 1
                continue
            jobs[pool.submit(
                extract, ffmpeg, ffprobe, source, output / row["label"], row["sample_id"],
                args.frames, positions, args.size, args.native,
            )] = row["sample_id"]
        for future in as_completed(jobs):
            count = future.result()
            if count == 0:
                empty += 1
                empty_ids.append(jobs[future])
            else:
                done += 1

    per_class: dict[str, int] = {}
    for image in output.rglob("*.jpg"):
        per_class[image.parent.name] = per_class.get(image.parent.name, 0) + 1
    print(f"完成 {done} 段、截断 {empty} 段、缺失或失败 {failed} 段")
    print("每类帧数: " + ", ".join(f"{k}={v}" for k, v in sorted(per_class.items())))
    if empty_ids:
        print("抽不到帧的样本: " + ", ".join(empty_ids[:20]))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
