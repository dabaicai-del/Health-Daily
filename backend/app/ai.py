"""统一 AI 能力层 —— 大模型在照护链路里的接入点（B 档之外的 P0 补充）。

职责：把「视觉行为识别（VLM）」与「照护建议 / 每日手记（LLM）」两类能力
收敛到一处：统一探测 provider、统一强制结构化 JSON 输出、统一异常降级。
业务层（main.py）只调用 recognize() / care_advice()，不关心用的是哪家模型。

和 imagegen.py 是并列关系：图生图解决「建档时长什么样」，本模块解决
「每天看到的事件从哪来、给出的建议怎么说」。二者共用同一套降级哲学。

Provider（环境变量 AI_PROVIDER，默认 auto）：
  - ark   火山方舟 / 豆包（ARK_API_KEY，OpenAI 兼容 /chat/completions）
  - qwen  阿里百炼 / 通义千问（DASHSCOPE_API_KEY，可与 B 档万相复用同一个 Key）
  - demo  无 Key 降级：返回 None，业务层沿用既有规则结果

auto 策略：探测到 Key 就用真模型（ark 优先），否则降级 demo。

四条设计约束（改动前务必读）：
  1. 输出必须结构化。VLM 返回 behavior_code / confidence / reason；
     LLM 返回 headline / advice / note 三段短文本。二者都不允许改写
     task_id、积分、装扮、状态机等确定性字段。
  2. 不作诊断。prompt 明令禁止推断病因、用药、诊断；只描述观察与照护动作。
     解析后还会做一次敏感词校验，命中即降级。
  3. 降级不翻车。任何异常（未配 Key / 超时 / HTTP 错误 / JSON 解析失败 /
     字段不合法）都收敛成 None 或降级结果，业务层回退到固定规则文案，
     演示现场行为与接入大模型之前完全一致。
  4. 隐私口径一致。只把结构化事件文本传给 LLM；VLM 的抓帧在本机完成，
     图片作为 dataURL 传入、用完即弃，不落库、不写日志。

真服务接入须知：模型名与端点随厂商调整，全部收敛成环境变量：
  ARK_BASE_URL / ARK_VLM_MODEL / ARK_LLM_MODEL
  QWEN_BASE_URL / QWEN_VLM_MODEL / QWEN_LLM_MODEL
控制台开通后按实际文档核对这些值即可，业务层不用改。
"""
from __future__ import annotations

import json
import math
import os
import re
import urllib.error
import urllib.request
from typing import Any

from app import capabilities as capability_table
from app import thresholds

# 允许模型输出的行为码白名单：与接口契约 BEHAVIOR_LABEL 严格一致。
# 任何白名单外的输出一律视为不可信并降级，防止模型"发明"新行为污染下游。
BEHAVIOR_CODES = (
    "drinking", "eating", "active", "low_activity",
    "scratching", "near_hazard", "vomiting", "unknown",
)
ALERT_BEHAVIORS = {"near_hazard", "vomiting"}

# 可选的本机基线视觉通道：scripts/serve_behavior_model.py 只做三分类粗判
# （active / resting / eating_drinking），与产品的八个行为码并不对齐。
# 因此只把「活动中」映射为产品行为码，其余两类一律拒识（unknown）：
# 绝不把 resting 猜成 low_activity、也不把 eating_drinking 猜成 eating 或 drinking，
# 那等于用模型替主人编造一条不存在的记录。详见 docs/behavior-baseline-2026-12-10.md。
LOCAL_VISION_ENV = "PAWNEWS_LOCAL_VISION_URL"
LOCAL_VISION_MIN_ENV = "PAWNEWS_LOCAL_VISION_MIN"
LOCAL_CLASS_MAP = {"active": "active"}

# 触发降级的诊断类措辞：模型一旦越界谈病因/用药，就不采信它的输出。
FORBIDDEN_TERMS = ("确诊", "诊断为", "病因是", "处方", "服用", "喂药", "打针", "静脉", "手术")
INTERNAL_SUMMARY_TERMS = ("系统记录", "事件列表", "异常记录为空", "生成小结时", "待办数量", "字段")

ARK_BASE_URL = "https://ark.cn-beijing.volces.com/api/v3"
QWEN_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1"
# DeepSeek 走 OpenAI 兼容协议。视觉能力取决于所选模型：官方 deepseek-flash 支持图片输入，
# 而不少第三方兼容站只转文本模型。因此视觉模型名单独用 DEEPSEEK_VLM_MODEL 配置——
# 留空即视为无视觉，recognize() 会如实降级到规则识别，不会假报"已接入"。
# 默认指向官方端点；用第三方兼容服务时在 .env 里覆盖 BASE_URL 与两个模型名，业务层无需改动。
DEEPSEEK_BASE_URL = "https://api.deepseek.com/v1"
DEEPSEEK_MODEL = "deepseek-flash"

