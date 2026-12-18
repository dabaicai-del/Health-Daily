"""PyInstaller 打包入口：把 API 服务作为独立进程跑起来。

为什么不用 `python -m uvicorn`：打包后没有 Python 解释器，也没有 uvicorn 的
命令行入口模块；而且 uvicorn 的命令行会读 sys.argv 判断 reload/workers，
在冻结环境里容易走到不支持的分支。直接用 Config 对象最稳。

端口策略：默认 8000（与桌面壳、前端代理的约定一致），可用 --port 覆盖。
端口被占用时进程会退出，由桌面壳的探活逻辑发现并提示，不静默失败。
"""

from __future__ import annotations

import argparse
import multiprocessing

import uvicorn

from app.main import app


def main() -> None:
    parser = argparse.ArgumentParser(description="Pawlogue 本地 API 服务")
    parser.add_argument("--host", default="127.0.0.1", help="监听地址，默认仅本机")
    parser.add_argument("--port", type=int, default=8000, help="监听端口，默认 8000")
    # 桌面壳会附加自己的参数，忽略未知项而不是报错退出
    args, _ = parser.parse_known_args()

    config = uvicorn.Config(
        app,
        host=args.host,
        port=args.port,
        log_level="warning",
        log_config=None,
        access_log=False,
    )
    uvicorn.Server(config).run()


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
