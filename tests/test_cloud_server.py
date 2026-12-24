"""Unit and integration tests for standalone EcoTek Cloud FastAPI server & OCR worker."""

from __future__ import annotations

import asyncio
import base64
import http.cookiejar
import io
import json
import shutil
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import uvicorn

from cloud.ocr_worker import scan_image_bytes_subprocess
from cloud.server import create_app
from src.config_store import ConfigStore


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_cccd_png(name: str, cccd: str) -> bytes:
    img = Image.new("RGB", (900, 180), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = None
    for cand in (
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(cand).exists():
            try:
                font = ImageFont.truetype(cand, 34)
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()
    draw.text((30, 65), f"1. {name}    {cccd}", fill=(10, 10, 10), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _FakeCloudManager:
    """Fast in-memory + real ConfigStore test double for CloudSessionManager."""

    def __init__(self, data_dir: Path) -> None:
        self.store = ConfigStore(data_dir)
        self.calls: list[tuple] = []
        self.open_ids: set[str] = {self.store.accounts[0].id}
        self.login_status: dict[str, str] = {}

        img = Image.new("RGB", (1024, 720), (30, 64, 175))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        self.fake_jpeg = buf.getvalue()

    async def start(self) -> None:
        pass

    async def stop(self) -> None:
        pass

    def build_state(self) -> dict:
        accounts = []
        for idx, acc in enumerate(self.store.accounts, start=1):
            is_init = acc.id in self.open_ids
            accounts.append(
                {
                    "id": acc.id,
                    "index": idx,
                    "name": acc.name,
                    "note": acc.note,
                    "cccd": acc.effective_cccd,
                    "zoom": acc.zoom,
                    "status": "ready" if is_init else "idle",
                    "login_status": self.login_status.get(acc.id, ""),
                    "page_title": "Home | EcoTek" if is_init else "",
                    "current_url": "https://hoclythuyetlaixe.eco-tek.com.vn/",
                    "muted": acc.muted,
                    "playing": False,
                    "initialized": is_init,
                    "has_saved_session": False,
                    "can_go_back": False,
                    "can_go_forward": False,
                    "elapsed_sec": 0,
                    "elapsed_text": "",
                    "elapsed_mmss": "--:--",
                    "needs_attention": False,
                    "has_lesson_timer": False,
                    "remaining_sec": None,
                    "total_sec": 0,
                    "timer_paused": False,
                    "timer_finished": False,
                    "progress_pct": 0,
                    "timer_note": "",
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
            )
        return {
            "accounts": accounts,
            "active_account_id": self.store.active_account_id,
            "layout_mode": self.store.layout_mode,
            "reminder_minutes": self.store.reminder_minutes,
            "auto_sort_by_timer": self.store.auto_sort_by_timer,
            "server_info": {
                "mode": "cloud",
                "low_mem": True,
                "open_tabs": len(self.open_ids),
                "max_open_tabs": 4,
                "ram_used_mb": 120,
                "ram_limit_mb": 512,
                "uptime_sec": 12,
            },
        }

    async def activate_account(self, acc_id: str) -> tuple[bool, str]:
        self.calls.append(("activate", acc_id))
        if self.store.get_account(acc_id) is None:
            return (False, "account_not_found")
        self.store.set_active_account(acc_id, save=True)
        self.open_ids.add(acc_id)
        return (True, "")

    async def capture_frame(self, acc_id: str, max_w: int = 0, quality: int = 75):
        self.calls.append(("frame", acc_id, max_w, quality))
        if self.store.get_account(acc_id) is None:
            return (None, "account_not_found")
        if max_w > 0:
            with Image.open(io.BytesIO(self.fake_jpeg)) as im:
                h = max(100, int(round(im.height * (max_w / float(im.width)))))
                im2 = im.resize((max_w, h))
                out = io.BytesIO()
                im2.save(out, format="JPEG", quality=quality)
                return (out.getvalue(), None)
        return (self.fake_jpeg, None)

    async def navigate_account(self, acc_id: str, action: str, url: str = "") -> bool:
        self.calls.append(("navigate", acc_id, action, url))
        return self.store.get_account(acc_id) is not None

    async def dispatch_tap(self, acc_id: str, nx: float, ny: float) -> bool:
        self.calls.append(("tap", acc_id, round(nx, 2), round(ny, 2)))
        return self.store.get_account(acc_id) is not None

    async def dispatch_scroll(self, acc_id: str, nx: float, ny: float, delta_y: float) -> bool:
        self.calls.append(("scroll", acc_id, round(nx, 2), round(ny, 2), int(delta_y)))
        return self.store.get_account(acc_id) is not None

    async def dispatch_text(self, acc_id: str, text: str) -> bool:
        self.calls.append(("text", acc_id, text))
        return self.store.get_account(acc_id) is not None

    async def dispatch_key(self, acc_id: str, key_name: str) -> bool:
        self.calls.append(("key", acc_id, key_name))
        return key_name in ("Enter", "Backspace", "Tab", "Escape")

    async def switch_lesson(
        self, acc_id: str, direction: str, apply_all: bool = False
    ) -> dict:
        self.calls.append(("switch_lesson", acc_id, direction, bool(apply_all)))
        if apply_all or acc_id == "all":
            return {
                "ok": True,
                "clicked": True,
                "apply_all": True,
                "switched_count": len(self.open_ids) or 1,
                "open_count": len(self.open_ids) or 1,
                "skipped_count": 0,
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
        if self.store.get_account(acc_id) is None:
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

    async def refresh_courses(self, acc_id: str) -> dict:
        self.calls.append(("refresh_courses", acc_id))
        if acc_id != "all" and self.store.get_account(acc_id) is None:
            return {"ok": False, "error": "account_not_found"}
        return {"ok": True, "refreshed": 1}

    async def select_course(
        self, acc_id: str, url: str, title: str = "", apply_all: bool = False
    ) -> dict:
        self.calls.append(("select_course", acc_id, url, title, bool(apply_all)))
        if not apply_all and self.store.get_account(acc_id) is None:
            return {"ok": False, "error": "account_not_found"}
        return {"ok": True, "applied_count": len(self.open_ids) if apply_all else 1, "url": url}

    async def zoom_account(self, acc_id: str, delta: float) -> bool:
        self.calls.append(("zoom", acc_id, round(delta, 2)))
        return self.store.get_account(acc_id) is not None

    async def mute_account(self, acc_id: str, mode: str) -> bool:
        self.calls.append(("mute", acc_id, mode))
        return True

    async def preload_all(self) -> dict:
        self.calls.append(("preload_all",))
        return {"ok": True, "opened": 1, "open_tabs": len(self.open_ids), "max_open_tabs": 4, "stopped_at_limit": False}

    async def reset_timer(self, acc_id: str) -> bool:
        self.calls.append(("reset_timer", acc_id))
        return self.store.get_account(acc_id) is not None

    async def reset_all_timers(self) -> bool:
        self.calls.append(("reset_all_timers",))
        return True

    def set_reminder_minutes(self, minutes: int) -> bool:
        self.calls.append(("set_reminder", int(minutes)))
        return minutes == 0 or 1 <= minutes <= 60

    def set_auto_sort(self, enabled: bool) -> bool:
        self.calls.append(("set_auto_sort", bool(enabled)))
        self.store.set_auto_sort_by_timer(enabled, save=True)
        return True

    def add_account(self, name: str, note: str = ""):
        return self.store.add_account(name, note)

    def add_accounts_batch(self, lines: list[str]):
        return self.store.add_accounts_batch(lines)

    def update_account(self, acc_id: str, name: str, note: str):
        return self.store.update_account(acc_id, name, note)

    async def delete_account(self, acc_id: str) -> bool:
        self.open_ids.discard(acc_id)
        return self.store.delete_account(acc_id)

    def move_account(self, acc_id: str, delta: int) -> bool:
        return self.store.move_account(acc_id, delta)

    async def sleep_account(self, acc_id: str) -> bool:
        if self.store.get_account(acc_id) is None:
            return False
        self.open_ids.discard(acc_id)
        self.calls.append(("sleep", acc_id))
        return True

    async def sleep_idle_accounts(self) -> int:
        slept = 0
        for aid in list(self.open_ids):
            if aid != self.store.active_account_id:
                self.open_ids.discard(aid)
                slept += 1
        self.calls.append(("sleep_idle", slept))
        return slept

    async def logout_account(self, acc_id: str) -> bool:
        if self.store.get_account(acc_id) is None:
            return False
        self.login_status[acc_id] = ""
        self.calls.append(("logout", acc_id))
        return True

    async def login_account(self, acc_id: str, cccd: str = "") -> tuple[bool, str]:
        acc = self.store.get_account(acc_id)
        if acc is None:
            return (False, "account_not_found")
        self.login_status[acc_id] = "logged_in"
        self.calls.append(("login", acc_id, cccd or acc.effective_cccd))
        return (True, "logged_in")

    async def apply_cccd_batch(
        self,
        entries: list[tuple[str, str]],
        remove_empty_placeholders: bool = False,
        move_to_front: bool = True,
        auto_login: bool = True,
    ) -> dict:
        batch, removed = self.store.sync_batch_cccd_accounts(
            entries=entries,
            remove_empty_placeholders=remove_empty_placeholders,
            move_to_front=move_to_front,
        )
        if auto_login:
            for acc in batch:
                self.login_status[acc.id] = "logged_in"
        self.calls.append(("apply_cccd_batch", len(batch), auto_login))
        return {
            "ok": True,
            "applied_count": len(batch),
            "removed_ids": removed,
            "queued_login_ids": [a.id for a in batch],
            "new_ids": [],
        }


class TestCloudServer(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_test_cloud_"))
        self.token = "cloud_test_token_xyz"
        self.mgr = _FakeCloudManager(self.tmp_dir)
        self.app = create_app(
            data_dir=self.tmp_dir,
            access_token=self.token,
            manager=self.mgr,
        )
        self.port = _free_port()
        cfg = uvicorn.Config(self.app, host="127.0.0.1", port=self.port, log_level="warning")
        self.server = uvicorn.Server(cfg)
        self.thread = threading.Thread(target=self.server.run, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.port}"

        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{self.base}/healthz", timeout=2) as r:
                    if r.status == 200:
                        break
            except Exception:
                time.sleep(0.1)

    def tearDown(self) -> None:
        self.server.should_exit = True
        self.thread.join(timeout=5.0)
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_auth_login_cookie_and_logout_flow(self) -> None:
        # Public endpoints work without token
        with urllib.request.urlopen(f"{self.base}/healthz", timeout=3) as r:
            self.assertEqual(r.status, 200)
            self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

        with urllib.request.urlopen(f"{self.base}/icon-192.png", timeout=3) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.read()[:8], b"\x89PNG\r\n\x1a\n")

        # Root unauthenticated -> login page (contains form /api/auth/login)
        with urllib.request.urlopen(f"{self.base}/", timeout=3) as r:
            self.assertEqual(r.status, 200)
            login_html = r.read().decode("utf-8")
            self.assertIn("/api/auth/login", login_html)

        # /api/state without token -> 401
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(f"{self.base}/api/state", timeout=3)
        self.assertEqual(ctx.exception.code, 401)
        ctx.exception.close()

        # Login via JSON sets HttpOnly cookie
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        req = urllib.request.Request(
            f"{self.base}/api/auth/login",
            data=json.dumps({"token": self.token}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req, timeout=3) as r:
            self.assertEqual(r.status, 200)
            self.assertTrue(json.loads(r.read().decode("utf-8"))["ok"])

        # Cookie works for / and /api/state
        with opener.open(f"{self.base}/", timeout=3) as r:
            self.assertEqual(r.status, 200)
            pwa_html = r.read().decode("utf-8")
            self.assertIn("EcoTek Cloud", pwa_html)
            self.assertIn("btnApplyCccdLogin", pwa_html)

        with opener.open(f"{self.base}/api/state", timeout=3) as r:
            self.assertEqual(r.status, 200)
            st = json.loads(r.read().decode("utf-8"))
            self.assertEqual(len(st["accounts"]), 4)
            self.assertIn("server_info", st)

        # Logout clears cookie -> next /api/state is 401
        out_req = urllib.request.Request(
            f"{self.base}/api/auth/logout", data=b"{}", method="POST"
        )
        with opener.open(out_req, timeout=3) as r:
            self.assertEqual(r.status, 200)

        with self.assertRaises(urllib.error.HTTPError) as ctx2:
            opener.open(f"{self.base}/api/state", timeout=3)
        self.assertEqual(ctx2.exception.code, 401)
        ctx2.exception.close()

    def test_account_crud_and_browser_controls(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}

        def call(method: str, path: str, body: dict | None = None) -> dict:
            req = urllib.request.Request(
                f"{self.base}{path}",
                data=json.dumps(body).encode("utf-8") if body is not None else None,
                headers=headers if body is not None else {"X-Auth-Token": self.token},
                method=method,
            )
            with urllib.request.urlopen(req, timeout=5) as r:
                self.assertEqual(r.status, 200)
                return json.loads(r.read().decode("utf-8"))

        # Add single & batch accounts
        added = call("POST", "/api/accounts", {"name": "HV Test", "note": "038095001234"})
        acc_id = added["account"]["id"]
        self.assertEqual(added["account"]["cccd"], "038095001234")

        batch = call("POST", "/api/accounts/batch", {"lines": ["HV B | 079198004567"]})
        self.assertEqual(batch["added_count"], 1)

        # Update & move
        upd = call("PUT", f"/api/accounts/{acc_id}", {"name": "HV Edited", "note": "038095001234"})
        self.assertEqual(upd["account"]["name"], "HV Edited")
        mv = call("POST", f"/api/accounts/{acc_id}/move", {"delta": -1})
        self.assertTrue(mv["ok"])

        # Frame fetch (original & resized)
        req_f = urllib.request.Request(
            f"{self.base}/api/frame/{acc_id}?w=380&q=52",
            headers={"X-Auth-Token": self.token},
        )
        with urllib.request.urlopen(req_f, timeout=5) as r:
            jpg = r.read()
            self.assertEqual(jpg[:3], b"\xff\xd8\xff")
            with Image.open(io.BytesIO(jpg)) as im:
                self.assertEqual(im.width, 380)

        # Controls
        for path, payload in [
            ("/api/activate", {"account_id": acc_id}),
            ("/api/navigate", {"account_id": acc_id, "action": "reload"}),
            ("/api/tap", {"account_id": acc_id, "nx": 0.3, "ny": 0.7}),
            ("/api/scroll", {"account_id": acc_id, "nx": 0.5, "ny": 0.5, "delta_y": 300}),
            ("/api/text", {"account_id": acc_id, "text": "038095001234"}),
            ("/api/key", {"account_id": acc_id, "key": "Enter"}),
            ("/api/zoom", {"account_id": acc_id, "delta": -0.1}),
            ("/api/mute", {"account_id": acc_id, "mode": "toggle"}),
            ("/api/preload_all", {}),
            ("/api/reset_timer", {"account_id": acc_id}),
            ("/api/reset_all_timers", {}),
            ("/api/reminder", {"minutes": 3}),
            ("/api/auto_sort", {"enabled": False}),
            (f"/api/accounts/{acc_id}/login", {"cccd": "038095001234"}),
            (f"/api/accounts/{acc_id}/sleep", {}),
            ("/api/accounts/sleep_idle", {}),
            (f"/api/accounts/{acc_id}/logout", {}),
        ]:
            resp = call("POST", path, payload)
            self.assertTrue(resp["ok"], f"Failed on {path}")

        # Delete account
        deleted = call("DELETE", f"/api/accounts/{acc_id}")
        self.assertTrue(deleted["ok"])

    def test_ocr_subprocess_and_cccd_endpoints(self) -> None:
        png_bytes = _make_cccd_png("Nguyen Van Minh", "038095001234")

        # 1. Direct async subprocess helper
        direct_res = asyncio.run(
            scan_image_bytes_subprocess([("roster.png", png_bytes)], timeout=60.0)
        )
        self.assertTrue(direct_res["ok"], direct_res)
        codes = [e["cccd"] for e in direct_res["entries"]]
        self.assertIn("038095001234", codes)

        # 2. HTTP /api/cccd/scan + /api/cccd/apply_login
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        scan_req = urllib.request.Request(
            f"{self.base}/api/cccd/scan",
            data=json.dumps(
                {
                    "images": [
                        {
                            "name": "roster.png",
                            "data_b64": base64.b64encode(png_bytes).decode("ascii"),
                        }
                    ]
                }
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(scan_req, timeout=60) as r:
            scan_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(scan_data["ok"])
            self.assertIn("038095001234", [e["cccd"] for e in scan_data["entries"]])

        apply_req = urllib.request.Request(
            f"{self.base}/api/cccd/apply_login",
            data=json.dumps(
                {
                    "entries": [{"name": "Nguyen Van Minh", "cccd": "038095001234"}],
                    "remove_empty_placeholders": True,
                    "move_to_front": True,
                    "auto_login": True,
                }
            ).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(apply_req, timeout=5) as r:
            apply_data = json.loads(r.read().decode("utf-8"))
            self.assertTrue(apply_data["ok"])
            self.assertEqual(apply_data["applied_count"], 1)

    def test_lesson_switch_endpoint_and_cloud_ui_buttons(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            self.assertIn("btnLessonPrev", html_text)
            self.assertIn("btnLessonNext", html_text)
            self.assertIn("btnTimerSwitchAll", html_text)
            self.assertIn("/api/lesson_switch", html_text)
            self.assertIn("apply_all", html_text)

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
            self.assertGreaterEqual(resp["switched_count"], 1)

        acc_id = self.mgr.store.accounts[0].id
        for direction in ("next", "prev"):
            req = urllib.request.Request(
                f"{self.base}/api/lesson_switch",
                data=json.dumps({"account_id": acc_id, "direction": direction}).encode("utf-8"),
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

        # Locked button -> 200 with clicked=False, reason=disabled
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
            data=json.dumps({"account_id": acc_id, "direction": "jump"}).encode("utf-8"),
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
            data=json.dumps({"account_id": "nonexistent", "direction": "next"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_miss:
            urllib.request.urlopen(miss_req, timeout=3)
        self.assertEqual(ctx_miss.exception.code, 404)
        ctx_miss.exception.close()

    def test_course_links_endpoints_and_cloud_ui_modal(self) -> None:
        headers = {"X-Auth-Token": self.token, "Content-Type": "application/json"}
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            self.assertIn("btnCourses", html_text)
            self.assertIn("coursesModal", html_text)
            self.assertIn("/api/courses/select", html_text)
            self.assertIn("/api/courses/refresh", html_text)

        acc_id = self.mgr.store.accounts[0].id
        ref_req = urllib.request.Request(
            f"{self.base}/api/courses/refresh",
            data=json.dumps({"account_id": acc_id}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(ref_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(resp["ok"])

        for apply_all in (False, True):
            sel_req = urllib.request.Request(
                f"{self.base}/api/courses/select",
                data=json.dumps(
                    {
                        "account_id": acc_id,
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

        for bad_url in ("javascript:alert(1)", "https://evil.example.com/slides/phish"):
            bad_req = urllib.request.Request(
                f"{self.base}/api/courses/select",
                data=json.dumps({"account_id": acc_id, "url": bad_url}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
                urllib.request.urlopen(bad_req, timeout=3)
            self.assertEqual(ctx_bad.exception.code, 400)
            ctx_bad.exception.close()

        miss_req = urllib.request.Request(
            f"{self.base}/api/courses/select",
            data=json.dumps(
                {"account_id": "nonexistent", "url": "/slides/phap-luat-1"}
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
