"""Unit and integration tests for standalone EcoTek Cloud FastAPI server & OCR worker."""

from __future__ import annotations

import asyncio
import base64
import http.cookiejar
import io
import json
import os
import shutil
import socket
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from unittest import mock
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import uvicorn

from cloud.ocr_worker import scan_image_bytes_subprocess
from cloud.server import create_app
from cloud.session_manager import CloudBrowserPane, CloudSessionManager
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
        self.sleeping_ids: set[str] = set()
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
            is_sleep = is_init and (acc.id in self.sleeping_ids)
            is_logged = self.login_status.get(acc.id, "") == "logged_in"
            status = "sleeping" if is_sleep else ("ready" if is_init else "idle")
            accounts.append(
                {
                    "id": acc.id,
                    "index": idx,
                    "name": acc.name,
                    "note": acc.note,
                    "cccd": acc.effective_cccd,
                    "zoom": acc.zoom,
                    "status": status,
                    "login_status": self.login_status.get(acc.id, ""),
                    "page_title": "Home | EcoTek" if is_init else "",
                    "current_url": "https://hoclythuyetlaixe.eco-tek.com.vn/",
                    "muted": acc.muted,
                    "playing": False,
                    "initialized": is_init,
                    "sleeping": is_sleep,
                    "sleep_mode": "background" if is_sleep else "none",
                    "logged_in": is_logged,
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
                "sleeping_tabs": len(self.sleeping_ids & self.open_ids),
                "max_open_tabs": 4,
                "ram_used_mb": 120,
                "ram_limit_mb": 512,
                "uptime_sec": 12,
            },
        }

    async def activate_account(self, acc_id: str, wake: bool = True) -> tuple[bool, str]:
        self.calls.append(("activate", acc_id, bool(wake)))
        if self.store.get_account(acc_id) is None:
            return (False, "account_not_found")
        self.store.set_active_account(acc_id, save=True)
        self.open_ids.add(acc_id)
        if wake:
            self.sleeping_ids.discard(acc_id)
        return (True, "")

    async def wake_account(self, acc_id: str) -> tuple[bool, str]:
        self.calls.append(("wake", acc_id))
        if self.store.get_account(acc_id) is None:
            return (False, "account_not_found")
        self.open_ids.add(acc_id)
        self.sleeping_ids.discard(acc_id)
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
        if not apply_all and self.store.get_account(acc_id) is None:
            return {"ok": False, "error": "account_not_found"}
        return {
            "ok": True,
            "applied_count": len(self.open_ids) if apply_all else 1,
            "open_count": len(self.open_ids) if apply_all else 1,
            "apply_all": bool(apply_all),
            "enter_first_lesson": bool(enter_first_lesson),
            "url": url,
        }

    async def fetch_course_lessons(self, acc_id: str, course_url: str) -> dict:
        self.calls.append(("fetch_course_lessons", acc_id, course_url))
        if acc_id != "all" and self.store.get_account(acc_id) is None:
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
        self.sleeping_ids.discard(acc_id)
        return self.store.delete_account(acc_id)

    def move_account(self, acc_id: str, delta: int) -> bool:
        return self.store.move_account(acc_id, delta)

    async def sleep_account(self, acc_id: str, mode: str = "auto") -> tuple[bool, str]:
        if self.store.get_account(acc_id) is None:
            return (False, "")
        eff = "deep" if mode == "deep" else (
            "background"
            if (mode == "background" or self.login_status.get(acc_id) == "logged_in")
            else "deep"
        )
        if eff == "background":
            self.open_ids.add(acc_id)
            self.sleeping_ids.add(acc_id)
        else:
            self.sleeping_ids.discard(acc_id)
            self.open_ids.discard(acc_id)
        self.calls.append(("sleep", acc_id, mode, eff))
        return (True, eff)

    async def sleep_idle_accounts(self, mode: str = "auto") -> dict[str, int]:
        bg = 0
        deep = 0
        for aid in list(self.open_ids):
            if aid == self.store.active_account_id:
                continue
            if mode in ("auto", "background") and aid in self.sleeping_ids:
                continue
            _, eff = await self.sleep_account(aid, mode=mode)
            if eff == "background":
                bg += 1
            else:
                deep += 1
        self.calls.append(("sleep_idle", mode, bg, deep))
        return {"slept_count": bg + deep, "background_count": bg, "deep_count": deep}

    async def logout_account(self, acc_id: str) -> bool:
        if self.store.get_account(acc_id) is None:
            return False
        self.login_status[acc_id] = ""
        self.sleeping_ids.discard(acc_id)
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

    def test_head_probes_return_200(self) -> None:
        for path in ("/healthz", "/"):
            req = urllib.request.Request(f"{self.base}{path}", method="HEAD")
            with urllib.request.urlopen(req, timeout=3) as r:
                self.assertEqual(r.status, 200)
                self.assertEqual(r.read(), b"")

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
            self.assertIn("ecotek_cloud_accounts_backup_v1", pwa_html)
            self.assertIn("autoRestoredAttempted", pwa_html)
            self.assertIn("restoreFromLocalBackup", pwa_html)
            self.assertIn("low_ram", pwa_html)

        # /api/sync/push requires auth and returns disabled/not_supported cleanly when off
        sync_req = urllib.request.Request(
            f"{self.base}/api/sync/push", data=b"{}", method="POST"
        )
        with self.assertRaises(urllib.error.HTTPError) as sync_ctx:
            opener.open(sync_req, timeout=3)
        self.assertEqual(sync_ctx.exception.code, 400)
        sync_ctx.exception.close()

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

        # 1. Direct async subprocess helper (standard and low-mem)
        direct_res = asyncio.run(
            scan_image_bytes_subprocess([("roster.png", png_bytes)], timeout=60.0)
        )
        self.assertTrue(direct_res["ok"], direct_res)
        codes = [e["cccd"] for e in direct_res["entries"]]
        self.assertIn("038095001234", codes)

        low_mem_res = asyncio.run(
            scan_image_bytes_subprocess([("roster.png", png_bytes)], timeout=60.0, low_mem=True)
        )
        self.assertTrue(low_mem_res["ok"], low_mem_res)
        self.assertIn("038095001234", [e["cccd"] for e in low_mem_res["entries"]])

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
            self.assertIn("btnLessonNext", html_text)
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
            for marker in (
                "coursesModal",
                "batchActionBar",
                "btnCoursesAll",
                "btnLessonNext",
                "btnCourseScopeAll",
                "btnCourseScopeSingle",
                "collectUniqueCourses",
                "/api/courses/select",
                "/api/courses/refresh",
                "/api/courses/lessons",
                "lesson-sublist",
                "course-expand-btn",
            ):
                self.assertIn(marker, html_text)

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

        for target_id, apply_all in ((acc_id, False), (acc_id, True), ("all", False)):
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
                if target_id == "all" or apply_all:
                    self.assertTrue(resp.get("apply_all"))
                    self.assertIn("open_count", resp)

        ls_req = urllib.request.Request(
            f"{self.base}/api/courses/lessons",
            data=json.dumps({"account_id": acc_id, "course_url": "/slides/phap-luat-1"}).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(ls_req, timeout=3) as r:
            resp = json.loads(r.read().decode("utf-8"))
            self.assertEqual(r.status, 200)
            self.assertTrue(resp["ok"])
            self.assertEqual(len(resp["lessons"]), 1)

        ov_req = urllib.request.Request(
            f"{self.base}/api/courses/select",
            data=json.dumps(
                {
                    "account_id": acc_id,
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

        # Unknown account -> 404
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

    def test_background_sleep_and_wake_endpoints_and_ui(self) -> None:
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

        # Verify UI markers for background sleep
        with urllib.request.urlopen(f"{self.base}/?token={self.token}", timeout=3) as r:
            html_text = r.read().decode("utf-8")
            self.assertEqual(r.status, 200)
            self.assertIn("phClock", html_text)
            self.assertIn("/wake", html_text)
            self.assertIn("Ngủ chạy ngầm", html_text)

        acc1 = self.mgr.store.accounts[0].id
        acc2 = self.mgr.store.accounts[1].id

        # Mark acc1 logged in, open acc2 unlogged
        self.mgr.login_status[acc1] = "logged_in"
        self.mgr.open_ids.add(acc2)

        # sleep(auto) -> background for logged-in acc1
        r_auto = call("POST", f"/api/accounts/{acc1}/sleep", {})
        self.assertTrue(r_auto["ok"])
        self.assertEqual(r_auto["sleep_mode"], "background")
        self.assertIn(acc1, self.mgr.sleeping_ids)

        # activate with wake=False keeps acc1 sleeping
        r_act_nw = call("POST", "/api/activate", {"account_id": acc1, "wake": False})
        self.assertTrue(r_act_nw["ok"])
        self.assertIn(acc1, self.mgr.sleeping_ids)

        # activate with wake=True wakes acc1
        r_act_w = call("POST", "/api/activate", {"account_id": acc1, "wake": True})
        self.assertTrue(r_act_w["ok"])
        self.assertNotIn(acc1, self.mgr.sleeping_ids)

        # explicit background sleep then wake endpoint
        r_bg = call("POST", f"/api/accounts/{acc1}/sleep", {"mode": "background"})
        self.assertTrue(r_bg["ok"])
        self.assertEqual(r_bg["sleep_mode"], "background")
        r_wake = call("POST", f"/api/accounts/{acc1}/wake", {})
        self.assertTrue(r_wake["ok"])
        self.assertNotIn(acc1, self.mgr.sleeping_ids)

        # unknown account wake -> 404
        req_miss_wake = urllib.request.Request(
            f"{self.base}/api/accounts/nonexistent/wake",
            data=b"{}",
            headers=headers,
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_mw:
            urllib.request.urlopen(req_miss_wake, timeout=3)
        self.assertEqual(ctx_mw.exception.code, 404)
        ctx_mw.exception.close()

        # invalid sleep mode -> 400
        for bad_path in (f"/api/accounts/{acc1}/sleep", "/api/accounts/sleep_idle"):
            req_bad = urllib.request.Request(
                f"{self.base}{bad_path}",
                data=json.dumps({"mode": "invalid_xyz"}).encode("utf-8"),
                headers=headers,
                method="POST",
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
                urllib.request.urlopen(req_bad, timeout=3)
            self.assertEqual(ctx_bad.exception.code, 400)
            ctx_bad.exception.close()

        # deep sleep closes tab
        r_deep = call("POST", f"/api/accounts/{acc1}/sleep", {"mode": "deep"})
        self.assertTrue(r_deep["ok"])
        self.assertEqual(r_deep["sleep_mode"], "deep")
        self.assertNotIn(acc1, self.mgr.open_ids)

        # sleep_idle returns counts
        self.mgr.open_ids.update({acc1, acc2})
        self.mgr.store.set_active_account(acc2, save=True)
        r_idle = call("POST", "/api/accounts/sleep_idle", {"mode": "auto"})
        self.assertTrue(r_idle["ok"])
        self.assertEqual(r_idle["slept_count"], 1)
        self.assertEqual(r_idle["background_count"], 1)
        self.assertEqual(r_idle["deep_count"], 0)


class _FakePage:
    def __init__(self, url: str, title: str = "EcoTek", dom_logged_in: bool = False) -> None:
        self.url = url
        self._title = title
        self._dom_logged_in = dom_logged_in
        self._closed = False
        self.viewport_size = {"width": 1024, "height": 720}
        self.screenshot_calls = 0
        self.muted_calls: list[bool] = []
        self.next_click_calls = 0

    def is_closed(self) -> bool:
        return self._closed

    async def title(self) -> str:
        return self._title

    async def screenshot(self, **kwargs) -> bytes:
        self.screenshot_calls += 1
        return b"\xff\xd8\xff\xe0fakejpeg"

    async def evaluate(self, script: str, *args):
        s = str(script or "")
        if "video, audio" in s:
            val = bool(args[0]) if args else True
            self.muted_calls.append(val)
            return None
        if "oe_login_form" in s and "o_user_menu" in s:
            return self._dom_logged_in
        if "can_prev_lesson" in s or "LESSON_NAV" in s or "o_wslides_fs_slide_next" in s:
            if "click(" in s or ".click()" in s:
                self.next_click_calls += 1
                return {"clicked": True, "reason": "ok", "label": "Bài tiếp", "direction": "next"}
            return {
                "has_prev": True,
                "can_prev": False,
                "prev_label": "Bài trước",
                "has_next": True,
                "can_next": True,
                "next_label": "Bài tiếp",
            }
        if "ect_countdown" in s and "slide_key" in s:
            return {"found": False}
        if "window.history.length" in s:
            return True
        return None


class _FakeContext:
    def __init__(self, page: _FakePage, tag: str = "SESS") -> None:
        self.page = page
        self.tag = tag
        self.closed = False
        self.close_calls = 0

    async def storage_state(self) -> dict:
        return {"cookies": [{"name": "session_id", "value": self.tag}], "origins": []}

    async def close(self) -> None:
        self.closed = True
        self.close_calls += 1
        self.page._closed = True


class TestCloudBackgroundSleep(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_bg_sleep_"))
        self.mgr = CloudSessionManager(self.tmp_dir)

    async def asyncTearDown(self) -> None:
        await self.mgr.stop()
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def _attach_fake_session(
        self,
        pane: CloudBrowserPane,
        *,
        url: str,
        tag: str,
        remaining_sec: Optional[float] = None,
        logged_in: bool = True,
        dom_logged_in: bool = False,
    ) -> tuple[_FakeContext, _FakePage]:
        page = _FakePage(url=url, title=f"Page {tag}", dom_logged_in=dom_logged_in)
        ctx = _FakeContext(page=page, tag=tag)
        pane.context = ctx  # type: ignore[assignment]
        pane.page = page  # type: ignore[assignment]
        pane.initialized = True
        pane.background_sleep = False
        pane.status = "ready"
        pane.current_url = url
        pane.last_url = url
        pane.page_title = page._title
        pane.login_status = "logged_in" if logged_in else ""
        if remaining_sec is not None:
            pane.lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "remaining_sec": float(remaining_sec),
                    "total_sec": float(max(remaining_sec, 300.0)),
                    "paused": False,
                    "finished": False,
                    "slide_key": "/slides/slide/bai-1-101",
                },
                now_mono=1000.0,
            )
            pane.lesson_nav.update_from_probe(
                {
                    "has_prev": True,
                    "can_prev": False,
                    "prev_label": "Bài trước",
                    "has_next": True,
                    "can_next": True,
                    "next_label": "Bài tiếp",
                }
            )
        return ctx, page

    async def test_logged_in_pane_auto_sleep_keeps_countdown_and_nav_alive(self) -> None:
        acc = self.mgr.store.accounts[0]
        pane = self.mgr._panes[acc.id]
        ctx, page = self._attach_fake_session(
            pane,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101",
            tag="COOKIE_A",
            remaining_sec=120.0,
            logged_in=True,
        )

        ok, mode = await pane.sleep_tab(mode="auto")
        self.assertTrue(ok)
        self.assertEqual(mode, "background")
        self.assertTrue(pane.initialized)
        self.assertTrue(pane.background_sleep)
        self.assertEqual(pane.status, "sleeping")
        self.assertFalse(ctx.closed)
        self.assertEqual(ctx.close_calls, 0)
        self.assertTrue(pane.state_file.exists())
        self.assertIn("COOKIE_A", pane.state_file.read_text(encoding="utf-8"))
        self.assertIn(True, page.muted_calls)

        # JPEG frame capture is skipped while sleeping
        jpg, err = await self.mgr.capture_frame(acc.id)
        self.assertIsNone(jpg)
        self.assertEqual(err, "sleeping")
        self.assertEqual(page.screenshot_calls, 0)

        # Countdown continues decreasing over time while sleeping
        self.assertEqual(pane.lesson_timer.remaining_seconds(now_mono=1000.0), 120)
        self.assertEqual(pane.lesson_timer.remaining_seconds(now_mono=1045.0), 75)

        # Batch lesson switch still clicks next and preserves sleeping status
        sw = await self.mgr.switch_lesson(acc.id, "next", apply_all=True)
        self.assertTrue(sw["ok"])
        self.assertTrue(sw["clicked"])
        self.assertEqual(page.next_click_calls, 1)
        self.assertEqual(pane.status, "sleeping")

        # build_state exposes sleeping fields
        st = self.mgr.build_state()
        self.assertEqual(st["server_info"]["sleeping_tabs"], 1)
        acc_st = next(a for a in st["accounts"] if a["id"] == acc.id)
        self.assertTrue(acc_st["initialized"])
        self.assertTrue(acc_st["sleeping"])
        self.assertEqual(acc_st["sleep_mode"], "background")
        self.assertTrue(acc_st["has_lesson_timer"])

        # wake_tab restores ready state & user's mute=False preference without closing context
        pane.muted = False
        woke_ok, woke_err = await pane.wake_tab()
        self.assertTrue(woke_ok)
        self.assertEqual(woke_err, "")
        self.assertFalse(pane.background_sleep)
        self.assertEqual(pane.status, "ready")
        self.assertFalse(ctx.closed)
        self.assertEqual(page.muted_calls[-1], False)

        # Cancel background scheduled refresh task cleanly
        if pane._post_refresh_task and not pane._post_refresh_task.done():
            pane._post_refresh_task.cancel()

    async def test_unlogged_and_deep_sleep_close_context(self) -> None:
        acc1, acc2 = self.mgr.store.accounts[0], self.mgr.store.accounts[1]
        p1, p2 = self.mgr._panes[acc1.id], self.mgr._panes[acc2.id]

        ctx1, _ = self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            tag="UNLOGGED",
            remaining_sec=None,
            logged_in=False,
        )
        ok1, mode1 = await p1.sleep_tab(mode="auto")
        self.assertTrue(ok1)
        self.assertEqual(mode1, "deep")
        self.assertFalse(p1.initialized)
        self.assertFalse(p1.background_sleep)
        self.assertEqual(p1.status, "idle")
        self.assertTrue(ctx1.closed)
        self.assertTrue(p1.state_file.exists())

        lesson_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-202"
        ctx2, _ = self._attach_fake_session(
            p2,
            url=lesson_url,
            tag="LOGGED_DEEP",
            remaining_sec=90.0,
            logged_in=True,
        )
        ok2, mode2 = await p2.sleep_tab(mode="deep")
        self.assertTrue(ok2)
        self.assertEqual(mode2, "deep")
        self.assertFalse(p2.initialized)
        self.assertFalse(p2.background_sleep)
        self.assertEqual(p2.last_url, lesson_url)
        self.assertTrue(ctx2.closed)
        self.assertTrue(p2.state_file.exists())

    async def test_sleep_idle_accounts_mix_and_no_double_count(self) -> None:
        acc_active, acc_logged, acc_unlogged = (
            self.mgr.store.accounts[0],
            self.mgr.store.accounts[1],
            self.mgr.store.accounts[2],
        )
        self.mgr.store.set_active_account(acc_active.id, save=False)

        p_act = self.mgr._panes[acc_active.id]
        p_log = self.mgr._panes[acc_logged.id]
        p_unl = self.mgr._panes[acc_unlogged.id]

        ctx_act, _ = self._attach_fake_session(
            p_act,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/active-1",
            tag="ACT",
            remaining_sec=180.0,
            logged_in=True,
        )
        ctx_log, _ = self._attach_fake_session(
            p_log,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bg-2",
            tag="LOG",
            remaining_sec=150.0,
            logged_in=True,
        )
        ctx_unl, _ = self._attach_fake_session(
            p_unl,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            tag="UNL",
            remaining_sec=None,
            logged_in=False,
        )

        res1 = await self.mgr.sleep_idle_accounts(mode="auto")
        self.assertEqual(res1, {"slept_count": 2, "background_count": 1, "deep_count": 1})
        self.assertFalse(p_act.background_sleep)
        self.assertFalse(ctx_act.closed)
        self.assertTrue(p_log.background_sleep)
        self.assertTrue(p_log.initialized)
        self.assertFalse(ctx_log.closed)
        self.assertEqual(p_log.lesson_timer.remaining_seconds(now_mono=1030.0), 120)
        self.assertFalse(p_unl.initialized)
        self.assertTrue(ctx_unl.closed)

        # Repeating sleep_idle does not double-count already sleeping pane
        res2 = await self.mgr.sleep_idle_accounts(mode="auto")
        self.assertEqual(res2, {"slept_count": 0, "background_count": 0, "deep_count": 0})

    async def test_select_course_all_concurrent_preserves_sleeping_status(self) -> None:
        acc1, acc2 = self.mgr.store.accounts[0], self.mgr.store.accounts[1]
        p1, p2 = self.mgr._panes[acc1.id], self.mgr._panes[acc2.id]

        self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
            tag="C1",
            remaining_sec=None,
            logged_in=True,
        )
        self._attach_fake_session(
            p2,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
            tag="C2",
            remaining_sec=60.0,
            logged_in=True,
        )
        ok_sleep, mode = await p2.sleep_tab(mode="auto")
        self.assertTrue(ok_sleep)
        self.assertEqual(mode, "background")

        nav_calls: list[tuple[str, str, str]] = []

        async def _fake_nav_p1(action: str, url: str = "") -> bool:
            nav_calls.append((acc1.id, action, url))
            return True

        async def _fake_nav_p2(action: str, url: str = "") -> bool:
            nav_calls.append((acc2.id, action, url))
            return True

        p1.navigate = _fake_nav_p1  # type: ignore[method-assign]
        p2.navigate = _fake_nav_p2  # type: ignore[method-assign]

        target_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        res = await self.mgr.select_course("all", target_url, "Pháp luật GTĐB", apply_all=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["apply_all"])
        self.assertEqual(res["open_count"], 2)
        self.assertEqual(res["applied_count"], 2)
        self.assertEqual(p2.status, "sleeping")
        self.assertTrue(p2.background_sleep)
        self.assertEqual(len(nav_calls), 2)

    async def test_prepare_for_ocr_sleeps_idle_tabs_and_guards_low_ram(self) -> None:
        self.mgr.low_mem = True
        acc1, acc2 = self.mgr.store.accounts[0], self.mgr.store.accounts[1]
        p1, p2 = self.mgr._panes[acc1.id], self.mgr._panes[acc2.id]

        # Attach idle non-timer tab (p1) and fake browser
        ctx1, _ = self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            tag="IDLE",
            remaining_sec=None,
            logged_in=False,
        )

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(160, 512)):
            prep1 = await self.mgr.prepare_for_ocr()

        self.assertTrue(prep1["ok"])
        self.assertEqual(prep1["slept_tabs"], 1)
        self.assertTrue(prep1["browser_closed"])
        self.assertTrue(ctx1.closed)
        self.assertTrue(fake_browser.closed)
        self.assertFalse(p1.initialized)

        # Now attach an active lesson-timer tab (p2) and simulate low free RAM (< 200 MB free)
        self._attach_fake_session(
            p2,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/timer-1",
            tag="TMR",
            remaining_sec=180.0,
            logged_in=True,
        )
        with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(380, 512)):
            prep2 = await self.mgr.prepare_for_ocr()

        self.assertFalse(prep2["ok"])
        self.assertEqual(prep2["error"], "low_ram_for_ocr")
        self.assertIn("380/512 MB", prep2["message"])
        self.assertTrue(p2.initialized)

    def test_cccd_scan_endpoint_returns_503_on_low_ram_and_ui_has_error_handlers(self) -> None:
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test")
        self.assertIn("low_ram_for_ocr", html_out)
        self.assertIn("slept_tabs_for_ram", html_out)

        tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_test_lowram_"))
        try:
            mgr = _FakeCloudManager(tmp_dir)

            async def _reject_ocr() -> dict:
                return {
                    "ok": False,
                    "error": "low_ram_for_ocr",
                    "message": "RAM Cloud đang cao (390/512 MB). Hãy ngủ sâu bớt tab.",
                    "slept_tabs": 2,
                }

            mgr.prepare_for_ocr = _reject_ocr  # type: ignore[attr-defined]
            app = create_app(data_dir=tmp_dir, access_token="tok_lowram", manager=mgr)
            port = _free_port()
            cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
            srv = uvicorn.Server(cfg)
            th = threading.Thread(target=srv.run, daemon=True)
            th.start()
            base = f"http://127.0.0.1:{port}"
            for _ in range(40):
                try:
                    with urllib.request.urlopen(f"{base}/healthz", timeout=2) as r:
                        if r.status == 200:
                            break
                except Exception:
                    time.sleep(0.1)

            try:
                png_bytes = _make_cccd_png("Test Low Ram", "038095001234")
                req = urllib.request.Request(
                    f"{base}/api/cccd/scan",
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
                    headers={"X-Auth-Token": "tok_lowram", "Content-Type": "application/json"},
                    method="POST",
                )
                with self.assertRaises(urllib.error.HTTPError) as ctx:
                    urllib.request.urlopen(req, timeout=10)
                self.assertEqual(ctx.exception.code, 503)
                body = json.loads(ctx.exception.read().decode("utf-8"))
                ctx.exception.close()
                self.assertFalse(body["ok"])
                self.assertEqual(body["error"], "low_ram_for_ocr")
                self.assertEqual(body["slept_tabs_for_ram"], 2)
                self.assertIn("390/512 MB", body["message"])
            finally:
                srv.should_exit = True
                th.join(timeout=5.0)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    async def test_auto_login_slow_redirect_alert_error_max_tabs_and_self_heal(self) -> None:
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test")
        self.assertIn("⏳ Chờ ĐN", html_out)
        self.assertIn("login_error", html_out)

        acc1, acc2, acc3 = (
            self.mgr.store.accounts[0],
            self.mgr.store.accounts[1],
            self.mgr.store.accounts[2],
        )
        p1 = self.mgr._panes[acc1.id]
        p2 = self.mgr._panes[acc2.id]
        p3 = self.mgr._panes[acc3.id]

        # 1. Slow EcoTek redirect (> 1s) -> succeeds as logged_in with empty login_error
        ctx1, page1 = self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            tag="SLOW",
            remaining_sec=None,
            logged_in=False,
        )
        eval_calls = {"n": 0}

        async def _slow_eval(script: str, arg=None):
            eval_calls["n"] += 1
            if "setVal" in script:
                return {"status": "submitted"}
            if "errText" in script:
                if eval_calls["n"] >= 4:
                    page1.url = "https://hoclythuyetlaixe.eco-tek.com.vn/"
                    return {"hasCaptcha": False, "errText": "", "hasForm": False, "loggedIn": True}
                return {"hasCaptcha": False, "errText": "", "hasForm": True, "loggedIn": False}
            return None

        async def _noop_wait(*_a, **_kw):
            return None

        async def _noop_goto(url: str, **_kw):
            page1.url = url

        page1.evaluate = _slow_eval  # type: ignore[method-assign]
        page1.wait_for_selector = _noop_wait  # type: ignore[attr-defined]
        page1.goto = _noop_goto  # type: ignore[method-assign]

        st1 = await p1.start_auto_login("038095001234")
        self.assertEqual(st1, "logged_in")
        self.assertEqual(p1.login_status, "logged_in")
        self.assertEqual(p1.login_error, "")

        # 2. EcoTek .alert-danger error banner -> returns error immediately with exact reason
        _, page2 = self._attach_fake_session(
            p2,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            tag="ERR",
            remaining_sec=None,
            logged_in=False,
        )

        async def _err_eval(script: str, arg=None):
            if "setVal" in script:
                return {"status": "submitted"}
            if "errText" in script:
                return {
                    "hasCaptcha": False,
                    "errText": "Sai tên đăng nhập hoặc mật khẩu",
                    "hasForm": True,
                    "loggedIn": False,
                }
            return None

        page2.evaluate = _err_eval  # type: ignore[method-assign]
        page2.wait_for_selector = _noop_wait  # type: ignore[attr-defined]
        page2.goto = _noop_goto  # type: ignore[method-assign]

        st2 = await p2.start_auto_login("037181002755")
        self.assertEqual(st2, "error")
        self.assertEqual(p2.login_status, "error")
        self.assertIn("Sai tên đăng nhập hoặc mật khẩu", p2.login_error)

        # 3. Self-healing: when page2 later lands on logged-in page, _refresh_meta_and_timer_unlocked clears stale error
        page2.url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all"
        p2.current_url = page2.url
        p2.lesson_timer.update_from_probe({"found": True, "remaining_sec": 120.0, "total_sec": 180.0, "paused": False})

        async def _healed_eval(script: str, arg=None):
            if "o_user_menu" in script:
                return True
            if "courses" in script or "slides" in script:
                return {"logged_in": True, "courses": []}
            return None

        page2.evaluate = _healed_eval  # type: ignore[method-assign]
        await p2._refresh_meta_and_timer_unlocked()
        self.assertEqual(p2.login_status, "logged_in")
        self.assertEqual(p2.login_error, "")

        # 4. max_tabs_reached -> clear Vietnamese error message
        async def _reject_cap(*_a, **_kw):
            return (False, "max_tabs_reached")

        p3.ensure_initialized = _reject_cap  # type: ignore[method-assign]
        st3 = await p3.start_auto_login("051303003776")
        self.assertEqual(st3, "error")
        self.assertIn("Đạt giới hạn tab", p3.login_error)

    async def test_apply_cccd_batch_queues_and_runs_sequentially(self) -> None:
        active_concurrent = 0
        max_concurrent = 0
        order: list[str] = []

        for acc in self.mgr.store.accounts[:3]:
            pane = self.mgr._panes[acc.id]

            async def _fake_login(cccd: str, _acc_id=acc.id) -> str:
                nonlocal active_concurrent, max_concurrent
                active_concurrent += 1
                max_concurrent = max(max_concurrent, active_concurrent)
                order.append(_acc_id)
                await asyncio.sleep(0.05)
                active_concurrent -= 1
                pane_ref = self.mgr._panes[_acc_id]
                pane_ref.login_status = "logged_in"
                pane_ref.login_error = ""
                return "logged_in"

            pane.start_auto_login = _fake_login  # type: ignore[method-assign]

        res = await self.mgr.apply_cccd_batch(
            entries=[
                ("HV 1", "038095001234"),
                ("HV 2", "037181002755"),
                ("HV 3", "051303003776"),
            ],
            remove_empty_placeholders=False,
            move_to_front=True,
            auto_login=True,
        )
        self.assertTrue(res["ok"])
        self.assertEqual(len(res["queued_login_ids"]), 3)
        # Immediately after queuing, items are marked queued (until worker completes them)
        for aid in res["queued_login_ids"]:
            self.assertIn(self.mgr._panes[aid].login_status, ("queued", "logging_in", "logged_in"))

        if self.mgr._batch_login_task is not None:
            await asyncio.wait_for(self.mgr._batch_login_task, timeout=10.0)

        self.assertEqual(max_concurrent, 1)
        self.assertEqual(len(order), 3)
        for aid in res["queued_login_ids"]:
            self.assertEqual(self.mgr._panes[aid].login_status, "logged_in")

    async def test_auto_deep_sleep_after_batch_and_manual_login(self) -> None:
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test")
        self.assertIn("✓ Đã ĐN • Ngủ sâu", html_out)

        self.mgr.low_mem = True

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        # 1. Batch login: each logged-in pane transitions to deep sleep & saves cookie
        for idx, acc in enumerate(self.mgr.store.accounts[:3]):
            pane = self.mgr._panes[acc.id]

            async def _fake_batch_login(cccd: str, _p=pane, _tag=f"B{idx}") -> str:
                self._attach_fake_session(
                    _p,
                    url="https://hoclythuyetlaixe.eco-tek.com.vn/",
                    tag=_tag,
                    remaining_sec=None,
                    logged_in=True,
                )
                _p.login_status = "logged_in"
                _p.login_error = ""
                return "logged_in"

            pane.start_auto_login = _fake_batch_login  # type: ignore[method-assign]

        res = await self.mgr.apply_cccd_batch(
            entries=[
                ("HV A", "038095001234"),
                ("HV B", "037181002755"),
                ("HV C", "051303003776"),
            ],
            remove_empty_placeholders=False,
            move_to_front=True,
            auto_login=True,
        )
        if self.mgr._batch_login_task is not None:
            await asyncio.wait_for(self.mgr._batch_login_task, timeout=15.0)

        for aid in res["queued_login_ids"]:
            p = self.mgr._panes[aid]
            self.assertEqual(p.login_status, "logged_in")
            self.assertFalse(p.initialized)
            self.assertTrue(p.state_file.exists())
        self.assertTrue(fake_browser.closed)

        # 2. Manual login_account: logged-in pane without timer also deep-sleeps
        acc4 = self.mgr.store.accounts[3]
        p4 = self.mgr._panes[acc4.id]

        async def _fake_manual_ok(cccd: str) -> str:
            self._attach_fake_session(
                p4,
                url="https://hoclythuyetlaixe.eco-tek.com.vn/",
                tag="M4",
                remaining_sec=None,
                logged_in=True,
            )
            p4.login_status = "logged_in"
            p4.login_error = ""
            return "logged_in"

        p4.start_auto_login = _fake_manual_ok  # type: ignore[method-assign]
        ok4, st4 = await self.mgr.login_account(acc4.id, "051190010828")
        self.assertTrue(ok4)
        self.assertEqual(st4, "logged_in")
        self.assertFalse(p4.initialized)
        self.assertTrue(p4.state_file.exists())

        # 3. Captcha result does NOT deep-sleep so user can solve captcha
        async def _fake_captcha(cccd: str) -> str:
            self._attach_fake_session(
                p4,
                url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
                tag="CAP",
                remaining_sec=None,
                logged_in=False,
            )
            p4.login_status = "captcha"
            p4.login_error = "Trang yêu cầu xác minh CAPTCHA"
            return "captcha"

        p4.start_auto_login = _fake_captcha  # type: ignore[method-assign]
        ok_cap, st_cap = await self.mgr.login_account(acc4.id, "051190010828")
        self.assertFalse(ok_cap)
        self.assertEqual(st_cap, "captcha")
        self.assertTrue(p4.initialized)

    async def test_select_course_auto_deep_sleeps_tabs_and_cycles_saved_sessions(self) -> None:
        from cloud.cloud_ui import render_cloud_html
        from src.course_links import COURSES_URL

        html_out = render_cloud_html("tok_test")
        self.assertIn("courseTargetAccounts", html_out)
        self.assertIn("ngủ sâu", html_out)

        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        panes = [self.mgr._panes[acc.id] for acc in self.mgr.store.accounts[:4]]
        max_concurrent_open = 0
        nav_order: list[str] = []

        for idx, pane in enumerate(panes):
            if idx < 2:
                self._attach_fake_session(
                    pane,
                    url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
                    tag=f"OPEN{idx}",
                    remaining_sec=None,
                    logged_in=True,
                )
            else:
                pane.state_file.parent.mkdir(parents=True, exist_ok=True)
                pane.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"SAVED{idx}"}]}),
                    encoding="utf-8",
                )
                pane.login_status = "logged_in"

            async def _fake_ensure(
                initial_url: str | None = None,
                auto_sleep_idle: bool = True,
                _p=pane,
                _idx=idx,
            ) -> tuple[bool, str]:
                nonlocal max_concurrent_open
                ok_cap, cap_err = await self.mgr.ensure_tab_capacity(
                    exclude_id=_p.account_id,
                    auto_sleep_idle=auto_sleep_idle,
                )
                if not ok_cap:
                    _p.init_error = cap_err
                    return (False, cap_err)
                target_u = initial_url or _p.last_url or self.mgr.default_url
                self._attach_fake_session(
                    _p,
                    url=target_u,
                    tag=f"W{_idx}",
                    remaining_sec=None,
                    logged_in=True,
                )
                max_concurrent_open = max(max_concurrent_open, self.mgr.open_tab_count())
                return (True, "")

            async def _fake_nav(
                action: str,
                url: str = "",
                _p=pane,
                _idx=idx,
            ) -> bool:
                nonlocal max_concurrent_open
                if not _p.initialized:
                    ok_init, _ = await _p.ensure_initialized(initial_url=url or None)
                    if not ok_init:
                        return False
                nav_order.append(_p.account_id)
                _p.current_url = url
                _p.last_url = url
                if _p.page is not None:
                    _p.page._url = url
                max_concurrent_open = max(max_concurrent_open, self.mgr.open_tab_count())
                return True

            async def _fake_refresh(_p=pane, _idx=idx) -> dict:
                if not _p.initialized:
                    ok_init, err = await _p.ensure_initialized()
                    if not ok_init:
                        return {"ok": False, "error": err}
                _p.course_list.update_from_payload(
                    {
                        "status": "ready",
                        "logged_in": True,
                        "courses": [
                            {
                                "title": "Pháp luật GTĐB",
                                "url": course_url,
                                "progress_pct": 10,
                                "completed": False,
                            }
                        ],
                    }
                )
                return {"ok": True, "count": 1, "logged_in": True}

            pane.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
            pane.navigate = _fake_nav  # type: ignore[method-assign]
            pane.refresh_courses = _fake_refresh  # type: ignore[method-assign]

        # 1. Batch "Mở môn tất cả" keeps up to max_open_tabs alive (active ready, secondary background-sleeping)
        self.mgr.store.set_active_account(panes[0].account_id, save=False)
        res_all = await self.mgr.select_course("all", course_url, "Pháp luật GTĐB", apply_all=True)
        self.assertTrue(res_all["ok"])
        self.assertEqual(res_all["applied_count"], 2)
        self.assertEqual(res_all["open_count"], 2)
        self.assertEqual(res_all["total_count"], 4)
        self.assertEqual(res_all["running_count"], 2)
        self.assertEqual(res_all["background_slept_count"], 1)
        self.assertEqual(res_all["deep_slept_count"], 0)
        self.assertEqual(res_all["waiting_slot_count"], 2)
        self.assertEqual(res_all["max_open_tabs"], 2)
        self.assertLessEqual(max_concurrent_open, self.mgr.max_open_tabs)
        self.assertEqual(nav_order[:2], [panes[0].account_id, panes[1].account_id])
        self.assertFalse(fake_browser.closed)

        self.assertTrue(panes[0].initialized)
        self.assertFalse(panes[0].background_sleep)
        self.assertTrue(panes[1].initialized)
        self.assertTrue(panes[1].background_sleep)
        for p in panes[:2]:
            self.assertEqual(p.last_url, course_url)
            self.assertEqual(p.course_list.current_course_url, course_url)
            self.assertEqual(p.course_list.current_course_title, "Pháp luật GTĐB")
        for p in panes[2:]:
            self.assertFalse(p.initialized)
            self.assertTrue(p.state_file.exists())

        state_after_all = self.mgr.build_state()
        for acc_state in state_after_all["accounts"][:2]:
            self.assertEqual(acc_state["current_course_url"], course_url)
            self.assertEqual(acc_state["current_course_title"], "Pháp luật GTĐB")

        # 2. Single-tab select_course keeps tab open (never deep-sleeps)
        res_single = await self.mgr.select_course(
            panes[0].account_id, course_url, "Pháp luật GTĐB", apply_all=False
        )
        self.assertTrue(res_single["ok"])
        self.assertFalse(res_single["deep_slept"])
        self.assertTrue(panes[0].initialized)
        self.assertFalse(panes[0].background_sleep)
        self.assertEqual(panes[0].last_url, course_url)
        self.assertEqual(panes[0].course_list.current_course_url, course_url)

        # 3. Single-tab opening COURSES_URL index keeps tab open (not deep-slept)
        res_idx = await self.mgr.select_course(
            panes[0].account_id, COURSES_URL, "Danh sách môn học", apply_all=False
        )
        self.assertTrue(res_idx["ok"])
        self.assertFalse(res_idx["deep_slept"])
        self.assertTrue(panes[0].initialized)

        # Put panes[0] and panes[1] back to deep sleep and verify refresh_courses("all") wakes 1 saved tab & deep-sleeps it
        await panes[0].sleep_tab(mode="deep")
        await panes[1].sleep_tab(mode="deep")
        self.assertEqual(self.mgr.open_tab_count(), 0)
        res_ref = await self.mgr.refresh_courses("all")
        self.assertTrue(res_ref["ok"])
        self.assertEqual(res_ref["refreshed"], 1)
        self.assertTrue(res_ref["deep_slept"])
        self.assertEqual(self.mgr.open_tab_count(), 0)
        state_after_ref = self.mgr.build_state()
        self.assertTrue(any(len(a.get("courses") or []) > 0 for a in state_after_ref["accounts"]))

    async def test_select_course_defaults_to_first_lesson_and_sub_lessons(self) -> None:
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test")
        self.assertIn("lesson-sublist", html_out)
        self.assertIn("course-expand-btn", html_out)
        self.assertIn("Mặc định", html_out)

        course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        lesson1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
        lesson2_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-102"

        acc1 = self.mgr.store.accounts[0]
        p1 = self.mgr._panes[acc1.id]
        self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
            tag="L1",
            remaining_sec=None,
            logged_in=True,
        )

        nav_urls: list[str] = []

        async def _fake_nav(action: str, url: str = "") -> bool:
            nav_urls.append(url)
            p1.current_url = url
            p1.last_url = url
            if p1.page is not None:
                p1.page._url = url
            return True

        p1.navigate = _fake_nav  # type: ignore[method-assign]

        # Case 1: Cached lessons -> selecting course enters lesson 1 directly in 1 navigation
        p1.course_list.update_from_payload(
            {
                "status": "ready",
                "logged_in": True,
                "courses": [
                    {
                        "title": "Pháp luật GTĐB",
                        "url": course_url,
                        "lessons": [
                            {"title": "Bài 1: Khái niệm", "url": lesson1_url, "completed": False},
                            {"title": "Bài 2: Quy tắc", "url": lesson2_url, "completed": False},
                        ],
                    }
                ],
            }
        )
        res1 = await self.mgr.select_course(acc1.id, course_url, "Pháp luật GTĐB", apply_all=False)
        self.assertTrue(res1["ok"])
        self.assertEqual(nav_urls[-1], lesson1_url)
        self.assertEqual(p1.course_list.current_course_url, course_url)
        self.assertEqual(p1.course_list.current_lesson_url, lesson1_url)

        # Case 2: Selecting a specific sub-lesson enters that exact sub-lesson
        res2 = await self.mgr.select_course(acc1.id, lesson2_url, "Bài 2: Quy tắc", apply_all=False)
        self.assertTrue(res2["ok"])
        self.assertEqual(nav_urls[-1], lesson2_url)
        self.assertEqual(p1.course_list.current_lesson_url, lesson2_url)

        # Case 3: enter_first_lesson=False opens course overview page
        res3 = await self.mgr.select_course(
            acc1.id, course_url, "Pháp luật GTĐB", apply_all=False, enter_first_lesson=False
        )
        self.assertTrue(res3["ok"])
        self.assertEqual(nav_urls[-1], course_url)

        # Case 4: Course without cached lessons probes page and auto-navigates to first lesson
        self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
            tag="L1B",
            remaining_sec=None,
            logged_in=True,
        )
        p1.navigate = _fake_nav  # type: ignore[method-assign]
        p1.course_list.update_from_payload(
            {
                "status": "ready",
                "logged_in": True,
                "courses": [{"title": "Đạo đức", "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/dao-duc-2"}],
            }
        )
        dao_duc_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/dao-duc-2"
        dao_duc_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/dao-duc-bai-1-201"

        async def _fake_eval(script: str, *args):
            if "extractLessonsFromDoc" in str(script):
                return {
                    "ok": True,
                    "course_url": dao_duc_url,
                    "first_lesson_url": dao_duc_ls1,
                    "first_lesson_title": "Bài 1 Đạo đức",
                    "lessons": [{"title": "Bài 1 Đạo đức", "url": dao_duc_ls1, "completed": False}],
                }
            return {}

        p1.page.evaluate = _fake_eval  # type: ignore[method-assign]
        res4 = await self.mgr.select_course(acc1.id, dao_duc_url, "Đạo đức", apply_all=False)
        self.assertTrue(res4["ok"])
        self.assertEqual(nav_urls[-2:], [dao_duc_url, dao_duc_ls1])
        self.assertEqual(p1.course_list.current_lesson_url, dao_duc_ls1)
        self.assertEqual(p1.course_list.current_course_url, dao_duc_url)

    async def test_switch_lesson_all_auto_deep_sleeps_tabs_and_cycles_saved_sessions(self) -> None:
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test")
        self.assertIn("giữ chạy giờ", html_out)
        self.assertNotIn("chuyển xong tự ngủ sâu", html_out)

        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        lesson_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
        panes = [self.mgr._panes[acc.id] for acc in self.mgr.store.accounts[:4]]
        max_concurrent_open = 0
        switch_order: list[str] = []

        for idx, pane in enumerate(panes):
            if idx < 2:
                self._attach_fake_session(
                    pane,
                    url=lesson_url,
                    tag=f"OPEN{idx}",
                    remaining_sec=0.0,
                    logged_in=True,
                )
            else:
                pane.state_file.parent.mkdir(parents=True, exist_ok=True)
                pane.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"SAVED{idx}"}]}),
                    encoding="utf-8",
                )
                pane.login_status = "logged_in"
                pane.last_url = lesson_url

            async def _fake_ensure(
                initial_url: str | None = None,
                auto_sleep_idle: bool = True,
                _p=pane,
                _idx=idx,
            ) -> tuple[bool, str]:
                nonlocal max_concurrent_open
                ok_cap, cap_err = await self.mgr.ensure_tab_capacity(
                    exclude_id=_p.account_id,
                    auto_sleep_idle=auto_sleep_idle,
                )
                if not ok_cap:
                    _p.init_error = cap_err
                    return (False, cap_err)
                target_u = initial_url or _p.last_url or lesson_url
                self._attach_fake_session(
                    _p,
                    url=target_u,
                    tag=f"W{_idx}",
                    remaining_sec=0.0,
                    logged_in=True,
                )
                max_concurrent_open = max(max_concurrent_open, self.mgr.open_tab_count())
                return (True, "")

            async def _fake_switch(direction: str, _p=pane) -> dict:
                nonlocal max_concurrent_open
                switch_order.append(_p.account_id)
                max_concurrent_open = max(max_concurrent_open, self.mgr.open_tab_count())
                return {"ok": True, "clicked": True, "reason": "ok", "label": "Bài tiếp", "direction": direction}

            pane.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
            pane.switch_lesson = _fake_switch  # type: ignore[method-assign]

        # 1. Batch "Chuyển bài tất cả": switches up to max_open_tabs and keeps them running (active ready, secondary background)
        self.mgr.store.set_active_account(panes[0].account_id, save=False)
        res = await self.mgr.switch_lesson("all", "next", apply_all=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["clicked"])
        self.assertEqual(res["switched_count"], 2)
        self.assertEqual(res["open_count"], 2)
        self.assertEqual(res["total_count"], 4)
        self.assertEqual(res["background_slept_count"], 1)
        self.assertEqual(res["deep_slept_count"], 0)
        self.assertEqual(res["waiting_slot_count"], 2)
        self.assertEqual(res["max_open_tabs"], 2)
        self.assertLessEqual(max_concurrent_open, self.mgr.max_open_tabs)
        self.assertEqual(switch_order[:2], [panes[0].account_id, panes[1].account_id])
        self.assertFalse(fake_browser.closed)
        self.assertEqual(self.mgr.open_tab_count(), 2)
        self.assertTrue(panes[0].initialized)
        self.assertFalse(panes[0].background_sleep)
        self.assertTrue(panes[1].initialized)
        self.assertTrue(panes[1].background_sleep)
        for p in panes[2:]:
            self.assertFalse(p.initialized)
            self.assertTrue(p.state_file.exists())

        # 2. Put all panes to deep sleep, then waking a saved tab that fails to switch (disabled) deep-sleeps it back without leak
        await panes[0].sleep_tab(mode="deep")
        await panes[1].sleep_tab(mode="deep")
        fake_browser.closed = False
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        async def _fake_disabled(direction: str) -> dict:
            return {"ok": False, "clicked": False, "reason": "disabled", "label": "Bài tiếp", "direction": direction}

        for p in panes:
            p.switch_lesson = _fake_disabled  # type: ignore[method-assign]

        res_dis = await self.mgr.switch_lesson("all", "next", apply_all=True)
        self.assertFalse(res_dis["ok"])
        self.assertFalse(res_dis["clicked"])
        self.assertEqual(res_dis["reason"], "disabled")
        self.assertEqual(res_dis["deep_slept_count"], 0)
        self.assertEqual(self.mgr.open_tab_count(), 0)
        self.assertTrue(fake_browser.closed)

    async def test_active_lesson_slide_url_protected_from_auto_deep_sleep(self) -> None:
        tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_slide_guard_"))
        try:
            with (
                mock.patch.dict("os.environ", {"ECOTEK_LOW_MEM": "1"}, clear=False),
                mock.patch("cloud.session_manager.detect_memory_limits", return_value=(470, 512)),
            ):
                os.environ.pop("ECOTEK_MAX_OPEN_TABS", None)
                mgr = CloudSessionManager(tmp_dir)
                acc1, acc2 = mgr.store.accounts[0], mgr.store.accounts[1]
                mgr.store.set_active_account(acc2.id, save=False)
                p1 = mgr._panes[acc1.id]
                # Even before lesson_timer.has_lesson is probed, a tab on /slides/slide/... is protected
                self._attach_fake_session(
                    p1,
                    url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101",
                    tag="SL1",
                    remaining_sec=None,
                    logged_in=True,
                )
                self.assertFalse(p1.lesson_timer.has_lesson)
                self.assertTrue(p1.is_active_learning_session())

                reclaimed = await mgr.reclaim_ram_if_critical()
                self.assertEqual(reclaimed, 0)
                self.assertTrue(p1.initialized)

                prep = await mgr.prepare_for_ocr()
                self.assertFalse(prep["ok"])
                self.assertEqual(prep["slept_tabs"], 0)
                self.assertTrue(p1.initialized)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    async def test_auto_rotation_full_cycle_select_course(self) -> None:
        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2
        self.mgr.auto_rotate_enabled = True
        self.mgr.auto_rotate_next_lesson = False
        self.mgr.auto_rotate_next_course = False
        self.mgr.auto_rotate_finish_grace_sec = 8.0

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        lesson1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
        panes = [self.mgr._panes[acc.id] for acc in self.mgr.store.accounts[:4]]
        self.mgr.store.set_active_account(panes[0].account_id, save=False)

        for idx, pane in enumerate(panes):
            pane.state_file.parent.mkdir(parents=True, exist_ok=True)
            pane.state_file.write_text(
                json.dumps({"cookies": [{"name": "session_id", "value": f"ROT{idx}"}]}),
                encoding="utf-8",
            )
            pane.login_status = "logged_in"
            pane.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [
                        {
                            "title": "Pháp luật GTĐB",
                            "url": course_url,
                            "lessons": [
                                {"title": "Bài 1", "url": lesson1_url, "completed": False}
                            ],
                        }
                    ],
                }
            )

            async def _fake_nav(action: str, url: str = "", _p=pane, _idx=idx) -> bool:
                if not _p.initialized:
                    self._attach_fake_session(
                        _p,
                        url=url or lesson1_url,
                        tag=f"R{_idx}",
                        remaining_sec=120.0,
                        logged_in=True,
                    )
                _p.current_url = url or lesson1_url
                _p.last_url = _p.current_url
                if _p.page is not None:
                    _p.page._url = _p.current_url
                _p.lesson_timer.update_from_probe(
                    {
                        "found": True,
                        "source": "ect_countdown",
                        "remaining_sec": 300,
                        "total_sec": 300,
                        "paused": False,
                        "finished": False,
                        "slide_key": "/slides/slide/bai-1-101",
                    },
                    now_mono=time.monotonic(),
                )
                return True

            pane.navigate = _fake_nav  # type: ignore[method-assign]

        # 1. Start batch select_course -> opens HV1 & HV2, queues HV3 & HV4
        res = await self.mgr.select_course("all", course_url, "Pháp luật GTĐB", apply_all=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["auto_rotate_active"])
        self.assertEqual(res["running_count"], 2)
        self.assertEqual(res["waiting_slot_count"], 2)
        self.assertTrue(panes[0].initialized)
        self.assertFalse(panes[0].background_sleep)
        self.assertTrue(panes[1].initialized)
        self.assertTrue(panes[1].background_sleep)
        self.assertFalse(panes[2].initialized)
        self.assertFalse(panes[3].initialized)

        st0 = self.mgr.build_state()
        self.assertTrue(st0["auto_rotate"]["active"])
        self.assertEqual(st0["auto_rotate"]["queued_count"], 2)
        by_id0 = {a["id"]: a for a in st0["accounts"]}
        self.assertEqual(by_id0[panes[2].account_id]["rotation_state"], "queued")
        self.assertEqual(by_id0[panes[2].account_id]["queue_pos"], 1)
        self.assertEqual(by_id0[panes[3].account_id]["rotation_state"], "queued")
        self.assertEqual(by_id0[panes[3].account_id]["queue_pos"], 2)

        # 2. HV1 finishes at t=200 -> grace period (<8s) prevents premature rotation
        panes[0].lesson_timer.update_from_probe(
            {
                "found": True,
                "source": "ect_countdown",
                "remaining_sec": 0,
                "total_sec": 120,
                "paused": False,
                "finished": True,
                "slide_key": "/slides/slide/bai-1-101",
            },
            now_mono=200.0,
        )
        step_grace = await self.mgr.run_auto_rotation_step(now_mono=205.0)
        self.assertEqual(step_grace["rotated_out"], 0)
        self.assertEqual(step_grace["rotated_in"], 0)
        self.assertTrue(panes[0].initialized)

        # 3. Past grace period (t=209) -> HV1 deep-sleeps, HV3 opens & takes active slot
        step1 = await self.mgr.run_auto_rotation_step(now_mono=209.0)
        self.assertEqual(step1["rotated_out"], 1)
        self.assertEqual(step1["rotated_in"], 1)
        self.assertTrue(step1["active"])
        self.assertFalse(panes[0].initialized)
        self.assertTrue(panes[2].initialized)
        self.assertFalse(panes[2].background_sleep)
        self.assertEqual(self.mgr.store.active_account_id, panes[2].account_id)

        # 4. HV2 finishes -> HV2 deep-sleeps, HV4 opens in background sleep
        panes[1].lesson_timer.update_from_probe(
            {
                "found": True,
                "source": "ect_countdown",
                "remaining_sec": 0,
                "total_sec": 120,
                "paused": False,
                "finished": True,
                "slide_key": "/slides/slide/bai-1-101",
            },
            now_mono=220.0,
        )
        step2 = await self.mgr.run_auto_rotation_step(now_mono=229.0)
        self.assertEqual(step2["rotated_out"], 1)
        self.assertEqual(step2["rotated_in"], 1)
        self.assertFalse(panes[1].initialized)
        self.assertTrue(panes[3].initialized)
        self.assertTrue(panes[3].background_sleep)

        # 5. HV3 and HV4 finish -> both deep-sleep, rotation completes, idle browser closes
        for p in (panes[2], panes[3]):
            p.lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "remaining_sec": 0,
                    "total_sec": 120,
                    "paused": False,
                    "finished": True,
                    "slide_key": "/slides/slide/bai-1-101",
                },
                now_mono=300.0,
            )
        step3 = await self.mgr.run_auto_rotation_step(now_mono=309.0)
        self.assertEqual(step3["rotated_out"], 2)
        self.assertEqual(step3["rotated_in"], 0)
        self.assertFalse(step3["active"])
        self.assertEqual(self.mgr.open_tab_count(), 0)
        self.assertTrue(fake_browser.closed)

        st_end = self.mgr.build_state()
        self.assertFalse(st_end["auto_rotate"]["active"])
        self.assertEqual(st_end["auto_rotate"]["completed_count"], 4)
        self.assertEqual(st_end["auto_rotate"]["queued_count"], 0)

    async def test_auto_rotation_switch_lesson_and_disabled_fallback(self) -> None:
        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2
        self.mgr.auto_rotate_enabled = True
        self.mgr.auto_rotate_finish_grace_sec = 0.0

        lesson_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
        panes = [self.mgr._panes[acc.id] for acc in self.mgr.store.accounts[:3]]
        self.mgr.store.set_active_account(panes[0].account_id, save=False)

        for idx, pane in enumerate(panes):
            if idx < 2:
                self._attach_fake_session(
                    pane,
                    url=lesson_url,
                    tag=f"SW{idx}",
                    remaining_sec=0.0,
                    logged_in=True,
                )
            else:
                pane.state_file.parent.mkdir(parents=True, exist_ok=True)
                pane.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"SW{idx}"}]}),
                    encoding="utf-8",
                )
                pane.login_status = "logged_in"
                pane.last_url = lesson_url

            async def _fake_ensure(
                initial_url: str | None = None,
                auto_sleep_idle: bool = True,
                _p=pane,
                _idx=idx,
            ) -> tuple[bool, str]:
                self._attach_fake_session(
                    _p,
                    url=initial_url or lesson_url,
                    tag=f"SWW{_idx}",
                    remaining_sec=60.0,
                    logged_in=True,
                )
                return (True, "")

            async def _fake_switch(direction: str, _p=pane, _idx=idx) -> dict:
                if _idx == 2:
                    return {"ok": False, "clicked": False, "reason": "disabled", "label": "Bài tiếp", "direction": direction}
                return {"ok": True, "clicked": True, "reason": "ok", "label": "Bài tiếp", "direction": direction}

            pane.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
            pane.switch_lesson = _fake_switch  # type: ignore[method-assign]

        res = await self.mgr.switch_lesson("all", "next", apply_all=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["auto_rotate_active"])
        self.assertEqual(res["waiting_slot_count"], 1)

        # Mark HV1 finished (and HV2 still running new lesson) -> HV3 wakes, gets 'disabled' on next, stays open
        now_t = time.monotonic()
        panes[1].lesson_timer.update_from_probe(
            {
                "found": True,
                "source": "ect_countdown",
                "remaining_sec": 60,
                "total_sec": 60,
                "paused": False,
                "finished": False,
                "slide_key": "/slides/slide/bai-2-102",
            },
            now_mono=now_t,
        )
        panes[0].lesson_timer.finished_at_mono = now_t
        step = await self.mgr.run_auto_rotation_step(now_mono=now_t + 1.0)
        self.assertEqual(step["rotated_out"], 1)
        self.assertEqual(step["rotated_in"], 1)
        self.assertFalse(panes[0].initialized)
        self.assertTrue(panes[1].initialized)
        self.assertTrue(panes[2].initialized)

    async def test_auto_rotation_advances_to_next_lesson_round_until_course_end(self) -> None:
        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2
        self.mgr.auto_rotate_enabled = True
        self.mgr.auto_rotate_next_lesson = True
        self.mgr.auto_rotate_next_course = False
        self.mgr.auto_rotate_finish_grace_sec = 0.0

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        lesson1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
        lesson2_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-102"
        panes = [self.mgr._panes[acc.id] for acc in self.mgr.store.accounts[:4]]
        self.mgr.store.set_active_account(panes[0].account_id, save=False)

        lesson_idx_by_id = {p.account_id: 0 for p in panes}

        for idx, pane in enumerate(panes):
            pane.state_file.parent.mkdir(parents=True, exist_ok=True)
            pane.state_file.write_text(
                json.dumps({"cookies": [{"name": "session_id", "value": f"MR{idx}"}]}),
                encoding="utf-8",
            )
            pane.login_status = "logged_in"
            pane.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [
                        {
                            "title": "Pháp luật GTĐB",
                            "url": course_url,
                            "lessons": [
                                {"title": "Bài 1", "url": lesson1_url, "completed": False},
                                {"title": "Bài 2", "url": lesson2_url, "completed": False},
                            ],
                        }
                    ],
                }
            )

            async def _fake_nav(action: str, url: str = "", _p=pane, _idx=idx) -> bool:
                lesson_idx_by_id[_p.account_id] = 1
                self._attach_fake_session(
                    _p,
                    url=url or lesson1_url,
                    tag=f"MR{_idx}",
                    remaining_sec=300.0,
                    logged_in=True,
                )
                _p.current_url = url or lesson1_url
                _p.last_url = _p.current_url
                return True

            async def _fake_ensure(
                initial_url: str | None = None,
                auto_sleep_idle: bool = True,
                _p=pane,
                _idx=idx,
            ) -> tuple[bool, str]:
                cur_ls = lesson1_url if lesson_idx_by_id[_p.account_id] <= 1 else lesson2_url
                self._attach_fake_session(
                    _p,
                    url=initial_url or cur_ls,
                    tag=f"MRW{_idx}",
                    remaining_sec=0.0,
                    logged_in=True,
                )
                return (True, "")

            async def _fake_switch(direction: str, _p=pane) -> dict:
                if lesson_idx_by_id[_p.account_id] < 2:
                    lesson_idx_by_id[_p.account_id] = 2
                    _p.current_url = lesson2_url
                    _p.last_url = lesson2_url
                    return {"ok": True, "clicked": True, "reason": "ok", "label": "Bài tiếp", "direction": direction}
                return {"ok": False, "clicked": False, "reason": "not_found", "label": "", "direction": direction}

            async def _fake_wait(prev_url: str, _p=pane) -> None:
                _p.lesson_timer.update_from_probe(
                    {
                        "found": True,
                        "source": "ect_countdown",
                        "remaining_sec": 300,
                        "total_sec": 300,
                        "paused": False,
                        "finished": False,
                        "slide_key": "/slides/slide/bai-2-102",
                    },
                    now_mono=500.0,
                )

            pane.navigate = _fake_nav  # type: ignore[method-assign]
            pane.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
            pane.switch_lesson = _fake_switch  # type: ignore[method-assign]
            pane._wait_after_lesson_switch = _fake_wait  # type: ignore[method-assign]

        # Round 1: select_course -> HV1 & HV2 on Lesson 1, HV3 & HV4 queued
        res = await self.mgr.select_course("all", course_url, "Pháp luật GTĐB", apply_all=True)
        self.assertTrue(res["ok"])
        self.assertTrue(res["auto_rotate_active"])
        self.assertEqual(self.mgr.get_rotation_state()["round"], 1)

        # Finish HV1 & HV2 -> opens HV3 & HV4 on Lesson 1
        now1 = time.monotonic() + 100.0
        for p in (panes[0], panes[1]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/bai-1-101"},
                now_mono=now1,
            )
        st_r1a = await self.mgr.run_auto_rotation_step(now_mono=now1 + 1.0)
        self.assertEqual(st_r1a["rotated_out"], 2)
        self.assertEqual(st_r1a["rotated_in"], 2)
        self.assertFalse(st_r1a["advanced_round"])
        self.assertTrue(panes[2].initialized)
        self.assertTrue(panes[3].initialized)

        # Finish HV3 & HV4 on Lesson 1 -> automatically advances to Round 2 (Lesson 2) & opens HV1, HV2!
        now2 = now1 + 100.0
        for p in (panes[2], panes[3]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/bai-1-101"},
                now_mono=now2,
            )
        st_r2 = await self.mgr.run_auto_rotation_step(now_mono=now2 + 1.0)
        self.assertTrue(st_r2["advanced_round"])
        self.assertEqual(st_r2["round"], 2)
        self.assertTrue(st_r2["active"])
        self.assertEqual(st_r2["rotated_out"], 2)
        self.assertEqual(st_r2["rotated_in"], 2)
        self.assertEqual(lesson_idx_by_id[panes[0].account_id], 2)
        self.assertEqual(lesson_idx_by_id[panes[1].account_id], 2)
        self.assertTrue(panes[0].initialized)
        self.assertTrue(panes[1].initialized)

        # Finish HV1 & HV2 on Lesson 2 -> opens HV3 & HV4 on Lesson 2
        now3 = now2 + 100.0
        for p in (panes[0], panes[1]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/bai-2-102"},
                now_mono=now3,
            )
        st_r2b = await self.mgr.run_auto_rotation_step(now_mono=now3 + 1.0)
        self.assertEqual(st_r2b["rotated_out"], 2)
        self.assertEqual(st_r2b["rotated_in"], 2)
        self.assertEqual(lesson_idx_by_id[panes[2].account_id], 2)
        self.assertEqual(lesson_idx_by_id[panes[3].account_id], 2)

        # Finish HV3 & HV4 on Lesson 2 -> Round 3 probes next, finds no more lessons ('not_found'), stops cleanly
        now4 = now3 + 100.0
        for p in (panes[2], panes[3]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/bai-2-102"},
                now_mono=now4,
            )
        st_end = await self.mgr.run_auto_rotation_step(now_mono=now4 + 1.0)
        self.assertFalse(st_end["active"])
        self.assertEqual(self.mgr.open_tab_count(), 0)
        self.assertTrue(fake_browser.closed)
        rot_end = self.mgr.get_rotation_state()
        self.assertTrue(rot_end["finished_all"])

    async def test_auto_rotation_advances_to_next_course_after_finishing_course(self) -> None:
        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2
        self.mgr.auto_rotate_enabled = True
        self.mgr.auto_rotate_next_lesson = True
        self.mgr.auto_rotate_next_course = True
        self.mgr.auto_rotate_finish_grace_sec = 0.0

        class _FakeBrowser:
            def __init__(self) -> None:
                self.closed = False

            def is_connected(self) -> bool:
                return not self.closed

            async def close(self) -> None:
                self.closed = True

        fake_browser = _FakeBrowser()
        self.mgr._browser = fake_browser  # type: ignore[assignment]

        c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        c1_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c1-bai-1-101"
        c2_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/dao-duc-2"
        c2_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c2-bai-1-201"
        panes = [self.mgr._panes[acc.id] for acc in self.mgr.store.accounts[:4]]
        self.mgr.store.set_active_account(panes[0].account_id, save=False)

        for idx, pane in enumerate(panes):
            pane.state_file.parent.mkdir(parents=True, exist_ok=True)
            pane.state_file.write_text(
                json.dumps({"cookies": [{"name": "session_id", "value": f"MC{idx}"}]}),
                encoding="utf-8",
            )
            pane.login_status = "logged_in"
            pane.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [
                        {
                            "title": "Pháp luật GTĐB",
                            "url": c1_url,
                            "completed": False,
                            "lessons": [{"title": "Bài 1 Môn 1", "url": c1_ls1, "completed": False}],
                        },
                        {
                            "title": "Đạo đức người lái xe",
                            "url": c2_url,
                            "completed": False,
                            "lessons": [{"title": "Bài 1 Môn 2", "url": c2_ls1, "completed": False}],
                        },
                    ],
                }
            )

            async def _fake_nav(action: str, url: str = "", _p=pane, _idx=idx) -> bool:
                self._attach_fake_session(
                    _p,
                    url=url or c1_ls1,
                    tag=f"MC{_idx}",
                    remaining_sec=300.0,
                    logged_in=True,
                )
                _p.current_url = url or c1_ls1
                _p.last_url = _p.current_url
                _p.lesson_timer.update_from_probe(
                    {
                        "found": True,
                        "source": "ect_countdown",
                        "remaining_sec": 300,
                        "total_sec": 300,
                        "paused": False,
                        "finished": False,
                        "slide_key": "/slides/slide/" + (_p.current_url.split("/")[-1]),
                    },
                    now_mono=time.monotonic(),
                )
                return True

            async def _fake_ensure(
                initial_url: str | None = None,
                auto_sleep_idle: bool = True,
                _p=pane,
                _idx=idx,
            ) -> tuple[bool, str]:
                self._attach_fake_session(
                    _p,
                    url=initial_url or _p.last_url or c1_ls1,
                    tag=f"MCW{_idx}",
                    remaining_sec=0.0,
                    logged_in=True,
                )
                return (True, "")

            async def _fake_switch(direction: str) -> dict:
                return {"ok": False, "clicked": False, "reason": "not_found", "label": "", "direction": direction}

            pane.navigate = _fake_nav  # type: ignore[method-assign]
            pane.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
            pane.switch_lesson = _fake_switch  # type: ignore[method-assign]

        # Course 1: select_course -> HV1 & HV2 on Course 1
        res = await self.mgr.select_course("all", c1_url, "Pháp luật GTĐB", apply_all=True)
        self.assertTrue(res["ok"])
        self.assertEqual(self.mgr.get_rotation_state()["course_index"], 1)

        # Finish HV1 & HV2 on Course 1 -> opens HV3 & HV4 on Course 1
        now1 = time.monotonic() + 100.0
        for p in (panes[0], panes[1]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/c1-bai-1-101"},
                now_mono=now1,
            )
        st1 = await self.mgr.run_auto_rotation_step(now_mono=now1 + 1.0)
        self.assertEqual(st1["rotated_out"], 2)
        self.assertEqual(st1["rotated_in"], 2)
        self.assertFalse(st1["advanced_course"])

        # Finish HV3 & HV4 on Course 1 -> no next lesson, automatically advances to Course 2 & opens HV1 & HV2 on Course 2!
        now2 = now1 + 100.0
        for p in (panes[2], panes[3]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/c1-bai-1-101"},
                now_mono=now2,
            )
        st2 = await self.mgr.run_auto_rotation_step(now_mono=now2 + 1.0)
        self.assertTrue(st2["advanced_course"])
        self.assertEqual(st2["course_index"], 2)
        self.assertEqual(st2["round"], 1)
        self.assertTrue(st2["active"])
        self.assertTrue(panes[0].initialized)
        self.assertTrue(panes[1].initialized)
        self.assertEqual(panes[0].current_url, c2_ls1)
        self.assertEqual(panes[1].current_url, c2_ls1)
        self.assertEqual(self.mgr.get_rotation_state()["current_course_title"], "Đạo đức người lái xe")

        # Finish HV1 & HV2 on Course 2 -> opens HV3 & HV4 on Course 2
        now3 = now2 + 100.0
        for p in (panes[0], panes[1]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/c2-bai-1-201"},
                now_mono=now3,
            )
        st3 = await self.mgr.run_auto_rotation_step(now_mono=now3 + 1.0)
        self.assertEqual(st3["rotated_out"], 2)
        self.assertEqual(st3["rotated_in"], 2)
        self.assertEqual(panes[2].current_url, c2_ls1)
        self.assertEqual(panes[3].current_url, c2_ls1)

        # Finish HV3 & HV4 on Course 2 -> no more lessons and no more unvisited courses -> stops cleanly
        now4 = now3 + 100.0
        for p in (panes[2], panes[3]):
            p.lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/c2-bai-1-201"},
                now_mono=now4,
            )
        st_end = await self.mgr.run_auto_rotation_step(now_mono=now4 + 1.0)
        self.assertFalse(st_end["active"])
        self.assertFalse(st_end["advanced_course"])
        self.assertEqual(self.mgr.open_tab_count(), 0)
        self.assertTrue(fake_browser.closed)
        self.assertTrue(self.mgr.get_rotation_state()["finished_all"])

    async def test_low_mem_route_filter_blocks_youtube_media_keeps_ecotek_and_requeues_on_low_ram(
        self,
    ) -> None:
        from cloud.session_manager import should_abort_low_mem_request

        # Blocked heavy third-party embeds & media/fonts
        self.assertTrue(should_abort_low_mem_request("https://www.youtube.com/embed/abc123", "document"))
        self.assertTrue(should_abort_low_mem_request("https://rr1---sn-abc.googlevideo.com/videoplayback", "xhr"))
        self.assertTrue(should_abort_low_mem_request("https://i.ytimg.com/vi/abc123/hqdefault.jpg", "image"))
        self.assertTrue(should_abort_low_mem_request("https://hoclythuyetlaixe.eco-tek.com.vn/web/content/video.mp4", "media"))
        self.assertTrue(should_abort_low_mem_request("https://fonts.gstatic.com/s/roboto/v30/font.woff2", "font"))

        # Allowed EcoTek documents, scripts, XHRs, images & CAPTCHA
        self.assertFalse(should_abort_low_mem_request("https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101", "document"))
        self.assertFalse(should_abort_low_mem_request("https://hoclythuyetlaixe.eco-tek.com.vn/slide/countdown-start/", "xhr"))
        self.assertFalse(should_abort_low_mem_request("https://hoclythuyetlaixe.eco-tek.com.vn/web/assets/123/app.js", "script"))
        self.assertFalse(should_abort_low_mem_request("https://www.google.com/recaptcha/api.js", "script"))

        # Requeue on low_ram during rotation so waiting accounts don't get skipped
        self.mgr.low_mem = True
        self.mgr.max_open_tabs = 2
        self.mgr.auto_rotate_enabled = True
        p1, p2 = self.mgr._panes[self.mgr.store.accounts[0].id], self.mgr._panes[self.mgr.store.accounts[1].id]
        p2.state_file.parent.mkdir(parents=True, exist_ok=True)
        p2.state_file.write_text(json.dumps({"cookies": [{"name": "sid", "value": "P2"}]}), encoding="utf-8")
        p2.login_status = "logged_in"
        self._attach_fake_session(
            p1,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101",
            tag="P1",
            remaining_sec=120.0,
            logged_in=True,
        )

        async def _fail_low_ram(url: str, title: str = "", enter_first_lesson: bool = True) -> bool:
            p2.init_error = "low_ram"
            return False

        p2.select_course = _fail_low_ram  # type: ignore[method-assign]
        self.mgr._rotation_active = True
        self.mgr._rotation_action = "select_course"
        self.mgr._rotation_target_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1"
        self.mgr._rotation_participants = [p1.account_id, p2.account_id]
        self.mgr._rotation_queue = [p2.account_id]
        step = await self.mgr.run_auto_rotation_step(now_mono=time.monotonic())
        self.assertEqual(step["rotated_in"], 0)
        self.assertEqual(self.mgr._rotation_queue, [p2.account_id])

    async def test_auto_rotate_api_endpoint_and_ui_controls(self) -> None:
        import socket
        import threading
        import urllib.request
        import uvicorn
        from cloud.cloud_ui import render_cloud_html
        from cloud.server import create_app

        html_out = render_cloud_html("tok_test")
        self.assertNotIn("btnAutoRotate", html_out)
        self.assertNotIn("btnAutoNextRound", html_out)
        self.assertNotIn("btnAutoNextCourse", html_out)
        self.assertIn("btnStartRotateNow", html_out)
        self.assertIn("rotationStatusLine", html_out)
        self.assertIn("/api/auto_rotate", html_out)

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.bind(("127.0.0.1", 0))
            port = int(s.getsockname()[1])

        app = create_app(data_dir=self.mgr.data_dir, access_token="tok_rot", manager=self.mgr)
        srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        th = threading.Thread(target=srv.run, daemon=True)
        th.start()
        base = f"http://127.0.0.1:{port}"
        try:
            for _ in range(30):
                try:
                    with urllib.request.urlopen(f"{base}/healthz", timeout=1) as r:
                        if r.status == 200:
                            break
                except Exception:
                    await asyncio.sleep(0.1)

            def _call(method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
                data = json.dumps(body).encode("utf-8") if body is not None else None
                hdrs = {"X-Auth-Token": "tok_rot"}
                if body is not None:
                    hdrs["Content-Type"] = "application/json"
                req = urllib.request.Request(f"{base}{path}", data=data, headers=hdrs, method=method)
                with urllib.request.urlopen(req, timeout=5) as resp:
                    return (resp.status, json.loads(resp.read().decode("utf-8")))

            status_st, state_data = await asyncio.to_thread(_call, "GET", "/api/state")
            self.assertEqual(status_st, 200)
            self.assertIn("auto_rotate", state_data)
            self.assertTrue(state_data["auto_rotate"]["enabled"])

            st_off, data_off = await asyncio.to_thread(_call, "POST", "/api/auto_rotate", {"enabled": False})
            self.assertEqual(st_off, 200)
            self.assertTrue(data_off["ok"])
            self.assertFalse(data_off["auto_rotate"]["enabled"])

            st_on, data_on = await asyncio.to_thread(_call, "POST", "/api/auto_rotate", {"enabled": True})
            self.assertEqual(st_on, 200)
            self.assertTrue(data_on["auto_rotate"]["enabled"])

            st_next_off, data_next_off = await asyncio.to_thread(
                _call, "POST", "/api/auto_rotate", {"auto_next_lesson": False}
            )
            self.assertEqual(st_next_off, 200)
            self.assertFalse(data_next_off["auto_rotate"]["auto_next_lesson"])
            self.assertTrue(data_next_off["auto_rotate"]["enabled"])

            st_next_on, data_next_on = await asyncio.to_thread(
                _call, "POST", "/api/auto_rotate", {"auto_next_lesson": True}
            )
            self.assertEqual(st_next_on, 200)
            self.assertTrue(data_next_on["auto_rotate"]["auto_next_lesson"])

            st_c_off, data_c_off = await asyncio.to_thread(
                _call, "POST", "/api/auto_rotate", {"auto_next_course": False}
            )
            self.assertEqual(st_c_off, 200)
            self.assertFalse(data_c_off["auto_rotate"]["auto_next_course"])

            st_c_on, data_c_on = await asyncio.to_thread(
                _call, "POST", "/api/auto_rotate", {"auto_next_course": True}
            )
            self.assertEqual(st_c_on, 200)
            self.assertTrue(data_c_on["auto_rotate"]["auto_next_course"])

            st_stop, data_stop = await asyncio.to_thread(_call, "POST", "/api/auto_rotate", {"action": "stop"})
            self.assertEqual(st_stop, 200)
            self.assertFalse(data_stop["auto_rotate"]["active"])
        finally:
            srv.should_exit = True
            th.join(timeout=5.0)

    async def test_low_mem_default_max_tabs_and_ram_pressure_guard(self) -> None:
        tmp_low = Path(tempfile.mkdtemp(prefix="ecotek_lowmem_"))
        try:
            with (
                mock.patch.dict("os.environ", {"ECOTEK_LOW_MEM": "1"}, clear=False),
                mock.patch("cloud.session_manager.detect_memory_limits", return_value=(200, 512)),
            ):
                os.environ.pop("ECOTEK_MAX_OPEN_TABS", None)
                low_mgr = CloudSessionManager(tmp_low)
                self.assertTrue(low_mgr.low_mem)
                self.assertEqual(low_mgr.max_open_tabs, 2)

            with (
                mock.patch.dict("os.environ", {"ECOTEK_MAX_OPEN_TABS": "4"}, clear=False),
                mock.patch("cloud.session_manager.detect_memory_limits", return_value=(200, 512)),
            ):
                os.environ.pop("ECOTEK_FORCE_MAX_TABS", None)
                low_mgr_cap = CloudSessionManager(tmp_low)
                self.assertEqual(low_mgr_cap.max_open_tabs, 2)

            with (
                mock.patch.dict(
                    "os.environ",
                    {"ECOTEK_MAX_OPEN_TABS": "4", "ECOTEK_FORCE_MAX_TABS": "1"},
                    clear=False,
                ),
                mock.patch("cloud.session_manager.detect_memory_limits", return_value=(200, 512)),
            ):
                low_mgr_force = CloudSessionManager(tmp_low)
                self.assertEqual(low_mgr_force.max_open_tabs, 4)

            with (
                mock.patch.dict("os.environ", {"ECOTEK_MAX_OPEN_TABS": "4"}, clear=False),
                mock.patch("cloud.session_manager.detect_memory_limits", return_value=(200, 2048)),
            ):
                os.environ.pop("ECOTEK_FORCE_MAX_TABS", None)
                high_mgr = CloudSessionManager(tmp_low)
                self.assertEqual(high_mgr.max_open_tabs, 4)

            acc1, acc2, acc3 = (
                low_mgr.store.accounts[0],
                low_mgr.store.accounts[1],
                low_mgr.store.accounts[2],
            )
            low_mgr.store.set_active_account(acc3.id, save=False)
            p1, p2 = low_mgr._panes[acc1.id], low_mgr._panes[acc2.id]
            self._attach_fake_session(
                p1,
                url="https://hoclythuyetlaixe.eco-tek.com.vn/",
                tag="P1",
                remaining_sec=None,
                logged_in=True,
            )
            p1.last_activity_mono = 10.0

            # Soft RAM pressure (430/512 MB) with 1 idle pane -> auto deep-sleeps idle pane
            ram_seq = iter([(430, 512), (240, 512)])
            with mock.patch("cloud.session_manager.detect_memory_limits", side_effect=lambda: next(ram_seq, (240, 512))):
                ok_cap, err_cap = await low_mgr.ensure_tab_capacity(exclude_id=acc3.id, auto_sleep_idle=True)
            self.assertTrue(ok_cap)
            self.assertEqual(err_cap, "")
            self.assertFalse(p1.initialized)

            # Hard RAM pressure (470/512 MB) with only active timer pane open -> blocks with low_ram
            self._attach_fake_session(
                p2,
                url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/1",
                tag="P2",
                remaining_sec=180.0,
                logged_in=True,
            )
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(470, 512)):
                ok_hard, err_hard = await low_mgr.ensure_tab_capacity(exclude_id=acc3.id, auto_sleep_idle=True)
            self.assertFalse(ok_hard)
            self.assertEqual(err_hard, "low_ram")

            # start_auto_login surfaces clear Vietnamese low_ram message
            p3 = low_mgr._panes[acc3.id]
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(470, 512)):
                st3 = await p3.start_auto_login("038095001234")
            self.assertEqual(st3, "error")
            self.assertIn("RAM Cloud đang gần đầy", p3.login_error)

            # reclaim_ram_if_critical sleeps idle non-active pane, leaves timer pane untouched
            self._attach_fake_session(
                p1,
                url="https://hoclythuyetlaixe.eco-tek.com.vn/",
                tag="P1B",
                remaining_sec=None,
                logged_in=True,
            )
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(470, 512)):
                reclaimed = await low_mgr.reclaim_ram_if_critical()
            self.assertEqual(reclaimed, 1)
            self.assertFalse(p1.initialized)
            self.assertTrue(p2.initialized)
        finally:
            shutil.rmtree(tmp_low, ignore_errors=True)

    async def test_low_mem_cgroup_working_set_lightweight_healthz_and_ui_guard(self) -> None:
        from cloud.cloud_ui import render_cloud_html
        from cloud.session_manager import detect_memory_limits

        html_out = render_cloud_html("tok_test")
        self.assertIn("skipPlaceholderWake", html_out)

        # 1. detect_memory_limits() reads cgroup v2 working set (memory.current - inactive_file)
        def _fake_read_int(p: Path):
            s = str(p).replace("\\", "/")
            if s.endswith("/memory.max"):
                return 512 * 1024 * 1024
            if s.endswith("/memory.current"):
                return 400 * 1024 * 1024
            return None

        def _fake_read_text(self_path: Path, *args, **kwargs) -> str:
            s = str(self_path).replace("\\", "/")
            if s.endswith("/memory.stat"):
                return "anon 300000000\ninactive_file 52428800\n"
            raise OSError("not present")

        with (
            mock.patch("cloud.session_manager.os.name", "posix"),
            mock.patch("cloud.session_manager._read_int_file", side_effect=_fake_read_int),
            mock.patch.object(Path, "read_text", _fake_read_text),
            mock.patch.object(Path, "iterdir", return_value=[]),
        ):
            used_mb, limit_mb = detect_memory_limits()
        self.assertEqual(limit_mb, 512)
        self.assertEqual(used_mb, 350)

        # 1b. Even if /proc summed VmRSS across Chromium processes looks > 650 MB, cgroup working set (350 MB) wins
        fake_proc_entries = [Path("/proc/1"), Path("/proc/2"), Path("/proc/3")]

        def _fake_read_text_with_proc(self_path: Path, *args, **kwargs) -> str:
            s = str(self_path).replace("\\", "/")
            if s.endswith("/memory.stat"):
                return "anon 300000000\ninactive_file 52428800\n"
            if s.endswith("/status"):
                return "Name:\tchrome\nPPid:\t1\nVmRSS:\t250000 kB\n"
            raise OSError("not present")

        with (
            mock.patch("cloud.session_manager.os.name", "posix"),
            mock.patch("cloud.session_manager._read_int_file", side_effect=_fake_read_int),
            mock.patch.object(Path, "read_text", _fake_read_text_with_proc),
            mock.patch.object(Path, "iterdir", return_value=fake_proc_entries),
        ):
            used_mb2, limit_mb2 = detect_memory_limits()
        self.assertEqual(limit_mb2, 512)
        self.assertEqual(used_mb2, 350)

        # 2. low_mem=True skips per-course sub-lesson HTML fetch storm in _sync_courses_unlocked
        self.mgr.low_mem = True
        acc = self.mgr.store.accounts[0]
        pane = self.mgr._panes[acc.id]
        self._attach_fake_session(
            pane,
            url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
            tag="LOWSYNC",
            remaining_sec=None,
            logged_in=True,
        )
        seen_scripts: list[str] = []

        async def _fake_eval(script: str, *args):
            seen_scripts.append(str(script))
            return {"status": "ready", "logged_in": True, "courses": []}

        pane.page.evaluate = _fake_eval  # type: ignore[method-assign]
        res_sync = await pane._sync_courses_unlocked(force=False)
        self.assertTrue(res_sync["ok"])
        self.assertTrue(any("const includeLessons = false;" in s for s in seen_scripts))

        # 3. GET /healthz does not invoke build_state() when lightweight attrs exist
        tmp_hz = Path(tempfile.mkdtemp(prefix="ecotek_hz_"))
        try:
            mgr_hz = _FakeCloudManager(tmp_hz)
            mgr_hz._started_mono = time.monotonic() - 15.0  # type: ignore[attr-defined]
            mgr_hz.open_tab_count = lambda: 1  # type: ignore[attr-defined]
            mgr_hz.max_open_tabs = 2  # type: ignore[attr-defined]

            def _boom_build_state():
                raise AssertionError("build_state should not be called by /healthz")

            mgr_hz.build_state = _boom_build_state  # type: ignore[method-assign]
            app_hz = create_app(data_dir=tmp_hz, access_token="tok_hz", manager=mgr_hz)
            port_hz = _free_port()
            cfg_hz = uvicorn.Config(app_hz, host="127.0.0.1", port=port_hz, log_level="warning")
            srv_hz = uvicorn.Server(cfg_hz)
            th_hz = threading.Thread(target=srv_hz.run, daemon=True)
            th_hz.start()
            try:
                base_hz = f"http://127.0.0.1:{port_hz}"
                data_hz = None
                for _ in range(40):
                    try:
                        with urllib.request.urlopen(f"{base_hz}/healthz", timeout=2) as r:
                            if r.status == 200:
                                data_hz = json.loads(r.read().decode("utf-8"))
                                break
                    except Exception:
                        time.sleep(0.1)
                self.assertIsNotNone(data_hz)
                self.assertTrue(data_hz["ok"])
                self.assertEqual(data_hz["open_tabs"], 1)
                self.assertEqual(data_hz["max_open_tabs"], 2)
                self.assertGreaterEqual(data_hz["uptime_sec"], 15)
            finally:
                srv_hz.should_exit = True
                th_hz.join(timeout=5.0)
        finally:
            shutil.rmtree(tmp_hz, ignore_errors=True)


