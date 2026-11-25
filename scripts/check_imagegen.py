"""图生图链路自检：不启动服务，直接跑 provider 探测 + 真实生成 + 切片。

用法（在仓库根目录）：
    python scripts/check_imagegen.py                     # 只看状态
    python scripts/check_imagegen.py path/to/pet.jpg     # 真跑一次「照片 → 立绘 → 切片」
    python scripts/check_imagegen.py pet.jpg --no-slice  # 只验生图，不切片

为什么需要这个脚本：hatch() 只在 FastAPI 里被调用，出问题时前端只能看到一句
「生成失败」，分不清是 Key 错了、模型没开通、还是切片脚本出错。这里把每一步
拆开打印，报错直接指到该去控制台点哪一下。

注意：真实调用会按张计费（约 0.2 元/张），脚本默认先做一次 dry-run 探测。
"""
from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

from app.paths import env_file  # noqa: E402


def load_env() -> Path:
    path = env_file()
    if not path.exists():
        print(f"× 找不到 .env：{path}")
        print("  从 backend/.env.example 复制一份再填 Key")
        raise SystemExit(1)
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))
    return path


def main() -> int:
    env = load_env()
    print(f".env: {env}\n")

    from app import imagegen

    status = imagegen.provider_status()
    print("provider 状态：")
    print(json.dumps(status, ensure_ascii=False, indent=2))
    print()

    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        print("只做了探测。要真跑一次：python scripts/check_imagegen.py <宠物照片>")
        return 0

    photo = Path(args[0]).expanduser().resolve()
    if not photo.exists():
        print(f"× 照片不存在：{photo}")
        return 1
    species = "dog" if "--dog" in sys.argv else "cat"
    print(f"参考照片：{photo.name}（{photo.stat().st_size // 1024} KB），物种={species}")

    b64 = base64.b64encode(photo.read_bytes()).decode("utf-8")
    suffix = photo.suffix.lstrip(".").lower() or "png"
    if suffix == "jpg":
        suffix = "jpeg"
    data_url = f"data:image/{suffix};base64,{b64}"

    try:
        result = imagegen.hatch([data_url], species, label="自检形象")
    except Exception as exc:  # noqa: BLE001 - 自检脚本要把原始错误原样打出来
        print(f"\n× 失败：{type(exc).__name__}: {exc}")
        return 2

    print("\n结果：")
    print(json.dumps(result, ensure_ascii=False, indent=2))

    prefix = result["skin"]["prefix"]
    print("\n三层贴图：")
    missing = 0
    for part in ("head", "body", "tail"):
        f = imagegen.RIG_DIR / f"{prefix}-{part}.png"
        if f.exists():
            print(f"  ✓ {part:5s} {f.stat().st_size // 1024} KB  {f.name}")
        else:
            print(f"  × {part:5s} 缺失")
            missing += 1
    print(f"\n目录：{imagegen.RIG_DIR}")
    return 1 if missing else 0


if __name__ == "__main__":
    raise SystemExit(main())
