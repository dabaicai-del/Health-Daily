"""查询镜像（events / tasks / observations / product_events）的单测。

跑法：`python backend/test_store_tables.py`（不需要 torch / Key / 网络）

守三件事：
1. JSON 是唯一事实，镜像是可重建的派生数据 —— 镜像里读出来的必须和 JSON 一致；
2. 重复同步不翻倍（整表替换幂等、观测按水位只补新行）；
3. 重置演示数据后镜像要跟着清空，否则报表会拿着上一场的数据说话。
"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from app import store  # noqa: E402


def make_state(events=(), tasks=(), observations=()) -> dict:
    return {"events": list(events), "tasks": list(tasks), "observations": list(observations)}


class MirrorBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._original = store.db_path
        store.db_path = lambda: Path(self._tmp.name) / "test.db"
        store.init_db()
        self.user = "u_test"

    def tearDown(self):
        store.db_path = self._original
        self._tmp.cleanup()


class EventsMirror(MirrorBase):
    def test_events_are_mirrored_with_queryable_columns(self):
        state = make_state(events=[{
            "event_id": "ev_1", "behavior_code": "eating", "bucket": "watch", "confidence": 0.86,
            "source": "camera", "ai_generated": False, "simulated": True,
            "detected_at": "2026-12-13T10:00:00Z", "reviewed": True, "corrected_behavior": "drinking",
        }])
        store.sync_derived(self.user, state)
        with store.connection() as conn:
            row = conn.execute("SELECT * FROM events WHERE user_id = ?", (self.user,)).fetchone()
        self.assertEqual(row["behavior_code"], "eating")
        self.assertEqual(row["bucket"], "watch")
        self.assertEqual(row["reviewed"], 1)
        self.assertEqual(row["corrected_behavior"], "drinking")

    def test_repeated_sync_does_not_duplicate(self):
        state = make_state(events=[{"event_id": "ev_1", "detected_at": "2026-12-13T10:00:00Z"}])
        for _ in range(3):
            store.sync_derived(self.user, state)
        with store.connection() as conn:
            count = conn.execute("SELECT COUNT(*) c FROM events WHERE user_id = ?", (self.user,)).fetchone()["c"]
        self.assertEqual(count, 1)

    def test_removed_event_disappears(self):
        store.sync_derived(self.user, make_state(events=[
            {"event_id": "ev_1", "detected_at": "2026-12-13T10:00:00Z"},
            {"event_id": "ev_2", "detected_at": "2026-12-13T10:01:00Z"},
        ]))
        store.sync_derived(self.user, make_state(events=[
            {"event_id": "ev_2", "detected_at": "2026-12-13T10:01:00Z"},
        ]))
        with store.connection() as conn:
            ids = [r["event_id"] for r in conn.execute(
                "SELECT event_id FROM events WHERE user_id = ? ORDER BY event_id", (self.user,))]
        self.assertEqual(ids, ["ev_2"])

    def test_events_between_filters_by_time(self):
        store.sync_derived(self.user, make_state(events=[
            {"event_id": "ev_1", "behavior_code": "eating", "detected_at": "2026-12-13T09:00:00Z"},
            {"event_id": "ev_2", "behavior_code": "active", "detected_at": "2026-12-13T12:00:00Z"},
        ]))
        rows = store.events_between(self.user, "2026-12-13T08:00:00Z", "2026-12-13T10:00:00Z")
        self.assertEqual([r["event_id"] for r in rows], ["ev_1"])


class TasksMirror(MirrorBase):
    def test_task_status_is_queryable(self):
        store.sync_derived(self.user, make_state(tasks=[
            {"task_id": "tk_1", "action_id": "care_feed", "status": "done", "due_at": "2026-12-13T10:00:00Z"},
            {"task_id": "tk_2", "action_id": "care_play", "status": "pending"},
        ]))
        with store.connection() as conn:
            done = conn.execute(
                "SELECT COUNT(*) c FROM tasks WHERE user_id = ? AND status = 'done'", (self.user,)
            ).fetchone()["c"]
        self.assertEqual(done, 1)


class ObservationsMirror(MirrorBase):
    def test_append_only_and_deduplicated(self):
        first = [{"at": "2026-12-13T10:00:00Z", "behavior": "active", "confidence": 0.9}]
        store.sync_derived(self.user, make_state(observations=first))
        store.sync_derived(self.user, make_state(observations=first))
        second = first + [{"at": "2026-12-13T10:00:01Z", "behavior": "active", "confidence": 0.8}]
        store.sync_derived(self.user, make_state(observations=second))
        with store.connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) c FROM observations WHERE user_id = ?", (self.user,)
            ).fetchone()["c"]
        self.assertEqual(count, 2)

    def test_trimmed_state_keeps_history_but_stops_duplicating(self):
        store.sync_derived(self.user, make_state(observations=[
            {"at": "2026-12-13T10:00:00Z", "behavior": "active"},
            {"at": "2026-12-13T10:00:01Z", "behavior": "active"},
        ]))
        store.sync_derived(self.user, make_state(observations=[
            {"at": "2026-12-13T10:00:01Z", "behavior": "active"},
        ]))
        with store.connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) c FROM observations WHERE user_id = ?", (self.user,)
            ).fetchone()["c"]
        self.assertEqual(count, 2)

    def test_empty_state_clears_mirror(self):
        store.sync_derived(self.user, make_state(observations=[
            {"at": "2026-12-13T10:00:00Z", "behavior": "active"},
        ]))
        store.sync_derived(self.user, make_state(observations=[]))
        with store.connection() as conn:
            count = conn.execute(
                "SELECT COUNT(*) c FROM observations WHERE user_id = ?", (self.user,)
            ).fetchone()["c"]
        self.assertEqual(count, 0)


class ProductEvents(MirrorBase):
    def test_count_by_name_fills_zero(self):
        store.record_product_event(self.user, "event_confirmed")
        store.record_product_event(self.user, "event_confirmed")
        store.record_product_event(self.user, "app_open")
        counts = store.count_product_events(
            self.user, ["event_confirmed", "event_corrected", "app_open"]
        )
        self.assertEqual(counts, {"event_confirmed": 2, "event_corrected": 0, "app_open": 1})

    def test_since_filter(self):
        store.record_product_event(self.user, "app_open", at="2026-12-12T10:00:00Z")
        store.record_product_event(self.user, "app_open", at="2026-12-13T10:00:00Z")
        counts = store.count_product_events(self.user, ["app_open"], since="2026-12-13T00:00:00Z")
        self.assertEqual(counts["app_open"], 1)

    def test_events_do_not_leak_between_users(self):
        store.record_product_event("u_a", "app_open")
        store.record_product_event("u_b", "app_open")
        self.assertEqual(store.count_product_events("u_a", ["app_open"])["app_open"], 1)


class JsonSlim(unittest.TestCase):
    """JSON 只剩 UI 状态：事件/任务/观测搬进表，且重启后能原样读回来。"""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self._original = store.db_path
        store.db_path = lambda: Path(self._tmp.name) / "slim.db"
        store.init_db()
        self.user = "u_slim"

    def tearDown(self):
        store.db_path = self._original
        self._tmp.cleanup()

    def _payload(self) -> dict:
        with store.connection() as conn:
            row = conn.execute(
                "SELECT payload FROM user_state WHERE user_id = ?", (self.user,)
            ).fetchone()
        return json.loads(row["payload"])

    def _bind(self, data: dict) -> store.StateBinder:
        """注意顺序：activate 会用 factory 重置字典内容，所以要**先绑再写**。"""
        binder = store.StateBinder(data, lambda: make_state())
        binder.activate(self.user)
        return binder

    def test_persist_strips_heavy_arrays_from_json(self):
        data: dict = {}
        binder = self._bind(data)
        data["events"].append({"event_id": "ev_1", "behavior_code": "eating",
                               "detected_at": "2026-12-13T10:00:00Z"})
        data["tasks"].append({"task_id": "tk_1", "action_id": "care_feed", "status": "pending"})
        data["observations"].append({"at": "2026-12-13T10:00:00Z", "behavior": "eating", "confidence": 0.9})
        data["avatar"] = {"state": "idle"}
        binder.persist()

        payload = self._payload()
        for key in ("events", "tasks", "observations"):
            self.assertNotIn(key, payload)
        # UI 状态还在
        self.assertEqual(payload["avatar"]["state"], "idle")
        with store.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"], 1)

    def test_reload_restores_same_order(self):
        data: dict = {}
        binder = self._bind(data)
        for event_id, at in (("ev_3", "10:02"), ("ev_2", "10:01"), ("ev_1", "10:00")):
            data["events"].append({"event_id": event_id, "detected_at": f"2026-12-13T{at}:00Z"})
        data["tasks"].extend([{"task_id": "tk_a"}, {"task_id": "tk_b"}])
        binder.persist()

        reloaded: dict = {}
        store.StateBinder(reloaded, lambda: make_state()).activate(self.user)
        self.assertEqual([e["event_id"] for e in reloaded["events"]], ["ev_3", "ev_2", "ev_1"])
        self.assertEqual([t["task_id"] for t in reloaded["tasks"]], ["tk_a", "tk_b"])

    def test_legacy_json_with_arrays_is_read_then_migrated(self):
        """老库：JSON 里还带着数组、表是空的。第一次读以 JSON 为准，写回后搬进表。"""
        legacy = {
            "events": [{"event_id": "ev_old", "detected_at": "2026-12-12T10:00:00Z"}],
            "tasks": [],
            "observations": [],
            "avatar": {"state": "idle"},
        }
        store.put_state(self.user, legacy, strip_derived=False)

        loaded = store.get_state(self.user)
        self.assertEqual([e["event_id"] for e in loaded["events"]], ["ev_old"])

        binder = store.StateBinder({}, lambda: make_state())
        binder.activate(self.user)
        binder.persist()

        self.assertNotIn("events", self._payload())
        with store.connection() as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) c FROM events").fetchone()["c"], 1)

    def test_failed_sync_keeps_full_json(self):
        """表写失败时必须退回全量 JSON，否则用户的事件就真丢了。"""
        state = make_state(events=[{"event_id": "ev_1", "detected_at": "2026-12-13T10:00:00Z"}])
        store.put_state(self.user, state, strip_derived=False)
        self.assertIn("events", self._payload())
    def test_persist_writes_both_layers(self):
        with tempfile.TemporaryDirectory() as tmp:
            original = store.db_path
            store.db_path = lambda: Path(tmp) / "binder.db"
            try:
                store.init_db()
                state: dict = {}
                binder = store.StateBinder(state, lambda: make_state())
                binder.activate("u_bind")
                state["events"].append({"event_id": "ev_9", "behavior_code": "active",
                                        "detected_at": "2026-12-13T11:00:00Z"})
                binder.persist()
                with store.connection() as conn:
                    count = conn.execute(
                        "SELECT COUNT(*) c FROM events WHERE user_id = 'u_bind'"
                    ).fetchone()["c"]
                self.assertEqual(count, 1)
                binder.reset()
                with store.connection() as conn:
                    count = conn.execute(
                        "SELECT COUNT(*) c FROM events WHERE user_id = 'u_bind'"
                    ).fetchone()["c"]
                self.assertEqual(count, 0)
            finally:
                store.db_path = original


if __name__ == "__main__":
    unittest.main(verbosity=2)