class TestRemoteStateSync(unittest.IsolatedAsyncioTestCase):
    """Tests encrypted GitHub Gist state sync and bundle safety guards."""

    def test_encrypt_decrypt_roundtrip_and_tamper_rejection(self) -> None:
        from cloud.remote_sync import decrypt_state_blob, encrypt_state_blob

        payload = {
            "version": 1,
            "config": {"accounts": [{"id": "abcd1234", "name": "Nguyen Van A", "cccd": "038095001234"}]},
            "sessions": {"acc_abcd1234.json": {"cookies": [{"name": "session_id", "value": "xyz"}]}},
        }
        blob = encrypt_state_blob(payload, "secret_token_123")
        self.assertNotIn("038095001234", blob)
        decoded = decrypt_state_blob(blob, "secret_token_123")
        self.assertEqual(decoded, payload)

        with self.assertRaises(ValueError):
            decrypt_state_blob(blob, "wrong_secret")

        env = json.loads(blob)
        ct_bytes = bytearray(base64.b64decode(env["ct"]))
        ct_bytes[0] ^= 0xFF
        env["ct"] = base64.b64encode(bytes(ct_bytes)).decode("ascii")
        with self.assertRaises(ValueError):
            decrypt_state_blob(json.dumps(env), "secret_token_123")

    def test_bundle_collect_and_apply_rejects_traversal(self) -> None:
        from cloud.remote_sync import apply_remote_bundle, collect_local_bundle

        tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_bundle_"))
        try:
            bundle = {
                "version": 1,
                "config": {
                    "accounts": [{"id": "abcd1234", "name": "HV Safe", "note": "038095001234", "cccd": "038095001234"}],
                    "active_account_id": "abcd1234",
                },
                "sessions": {
                    "acc_abcd1234.json": {"cookies": [{"name": "sid", "value": "ok"}]},
                    "../evil.json": {"cookies": [{"name": "x", "value": "bad"}]},
                    "acc_../bad.json": {"cookies": []},
                },
            }
            self.assertTrue(apply_remote_bundle(tmp_dir, bundle))
            self.assertTrue((tmp_dir / "sessions" / "acc_abcd1234.json").exists())
            self.assertFalse((tmp_dir / "evil.json").exists())

            collected = collect_local_bundle(tmp_dir)
            self.assertIn("acc_abcd1234.json", collected["sessions"])
            self.assertEqual(len(collected["sessions"]), 1)
        finally:
            shutil.rmtree(tmp_dir, ignore_errors=True)

    async def test_pull_on_fresh_restart_and_push_dedup_and_placeholder_guard(self) -> None:
        from cloud.remote_sync import RemoteStateSync, encrypt_state_blob

        tmp_src = Path(tempfile.mkdtemp(prefix="ecotek_sync_src_"))
        tmp_dst = Path(tempfile.mkdtemp(prefix="ecotek_sync_dst_"))
        try:
            remote_store = {"blob": None}
            push_calls = {"n": 0}

            # Prepare real user data + cookie session on source
            src_store = ConfigStore(tmp_src)
            src_store.sync_batch_cccd_accounts([("TRAN HUU KY", "052207002913")], remove_empty_placeholders=True)
            acc = src_store.accounts[0]
            (tmp_src / "sessions").mkdir(parents=True, exist_ok=True)
            (tmp_src / "sessions" / f"{acc.profile_name}.json").write_text(
                json.dumps({"cookies": [{"name": "session_id", "value": "ky_ok"}]}),
                encoding="utf-8",
            )
            remote_store["blob"] = encrypt_state_blob(
                {
                    "version": 1,
                    "config": json.loads((tmp_src / "config.json").read_text(encoding="utf-8")),
                    "sessions": {
                        f"{acc.profile_name}.json": {"cookies": [{"name": "session_id", "value": "ky_ok"}]}
                    },
                },
                "sync_secret_abc",
            )

            # Fresh container with RemoteStateSync enabled restores on start()
            with mock.patch.dict(
                "os.environ",
                {
                    "ECOTEK_SYNC_GITHUB_TOKEN": "ghp_fake",
                    "ECOTEK_SYNC_GIST_ID": "gist_123",
                    "ECOTEK_SYNC_SECRET": "sync_secret_abc",
                },
                clear=False,
            ):
                mgr = CloudSessionManager(tmp_dst, sync_secret="sync_secret_abc")
                mgr.remote_sync.min_push_interval_sec = 0.0

                def _fake_fetch() -> str | None:
                    return remote_store["blob"]

                def _fake_patch(content: str) -> None:
                    push_calls["n"] += 1
                    remote_store["blob"] = content

                mgr.remote_sync._http_fetch_gist = _fake_fetch  # type: ignore[method-assign]
                mgr.remote_sync._http_patch_gist = _fake_patch  # type: ignore[method-assign]

                await mgr.start()
                try:
                    self.assertEqual(mgr.remote_sync.status, "restored")
                    self.assertEqual(len(mgr.store.accounts), 1)
                    self.assertEqual(mgr.store.accounts[0].name, "TRAN HUU KY")
                    self.assertTrue((tmp_dst / "sessions" / f"{acc.profile_name}.json").exists())

                    # Unchanged state skips push
                    r_clean = await mgr.remote_sync.push_if_changed(force=False)
                    self.assertTrue(r_clean.get("skipped"))
                    self.assertEqual(push_calls["n"], 0)

                    # Adding a new account marks dirty and triggers encrypted push
                    mgr.add_account("VO BA DAT", "052205011153")
                    r_push = await mgr.remote_sync.push_if_changed(force=False)
                    self.assertTrue(r_push.get("pushed"))
                    self.assertEqual(push_calls["n"], 1)
                finally:
                    await mgr.stop()

            # Placeholder guard: fresh empty data_dir must NOT overwrite remote Gist when force=False
            tmp_empty = Path(tempfile.mkdtemp(prefix="ecotek_sync_empty_"))
            try:
                _ = ConfigStore(tmp_empty)  # creates 4 default Học viên 1..4 placeholders
                rs_empty = RemoteStateSync(
                    tmp_empty,
                    github_token="ghp_fake",
                    gist_id="gist_123",
                    secret="sync_secret_abc",
                    min_push_interval_sec=0.0,
                )
                rs_empty.mark_dirty()
                patched = {"called": False}
                rs_empty._http_patch_gist = lambda _c: patched.__setitem__("called", True)  # type: ignore[method-assign]
                res_guard = await rs_empty.push_if_changed(force=False)
                self.assertTrue(res_guard.get("skipped"))
                self.assertEqual(res_guard.get("reason"), "placeholder_guard")
                self.assertFalse(patched["called"])
            finally:
                shutil.rmtree(tmp_empty, ignore_errors=True)
        finally:
            shutil.rmtree(tmp_src, ignore_errors=True)
            shutil.rmtree(tmp_dst, ignore_errors=True)


