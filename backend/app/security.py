"""鉴权：HS256 JWT + PBKDF2 口令散列，全部用标准库实现。

为什么不用 PyJWT / passlib：
  这两个库功能远多于这里需要的量，却会多一个打包依赖（PyInstaller 还要额外 hook）。
  HS256 的签发自签自验只有三十行，PBKDF2 是 hashlib 自带的，稳定且够用。
  如果以后要接第三方登录或密钥轮换，再换库也不迟。

密钥来源（按优先级）：
  1. 环境变量 PAWNEWS_SECRET —— 部署到服务器时用这一条；
  2. data/secret.key —— 首次启动自动生成并落盘，保证重启后旧 token 仍然有效。
     不写死默认值，否则所有人的 token 都能互相伪造。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import time
from typing import Any

from fastapi import Header, HTTPException

from app.paths import data_dir

# token 有效期：默认 7 天。演示期足够长，又不至于永久有效。
TOKEN_TTL = int(os.getenv("PAWNEWS_TOKEN_TTL", str(7 * 24 * 3600)))
# PBKDF2 迭代次数：手机/办公本上约 60~120ms，肉眼无感，但把爆破成本抬高了几个量级。
PBKDF2_ROUNDS = 120_000

_secret_cache: bytes | None = None


def _secret() -> bytes:
    """取签名密钥，首次调用时生成并落盘。"""
    global _secret_cache
    if _secret_cache is not None:
        return _secret_cache

    env = os.getenv("PAWNEWS_SECRET")
    if env:
        _secret_cache = env.encode("utf-8")
        return _secret_cache

    path = data_dir() / "secret.key"
    if path.exists():
        value = path.read_bytes().strip()
        if value:
            _secret_cache = value
            return value

    value = secrets.token_bytes(48).hex().encode("ascii")
    try:
        path.write_bytes(value)
        # 仅属主可读；Windows 上 chmod 基本无效，不会报错，忽略即可
        os.chmod(path, 0o600)
    except OSError:
        pass
    _secret_cache = value
    return value


# ---------------------------------------------------------------- 口令

def hash_password(password: str) -> str:
    """返回 `pbkdf2$轮数$盐$散列`，可直接存库。"""
    if len(password) < 6:
        raise ValueError("密码至少 6 位")
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, PBKDF2_ROUNDS)
    return f"pbkdf2${PBKDF2_ROUNDS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    """定长时间比较，避免用响应时间反推口令。"""
    try:
        algo, rounds, salt_hex, digest_hex = stored.split("$")
        if algo != "pbkdf2":
            return False
        calc = hashlib.pbkdf2_hmac(
            "sha256", password.encode("utf-8"), bytes.fromhex(salt_hex), int(rounds)
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(calc.hex(), digest_hex)


# ---------------------------------------------------------------- JWT

def _b64e(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64d(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def create_token(user_id: str, ttl: int | None = None) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {"sub": user_id, "iat": now, "exp": now + (ttl or TOKEN_TTL)}
    segments = [
        _b64e(json.dumps(header, separators=(",", ":")).encode()),
        _b64e(json.dumps(payload, separators=(",", ":")).encode()),
    ]
    signing_input = ".".join(segments).encode("ascii")
    signature = hmac.new(_secret(), signing_input, hashlib.sha256).digest()
    return f"{segments[0]}.{segments[1]}.{_b64e(signature)}"


def decode_token(token: str) -> dict[str, Any] | None:
    """校验签名与过期时间，任何异常都按「无效」处理，不向上抛。"""
    try:
        head, body, sig = token.split(".")
    except ValueError:
        return None
    signing_input = f"{head}.{body}".encode("ascii")
    expected = hmac.new(_secret(), signing_input, hashlib.sha256).digest()
    try:
        if not hmac.compare_digest(expected, _b64d(sig)):
            return None
        payload = json.loads(_b64d(body))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    if not payload.get("sub"):
        return None
    return payload


def token_of(authorization: str | None) -> str | None:
    """从 `Authorization: Bearer xxx` 里取出 token。"""
    if not authorization:
        return None
    scheme, _, value = authorization.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


def try_user(authorization: str | None) -> dict[str, Any] | None:
    """给中间件用：解析失败返回 None，不抛异常。"""
    payload = decode_token(token_of(authorization) or "")
    if not payload:
        return None
    return {"user_id": str(payload["sub"]), "exp": payload.get("exp")}


def require_user(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    """给路由用：拿不到有效 token 直接 401。"""
    user = try_user(authorization)
    if not user:
        raise HTTPException(status_code=401, detail="未登录或登录已过期")
    return user
