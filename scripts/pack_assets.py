"""把复现所需的模型打成可分发的资产包，并生成带 sha256 的清单。

## 为什么需要它

`models/` 与 `runs/` 都在 `.gitignore` 里 —— 数字可以重跑，权重不该进版本库。
但新 clone 的人跑 `docs/results.md` 的命令会直接失败（没有权重），于是"可复现"就成了空话。

这个脚本做两件事：
1. 收集指定的模型目录，逐个算 sha256，写 `assets/manifest.json`（**清单进版本库**，体积小）；
2. 打成一个 zip，附上 zip 自己的 sha256。

## 用法

  python scripts/pack_assets.py                 # 生成清单与 zip
  # 把 assets/pawnews-assets-<版本>.zip 上传到 GitHub Release（或其他静态托管）
  # 然后把地址告诉别人：
  python scripts/fetch_assets.py --base-url https://github.com/<org>/<repo>/releases/download/<tag>

清单只记录**复现数字真正用到的**模型。其余（`behavior-prs3-crop` 等）是实验对照，
不随包提供，`models/README.md` 里说明了它们的位置。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import zipfile
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

#: 复现 results.md 所需的最小集合。加目录要同步 models/README.md。
ASSET_DIRS = (
    "models/behavior-prs3-native",
    "models/behavior-seq-gru",
    "models/behavior-seq-attn",
)
EXPERIMENTAL_DIRS = ("models/behavior-cat4-cpu",)


def sha256_of(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def collect(dirs) -> list[dict]:
    files = []
    for relative in dirs:
        folder = ROOT / relative
        if not folder.is_dir():
            print(f"[跳过] {relative} 不存在")
            continue
        for path in sorted(p for p in folder.rglob("*") if p.is_file()):
            files.append({
                "path": path.relative_to(ROOT).as_posix(),
                "bytes": path.stat().st_size,
                "sha256": sha256_of(path),
            })
    return files


def report_unbundled_models() -> None:
    """提醒端侧实验模型未打包，避免误以为该复现包可部署边车。"""
    if (ROOT / "models" / "behavior-cat4-cpu").is_dir():
        print("[提示] 实验猫模型 behavior-cat4-cpu 未纳入复现包；边车部署需单独分发")


def main() -> int:
    parser = argparse.ArgumentParser(description="打包复现资产并生成清单")
    parser.add_argument("--profile", choices=("reproduction", "edge-experimental"),
                        default="reproduction", help="复现基线包或猫边车实验包")
    parser.add_argument("--version", default=date.today().isoformat())
    parser.add_argument("--out-dir", default="assets")
    args = parser.parse_args()

    experimental = args.profile == "edge-experimental"
    directories = EXPERIMENTAL_DIRS if experimental else ASSET_DIRS
    files = collect(directories)
    if not experimental:
        report_unbundled_models()
    if not files:
        print("没有可打包的模型。先训练或先跑一遍 scripts/fetch_assets.py。")
        return 1

    out_dir = ROOT / args.out_dir
    if experimental:
        out_dir /= "edge-experimental"
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = "pawnews-edge-experimental" if experimental else "pawnews-assets"
    archive_name = f"{prefix}-{args.version}.zip"
    archive_path = out_dir / archive_name

    with zipfile.ZipFile(archive_path, "w", zipfile.ZIP_DEFLATED) as bundle:
        for item in files:
            bundle.write(ROOT / item["path"], item["path"])

    manifest = {
        "version": args.version,
        "profile": args.profile,
        "note": (
            "猫四分类实验权重，仅供 scripts/edge_runner.py 研究性验证，不代表产品跨域能力。"
            if experimental else
            "只含复现 docs/results.md 所需的最小模型集；训练数据需按 docs/results.md 的复现清单自行获取。"
        ),
        "archive": {
            "name": archive_name,
            "bytes": archive_path.stat().st_size,
            "sha256": sha256_of(archive_path),
        },
        "files": files,
    }
    manifest_path = out_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    if experimental:
        with_manifest = manifest_path.resolve()
        print(f"实验清单：{with_manifest}")
        print(f"$env:PAWNEWS_ASSET_MANIFEST='{with_manifest}'; python scripts/fetch_assets.py --base-url <发布地址>")

    total = sum(item["bytes"] for item in files) / 1024 / 1024
    print(f"清单：{manifest_path.relative_to(ROOT)}")
    print(f"压缩包：{archive_path.relative_to(ROOT)}（{archive_path.stat().st_size / 1024 / 1024:.1f} MB，"
          f"原始 {total:.1f} MB，{len(files)} 个文件）")
    print("下一步：把压缩包上传到 Release，然后按上面的地址取回")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
