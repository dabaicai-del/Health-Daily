"""按 `assets/manifest.json` 取回复现资产（模型），逐个校验 sha256。

## 为什么是"先校验再落盘"

模型文件是二进制的、体积大、又会被直接加载执行。下载一半断掉、CDN 缓存了旧版本、
有人手滑传错文件 —— 这三种情况都会表现为"跑出来的数字不对"，而不是报错。
所以：**先验压缩包整体 sha256，解压后再逐个验文件 sha256**，有一个不匹配就整体失败，
绝不把可疑文件写进 `models/`。

## 用法

  # 从已发布的 Release 取
  python scripts/fetch_assets.py --base-url https://github.com/<org>/<repo>/releases/download/v0.1

  # 手里的压缩包还没上传，就地取（联调用）
  python scripts/fetch_assets.py --from ./release-assets

  # 已存在且校验通过的文件会跳过；--force 强制重装
  python scripts/fetch_assets.py --from ./release-assets --force
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import tempfile
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "assets" / "manifest.json"


def sha256_of(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def read_manifest() -> dict:
    manifest_path = Path(os.environ.get("PAWNEWS_ASSET_MANIFEST", MANIFEST))
    if not manifest_path.exists():
        raise SystemExit(
            f"缺少资产清单 {manifest_path}。\n"
            "先在有模型的机器上跑 python scripts/pack_assets.py 生成清单，再提交 assets/manifest.json。"
        )
    return json.loads(manifest_path.read_text(encoding="utf-8"))


def load_archive(manifest: dict, base_url: str | None, local: Path | None) -> bytes:
    entry = manifest["archive"]
    if local is not None:
        path = local / entry["name"]
        if not path.exists():
            raise SystemExit(f"{path} 不存在。把 {entry['name']} 放进这个目录，或用 --base-url。")
        return path.read_bytes()
    if not base_url:
        raise SystemExit(
            "需要 --base-url（发布地址）或 --from（本地目录）。\n"
            f"清单里的包名是 {entry['name']}。"
        )
    url = base_url.rstrip("/") + "/" + entry["name"]
    print(f"[下载] {url}")
    try:
        with urllib.request.urlopen(url, timeout=120) as response:
            return response.read()
    except urllib.error.URLError as error:
        raise SystemExit(f"下载失败：{error}\n检查地址与网络；Release 资产名必须与清单一致。")


def main() -> int:
    parser = argparse.ArgumentParser(description="取回复现资产并校验 sha256")
    parser.add_argument("--base-url", help="发布地址，例如 GitHub Release 的下载前缀")
    parser.add_argument("--from", dest="local", type=Path, help="本地目录（压缩包还没上传时用）")
    parser.add_argument("--force", action="store_true", help="已存在也重装")
    args = parser.parse_args()

    manifest = read_manifest()
    entry = manifest["archive"]

    existing_ok = []
    missing = []
    for item in manifest["files"]:
        relative_path = Path(item["path"])
        if relative_path.is_absolute() or ".." in relative_path.parts:
            raise SystemExit(f"资产路径不安全：{item['path']}")
        target = ROOT / relative_path
        if target.exists() and not args.force and file_sha256(target) == item["sha256"]:
            existing_ok.append(item["path"])
        else:
            missing.append(item)

    if not missing:
        print(f"资产已全部就位（{len(existing_ok)} 个文件，sha256 校验通过），无需下载。")
        return 0
    if existing_ok:
        print(f"[跳过] {len(existing_ok)} 个文件已就位且校验通过")

    payload = load_archive(manifest, args.base_url, args.local)
    actual = sha256_of(payload)
    if actual != entry["sha256"]:
        raise SystemExit(
            "压缩包 sha256 不匹配，拒绝安装。\n"
            f"  期望 {entry['sha256']}\n  实际 {actual}\n"
            "可能是下载中断、CDN 缓存了旧版本，或上传时传错了文件。"
        )
    print(f"[校验] 压缩包 sha256 通过（{entry['bytes'] / 1024 / 1024:.1f} MB）")

    with zipfile.ZipFile(io.BytesIO(payload)) as bundle:
        with tempfile.TemporaryDirectory() as temp:
            bundle.extractall(temp)
            for item in missing:
                relative_path = Path(item["path"])
                if relative_path.is_absolute() or ".." in relative_path.parts:
                    raise SystemExit(f"资产路径不安全：{item['path']}")
                source = Path(temp) / relative_path
                if not source.exists():
                    raise SystemExit(f"压缩包里缺少 {item['path']}，清单与包不一致。")
                actual_file = file_sha256(source)
                if actual_file != item["sha256"]:
                    raise SystemExit(
                        f"{item['path']} 的 sha256 不匹配，拒绝写入。\n"
                        f"  期望 {item['sha256']}\n  实际 {actual_file}"
                    )
                target = ROOT / relative_path
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes())
                print(f"[写入] {item['path']}")

    print(f"完成：{len(missing)} 个文件已就位。跑 python scripts/evaluate_behaviors.py --help 验证环境。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
