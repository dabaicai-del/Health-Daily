"""把后端打包成单目录可执行程序，供桌面壳随包分发。

跑这个脚本而不是直接敲 PyInstaller 命令，是为了让这三件事只写一遍：
  · 必须带进去的只读资源（内置立绘、切图脚本）
  · uvicorn 的动态子模块（不 collect 会在启动时 ModuleNotFoundError）
  · `--add-data` 的分隔符在 Windows 是 `;`、类 Unix 是 `:`（用 os.pathsep 兜住）

产物：backend/dist/pawnews-server/（electron-builder 会整目录复制到 resources/backend）
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
SEP = os.pathsep  # PyInstaller 的 --add-data 用平台分隔符


def add_data(src: Path, dest: str) -> list[str]:
    return ["--add-data", f"{src}{SEP}{dest}"]


def main() -> int:
    if not (REPO / "frontend" / "public" / "avatars" / "rig").is_dir():
        print("缺少 frontend/public/avatars/rig，内置皮肤无法打包", file=sys.stderr)
        return 1

    # PyInstaller --noconfirm 会直接删目标目录，某些环境会拦批量删除导致"打包成功但产物是旧的"。
    # 先用改名挪开（改名不算删除），再尽力清理，失败也不影响本次构建。
    out_dir = HERE / "dist" / "pawnews-server"
    if out_dir.exists():
        trash = HERE / "dist" / f"_trash-{int(time.time())}"
        try:
            out_dir.rename(trash)
            shutil.rmtree(trash, ignore_errors=True)
        except OSError as exc:
            print(f"旧产物清理失败，继续打包：{exc}", file=sys.stderr)

    cmd: list[str] = [
        sys.executable, "-m", "PyInstaller",
        "pack_entry.py",
        "--name", "pawnews-server",
        "--onedir",
        "--noconfirm",
        "--clean",
        "--log-level", "WARN",
        # uvicorn 按运行时条件动态导入协议实现，静态分析看不到
        "--collect-submodules", "uvicorn",
        # 让 PIL/numpy 的 C 扩展与数据表完整带上（切图脚本依赖）
        "--collect-submodules", "PIL",
        *add_data(REPO / "frontend" / "public" / "avatars" / "rig", "rig"),
        *add_data(REPO / "scripts" / "make_avatar.py", "scripts"),
    ]
    for mod in ("app.main", "app.ai", "app.imagegen", "app.paths", "app.security", "app.store"):
        cmd += ["--hidden-import", mod]

    print("执行:", " ".join(cmd[:8]), "...")
    result = subprocess.run(cmd, cwd=HERE)
    if result.returncode != 0:
        return result.returncode

    out = HERE / "dist" / "pawnews-server"
    exe = out / ("pawnews-server.exe" if os.name == "nt" else "pawnews-server")
    if not exe.exists():
        print(f"未生成可执行文件：{exe}", file=sys.stderr)
        return 1

    size_mb = sum(f.stat().st_size for f in out.rglob("*") if f.is_file()) / 1024 / 1024
    print(f"\n完成：{exe}")
    print(f"体积：{size_mb:.1f} MB")

    # 顺手清掉中间产物，避免占空间又被误提交
    for junk in (HERE / "build", HERE / "pawnews-server.spec"):
        if junk.is_dir():
            shutil.rmtree(junk, ignore_errors=True)
        elif junk.exists():
            junk.unlink()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
