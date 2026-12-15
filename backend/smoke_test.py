#!/usr/bin/env python3
"""
后端契约冒烟测试 —— 不依赖第三方库，直接打 HTTP。

覆盖最容易回归的几条硬约束：
  1. 统一响应壳 {code,data,message}
  2. 业务日期按 UTC+8 归日
  3. 事件确认幂等（同一事件重复确认不重复建任务）
  4. 任务完成只结算一次积分（好感度不被重复加）
  5. 模型任务编排只允许动作库内的 action_id
  6. 采纳幂等（同一天同一动作只建一次）
  7. 装扮切换可回滚（只改外观，不动判定）
  8. 非法入参返回业务错误码而不是 500

用法：
    python backend/smoke_test.py [--base http://127.0.0.1:8000]
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

API = "/api/v1"
PASS, FAIL = [], []
# 登录后填入；call() 默认带上，鉴权相关用例显式传 auth=False 走匿名
TOKEN = ""


def call(base: str, path: str, method: str = "GET", body=None, auth: bool = True):
    data = json.dumps(body).encode() if body is not None else None
    headers = {"Content-Type": "application/json"}
    if auth and TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"
    req = urllib.request.Request(base + API + path, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        # FastAPI 的入参校验失败会返回 422 与 detail 结构，测试里也要能看见
        return {"code": exc.code, "message": exc.read().decode()[:200], "data": None}


def check(name: str, cond: bool, detail: str = "") -> None:
    (PASS if cond else FAIL).append(name)
    print(("  ✓ " if cond else "  ✗ ") + name + (f"  [{detail}]" if detail and not cond else ""))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8000")
    base = ap.parse_args().base

    print("== 0. 登录与鉴权 ==")
    global TOKEN
    anon = call(base, "/events/today", auth=False)
    check("匿名访问受保护接口被拒绝（401）", anon.get("code") == 401, str(anon)[:80])
    forged = urllib.request.Request(
        base + API + "/events/today",
        headers={"Authorization": "Bearer demo-jwt-token-string"},
    )
    try:
        with urllib.request.urlopen(forged, timeout=30) as resp:
            forged_code = json.loads(resp.read().decode()).get("code")
    except urllib.error.HTTPError as exc:
        forged_code = exc.code
    check("伪造 token 被拒绝（401）", forged_code == 401, str(forged_code))

    session = call(base, "/auth/demo-login", "POST", {}, auth=False)
    TOKEN = ((session.get("data") or {}).get("access_token") or "")
    check("演示登录返回 JWT（三段式）", TOKEN.count(".") == 2, f"len={len(TOKEN)}")
    check("/auth/me 能识别当前账号", call(base, "/auth/me")["data"]["user_id"] != "", "")

    print("== 0. 并发状态隔离 ==")
    # 确认并发读写不会让同一用户的积分状态发生丢失更新。
    call(base, "/demo/reset", "POST", {})
    avatar_before = call(base, "/avatar")["data"]
    seeded_event = call(base, "/events/detect", "POST", {"hint": "eating"})
    if seeded_event.get("code") == 0 and seeded_event.get("data", {}).get("event_id"):
        event_id = seeded_event["data"]["event_id"]
        seeded_task = call(base, f"/events/{event_id}/confirm", "POST", {"action_id": "care_feed"})
    else:
        seeded_task = {"code": -1}
    if seeded_task.get("code") == 0 and seeded_task.get("data", {}).get("task", {}).get("task_id"):
        task_id = seeded_task["data"]["task"]["task_id"]
        with ThreadPoolExecutor(max_workers=8) as pool:
            concurrent_results = list(pool.map(
                lambda _: call(base, f"/tasks/{task_id}/complete", "POST", {"simulated": False}),
                range(8),
            ))
        avatar_after = call(base, "/avatar")["data"]
        check("并发重复完成只结算一次", avatar_after["points"] == avatar_before["points"] + 10,
              f'{avatar_before["points"]} → {avatar_after["points"]}')
        check("并发请求均返回业务响应", all("code" in result for result in concurrent_results))
    else:
        check("并发状态隔离测试成功创建待办", False, str(seeded_task)[:100])

    print("== 0. 重置演示数据 ==")
    call(base, "/demo/reset", "POST", {})
    print("== 1. 统一响应壳与健康检查 ==")
    health = call(base, "/health")
    check("health 返回 code=0", health.get("code") == 0, str(health)[:80])
    check("health 含 data/message", "data" in health and "message" in health)

    print("== 1.1 没有画面时不做判定、不污染事件链 ==")
    preview_before = len(call(base, "/events/today")["data"]["items"])
    no_frame = call(base, "/ai/recognize", "POST", {
        "species": "dog", "hint": "eating", "persist": False,
    })
    preview_after = len(call(base, "/events/today")["data"]["items"])
    # 「识别这一帧」在没有任何帧时给不出结论。早前这里按固定序列编一个行为，
    # 等于用户没接摄像头也能在今日页看到一条不存在的记录。
    check("无画面返回证据不足 4100，不凭空生成事件", no_frame.get("code") == 4100,
          f'code={no_frame.get("code")} msg={no_frame.get("message")}')
    check("无画面请求不写入今日事件", preview_after == preview_before,
          f"{preview_before} → {preview_after}")

    ai_status = call(base, "/ai/status")["data"]
    if ai_status.get("degraded") and not ai_status.get("local_vision"):
        # 有画面但没有可用模型，要明确说能力缺失，不能让人对着「稍后再试」一直重试
        one_px = (
            "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAgGBgcGBQgHBwcJCQgKDBQNDAsL"
            "DBkSEw8UHRofHh0aHBwgJC4nICIsIxwcKDcpLDAxNDQ0Hyc5PTgyPC4zNDL/wAALCAABAAEBAREA/8QAFAAB"
            "AAAAAAAAAAAAAAAAAAAACf/EABQQAQAAAAAAAAAAAAAAAAAAAAD/2gAIAQEAAD8AKp//2Q=="
        )
        blind = call(base, "/ai/recognize", "POST", {"species": "dog", "frame": one_px, "persist": False})
        check("有画面但无视觉模型返回 4101 且点明原因",
              blind.get("code") == 4101 and "视觉模型" in str(blind.get("message", "")),
              f'code={blind.get("code")} msg={blind.get("message")}')
        check("能力缺失时不写入事件",
              len(call(base, "/events/today")["data"]["items"]) == preview_before)
    else:
        print("  （已配置视觉模型或本机基线，跳过无模型分支的断言）")

    print("== 2. 业务日期按 UTC+8 归日 ==")
    today = call(base, "/events/today")
    utc8 = (datetime.now(timezone.utc) + timedelta(hours=8)).strftime("%Y-%m-%d")
    check("events/today 默认日期 = UTC+8 今天", today["data"]["date"] == utc8, f'{today["data"]["date"]} vs {utc8}')

    print("== 3. 事件确认幂等 ==")
    det = call(base, "/events/detect", "POST", {"hint": "eating"})
    check("检测接口可按 hint 产出结构化事件", det.get("code") == 0, str(det)[:80])
    events = call(base, "/events/today")["data"]["items"]
    check("今日存在可确认事件", len(events) > 0, f"events={len(events)}")
    if events:
        ev = events[0]
        aid = (ev.get("suggested_action_ids") or ["care_observe"])[0]
        r1 = call(base, f'/events/{ev["event_id"]}/confirm', "POST", {"action_id": aid})
        r2 = call(base, f'/events/{ev["event_id"]}/confirm', "POST", {"action_id": aid})
        t1 = r1["data"]["task"]["task_id"]
        t2 = r2["data"]["task"]["task_id"]
        check("同一事件重复确认复用同一任务", t1 == t2, f"{t1} vs {t2}")
        quality = call(base, "/insights/quality")["data"]
        check("复核后质量指标计入样本", quality["reviewed_count"] == 1, str(quality)[:100])
        check("未纠正事件的代理准确率为 100%", quality["calibrated_accuracy"] == 1.0, str(quality)[:100])
        check("已确认事件进入可行动统计",
              quality["comparison"]["pawnews"]["actionable_events"] == 1,
              str(quality["comparison"]["pawnews"]))
        corrected_event = call(base, "/events/detect", "POST", {"hint": "drinking"})["data"]
        call(base, f'/events/{corrected_event["event_id"]}/confirm', "POST", {
            "action_id": "care_litter", "corrected_behavior": "eating",
        })
        corrected_quality = call(base, "/insights/quality")["data"]
        check("纠正保留原判定并统计方向",
              corrected_quality["correction_pairs"].get("drinking->eating") == 1,
              str(corrected_quality.get("correction_pairs")))

    print("== 4. 任务完成只结算一次 ==")
    task_event = call(base, "/events/detect", "POST", {"hint": "eating"})["data"]
    task_confirmation = call(base, f'/events/{task_event["event_id"]}/confirm', "POST", {"action_id": "care_feed"})
    check("测试前置条件：成功创建可结算任务", task_confirmation.get("code") == 0)
    before = call(base, "/avatar")["data"]
    task_to_complete = (task_confirmation.get("data") or {}).get("task")
    if task_to_complete:
        tid = task_to_complete["task_id"]
        c1 = call(base, f"/tasks/{tid}/complete", "POST", {})
        check("首次完成成功", c1.get("code") == 0, str(c1)[:80])
        after1 = call(base, "/avatar")["data"]
        c2 = call(base, f"/tasks/{tid}/complete", "POST", {})
        after2 = call(base, "/avatar")["data"]
        check("重复完成被拒绝或不再加分",
              c2.get("code") != 0 or after2["points"] == after1["points"],
              f'points {after1["points"]}→{after2["points"]}')
        check("完成后积分增加", after1["points"] > before["points"],
              f'{before["points"]}→{after1["points"]}')
    else:
        check("确认事件后产生待办任务", False, "pending_tasks 为空")

    print("== 5. 模型任务编排的白名单约束 ==")
    lib = {a["action_id"] for a in call(base, "/care-actions")["data"]["items"]}
    plan = call(base, "/ai/task-plan")["data"]
    ids = [it["action_id"] for it in plan["items"]]
    check("任务非空", len(ids) > 0, str(ids))
    check("全部 action_id 都在动作库内", set(ids) <= lib, f"越界 {set(ids) - lib}")
    check("标题/时长来自库而非模型",
          all(it["title"] and it["duration_min"] > 0 for it in plan["items"]))
    preview = call(base, "/tasks/recommend")["data"]["options"]
    check("推荐预览符合 Task 时间契约",
          all(it.get("created_at") and it.get("due_at") for it in preview), str(preview)[:100])

    print("== 6. 采纳幂等 ==")
    if ids:
        # 上一项已完成任务结算，但仍可能残留未完成的同动作任务；清记录后再测幂等。
        call(base, "/records", "DELETE")
        adopt_id = "care_water_refresh"
        a1 = call(base, "/ai/task-plan/adopt", "POST", {"action_id": adopt_id, "reason": "冒烟测试"})
        a2 = call(base, "/ai/task-plan/adopt", "POST", {"action_id": adopt_id, "reason": "重复采纳"})
        check("首次采纳新建", a1["data"]["reused"] is False, str(a1["data"].get("reused")))
        check("重复采纳复用", a2["data"]["reused"] is True, str(a2["data"].get("reused")))

    print("== 7. 非法入参走业务错误码 ==")
    bad = call(base, "/ai/task-plan/adopt", "POST", {"action_id": "__not_exist__"})
    check("非法 action_id 返回 4001", bad.get("code") == 4001, str(bad)[:80])

    print("== 8. 装扮只改外观（不影响判定与好感度） ==")
    av = call(base, "/avatar")["data"]
    free_item = next(d["item_id"] for d in av["available_decorations"] if d["cost"] == 0)
    before_deco = list(av["decorations"])
    d1 = call(base, "/avatar/decorate", "PUT", {"item_id": free_item, "equipped": True})
    check("穿上免费装扮成功", d1.get("code") == 0, str(d1)[:100])
    check("穿上后装扮列表包含该道具", free_item in d1["data"]["decorations"], str(d1["data"]["decorations"]))
    check("装扮不改好感度", d1["data"]["affection"] == av["affection"],
          f'{av["affection"]}→{d1["data"]["affection"]}')
    d2 = call(base, "/avatar/decorate", "PUT", {"item_id": free_item, "equipped": False})
    check("卸下后恢复原装扮", d2["data"]["decorations"] == before_deco, str(d2["data"]["decorations"]))
    d3 = call(base, "/avatar/decorate", "PUT", {"item_id": "__not_exist__", "equipped": True})
    check("非法道具返回 4001", d3.get("code") == 4001, str(d3)[:80])

    print("== 9. 形象台词可用 ==")
    line = call(base, "/ai/pet-line")["data"]
    check("台词非空", bool(line.get("line")))
    check("台词标注了降级状态", "degraded" in line and "notice" in line)

    adjustment = call(base, "/adjustments/tomorrow")["data"]
    check("次日事项含依据", "changes" in adjustment and "basis" in adjustment)

    print("== 11. 画面来源停用 ==")
    rm = call(base, "/media/source", "DELETE", {"source": "video"})
    check("停用来源成功", rm.get("code") == 0, str(rm)[:80])
    check("停用后候选里不再出现",
          all(s["source"] != "video" for s in rm["data"]["items"]), str(rm["data"]["items"])[:100])
    check("模拟来源不能被停用",
          call(base, "/media/source", "DELETE", {"source": "simulated"}).get("code") == 4001, "")

    print("== 12. 删除本机记录 ==")
    cleared = call(base, "/records", "DELETE")
    check("删除记录返回各表条数", cleared.get("code") == 0 and "cleared" in cleared["data"], str(cleared)[:100])
    check("删除后事件为空", call(base, "/events/today")["data"]["items"] == [], "")
    keep = call(base, "/avatar")["data"]
    check("删除记录不影响形象与积分", keep["points"] > 0 and keep["affection"] > 0, str(keep)[:80])

    print(f"\n通过 {len(PASS)} 项，失败 {len(FAIL)} 项")
    if FAIL:
        print("失败项：" + "、".join(FAIL))
    return 0 if not FAIL else 1


if __name__ == "__main__":
    raise SystemExit(main())
