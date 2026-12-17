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

CARE_SYSTEM = """你是宠物远程照护助手的文案编辑。输入是一段结构化的今日照护数据，
你要把它写成给主人看的简短中文文案。必须只输出一个 JSON 对象，
不要输出任何解释文字或 Markdown 围栏，字段如下：
{"headline": string, "advice": string, "note": string}
headline：一句今日概括，不超过 24 字。
advice：一条最值得先做的照护建议，不超过 46 字，必须落在输入给出的动作范围内，
不要凭空发明新动作。
note：一段"每日手记"口吻的收口文字，不超过 90 字，温和、具体、有画面感。
硬性禁止：不得推断病因、不得下诊断、不得提用药或治疗、不得作因果断言、
不得建议立即就医以外的医疗处置。只能描述观察到的变化和照护动作。"""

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

今日事件（行为码 / 分档 / 依据）：
{events}

异常记录：
{anomalies}

任务情况：待办 {pending} 项，已完成 {done} 项
{actions}


请按系统要求输出 JSON。注意：没有事件时也要给一条常规照护建议，
不要把"演示数据"写成真实检测结果。"""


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
        notice = "当前没有视觉识别模型；照护建议按演示规则生成，不会分析上传画面"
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
        return "当前没有视觉识别模型；规则演示不会分析上传画面"
    if vision_kind == "local_baseline":
        return "本机三分类基线只对活动行为作粗判；进食/饮水、休息和其他行为均不自动判定。"
    if active == "demo":
        return "当前没有可用视觉识别端点；规则演示不会分析上传画面。"
    return "自动识别仅在有限跨域样本上验证：活动中与合并进食/饮水。休息和舔毛可能被误判，结果需主人核对。"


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

def _chat(messages: list[dict[str, Any]], *, vision: bool, timeout: int = 25) -> str:
    """调用 OpenAI 兼容 /chat/completions，返回 assistant 的文本内容。

    只依赖标准库 urllib，与 imagegen.py 一致，不新增第三方依赖。
    """
    base_url, api_key, vlm_model, llm_model = _endpoint()
    payload: dict[str, Any] = {
        "model": vlm_model if vision else llm_model,
        "messages": messages,
        "temperature": 0.2,
        "max_tokens": 400,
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
    """把今日结构化数据写成三段个性化文案。失败或降级返回 None。"""
    if _detect_provider() == "demo":
        return None

    pet = context.get("pet") or {}
    events = context.get("events") or []
    anomalies = context.get("anomalies") or []
    actions = context.get("actions") or []

    event_lines = "\n".join(
        f"- {e.get('behavior_code', '?')} / {e.get('bucket', '?')} / {_safe_text(e.get('reason'), 50)}"
        for e in events[:12]
    ) or "（今天还没有事件记录）"
    anomaly_lines = "\n".join(
        f"- {a.get('behavior_code', '?')} 程度 {a.get('level', '?')}（{a.get('date', '')}）"
        for a in anomalies[:8]
    ) or "（今天还没有异常记录）"
    action_lines = "可用照护动作：" + "、".join(str(a) for a in actions[:10]) if actions else "可用照护动作：见固定动作库"

    user = CARE_USER_TEMPLATE.format(
        pet=f"{pet.get('name', '宠物')}，{'猫' if pet.get('species') == 'cat' else '狗'}，{pet.get('breed', '未知品种')}，{pet.get('age_years', '?')} 岁",
        events=event_lines,
        anomalies=anomaly_lines,
        pending=context.get("pending", 0),
        done=context.get("done", 0),
        actions=action_lines,
    )
    try:
        parsed = _parse_json(_chat(
            [{"role": "system", "content": CARE_SYSTEM}, {"role": "user", "content": user}],
            vision=False,
        ))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None

    headline = _safe_text(parsed.get("headline"), 24)
    advice = _safe_text(parsed.get("advice"), 46)
    note = _safe_text(parsed.get("note"), 90)
    if not headline or not advice or not note:
        return None
    joined = headline + advice + note
    if any(term in joined for term in FORBIDDEN_TERMS):
        return None

    return {
        "headline": headline,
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

PLAN_SYSTEM = """你是宠物远程照护助手的任务编排。输入是今日事件、异常记录、待办情况
与一份固定照护动作库。你要从动作库里挑选 2–3 个今天最该做的动作。
必须只输出一个 JSON 对象，不要输出任何解释文字或 Markdown 围栏：
{"tasks": [{"action_id": string, "reason": string, "priority": integer}]}
硬性规则：
- action_id 必须严格取自输入给出的动作库，不得发明、不得改写、不得拼接新 id。
- reason 说明为什么做这件事，不超过 40 字，只能引用输入里出现过的事实。
- priority 是 1–3 的整数，1 表示最先做，同一批里不能重复。
- 已在当前待办里的动作不要重复选。
- 不得推断病因、不得下诊断、不得提用药或治疗、不得作因果断言。
- 今日没有任何事件与异常时，选日常基础照护，reason 写「日常保持」。"""

PLAN_USER_TEMPLATE = """宠物：{pet}
今日事件：{events}
异常记录：{anomalies}
当前待办 {pending} 项，已完成 {done} 项