class LearningCheckpointTests(unittest.IsolatedAsyncioTestCase):
    async def test_learning_checkpoint_persists_and_resumes_in_progress_skipping_completed(self) -> None:
        tmp1 = Path(tempfile.mkdtemp(prefix="ecotek_cp1_"))
        tmp2 = Path(tempfile.mkdtemp(prefix="ecotek_cp2_"))
        try:
            mgr1 = CloudSessionManager(tmp1)
            mgr1.max_open_tabs = 3
            mgr1.auto_rotate_enabled = True
            mgr1.auto_rotate_next_lesson = True
            mgr1.auto_rotate_next_course = True

            entries = [
                ("HV 1", "052205000001"),
                ("HV 2", "052205000002"),
                ("HV 3", "052205000003"),
                ("HV 4", "052205000004"),
            ]
            await mgr1.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            panes1 = [mgr1._panes[acc.id] for acc in mgr1.store.accounts]
            c0_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-da-xong-0"
            c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-hien-tai-1"
            c1_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"

            # Course 0 already completed; Course 1 Lesson 1:
            # HV1 finished Lesson 1; HV2 interrupted mid-Lesson 1; HV3 & HV4 queued.
            mgr1._completed_course_paths.add("/slides/mon-da-xong-0")
            for p in panes1:
                p.completed_course_paths.add("/slides/mon-da-xong-0")
            panes1[0].completed_lesson_paths.add("/slides/slide/bai-1-101")
            panes1[1].initialized = True
            panes1[1].current_url = c1_ls1
            panes1[1].last_url = c1_ls1
            panes1[1].lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "remaining_sec": 400,
                    "total_sec": 600,
                    "paused": False,
                    "finished": False,
                    "slide_key": "/slides/slide/bai-1-101",
                },
                now_mono=time.monotonic(),
            )

            mgr1._rotation_active = True
            mgr1._rotation_action = "select_course"
            mgr1._rotation_target_url = c1_url
            mgr1._rotation_target_title = "Môn hiện tại"
            mgr1._rotation_current_course_url = c1_url
            mgr1._rotation_current_course_title = "Môn hiện tại"
            mgr1._rotation_visited_course_paths = ["/slides/mon-da-xong-0", "/slides/mon-hien-tai-1"]
            mgr1._rotation_participants = [p.account_id for p in panes1]
            mgr1._rotation_completed_ids = {panes1[0].account_id}
            mgr1._rotation_queue = [panes1[2].account_id, panes1[3].account_id]
            mgr1._save_rotation_state()

            self.assertTrue(mgr1.rotation_state_file.exists())
            checkpoint = mgr1.export_learning_checkpoint()
            self.assertEqual(checkpoint["summary"]["completed_lessons"], 1)
            self.assertEqual(checkpoint["summary"]["completed_courses"], 1)
            self.assertEqual(checkpoint["summary"]["in_progress_students"], 1)

            # Simulate fresh Render restart with brand-new account IDs for the same 4 CCCDs.
            mgr2 = CloudSessionManager(tmp2)
            mgr2.max_open_tabs = 3
            await mgr2.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            panes2 = [mgr2._panes[acc.id] for acc in mgr2.store.accounts]
            self.assertNotEqual(panes1[0].account_id, panes2[0].account_id)

            res = mgr2.restore_learning_checkpoint(checkpoint, resume_after_login=False)
            self.assertTrue(res["ok"])
            self.assertEqual(res["in_progress_count"], 1)
            self.assertEqual(res["skipped_completed_count"], 1)

            # HV1 skipped, HV2 prioritized first with exact resume_lesson_url, then HV3 & HV4
            self.assertIn(panes2[0].account_id, mgr2._rotation_completed_ids)
            self.assertNotIn(panes2[0].account_id, mgr2._rotation_queue)
            self.assertEqual(
                mgr2._rotation_queue,
                [panes2[1].account_id, panes2[2].account_id, panes2[3].account_id],
            )
            self.assertEqual(panes2[1].resume_lesson_url, c1_ls1)

            # _pick_next_course_for_rotation must skip Course 0
            for p in panes2:
                p.course_list.update_from_payload(
                    {
                        "status": "ready",
                        "logged_in": True,
                        "courses": [
                            {"title": "Môn 0", "url": c0_url, "lessons": []},
                            {"title": "Môn 2", "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-moi-2", "lessons": []},
                        ],
                    }
                )
            nxt_c = mgr2._pick_next_course_for_rotation([p.account_id for p in panes2])
            self.assertIsNotNone(nxt_c)
            self.assertEqual(nxt_c["url"], "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-moi-2")

            # Running auto rotation opens HV2 at exact lesson1 URL, and HV3 & HV4, without opening HV1
            opened_calls: list[tuple[str, str]] = []
            for idx, p in enumerate(panes2):
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"CP{idx}"}]}),
                    encoding="utf-8",
                )
                p.login_status = "logged_in"

                async def _fake_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True, _p=p) -> tuple[bool, str]:
                    opened_calls.append((_p.account_id, str(initial_url or "")))
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = initial_url or c1_ls1
                    _p.last_url = _p.current_url
                    return (True, "")

                async def _fake_sel(url: str, title: str = "", enter_first_lesson: bool = True, _p=p) -> bool:
                    opened_calls.append((_p.account_id, str(url)))
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = c1_ls1
                    _p.last_url = c1_ls1
                    return True

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        _p.status = "sleeping"
                        return (True, "background")
                    _p.initialized = False
                    _p.background_sleep = False
                    _p.status = "sleeping"
                    return (True, "deep")

                p.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]
                p.select_course = _fake_sel  # type: ignore[method-assign]

            step_res = await mgr2.run_auto_rotation_step(now_mono=200.0)
            self.assertEqual(step_res["rotated_in"], 3)
            self.assertEqual(opened_calls[0], (panes2[1].account_id, c1_ls1))
            opened_ids = {aid for aid, _ in opened_calls}
            self.assertEqual(opened_ids, {panes2[1].account_id, panes2[2].account_id, panes2[3].account_id})
            self.assertNotIn(panes2[0].account_id, opened_ids)
        finally:
            shutil.rmtree(tmp1, ignore_errors=True)
            shutil.rmtree(tmp2, ignore_errors=True)

    async def test_api_cccd_apply_login_restores_checkpoint_and_reset_progress(self) -> None:
        from fastapi.testclient import TestClient

        tmp = Path(tempfile.mkdtemp(prefix="ecotek_cp_api_"))
        try:
            mgr = CloudSessionManager(tmp)
            app = create_app(data_dir=tmp, access_token="tok_cp", manager=mgr)
            client = TestClient(app)

            checkpoint = {
                "version": 1,
                "auto_rotate": {
                    "active": True,
                    "action": "select_course",
                    "target_url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-1",
                    "completed_course_paths": ["/slides/mon-0"],
                    "participant_keys": ["c:052205000011", "c:052205000012"],
                    "queue_keys": ["c:052205000012"],
                    "completed_keys": ["c:052205000011"],
                },
                "students": {
                    "c:052205000011": {
                        "completed_lesson_paths": ["/slides/slide/bai-1-1"],
                        "completed_course_paths": ["/slides/mon-0"],
                        "in_progress": False,
                    },
                    "c:052205000012": {
                        "last_url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-1",
                        "in_progress": True,
                    },
                },
            }

            r_apply = client.post(
                "/api/cccd/apply_login",
                headers={"X-Auth-Token": "tok_cp"},
                json={
                    "entries": [
                        {"name": "HV A", "cccd": "052205000011"},
                        {"name": "HV B", "cccd": "052205000012"},
                    ],
                    "remove_empty_placeholders": True,
                    "auto_login": False,
                    "checkpoint": checkpoint,
                },
            )
            self.assertEqual(r_apply.status_code, 200)
            body = r_apply.json()
            self.assertTrue(body["ok"])
            self.assertEqual(body["checkpoint_restored"]["in_progress_count"], 1)
            self.assertEqual(body["checkpoint_restored"]["skipped_completed_count"], 1)

            r_state = client.get("/api/state", headers={"X-Auth-Token": "tok_cp"})
            self.assertEqual(r_state.status_code, 200)
            st_json = r_state.json()
            self.assertIn("learning_checkpoint", st_json)
            hv_a = next(a for a in st_json["accounts"] if a["cccd"] == "052205000011")
            self.assertEqual(hv_a["rotation_state"], "completed")
            self.assertEqual(hv_a["completed_lessons_count"], 1)
            self.assertEqual(hv_a["completed_courses_count"], 1)

            r_reset = client.post("/api/rotation/reset_progress", headers={"X-Auth-Token": "tok_cp"}, json={})
            self.assertEqual(r_reset.status_code, 200)
            self.assertTrue(r_reset.json()["ok"])
            self.assertEqual(len(mgr._completed_course_paths), 0)

            r_html = client.get("/?token=tok_cp")
            self.assertEqual(r_html.status_code, 200)
            html = r_html.text
            self.assertIn("learning_checkpoint", html)
            self.assertIn("/api/rotation/reset_progress", html)
            self.assertIn("✅ Xong lượt", html)
            self.assertIn("/api/rotation/quick_update", html)
            self.assertIn("quickProgressModal", html)
            self.assertIn("auto_start_learning", html)
            self.assertIn("ecotek_auto_upd_ver", html)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_streamlined_ui_hides_auto_and_redundant_controls(self) -> None:
        import re
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test", "v_streamlined")
        removed_markers = (
            "updateBanner",
            "restoreBanner",
            "backupPanelCard",
            "btnAutoRotate",
            "btnAutoNextRound",
            "btnAutoNextCourse",
            "btnAutoSort",
            "btnResetAllTimers",
            "btnTimerPreload",
            "btnTimerCoursesAll",
            "btnTimerSwitchAll",
            "btnLessonPrev",
            "btnMute",
            "btnMuteAll",
            "btnSolo",
            "btnFwd",
            "btnHome",
            "btnPreloadAll",
            "btnSleepIdle",
            "btnAccSleepIdle",
            "btnDeepSleepActive",
            "btnUpdateApp",
            "btnPrev",
            "btnNext",
            "btnLongest",
            "data-rem=",
            "collectAllCourses",
        )
        for marker in removed_markers:
            self.assertNotIn(marker, html_out)

        kept_markers = (
            "autoRestoredAttempted",
            "autoUpdateScheduled",
            "ecotek_auto_upd_ver",
            "restoreFromLocalBackup",
            "auto_start_learning",
            "applyAppUpdate",
            "collectUniqueCourses",
            "btnResetProgress",
            "btnClearLocalBackup",
            "btnEditLogoutSession",
        )
        for marker in kept_markers:
            self.assertIn(marker, html_out)

        ids = set(re.findall(r'\bid="([^"]+)"', html_out))
        refs = set(re.findall(r'getElementById\("([^"]+)"\)', html_out))
        self.assertEqual(sorted(refs - ids), [])

    async def test_quick_update_progress_marks_students_and_courses_and_rotates_immediately(self) -> None:
        from fastapi.testclient import TestClient

        tmp = Path(tempfile.mkdtemp(prefix="ecotek_qu_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.max_open_tabs = 2
            mgr.auto_rotate_enabled = True
            entries = [
                ("HV 1", "052205000101"),
                ("HV 2", "052205000102"),
                ("HV 3", "052205000103"),
            ]
            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            panes = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            c0_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-0"
            c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-1"
            ls1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-1"

            for idx, p in enumerate(panes):
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"QU{idx}"}]}),
                    encoding="utf-8",
                )
                p.login_status = "logged_in"
                p.course_list.update_from_payload(
                    {
                        "status": "ready",
                        "logged_in": True,
                        "courses": [
                            {"title": "Môn 0", "url": c0_url, "lessons": []},
                            {"title": "Môn 1", "url": c1_url, "lessons": []},
                        ],
                    }
                )

                async def _fake_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True, _p=p) -> tuple[bool, str]:
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = initial_url or ls1_url
                    _p.last_url = _p.current_url
                    return (True, "")

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        _p.status = "sleeping"
                        return (True, "background")
                    _p.initialized = False
                    _p.background_sleep = False
                    _p.status = "sleeping"
                    return (True, "deep")

                p.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]

            # HV1 & HV2 currently open, HV3 queued
            panes[0].initialized = True
            panes[0].current_url = ls1_url
            panes[0].last_url = ls1_url
            panes[1].initialized = True
            panes[1].current_url = ls1_url
            panes[1].last_url = ls1_url
            mgr._rotation_active = True
            mgr._rotation_action = "resume"
            mgr._rotation_participants = [p.account_id for p in panes]
            mgr._rotation_queue = [panes[2].account_id]

            app = create_app(data_dir=tmp, access_token="tok_qu", manager=mgr)
            client = TestClient(app)

            # Quick-mark HV1 & Course 0 as completed -> HV1 sleeps, HV3 opens immediately, Course 0 skipped
            r = client.post(
                "/api/rotation/quick_update",
                headers={"X-Auth-Token": "tok_qu"},
                json={
                    "completed_account_ids": [panes[0].account_id],
                    "completed_course_urls": [c0_url],
                    "run_rotation_now": True,
                },
            )
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertTrue(body["ok"])
            self.assertFalse(panes[0].initialized)
            self.assertIn(panes[0].account_id, mgr._rotation_completed_ids)
            self.assertTrue(panes[2].initialized)
            nxt_c = mgr._pick_next_course_for_rotation([p.account_id for p in panes])
            self.assertIsNotNone(nxt_c)
            self.assertEqual(nxt_c["url"], c1_url)

            # Undo HV1 completion via uncompleted_account_ids
            r2 = client.post(
                "/api/rotation/quick_update",
                headers={"X-Auth-Token": "tok_qu"},
                json={
                    "uncompleted_account_ids": [panes[0].account_id],
                    "run_rotation_now": False,
                },
            )
            self.assertEqual(r2.status_code, 200)
            self.assertNotIn(panes[0].account_id, mgr._rotation_completed_ids)
            self.assertIn(panes[0].account_id, mgr._rotation_queue)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_autopilot_starts_first_uncompleted_course_after_batch_login(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_ap_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 2
            mgr.auto_rotate_enabled = True
            entries = [
                ("HV 1", "052205000201"),
                ("HV 2", "052205000202"),
                ("HV 3", "052205000203"),
            ]
            # Pre-create accounts so we can attach fake start_auto_login & select_course
            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            c0_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-da-xong-0"
            c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-ke-tiep-1"
            ls1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-201"
            selected_courses: list[tuple[str, str]] = []

            for p in mgr._panes.values():
                async def _fake_login(cccd: str, _p=p) -> str:
                    _p.login_status = "logged_in"
                    _p.initialized = False
                    return "logged_in"

                async def _fake_refresh(_p=p) -> dict:
                    _p.course_list.update_from_payload(
                        {
                            "status": "ready",
                            "logged_in": True,
                            "courses": [
                                {"title": "Môn 0", "url": c0_url, "completed": True, "lessons": []},
                                {"title": "Môn 1", "url": c1_url, "completed": False, "lessons": [{"title": "Bài 1", "url": ls1_url, "completed": False}]},
                            ],
                        }
                    )
                    _p._absorb_ecotek_completed_flags()
                    return {"ok": True, "count": 2, "logged_in": True}

                async def _fake_select_course(url: str, title: str = "", enter_first_lesson: bool = True, _p=p) -> bool:
                    selected_courses.append((_p.account_id, url))
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = ls1_url
                    _p.last_url = ls1_url
                    return True

                p.start_auto_login = _fake_login  # type: ignore[method-assign]
                p.refresh_courses = _fake_refresh  # type: ignore[method-assign]
                p.select_course = _fake_select_course  # type: ignore[method-assign]

            res = await mgr.apply_cccd_batch(
                entries,
                remove_empty_placeholders=True,
                auto_login=True,
                auto_start_learning=True,
            )
            self.assertEqual(len(res["queued_login_ids"]), 3)
            self.assertIsNotNone(mgr._batch_login_task)
            await mgr._batch_login_task

            # Auto-pilot must have refreshed courses, skipped completed Course 0, and started Course 1!
            self.assertEqual(len(selected_courses), 2)
            self.assertTrue(all(u == c1_url for _, u in selected_courses))
            self.assertTrue(mgr._rotation_active)
            self.assertEqual(len(mgr._rotation_queue), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_auto_marks_completed_on_ecotek_already_done_and_without_active_rotation(self) -> None:
        from src.lesson_timer import LESSON_TIMER_PROBE_JS

        self.assertIn("ect_completed", LESSON_TIMER_PROBE_JS)
        self.assertIn("o_wslides_fs_sidebar_list_item", LESSON_TIMER_PROBE_JS)

        tmp = Path(tempfile.mkdtemp(prefix="ecotek_autocomp_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 2
            mgr.auto_rotate_enabled = True
            mgr.auto_rotate_finish_grace_sec = 5.0
            entries = [
                ("HV 1", "052205000301"),
                ("HV 2", "052205000302"),
            ]
            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            panes = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            ls1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-301"

            for idx, p in enumerate(panes):
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"AC{idx}"}]}),
                    encoding="utf-8",
                )
                p.login_status = "logged_in"

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        _p.status = "sleeping"
                        return (True, "background")
                    _p.initialized = False
                    _p.background_sleep = False
                    _p.status = "sleeping"
                    return (True, "deep")

                async def _fake_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True, _p=p) -> tuple[bool, str]:
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = initial_url or ls1_url
                    _p.last_url = _p.current_url
                    return (True, "")

                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]
                p.ensure_initialized = _fake_ensure  # type: ignore[method-assign]

            # Case 1: ect_completed rotates out with 0s grace even when grace=5.0s
            mgr.auto_rotate_next_lesson = False
            now1 = time.monotonic()
            panes[0].initialized = True
            panes[0].current_url = ls1_url
            panes[0].last_url = ls1_url
            panes[0].lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_completed",
                    "remaining_sec": 0,
                    "total_sec": 0,
                    "paused": False,
                    "finished": True,
                    "slide_key": "/slides/slide/bai-1-301",
                },
                now_mono=now1,
            )
            mgr._rotation_active = True
            mgr._rotation_participants = [p.account_id for p in panes]
            mgr._rotation_queue = [panes[1].account_id]

            st1 = await mgr.run_auto_rotation_step(now_mono=now1 + 0.1)
            self.assertEqual(st1["rotated_out"], 1)
            self.assertEqual(st1["rotated_in"], 1)
            self.assertFalse(panes[0].initialized)
            self.assertIn(panes[0].account_id, mgr._rotation_completed_ids)
            self.assertIn("/slides/slide/bai-1-301", panes[0].completed_lesson_paths)
            self.assertTrue(panes[1].initialized)

            # Case 2: even if _rotation_active=False and _rotation_queue=[], a finished open pane is auto-marked & slept
            mgr._rotation_active = False
            mgr._rotation_queue = []
            now2 = now1 + 20.0
            panes[1].lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "remaining_sec": 0,
                    "total_sec": 300,
                    "paused": False,
                    "finished": True,
                    "slide_key": "/slides/slide/bai-1-301",
                },
                now_mono=now2,
            )
            st2 = await mgr.run_auto_rotation_step(now_mono=now2 + 6.0)
            self.assertEqual(st2["rotated_out"], 1)
            self.assertFalse(panes[1].initialized)
            self.assertIn(panes[1].account_id, mgr._rotation_completed_ids)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_auto_resume_detects_in_progress_course_and_skips_completed_lessons_on_reload(self) -> None:
        from fastapi.testclient import TestClient

        tmp = Path(tempfile.mkdtemp(prefix="ecotek_ar_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 2
            mgr.auto_rotate_enabled = True
            entries = [
                ("HV 1", "052205000401"),
                ("HV 2", "052205000402"),
            ]
            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)

            c0_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-da-xong-0"
            c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-dang-do-1"
            c2_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-chua-hoc-2"
            c1_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c1-bai-1-401"
            c1_ls2 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c1-bai-2-402"
            c1_ls3 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c1-bai-3-403"

            nav_urls: list[str] = []
            for p in mgr._panes.values():
                async def _fake_login(cccd: str, _p=p) -> str:
                    _p.login_status = "logged_in"
                    _p.initialized = False
                    return "logged_in"

                async def _fake_refresh(_p=p) -> dict:
                    _p.course_list.update_from_payload(
                        {
                            "status": "ready",
                            "logged_in": True,
                            "courses": [
                                {"title": "Môn 2 chưa học", "url": c2_url, "progress_pct": 0, "completed": False, "lessons": []},
                                {"title": "Môn 0 đã xong", "url": c0_url, "progress_pct": 100, "completed": True, "lessons": []},
                                {"title": "Môn 1 đang dở", "url": c1_url, "progress_pct": 40, "completed": False, "lessons": []},
                            ],
                        }
                    )
                    _p._absorb_ecotek_completed_flags()
                    return {"ok": True, "count": 3, "logged_in": True}

                async def _fake_fetch(course_url: str, _p=p) -> dict:
                    lessons = [
                        {"title": "Bài 1", "url": c1_ls1, "completed": True},
                        {"title": "Bài 2", "url": c1_ls2, "completed": True},
                        {"title": "Bài 3 đang dở", "url": c1_ls3, "completed": False},
                    ]
                    _p.course_list.update_course_lessons(course_url, lessons, first_lesson_url=c1_ls1)
                    _p._absorb_ecotek_completed_flags()
                    return {"ok": True, "logged_in": True, "course_url": course_url, "first_lesson_url": c1_ls1, "lessons": lessons}

                async def _fake_nav(action: str, url: str = "", _p=p) -> bool:
                    nav_urls.append(str(url))
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = url
                    _p.last_url = url
                    return True

                p.start_auto_login = _fake_login  # type: ignore[method-assign]
                p.refresh_courses = _fake_refresh  # type: ignore[method-assign]
                p.fetch_course_lessons = _fake_fetch  # type: ignore[method-assign]
                p.navigate = _fake_nav  # type: ignore[method-assign]

            app = create_app(data_dir=tmp, access_token="tok_ar", manager=mgr)
            client = TestClient(app)

            r_html = client.get("/?token=tok_ar")
            self.assertEqual(r_html.status_code, 200)
            self.assertIn("/api/auto_resume", r_html.text)

            r_ar = await mgr.auto_resume_if_needed()
            self.assertEqual(r_ar["action"], "queued_login")
            self.assertIsNotNone(mgr._batch_login_task)
            await mgr._batch_login_task

            # Must prioritize 40% in-progress Course 1 over 0% Course 2, AND HV1 jumps straight to Lesson 3 (skipping completed Lessons 1 & 2)!
            self.assertEqual(len(nav_urls), 2)
            self.assertEqual(nav_urls[0], c1_ls3)
            self.assertIn(nav_urls[1], (c1_url, c1_ls3))

            r_ar_http = client.post("/api/auto_resume", headers={"X-Auth-Token": "tok_ar"}, json={})
            self.assertEqual(r_ar_http.status_code, 200)
            self.assertTrue(r_ar_http.json()["ok"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_emergency_ram_relief_sleeps_learning_tab_and_requeues_at_front(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_ram_relief_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = True
            mgr.max_open_tabs = 3
            mgr.auto_rotate_enabled = True
            entries = [
                ("HV 1", "052205000501"),
                ("HV 2", "052205000502"),
                ("HV 3", "052205000503"),
            ]
            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            panes = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            mgr.store.set_active_account(panes[0].account_id, save=False)

            now_m = time.monotonic()
            ls_urls = [
                "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-501",
                "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-502",
                "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-503",
            ]
            rem_secs = [600, 120, 900]  # HV3 has most remaining time; HV2 is nearly finished

            class _FakePage:
                def is_closed(self) -> bool:
                    return False

            for idx, p in enumerate(panes):
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"RR{idx}"}]}),
                    encoding="utf-8",
                )
                p.login_status = "logged_in"
                p.initialized = True
                p.page = _FakePage()  # type: ignore[assignment]
                p.background_sleep = idx > 0
                p.status = "sleeping" if idx > 0 else "ready"
                p.current_url = ls_urls[idx]
                p.last_url = ls_urls[idx]
                p.lesson_timer.update_from_probe(
                    {
                        "found": True,
                        "source": "ect_countdown",
                        "remaining_sec": rem_secs[idx],
                        "total_sec": 1000,
                        "paused": False,
                        "finished": False,
                        "slide_key": f"/slides/slide/bai-50{idx+1}",
                    },
                    now_mono=now_m,
                )

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        _p.status = "sleeping"
                        return (True, "background")
                    _p.initialized = False
                    _p.background_sleep = False
                    _p.status = "sleeping"
                    return (True, "deep")

                async def _fake_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True, _p=p) -> tuple[bool, str]:
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = initial_url or _p.last_url
                    _p.last_url = _p.current_url
                    return (True, "")

                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]
                p.ensure_initialized = _fake_ensure  # type: ignore[method-assign]

            # Critical RAM (455/512 MB) -> emergency relief sleeps HV3 (most remaining time), saves resume_lesson_url, puts at queue[0]
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(455, 512)):
                reclaimed = await mgr.reclaim_ram_if_critical()
                self.assertEqual(reclaimed, 1)
                self.assertTrue(panes[0].initialized)
                self.assertTrue(panes[1].initialized)
                self.assertFalse(panes[2].initialized)
                self.assertEqual(panes[2].resume_lesson_url, ls_urls[2])
                self.assertEqual(mgr._rotation_queue[0], panes[2].account_id)

                # While in cooldown/high RAM, rotation does NOT re-open 3rd tab
                st_cool = await mgr.run_auto_rotation_step(now_mono=now_m + 1.0)
                self.assertEqual(st_cool["rotated_in"], 0)
                self.assertEqual(mgr.open_tab_count(), 2)

            # Once cooldown expires and RAM drops to 320/512 MB, HV3 automatically re-opens at its exact resume_lesson_url!
            mgr._ram_relief_until_mono = 0.0
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(320, 512)):
                st_rec = await mgr.run_auto_rotation_step(now_mono=now_m + 40.0)
                self.assertEqual(st_rec["rotated_in"], 1)
                self.assertTrue(panes[2].initialized)
                self.assertEqual(panes[2].current_url, ls_urls[2])
                self.assertEqual(mgr.open_tab_count(), 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_batch_login_and_rotation_auto_retry_and_relogin_on_expired_cookie(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_retry_relogin_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 2
            mgr.auto_rotate_enabled = True
            entries = [
                ("HV 1", "052205000601"),
                ("HV 2", "052205000602"),
                ("HV 3", "052205000603"),
            ]
            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=False)
            panes = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            login_attempts = {p.account_id: 0 for p in panes}

            # 1. Batch login transient retry:
            # HV1 fails once transiently then succeeds; HV2 succeeds; HV3 fails with explicit wrong password (no retry)
            for idx, p in enumerate(panes):
                async def _fake_login(cccd: str, _p=p, _idx=idx) -> str:
                    login_attempts[_p.account_id] += 1
                    if _idx == 0 and login_attempts[_p.account_id] == 1:
                        _p.login_status = "error"
                        _p.login_error = "EcoTek phản hồi chậm"
                        return "error"
                    if _idx == 2:
                        _p.login_status = "error"
                        _p.login_error = "EcoTek báo lỗi: Sai tài khoản hoặc mật khẩu"
                        return "error"
                    _p.login_status = "logged_in"
                    _p.login_error = ""
                    return "logged_in"

                p.start_auto_login = _fake_login  # type: ignore[method-assign]

            await mgr.apply_cccd_batch(entries, remove_empty_placeholders=True, auto_login=True)
            self.assertIsNotNone(mgr._batch_login_task)
            await mgr._batch_login_task

            self.assertEqual(login_attempts[panes[0].account_id], 2)
            self.assertEqual(panes[0].login_status, "logged_in")
            self.assertEqual(login_attempts[panes[1].account_id], 1)
            self.assertEqual(panes[1].login_status, "logged_in")
            self.assertEqual(login_attempts[panes[2].account_id], 1)
            self.assertEqual(panes[2].login_status, "error")

            # 2. Rotation expired cookie auto-relogin + transient nav retry:
            c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-601"
            ls1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-601"
            sel_attempts = {panes[0].account_id: 0, panes[1].account_id: 0}

            for idx in (0, 1):
                p = panes[idx]
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text(
                    json.dumps({"cookies": [{"name": "session_id", "value": f"RT{idx}"}]}),
                    encoding="utf-8",
                )

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        _p.status = "sleeping"
                        return (True, "background")
                    _p.initialized = False
                    _p.background_sleep = False
                    _p.status = "sleeping"
                    return (True, "deep")

                async def _fake_sel(url: str, title: str = "", enter_first_lesson: bool = True, _p=p, _idx=idx) -> bool:
                    sel_attempts[_p.account_id] += 1
                    if _idx == 0 and sel_attempts[_p.account_id] == 1:
                        # Simulate expired session redirecting to /web/login
                        _p.initialized = True
                        _p.current_url = "https://hoclythuyetlaixe.eco-tek.com.vn/web/login"
                        return False
                    if _idx == 1 and sel_attempts[_p.account_id] == 1:
                        # Simulate transient network failure
                        _p.initialized = False
                        _p.current_url = ""
                        return False
                    _p.initialized = True
                    _p.status = "ready"
                    _p.current_url = ls1_url
                    _p.last_url = ls1_url
                    return True

                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]
                p.select_course = _fake_sel  # type: ignore[method-assign]

            mgr._rotation_active = True
            mgr._rotation_action = "select_course"
            mgr._rotation_target_url = c1_url
            mgr._rotation_target_title = "Môn 601"
            mgr._rotation_participants = [panes[0].account_id, panes[1].account_id]
            mgr._rotation_queue = [panes[0].account_id, panes[1].account_id]
            mgr._rotation_retry_counts.clear()

            # Step 1: HV1 hits /web/login -> auto-relogins & succeeds immediately; HV2 fails transiently -> requeued at back
            st1 = await mgr.run_auto_rotation_step(now_mono=time.monotonic())
            self.assertTrue(panes[0].initialized)
            self.assertEqual(panes[0].current_url, ls1_url)
            self.assertEqual(login_attempts[panes[0].account_id], 3)
            self.assertEqual(mgr._rotation_queue, [panes[1].account_id])

            # Step 2 (next bg tick): HV2 retries once and succeeds!
            st2 = await mgr.run_auto_rotation_step(now_mono=time.monotonic() + 2.0)
            self.assertEqual(st2["rotated_in"], 1)
            self.assertTrue(panes[1].initialized)
            self.assertEqual(panes[1].current_url, ls1_url)
            self.assertEqual(mgr._rotation_queue, [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_gitlab_git_remote_sync_and_autonomous_startup_resume(self) -> None:
        import subprocess

        tmp_bare = Path(tempfile.mkdtemp(prefix="ecotek_bare_git_"))
        tmp_src = Path(tempfile.mkdtemp(prefix="ecotek_gl_src_"))
        tmp_dst = Path(tempfile.mkdtemp(prefix="ecotek_gl_dst_"))
        try:
            subprocess.run(["git", "init", "--bare", "-q", str(tmp_bare)], check=True)
            env_patch = {
                "ECOTEK_SYNC_GITLAB_TOKEN": "glpat_test_secret_123",
                "ECOTEK_SYNC_GITLAB_REPO": str(tmp_bare),
                "ECOTEK_SYNC_GITLAB_BRANCH": "ecotek-state",
                "ECOTEK_SYNC_SECRET": "sec_sync_456",
            }
            ls1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-701"
            c1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-701"

            with mock.patch.dict("os.environ", env_patch, clear=False):
                # 1. Source server has 3 students: HV1 finished Lesson 1, HV2 interrupted mid-Lesson 1, HV3 queued
                mgr1 = CloudSessionManager(tmp_src, sync_secret="sec_sync_456")
                self.assertTrue(mgr1.remote_sync.enabled)
                self.assertEqual(mgr1.remote_sync.backend, "gitlab_git")
                await mgr1.apply_cccd_batch(
                    [
                        ("HV 1", "052205000701"),
                        ("HV 2", "052205000702"),
                        ("HV 3", "052205000703"),
                    ],
                    remove_empty_placeholders=True,
                    auto_login=False,
                )
                panes1 = [mgr1._panes[acc.id] for acc in mgr1.store.accounts]
                for idx, p in enumerate(panes1):
                    p.state_file.parent.mkdir(parents=True, exist_ok=True)
                    p.state_file.write_text(
                        json.dumps({"cookies": [{"name": "session_id", "value": f"GL{idx}"}]}),
                        encoding="utf-8",
                    )
                panes1[0].completed_lesson_paths.add("/slides/slide/bai-701")
                panes1[1].initialized = True
                panes1[1].current_url = ls1_url
                panes1[1].last_url = ls1_url
                panes1[1].lesson_timer.update_from_probe(
                    {
                        "found": True,
                        "source": "ect_countdown",
                        "remaining_sec": 350,
                        "total_sec": 600,
                        "paused": False,
                        "finished": False,
                        "slide_key": "/slides/slide/bai-701",
                    },
                    now_mono=time.monotonic(),
                )
                mgr1.auto_rotate_next_lesson = False
                mgr1._rotation_active = True
                mgr1._rotation_action = "select_course"
                mgr1._rotation_target_url = c1_url
                mgr1._rotation_target_title = "Môn 701"
                mgr1._rotation_participants = [p.account_id for p in panes1]
                mgr1._rotation_completed_ids = {panes1[0].account_id}
                mgr1._rotation_queue = [panes1[2].account_id]
                mgr1._save_rotation_state()

                push_res = await mgr1.remote_sync.push_if_changed(force=True)
                self.assertTrue(push_res.get("pushed"), push_res)

                # Verify branch exists in bare repo with encrypted file only
                ls_tree = subprocess.run(
                    ["git", "--git-dir", str(tmp_bare), "ls-tree", "--name-only", "refs/heads/ecotek-state"],
                    capture_output=True,
                    text=True,
                    check=True,
                )
                self.assertEqual(ls_tree.stdout.strip(), "ecotek_cloud_state.enc.json")

                # 2. Brand-new wiped container restarts WITHOUT any phone app opening it
                opened_urls: dict[str, str] = {}

                async def _patched_ensure(self_pane, initial_url: str | None = None, auto_sleep_idle: bool = True) -> tuple[bool, str]:
                    opened_urls[self_pane.account_cccd] = str(initial_url or "")
                    self_pane.initialized = True
                    self_pane.status = "ready"
                    self_pane.current_url = initial_url or ls1_url
                    self_pane.last_url = self_pane.current_url
                    return (True, "")

                async def _patched_select(self_pane, url: str, title: str = "", enter_first_lesson: bool = True) -> bool:
                    opened_urls[self_pane.account_cccd] = str(url)
                    self_pane.initialized = True
                    self_pane.status = "ready"
                    self_pane.current_url = ls1_url
                    self_pane.last_url = ls1_url
                    return True

                async def _patched_sleep(self_pane, mode: str = "auto", close_browser_if_idle: bool = True) -> tuple[bool, str]:
                    if mode == "background":
                        self_pane.background_sleep = True
                        self_pane.status = "sleeping"
                        return (True, "background")
                    self_pane.initialized = False
                    self_pane.background_sleep = False
                    self_pane.status = "sleeping"
                    return (True, "deep")

                with (
                    mock.patch.object(CloudBrowserPane, "ensure_initialized", _patched_ensure),
                    mock.patch.object(CloudBrowserPane, "select_course", _patched_select),
                    mock.patch.object(CloudBrowserPane, "sleep_tab", _patched_sleep),
                ):
                    mgr2 = CloudSessionManager(tmp_dst, sync_secret="sec_sync_456")
                    mgr2.low_mem = False
                    mgr2.max_open_tabs = 3
                    mgr2._startup_resume_delay_sec = 0.05
                    await mgr2.start()
                    try:
                        self.assertEqual(mgr2.remote_sync.status, "restored")
                        self.assertEqual(len(mgr2.store.accounts), 3)
                        self.assertIsNotNone(mgr2._startup_resume_task)
                        await asyncio.wait_for(mgr2._startup_resume_task, timeout=5.0)

                        # HV1 skipped, HV2 resumed at exact ls1_url, HV3 opened automatically!
                        self.assertNotIn("052205000701", opened_urls)
                        self.assertEqual(opened_urls.get("052205000702"), ls1_url)
                        self.assertIn("052205000703", opened_urls)
                        self.assertEqual(mgr2.open_tab_count(), 2)
                    finally:
                        await mgr2.stop()
        finally:
            shutil.rmtree(tmp_bare, ignore_errors=True)
            shutil.rmtree(tmp_src, ignore_errors=True)
            shutil.rmtree(tmp_dst, ignore_errors=True)

    async def test_watchdog_heals_crashed_expired_frozen_and_untimed_tabs_and_enlists_new_student(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_wd_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 4
            mgr.auto_rotate_enabled = True
            mgr.watchdog_frozen_timer_sec = 90.0
            mgr.watchdog_no_timer_reload_sec = 50.0
            mgr.watchdog_no_timer_rotate_sec = 100.0
            await mgr.apply_cccd_batch(
                [
                    ("HV Crash", "052205000801"),
                    ("HV Expired", "052205000802"),
                    ("HV Frozen", "052205000803"),
                    ("HV Untimed", "052205000804"),
                ],
                remove_empty_placeholders=True,
                auto_login=False,
            )
            panes = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            mgr._rotation_active = True
            mgr._rotation_participants = [p.account_id for p in panes]
            mgr._rotation_queue = []

            class _FakePage:
                def __init__(self, closed: bool = False) -> None:
                    self._closed = closed

                def is_closed(self) -> bool:
                    return self._closed

            reloads: list[str] = []
            relogins: list[str] = []

            for p in panes:
                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    _p.initialized = False
                    _p.background_sleep = False
                    _p.status = "sleeping"
                    return (True, "deep")

                async def _fake_nav(action: str, url: str = "", _p=p) -> bool:
                    if action == "reload":
                        reloads.append(_p.account_id)
                    return True

                async def _fake_login(cccd: str, _p=p) -> str:
                    relogins.append(_p.account_id)
                    _p.login_status = "logged_in"
                    _p.initialized = False
                    return "logged_in"

                async def _fake_sw(direction: str, _p=p) -> dict:
                    return {"clicked": False, "reason": "not_found"}

                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]
                p.navigate = _fake_nav  # type: ignore[method-assign]
                p.start_auto_login = _fake_login  # type: ignore[method-assign]
                p.switch_lesson = _fake_sw  # type: ignore[method-assign]

            now = 1000.0
            # 1. Crashed page
            panes[0].initialized = True
            panes[0]._ever_had_page = True
            panes[0].page = _FakePage(closed=True)  # type: ignore[assignment]
            panes[0].last_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-801"

            # 2. Mid-session /web/login redirect
            panes[1].initialized = True
            panes[1].page = _FakePage(closed=False)  # type: ignore[assignment]
            panes[1].current_url = "https://hoclythuyetlaixe.eco-tek.com.vn/web/login"
            panes[1].last_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-802"

            # 3. Frozen live timer (not paused)
            panes[2].initialized = True
            panes[2].page = _FakePage(closed=False)  # type: ignore[assignment]
            panes[2].login_status = "logged_in"
            panes[2].current_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-803"
            panes[2].lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 300, "total_sec": 600, "paused": False, "finished": False, "slide_key": "/slides/slide/bai-803"},
                now_mono=now,
            )

            # 4. Untimed stuck slide
            panes[3].initialized = True
            panes[3].page = _FakePage(closed=False)  # type: ignore[assignment]
            panes[3].login_status = "logged_in"
            panes[3].current_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-804"

            healed1 = await mgr._heal_stuck_open_tabs_unlocked(now)
            self.assertEqual(healed1, 2)  # crashed + expired cookie
            self.assertFalse(panes[0].initialized)
            self.assertEqual(panes[0].resume_lesson_url, "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-801")
            self.assertIn(panes[0].account_id, mgr._rotation_queue)
            self.assertIn(panes[1].account_id, relogins)
            self.assertIn(panes[1].account_id, mgr._rotation_queue)

            # After 55s: untimed reloads once
            await mgr._heal_stuck_open_tabs_unlocked(now + 55.0)
            self.assertIn(panes[3].account_id, reloads)

            # After 95s: frozen timer reloads once (while paused would NOT)
            await mgr._heal_stuck_open_tabs_unlocked(now + 95.0)
            self.assertIn(panes[2].account_id, reloads)

            # After 105s: untimed rotates out cleanly
            await mgr._heal_stuck_open_tabs_unlocked(now + 105.0)
            self.assertFalse(panes[3].initialized)
            self.assertIn(panes[3].account_id, mgr._rotation_completed_ids)

            # 5. Adding a new CCCD student while rotation is active auto-enlists them
            new_acc = mgr.add_account("HV New", "052205000805")
            new_pane = mgr._panes[new_acc.id]

            async def _fake_new_login(cccd: str) -> str:
                new_pane.login_status = "logged_in"
                new_pane.initialized = False
                return "logged_in"

            new_pane.start_auto_login = _fake_new_login  # type: ignore[method-assign]
            mgr.queue_auto_login_accounts([new_acc.id], auto_start_learning=True)
            self.assertIsNotNone(mgr._batch_login_task)
            await mgr._batch_login_task
            self.assertIn(new_acc.id, mgr._rotation_participants)
            self.assertIn(new_acc.id, mgr._rotation_queue)

            # 6. courses_catalog persists in checkpoint
            panes[2].course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [
                        {"title": "Môn 1", "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-801", "progress_pct": 25, "completed": False}
                    ],
                }
            )
            cp = mgr.export_learning_checkpoint()
            self.assertEqual(len(cp["auto_rotate"]["courses_catalog"]), 1)
            self.assertEqual(cp["auto_rotate"]["courses_catalog"][0]["title"], "Môn 1")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_remote_sync_digest_ignores_volatile_countdown_and_saved_at(self) -> None:
        from cloud.remote_sync import RemoteStateSync, compute_bundle_digest

        b1 = {
            "version": 1,
            "config": {"accounts": [{"id": "a1", "name": "HV 1", "cccd": "052205000901"}]},
            "sessions": {"acc_a1.json": {"cookies": [{"name": "sid", "value": "x"}]}},
            "rotation_state": {
                "version": 1,
                "saved_at": 1700000100,
                "auto_rotate": {"active": True, "queue_keys": ["c:052205000901"]},
                "students": {
                    "c:052205000901": {
                        "last_url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-901",
                        "in_progress": True,
                        "remaining_sec": 540,
                        "completed_lesson_paths": [],
                    }
                },
            },
        }
        b2 = json.loads(json.dumps(b1))
        b2["rotation_state"]["saved_at"] = 1700000999
        b2["rotation_state"]["students"]["c:052205000901"]["remaining_sec"] = 480

        self.assertEqual(compute_bundle_digest(b1), compute_bundle_digest(b2))
        # Must NOT mutate caller's bundle dicts
        self.assertEqual(b1["rotation_state"]["saved_at"], 1700000100)
        self.assertEqual(b1["rotation_state"]["students"]["c:052205000901"]["remaining_sec"], 540)

        # Meaningful progress change MUST change the digest
        b3 = json.loads(json.dumps(b2))
        b3["rotation_state"]["students"]["c:052205000901"]["completed_lesson_paths"].append(
            "/slides/slide/bai-901"
        )
        self.assertNotEqual(compute_bundle_digest(b1), compute_bundle_digest(b3))

        # End-to-end RemoteStateSync.push_if_changed skips volatile-only ticks and pushes real progress
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_digest_"))
        try:
            store = ConfigStore(tmp)
            store.sync_batch_cccd_accounts([("HV 901", "052205000901")], remove_empty_placeholders=True)
            (tmp / "rotation_state.json").write_text(
                json.dumps(b1["rotation_state"], ensure_ascii=False), encoding="utf-8"
            )
            rs = RemoteStateSync(
                tmp,
                github_token="ghp_fake",
                gist_id="gist_901",
                secret="sec_901",
                min_push_interval_sec=0.0,
            )
            pushes = {"n": 0}
            rs._http_patch_gist = lambda _c: pushes.__setitem__("n", pushes["n"] + 1)  # type: ignore[method-assign]
            rs.mark_dirty()
            r1 = await rs.push_if_changed(force=False)
            self.assertTrue(r1.get("pushed"))
            self.assertEqual(pushes["n"], 1)

            # Tick only saved_at + remaining_sec -> must skip as unchanged
            (tmp / "rotation_state.json").write_text(
                json.dumps(b2["rotation_state"], ensure_ascii=False), encoding="utf-8"
            )
            rs.mark_dirty()
            r2 = await rs.push_if_changed(force=False)
            self.assertTrue(r2.get("skipped"))
            self.assertEqual(r2.get("reason"), "unchanged")
            self.assertEqual(pushes["n"], 1)

            # Add completed lesson -> must push
            (tmp / "rotation_state.json").write_text(
                json.dumps(b3["rotation_state"], ensure_ascii=False), encoding="utf-8"
            )
            rs.mark_dirty()
            r3 = await rs.push_if_changed(force=False)
            self.assertTrue(r3.get("pushed"))
            self.assertEqual(pushes["n"], 2)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_self_keepalive_ping_gating_and_throttling(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_sp_"))
        try:
            with mock.patch.dict(
                "os.environ",
                {
                    "RENDER_EXTERNAL_URL": "https://example.onrender.com",
                    "ECOTEK_SELF_PING_INTERVAL_SEC": "120",
                    "ECOTEK_SELF_PING": "1",
                },
                clear=False,
            ):
                mgr = CloudSessionManager(tmp)
                called_urls: list[str] = []
                mgr._http_self_ping_sync = lambda u: (called_urls.append(u), 200)[1]  # type: ignore[method-assign]

                base = mgr._started_mono
                # Too early after startup
                mgr._rotation_active = True
                self.assertFalse(mgr.maybe_schedule_self_ping(now_mono=base + 10.0))

                # Idle (no active rotation, 0 open tabs, no batch login) -> skips
                mgr._rotation_active = False
                self.assertFalse(mgr.maybe_schedule_self_ping(now_mono=base + 150.0))
                self.assertEqual(called_urls, [])

                # Active rotation + interval elapsed -> schedules 1st ping
                mgr._rotation_active = True
                self.assertTrue(mgr.maybe_schedule_self_ping(now_mono=base + 150.0))
                self.assertIsNotNone(mgr._self_ping_task)
                await asyncio.wait_for(mgr._self_ping_task, timeout=5.0)
                self.assertEqual(called_urls, ["https://example.onrender.com/healthz"])

                # Within interval -> throttled
                self.assertFalse(mgr.maybe_schedule_self_ping(now_mono=base + 200.0))

                # After interval -> schedules 2nd ping
                self.assertTrue(mgr.maybe_schedule_self_ping(now_mono=base + 280.0))
                await asyncio.wait_for(mgr._self_ping_task, timeout=5.0)
                self.assertEqual(len(called_urls), 2)

                await mgr.stop()
                self.assertIsNone(mgr._self_ping_task)

            # ECOTEK_SELF_PING=0 disables self-ping completely
            with mock.patch.dict(
                "os.environ",
                {
                    "RENDER_EXTERNAL_URL": "https://example.onrender.com",
                    "ECOTEK_SELF_PING": "0",
                },
                clear=False,
            ):
                mgr_off = CloudSessionManager(tmp)
                mgr_off._rotation_active = True
                self.assertFalse(mgr_off.self_ping_enabled)
                self.assertFalse(mgr_off.maybe_schedule_self_ping(now_mono=mgr_off._started_mono + 500.0))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_watchdog_recovers_403_onto_own_course_and_reload_does_not_reset_timer(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_403_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 3
            mgr.auto_rotate_enabled = True
            await mgr.apply_cccd_batch(
                [
                    ("HV Recover", "052205000951"),
                    ("HV Stuck403", "052205000952"),
                ],
                remove_empty_placeholders=True,
                auto_login=False,
            )
            p_rec, p_stuck = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            mgr._rotation_active = True
            mgr._rotation_target_title = "[TT14] Pháp luật giao thông đường bộ"
            mgr._rotation_participants = [p_rec.account_id, p_stuck.account_id]
            mgr._rotation_queue = []

            class _FakePage403:
                def __init__(self, url: str, title: str) -> None:
                    self.url = url
                    self._title = title

                def is_closed(self) -> bool:
                    return False

                async def reload(self, **_kw) -> None:
                    return None

                async def goto(self, url: str, **_kw) -> None:
                    self.url = url

                async def title(self) -> str:
                    return self._title

            # 1. navigate("reload") must NOT reset _no_timer_since_mono / _no_timer_reloaded
            p_rec.initialized = True
            p_rec.page = _FakePage403(
                "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/foreign-1",
                "403 | EcoTek",
            )  # type: ignore[assignment]
            p_rec.current_url = p_rec.page.url
            p_rec.page_title = "403 | EcoTek"
            p_rec._no_timer_since_mono = 500.0
            p_rec._no_timer_reloaded = True
            p_rec._refresh_meta_and_timer = mock.AsyncMock()  # type: ignore[method-assign]
            await p_rec.navigate("reload")
            self.assertEqual(p_rec._no_timer_since_mono, 500.0)
            self.assertTrue(p_rec._no_timer_reloaded)

            # navigate("goto", ...) MUST reset them
            await p_rec.navigate("goto", "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/own-1")
            self.assertIsNone(p_rec._no_timer_since_mono)
            self.assertFalse(p_rec._no_timer_reloaded)

            # 2. Watchdog Check 2.5 recovers p_rec from 403 | EcoTek onto its own enrolled course
            bad_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/foreign-1"
            own_course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/pl-gtdb-own-2"
            own_lesson_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-dau-tien-1"
            p_rec.current_url = bad_url
            p_rec.page_title = "403 | EcoTek"
            p_rec.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [{"title": "Foreign Course", "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/foreign"}],
                }
            )
            calls: list[str] = []

            async def _rec_refresh() -> dict:
                calls.append("refresh")
                p_rec.course_list.update_from_payload(
                    {
                        "status": "ready",
                        "logged_in": True,
                        "courses": [
                            {
                                "title": "[TT14] Pháp luật giao thông đường bộ",
                                "url": own_course_url,
                                "progress_pct": 0,
                                "completed": False,
                            }
                        ],
                    }
                )
                return {"ok": True, "count": 1, "logged_in": True}

            async def _rec_select(url: str, title: str = "", enter_first_lesson: bool = True) -> bool:
                calls.append(f"select:{url}")
                p_rec.current_url = own_lesson_url
                p_rec.last_url = own_lesson_url
                p_rec.page_title = "1.1.1. Bài đầu tiên | EcoTek"
                return True

            p_rec.refresh_courses = _rec_refresh  # type: ignore[method-assign]
            p_rec.select_course = _rec_select  # type: ignore[method-assign]

            # 3. p_stuck stays on 403 | EcoTek even after recovery -> must deep-sleep and rotate out cleanly
            p_stuck.initialized = True
            p_stuck.page = _FakePage403(bad_url, "403 | EcoTek")  # type: ignore[assignment]
            p_stuck.current_url = bad_url
            p_stuck.last_url = bad_url
            p_stuck.page_title = "403 | EcoTek"

            async def _stuck_refresh() -> dict:
                p_stuck.course_list.logged_in = True
                p_stuck.course_list.courses = []
                return {"ok": True, "count": 0, "logged_in": True}

            async def _stuck_sleep(mode: str = "auto", close_browser_if_idle: bool = True) -> tuple[bool, str]:
                p_stuck.initialized = False
                p_stuck.background_sleep = False
                p_stuck.status = "sleeping"
                return (True, "deep")

            p_stuck.refresh_courses = _stuck_refresh  # type: ignore[method-assign]
            p_stuck.sleep_tab = _stuck_sleep  # type: ignore[method-assign]

            healed1 = await mgr._heal_stuck_open_tabs_unlocked(1000.0)
            self.assertEqual(healed1, 1)  # p_rec recovered immediately
            self.assertEqual(calls, ["refresh", f"select:{own_course_url}"])
            self.assertEqual(p_rec.current_url, own_lesson_url)
            self.assertEqual(p_rec.page_title, "1.1.1. Bài đầu tiên | EcoTek")

            # Second tick: p_stuck already retried once -> deep-sleeps cleanly without recording 403 URL as completed
            healed2 = await mgr._heal_stuck_open_tabs_unlocked(1002.0)
            self.assertEqual(healed2, 1)
            self.assertFalse(p_stuck.initialized)
            self.assertIn(p_stuck.account_id, mgr._rotation_completed_ids)
            self.assertNotIn("/slides/slide/foreign-1", p_stuck.completed_lesson_paths)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_shared_lessons_strip_completed_flags_so_other_students_start_from_lesson_1(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_iso_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 3
            await mgr.apply_cccd_batch(
                [
                    ("HV 1", "052205000961"),
                    ("HV 2", "052205000962"),
                ],
                remove_empty_placeholders=True,
                auto_login=False,
            )
            p1, p2 = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-tt14-1"
            ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
            ls2 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-102"
            ls3 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/600-cau-hoi-103"

            for p in (p1, p2):
                p.initialized = True
                p.login_status = "logged_in"
                p.current_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1"
                p.last_url = p.current_url
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text('{"cookies":[{"name":"sid","value":"ok"}]}', encoding="utf-8")

            p1.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [
                        {
                            "title": "Môn 1",
                            "url": course_url,
                            "progress_pct": 66,
                            "completed": False,
                            "first_lesson_url": ls1,
                            "lessons": [
                                {"title": "Bài 1", "url": ls1, "completed": True},
                                {"title": "Bài 2", "url": ls2, "completed": True},
                                {"title": "600 câu hỏi", "url": ls3, "completed": False},
                            ],
                        }
                    ],
                }
            )
            p2.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [
                        {
                            "title": "Môn 1",
                            "url": course_url,
                            "progress_pct": 0,
                            "completed": False,
                        }
                    ],
                }
            )

            navigated: dict[str, str] = {}

            for p in (p1, p2):
                async def _fake_nav(action: str, url: str = "", _p=p) -> bool:
                    navigated[_p.account_name] = url
                    _p.current_url = url
                    _p.last_url = url
                    return True

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        return (True, "background")
                    _p.initialized = False
                    return (True, "deep")

                p.navigate = _fake_nav  # type: ignore[method-assign]
                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]

            res = await mgr.select_course("all", course_url, "Môn 1", apply_all=True, enter_first_lesson=True)
            self.assertTrue(res["ok"])
            # HV 2 (fresh student) must enter Lesson 1, NOT Lesson 3 ("600 câu hỏi")!
            self.assertEqual(navigated.get("HV 2"), ls1)
            self.assertEqual(p2.completed_lesson_paths, set())
            self.assertTrue(all(not ls.completed for ls in p2.course_list.courses[0].lessons))

            # Checkpoint shared courses_catalog must not carry per-student progress/completed flags
            cp = mgr.export_learning_checkpoint()
            cat = cp["auto_rotate"]["courses_catalog"]
            self.assertEqual(len(cat), 1)
            self.assertIsNone(cat[0]["progress_pct"])
            self.assertFalse(cat[0]["completed"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_pipelined_next_round_keeps_3_tabs_saturated_and_does_not_skip_straggler(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_pipe_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 3
            mgr.auto_rotate_enabled = True
            mgr.auto_rotate_next_lesson = True
            mgr.auto_rotate_next_course = False
            mgr.auto_rotate_finish_grace_sec = 0.0
            await mgr.apply_cccd_batch(
                [
                    ("HV 1", "052205001001"),
                    ("HV 2", "052205001002"),
                    ("HV 3", "052205001003"),
                    ("HV 4", "052205001004"),
                ],
                remove_empty_placeholders=True,
                auto_login=False,
            )
            panes = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            mgr.store.set_active_account(panes[0].account_id, save=False)

            course_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-pipe-1"
            ls1_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/pipe-bai-1-101"
            ls2_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/pipe-bai-2-102"
            lesson_by_id = {p.account_id: 0 for p in panes}

            class _FakePage:
                def is_closed(self) -> bool:
                    return False

            for p in panes:
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text('{"cookies":[{"name":"sid","value":"ok"}]}', encoding="utf-8")
                p.login_status = "logged_in"
                p.course_list.update_from_payload(
                    {
                        "status": "ready",
                        "logged_in": True,
                        "courses": [
                            {
                                "title": "Môn Pipe",
                                "url": course_url,
                                "first_lesson_url": ls1_url,
                                "lessons": [
                                    {"title": "Bài 1", "url": ls1_url, "completed": False},
                                    {"title": "Bài 2", "url": ls2_url, "completed": False},
                                ],
                            }
                        ],
                    }
                )

                async def _fake_nav(action: str, url: str = "", _p=p) -> bool:
                    lesson_by_id[_p.account_id] = 1
                    _p.initialized = True
                    _p.page = _FakePage()  # type: ignore[assignment]
                    _p.background_sleep = False
                    _p.current_url = url or ls1_url
                    _p.last_url = _p.current_url
                    _p.lesson_timer.update_from_probe(
                        {
                            "found": True,
                            "source": "ect_countdown",
                            "remaining_sec": 900,
                            "total_sec": 900,
                            "paused": False,
                            "finished": False,
                            "slide_key": "/slides/slide/pipe-bai-1-101",
                        },
                        now_mono=100.0,
                    )
                    return True

                async def _fake_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True, _p=p) -> tuple[bool, str]:
                    _p.initialized = True
                    _p.page = _FakePage()  # type: ignore[assignment]
                    _p.background_sleep = False
                    cur = initial_url or (ls1_url if lesson_by_id[_p.account_id] <= 1 else ls2_url)
                    _p.current_url = cur
                    _p.last_url = cur
                    return (True, "")

                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        return (True, "background")
                    _p.initialized = False
                    _p.background_sleep = False
                    return (True, "deep")

                async def _fake_switch(direction: str, _p=p) -> dict:
                    if lesson_by_id[_p.account_id] < 2:
                        lesson_by_id[_p.account_id] = 2
                        _p.current_url = ls2_url
                        _p.last_url = ls2_url
                        return {"ok": True, "clicked": True, "reason": "ok", "label": "Bài tiếp", "direction": direction}
                    return {"ok": False, "clicked": False, "reason": "not_found", "label": "", "direction": direction}

                async def _fake_wait(prev_url: str, _p=p) -> None:
                    _p.lesson_timer.update_from_probe(
                        {
                            "found": True,
                            "source": "ect_countdown",
                            "remaining_sec": 900,
                            "total_sec": 900,
                            "paused": False,
                            "finished": False,
                            "slide_key": "/slides/slide/pipe-bai-2-102",
                        },
                        now_mono=200.0,
                    )

                p.navigate = _fake_nav  # type: ignore[method-assign]
                p.ensure_initialized = _fake_ensure  # type: ignore[method-assign]
                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]
                p.switch_lesson = _fake_switch  # type: ignore[method-assign]
                p._wait_after_lesson_switch = _fake_wait  # type: ignore[method-assign]

            # Start Round 1: HV1, HV2, HV3 open on Lesson 1; HV4 queued
            res = await mgr.select_course("all", course_url, "Môn Pipe", apply_all=True, enter_first_lesson=True)
            self.assertTrue(res["ok"])
            self.assertEqual(mgr.open_tab_count(), 3)
            self.assertEqual(mgr.get_rotation_state()["round"], 1)

            # Finish HV1 & HV2 on Lesson 1 while HV3 stays open on Lesson 1
            now1 = 300.0
            for p in (panes[0], panes[1]):
                p.lesson_timer.update_from_probe(
                    {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/pipe-bai-1-101"},
                    now_mono=now1,
                )
            st1 = await mgr.run_auto_rotation_step(now_mono=now1 + 1.0)
            # HV4 rotated in on Lesson 1, AND Phase B.5 immediately pipelined Round 2 opening HV1 on Lesson 2!
            self.assertTrue(st1["advanced_round"])
            self.assertEqual(st1["round"], 2)
            self.assertEqual(mgr.open_tab_count(), 3)
            self.assertTrue(panes[0].initialized)
            self.assertEqual(lesson_by_id[panes[0].account_id], 2)  # HV1 jumped straight into Lesson 2
            self.assertTrue(panes[2].initialized)
            self.assertEqual(lesson_by_id[panes[2].account_id], 1)  # HV3 still finishing Lesson 1
            self.assertTrue(panes[3].initialized)
            self.assertEqual(lesson_by_id[panes[3].account_id], 1)  # HV4 still finishing Lesson 1
            self.assertEqual(mgr._rotation_prev_round_ids, {panes[2].account_id, panes[3].account_id})
            self.assertEqual(mgr._rotation_queue, [panes[1].account_id])  # HV2 queued for Lesson 2

            # Checkpoint preserves prev_round_keys
            cp = mgr.export_learning_checkpoint()
            self.assertEqual(len(cp["auto_rotate"]["prev_round_keys"]), 2)

            # Finish HV3 (straggler from Lesson 1): must queue for Lesson 2, NOT be marked completed for Round 2!
            now2 = 400.0
            panes[2].lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/pipe-bai-1-101"},
                now_mono=now2,
            )
            await mgr.run_auto_rotation_step(now_mono=now2 + 1.0)
            self.assertNotIn(panes[2].account_id, mgr._rotation_completed_ids)
            self.assertIn(panes[2].account_id, mgr._rotation_queue)
            self.assertTrue(panes[1].initialized)
            self.assertEqual(lesson_by_id[panes[1].account_id], 2)  # HV2 opened on Lesson 2
            self.assertEqual(mgr.open_tab_count(), 3)

            # Finish HV4 (straggler from Lesson 1): HV3 opens on Lesson 2, HV4 queues for Lesson 2
            now3 = 500.0
            panes[3].lesson_timer.update_from_probe(
                {"found": True, "source": "ect_countdown", "remaining_sec": 0, "total_sec": 300, "paused": False, "finished": True, "slide_key": "/slides/slide/pipe-bai-1-101"},
                now_mono=now3,
            )
            await mgr.run_auto_rotation_step(now_mono=now3 + 1.0)
            self.assertNotIn(panes[3].account_id, mgr._rotation_completed_ids)
            self.assertIn(panes[3].account_id, mgr._rotation_queue)
            self.assertTrue(panes[2].initialized)
            self.assertEqual(lesson_by_id[panes[2].account_id], 2)  # HV3 opened on Lesson 2
            self.assertEqual(mgr.open_tab_count(), 3)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_per_student_progress_sync_loop_until_100_complete_and_independent_course_switch(self) -> None:
        from cloud.cloud_ui import render_cloud_html

        html_out = render_cloud_html("tok_test")
        for marker in ("modeProgress", "progressView", "btnSyncAllProgress", "progressStudentsList"):
            self.assertIn(marker, html_out)

        tmp = Path(tempfile.mkdtemp(prefix="ecotek_pct_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 3
            mgr.auto_rotate_enabled = True
            mgr.auto_rotate_next_lesson = True
            mgr.auto_rotate_next_course = True
            await mgr.apply_cccd_batch(
                [
                    ("HV 1", "052205001101"),
                    ("HV 2", "052205001102"),
                ],
                remove_empty_placeholders=True,
                auto_login=False,
            )
            p1, p2 = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            c1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-1-10"
            c2 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-2-20"
            c1_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c1-bai-1"
            c1_ls2 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c1-bai-2"
            c2_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/c2-bai-1"

            for p in (p1, p2):
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text('{"cookies":[{"name":"sid","value":"ok"}]}', encoding="utf-8")
                p.login_status = "logged_in"

            # Case 1: HV 1 reaches end of Course 1 at 75% (<100%) -> loops back to incomplete lesson c1_ls1
            p1.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "current_course_url": c1,
                    "current_course_title": "Môn 1",
                    "courses": [
                        {
                            "title": "Môn 1",
                            "url": c1,
                            "progress_pct": 75,
                            "completed": False,
                            "lessons": [
                                {"title": "Bài 1", "url": c1_ls1, "completed": False},
                                {"title": "Bài 2", "url": c1_ls2, "completed": True},
                            ],
                        },
                        {"title": "Môn 2", "url": c2, "progress_pct": 0, "completed": False},
                    ],
                }
            )
            p2.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "current_course_url": c1,
                    "current_course_title": "Môn 1",
                    "courses": [
                        {"title": "Môn 1", "url": c1, "progress_pct": 30, "completed": False},
                        {"title": "Môn 2", "url": c2, "progress_pct": 0, "completed": False},
                    ],
                }
            )

            navs: list[tuple[str, str]] = []

            async def _p1_http_sync() -> dict:
                return {"ok": True, "logged_in": True, "count": len(p1.course_list.courses)}

            async def _p1_fetch_lessons(url: str) -> dict:
                return {
                    "ok": True,
                    "lessons": [
                        {"title": "Bài 1", "url": c1_ls1, "completed": False},
                        {"title": "Bài 2", "url": c1_ls2, "completed": True},
                    ],
                }

            async def _p1_nav(action: str, url: str = "") -> bool:
                navs.append(("nav", url))
                p1.current_url = url
                p1.last_url = url
                return True

            async def _p1_sel(url: str, title: str = "", enter_first_lesson: bool = True) -> bool:
                navs.append(("sel", url))
                p1.current_url = c2_ls1 if url == c2 else url
                p1.last_url = p1.current_url
                p1.course_list.current_course_url = url
                p1.course_list.current_course_title = title
                return True

            p1.sync_courses_via_http = _p1_http_sync  # type: ignore[method-assign]
            p1.fetch_course_lessons = _p1_fetch_lessons  # type: ignore[method-assign]
            p1.navigate = _p1_nav  # type: ignore[method-assign]
            p1.select_course = _p1_sel  # type: ignore[method-assign]
            p1.completed_lesson_paths.add("/slides/slide/c1-bai-1")

            r_loop = await mgr._verify_and_advance_student_course_unlocked(p1, 100.0)
            self.assertEqual(r_loop, "looped_incomplete")
            self.assertEqual(navs[-1], ("nav", c1_ls1))
            self.assertNotIn("/slides/slide/c1-bai-1", p1.completed_lesson_paths)

            # Case 2: HV 1 reaches 100% Complete on Course 1 (while HV 2 stays at 30%) -> HV 1 independently jumps to Course 2!
            p1.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "current_course_url": c1,
                    "current_course_title": "Môn 1",
                    "courses": [
                        {"title": "Môn 1", "url": c1, "progress_pct": 100, "completed": True},
                        {"title": "Môn 2", "url": c2, "progress_pct": 0, "completed": False},
                    ],
                }
            )
            r_adv = await mgr._verify_and_advance_student_course_unlocked(p1, 200.0)
            self.assertEqual(r_adv, "advanced_course")
            self.assertEqual(navs[-1], ("sel", c2))
            self.assertIn("/slides/mon-1-10", p1.completed_course_paths)
            # HV 2 MUST stay untouched at 30% on Course 1!
            self.assertNotIn("/slides/mon-1-10", p2.completed_course_paths)
            self.assertEqual(p2.course_list.courses[0].progress_pct, 30)

            # Case 3: Checkpoint preserves each student's independent courses_progress
            cp = mgr.export_learning_checkpoint()
            mgr2 = CloudSessionManager(Path(tempfile.mkdtemp(prefix="ecotek_pct_dst_")))
            try:
                await mgr2.apply_cccd_batch(
                    [("HV 1", "052205001101"), ("HV 2", "052205001102")],
                    remove_empty_placeholders=True,
                    auto_login=False,
                )
                mgr2.restore_learning_checkpoint(cp, resume_after_login=False)
                q1, q2 = [mgr2._panes[acc.id] for acc in mgr2.store.accounts]
                self.assertEqual(q1.course_list.courses[0].progress_pct, 100)
                self.assertTrue(q1.course_list.courses[0].completed)
                self.assertEqual(q2.course_list.courses[0].progress_pct, 30)
                self.assertFalse(q2.course_list.courses[0].completed)
            finally:
                shutil.rmtree(mgr2.data_dir, ignore_errors=True)

            # Case 4: Matrix API + HTTP endpoints
            mat = mgr.get_progress_matrix()
            self.assertEqual(len(mat["students"]), 2)
            self.assertEqual(mat["students"][0]["completed_courses"], 1)
            self.assertEqual(mat["students"][1]["completed_courses"], 0)

            # Case 5: Real sync_courses_via_http receiving logged_out clears stale public demo courses
            p_guest = mgr._panes[mgr.store.accounts[1].id]
            p_guest.course_list.update_from_payload(
                {
                    "status": "ready",
                    "logged_in": True,
                    "courses": [{"title": "Mô Phỏng", "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mo-phong-1"}],
                }
            )
            p_guest._http_fetch_courses_sync = lambda _hdr: (False, [])  # type: ignore[method-assign]
            res_g = await CloudBrowserPane.sync_courses_via_http(p_guest)
            self.assertFalse(res_g["ok"])
            self.assertEqual(res_g["error"], "logged_out")
            self.assertFalse(p_guest.course_list.logged_in)
            self.assertEqual(p_guest.course_list.courses, [])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_student_with_stale_tag_url_or_different_course_set_enters_own_course_in_switch_lesson(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_stale_tag_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = False
            mgr.max_open_tabs = 3
            mgr.auto_rotate_enabled = True
            mgr.auto_rotate_next_lesson = True
            mgr.auto_rotate_next_course = True
            await mgr.apply_cccd_batch(
                [
                    ("HV 1", "052205001201"),
                    ("PHAMVANACH", "052205001202"),
                    ("HV Foreign403", "052205001203"),
                ],
                remove_empty_placeholders=True,
                auto_login=False,
            )
            p_hv1, p_ach, p_403 = [mgr._panes[acc.id] for acc in mgr.store.accounts]
            tt14_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/tt14-pl-1"
            tt14_ls2 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/tt14-bai-2-102"
            hangc_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/hang-c-pl-99"
            hangc_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/hang-c-bai-1-901"
            stale_tag_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all/tag/co-ban-1?my=1"
            foreign_slide = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/foreign-403-slide-55"
            own_403_course = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/own-course-403-77"
            own_403_ls1 = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/own-403-bai-1-771"

            for p in (p_hv1, p_ach, p_403):
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text('{"cookies":[{"name":"sid","value":"ok"}]}', encoding="utf-8")
                p.login_status = "logged_in"

            checkpoint = {
                "version": 1,
                "saved_at": 1700001000,
                "auto_rotate": {
                    "enabled": True,
                    "auto_next_lesson": True,
                    "auto_next_course": True,
                    "active": True,
                    "action": "switch_lesson",
                    "direction": "next",
                    "round": 4,
                    "course_index": 1,
                    "current_course_url": tt14_url,
                    "current_course_title": "[TT14] Pháp luật",
                    "target_url": "",
                    "target_title": "",
                    "participant_keys": ["c:052205001201", "c:052205001202", "c:052205001203"],
                    "queue_keys": ["c:052205001203"],
                    "completed_keys": ["c:052205001202"],
                },
                "students": {
                    "c:052205001201": {
                        "last_url": tt14_ls2,
                        "current_course_url": tt14_url,
                        "current_course_title": "[TT14] Pháp luật",
                        "in_progress": True,
                        "completed_lesson_paths": ["/slides/slide/tt14-bai-1-101"],
                        "courses_progress": [
                            {"title": "[TT14] Pháp luật", "url": tt14_url, "progress_pct": 8, "completed": False}
                        ],
                    },
                    "c:052205001202": {
                        "last_url": stale_tag_url,
                        "current_course_url": stale_tag_url,
                        "current_course_title": "Cơ bản",
                        "in_progress": False,
                        "completed_lesson_paths": [],
                        "courses_progress": [
                            {"title": "[Hạng C] Pháp luật", "url": hangc_url, "progress_pct": None, "completed": False}
                        ],
                    },
                    "c:052205001203": {
                        "last_url": foreign_slide,
                        "current_course_url": tt14_url,
                        "current_course_title": "[TT14] Pháp luật",
                        "in_progress": False,
                        "completed_lesson_paths": [],
                        "courses_progress": [
                            {"title": "Môn riêng 403", "url": own_403_course, "progress_pct": 0, "completed": False}
                        ],
                    },
                },
            }

            res = mgr.restore_learning_checkpoint(checkpoint, resume_after_login=False)
            self.assertTrue(res["ok"])
            # Stale /tag/ URLs must be rejected on restore
            self.assertEqual(p_ach.last_url, "")
            self.assertEqual(p_ach.course_list.current_course_url, "")
            # Catch-up priority puts 0% behind PHAMVANACH right behind active mid-lesson HV 1
            self.assertEqual(
                mgr._rotation_queue[0],
                p_hv1.account_id,
            )
            self.assertEqual(
                mgr._rotation_queue[1],
                p_ach.account_id,
            )
            self.assertNotIn(p_ach.account_id, mgr._rotation_completed_ids)

            class _FakePage:
                def is_closed(self) -> bool:
                    return False

            # Mock HV 1 resuming tt14_ls2
            async def _hv1_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True) -> tuple[bool, str]:
                p_hv1.initialized = True
                p_hv1.page = _FakePage()  # type: ignore[assignment]
                p_hv1.current_url = initial_url or tt14_ls2
                p_hv1.last_url = p_hv1.current_url
                p_hv1.page_title = "Bài 2 | EcoTek"
                return (True, "")

            p_hv1.ensure_initialized = _hv1_ensure  # type: ignore[method-assign]

            # Mock PHAMVANACH entering own course [Hạng C] Pháp luật
            ach_selected: list[str] = []

            async def _ach_select(url: str, title: str = "", enter_first_lesson: bool = True) -> bool:
                ach_selected.append(url)
                p_ach.initialized = True
                p_ach.page = _FakePage()  # type: ignore[assignment]
                p_ach.current_url = hangc_ls1
                p_ach.last_url = hangc_ls1
                p_ach.page_title = "Bài 1 Hạng C | EcoTek"
                p_ach.course_list.current_course_url = url
                p_ach.course_list.current_course_title = title
                return True

            p_ach.select_course = _ach_select  # type: ignore[method-assign]

            # Mock HV Foreign403 hitting 403 | EcoTek during switch_lesson and recovering onto own_403_course
            f403_selected: list[str] = []

            async def _f403_ensure(initial_url: str | None = None, auto_sleep_idle: bool = True) -> tuple[bool, str]:
                p_403.initialized = True
                p_403.page = _FakePage()  # type: ignore[assignment]
                p_403.current_url = initial_url or foreign_slide
                p_403.last_url = p_403.current_url
                p_403.page_title = "403 | EcoTek"
                return (True, "")

            async def _f403_refresh() -> dict:
                p_403.course_list.update_from_payload(
                    {
                        "status": "ready",
                        "logged_in": True,
                        "courses": [{"title": "Môn riêng 403", "url": own_403_course, "progress_pct": 0, "completed": False}],
                    }
                )
                return {"ok": True, "count": 1, "logged_in": True}

            async def _f403_select(url: str, title: str = "", enter_first_lesson: bool = True) -> bool:
                f403_selected.append(url)
                p_403.current_url = own_403_ls1
                p_403.last_url = own_403_ls1
                p_403.page_title = "Bài 1 Môn riêng | EcoTek"
                p_403.course_list.current_course_url = url
                p_403.course_list.current_course_title = title
                return True

            async def _fail_if_switch_called(_dir: str) -> dict:
                raise AssertionError("switch_lesson must NOT be called on a 403 page!")

            p_403.ensure_initialized = _f403_ensure  # type: ignore[method-assign]
            p_403.refresh_courses = _f403_refresh  # type: ignore[method-assign]
            p_403.select_course = _f403_select  # type: ignore[method-assign]
            p_403.switch_lesson = _fail_if_switch_called  # type: ignore[method-assign]

            for p in (p_hv1, p_ach, p_403):
                async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True, _p=p) -> tuple[bool, str]:
                    if mode == "background":
                        _p.background_sleep = True
                        return (True, "background")
                    _p.initialized = False
                    return (True, "deep")

                p.sleep_tab = _fake_sleep  # type: ignore[method-assign]

            step = await mgr.run_auto_rotation_step(now_mono=500.0)
            self.assertEqual(step["rotated_in"], 3)
            self.assertEqual(p_hv1.current_url, tt14_ls2)
            self.assertEqual(ach_selected, [hangc_url])
            self.assertEqual(p_ach.current_url, hangc_ls1)
            self.assertEqual(f403_selected, [own_403_course])
            self.assertEqual(p_403.current_url, own_403_ls1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_render_healthz_liveness_and_bg_loop_respawn(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_health_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.health_stale_threshold_sec = 30.0
            # Keep background loop alive in uvicorn's loop without touching it across loops
            app = create_app(data_dir=tmp, access_token="tok_hz_live", manager=mgr)
            port = _free_port()
            cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
            srv = uvicorn.Server(cfg)
            th = threading.Thread(target=srv.run, daemon=True)
            th.start()
            try:
                base = f"http://127.0.0.1:{port}"
                # Wait for server to bind and start mgr._bg_task
                for _ in range(40):
                    try:
                        with urllib.request.urlopen(f"{base}/healthz", timeout=1) as r:
                            if r.status == 200:
                                break
                    except Exception:
                        time.sleep(0.05)

                # Make the live background loop heartbeat appear stale
                self.assertIsNotNone(mgr._bg_task)
                self.assertFalse(mgr._bg_task.done())
                mgr._last_bg_heartbeat_mono = time.monotonic() - 120.0

                # GET /healthz must return 503 bg_loop_stale
                with self.assertRaises(urllib.error.HTTPError) as ctx_get:
                    urllib.request.urlopen(f"{base}/healthz", timeout=2)
                self.assertEqual(ctx_get.exception.code, 503)
                body_stale = json.loads(ctx_get.exception.read().decode("utf-8"))
                self.assertFalse(body_stale["ok"])
                self.assertEqual(body_stale["status"], "bg_loop_stale")

                # HEAD /healthz must also return 503
                head_req = urllib.request.Request(f"{base}/healthz", method="HEAD")
                with self.assertRaises(urllib.error.HTTPError) as ctx_head:
                    urllib.request.urlopen(head_req, timeout=2)
                self.assertEqual(ctx_head.exception.code, 503)

                # Fresh heartbeat returns 200 ok
                mgr._last_bg_heartbeat_mono = time.monotonic()
                with urllib.request.urlopen(f"{base}/healthz", timeout=2) as r:
                    self.assertEqual(r.status, 200)
                    body_ok = json.loads(r.read().decode("utf-8"))
                    self.assertTrue(body_ok["ok"])
                    self.assertEqual(body_ok["status"], "ok")
            finally:
                srv.should_exit = True
                th.join(timeout=5.0)

            # Dead _bg_task while not stopped must auto-respawn
            done_task = asyncio.create_task(asyncio.sleep(0))
            await done_task
            mgr._bg_task = done_task
            mgr._stop_event.clear()
            res = mgr.check_health()
            self.assertTrue(res["ok"])
            self.assertEqual(res["status"], "bg_loop_respawned")
            self.assertIsNot(mgr._bg_task, done_task)
            self.assertFalse(mgr._bg_task.done())
            mgr._stop_event.set()
            mgr._bg_task.cancel()
            try:
                await mgr._bg_task
            except asyncio.CancelledError:
                pass
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_ocr_payload_size_guard_returns_413(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_ocr_cap_"))
        try:
            mgr = _FakeCloudManager(tmp)
            app = create_app(data_dir=tmp, access_token="tok_ocr_cap", manager=mgr)
            port = _free_port()
            cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
            srv = uvicorn.Server(cfg)
            th = threading.Thread(target=srv.run, daemon=True)
            th.start()
            try:
                base = f"http://127.0.0.1:{port}"
                for _ in range(40):
                    try:
                        with urllib.request.urlopen(f"{base}/healthz", timeout=1):
                            break
                    except Exception:
                        time.sleep(0.05)

                oversized = json.dumps({"images": [{"name": "a.jpg", "data_b64": "A" * 2500}]}).encode("utf-8")
                req = urllib.request.Request(
                    f"{base}/api/cccd/scan",
                    data=oversized,
                    headers={
                        "Content-Type": "application/json",
                        "X-Auth-Token": "tok_ocr_cap",
                    },
                    method="POST",
                )
                with mock.patch.dict("os.environ", {"ECOTEK_MAX_OCR_BODY_BYTES": "1024"}, clear=False):
                    with self.assertRaises(urllib.error.HTTPError) as ctx_err:
                        urllib.request.urlopen(req, timeout=3)
                self.assertEqual(ctx_err.exception.code, 413)
                payload = json.loads(ctx_err.exception.read().decode("utf-8"))
                self.assertFalse(payload["ok"])
                self.assertEqual(payload["error"], "payload_too_large")
            finally:
                srv.should_exit = True
                th.join(timeout=5.0)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_wedged_renderer_timeout_resets_context_and_requeues(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_wedge_"))
        try:
            mgr = CloudSessionManager(tmp)
            acc = mgr.store.accounts[0]
            pane = mgr._panes[acc.id]
            slide_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-5-505"
            closed = {"count": 0}

            class _FakeCtx:
                async def close(self) -> None:
                    closed["count"] += 1

            class _FakePage:
                url = slide_url

                def is_closed(self) -> bool:
                    return False

                async def title(self) -> str:
                    return "Bài 5 | EcoTek"

                async def evaluate(self, _script: str, *_args):
                    raise asyncio.TimeoutError("simulated hung renderer")

            pane.initialized = True
            pane.context = _FakeCtx()  # type: ignore[assignment]
            pane.page = _FakePage()  # type: ignore[assignment]
            pane.current_url = slide_url
            pane.last_url = slide_url
            mgr._rotation_active = True
            mgr._rotation_queue = []

            # First 2 timeouts keep context open
            await pane._refresh_meta_and_timer_unlocked()
            self.assertTrue(pane.initialized)
            self.assertEqual(pane._consecutive_eval_timeouts, 1)
            await pane._refresh_meta_and_timer_unlocked()
            self.assertTrue(pane.initialized)
            self.assertEqual(pane._consecutive_eval_timeouts, 2)

            # 3rd timeout resets context, saves resume_lesson_url, and prepends to queue
            await pane._refresh_meta_and_timer_unlocked()
            self.assertFalse(pane.initialized)
            self.assertEqual(closed["count"], 1)
            self.assertEqual(pane.resume_lesson_url, slide_url)
            self.assertTrue(pane._ever_had_page)
            self.assertEqual(mgr._rotation_queue[0], acc.id)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_garbage_collector_and_write_deduplication(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_gc_"))
        try:
            mgr = CloudSessionManager(tmp)
            acc = mgr.store.accounts[0]
            pane = mgr._panes[acc.id]

            active_file = pane.state_file
            active_file.parent.mkdir(parents=True, exist_ok=True)
            active_file.write_text('{"cookies":[]}', encoding="utf-8")

            orphan_file = mgr.sessions_dir / "acc_ghost999.json"
            orphan_file.write_text('{"cookies":[]}', encoding="utf-8")
            stale_sess_tmp = mgr.sessions_dir / "acc_x.json.tmp"
            stale_sess_tmp.write_text("partial", encoding="utf-8")
            stale_data_tmp = mgr.data_dir / "rotation_state.tmp"
            stale_data_tmp.write_text("partial", encoding="utf-8")

            stale_ocr_dir = Path(tempfile.mkdtemp(prefix="ecotek_ocr_testgc_"))
            old_ts = time.time() - 3600.0
            os.utime(orphan_file, (old_ts, old_ts))
            os.utime(stale_sess_tmp, (old_ts, old_ts))
            os.utime(stale_data_tmp, (old_ts, old_ts))
            os.utime(stale_ocr_dir, (old_ts, old_ts))

            mgr._rotation_retry_counts["ghost_acc"] = 1
            mgr._rotation_retry_counts[acc.id] = 1
            mgr._batch_login_retried.add("ghost_acc")
            mgr._course_recheck_counts[("ghost_acc", "/slides/c1")] = 2
            mgr._course_recheck_counts[(acc.id, "/slides/c1")] = 1

            try:
                stats = mgr.cleanup_runtime_garbage(max_temp_age_sec=1800.0)
                self.assertEqual(stats["orphan_sessions"], 1)
                self.assertGreaterEqual(stats["stale_temp"], 3)
                self.assertEqual(stats["stale_keys"], 3)
                self.assertTrue(active_file.exists())
                self.assertFalse(orphan_file.exists())
                self.assertFalse(stale_sess_tmp.exists())
                self.assertFalse(stale_data_tmp.exists())
                self.assertFalse(stale_ocr_dir.exists())
                self.assertNotIn("ghost_acc", mgr._rotation_retry_counts)
                self.assertIn(acc.id, mgr._rotation_retry_counts)
                self.assertNotIn("ghost_acc", mgr._batch_login_retried)
                self.assertNotIn(("ghost_acc", "/slides/c1"), mgr._course_recheck_counts)
                self.assertIn((acc.id, "/slides/c1"), mgr._course_recheck_counts)
            finally:
                shutil.rmtree(stale_ocr_dir, ignore_errors=True)

            # Deduplication on save_storage_state
            storage_payload = {"cookies": [{"name": "sid", "value": "v1"}]}

            class _StateCtx:
                async def storage_state(self):
                    return storage_payload

            pane.initialized = True
            pane.context = _StateCtx()  # type: ignore[assignment]
            self.assertTrue(await pane.save_storage_state(skip_if_unchanged=True))
            self.assertFalse(await pane.save_storage_state(skip_if_unchanged=True))
            storage_payload = {"cookies": [{"name": "sid", "value": "v2"}]}
            self.assertTrue(await pane.save_storage_state(skip_if_unchanged=True))

            # Deduplication on _save_rotation_state
            self.assertTrue(mgr._save_rotation_state(skip_if_unchanged=True))
            self.assertFalse(mgr._save_rotation_state(skip_if_unchanged=True))
            mgr._rotation_round += 1
            self.assertTrue(mgr._save_rotation_state(skip_if_unchanged=True))
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_browser_recycling_retry_reset_and_manual_heal(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_recycle_"))
        try:
            mgr = CloudSessionManager(tmp)
            acc = mgr.store.accounts[0]
            pane = mgr._panes[acc.id]
            slide_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-202"
            closed_flags = {"browser": 0, "pw": 0}

            class _FakeBrowser:
                async def close(self) -> None:
                    closed_flags["browser"] += 1

            class _FakePw:
                async def stop(self) -> None:
                    closed_flags["pw"] += 1

            class _FakePage:
                def is_closed(self) -> bool:
                    return False

            async def _fake_sleep(mode: str = "auto", close_browser_if_idle: bool = True):
                pane.initialized = False
                pane.page = None
                return (True, "deep")

            pane.initialized = True
            pane.page = _FakePage()  # type: ignore[assignment]
            pane.current_url = slide_url
            pane.last_url = slide_url
            pane.sleep_tab = _fake_sleep  # type: ignore[method-assign]
            now_m = 5000.0
            pane.lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "paused": False,
                    "remaining_sec": 30,
                },
                now_mono=now_m,
            )
            self.assertTrue(pane.lesson_timer.has_lesson)

            mgr._browser = _FakeBrowser()  # type: ignore[assignment]
            mgr._playwright = _FakePw()  # type: ignore[assignment]
            mgr._browser_launched_mono = 100.0
            mgr.browser_max_age_sec = 3600.0
            mgr._rotation_active = True
            mgr._rotation_queue = []

            # Defer recycling when remaining time <= 45s
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(200, 512)):
                rec_defer = await mgr.maybe_recycle_browser(now_mono=now_m)
            self.assertFalse(rec_defer)
            self.assertEqual(closed_flags["browser"], 0)

            # Watchdog clears retry allowance on genuine downward countdown progress
            mgr._rotation_retry_counts[acc.id] = 1
            pane.lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "paused": False,
                    "remaining_sec": 120,
                },
                now_mono=now_m,
            )
            await mgr._heal_stuck_open_tabs_unlocked(now_m)
            self.assertIn(acc.id, mgr._rotation_retry_counts)
            pane.lesson_timer.update_from_probe(
                {
                    "found": True,
                    "source": "ect_countdown",
                    "paused": False,
                    "remaining_sec": 110,
                },
                now_mono=now_m + 10.0,
            )
            await mgr._heal_stuck_open_tabs_unlocked(now_m + 10.0)
            self.assertNotIn(acc.id, mgr._rotation_retry_counts)

            # Now remaining time > 45s and browser is past max age -> recycles cleanly
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(200, 512)):
                rec_ok = await mgr.maybe_recycle_browser(now_mono=now_m + 10.0)
            self.assertTrue(rec_ok)
            self.assertEqual(closed_flags["browser"], 1)
            self.assertEqual(closed_flags["pw"], 1)
            self.assertIsNone(mgr._browser)
            self.assertEqual(pane.resume_lesson_url, slide_url)
            self.assertEqual(mgr._rotation_queue[0], acc.id)

            # Manual watchdog frees crashed/closed page outside rotation
            class _ClosedPage:
                def is_closed(self) -> bool:
                    return True

            mgr._rotation_active = False
            pane.initialized = True
            pane._ever_had_page = True
            pane.page = _ClosedPage()  # type: ignore[assignment]
            healed = await mgr._heal_manual_open_tabs(now_m + 20.0)
            self.assertEqual(healed, 1)
            self.assertFalse(pane.initialized)
            self.assertEqual(pane.status, "idle")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_graceful_drain_and_recycle_on_soft_ram_pressure(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_drain_recycle_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = True
            mgr.max_open_tabs = 3
            mgr.browser_ram_drain_min_age_sec = 900.0
            mgr.browser_max_age_sec = 4 * 3600.0
            while len(mgr.store.accounts) < 3:
                mgr.store.add_account(f"HV {len(mgr.store.accounts) + 1}")
            mgr._sync_panes_from_store()
            a1, a2, a3 = mgr.store.accounts[:3]
            p1 = mgr._panes[a1.id]

            closed_flags = {"browser": 0, "pw": 0}

            class _FakeBrowser:
                async def close(self) -> None:
                    closed_flags["browser"] += 1

            class _FakePw:
                async def stop(self) -> None:
                    closed_flags["pw"] += 1

            class _FakePage:
                def is_closed(self) -> bool:
                    return False

            p1.initialized = True
            p1.page = _FakePage()  # type: ignore[assignment]
            mgr._browser = _FakeBrowser()  # type: ignore[assignment]
            mgr._playwright = _FakePw()  # type: ignore[assignment]
            mgr._browser_launched_mono = 100.0
            mgr._rotation_active = True
            mgr._rotation_queue = [a2.id, a3.id]
            mgr._rotation_participants = [a1.id, a2.id, a3.id]

            # Step 1: soft RAM pressure (410/512 MB = 80%, < 85%) schedules drain without killing running tab
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(410, 512)):
                rec_now = await mgr.maybe_recycle_browser(now_mono=1500.0)
            self.assertFalse(rec_now)
            self.assertEqual(closed_flags["browser"], 0)
            self.assertEqual(closed_flags["pw"], 0)
            self.assertTrue(mgr._browser_recycle_pending)

            # Step 2: opening new tabs is paused while draining
            opened = await mgr._fill_rotation_slots_unlocked(1500.0)
            self.assertEqual(opened, 0)
            self.assertEqual(mgr._rotation_queue, [a2.id, a3.id])

            # Step 3: once running tab finishes (0 open tabs), run_auto_rotation_step recycles cleanly then refills
            p1.initialized = False
            p1.page = None
            fill_calls: list[dict[str, object]] = []

            async def _spy_fill(_now: float) -> int:
                fill_calls.append(
                    {
                        "browser_is_none": mgr._browser is None,
                        "pw_is_none": mgr._playwright is None,
                        "pending": mgr._browser_recycle_pending,
                    }
                )
                return 0

            mgr._fill_rotation_slots_unlocked = _spy_fill  # type: ignore[method-assign]
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(410, 512)):
                await mgr.run_auto_rotation_step()

            self.assertEqual(closed_flags["browser"], 1)
            self.assertEqual(closed_flags["pw"], 1)
            self.assertIsNone(mgr._browser)
            self.assertIsNone(mgr._playwright)
            self.assertFalse(mgr._browser_recycle_pending)
            self.assertEqual(len(fill_calls), 1)
            self.assertTrue(fill_calls[0]["browser_is_none"])
            self.assertTrue(fill_calls[0]["pw_is_none"])
            self.assertFalse(fill_calls[0]["pending"])
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    async def test_graceful_drain_cancels_when_ram_recovers_below_60_pct(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ecotek_drain_cancel_"))
        try:
            mgr = CloudSessionManager(tmp)
            mgr.low_mem = True
            mgr.max_open_tabs = 3
            while len(mgr.store.accounts) < 3:
                mgr.store.add_account(f"HV {len(mgr.store.accounts) + 1}")
            mgr._sync_panes_from_store()
            a1, a2, a3 = mgr.store.accounts[:3]
            p1 = mgr._panes[a1.id]

            closed_flags = {"browser": 0, "pw": 0}

            class _FakeBrowser:
                async def close(self) -> None:
                    closed_flags["browser"] += 1

            class _FakePw:
                async def stop(self) -> None:
                    closed_flags["pw"] += 1

            class _FakePage:
                def is_closed(self) -> bool:
                    return False

            p1.initialized = True
            p1.page = _FakePage()  # type: ignore[assignment]
            mgr._browser = _FakeBrowser()  # type: ignore[assignment]
            mgr._playwright = _FakePw()  # type: ignore[assignment]
            mgr._rotation_active = True
            mgr._rotation_queue = [a2.id, a3.id]
            mgr._rotation_participants = [a1.id, a2.id, a3.id]
            mgr._browser_recycle_pending = True
            mgr._browser_recycle_reason = "ram_soft_drain"

            fill_calls: list[dict[str, object]] = []

            async def _spy_fill(_now: float) -> int:
                fill_calls.append({"pending": mgr._browser_recycle_pending})
                return 0

            mgr._fill_rotation_slots_unlocked = _spy_fill  # type: ignore[method-assign]
            with mock.patch("cloud.session_manager.detect_memory_limits", return_value=(257, 512)):
                await mgr.run_auto_rotation_step()

            self.assertFalse(mgr._browser_recycle_pending)
            self.assertEqual(mgr._browser_recycle_reason, "")
            self.assertEqual(closed_flags["browser"], 0)
            self.assertEqual(closed_flags["pw"], 0)
            self.assertEqual(len(fill_calls), 1)
            self.assertFalse(fill_calls[0]["pending"])

            ui_src = Path("cloud/cloud_ui.py").read_text(encoding="utf-8")
            self.assertIn("browser_recycle_pending", ui_src)
            self.assertIn("Chờ xả RAM", ui_src)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)



if __name__ == "__main__":
    unittest.main()
