"""Unit & API tests for EcoTek Cloud Pro upgrade features."""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from cloud.alerts import AlertNotifier
from cloud.cloud_ui import render_cloud_html
from cloud.server import create_app
from cloud.session_manager import CloudSessionManager
from src.config_store import AccountItem, ConfigStore
from src.course_links import CourseItem


def _make_course(url: str, title: str, pct: int | None = 0, completed: bool = False) -> CourseItem:
    return CourseItem(
        url=url,
        title=title,
        progress_pct=pct,
        completed=completed,
    )


def _make_store(tmp_dir: Path, names_and_cccds: list[tuple[str, str]]) -> ConfigStore:
    store = ConfigStore(tmp_dir)
    store.mobile_token = "test_pro_token"
    store.accounts = []
    for i, (name, cccd) in enumerate(names_and_cccds, start=1):
        store.accounts.append(
            AccountItem(id=f"a000000{i}", name=name, note=cccd, zoom=1.0, muted=True)
        )
    if store.accounts:
        store.active_account_id = store.accounts[0].id
    store.save()
    return store


class TestAlertNotifier(unittest.TestCase):
    def test_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            n = AlertNotifier.from_env()
        self.assertFalse(n.enabled)
        self.assertEqual(n.channels, [])
        self.assertFalse(n.notify("k1", "hello"))
        res = asyncio.run(n.send_test())
        self.assertFalse(res["ok"])

    def test_webhook_and_telegram_send_and_cooldown(self) -> None:
        calls: list[tuple[str, dict]] = []

        class _FakeResp:
            status = 200

            def __enter__(self) -> "_FakeResp":
                return self

            def __exit__(self, *args: object) -> None:
                return None

        def _fake_urlopen(req, timeout=8.0):
            calls.append((req.full_url, json.loads(req.data.decode("utf-8"))))
            return _FakeResp()

        n = AlertNotifier(
            telegram_bot_token="123:ABC",
            telegram_chat_id="999",
            webhook_url="https://example.invalid/hook",
            cooldown_sec=60.0,
        )
        self.assertTrue(n.enabled)
        self.assertEqual(n.channels, ["telegram", "webhook"])

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
            res = n._send_sync("Xin chào", title="Test Title", level="success")
        self.assertTrue(res["ok"])
        self.assertEqual(res["channels"], ["telegram", "webhook"])
        self.assertEqual(len(calls), 2)
        self.assertIn("api.telegram.org/bot123:ABC/sendMessage", calls[0][0])
        self.assertEqual(calls[0][1]["chat_id"], "999")
        self.assertEqual(calls[1][0], "https://example.invalid/hook")
        self.assertEqual(calls[1][1]["level"], "success")

        async def _run_notify() -> tuple[bool, bool, bool]:
            with patch("urllib.request.urlopen", side_effect=_fake_urlopen):
                first = n.notify("dup_key", "msg1")
                second = n.notify("dup_key", "msg2")
                forced = n.notify("dup_key", "msg3", force=True)
                await asyncio.sleep(0.05)
                return first, second, forced

        first, second, forced = asyncio.run(_run_notify())
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertTrue(forced)