RECOGNIZE_SYSTEM = """你是宠物行为观察助手，只做一件事：根据一张或按时间顺序排列的多张监控画面判断宠物正在做什么。
必须只输出一个 JSON 对象，不要输出任何解释文字或 Markdown 围栏，字段如下：
{"behavior_code": string, "confidence": number, "reason": string}
behavior_code 只能从这几个值里选：drinking(饮水) eating(进食) active(活动中)
low_activity(活动减少) scratching(频繁挠抓) near_hazard(靠近危险区)
vomiting(疑似呕吐) unknown(看不清/证据不足)。
confidence 是 0 到 1 之间的小数。reason 用一句中文描述你看到的画面证据，
不超过 40 字，只描述可见动作，不要猜测健康原因、不要下诊断、不要提用药。
画面里没有宠物或完全看不清时，behavior_code 必须给 unknown。
多张画面时要依据前后变化判断动作；low_activity、scratching、vomiting 这类需要时间证据的行为，
若只有一张画面或连续变化不足，降低置信度或给 unknown，不要把单纯趴卧直接当成活动减少。
输入没有拍摄时间信息，不得猜测两帧间隔或总观察时长。
low_activity 需要长期个人活动基线，本接口未提供该基线，休息或静止请给 unknown。
多只宠物同时出现且行为不一致时给 unknown，不能任选一只代表当前宠物。"""

RECOGNIZE_USER = "请判断这一帧里宠物的行为，并严格按系统要求输出 JSON。"

CARE_SYSTEM = """你是宠物远程照护助手的今日小结编辑。输入是结构化的今日观察、异常、照护动作与任务完成情况。
必须只输出一个 JSON 对象，不要输出任何解释文字或 Markdown 围栏，字段如下：
{"headline": string, "observations": [string], "missing": [string], "advice": string, "note": string}
headline：一句今日小结，不超过 30 字，必须落到今天最具体的一条观察上；没有事件时写“今天还没有可确认的记录”。
observations：1–4 条，每条不超过 42 字。只写主人看得见的观察，按时间写“时间 + 行为或记录 + 可见依据或来源”，只能引用输入里出现过的事实；没有事件时只写一条“今天还没有可确认的行为记录”。不要把输入字段、系统记录、生成过程、待办数量、异常记录为空等后台信息写进观察。
missing：0–3 条，每条不超过 36 字，写今天缺什么记录、哪些行为没有自动识别、哪些结论还不能下，用主人能看懂的话。
advice：一条最值得先做的照护建议，不超过 60 字，只能使用输入给出的动作名称，并说明针对哪条记录或哪项缺口。
note：一段每日手记口吻的收口文字，不超过 120 字，温和、具体，写出今天和接下来要注意的事。
硬性禁止：不得推断病因、不得下诊断、不得提用药或治疗、不得作因果断言；
不得把“没有记录”说成“没有发生”；输入标为演示的数据必须写明“演示”，没有事件时不能虚构记录。
所有输出都必须是给主人看的自然中文，不得出现“系统记录”“事件列表”“异常记录为空”“生成小结时”等实现口径。
只有输入里已经出现需要线下确认的明确线索时，才可以在建议里用“联系兽医”这类保守表述。"""

TREND_FORBIDDEN = ("已证实", "已确认", "已经好转", "已痊愈", "明显改善", "病情", "疗程")

ANOMALY_SYSTEM = """你是宠物远程照护助手的观察记录编辑。输入是一段时间内的异常行为记录，
你要把它们写成客观的趋势叙述，而不是判断。必须只输出一个 JSON 对象，
不要输出任何解释文字或 Markdown 围栏，字段如下：
{"trend": string, "note": string, "advice": string}
trend：对记录走势的客观描述，不超过 30 字，例如"挠抓记录集中在最近两天"。
note：一段观察提示，不超过 88 字，说明记录到了什么、还缺什么，语气平稳。
advice：一条照护建议，不超过 40 字，只能使用输入给出的动作名称，不得发明新动作。
硬性禁止：不得推断病因、不得下诊断、不得提用药/治疗/手术、不得作因果断言、
不得使用"已证实/已确认/已经好转/已痊愈"等结论性措辞。
记录少于两条时，trend 与 note 必须明确写出"记录还少，先继续观察"。
只有输入里出现程度为重或连续多天时，才可以在 advice 里提到"建议联系兽医"。"""

ANOMALY_USER_TEMPLATE = """宠物：{pet}
时间范围：最近 {days} 天

异常记录（行为 / 程度 / 日期）：
{records}

今日事件分档统计：alert {alert} 条，watch {watch} 条
可用照护动作：{actions}

请按系统要求输出 JSON。"""

