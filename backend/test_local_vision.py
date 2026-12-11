#!/usr/bin/env python3
"""本机基线视觉通道的独立自测：不依赖 torch / 真模型，用假推理服务验证映射与拒识纪律。

跑法：cd backend && python test_local_vision.py
覆盖：未配置 / 服务不可达 / 服务报错 / active 高置信 / resting 与 eating_drinking 一律拒识 /
      置信度阈值 / provider_status 如实反映能力边界。
"""
from __future__ import annotations

import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from app import ai

PASSED = 0
FAILED = 0


def check(name: str, cond: bool, detail: str = "") -> None:
    global PASSED, FAILED
    if cond:
        PASSED += 1
        print(f"  PASS  {name}")
    else:
        FAILED += 1
        print(f"  FAIL  {name} {detail}")


class FakeVision(BaseHTTPRequestHandler):
    """按 last_response 返回固定结果，便于逐项验证。"""
    last_response: dict = {}

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        self.rfile.read(length)
        body = json.dumps(FakeVision.last_response, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        pass


def result(behavior: str, confidence: float) -> dict:
    return {"code": 0, "data": {
        "behavior_code": behavior, "confidence": confidence,
        "probabilities": {behavior: confidence}, "labels": ["active", "resting", "eating_drinking"],
        "architecture": "mobilenet_v3_small",
    }}


FRAME = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAg="


def main() -> int:
    global PASSED, FAILED
    env_keys = (ai.LOCAL_VISION_ENV, ai.LOCAL_VISION_MIN_ENV)
    saved = {key: os.environ.get(key) for key in env_keys}

    print("== 1. 通道关闭与不可用 ==")
    os.environ.pop(ai.LOCAL_VISION_ENV, None)
    check("未配置时不做判定", ai.recognize_frames([FRAME], "cat") is None)
    check("未配置时状态如实", ai.provider_status()["vision_kind"] == "none"
          and ai.provider_status()["vision"] is False)

    os.environ[ai.LOCAL_VISION_ENV] = "http://127.0.0.1:1"
    check("服务不可达时返回 None（交给 4101）", ai.recognize_frames([FRAME], "cat") is None)
    status = ai.provider_status()
    check("配置后状态标为 local_baseline 且 capability 是粗判",
          status["vision_kind"] == "local_baseline" and "vision_coarse" in status["capabilities"],
          str(status))

    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeVision)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    os.environ[ai.LOCAL_VISION_ENV] = url

    print("== 2. 映射与拒识 ==")
    FakeVision.last_response = result("active", 0.93)
    out = ai.recognize_frames([FRAME], "cat")
    check("active 高置信映射为「活动中」",
          out is not None and out["behavior_code"] == "active" and out["bucket"] == "watch",
          str(out))
    check("标记来源为本地基线", out is not None and out["model"] == "local_baseline")

    for behavior in ("resting", "eating_drinking"):
        FakeVision.last_response = result(behavior, 0.99)
        out = ai.recognize_frames([FRAME], "cat")
        check(f"{behavior} 不猜测为其它行为，一律拒识",
              out is not None and out["behavior_code"] == "unknown" and out["confidence"] == 0.0,
              str(out))

    FakeVision.last_response = result("active", 0.61)
    out = ai.recognize_frames([FRAME], "cat")
    check("低于默认阈值 0.8 时拒识",
          out is not None and out["behavior_code"] == "unknown", str(out))

    os.environ[ai.LOCAL_VISION_MIN_ENV] = "0.5"
    out = ai.recognize_frames([FRAME], "cat")
    check("阈值可配置，调低后才放行", out is not None and out["behavior_code"] == "active", str(out))
    os.environ[ai.LOCAL_VISION_MIN_ENV] = "0.8"

    print("== 3. 异常返回 ==")
    FakeVision.last_response = {"code": 4001, "message": "frame 必须是 dataURL"}
    check("服务返回业务错误时不做判定", ai.recognize_frames([FRAME], "cat") is None)
    FakeVision.last_response = {"code": 0, "data": {"behavior_code": "active", "confidence": "NaN"}}
    check("置信度非法时不做判定", ai.recognize_frames([FRAME], "cat") is None)
    check("无帧时不请求服务", ai.recognize_frames([], "cat") is None)

    server.shutdown()
    server.server_close()
    for key, value in saved.items():
        if value is None:
            os.environ.pop(key, None)
        else:
            os.environ[key] = value

    print(f"\n结果：{PASSED} 通过 / {FAILED} 失败")
    return 1 if FAILED else 0


if __name__ == "__main__":
    raise SystemExit(main())
