"""进程内限流：固定窗口计数，够用、无依赖、重启即清零。

为什么不用 slowapi / redis：本项目是「单机桌面壳 + 单进程 uvicorn」，
引入外部存储反而多一个会挂的部件。真要上多副本时，把这个模块换成
Redis 实现即可，调用方只有中间件一处。

三个桶（都可用环境变量调，单位：次/窗口）：
  login  登录/注册 —— 按 IP 计，防撞库；默认 12 次/分钟
  ai     调大模型的接口 —— 按用户计，防烧钱；默认 40 次/分钟
  默认    其余 /api —— 按用户计，防刷；默认 300 次/分钟

「按用户」优先，未登录时退化为按 IP —— 否则同一出口 NAT 下所有人共享一个桶。
"""
from __future__ import annotations

import os
import threading
import time

WINDOW = float(os.getenv("PAWNEWS_RL_WINDOW", "60"))
LIMITS = {
    "login": int(os.getenv("PAWNEWS_RL_LOGIN", "12")),
    "ai": int(os.getenv("PAWNEWS_RL_AI", "40")),
    "default": int(os.getenv("PAWNEWS_RL_DEFAULT", "300")),
}
ENABLED = os.getenv("PAWNEWS_RL_ENABLE", "1") != "0"

# 调一次模型或生成一张图都是真金白银，这几个前缀单独收紧
AI_PREFIXES = (
    "/ai/recognize",
    "/ai/care-advice",
    "/ai/anomaly-note",
    "/ai/pet-line",
    "/ai/task-plan",
    "/avatar/hatch",
)
LOGIN_PREFIXES = ("/auth/login", "/auth/register", "/auth/demo-login")


class Limiter:
    """固定窗口：key -> (窗口起点, 计数)。

    用固定窗口而不是滑动窗口，是为了让「计数」只有两个字段、
    清理逻辑可以懒执行；对「防误触/防刷」这个目标来说足够。
    """

    def __init__(self) -> None:
        self._buckets: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()
        self._last_sweep = 0.0

    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        """记一次访问。返回 (是否放行, 建议等待秒数)。"""
        if not ENABLED or limit <= 0:
            return True, 0
        now = time.monotonic() if now is None else now
        with self._lock:
            start, count = self._buckets.get(key, (now, 0))
            if now - start >= WINDOW:
                start, count = now, 0
            count += 1
            self._buckets[key] = (start, count)
            self._maybe_sweep(now)
        if count > limit:
            return False, max(1, int(WINDOW - (now - start)) + 1)
        return True, 0

    def _maybe_sweep(self, now: float) -> None:
        """窗口过期的桶要清掉，否则长期运行会按「用户×接口」无限长。"""
        if len(self._buckets) < 2000 or now - self._last_sweep < 300:
            return
        self._last_sweep = now
        for k in [k for k, (s, _) in self._buckets.items() if now - s >= WINDOW]:
            self._buckets.pop(k, None)

    def reset(self) -> None:
        with self._lock:
            self._buckets.clear()


LIMITER = Limiter()


def classify(path: str) -> str:
    """按路径判定用哪个桶。"""
    p = path
    if p.startswith("/api/v1"):
        p = p[len("/api/v1"):]
    elif p.startswith("/api"):
        p = p[len("/api"):]
    if p.startswith(LOGIN_PREFIXES):
        return "login"
    if p.startswith(AI_PREFIXES):
        return "ai"
    return "default"


def client_ip(headers_get, fallback: str) -> str:
    """取真实客户端 IP。

    只认 `X-Forwarded-For` 的第一段，且**必须显式打开** `PAWNEWS_TRUST_PROXY=1`：
    这个头任何人都能伪造，直连暴露时信它等于把限流交给攻击者。
    放在 Caddy/Nginx 后面时打开，否则所有请求的来源都是 127.0.0.1，
    全世界的匿名用户会共用一个桶，12 次登录额度被一个人用光。
    """
    if os.getenv("PAWNEWS_TRUST_PROXY") == "1":
        forwarded = (headers_get("x-forwarded-for") or "").strip()
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
        real = (headers_get("x-real-ip") or "").strip()
        if real:
            return real
    return fallback


def check(path: str, user_id: str | None, ip: str) -> tuple[bool, int]:
    """按「桶 + 身份」限流。用户优先，未登录按 IP。"""
    bucket = classify(path)
    who = f"u:{user_id}" if user_id else f"ip:{ip}"
    return LIMITER.hit(f"{bucket}|{who}", LIMITS[bucket])