LINE_SYSTEM = """你要以宠物本人的口吻说一句话，给远程看着它的主人看。
必须只输出一个 JSON 对象，不要输出任何解释文字或 Markdown 围栏：
{"line": string, "mood": string}
line：不超过 30 字，温和、具体、有画面感，像它自己在说话，不要堆感叹号，不要卖萌过度。
mood 只能取 calm / happy / expect / wait 之一。
硬性禁止：不得描述疼痛或身体不适、不得提医疗与用药、不得承诺会好起来、
不得制造焦虑或催促主人回家。只写当下的日常状态。"""

LINE_USER_TEMPLATE = """宠物：{pet}
当前形象状态：{state}
今日待办 {pending} 项，已完成 {done} 项
今天观察到的事件：{events}
当前时段：{hour} 点

请按系统要求输出一句台词。"""


CARE_USER_TEMPLATE = """宠物档案：{pet}
当前时间：{now}
自动识别覆盖：{coverage}
最近 7 天识别记录：{recent_behaviors}

今日事件（时间 / 行为 / 来源 / 置信度 / 是否演示 / 画面依据）：
{events}

异常记录（行为 / 程度 / 日期）：
{anomalies}

今日照护：待办 {pending} 项，已完成 {done} 项，已略过 {skipped} 项
已完成动作：{done_actions}
已略过动作：{skipped_actions}
最近几天照护反馈：
{recent_feedback}

可用照护动作：{actions}

请按系统要求输出 JSON。没有事件时也要如实写“没有可确认的记录”，不要把演示数据写成真实检测结果。"""


# ---------------------------------------------------------------- provider 探测

def local_vision_url() -> str:
    """本机基线推理服务地址；未配置表示这条通道关闭。"""
    return (os.getenv(LOCAL_VISION_ENV) or "").strip().rstrip("/")


def _local_vision_min() -> float:
    """本机基线闸门。数值本身定义在 app.thresholds，这里只做转发。

    以前这里是 0.8 的硬编码默认值，而接口闸门的 0.5 写在 main.py 里 —— 两个数各活各的，
    改一个忘一个就会自相矛盾。现在两处都在 thresholds.py。
    """
    return thresholds.local_vision_min()


def provider_status() -> dict[str, Any]:
    """给前端展示当前 AI 服务状态（不泄露 Key）。"""
    active = _detect_provider()
    # 视觉能力必须如实反映：DeepSeek 是纯文本端点，配了它也不代表能看图；
    # 本机基线是三分类粗判，也不能冒充完整画面识别。状态接口撒谎，答辩现场一测就穿。
    endpoint = _endpoint()
    vlm_vision = bool(endpoint[1] and endpoint[2])
    local = bool(local_vision_url())
    vision = (active != "demo" and vlm_vision) or local
    vision_kind = "vlm" if vlm_vision else ("local_baseline" if local else "none")
    capabilities = ["care_advice", "anomaly_note", "pet_line", "task_plan"]
    if vlm_vision:
        capabilities.insert(0, "vision_recognize")
    elif local:
        capabilities.insert(0, "vision_coarse")

    if active == "demo" and local:
        notice = "画面识别由本机基线提供三分类粗判，其余能力按演示口径可用"
    elif active == "demo":
        notice = "当前暂不支持画面识别；照护建议按演示规则生成，不会分析上传画面。"
    elif vlm_vision:
        notice = "画面识别、照护建议与任务建议均可用"
    else:
        notice = "照护建议与任务建议可用；画面识别暂不可用"

    return {
        "active": active,
        "vision": vision,
        "vision_kind": vision_kind,
        "local_vision": local,
        "ark": bool(os.getenv("ARK_API_KEY")),
        "qwen": bool(os.getenv("DASHSCOPE_API_KEY")),
        "deepseek": bool(os.getenv("DEEPSEEK_API_KEY")),
        "degraded": active == "demo",
        "capabilities": capabilities,
        "notice": notice,
        "recognition_notice": _recognition_notice(vision_kind, vision, active),
        # 能力口径与工作点：让「能识别几类」和「闸门是多少」变成接口里的事实，
        # 而不是散落在文档、.env 与三个硬编码的 0.5 里。
        **capability_table.summary(),
        "confidence": thresholds.describe(),
    }


def _recognition_notice(vision_kind: str, vision: bool, active: str) -> str:
    if not vision:
        return "当前暂不支持画面识别；示例规则不会分析上传画面。"
    if vision_kind == "local_baseline":
        return "当前只对活动行为做粗略识别；进食、饮水、休息和其他行为不会自动判定。"
    if active == "demo":
        return "当前暂不支持画面识别；示例规则不会分析上传画面。"
    return "自动识别仍在持续验证中；休息、舔毛等未覆盖行为可能被误判，结果请以主人的核对为准。"


