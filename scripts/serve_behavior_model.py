"""把训练好的行为基线跑成一个本地推理服务（可选，不进产品安装包）。

为什么单独一个服务而不是并进后端：
  后端是 FastAPI + 标准库，安装包里没有 torch；为了一个实验性分类器把整个
  PyTorch 塞进桌面安装包（几百 MB）不划算。所以这里用标准库 http.server 起一个
  只在本机监听的端口，需要时手动启动，产品侧的 `/ai/recognize` 完全不受影响。

它只返回**三分类粗判**（active / resting / eating_drinking）与各类概率。不返回
`unknown`，拒识由调用方按置信度阈值决定 —— 把阈值放进来会让这个服务看起来比
它实际能做的高明。

用法：
  python scripts/serve_behavior_model.py --model models/behavior-prs/model.pt --port 8010

  curl -X POST http://127.0.0.1:8010/predict \
       -H "Content-Type: application/json" \
       -d "{\"frame\": \"data:image/jpeg;base64,...\"}"
"""

from __future__ import annotations

import argparse
import base64
import io
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

STATE: dict = {}


def load(model_path: Path, nn, models):
    import torch

    bundle = torch.load(model_path, map_location="cpu", weights_only=True)
    classes = bundle["classes"]
    arch = bundle.get("architecture", "mobilenet_v3_small")
    if arch == "mobilenet_v3_small":
        model = models.mobilenet_v3_small(weights=None)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    elif arch == "mobilenet_v3_large":
        model = models.mobilenet_v3_large(weights=None)
        model.classifier[3] = nn.Linear(model.classifier[3].in_features, len(classes))
    elif arch == "resnet18":
        model = models.resnet18(weights=None)
        model.fc = nn.Linear(model.fc.in_features, len(classes))
    else:
        raise ValueError(f"不支持的 architecture: {arch}")
    model.load_state_dict(bundle["state_dict"])
    model.eval()
    STATE.update({
        "torch": torch, "model": model, "classes": classes,
        "size": int(bundle.get("input_size", 224)),
        "mean": bundle.get("mean", [0.485, 0.456, 0.406]),
        "std": bundle.get("std", [0.229, 0.224, 0.225]),
        "arch": arch,
    })


def predict(data_url: str) -> dict:
    import torch
    from PIL import Image
    from torchvision import transforms

    header, _, encoded = data_url.partition(",")
    if "base64" not in header or not encoded:
        raise ValueError("frame 需为 dataURL")
    raw = base64.b64decode(encoded)
    image = Image.open(io.BytesIO(raw)).convert("RGB")
    size = STATE["size"]
    tf = transforms.Compose([
        transforms.Resize((size, size)),
        transforms.ToTensor(),
        transforms.Normalize(STATE["mean"], STATE["std"]),
    ])
    model, classes = STATE["model"], STATE["classes"]
    with torch.no_grad():
        probs = model(tf(image).unsqueeze(0)).softmax(1)[0].tolist()
    ranked = sorted(zip(classes, probs), key=lambda item: item[1], reverse=True)
    return {
        "behavior_code": ranked[0][0],
        "confidence": round(ranked[0][1], 4),
        "probabilities": {name: round(value, 4) for name, value in ranked},
        "labels": classes,
        "architecture": STATE["arch"],
    }


class Handler(BaseHTTPRequestHandler):
    def _send(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802  标准库约定的大写方法名
        if self.path == "/health":
            self._send(200, {"ok": True, "labels": STATE["classes"]})
        else:
            self._send(404, {"code": 4004, "message": "只有 /health 与 /predict"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/predict":
            self._send(404, {"code": 4004, "message": "只有 /health 与 /predict"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length) or b"{}")
            frame = payload.get("frame")
            if not isinstance(frame, str):
                self._send(400, {"code": 4001, "message": "frame 必须是 dataURL 字符串"})
                return
            self._send(200, {"code": 0, "data": predict(frame)})
        except Exception as error:  # 单帧解码/推理失败不应拖垮服务
            self._send(400, {"code": 4001, "message": f"{type(error).__name__}: {error}"})

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[serve] {self.address_string()} {format % args}")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--host", default="127.0.0.1", help="默认只监听本机")
    parser.add_argument("--port", type=int, default=8010)
    args = parser.parse_args()

    try:
        import torch  # noqa: F401
        from torch import nn
        from torchvision import models
    except ImportError:
        print("缺少推理依赖，请安装 backend/requirements-train.txt")
        return 2
    if not args.model.exists():
        print(f"模型不存在: {args.model}")
        return 1

    load(args.model, nn, models)
    print(f"已加载 {args.model} · 类别 {STATE['classes']} · 主干 {STATE['arch']}")
    print(f"只监听 http://{args.host}:{args.port} · 这是实验服务，不是产品接口")
    server = ThreadingHTTPServer((args.host, args.port), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
