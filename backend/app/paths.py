"""运行时路径：源码运行与 PyInstaller 打包运行共用同一套语义。

打包态有两个目录必须分开，否则会踩坑：

- `bundle_dir()`  PyInstaller 解压出来的临时只读目录，退出即删。
- `data_dir()`    可写目录，跨次运行保留。

桌面壳启动后端时会传 `PAWNEWS_USER_DIR`（Electron 的 userData 目录），
所以配置与立绘都落在用户自己的应用数据目录里：
  %APPDATA%/pawnews-desktop/.env
  %APPDATA%/pawnews-desktop/data/frontend/public/avatars/rig/

这样用户换机可迁移、卸载重装不丢配置，也不必去翻安装目录。
没传该变量时退化为 exe 同级，方便命令行直接跑。
"""

import os
import shutil
import sys
from pathlib import Path


def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def bundle_dir() -> Path:
    """打包内只读资源根；源码态为仓库根。"""
    if is_frozen():
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent.parent.parent


def user_dir() -> Path:
    """用户数据根：优先用壳传入的 PAWNEWS_USER_DIR，否则 exe 同级。"""
    override = os.getenv("PAWNEWS_USER_DIR")
    if override:
        root = Path(override)
    elif is_frozen():
        root = Path(sys.executable).resolve().parent
    else:
        root = bundle_dir()
    root.mkdir(parents=True, exist_ok=True)
    return root


def data_dir() -> Path:
    """可写数据根。源码态直接用仓库根，避免多一层目录。"""
    root = bundle_dir() if not is_frozen() else user_dir() / "data"
    root.mkdir(parents=True, exist_ok=True)
    return root


def rig_dir() -> Path:
    """立绘目录（可写）。打包态首次调用时从只读资源播种。"""
    target = data_dir() / "frontend" / "public" / "avatars" / "rig"
    if is_frozen() and not target.exists():
        seed = bundle_dir() / "rig"
        if seed.is_dir():
            try:
                shutil.copytree(seed, target)
            except OSError:
                # 复制失败也要保证目录存在，后续按"缺内置皮肤"处理
                target.mkdir(parents=True, exist_ok=True)
    target.mkdir(parents=True, exist_ok=True)
    return target


def scripts_dir() -> Path:
    """切图脚本目录。两种形态下都在 bundle 根下，打包时用 --add-data 带进去。"""
    return bundle_dir() / "scripts"


def env_file() -> Path:
    """`.env` 位置：打包态放用户数据根（用户可直接改 Key），源码态在 backend/。"""
    if is_frozen():
        return user_dir() / ".env"
    return Path(__file__).resolve().parent.parent / ".env"


def env_example() -> Path:
    """`.env.example` 模板，打包态随 --add-data 放在 bundle 根下。"""
    return bundle_dir() / ".env.example"