def _detect_provider() -> str:
    choice = (os.getenv("AI_PROVIDER") or "auto").lower()
    if choice == "ark":
        return "ark" if os.getenv("ARK_API_KEY") else "demo"
    if choice == "qwen":
        return "qwen" if os.getenv("DASHSCOPE_API_KEY") else "demo"
    if choice == "deepseek":
        return "deepseek" if os.getenv("DEEPSEEK_API_KEY") else "demo"
    if choice == "demo":
        return "demo"
    if os.getenv("ARK_API_KEY"):
        return "ark"
    if os.getenv("DASHSCOPE_API_KEY"):
        return "qwen"
    if os.getenv("DEEPSEEK_API_KEY"):
        return "deepseek"
    return "demo"


def _endpoint() -> tuple[str, str, str, str]:
    """返回 (base_url, api_key, vlm_model, llm_model)。vlm_model 为空表示该家没有视觉能力。"""
    provider = _detect_provider()
    if provider == "demo":
        # 无 Key 时返回空四元组：调用方应在此之前降级，这里不抛 KeyError
        return ("", "", "", "")
    if provider == "ark":
        return (
            os.getenv("ARK_BASE_URL", ARK_BASE_URL),
            os.getenv("ARK_API_KEY", ""),
            os.getenv("ARK_VLM_MODEL", "doubao-seed-2-1-lite-260915"),
            os.getenv("ARK_LLM_MODEL", "doubao-seed-2-1-lite-260915"),
        )
    if provider == "deepseek":
        return (
            os.getenv("DEEPSEEK_BASE_URL", DEEPSEEK_BASE_URL),
            os.getenv("DEEPSEEK_API_KEY", ""),
            # 留空 = 该通道不具备视觉能力，recognize() 走规则降级
            os.getenv("DEEPSEEK_VLM_MODEL", ""),
            os.getenv("DEEPSEEK_MODEL", DEEPSEEK_MODEL),
        )
    return (
        os.getenv("QWEN_BASE_URL", QWEN_BASE_URL),
        os.getenv("DASHSCOPE_API_KEY", ""),
        os.getenv("QWEN_VLM_MODEL", "qwen-vl-max-latest"),
        os.getenv("QWEN_LLM_MODEL", "qwen-plus"),
    )


# ---------------------------------------------------------------- OpenAI 兼容调用

