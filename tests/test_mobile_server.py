"""Unit tests for MobileCompanionServer authentication, PWA assets, and API routes."""

from __future__ import annotations

import http.cookiejar
import io
import json
import unittest
import urllib.error
import urllib.parse
import urllib.request

from PIL import Image

from src.mobile_server import MobileCompanionServer, generate_qr_png


class _FakeAdapter:
    def __init__(self) -> None:
        self.active_id = "acc1"
        self.layout_mode = "1x1"
        self.calls: list[tuple] = []
        img = Image.new("RGB", (1200, 800), (30, 64, 175))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        self.fake_jpeg = buf.getvalue()

    def get_state(self) -> dict:
        return {
            "accounts": [
                {
                    "id": "acc1",
                    "index": 1,
                    "name": "Học viên 1",
                    "note": "",
                    "status": "ready",
                    "page_title": "Bài 1",
                    "current_url": "https://hoclythuyetlaixe.eco-tek.com.vn/",
                    "muted": False,
                    "playing": False,
                    "initialized": True,
                    "has_prev_lesson": True,
                    "can_prev_lesson": True,
                    "prev_lesson_label": "Bài trước",
                    "has_next_lesson": True,
                    "can_next_lesson": True,
                    "next_lesson_label": "Bài tiếp",
                    "courses": [
                        {
                            "title": "Pháp luật GTĐB",
                            "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
                            "progress_pct": 50,
                            "completed": False,
                        }
                    ],
                    "current_course_url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
                    "current_course_title": "Pháp luật GTĐB",
                    "courses_logged_in": True,
                    "courses_loading": False,
                }
            ],
            "active_account_id": self.active_id,
            "layout_mode": self.layout_mode,
        }

    def capture_frame(self, acc_id: str, timeout: float = 3.0):
        self.calls.append(("frame", acc_id))
        if acc_id != "acc1":
            return (None, "account_not_found")
        return (self.fake_jpeg, None)

    def activate_account(self, acc_id: str) -> bool:
        self.calls.append(("activate", acc_id))
        if acc_id != "acc1":
            return False
        self.active_id = acc_id
        return True

    def navigate_account(self, acc_id: str, action: str, url: str = "") -> bool:
        self.calls.append(("navigate", acc_id, action, url))
        return True

    def mute_account(self, acc_id: str, mode: str) -> bool:
        self.calls.append(("mute", acc_id, mode))
        return True

    def set_layout(self, mode: str) -> bool:
        self.calls.append(("layout", mode))
        self.layout_mode = mode
        return True

    def dispatch_tap(self, acc_id: str, nx: float, ny: float) -> bool:
        self.calls.append(("tap", acc_id, round(nx, 2), round(ny, 2)))
        return acc_id == "acc1"

    def dispatch_scroll(self, acc_id: str, nx: float, ny: float, delta_y: float) -> bool:
        self.calls.append(("scroll", acc_id, round(nx, 2), round(ny, 2), int(delta_y)))
        return acc_id == "acc1"

    def dispatch_text(self, acc_id: str, text: str) -> bool:
        self.calls.append(("text", acc_id, text))
        return acc_id == "acc1"

    def dispatch_key(self, acc_id: str, key_name: str) -> bool:
        self.calls.append(("key", acc_id, key_name))
        return key_name in ("Enter", "Backspace", "Tab", "Escape")

    def preload_all(self) -> bool:
        self.calls.append(("preload_all",))
        return True

    def zoom_account(self, acc_id: str, delta: float) -> bool:
        self.calls.append(("zoom", acc_id, round(delta, 2)))
        return acc_id == "acc1"

    def reset_timer(self, acc_id: str) -> bool:
        self.calls.append(("reset_timer", acc_id))
        return acc_id == "acc1"

    def set_reminder_minutes(self, minutes: int) -> bool:
        self.calls.append(("set_reminder", int(minutes)))
        return minutes == 0 or 1 <= minutes <= 60

    def reset_all_timers(self) -> bool:
        self.calls.append(("reset_all_timers",))
        return True

    def set_auto_sort(self, enabled: bool) -> bool:
        self.calls.append(("set_auto_sort", bool(enabled)))
        return True

    def switch_lesson(
        self, acc_id: str, direction: str, apply_all: bool = False
    ) -> dict:
        self.calls.append(("switch_lesson", acc_id, direction, bool(apply_all)))
        if apply_all or acc_id == "all":
            return {
                "ok": True,
                "clicked": True,
                "apply_all": True,
                "switched_count": 2,
                "open_count": 3,
                "skipped_count": 1,
                "reason": "ok",
                "label": "Bài tiếp" if direction == "next" else "Bài trước",
                "direction": direction,
            }
        if acc_id == "locked":
            return {
                "ok": False,
                "clicked": False,
                "apply_all": False,
                "switched_count": 0,
                "open_count": 1,
                "skipped_count": 1,
                "reason": "disabled",
                "label": "Bài tiếp",
                "direction": direction,
            }
        if acc_id != "acc1":
            return {
                "ok": False,
                "clicked": False,
                "apply_all": False,
                "switched_count": 0,
                "open_count": 0,
                "skipped_count": 0,
                "reason": "account_not_found",
                "label": "",
                "direction": direction,
            }
        return {
            "ok": True,
            "clicked": True,
            "apply_all": False,
            "switched_count": 1,
            "open_count": 1,
            "skipped_count": 0,
            "reason": "ok",
            "label": "Bài tiếp" if direction == "next" else "Bài trước",
            "direction": direction,
        }

    def refresh_courses(self, acc_id: str) -> dict:
        self.calls.append(("refresh_courses", acc_id))
        if acc_id not in ("acc1", "all"):
            return {"ok": False, "error": "account_not_found"}
        return {"ok": True, "refreshed": 1}

    def select_course(
        self,
        acc_id: str,
        url: str,
        title: str = "",
        apply_all: bool = False,
        enter_first_lesson: bool = True,
    ) -> dict:
        self.calls.append(
            ("select_course", acc_id, url, title, bool(apply_all), bool(enter_first_lesson))
        )
        if not apply_all and acc_id != "acc1":
            return {"ok": False, "error": "account_not_found"}
        return {
            "ok": True,
            "applied_count": 2 if apply_all else 1,
            "url": url,
            "enter_first_lesson": bool(enter_first_lesson),
        }

    def fetch_course_lessons(self, acc_id: str, course_url: str) -> dict:
        self.calls.append(("fetch_course_lessons", acc_id, course_url))
        if acc_id not in ("acc1", "all"):
            return {"ok": False, "error": "account_not_found", "lessons": []}
        return {
            "ok": True,
            "course_url": course_url,
            "first_lesson_url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101",
            "lessons": [
                {
                    "title": "Bài 1",
                    "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101",
                    "completed": False,
                }
            ],
        }