固定动作库（action_id / 标题 / 时长 / 标签）：
{library}

请按系统要求输出 JSON。"""


def plan_tasks(context: dict[str, Any]) -> list[dict[str, Any]] | None:
    """让 LLM 从固定动作库里挑选 2–3 个任务。

    只做「挑选 + 说明理由」，**不创造新动作、不改积分与时长**：
    返回的 action_id 必须命中传入的动作库白名单，否则整批丢弃。
    这样既用上了大模型的上下文判断，又保住幂等与可回溯。
    """
    if _detect_provider() == "demo":
        return None

    library = context.get("library") or []
    if not library:
        return None
    valid = {str(a.get("action_id")) for a in library}

    pet = context.get("pet") or {}
    events = context.get("events") or []
    anomalies = context.get("anomalies") or []
    lib_lines = "\n".join(
        f"- {a.get('action_id')} / {a.get('title')} / {a.get('duration_min')} 分钟 / {'、'.join(a.get('tags') or [])}"
        for a in library
    )
    user = PLAN_USER_TEMPLATE.format(
        pet=f"{pet.get('name', '宠物')}（{'猫' if pet.get('species') == 'cat' else '狗'}，{pet.get('age_years', '?')} 岁）",
        events="、".join(str(e) for e in events[:8]) or "（今天还没有事件记录）",
        anomalies="、".join(str(a) for a in anomalies[:6]) or "（今天还没有异常记录）",
        pending=context.get("pending", 0),
        done=context.get("done", 0),
        library=lib_lines,
    )
    try:
        parsed = _parse_json(_chat(
            [{"role": "system", "content": PLAN_SYSTEM}, {"role": "user", "content": user}],
            vision=False,
        ))
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError,
            ValueError, RuntimeError, KeyError, OSError):
        return None

    raw = parsed.get("tasks")
    if not isinstance(raw, list):
        return None

    pending_actions = set(context.get("pending_actions") or [])
    picked: list[tuple[int, dict[str, Any]]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        aid = _safe_text(item.get("action_id"), 60)
        if aid not in valid or aid in seen or aid in pending_actions:
            continue
        reason = _safe_text(item.get("reason"), 40)
        if not reason:
            continue
        if any(term in reason for term in FORBIDDEN_TERMS):
            # 一条越界就整批不采信，避免把诊断口径漏进任务说明
            return None
        try:
            priority = int(item.get("priority", len(picked) + 1))
        except (TypeError, ValueError):
            priority = len(picked) + 1
        seen.add(aid)
        picked.append((priority, {"action_id": aid, "reason": reason}))

    if not picked:
        return None
    picked.sort(key=lambda x: x[0])
    return [item for _, item in picked[:3]]