def _chat(
    messages: list[dict[str, Any]],
    *,
    vision: bool,
    timeout: int = 25,
    max_tokens: int = 400,
) -> str:
    """调用 OpenAI 兼容 /chat/completions，返回 assistant 的文本内容。

    只依赖标准库 urllib，与 imagegen.py 一致，不新增第三方依赖。
    max_tokens 默认给视觉判断留 400；任务编排和小结结构更长时由调用方显式抬高，
    否则模型会在 JSON 中间被截断，看起来像“模型没接好”，实际是输出额度不够。
    """
    base_url, api_key, vlm_model, llm_model = _endpoint()
    payload: dict[str, Any] = {
        "model": vlm_model if vision else llm_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": max_tokens,
        "response_format": {"type": "json_object"},
    }
    req = urllib.request.Request(
        f"{base_url.rstrip('/')}/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    try:
        return body["choices"][0]["message"]["content"] or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("模型响应缺少 choices[0].message.content") from exc


def _parse_json(text: str) -> dict[str, Any]:
    """容忍模型偶尔带上 ```json 围栏或前后废话。"""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start < 0 or end < start:
        raise ValueError("模型输出里找不到 JSON 对象")
    parsed = json.loads(cleaned[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("模型输出不是 JSON 对象")
    return parsed


def _safe_text(value: Any, limit: int) -> str:
    """裁剪成单行短文本，去掉换行与多余空白。"""
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


# ---------------------------------------------------------------- 能力一：视觉行为识别

def _recognize_local(frames: list[str], species: str, hint: str | None) -> dict[str, Any] | None:
    """调用本机 serve_behavior_model.py 的三分类粗判，保守映射到产品行为码。

    只取最后一帧（该服务是单帧分类器），dataURL 只在本机环路内传一次，
    用完即弃、不落库、不写日志，与 VLM 通道的隐私口径一致。
    返回 None 表示服务不可用，业务层应按 4101 如实告知能力缺失。
    """
    url = local_vision_url()
    if not url or not frames:
        return None
    payload = json.dumps({"frame": frames[-1]}).encode("utf-8")
    request = urllib.request.Request(
        url + "/predict", data=payload,
        headers={"Content-Type": "application/json"}, method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=8) as response:
            body = json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, OSError):
        return None
    if not isinstance(body, dict) or body.get("code") != 0:
        return None
    data = body.get("data")
    if not isinstance(data, dict):
        return None
    code = str(data.get("behavior_code", ""))
    try:
        confidence = float(data.get("confidence", 0))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(confidence):
        return None

    mapped = LOCAL_CLASS_MAP.get(code)
    if mapped is None or confidence < _local_vision_min():
        # 拒识也是结果：让业务层走 4100「证据不足」，而不是给一条编造的行为。
        return {
            "behavior_code": "unknown",
            "confidence": 0.0,
            "bucket": "watch",
            "reason": "本地基线只做三分类粗判，本次结果未达到可判定条件",
            "model": "local_baseline",
            "hint": hint,
        }
    return {
        "behavior_code": mapped,
        "confidence": round(min(1.0, confidence), 2),
        "bucket": "alert" if mapped in ALERT_BEHAVIORS else "watch",
        "reason": "本地基线对整幅画面给出三分类粗判，判定为活动状态",
        "model": "local_baseline",
        "hint": hint,
    }


def recognize_frames(frames: list[str], species: str, hint: str | None = None) -> dict[str, Any] | None:
    """用视觉通道判定一帧画面里的宠物行为。

    frame: 本机抓帧产生的 dataURL（可为 None，表示本次没有可用画面）。
    返回结构化结果，或 None 表示降级（业务层应回退到固定规则）。

    None 的触发条件：未配 Key / 无画面 / 调用异常 / 输出不合法 / 命中诊断措辞。
    """
    frames = [frame for frame in frames[:3] if isinstance(frame, str) and frame]
    if not frames:
        return None
    if _detect_provider() == "demo" or not _endpoint()[2]:
        # 仅在「没有云端视觉能力」时尝试本机基线。云端调用超时/解析失败不会
        # 悄悄降级成本地粗判，否则一次失败会被包装成"识别成功"。
        return _recognize_local(frames, species, hint)

    image_parts: list[dict[str, Any]] = []
    for index, frame in enumerate(frames, 1):
        header, _, b64 = frame.partition(",")
        if "base64" not in header or not b64:
            return None
        mime = "image/jpeg"
        if "png" in header:
            mime = "image/png"
        elif "webp" in header:
            mime = "image/webp"
        image_parts.extend([
            {"type": "text", "text": f"第 {index} 帧（按时间顺序）"},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}},
        ])

    messages = [
        {"role": "system", "content": RECOGNIZE_SYSTEM},
        {
            "role": "user",
            "content": [
                {"type": "text", "text": RECOGNIZE_USER + f"（物种：{'猫' if species == 'cat' else '狗'}；共 {len(frames)} 帧）"},
                *image_parts,
            ],
        },
    ]
    try:
        parsed = _parse_json(_chat(messages, vision=True))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None

    code = str(parsed.get("behavior_code", "")).strip()
    if code not in BEHAVIOR_CODES:
        return None
    if code == "low_activity":
        return {"behavior_code": "unknown", "confidence": 0.0, "reason": "短时画面不足以判断活动减少，需长期个人基线", "model": "vlm", "hint": hint}
    try:
        confidence = float(parsed.get("confidence", 0))
    except (TypeError, ValueError):
        return None
    if not math.isfinite(confidence):
        return None
    confidence = max(0.0, min(1.0, confidence))
    reason = _safe_text(parsed.get("reason"), 40)
    if any(term in reason for term in FORBIDDEN_TERMS):
        return None
    if not reason:
        reason = "模型给出行为判定，但未提供可见依据"

    return {
        "behavior_code": code,
        "confidence": round(confidence, 2),
        "bucket": "alert" if code in ALERT_BEHAVIORS else "watch",
        "reason": reason,
        "model": "vlm",
        "hint": hint,
    }


def recognize(frame: str | None, species: str, hint: str | None = None) -> dict[str, Any] | None:
    """兼容原有单帧调用。新调用优先使用 recognize_frames。"""
    return recognize_frames([frame] if frame else [], species, hint)


# ---------------------------------------------------------------- 能力二：照护建议 / 每日手记

