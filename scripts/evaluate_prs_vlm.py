#!/usr/bin/env python3
"""Run local PRS regression frames through the configured Pawlogue VLM API."""

from __future__ import annotations

import argparse
import base64
import csv
import json
import mimetypes
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path


def post(base: str, path: str, body: dict, token: str = "", retries: int = 2) -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    for attempt in range(retries + 1):
        request = urllib.request.Request(
            base.rstrip("/") + "/api/v1" + path,
            data=json.dumps(body).encode(),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=90) as response:
                return json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            payload = exc.read().decode("utf-8", "replace")
            if exc.code in {429, 500, 502, 503, 504} and attempt < retries:
                time.sleep(2 ** attempt)
                continue
            try:
                return json.loads(payload)
            except json.JSONDecodeError:
                return {"code": exc.code, "message": str(exc)}
        except Exception as exc:
            if attempt < retries:
                time.sleep(2 ** attempt)
                continue
            return {"code": "error", "message": str(exc)[:300]}
    return {"code": "error", "message": "request retries exhausted"}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the local PRS VLM regression set")
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--species", choices=["cat", "dog"], default="dog")
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--start", type=int, default=1, help="从清单第几条开始（从 1 计数）")
    parser.add_argument("--manifest", default="data/behavior/prs-regression-24.csv")
    parser.add_argument("--frames", default="data/behavior/processed/prs-regression-24")
    parser.add_argument("--videos", help="视频目录；启用后按视频时长的 15%%、50%%、85%% 取三帧")
    parser.add_argument("--ffmpeg", default="ffmpeg", help="ffmpeg 可执行文件路径")
    parser.add_argument("--output", default="runs/behavior/prs-vlm-predictions.csv")
    parser.add_argument("--delay", type=float, default=1.0, help="每次视觉请求后的等待秒数")
    parser.add_argument("--append", action="store_true", help="追加到已有 CSV，配合 --start 断点续跑")
    parser.add_argument(
        "--allow-degraded",
        action="store_true",
        help="允许记录规则降级结果；默认遇到降级即停止，避免误当模型准确率",
    )
    args = parser.parse_args()

    login = post(args.base, "/auth/demo-login", {})
    token = ((login.get("data") or {}).get("access_token") or "")
    if not token:
        raise SystemExit(f"Demo login failed: {login.get('message', login)}")

    with Path(args.manifest).open("r", encoding="utf-8-sig", newline="") as source:
        all_rows = list(csv.DictReader(source))
        start = max(0, args.start - 1)
        rows = all_rows[start : start + args.limit]

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "sample_id", "source_label", "project_use", "group_id", "species",
        "predicted_behavior", "confidence", "reason", "degraded", "provider",
        "status", "message", "human_reviewed", "human_label", "correction_needed",
    ]
    append_to_existing = args.append and output.exists() and output.stat().st_size > 0
    existing_ids: set[str] = set()
    if append_to_existing:
        with output.open("r", encoding="utf-8-sig", newline="") as existing:
            existing_ids = {row["sample_id"] for row in csv.DictReader(existing) if row.get("sample_id")}
        rows = [row for row in rows if row["sample_id"] not in existing_ids]
        if not rows:
            print("No new samples to evaluate; existing output already contains this range.")
            return 0
    mode = "a" if append_to_existing else "w"
    with output.open(mode, encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        if not append_to_existing:
            writer.writeheader()
        for index, row in enumerate(rows, 1):
            if args.videos:
                video = Path(args.videos) / f"{row['sample_id']}.mp4"
                frames = []
                for fraction in (0.15, 0.5, 0.85):
                    decoded = subprocess.run([
                        args.ffmpeg, "-v", "error", "-ss", str(float(row['duration_sec']) * fraction),
                        "-i", str(video), "-frames:v", "1", "-vf", "scale=960:-2",
                        "-f", "image2pipe", "-vcodec", "mjpeg", "-",
                    ], capture_output=True, check=True, timeout=30)
                    if not decoded.stdout:
                        raise SystemExit(f"No frame decoded: {row['sample_id']}")
                    frames.append("data:image/jpeg;base64," + base64.b64encode(decoded.stdout).decode())
                visual_input = {"frames": frames}
            else:
                image = Path(args.frames) / f"{row['sample_id']}.jpg"
                mime = mimetypes.guess_type(image.name)[0] or "image/jpeg"
                frame = f"data:{mime};base64,{base64.b64encode(image.read_bytes()).decode()}"
                visual_input = {"frame": frame}
            print(f"[{index:02d}/{len(rows)}] {row['sample_id']}", flush=True)
            result = {}
            data = {}
            for recognition_attempt in range(3):
                result = post(
                    args.base,
                    "/ai/recognize",
                    {**visual_input, "species": args.species, "persist": False},
                    token,
                )
                data = result.get("data") or {}
                if not data.get("degraded") and result.get("code") != 4101:
                    break
                if recognition_attempt < 2:
                    time.sleep(2 ** recognition_attempt)
            event = data.get("event") or {}
            if data.get("degraded") and not args.allow_degraded:
                raise SystemExit(
                    "视觉接口正在走 demo 规则降级，已停止评测。请给启动后端的同一终端配置视觉模型环境变量，"
                    "或仅为调试显式传 --allow-degraded；降级输出不得计入识别准确率。"
                )
            writer.writerow({
                "sample_id": row["sample_id"], "source_label": row["source_label"],
                "project_use": row["project_use"], "group_id": row["dog_id"], "species": args.species,
                "predicted_behavior": event.get("behavior_code", ""),
                "confidence": event.get("confidence", ""), "reason": event.get("reason", ""),
                "degraded": data.get("degraded", ""), "provider": data.get("provider", ""),
                "status": result.get("code", ""), "message": result.get("message", ""),
                "human_reviewed": "false", "human_label": "", "correction_needed": "",
            })
            target.flush()
            if index < len(rows) and args.delay > 0:
                time.sleep(args.delay)

    print(f"Results written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
