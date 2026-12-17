"""图生图适配层 —— B 档「照片 → 专属卡通立绘」的服务端实现。

职责：把一张宠物参考照片，变成可套进通用骨架的三层透明贴图（skin）。
业务层只调用 hatch()，不关心用的是哪家服务。

Provider（由环境变量 IMAGEGEN_PROVIDER 选择，默认 auto）：
  - zhipu    智谱 CogView-3-Flash（官方免费模型，0 元/张）+ 免费视觉模型读照片
  - ark      火山方舟 Seedream（即梦同款模型），Bearer API Key，同步返回 URL
  - jimeng   火山引擎智能视觉「即梦图生图」，AK/SK 签名，异步任务提交 + 轮询
  - wanxiang 通义万相（阿里云百炼 / DashScope，OpenAI 兼容协议）
  - demo     无 Key 降级：复制内置切片到新前缀，保证答辩现场不翻车

auto 策略：智谱 Key（免费）> 方舟 Key > 火山 AK/SK > 百炼 Key，都没有则降级 demo。
免费优先是有意的：这个项目真正要证明的是「换皮不换骨」的骨架，
立绘用什么模型画并不影响结论，能白嫖就别花钱。想优先画质就把
IMAGEGEN_PROVIDER 显式设成 ark。

为什么方舟排第一：即梦 3.5 之后官方主推「方舟 + Seedream」这条路。
只需一把 ARK_API_KEY，不用做 V4 签名、不用轮询异步任务，出错信息也直白
（`ModelNotOpen` 就是没在控制台开通模型，改 Key 是没用的）。

真服务接入须知（重要）：
  不同厂商的 model / req_key / 端点会调整，本模块把这些差异收敛在
  _jimeng_generate / _wanxiang_generate 两个函数里，并用环境变量提供覆盖：
    JIMENG_REQ_KEY      即梦图生图请求键（默认 jimeng_i2i_v30，即梦图生图 3.0 智能参考）
    WANXIANG_MODEL      万相图生图模型（默认 wan2.7-image）
  控制台开通后按实际文档核对这两个值即可，业务层不用改。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import os
import re
import shutil
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote

from PIL import Image

from app.paths import rig_dir, scripts_dir

# 立绘目录需要可写：首次运行会把内置皮肤播种到可写目录（打包态见 paths.py）
RIG_DIR = rig_dir()
SCRIPTS_DIR = scripts_dir()

# 生成风格提示词：约束正面坐姿、纯白底、宝可梦风卡通，便于自动切片。
STYLE_PROMPT = (
    "Create an original premium 3D cartoon collectible companion character of the SAME pet in the reference photo, "
    "keeping its exact fur colors, markings and face features. "
    "Sitting upright facing the camera, full body centered, simple pure white background, "
    "clean bold outlines, soft cel shading, game character concept art, no text, no watermark."
)

# 内置降级皮肤（无 Key 时复制它的三层切片）
DEMO_SOURCE_PREFIX = "pokemon-calico"

# ---------------------------------------------------------------- 生成结果复用
#
# 即梦按次计费（免费试用 200 次），同一张照片重复点「生成」没有任何意义，
# 所以按「照片内容哈希 + 物种」建索引：命中就直接返回上次的皮肤前缀。
# 只存前缀不存图片，三层贴图本来就在 RIG_DIR 里。
HATCH_INDEX = RIG_DIR / "hatch-index.json"
HATCH_INDEX_LIMIT = 50


def _photo_key(b64: str) -> str:
    """照片内容指纹。用 base64 正文而非完整 dataURL，避免 MIME 差异导致重复。"""
    return hashlib.sha256(b64.encode("utf-8")).hexdigest()[:16]


def _load_index() -> dict[str, Any]:
    try:
        value = json.loads(HATCH_INDEX.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _cached_prefix(key: str, species: str) -> str | None:
    entry = _load_index().get(key) or {}
    prefix = entry.get("prefix")
    if not prefix or entry.get("species") != species:
        return None
    # 贴图被人删了就不能再复用，否则前端会 404 白图
    if not all((RIG_DIR / f"{prefix}-{part}.png").exists() for part in ("head", "body", "tail")):
        return None
    return prefix


def _remember(key: str, prefix: str, species: str) -> None:
    index = _load_index()
    stamp = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    index[key] = {"prefix": prefix, "species": species, "at": stamp}
    if len(index) > HATCH_INDEX_LIMIT:
        # 按写入顺序淘汰最早的，够用且不需要额外依赖
        for old in list(index)[: len(index) - HATCH_INDEX_LIMIT]:
            index.pop(old, None)
    try:
        HATCH_INDEX.write_text(json.dumps(index, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _load_maker():
    """按文件路径加载切图脚本，避免 backend 与 scripts 的 sys.path 耦合。"""
    spec = importlib.util.spec_from_file_location("make_avatar", SCRIPTS_DIR / "make_avatar.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def provider_status() -> dict[str, Any]:
    """给前端展示当前图生图服务状态（不泄露 Key）。"""
    configured = _detect_provider()
    return {
        "active": configured,
        "zhipu": bool(_zhipu_key()),
        "zhipu_model": _zhipu_image_model() if _zhipu_key() else "",
        "ark": bool(os.getenv("ARK_API_KEY")),
        "ark_model": _ark_model() if os.getenv("ARK_API_KEY") else "",
        "jimeng": bool(os.getenv("VOLC_AK") and os.getenv("VOLC_SK")),
        "wanxiang": bool(os.getenv("DASHSCOPE_API_KEY")),
        "degraded": configured == "demo",
        # 前端可以把这条直接摆在按钮旁边，省得用户以为每次点击都在花钱
        "free": configured == "zhipu",
        "notice": (
            f"已接入{_PROVIDER_LABEL.get(configured, configured)}，"
            + ("按参考照片生成专属立绘（该模型免费，不产生费用）"
               if configured == "zhipu"
               else "按参考照片生成专属立绘")
            if configured != "demo"
            else "未配置图像服务密钥，当前使用内置示例形象演示「换皮不换骨」流程"
        ),
    }


_PROVIDER_LABEL = {
    "zhipu": "智谱 CogView（免费）",
    "ark": "火山方舟 Seedream",
    "jimeng": "即梦",
    "wanxiang": "通义万相",
    "demo": "内置示例",
}


def _detect_provider() -> str:
    choice = (os.getenv("IMAGEGEN_PROVIDER") or "auto").lower()
    if choice == "zhipu":
        return "zhipu" if _zhipu_key() else "demo"
    if choice == "ark":
        return "ark" if os.getenv("ARK_API_KEY") else "demo"
    if choice == "jimeng":
        return "jimeng" if os.getenv("VOLC_AK") and os.getenv("VOLC_SK") else "demo"
    if choice == "wanxiang":
        return "wanxiang" if os.getenv("DASHSCOPE_API_KEY") else "demo"
    if choice == "demo":
        return "demo"
    # auto：免费的先来。这个项目要证的是骨架，不是立绘画质
    if _zhipu_key():
        return "zhipu"
    if os.getenv("ARK_API_KEY"):
        return "ark"
    if os.getenv("VOLC_AK") and os.getenv("VOLC_SK"):
        return "jimeng"
    if os.getenv("DASHSCOPE_API_KEY"):
        return "wanxiang"
    return "demo"


# ---------------------------------------------------------------- 火山引擎签名

def _volc_sign(params: dict[str, str], body: str, method: str, path: str) -> dict[str, str]:
    """火山引擎视觉智能 V4 签名（标准 HMAC-SHA256 流程）。

    三处容易被漏掉、漏了只会报「签名不匹配」的细节：
      1. Service 是 cv、Region 是 cn-north-1，不是 jimeng；
      2. Region 必须同时出现在 credential scope 和派生密钥链里；
      3. SignedHeaders 含 x-content-sha256，其值就是 body 的 sha256。
    """
    ak, sk = os.environ["VOLC_AK"], os.environ["VOLC_SK"]
    service = "cv"
    region = "cn-north-1"
    host = "visual.volcengineapi.com"
    content_type = "application/json"
    now = datetime.now(timezone.utc)
    x_date = now.strftime("%Y%m%dT%H%M%SZ")
    short_date = now.strftime("%Y%m%d")
    payload_hash = hashlib.sha256(body.encode("utf-8")).hexdigest()

    def hmac_sha256(key: bytes, msg: str) -> bytes:
        return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()

    # 规范化查询串
    query = "&".join(f"{quote(k, safe='')}={quote(v, safe='')}" for k, v in sorted(params.items()))
    signed_headers = "content-type;host;x-content-sha256;x-date"
    canonical = (
        f"{method}\n{path}\n{query}\n"
        f"content-type:{content_type}\n"
        f"host:{host}\n"
        f"x-content-sha256:{payload_hash}\n"
        f"x-date:{x_date}\n\n"
        f"{signed_headers}\n{payload_hash}"
    )
    scope = f"{short_date}/{region}/{service}/request"
    canonical_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    string_to_sign = f"HMAC-SHA256\n{x_date}\n{scope}\n{canonical_hash}"
    signing_key = hmac_sha256(
        hmac_sha256(hmac_sha256(hmac_sha256(sk.encode(), short_date), region), service),
        "request",
    )
    signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
    authorization = (
        f"HMAC-SHA256 Credential={ak}/{scope}, "
        f"SignedHeaders={signed_headers}, Signature={signature}"
    )
    return {
        "Authorization": authorization,
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
        "Content-Type": content_type,
        "Host": host,
    }


def _http_json(url: str, payload: dict[str, Any], headers: dict[str, str], timeout: int = 30) -> dict[str, Any]:
    req = urllib.request.Request(
        url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:  # 带上服务端错误体，便于定位 req_key 配错
        detail = exc.read().decode("utf-8", "ignore")[:500]
        raise RuntimeError(f"图生图服务返回 HTTP {exc.code}: {detail}") from exc


def _download_image(url: str, dest: Path) -> None:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        dest.write_bytes(resp.read())


# ---------------------------------------------------------------- 智谱：免费的文生图路线
#
# 智谱开放平台（bigmodel.cn）把 CogView-3-Flash 标成免费模型，0 元/张、无需充值，
# 实名认证后建一把 API Key 就能调。缺点只有一个：它只支持文生图，不吃参考图。
#
# 于是这里多绕一步「先看懂，再画」：
#   照片 → glm-4v-flash 读出毛色/花纹/眼色 → 拼成英文 prompt → CogView 出图
# 这不是妥协，反而比图生图更可控：图生图会把照片里的姿态一起抄过去
# （猫侧躺着，出来的立绘也侧躺，切片直接废掉），而文字描述只保留「长什么样」，
# 姿势则由 prompt 强制成正面坐姿全身，正好是套骨架需要的形状。
ZHIPU_BASE = "https://open.bigmodel.cn/api/paas/v4"

# 智谱的错误码是数字串，含义固定。翻译成人话，避免只看到一串 JSON。
_ZHIPU_ERROR_HINT = {
    "1000": "认证失败：ZHIPU_API_KEY 无效或已过期，去控制台重新生成",
    "1001": "API Key 格式不对，应以 id.secret 或直接是 sk- 开头",
    "1113": "余额不足。CogView-3-Flash 本身是免费模型，出现这条通常是 ZHIPU_IMAGE_MODEL 被改成了付费型号",
    "1211": "模型不存在或未开通，请核对 ZHIPU_IMAGE_MODEL / ZHIPU_VLM_MODEL",
    "1261": "输入图片无法解析，换一张 JPG/PNG 再试",
    "1301": "内容安全拦截：照片描述触发了审核，换一张照片试试",
    "1302": "并发过高，等几秒再试",
    "1303": "请求过于频繁，免费模型有频率限制，稍等再试",
    "1304": "当日免费额度已用尽，明天恢复；急着出图可临时切 IMAGEGEN_PROVIDER=ark",
}


def _zhipu_key() -> str:
    return (os.getenv("ZHIPU_API_KEY") or "").strip()


def _zhipu_image_model() -> str:
    return os.getenv("ZHIPU_IMAGE_MODEL") or "cogview-3-flash"


def _zhipu_vlm_model() -> str:
    return os.getenv("ZHIPU_VLM_MODEL") or "glm-4v-flash"


def _zhipu_post(path: str, payload: dict[str, Any], timeout: int = 120) -> dict[str, Any]:
    """智谱 v4 接口统一调用。一把 Bearer Key，不用签名。"""
    req = urllib.request.Request(
        f"{ZHIPU_BASE}{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {_zhipu_key()}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "ignore")
        code = ""
        try:
            err = json.loads(body).get("error") or {}
            code = str(err.get("code") or "")
        except (ValueError, AttributeError):
            pass
        hint = _ZHIPU_ERROR_HINT.get(code) or body[:300]
        raise RuntimeError(f"智谱接口失败（HTTP {exc.code}）：{hint}") from exc


# 只问「看得见的东西」。让模型猜品种来源、年龄、情绪只会编，
# 而这些编出来的词一旦进了 prompt，就会画出照片里根本不存在的斑纹。
_DESCRIBE_PROMPT = (
    "Describe this pet's appearance in one English sentence of at most 35 words. "
    "Cover only what is clearly visible: species and breed, fur colours, marking pattern, "
    "eye colour, ear shape. Do not guess age, gender, mood or background. "
    "Answer with the sentence only. No preamble, no quotes, no bullet points."
)


def _zhipu_describe(photo: Path) -> str:
    """用免费视觉模型读出照片里宠物的外观，返回一句英文描述。"""
    suffix = (photo.suffix or "").lstrip(".").lower()
    mime = "jpeg" if suffix in ("jpg", "jpeg") else "png"
    data_url = f"data:image/{mime};base64," + base64.b64encode(photo.read_bytes()).decode("utf-8")
    result = _zhipu_post(
        "/chat/completions",
        {
            "model": _zhipu_vlm_model(),
            "messages": [
                {
                    "role": "user",
                    "content": [
                        # 图片放在文字前面：智谱多模态要求图先于问句，
                        # 反过来个别版本会只回一句「请提供图片」。
                        {"type": "image_url", "image_url": {"url": data_url}},
                        {"type": "text", "text": _DESCRIBE_PROMPT},
                    ],
                }
            ],
            "max_tokens": 200,
            "temperature": 0.2,
        },
        timeout=60,
    )
    try:
        text = result["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"视觉模型没有返回描述：{str(result)[:200]}") from exc
    if isinstance(text, list):  # 少数版本返回分段结构
        text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
    text = " ".join((text or "").strip().strip('"').split())
    if not text:
        raise RuntimeError("视觉模型返回了空描述，换一张更清晰的照片")
    return text[:300]


def _zhipu_generate(photo: Path, dest: Path, species: str) -> None:
    """先描述、再文生图。两步都是免费的，失败时外层统一兜底。"""
    traits = _zhipu_describe(photo)
    kind = "dog" if species == "dog" else "cat"
    prompt = (
        f"An original premium 3D cartoon collectible companion character of a {kind}. {traits} "
        "Sitting upright and facing the camera, full body centered, head, body and tail "
        "all inside the frame with margin around them, simple pure white background, "
        "clean bold outlines, soft cel shading, flat game character concept art, "
        "no text, no watermark, no scenery, no ground shadow."
    )
    result = _zhipu_post(
        "/images/generations",
        {
            "model": _zhipu_image_model(),
            "prompt": prompt,
            # CogView-3-Flash 只支持 1024x1024 这一档接近正方，
            # 竖图(768x1344)切出来的头身比例更接近真实宠物，但尾巴容易顶出画外。
            "size": os.getenv("ZHIPU_IMAGE_SIZE", "1024x1024"),
        },
        timeout=180,
    )
    items = result.get("data") or []
    if not items:
        raise RuntimeError(f"智谱未返回图片：{str(result)[:300]}")
    first = items[0]
    if isinstance(first, dict) and first.get("url"):
        _download_image(first["url"], dest)
    elif isinstance(first, dict) and first.get("b64_json"):
        dest.write_bytes(base64.b64decode(first["b64_json"]))
    else:
        raise RuntimeError(f"智谱返回了无法识别的图片字段：{str(first)[:200]}")


# ---------------------------------------------------------------- 方舟（Ark）

# 方舟（Ark）图像生成：与即梦是同一批模型（Seedream），走 OpenAI 风格的同步接口。
ARK_BASE = "https://ark.cn-beijing.volces.com/api/v3"
# 250828 已在官方公告里列为下线对象，默认用 20260415 这一版
ARK_DEFAULT_MODEL = "doubao-seedream-4-0-20260415"
# 方舟错误码 → 能直接照着做的提示。这类问题改代码没用，必须去控制台点一下。
_ARK_ERROR_HINT = {
    "ModelNotOpen": "该模型未在火山方舟控制台开通：模型广场 → 搜 Seedream → 开通（开通免费，按张计费）",
    "InvalidEndpointOrModel.NotFound": "模型 ID 不存在或该账号不可见，请核对 JIMENG_MODEL",
    "AuthenticationError": "ARK_API_KEY 无效或已过期，请重新生成",
    "QuotaExceeded": "额度/并发已用尽，稍后再试或查看账户余额",
    "AccountOverdueError": "账户欠费，请先充值",
}


def _ark_model() -> str:
    return os.getenv("JIMENG_MODEL") or ARK_DEFAULT_MODEL


# 每个 Seedream 版本支持的入参并不一致：4.0 认 `sequential_image_generation`，
# 5.0 Pro 直接回「该参数不被当前模型支持」。与其为每个模型 ID 维护一张能力表
# （模型还在快速迭代，表一定会过期），不如让第一次请求把这类参数剥掉并记住——
# 同一进程内后续请求不再重复踩，换模型也不用改代码。
_ARK_UNSUPPORTED: dict[str, set[str]] = {}


def _ark_generate(photo: Path, dest: Path) -> None:
    """方舟 Seedream 图生图：一次请求直接拿到图片 URL（无需轮询）。

    与智能视觉那套 AK/SK 签名的区别：这里只要一把 Bearer Key，
    参考图走 `image` 字段（data URL，MIME 必须小写），输出走 URL 而不是二进制。
    计费按「实际生成的张数」算，所以显式关掉组图，只出 1 张。
    """
    api_key = os.environ["ARK_API_KEY"]
    model = _ark_model()
    fmt = (photo.suffix or ".png").lstrip(".").lower()
    if fmt == "jpg":
        fmt = "jpeg"  # 文档要求小写且必须是 jpeg 而不是 jpg
    image = f"data:image/{fmt};base64," + base64.b64encode(photo.read_bytes()).decode("utf-8")
    payload = {
        "model": model,
        "prompt": STYLE_PROMPT,
        "image": image,
        # 2K 与 1K 同为 0.2 元/张，但切片边缘更干净，不会有毛刺
        "size": os.getenv("JIMENG_SIZE", "2K"),
        # 组图按张计费，立绘只要一张
        "sequential_image_generation": "disabled",
        "response_format": "url",
        "watermark": False,
    }
    url = f"{ARK_BASE}/images/generations"
    skipped = _ARK_UNSUPPORTED.setdefault(model, set())
    for key in skipped:
        payload.pop(key, None)

    size_fallback = False
    result: dict[str, Any] | None = None
    # 最多重试 3 轮：一次剥一个参数，正常最多踩两次（sequential / watermark）
    for _ in range(3):
        req = urllib.request.Request(
            url,
            data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=180) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            break
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", "ignore")
            code = ""
            try:
                code = json.loads(detail)["error"]["code"]
            except (ValueError, KeyError, TypeError):
                pass

            # 情况一：某个参数不被当前模型支持 → 剥掉它再试一次。
            # 参数校验失败不会真的出图，所以这次重试不计费。
            bad = re.search(r"parameter `([A-Za-z_][A-Za-z0-9_]*)`", detail)
            if code == "InvalidParameter" and bad and bad.group(1) in payload:
                dropped = bad.group(1)
                skipped.add(dropped)
                payload.pop(dropped, None)
                print(f"[ark] {model} 不支持参数 {dropped}，已自动去掉后重试")
                continue

            # 情况二：尺寸预设（1K/2K/4K）不被支持 → 换成显式像素再试一次
            if code == "InvalidParameter" and "size" in detail and not size_fallback:
                size_fallback = True
                payload["size"] = "2048x2048"
                print(f"[ark] {model} 不支持该尺寸预设，改用 2048x2048 重试")
                continue

            hint = _ARK_ERROR_HINT.get(code, detail[:300])
            raise RuntimeError(f"方舟生图失败（model={model}）：{hint}") from exc

    if result is None:
        raise RuntimeError(f"方舟生图失败（model={model}）：参数反复不被接受，已放弃")

    items = result.get("data") or []
    if not items:
        raise RuntimeError(f"方舟未返回图片：{str(result)[:300]}")
    first = items[0]
    if isinstance(first, dict) and first.get("url"):
        _download_image(first["url"], dest)
    elif isinstance(first, dict) and first.get("b64_json"):
        dest.write_bytes(base64.b64decode(first["b64_json"]))
    else:
        raise RuntimeError(f"方舟返回了无法识别的图片字段：{str(first)[:200]}")


def _jimeng_generate(photo: Path, dest: Path) -> None:
    """即梦图生图 3.0 智能参考：提交异步任务 → 轮询 → 下载立绘。

    接口形状按官方文档（即梦图生图3.0智能参考）对齐：
      Action = CVSync2AsyncSubmitTask / CVSync2AsyncGetResult，Version = 2022-08-31
      req_key = jimeng_i2i_v30
      参考图走 binary_data_base64（纯 base64，不带 data: 前缀）
      要拿到 URL 必须显式传 req_json.return_url = true，否则只回二进制
    """
    req_key = os.getenv("JIMENG_REQ_KEY", "jimeng_i2i_v30")
    image_b64 = base64.b64encode(photo.read_bytes()).decode("utf-8")
    host = "visual.volcengineapi.com"

    def post(action: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False)
        headers = _volc_sign({"Action": action, "Version": "2022-08-31"}, body, "POST", "/")
        result = _http_json(f"https://{host}/?Action={action}&Version=2022-08-31",
                            json.loads(body), headers, timeout=60)
        code = result.get("code")
        if code != 10000:
            raise RuntimeError(
                f"即梦返回 code={code} {result.get('message', '')}"
                f"（req_key={req_key}；code=50413 多为该服务未开通）"
            )
        return result

    submit = post("CVSync2AsyncSubmitTask", {
        "req_key": req_key,
        "prompt": STYLE_PROMPT,
        "binary_data_base64": [image_b64],
        # 1:1 出图，尺寸避开文档提示的「过小会全黑」区间
        "width": 1024,
        "height": 1024,
        # 不传这个只会回 base64，拿不到可下载的 URL
        "req_json": json.dumps({"return_url": True}),
    })
    task_id = (submit.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError(f"即梦未返回 task_id：{str(submit)[:300]}")

    # 轮询查询结果（最多约 120 秒）
    for _ in range(40):
        time.sleep(3)
        query = post("CVSync2AsyncGetResult", {"req_key": req_key, "task_id": task_id})
        data = query.get("data") or {}
        status = data.get("status")
        if status == "done":
            urls = data.get("image_urls") or []
            if urls:
                url = urls[0] if isinstance(urls[0], str) else urls[0].get("url", "")
                _download_image(url, dest)
                return
            blobs = data.get("binary_data_base64") or []
            if blobs:
                dest.write_bytes(base64.b64decode(blobs[0]))
                return
            raise RuntimeError("即梦任务完成但未返回图片")
        if status in ("not_found", "expired"):
            raise RuntimeError(f"即梦任务 {status}，请重新上传照片")
    raise RuntimeError("即梦生成超时，请稍后重试")


def _wanxiang_generate(photo: Path, dest: Path) -> None:
    """通义万相图生图：DashScope 兼容协议，提交任务 → 轮询 → 下载。"""
    api_key = os.environ["DASHSCOPE_API_KEY"]
    model = os.getenv("WANXIANG_MODEL", "wan2.7-image")
    image_b64 = base64.b64encode(photo.read_bytes()).decode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "X-DashScope-Async": "enable",
    }
    url = "https://dashscope.aliyuncs.com/api/v1/services/aigc/image2image/image-synthesis"
    payload = {
        "model": model,
        "input": {
            "prompt": STYLE_PROMPT,
            "ref_image": f"data:image/jpeg;base64,{image_b64}",
        },
        "parameters": {"n": 1, "size": "1024*1024"},
    }
    submitted = _http_json(url, payload, headers)
    task_id = (((submitted.get("output") or {}).get("task_id")))
    if not task_id:
        raise RuntimeError(f"万相未返回 task_id：{str(submitted)[:300]}")

    task_url = f"https://dashscope.aliyuncs.com/api/v1/tasks/{task_id}"
    req = urllib.request.Request(task_url, headers={"Authorization": f"Bearer {api_key}"})
    for _ in range(30):
        time.sleep(3)
        with urllib.request.urlopen(req, timeout=30) as resp:
            query = json.loads(resp.read().decode("utf-8"))
        status = (query.get("output") or {}).get("task_status")
        if status == "SUCCEEDED":
            results = (query.get("output") or {}).get("results") or []
            if not results:
                raise RuntimeError("万相任务完成但未返回图片")
            _download_image(results[0]["url"], dest)
            return
        if status in ("FAILED", "CANCELLED"):
            raise RuntimeError(f"万相任务失败：{(query.get('output') or {}).get('message', '')}")
    raise RuntimeError("万相生成超时，请稍后重试")


# ---------------------------------------------------------------- 主流程

def _copy_demo_skin(prefix: str) -> None:
    """把内置示例切片复制成一份新皮肤。

    两条路径共用：完全没配 Key（正常降级），以及真服务临时不可用（兜底）。
    """
    RIG_DIR.mkdir(parents=True, exist_ok=True)
    for part in ("head", "body", "tail"):
        shutil.copyfile(RIG_DIR / f"{DEMO_SOURCE_PREFIX}-{part}.png", RIG_DIR / f"{prefix}-{part}.png")


def hatch(photos: list[str], species: str, label: str = "照片专属形象") -> dict[str, Any]:
    """从参考照片生成专属皮肤。

    photos: dataURL 列表（前端 FileReader 产出），只用第一张作为身份参考。
    species: cat | dog，用于切片预设。
    返回：{skin, provider, degraded, notice}
    """
    if not photos:
        raise ValueError("至少需要一张参考照片")
    if species not in ("cat", "dog"):
        raise ValueError("species 只能是 cat 或 dog")

    header, _, b64 = photos[0].partition(",")
    if "base64" not in header:
        raise ValueError("参考照片不是合法的 dataURL")
    # 体积闸门：前端已缩到 1280px，正常只有几百 KB。这里兜住绕过前端的调用，
    # 否则一张 20MB 的图会先进 JSON 解析、再进 Pillow 解码，两次吃满内存。
    limit = int(os.getenv("PAWNEWS_MAX_PHOTO_MB", "8")) * 1024 * 1024
    if len(b64) * 3 // 4 > limit:
        raise ValueError(f"参考照片太大了（上限 {limit // 1024 // 1024} MB），换一张或先压缩")
    key = _photo_key(b64)

    provider = _detect_provider()
    prefix = f"hatched_{int(time.time() * 1000)}"
    RIG_DIR.mkdir(parents=True, exist_ok=True)

    # 同一张照片已经生成过：直接复用，不再打一次计费接口
    cached = _cached_prefix(key, species)
    if cached:
        return {
            "skin": {"prefix": cached, "label": label},
            "provider": provider,
            "degraded": provider == "demo",
            "notice": "这张照片已经生成过形象，直接复用，不重复消耗生成额度。",
            "cached": True,
        }

    if provider == "demo":
        # 降级：复制内置切片到新前缀，完整走通「换皮不换骨」展示链路
        _copy_demo_skin(prefix)
        _remember(key, prefix, species)
        return {
            "skin": {"prefix": prefix, "label": label},
            "provider": "demo",
            "degraded": True,
            "notice": "未配置图像服务密钥，已用内置示例形象演示换皮流程；配置 Key 后即可按真实照片生成。",
        }

    # 真实服务：解码第一张照片 → 生成立绘 → 自动切片 → 注册皮肤
    photo_path = RIG_DIR / f"{prefix}-source.png"
    art_path = RIG_DIR / f"{prefix}-art.png"
    try:
        # validate=True：dataURL 里不该有换行/空格，有就说明调用方拼错了，早报早修
        raw = base64.b64decode(b64, validate=True)
    except (ValueError, TypeError) as exc:
        raise ValueError("参考照片不是有效的图片数据，请重新选择") from exc
    photo_path.write_bytes(raw)
    try:
        try:
            if provider == "zhipu":
                _zhipu_generate(photo_path, art_path, species)
            elif provider == "ark":
                _ark_generate(photo_path, art_path)
            elif provider == "jimeng":
                _jimeng_generate(photo_path, art_path)
            else:
                _wanxiang_generate(photo_path, art_path)

            maker = _load_maker()
            img = Image.open(art_path)
            prepared = maker.add_sticker_outline(
                maker.normalize_canvas(maker.remove_white_background(img))
            )
            head_cut, tail, tail_x, tail_y = maker.auto_regions(prepared, species)
            layers = maker.slice_layers(
                prepared, head_cut=head_cut, tail=tail,
                tail_x=tail_x, tail_y=tail_y, feather=12,
            )
            for part, layer in layers.items():
                layer.save(RIG_DIR / f"{prefix}-{part}.png")
            # 三层贴图都落盘后才记账，避免索引指向半成品
            _remember(key, prefix, species)
        except Exception as exc:  # noqa: BLE001 - 兜底分支要看住所有失败形态
            # 答辩现场最重要的一条：真服务挂了也不能让「建档」这一步直接红屏。
            # 换成内置形象并在 notice 里写明原因——降级但不撒谎。
            # 想排查问题就设 IMAGEGEN_FALLBACK=off，让错误原样抛到前端。
            if (os.getenv("IMAGEGEN_FALLBACK", "demo") or "").lower() == "off":
                raise
            _copy_demo_skin(prefix)
            reason = f"{type(exc).__name__}: {exc}"
            # 原始错误写进 detail 与控制台日志，notice 只给人看一句话——
            # 把长错误串塞进 toast 会被截断成半句话，比不说更难看。
            print(f"[hatch] {provider} 生成失败，已用内置形象兜底：{reason}")
            return {
                "skin": {"prefix": prefix, "label": label},
                "provider": "demo",
                "degraded": True,
                "fallback": True,
                "detail": reason,
                # 兜底不写缓存：否则服务恢复后同一张照片还会一直拿到内置形象
                "notice": "生成服务暂时不可用，已先用内置形象兜底；稍后重试即可拿到专属立绘。",
            }
    finally:
        # 原始照片与中间立绘不长期留存，只保留三层贴图（隐私口径一致）
        photo_path.unlink(missing_ok=True)
        art_path.unlink(missing_ok=True)

    return {
        "skin": {"prefix": prefix, "label": label},
        "provider": provider,
        "degraded": False,
        "notice": (
            f"已通过{_PROVIDER_LABEL.get(provider, provider)}按参考照片生成专属立绘并套入通用骨架"
            + ("（该模型免费，不产生费用）。" if provider == "zhipu" else "。")
        ),
    }