def care_advice(context: dict[str, Any]) -> dict[str, Any] | None:
    """把今日结构化数据写成有时间、有依据的今日小结。失败或降级返回 None。"""
    if _detect_provider() == "demo":
        return None

    pet = context.get("pet") or {}
    events = [event for event in (context.get("events") or []) if isinstance(event, dict)]
    anomalies = [item for item in (context.get("anomalies") or []) if isinstance(item, dict)]
    actions = context.get("actions") or []

    event_lines = "\n".join(
        f"- {e.get('when') or '时间未知'} / {e.get('behavior_label') or e.get('behavior_code', '?')} / "
        f"{e.get('source_label') or '来源未知'} / 置信度 {_confidence_text(e.get('confidence'))} / "
        f"{'演示数据' if e.get('simulated') else '真实记录'} / {_safe_text(e.get('reason'), 80)}"
        for e in events[:16]
    ) or "（今天还没有事件记录）"
    anomaly_lines = "\n".join(
        f"- {a.get('behavior_label') or a.get('behavior_code', '?')} / 程度 {a.get('level', '?')} / {a.get('date', '')}"
        for a in anomalies[:8]
    ) or "（今天还没有异常记录）"
    action_lines = "、".join(str(a) for a in actions[:10]) or "见固定动作库"
    done_actions = "、".join(str(a) for a in (context.get("done_actions") or [])[:6]) or "（无）"
    skipped_actions = "、".join(str(a) for a in (context.get("skipped_actions") or [])[:6]) or "（无）"
    feedback = "\n".join(f"- {item}" for item in (context.get("recent_feedback") or [])[:8]) or "（最近没有照护反馈）"

    user = CARE_USER_TEMPLATE.format(
        pet=f"{pet.get('name', '宠物')}，{'猫' if pet.get('species') == 'cat' else '狗'}，{pet.get('breed', '未知品种')}，{pet.get('age_years', '?')} 岁",
        now=context.get("now") or "当前时间未知",
        coverage=context.get("coverage") or "自动识别覆盖范围未知",
        recent_behaviors=context.get("recent_behaviors") or "（最近 7 天没有可识别记录）",
        events=event_lines,
        anomalies=anomaly_lines,
        pending=context.get("pending", 0),
        done=context.get("done", 0),
        skipped=context.get("skipped", 0),
        done_actions=done_actions,
        skipped_actions=skipped_actions,
        recent_feedback=feedback,
        actions=action_lines,
    )
    try:
        parsed = _parse_json(_chat(
            [{"role": "system", "content": CARE_SYSTEM}, {"role": "user", "content": user}],
            vision=False,
            max_tokens=900,
        ))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None

    headline = _safe_text(parsed.get("headline"), 30)
    advice = _safe_text(parsed.get("advice"), 60)
    note = _safe_text(parsed.get("note"), 120)
    observations = _text_list(parsed.get("observations"), limit=42, max_items=4)
    missing = _text_list(parsed.get("missing", []), limit=36, max_items=3)
    if not headline or not advice or not note or missing is None:
        return None
    if observations is None:
        return None
    if not events:
        # 没有事件时，模型有时把“事件列表为空/系统记录”当观察写出来。
        # 这类内容不该给主人看；保留 AI 的 conclusion/advice/note，观察固定为一句真话。
        observations = ["今天还没有可确认的行为记录"]
    if not observations:
        return None
    joined = " ".join([headline, advice, note, *observations, *missing])
    if any(term in joined for term in FORBIDDEN_TERMS):
        return None
    if any(term in joined for term in INTERNAL_SUMMARY_TERMS):
        return None

    return {
        "headline": headline,
        "observations": observations,
        "missing": missing,
        "advice": advice,
        "note": note,
        "model": "llm",
        "provider": _detect_provider(),
    }


# ---------------------------------------------------------------- 能力三：异常趋势叙述（P1）

def anomaly_note(context: dict[str, Any]) -> dict[str, Any] | None:
    """把异常记录写成趋势叙述。只描述走势与观察提示，不推断病因。"""
    if _detect_provider() == "demo":
        return None

    records = context.get("records") or []
    if not records:
        return None
    pet = context.get("pet") or {}
    lines = "\n".join(
        f"- {r.get('behavior_code', '?')} / 程度 {r.get('level', '?')} / {r.get('date', '')}"
        for r in records[:12]
    )
    user = ANOMALY_USER_TEMPLATE.format(
        pet=f"{pet.get('name', '宠物')}（{'猫' if pet.get('species') == 'cat' else '狗'}）",
        days=context.get("days", 7),
        records=lines,
        alert=context.get("alert", 0),
        watch=context.get("watch", 0),
        actions="、".join(str(a) for a in (context.get("actions") or [])[:8]) or "观察、陪伴、清洁环境",
    )
    try:
        parsed = _parse_json(_chat(
            [{"role": "system", "content": ANOMALY_SYSTEM}, {"role": "user", "content": user}],
            vision=False,
        ))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None

    trend = _safe_text(parsed.get("trend"), 30)
    note = _safe_text(parsed.get("note"), 88)
    advice = _safe_text(parsed.get("advice"), 40)
    if not trend or not note or not advice:
        return None
    joined = trend + note + advice
    if any(term in joined for term in FORBIDDEN_TERMS):
        return None
    if any(term in joined for term in TREND_FORBIDDEN):
        return None

    return {
        "trend": trend,
        "note": note,
        "advice": advice,
        "model": "llm",
        "provider": _detect_provider(),
    }


# ---------------------------------------------------------------- 能力四：形象台词（P2）

def pet_line(context: dict[str, Any]) -> dict[str, Any] | None:
    """以宠物第一人称生成一句当下的日常台词，用于形象区对白。"""
    if _detect_provider() == "demo":
        return None

    pet = context.get("pet") or {}
    events = context.get("events") or []
    user = LINE_USER_TEMPLATE.format(
        pet=f"{pet.get('name', '宠物')}（{'猫' if pet.get('species') == 'cat' else '狗'}）",
        state=context.get("state_label") or "安静",
        pending=context.get("pending", 0),
        done=context.get("done", 0),
        events="、".join(str(e) for e in events[:5]) or "（还没记录到事件）",
        hour=context.get("hour", 12),
    )
    try:
        parsed = _parse_json(_chat(
            [{"role": "system", "content": LINE_SYSTEM}, {"role": "user", "content": user}],
            vision=False, timeout=18,
        ))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None

    line = _safe_text(parsed.get("line"), 30)
    mood = _safe_text(parsed.get("mood"), 10).lower()
    if not line or mood not in ("calm", "happy", "expect", "wait"):
        return None
    if any(term in line for term in FORBIDDEN_TERMS):
        return None

    return {"line": line, "mood": mood, "model": "llm", "provider": _detect_provider()}


