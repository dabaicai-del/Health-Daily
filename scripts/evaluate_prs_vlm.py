#!/usr/bin/env python3
"""Run local PRS regression frames through the configured Pawnews VLM API."""

from __future__ import annotations

import argparse
import base64
import csv
import json
import mimetypes
import urllib.error
import urllib.request
from pathlib import Path


def post(base: str, path: str, body: dict, token: str = "") -> dict:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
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
        try:
            return json.loads(exc.read().decode("utf-8", "replace"))
        except json.JSONDecodeError:
            return {"code": exc.code, "message": str(exc)}
    except Exception as exc:
        return {"code": "error", "message": str(exc)[:300]}


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the local PRS VLM regression set")
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    parser.add_argument("--species", choices=["cat", "dog"], default="dog")
    parser.add_argument("--limit", type=int, default=24)
    parser.add_argument("--manifest", default="data/behavior/prs-regression-24.csv")
    parser.add_argument("--frames", default="data/behavior/processed/prs-regression-24")
    parser.add_argument("--output", default="runs/behavior/prs-vlm-predictions.csv")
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
        rows = list(csv.DictReader(source))[: args.limit]

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "sample_id", "source_label", "project_use", "group_id", "species",
        "predicted_behavior", "confidence", "reason", "degraded", "provider",
        "status", "message", "human_reviewed", "human_label", "correction_needed",
    ]
    with output.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=fields)
        writer.writeheader()
        for index, row in enumerate(rows, 1):
            image = Path(args.frames) / f"{row['sample_id']}.jpg"
            mime = mimetypes.guess_type(image.name)[0] or "image/jpeg"
            frame = f"data:{mime};base64,{base64.b64encode(image.read_bytes()).decode()}"
            print(f"[{index:02d}/{len(rows)}] {row['sample_id']}", flush=True)
            result = post(
                args.base,
                "/ai/recognize",
                {"frame": frame, "species": args.species, "persist": False},
                token,
            )
            data = result.get("data") or {}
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

    print(f"Results written to {output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
