#!/usr/bin/env python3
"""Download PRS Group 28 behaviour clips listed in the committed manifests.

The manifest CSV is committed, while downloaded videos stay under the ignored
data/behavior/raw directory. Video rights remain subject to each original
source recorded by the PRS manifest; use this helper for local research only.

Two download scopes are supported:

* default -- only the 24-clip regression subset in data/behavior/prs-regression-24.csv
* --all     -- every clip marked valid=1 in the upstream manifest (196 clips)

Requests go to the upstream host first and fall back to a public mirror when the
upstream host is unreachable, which is common behind corporate proxies.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from urllib.error import URLError
from urllib.request import Request, urlopen

UPSTREAM = (
    "https://huggingface.co/datasets/melodyyyyy123/PRS-Group28-data/"
    "resolve/main/data/dog_behavior/{clip_id}.mp4?download=true"
)
MIRROR = (
    "https://hf-mirror.com/datasets/melodyyyyy123/PRS-Group28-data/"
    "resolve/main/data/dog_behavior/{clip_id}.mp4"
)

# Clips in the upstream manifest are between 1.3 s and 10.4 s; anything far
# smaller than this is a truncated transfer rather than a real clip.
MIN_BYTES = 40 * 1024
CHUNK = 1024 * 1024


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as source:
        for chunk in iter(lambda: source.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch(url: str, target: Path, timeout: int) -> int:
    """Stream one clip to disk atomically, returning the byte count."""
    partial = target.with_suffix(target.suffix + ".part")
    request = Request(url, headers={"User-Agent": "pawnews-dataset-fetch/1.0"})
    written = 0
    with urlopen(request, timeout=timeout) as response, partial.open("wb") as sink:
        while True:
            block = response.read(CHUNK)
            if not block:
                break
            sink.write(block)
            written += len(block)
    if written < MIN_BYTES:
        partial.unlink(missing_ok=True)
        raise ValueError(f"片段过小（{written} 字节），判定为截断")
    partial.replace(target)
    return written


def download_one(clip_id: str, output: Path, tries: int, timeout: int, use_mirror: bool) -> str:
    target = output / f"{clip_id}.mp4"
    if target.exists() and target.stat().st_size >= MIN_BYTES:
        return f"skip {clip_id}"

    hosts = [UPSTREAM.format(clip_id=clip_id)]
    if use_mirror:
        hosts.append(MIRROR.format(clip_id=clip_id))

    last = "unknown"
    for attempt in range(1, tries + 1):
        for host in hosts:
            try:
                fetch(host, target, timeout)
                return f"ok   {clip_id}"
            except (URLError, ValueError, TimeoutError, OSError) as error:
                last = f"{type(error).__name__}: {error}"
        if attempt < tries:
            time.sleep(1.5 * attempt)
    return f"fail {clip_id} ({last})"


def main() -> int:
    parser = argparse.ArgumentParser(description="下载 PRS Group 28 行为片段")
    parser.add_argument(
        "--manifest",
        default="data/behavior/prs-regression-24.csv",
        help="仓库内的候选清单",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="下载上游清单里全部 valid=1 片段（196 段，约 260 MB）",
    )
    parser.add_argument(
        "--output",
        default="data/behavior/raw/prs-group28/regression-24",
        help="本地视频目录（默认被 gitignore）",
    )
    parser.add_argument("--workers", type=int, default=8, help="并发下载数")
    parser.add_argument("--tries", type=int, default=3, help="单段重试次数")
    parser.add_argument("--timeout", type=int, default=60, help="单次请求超时秒数")
    parser.add_argument(
        "--no-mirror",
        action="store_true",
        help="只走上游地址，不回退镜像",
    )
    args = parser.parse_args()

    manifest = Path(args.manifest)
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)

    with manifest.open("r", encoding="utf-8-sig", newline="") as source:
        rows = list(csv.DictReader(source))

    if args.all:
        # The committed regression CSV uses sample_id; the upstream manifest
        # uses clip_id and carries the valid flag.
        picked = [r for r in rows if r.get("valid", "1") == "1"]
        id_field = "clip_id" if "clip_id" in rows[0] else "sample_id"
        clip_ids = [r[id_field] for r in picked]
    else:
        clip_ids = [r["sample_id"] for r in rows]

    print(f"清单 {manifest}：{len(clip_ids)} 段，输出 {output}")
    ok = skip = fail = 0
    failures: list[str] = []
    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {
            pool.submit(
                download_one, clip_id, output, args.tries, args.timeout, not args.no_mirror
            ): clip_id
            for clip_id in clip_ids
        }
        for done, future in enumerate(as_completed(futures), 1):
            line = future.result()
            if line.startswith("ok"):
                ok += 1
            elif line.startswith("skip"):
                skip += 1
            else:
                fail += 1
                failures.append(line)
            if done % 10 == 0 or done == len(clip_ids):
                print(f"[{done:03d}/{len(clip_ids)}] 新增 {ok} 复用 {skip} 失败 {fail}")

    hash_file = output / "sha256.csv"
    with hash_file.open("w", encoding="utf-8", newline="") as sink:
        writer = csv.writer(sink)
        writer.writerow(["sample_id", "sha256", "bytes"])
        for video in sorted(output.glob("*.mp4")):
            writer.writerow([video.stem, sha256(video), video.stat().st_size])

    total = len(list(output.glob("*.mp4")))
    print(f"完成：新增 {ok}、已存在 {skip}、失败 {fail}，目录内共 {total} 段")
    print(f"哈希清单：{hash_file}")
    if failures:
        print("失败清单：")
        for line in failures[:20]:
            print(" ", line)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