# ---------------------------------------------------------------- 能力五：任务编排（LLM 从固定库挑选）

TASK_WINDOWS = {
    "now": "现在",
    "soon": "30 分钟内",
    "later": "2 小时内",
    "tonight": "今晚",
    "bedtime": "睡前",
    "tomorrow_morning": "明早",
}

PLAN_SYSTEM = """你是宠物远程照护助手的任务编排。输入是今日事件、异常记录、照护动作库、今日已处理动作、最近几天记录与照护反馈。
你要从动作库里挑选 2–3 个今天最该做的动作，并给出具体执行提示和时间窗。
必须只输出一个 JSON 对象，不要输出任何解释文字或 Markdown 围栏：
{"tasks": [{"action_id": string, "reason": string, "detail": string, "window": string, "priority": integer, "evidence_event_ids": [string]}]}
硬性规则：
- action_id 必须严格取自输入给出的动作库，不得发明、改写或拼接新 id。
- reason 说明为什么现在做这件事，不超过 64 字；必须引用输入里具体的时间、行为、待办或缺口，不能只写“今天需要照护”“日常保持”。
- detail 是给主人的具体执行提示，不超过 90 字；只能基于输入事实和该动作的步骤，不能编造观察结论，不能改变动作本身。
- window 必须从输入提供的时间窗里选一个，不能自造；靠近危险区、疑似呕吐等优先 now；当前已经超过 21:00 不要选 tonight，超过 22:30 不要选 bedtime；不确定时选 soon。
- evidence_event_ids 只能引用输入事件里的编号，最多 2 个；没有合适事件时给空数组，不能编造编号。
- priority 是 1–3 的整数，1 表示最先做，同一批里不能重复。
- 今日待办、已完成、已略过的动作都不要重复选；最近经常略过的动作除非今天出现明确新证据，否则不要优先选。
- 今日没有事件与异常时，可以选基础照护，reason 要写明“今天没有可确认的记录，先做基础照护”，不能假装看到行为。
- 未自动覆盖的行为（例如饮水、挠抓）没有记录不代表没有发生，不能据此下结论或制造焦虑。
- 可以参考宠物的品种、年龄、体重、绝育情况和最近 7 天的识别记录，让任务更贴合这只宠物；但记录条数不是健康结论。
- 不得推断病因、不得下诊断、不得提用药或治疗、不得作因果断言。"""

PLAN_USER_TEMPLATE = """宠物：{pet}
当前时间：{now}
自动识别覆盖：{coverage}
可选时间窗（必须从中选）：{windows}
最近 7 天识别记录：{recent_behaviors}

今日事件（编号 / 时间 / 行为 / 来源 / 置信度 / 是否演示 / 画面依据）：
{events}

异常记录（行为 / 程度 / 日期）：
{anomalies}

今日任务：待办 {pending} 项，已完成 {done} 项，已略过 {skipped} 项
已完成动作：{done_actions}
已略过动作：{skipped_actions}
最近几天照护反馈：
{recent_feedback}

固定动作库（action_id / 标题 / 时长 / 标签 / 执行步骤）：
{library}

请按系统要求输出 JSON。"""


def _confidence_text(value: Any) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "未知"
    if not math.isfinite(number):
        return "未知"
    return f"{round(max(0.0, min(1.0, number)) * 100)}%"


def _text_list(value: Any, *, limit: int, max_items: int) -> list[str] | None:
    if not isinstance(value, list):
        return None
    items: list[str] = []
    for entry in value:
        text = _safe_text(entry, limit)
        if text:
            items.append(text)
    return items[:max_items]