class TestCloudProManagerFeatures(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = _make_store(
            self.tmp_dir,
            [
                ("Nguyễn Văn A", "038095001111"),
                ("Trần Thị B", "038095002222"),
                ("Lê Văn C", "038095003333"),
            ],
        )
        self.mgr = CloudSessionManager(self.tmp_dir)
        self.mgr.max_open_tabs = 2
        self.mgr.low_mem = True

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_activity_log_ring_buffer_and_filtering(self) -> None:
        for i in range(90):
            kind = "lesson_done" if i % 2 == 0 else "watchdog_heal"
            self.mgr.record_activity(kind, f"event {i}", account_id="acc_1", account_name="A")
        all_events = self.mgr.get_activity_log(limit=100)
        self.assertEqual(len(all_events), 80)  # maxlen=80
        self.assertEqual(all_events[0]["message"], "event 89")
        filtered = self.mgr.get_activity_log(limit=10, kind="lesson_done")
        self.assertEqual(len(filtered), 10)
        self.assertTrue(all(ev["kind"] == "lesson_done" for ev in filtered))

    def test_smart_and_finish_first_rotation_strategies(self) -> None:
        p1 = self.mgr._panes["a0000001"]
        p2 = self.mgr._panes["a0000002"]
        p3 = self.mgr._panes["a0000003"]
        # a0000001: all done (100%)
        p1.course_list.courses = [
            _make_course("https://hoclythuyetlaixe.eco-tek.com.vn/slides/c1-1", "Môn 1", 100, True)
        ]
        # a0000002: 0% not started
        p2.course_list.courses = [
            _make_course("https://hoclythuyetlaixe.eco-tek.com.vn/slides/c1-1", "Môn 1", 0, False)
        ]
        # a0000003: 80% in-progress (closest to 100%)
        p3.course_list.courses = [
            _make_course("https://hoclythuyetlaixe.eco-tek.com.vn/slides/c1-1", "Môn 1", 80, False)
        ]

        self.mgr._rotation_queue = ["a0000001", "a0000002", "a0000003"]
        self.mgr.set_auto_rotate(strategy="smart")
        self.assertEqual(self.mgr._rotation_queue, ["a0000003", "a0000002", "a0000001"])

        # Order restoration
        self.mgr._rotation_queue = ["a0000001", "a0000002", "a0000003"]
        self.mgr.set_auto_rotate(strategy="finish_first")
        self.assertEqual(self.mgr._rotation_queue, ["a0000003", "a0000002", "a0000001"])

        # Checkpoint round-trip persists strategy
        self.mgr._save_rotation_state()
        mgr2 = CloudSessionManager(self.tmp_dir)
        mgr2.max_open_tabs = 2
        mgr2.low_mem = True
        self.assertEqual(mgr2.rotation_strategy, "finish_first")

    async def test_prioritize_account_and_manual_ram_drain(self) -> None:
        self.mgr._rotation_queue = ["a0000001", "a0000002", "a0000003"]
        self.mgr._rotation_completed_ids.add("a0000003")
        res = await self.mgr.prioritize_account("a0000003", start_now=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["queue_pos"], 1)
        self.assertEqual(self.mgr._rotation_queue[0], "a0000003")
        self.assertNotIn("a0000003", self.mgr._rotation_completed_ids)

        bad = await self.mgr.prioritize_account("missing_id")
        self.assertFalse(bad["ok"])

        # Drain with 0 open tabs recycles immediately
        r0 = await self.mgr.request_manual_ram_drain()
        self.assertTrue(r0["ok"])
        self.assertTrue(r0["recycled_now"])
        self.assertEqual(self.mgr._ram_recycles_count, 1)

        # Drain with 1 open tab sets pending drain flag
        self.mgr._panes["a0000001"].initialized = True
        r1 = await self.mgr.request_manual_ram_drain()
        self.assertTrue(r1["ok"])
        self.assertFalse(r1["recycled_now"])
        self.assertTrue(r1["drain_pending"])
        self.assertTrue(self.mgr._browser_recycle_pending)

    def test_analytics_and_csv_export(self) -> None:
        today = self.mgr._local_date_str()
        p1 = self.mgr._panes["a0000001"]
        p2 = self.mgr._panes["a0000002"]
        p3 = self.mgr._panes["a0000003"]
        p1.daily_study_date = today
        p1.daily_study_sec = 5400  # 1h 30p
        p2.daily_study_date = today
        p2.daily_study_sec = 1800  # 30p
        p3.daily_study_date = "2000-01-01"
        p3.daily_study_sec = 9999
        p1.course_list.courses = [
            _make_course("https://hoclythuyetlaixe.eco-tek.com.vn/slides/c1-1", "Đạo đức", 100, True)
        ]
        p2.course_list.courses = [
            _make_course("https://hoclythuyetlaixe.eco-tek.com.vn/slides/c1-1", "Đạo đức", 50, False)
        ]
        self.mgr._mark_pane_finished_round_unlocked("a0000001")
        an = self.mgr.get_analytics()
        self.assertEqual(an["total_students"], 3)
        self.assertEqual(an["students_all_done"], 1)
        self.assertEqual(an["overall_avg_pct"], 75.0)
        self.assertEqual(an["lessons_completed_session"], 1)
        self.assertEqual(an["daily_study_total_sec"], 7200)
        self.assertEqual(an["daily_study_date"], today)
        self.assertEqual(p3.daily_study_sec, 0)
        self.assertIn("ram_pressure_level", an)

        csv_text = self.mgr.export_progress_csv()
        self.assertTrue(csv_text.startswith("\ufeff"))
        self.assertIn("Họ tên", csv_text)
        self.assertIn("Học hôm nay", csv_text)
        self.assertIn("1h 30p", csv_text)
        self.assertIn("Nguyễn Văn A", csv_text)
        self.assertIn("038095001111", csv_text)
        self.assertIn("Hoàn thành 100%", csv_text)

    def test_daily_study_no_backward_reset_and_vn_tz(self) -> None:
        from cloud.session_manager import _VN_TZ

        self.assertEqual(_VN_TZ.utcoffset(None).total_seconds(), 7 * 3600)
        p1 = self.mgr._panes["a0000001"]
        p1.daily_study_date = "2026-12-30"
        p1.daily_study_sec = 23000
        p1.daily_limit_date = "2026-12-30"
        # Lagging UTC clock ("2026-12-29") must NOT wipe "2026-12-30".
        self.assertFalse(self.mgr._reset_pane_daily_if_new_day(p1, "2026-12-29"))
        self.assertEqual(p1.daily_study_date, "2026-12-30")
        self.assertEqual(p1.daily_study_sec, 23000)
        self.assertEqual(p1.daily_limit_date, "2026-12-30")
        # Advancing to a genuinely newer date resets cleanly.
        p1.daily_study_date = "2026-12-29"
        p1.daily_limit_date = "2026-12-29"
        self.assertTrue(self.mgr._reset_pane_daily_if_new_day(p1, "2026-12-30"))
        self.assertEqual(p1.daily_study_date, "2026-12-30")
        self.assertEqual(p1.daily_study_sec, 0)
        self.assertEqual(p1.daily_limit_date, "")


class TestCloudProApiAndUi(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp_dir = Path(self._tmp.name)
        self.store = _make_store(
            self.tmp_dir,
            [
                ("Nguyễn Văn A", "038095001111"),
                ("Trần Thị B", "038095002222"),
            ],
        )
        self.mgr = CloudSessionManager(self.tmp_dir)
        self.mgr.max_open_tabs = 2
        self.mgr.low_mem = True
        self.app = create_app(data_dir=self.tmp_dir, access_token="test_pro_token", manager=self.mgr)
        self.hdr = {"X-Auth-Token": "test_pro_token"}

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_frame_etag_and_304(self) -> None:
        fake_jpeg = b"\xff\xd8\xff\xe0TESTJPEGDATA\xff\xd9"

        async def _fake_capture(acc_id: str, max_w: int = 0, quality: int = 75):
            return (fake_jpeg, "")

        with patch.object(self.mgr, "capture_frame", side_effect=_fake_capture):
            client = TestClient(self.app)
            r1 = client.get("/api/frame/a0000001", headers=self.hdr)
            self.assertEqual(r1.status_code, 200)
            self.assertEqual(r1.content, fake_jpeg)
            etag = r1.headers.get("etag")
            self.assertTrue(etag)

            r2 = client.get(
                "/api/frame/a0000001",
                headers={**self.hdr, "If-None-Match": etag},
            )
            self.assertEqual(r2.status_code, 304)

    def test_pro_endpoints(self) -> None:
        self.mgr.record_activity("lesson_done", "Hoàn thành 1 bài: Nguyễn Văn A")
        client = TestClient(self.app)

        ra = client.get("/api/activity?limit=10", headers=self.hdr)
        self.assertEqual(ra.status_code, 200)
        self.assertEqual(len(ra.json()["events"]), 1)

        ran = client.get("/api/analytics", headers=self.hdr)
        self.assertEqual(ran.status_code, 200)
        self.assertIn("overall_avg_pct", ran.json()["analytics"])

        rrot = client.post("/api/auto_rotate", json={"strategy": "smart"}, headers=self.hdr)
        self.assertEqual(rrot.status_code, 200)
        self.assertEqual(rrot.json()["auto_rotate"]["strategy"], "smart")

        rprio = client.post(
            "/api/rotation/prioritize",
            json={"account_id": "a0000002", "start_now": False},
            headers=self.hdr,
        )
        self.assertEqual(rprio.status_code, 200)
        self.assertEqual(rprio.json()["queue_pos"], 1)

        rcsv = client.get("/api/reports/progress.csv", headers=self.hdr)
        self.assertEqual(rcsv.status_code, 200)
        self.assertIn("text/csv", rcsv.headers.get("content-type", ""))
        self.assertIn("Nguyễn Văn A", rcsv.content.decode("utf-8-sig"))

        rdrain = client.post("/api/maintenance/drain_ram", json={}, headers=self.hdr)
        self.assertEqual(rdrain.status_code, 200)
        self.assertTrue(rdrain.json()["ok"])

        ralert = client.post("/api/alerts/test", json={}, headers=self.hdr)
        self.assertIn(ralert.status_code, (200, 400))

        rupd = client.post("/api/update_app", json={"pull": False}, headers=self.hdr)
        self.assertEqual(rupd.status_code, 200)
        upd_json = rupd.json()
        self.assertTrue(upd_json["ok"])
        self.assertFalse(upd_json["restarting"])
        self.assertIn("ui_version", upd_json)

    def test_cloud_ui_renders_all_pro_controls_and_valid_js(self) -> None:
        html = render_cloud_html("tok123", app_version="protest1")
        for needle in (
            'id="btnStratOrder"',
            'id="btnStratSmart"',
            'id="btnStratFinish"',
            'id="activityList"',
            'id="kpiOverallPct"',
            'id="kpiDailyStudy"',
            "formatDailyStudyVi",
            'id="btnExportCsv"',
            'id="btnCopyReport"',
            'id="progSearchInput"',
            'id="accSearchInput"',
            'id="btnQualSaver"',
            'id="btnQualBalanced"',
            'id="btnQualHd"',
            'id="btnDrainRam"',
            'id="btnPushSyncNow"',
            'id="btnUpdateApp"',
            "/api/update_app",
            'id="btnTestAlert"',
            'id="btnEditDeleteAcc"',
            "pv-del-btn",
            "timer-del-btn",
            "handleDeleteAccountClick",
            "If-None-Match",
        ):
            self.assertIn(needle, html)

        # Verify inline <script> syntax with Node if available
        s_start = html.find("<script>")
        s_end = html.rfind("</script>")
        self.assertGreater(s_start, 0)
        self.assertGreater(s_end, s_start)
        js_code = html[s_start + len("<script>") : s_end]
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as tf:
            tf.write(js_code)
            js_path = tf.name
        try:
            proc = subprocess.run(
                ["node", "--check", js_path],
                capture_output=True,
                text=True,
                timeout=15,
            )
            self.assertEqual(proc.returncode, 0, f"JS syntax error:\n{proc.stderr}")
        except FileNotFoundError:
            pass
        finally:
            try:
                os.unlink(js_path)
            except OSError:
                pass


if __name__ == "__main__":
    unittest.main()
