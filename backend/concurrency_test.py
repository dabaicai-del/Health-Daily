#!/usr/bin/env python3
"""并发回归测试：同一任务被并发完成时只结算一次积分。

用法：先启动后端，再运行 python backend/concurrency_test.py [--base URL]。
测试使用演示账号，并在开始时重置演示状态。
"""
import argparse
import json
from concurrent.futures import ThreadPoolExecutor
import urllib.error
import urllib.request

API = "/api/v1"


def request(base: str, path: str, method: str = "GET", body=None, token: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(base + API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            return json.loads(response.read().decode())
    except urllib.error.HTTPError as error:
        return json.loads(error.read().decode())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8000")
    base = parser.parse_args().base

    session = request(base, "/auth/demo-login", "POST", {})
    token = session.get("data", {}).get("access_token")
    if not token:
        print("FAIL: 演示登录失败")
        return 1

    request(base, "/demo/reset", "POST", {}, token)
    before = request(base, "/avatar", token=token).get("data", {}).get("points")
    event = request(base, "/events/detect", "POST", {"hint": "eating"}, token)
    event_id = event.get("data", {}).get("event_id")
    if not event_id:
        print(f"FAIL: 无法创建测试事件：{event}")
        return 1
    confirmation = request(
        base, f"/events/{event_id}/confirm", "POST", {"action_id": "care_feed"}, token
    )
    task_id = confirmation.get("data", {}).get("task", {}).get("task_id")
    if not task_id:
        print(f"FAIL: 无法创建测试任务：{confirmation}")
        return 1

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(
            lambda _: request(base, f"/tasks/{task_id}/complete", "POST", {}, token),
            range(8),
        ))
    after = request(base, "/avatar", token=token).get("data", {}).get("points")
    passed = after == before + 10 and all("code" in result for result in results)
    print(("PASS" if passed else "FAIL") + f": points {before} → {after}; responses={len(results)}")
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