class TestMobileServer(unittest.TestCase):
    def setUp(self) -> None:
        self.adapter = _FakeAdapter()
        self.token = "test_secret_123"
        self.server = MobileCompanionServer(
            adapter=self.adapter,
            token=self.token,
            preferred_port=0,
            bind_host="127.0.0.1",
        )
        self.assertTrue(self.server.start())
        self.base = f"http://127.0.0.1:{self.server.port}"

    def tearDown(self) -> None:
        self.server.stop()

    def test_auth_401_and_cookie_flow(self) -> None:
        # Without token -> 401
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{self.base}/api/state", timeout=3)
        self.assertEqual(ctx.exception.code, 401)

        # Open root with ?token= sets HttpOnly cookie
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        with opener.open(f"{self.base}/?token={self.token}", timeout=3) as r:
            self.assertEqual(r.status, 200)
            html_text = r.read().decode("utf-8")
            self.assertIn("EcoTek Multi", html_text)
            self.assertIn("manifest.json", html_text)

        # Subsequent call with cookie only (no ?token=) succeeds
        with opener.open(f"{self.base}/api/state", timeout=3) as r:
            self.assertEqual(r.status, 200)
            data = json.loads(r.read().decode("utf-8"))
            self.assertEqual(data["active_account_id"], "acc1")

    def test_manifest_and_public_icons(self) -> None:
        for path in ("/icon-192.png", "/icon-512.png"):
            with urllib.request.urlopen(f"{self.base}{path}", timeout=3) as r:
                png = r.read()
                self.assertEqual(r.status, 200)
                self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")

        with urllib.request.urlopen(
            f"{self.base}/manifest.json?token={self.token}", timeout=3
        ) as r:
            mf = json.loads(r.read().decode("utf-8"))
            self.assertEqual(mf["display"], "standalone")
            self.assertIn(self.token, mf["start_url"])

    def test_frame_and_control_endpoints(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}

        # Frame returns valid JPEG
        req = urllib.request.Request(f"{self.base}/api/frame/acc1", headers={"X-Auth-Token": self.token})
        with urllib.request.urlopen(req, timeout=3) as r:
            jpg = r.read()
            self.assertEqual(r.status, 200)
            self.assertEqual(jpg[:3], b"\xff\xd8\xff")
            self.assertGreater(len(jpg), 1000)

        # POST tap, scroll, activate, text, key
        for path, payload in [
            ("/api/activate", {"account_id": "acc1"}),
            ("/api/tap", {"account_id": "acc1", "nx": 0.25, "ny": 0.75}),
            ("/api/scroll", {"account_id": "acc1", "nx": 0.5, "ny": 0.5, "delta_y": 320}),
            ("/api/text", {"account_id": "acc1", "text": "012345678901"}),
            ("/api/key", {"account_id": "acc1", "key": "Enter"}),
        ]:
            post_req = urllib.request.Request(
                f"{self.base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(post_req, timeout=3) as r:
                self.assertEqual(r.status, 200)
                self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

        self.assertIn(("tap", "acc1", 0.25, 0.75), self.adapter.calls)
        self.assertIn(("scroll", "acc1", 0.5, 0.5, 320), self.adapter.calls)
        self.assertIn(("text", "acc1", "012345678901"), self.adapter.calls)
        self.assertIn(("key", "acc1", "Enter"), self.adapter.calls)

    def test_resize_frame_and_extra_actions(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}

        # Resized frame returns valid smaller JPEG of width 380
        req = urllib.request.Request(
            f"{self.base}/api/frame/acc1?w=380&q=52",
            headers={"X-Auth-Token": self.token},
        )
        with urllib.request.urlopen(req, timeout=3) as r:
            resized = r.read()
            self.assertEqual(r.status, 200)
            self.assertEqual(resized[:3], b"\xff\xd8\xff")
            with Image.open(io.BytesIO(resized)) as img:
                self.assertEqual(img.width, 380)

        for path, payload in [
            ("/api/preload_all", {}),
            ("/api/zoom", {"account_id": "acc1", "delta": -0.1}),
            ("/api/reset_timer", {"account_id": "acc1"}),
            ("/api/reminder", {"minutes": 3}),
            ("/api/reset_all_timers", {}),
        ]:
            post_req = urllib.request.Request(
                f"{self.base}{path}",
                data=json.dumps(payload).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(post_req, timeout=3) as r:
                self.assertEqual(r.status, 200)
                self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

        self.assertIn(("preload_all",), self.adapter.calls)
        self.assertIn(("zoom", "acc1", -0.1), self.adapter.calls)
        self.assertIn(("reset_timer", "acc1"), self.adapter.calls)
        self.assertIn(("set_reminder", 3), self.adapter.calls)
        self.assertIn(("reset_all_timers",), self.adapter.calls)

    def test_qr_png_generation(self) -> None:
        png = generate_qr_png(self.server.get_share_url())
        self.assertEqual(png[:8], b"\x89PNG\r\n\x1a\n")
        self.assertGreater(len(png), 200)

    def test_app_update_endpoints_and_ui_version(self) -> None:
        initial_ver = self.server.ui_version
        self.assertTrue(initial_ver)

        # Unauthenticated /api/version -> 401
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{self.base}/api/version", timeout=3)
        self.assertEqual(ctx.exception.code, 401)

        # Root HTML includes update controls and current ui_version
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            self.assertIn("btnUpdateApp", html_text)
            self.assertIn("updateBanner", html_text)
            self.assertIn(initial_ver, html_text)

        # /api/state and /api/version return ui_version
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        with urllib.request.urlopen(
            urllib.request.Request(f"{self.base}/api/state", headers={"X-Auth-Token": self.token}),
            timeout=3,
        ) as r:
            state_data = json.loads(r.read().decode("utf-8"))
            self.assertEqual(state_data["ui_version"], initial_ver)

        with urllib.request.urlopen(
            urllib.request.Request(f"{self.base}/api/version", headers={"X-Auth-Token": self.token}),
            timeout=3,
        ) as r:
            ver_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(ver_data["ok"])
            self.assertEqual(ver_data["ui_version"], initial_ver)

        # POST /api/update_app succeeds
        upd_req = urllib.request.Request(
            f"{self.base}/api/update_app",
            data=b"{}",
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(upd_req, timeout=3) as r:
            upd_data = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(upd_data["ok"])
            self.assertEqual(upd_data["ui_version"], initial_ver)

        # PC push update bumps version and propagates to /api/state
        bumped_ver, changed = self.server.reload_mobile_ui(force_bump=True)
        self.assertTrue(changed)
        self.assertNotEqual(bumped_ver, initial_ver)
        with urllib.request.urlopen(
            urllib.request.Request(f"{self.base}/api/state", headers={"X-Auth-Token": self.token}),
            timeout=3,
        ) as r:
            state_data2 = json.loads(r.read().decode("utf-8"))
            self.assertEqual(state_data2["ui_version"], bumped_ver)

    def test_auto_sort_endpoint_and_ui_button(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            self.assertIn("btnAutoSort", html_text)

        for enabled in (False, True):
            req = urllib.request.Request(
                f"{self.base}/api/auto_sort",
                data=json.dumps({"enabled": enabled}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as r:
                resp = json.loads(r.read().decode("utf-8"))
                self.assertEqual(r.status, 200)
                self.assertTrue(resp["ok"])
                self.assertEqual(resp["auto_sort_by_timer"], enabled)
            self.assertIn(("set_auto_sort", enabled), self.adapter.calls)

    def test_lesson_switch_endpoint_and_ui_buttons(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            self.assertIn("btnLessonPrev", html_text)
            self.assertIn("btnLessonNext", html_text)
            self.assertIn("btnTimerSwitchAll", html_text)
            self.assertIn("/api/lesson_switch", html_text)
            self.assertIn("apply_all", html_text)
            self.assertNotIn("{{", html_text)
            self.assertNotIn("}}", html_text)

        batch_req = urllib.request.Request(
            f"{self.base}/api/lesson_switch",
            data=json.dumps(
                {"account_id": "all", "direction": "next", "apply_all": True}
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(batch_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(resp["ok"])
            self.assertTrue(resp["clicked"])
            self.assertTrue(resp["apply_all"])
            self.assertEqual(resp["switched_count"], 2)
            self.assertEqual(resp["open_count"], 3)
            self.assertEqual(resp["skipped_count"], 1)

        for direction in ("next", "prev"):
            req = urllib.request.Request(
                f"{self.base}/api/lesson_switch",
                data=json.dumps({"account_id": "acc1", "direction": direction}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=3) as r:
                resp = json.loads(r.read().decode("utf-8"))
                self.assertEqual(r.status, 200)
                self.assertTrue(resp["ok"])
                self.assertTrue(resp["clicked"])
                self.assertEqual(resp["reason"], "ok")
                self.assertEqual(resp["direction"], direction)

        # Locked button returns 200 with clicked=False and reason=disabled
        locked_req = urllib.request.Request(
            f"{self.base}/api/lesson_switch",
            data=json.dumps({"account_id": "locked", "direction": "next"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(locked_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertFalse(resp["ok"])
            self.assertFalse(resp["clicked"])
            self.assertEqual(resp["reason"], "disabled")

        # Invalid direction -> 400
        bad_req = urllib.request.Request(
            f"{self.base}/api/lesson_switch",
            data=json.dumps({"account_id": "acc1", "direction": "skip"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
            urllib.request.urlopen(bad_req, timeout=3)
        self.assertEqual(ctx_bad.exception.code, 400)
        ctx_bad.exception.close()

        # Unknown account -> 404
        miss_req = urllib.request.Request(
            f"{self.base}/api/lesson_switch",
            data=json.dumps({"account_id": "missing_id", "direction": "next"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_miss:
            urllib.request.urlopen(miss_req, timeout=3)
        self.assertEqual(ctx_miss.exception.code, 404)
        ctx_miss.exception.close()

    def test_course_links_endpoints_and_ui_modal(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            for marker in (
                "btnCourses",
                "coursesModal",
                "batchActionBar",
                "btnCoursesAll",
                "btnLessonPrev",
                "btnLessonNext",
                "btnTimerCoursesAll",
                "btnTimerSwitchAll",
                "btnCourseScopeAll",
                "btnCourseScopeSingle",
                "collectUniqueCourses",
                "/api/courses/select",
                "/api/courses/refresh",
            ):
                self.assertIn(marker, html_text)
            self.assertNotIn("{{", html_text)
            self.assertNotIn("}}", html_text)

        # Refresh courses for acc1
        ref_req = urllib.request.Request(
            f"{self.base}/api/courses/refresh",
            data=json.dumps({"account_id": "acc1"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(ref_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(resp["ok"])

        # Select valid course for single account, apply_all=True, and account_id="all"
        for target_id, apply_all in (("acc1", False), ("acc1", True), ("all", False)):
            sel_req = urllib.request.Request(
                f"{self.base}/api/courses/select",
                data=json.dumps(
                    {
                        "account_id": target_id,
                        "url": "/slides/phap-luat-1",
                        "title": "Pháp luật GTĐB",
                        "apply_all": apply_all,
                    }
                ).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with urllib.request.urlopen(sel_req, timeout=3) as r:
                resp = json.loads(r.read().decode("utf-8"))
                self.assertEqual(r.status, 200)
                self.assertTrue(resp["ok"])
                self.assertEqual(
                    resp["url"],
                    "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
                )
        self.assertIn(
            (
                "select_course",
                "all",
                "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
                "Pháp luật GTĐB",
                True,
                True,
            ),
            self.adapter.calls,
        )

        # Explicit enter_first_lesson=False forwards correctly
        ov_req = urllib.request.Request(
            f"{self.base}/api/courses/select",
            data=json.dumps(
                {
                    "account_id": "acc1",
                    "url": "/slides/phap-luat-1",
                    "title": "Pháp luật GTĐB",
                    "enter_first_lesson": False,
                }
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(ov_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertFalse(resp["enter_first_lesson"])
        self.assertIn(
            (
                "select_course",
                "acc1",
                "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
                "Pháp luật GTĐB",
                False,
                False,
            ),
            self.adapter.calls,
        )

        # Fetch sub-lessons endpoint + mobile HTML contains sub-lesson UI
        ls_req = urllib.request.Request(
            f"{self.base}/api/courses/lessons",
            data=json.dumps({"account_id": "acc1", "course_url": "/slides/phap-luat-1"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(ls_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(resp["ok"])
            self.assertEqual(len(resp["lessons"]), 1)

        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_out = r.read().decode("utf-8")
            self.assertIn("lesson-sublist", html_out)
            self.assertIn("course-expand-btn", html_out)

        # Unsafe or off-origin URLs -> 400
        for bad_url in ("javascript:alert(1)", "https://evil.example.com/slides/phish"):
            bad_req = urllib.request.Request(
                f"{self.base}/api/courses/select",
                data=json.dumps({"account_id": "acc1", "url": bad_url}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
                urllib.request.urlopen(bad_req, timeout=3)
            self.assertEqual(ctx_bad.exception.code, 400)
            ctx_bad.exception.close()

        # Unknown account -> 404
        miss_req = urllib.request.Request(
            f"{self.base}/api/courses/select",
            data=json.dumps(
                {"account_id": "unknown_acc", "url": "/slides/phap-luat-1"}
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_miss:
            urllib.request.urlopen(miss_req, timeout=3)
        self.assertEqual(ctx_miss.exception.code, 404)
        ctx_miss.exception.close()


if __name__ == "__main__":
    unittest.main()