def plan_tasks(context: dict[str, Any]) -> list[dict[str, Any]] | None:
    """让 LLM 从固定动作库里挑选 2–3 个任务，并生成具体执行提示。

    只做「挑选 + 说明理由 + 补充做法」，**不创造新动作、不改积分与时长**：
    返回的 action_id 必须命中传入的动作库白名单，证据编号必须来自今天的输入事件。
    """
    if _detect_provider() == "demo":
        return None

    library = [item for item in (context.get("library") or []) if isinstance(item, dict)]
    if not library:
        return None
    valid = {str(a.get("action_id")) for a in library}
    by_action = {str(a.get("action_id")): a for a in library}

    pet = context.get("pet") or {}
    pet_bits = [
        "猫" if pet.get("species") == "cat" else "狗",
        f"{pet.get('age_years', '?')} 岁",
    ]
    if pet.get("breed"):
        pet_bits.append(str(pet["breed"]))
    if pet.get("weight_kg"):
        pet_bits.append(f"{pet['weight_kg']} 千克")
    if isinstance(pet.get("neutered"), bool):
        pet_bits.append("已绝育" if pet["neutered"] else "未绝育")
    pet_text = f"{pet.get('name', '宠物')}（{'，'.join(pet_bits)}）"
    events = [event for event in (context.get("events") or []) if isinstance(event, dict)]
    anomalies = [item for item in (context.get("anomalies") or []) if isinstance(item, dict)]
    valid_events = {str(e.get("event_id")) for e in events if e.get("event_id")}

    event_lines = "\n".join(
        f"- {e.get('event_id', '?')} / {e.get('when') or '时间未知'} / "
        f"{e.get('behavior_label') or e.get('behavior_code', '?')} / "
        f"{e.get('source_label') or '来源未知'} / 置信度 {_confidence_text(e.get('confidence'))} / "
        f"{'演示数据' if e.get('simulated') else '真实记录'} / {_safe_text(e.get('reason'), 80)}"
        for e in events[:12]
    ) or "（今天还没有事件记录）"
    anomaly_lines = "\n".join(
        f"- {a.get('behavior_label') or a.get('behavior_code', '?')} / 程度 {a.get('level', '?')} / {a.get('date', '')}"
        for a in anomalies[:6]
    ) or "（今天还没有异常记录）"
    lib_lines = "\n".join(
        f"- {a.get('action_id')} / {a.get('title')} / {a.get('duration_min')} 分钟 / "
        f"{'、'.join(a.get('tags') or [])} / 步骤：{'；'.join(str(step) for step in (a.get('steps') or [])[:3])}"
        for a in library
    )
    windows = "、".join(f"{key}={label}" for key, label in TASK_WINDOWS.items())
    user = PLAN_USER_TEMPLATE.format(
        pet=pet_text,
        now=context.get("now") or "当前时间未知",
        coverage=context.get("coverage") or "自动识别覆盖范围未知",
        windows=windows,
        recent_behaviors=context.get("recent_behaviors") or "（最近 7 天没有可识别记录）",
        events=event_lines,
        anomalies=anomaly_lines,
        pending=context.get("pending", 0),
        done=context.get("done", 0),
        skipped=context.get("skipped", 0),
        done_actions="、".join(str(a) for a in (context.get("done_actions") or [])[:6]) or "（无）",
        skipped_actions="、".join(str(a) for a in (context.get("skipped_actions") or [])[:6]) or "（无）",
        recent_feedback="\n".join(f"- {item}" for item in (context.get("recent_feedback") or [])[:8]) or "（最近没有照护反馈）",
        library=lib_lines,
    )
    try:
        raw_text = _chat(
            [{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": user}],
            vision=False,
            max_tokens=1400,
        )
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None
    try:
        parsed = _parse_json(raw_text)
    except (ValueError, RuntimeError, KeyError):
        return None

    raw = parsed.get("tasks")
    if not isinstance(raw, list):
        return None

    unavailable = set(context.get("unavailable_actions") or context.get("pending_actions") or [])
    picked: list[tuple[int, dict[str, Any]]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        aid = _safe_text(item.get("action_id"), 60)
        if aid not in valid or aid in seen or aid in unavailable:
            continue
        reason = _safe_text(item.get("reason"), 64)
        if not reason:
            continue
        detail = _safe_text(item.get("detail"), 90)
        if not detail:
            # 模型没给具体做法时，退回动作库自己的步骤，避免只给一句空泛理由。
            detail = "；".join(str(step) for step in (by_action.get(aid, {}).get("steps") or [])[:2])[:90]
        if not detail:
            continue
        window = _safe_text(item.get("window"), 30)
        if window not in TASK_WINDOWS:
            window = "soon"
        if any(term in reason or term in detail for term in FORBIDDEN_TERMS):
            # 一条越界就整批不采信，避免把诊断口径漏进任务说明
            return None

        raw_evidence = item.get("evidence_event_ids")
        evidence_ids: list[str] = []
        if isinstance(raw_evidence, list):
            for raw_id in raw_evidence[:4]:
                event_id = _safe_text(raw_id, 40)
                if event_id in valid_events and event_id not in evidence_ids:
                    evidence_ids.append(event_id)

        try:
            priority = int(item.get("priority", len(picked) + 1))
        except (TypeError, ValueError):
            priority = len(picked) + 1
        seen.add(aid)
        picked.append((priority, {
            "action_id": aid,
            "reason": reason,
            "detail": detail,
            "window": window,
            "evidence_event_ids": evidence_ids[:2],
        }))

    if not picked:
        return None
    picked.sort(key=lambda x: x[0])
    return [item for _, item in picked[:3]]
