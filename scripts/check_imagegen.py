"""图生图链路自检：不启动服务，直接跑 provider 探测 + 真实生成 + 切片。

用法（在仓库根目录）：
    python scripts/check_imagegen.py                     # 只看状态
    python scripts/check_imagegen.py path/to/pet.jpg     # 真跑一次「照片 → 立绘 → 切片」
    python scripts/check_imagegen.py pet.jpg --describe  # 只跑识图，看模型读懂了什么
    python scripts/check_imagegen.py pet.jpg --no-slice  # 只验生图，不切片

为什么需要这个脚本：hatch() 只在 FastAPI 里被调用，出问题时前端只能看到一句
「生成失败」，分不清是 Key 错了、模型没开通、还是切片脚本出错。这里把每一步
拆开打印，报错直接指到该去控制台点哪一下。

`--describe` 是排查「画得不像」的第一站：智谱这条路是「先描述、再画」，
如果描述里丢了花色斑纹，出图就一定不像，而这时生图和切片都是成功的，
只看结果会误判成模型不行。

费用：zhipu 是免费模型，随便跑；ark 按张计费（约 0.2 元/张），少跑几次。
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

    # 识图单独可跑：zhipu 路线里「读懂照片」和「画出来」是两个模型，
    # 出图不像时先看这一步，能立刻分清是识别丢信息还是画的时候跑偏。
    if "--describe" in sys.argv:
        if not imagegen._zhipu_key():
            print("× --describe 只适用智谱路线，当前没有 ZHIPU_API_KEY")
            return 1
        try:
            print(f"\n识图模型：{imagegen._zhipu_vlm_model()}")
            print("读到的外观：", imagegen._zhipu_describe(photo))
        except Exception as exc:  # noqa: BLE001
            print(f"\n× 识图失败：{type(exc).__name__}: {exc}")
            return 2
        return 0

    b64 = base64.b64encode(photo.read_bytes()).decode("utf-8")
    suffix = photo.suffix.lstrip(".").lower() or "png"
    if suffix == "jpg":
        suffix = "jpeg"
    data_url = f"data:image/{suffix};base64,{b64}"

    # 只验生图：直接在临时文件上跑一次对应 provider，不碰切片、不注册皮肤
    if "--no-slice" in sys.argv:
        import tempfile

        provider = imagegen._detect_provider()
        print(f"\n只验生图，provider={provider}")
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / f"src.{suffix}"
            src.write_bytes(photo.read_bytes())
            dest = Path(tmp) / "art.png"
            try:
                if provider == "zhipu":
                    imagegen._zhipu_generate(src, dest, species)
                elif provider == "ark":
                    imagegen._ark_generate(src, dest)
                elif provider == "jimeng":
                    imagegen._jimeng_generate(src, dest)
                elif provider == "wanxiang":
                    imagegen._wanxiang_generate(src, dest)
                else:
                    print("× 当前是 demo 降级态，没有可调用的真实服务")
                    return 1
            except Exception as exc:  # noqa: BLE001
                print(f"× 生图失败：{type(exc).__name__}: {exc}")
                return 2
            if not dest.exists() or dest.stat().st_size < 1024:
                print("× 生图返回了空文件")
                return 2
            from PIL import Image  # 只在看尺寸时用到，不让脚本顶层的依赖变重

            with Image.open(dest) as img:
                print(f"✓ 出图成功：{img.size[0]}x{img.size[1]}，{dest.stat().st_size // 1024} KB")
        return 0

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
