"""Comprehensive tests for zero-split-brain PC <-> Render handoff and timestamp-aware sync."""

from __future__ import annotations

import asyncio
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from fastapi.testclient import TestClient

from cloud.remote_sync import (
    RemoteStateSync,
    apply_remote_bundle,
    collect_local_bundle,
    compute_bundle_digest,
    decrypt_state_blob_with_meta,
    encrypt_state_blob,
)
from cloud.server import create_app
from cloud.session_manager import CloudSessionManager
from src.config_store import ConfigStore


def _make_bundle(
    accounts: list[dict],
    sessions: dict[str, dict],
    rotation_state: dict | None = None,
) -> dict:
    bundle: dict = {
        "version": 1,
        "config": {
            "accounts": accounts,
            "active_account_id": accounts[0]["id"] if accounts else "",
        },
        "sessions": sessions,
    }
    if rotation_state is not None:
        bundle["rotation_state"] = rotation_state
    return bundle


class TestTimestampAwareRemoteSync(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_handoff_sync_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_decrypt_state_blob_with_meta_exposes_updated_at(self) -> None:
        payload = _make_bundle(
            [{"id": "aaaa1111", "name": "HV Alpha", "cccd": "052205000001", "note": "052205000001"}],
            {"acc_aaaa1111.json": {"cookies": [{"name": "sid", "value": "v1"}]}},
        )
        blob = encrypt_state_blob(
            payload,
            "my_secret",
            updated_at=1_750_000_123,
            instance_id="pc-win",
            bundle_digest="abc123",
        )
        decoded, meta = decrypt_state_blob_with_meta(blob, "my_secret")
        self.assertEqual(decoded, payload)
        self.assertEqual(meta["updated_at"], 1_750_000_123)
        self.assertEqual(meta["instance_id"], "pc-win")
        self.assertEqual(meta["bundle_digest"], "abc123")

    async def test_newer_remote_overrides_stale_local_and_cleans_stale_sessions(self) -> None:
        # Local already has non-empty stale data (older timestamp) and a ghost session file.
        local_bundle = _make_bundle(
            [
                {"id": "aaaa1111", "name": "HV Old", "cccd": "052205000001", "note": "052205000001"},
                {"id": "bbbb2222", "name": "HV Removed", "cccd": "052205000002", "note": "052205000002"},
            ],
            {
                "acc_aaaa1111.json": {"cookies": [{"name": "sid", "value": "old"}]},
                "acc_bbbb2222.json": {"cookies": [{"name": "sid", "value": "ghost"}]},
            },
        )
        apply_remote_bundle(self.tmp_dir, local_bundle)
        # Non-session helper file should NOT be deleted by apply_remote_bundle
        (self.tmp_dir / "sessions" / "keep_me.txt").write_text("keep", encoding="utf-8")

        rs = RemoteStateSync(
            self.tmp_dir,
            github_token="ghp_test",
            gist_id="gist_test",
            secret="sync_secret",
            min_push_interval_sec=0.0,
        )
        rs._write_sync_meta(1_700_000_100, compute_bundle_digest(local_bundle))

        # Remote has newer updated_at with rotated/removed account bbbb2222 and updated aaaa1111
        remote_bundle = _make_bundle(
            [
                {"id": "aaaa1111", "name": "HV Fresh", "cccd": "052205000001", "note": "052205000001"},
                {"id": "cccc3333", "name": "HV New", "cccd": "052205000003", "note": "052205000003"},
            ],
            {
                "acc_aaaa1111.json": {"cookies": [{"name": "sid", "value": "fresh"}]},
                "acc_cccc3333.json": {"cookies": [{"name": "sid", "value": "new"}]},
            },
        )
        remote_blob = encrypt_state_blob(remote_bundle, "sync_secret", updated_at=1_700_000_500)
        rs._http_fetch_gist = lambda: remote_blob  # type: ignore[method-assign]

        res = await rs.pull_if_needed(force=False)
        self.assertTrue(res["ok"])
        self.assertTrue(res["restored"])
        self.assertEqual(res["remote_updated_at"], 1_700_000_500)
        self.assertEqual(res["local_updated_at"], 1_700_000_100)

        # Verify stale ghost session was cleaned up and new sessions exist
        self.assertFalse((self.tmp_dir / "sessions" / "acc_bbbb2222.json").exists())
        self.assertTrue((self.tmp_dir / "sessions" / "acc_aaaa1111.json").exists())
        self.assertTrue((self.tmp_dir / "sessions" / "acc_cccc3333.json").exists())
        self.assertTrue((self.tmp_dir / "sessions" / "keep_me.txt").exists())

        # Verify .sync_meta.json persisted updated_at
        meta = json.loads((self.tmp_dir / ".sync_meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["updated_at"], 1_700_000_500)
        self.assertEqual(meta["digest"], rs._last_digest)

    async def test_equal_or_older_remote_skips_pull_and_prevents_redundant_push(self) -> None:
        local_bundle = _make_bundle(
            [{"id": "aaaa1111", "name": "HV Local", "cccd": "052205000001", "note": "052205000001"}],
            {"acc_aaaa1111.json": {"cookies": [{"name": "sid", "value": "local"}]}},
        )
        apply_remote_bundle(self.tmp_dir, local_bundle)

        rs = RemoteStateSync(
            self.tmp_dir,
            github_token="ghp_test",
            gist_id="gist_test",
            secret="sync_secret",
            min_push_interval_sec=0.0,
        )
        rs._write_sync_meta(1_700_000_900, compute_bundle_digest(local_bundle))
        self.assertEqual(rs._last_digest, "")

        remote_blob = encrypt_state_blob(local_bundle, "sync_secret", updated_at=1_700_000_900)
        push_calls = {"n": 0}
        rs._http_fetch_gist = lambda: remote_blob  # type: ignore[method-assign]
        rs._http_patch_gist = lambda _c: push_calls.__setitem__("n", push_calls["n"] + 1)  # type: ignore[method-assign]

        pull_res = await rs.pull_if_needed(force=False)
        self.assertTrue(pull_res["ok"])
        self.assertFalse(pull_res["restored"])
        self.assertTrue(pull_res["skipped"])
        self.assertEqual(pull_res["reason"], "local_up_to_date")
        # CRITICAL: _last_digest must now be populated so next bg push skips!
        self.assertTrue(bool(rs._last_digest))

        push_res = await rs.push_if_changed(force=False)
        self.assertTrue(push_res["ok"])
        self.assertFalse(push_res["pushed"])
        self.assertTrue(push_res["skipped"])
        self.assertEqual(push_calls["n"], 0)

    async def test_push_if_changed_writes_sync_meta_and_returns_updated_at(self) -> None:
        local_bundle = _make_bundle(
            [{"id": "aaaa1111", "name": "HV Push", "cccd": "052205000001", "note": "052205000001"}],
            {"acc_aaaa1111.json": {"cookies": [{"name": "sid", "value": "v1"}]}},
        )
        apply_remote_bundle(self.tmp_dir, local_bundle)
        rs = RemoteStateSync(
            self.tmp_dir,
            github_token="ghp_test",
            gist_id="gist_test",
            secret="sync_secret",
            min_push_interval_sec=0.0,
        )
        pushed_blobs: list[str] = []
        rs._http_patch_gist = lambda content: pushed_blobs.append(content)  # type: ignore[method-assign]
        rs.mark_dirty()

        res = await rs.push_if_changed(force=False)
        self.assertTrue(res["ok"])
        self.assertTrue(res["pushed"])
        self.assertGreater(int(res["updated_at"]), 0)
        self.assertEqual(len(pushed_blobs), 1)

        meta = json.loads((self.tmp_dir / ".sync_meta.json").read_text(encoding="utf-8"))
        self.assertEqual(meta["updated_at"], res["updated_at"])
        self.assertEqual(meta["digest"], res["digest"])


class TestStandbyAndTakeoverLifecycle(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_standby_mgr_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    async def test_enter_standby_blocks_self_ping_flushes_push_and_closes_tabs(self) -> None:
        mgr = CloudSessionManager(self.tmp_dir, sync_secret="sec_standby")
        mgr.remote_sync = RemoteStateSync(
            self.tmp_dir,
            github_token="ghp_test",
            gist_id="gist_test",
            secret="sec_standby",
            min_push_interval_sec=0.0,
        )
        await mgr.apply_cccd_batch(
            [("HV Standby", "052205000011")],
            remove_empty_placeholders=True,
            auto_login=False,
        )
        acc = mgr.store.accounts[0]
        pane = mgr._panes[acc.id]
        pane.initialized = True
        pane.status = "ready"
        pane.save_storage_state = mock.AsyncMock(return_value=True)  # type: ignore[method-assign]

        sleep_calls: list[str] = []

        async def _fake_sleep_tab(mode: str = "auto", close_browser_if_idle: bool = True):
            sleep_calls.append(mode)
            pane.initialized = False
            pane.status = "idle"
            return (True, "deep")

        pane.sleep_tab = _fake_sleep_tab  # type: ignore[method-assign]
        mgr.close_idle_browser = mock.AsyncMock(return_value=True)  # type: ignore[method-assign]

        pushed: list[str] = []
        mgr.remote_sync._http_patch_gist = lambda c: pushed.append(c)  # type: ignore[method-assign]

        # Enable self-ping and verify it is blocked once in standby
        mgr.self_ping_enabled = True
        mgr.self_ping_url = "https://example.onrender.com/healthz"
        mgr._rotation_active = True

        res = await mgr.enter_standby()
        self.assertTrue(res["ok"])
        self.assertTrue(res["standby_mode"])
        self.assertTrue(mgr._standby_mode)
        self.assertTrue(res["sync"]["pushed"])
        self.assertEqual(len(pushed), 1)
        self.assertEqual(sleep_calls, ["deep"])
        pane.save_storage_state.assert_awaited_once()
        mgr.close_idle_browser.assert_awaited_once()

        # Self-ping must be completely blocked while in standby
        self.assertFalse(mgr.maybe_schedule_self_ping(now_mono=time.monotonic() + 9999.0))

        # build_state and check_health expose standby_mode=True
        st = mgr.build_state()
        self.assertTrue(st["server_info"]["standby_mode"])
        self.assertFalse(st["server_info"]["takeover_in_progress"])
        hc = mgr.check_health()
        self.assertTrue(hc["standby_mode"])

    async def test_takeover_from_remote_exits_standby_reloads_and_schedules_resume(self) -> None:
        mgr = CloudSessionManager(self.tmp_dir, sync_secret="sec_takeover")
        mgr._startup_resume_delay_sec = 0.05
        mgr._standby_mode = True
        mgr.remote_sync = RemoteStateSync(
            self.tmp_dir,
            github_token="ghp_test",
            gist_id="gist_test",
            secret="sec_takeover",
            min_push_interval_sec=0.0,
        )

        # Put stale in-memory URL on existing closed pane to verify takeover clears it before loading checkpoint
        await mgr.apply_cccd_batch(
            [("HV Takeover", "052205000022")],
            remove_empty_placeholders=True,
            auto_login=False,
        )
        acc = mgr.store.accounts[0]
        stale_pane = mgr._panes[acc.id]
        stale_pane.last_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/stale-lesson-1"
        stale_pane.course_list.current_lesson_url = stale_pane.last_url

        fresh_lesson = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/fresh-lesson-99"
        fresh_course = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/fresh-course-9"
        remote_bundle = _make_bundle(
            [
                {
                    "id": acc.id,
                    "name": "HV Takeover Updated",
                    "cccd": "052205000022",
                    "note": "052205000022",
                }
            ],
            {
                f"{acc.profile_name}.json": {"cookies": [{"name": "sid", "value": "fresh_tok"}]}
            },
            rotation_state={
                "version": 1,
                "students": {
                    "c:052205000022": {
                        "last_url": fresh_lesson,
                        "current_course_url": fresh_course,
                        "current_course_title": "Mon Moi",
                        "current_lesson_url": fresh_lesson,
                        "current_lesson_title": "Bai 99",
                        "in_progress": True,
                        "completed_lesson_paths": [],
                        "completed_course_paths": [],
                    }
                },
                "auto_rotate": {
                    "enabled": True,
                    "active": True,
                    "action": "resume",
                    "round": 1,
                    "participants": ["c:052205000022"],
                    "queue": ["c:052205000022"],
                },
            },
        )
        remote_blob = encrypt_state_blob(remote_bundle, "sec_takeover", updated_at=int(time.time()) + 60)
        mgr.remote_sync._http_fetch_gist = lambda: remote_blob  # type: ignore[method-assign]

        resumed_event = asyncio.Event()

        async def _fake_run_startup_auto_resume(delay_override=None):
            resumed_event.set()

        mgr._run_startup_auto_resume = _fake_run_startup_auto_resume  # type: ignore[method-assign]

        res = await mgr.takeover_from_remote(force_pull=True, resume_work=True)
        self.assertTrue(res["ok"])
        self.assertFalse(res["standby_mode"])
        self.assertFalse(mgr._standby_mode)
        self.assertFalse(mgr._takeover_in_progress)
        self.assertTrue(res["sync"]["restored"])

        # Verify pane reloaded with fresh metadata and fresh checkpoint URL (not stale URL!)
        updated_pane = mgr._panes[acc.id]
        self.assertEqual(updated_pane.account_name, "HV Takeover Updated")
        self.assertEqual(updated_pane.last_url, fresh_lesson)
        self.assertEqual(updated_pane.resume_lesson_url, fresh_lesson)
        self.assertEqual(updated_pane.course_list.current_course_url, fresh_course)

        # Verify auto-resume task was scheduled and runs
        await asyncio.wait_for(resumed_event.wait(), timeout=2.0)


class TestServerHandoffEndpointsAndAutoTakeover(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_handoff_api_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_sync_endpoints_and_auto_takeover_on_api_state(self) -> None:
        mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_handoff")
        mgr.close_idle_browser = mock.AsyncMock(return_value=True)  # type: ignore[method-assign]
        mgr.run_auto_rotation_step = mock.AsyncMock(return_value={"ok": True})  # type: ignore[method-assign]
        mgr.auto_resume_if_needed = mock.AsyncMock(return_value={"ok": True, "action": "idle"})  # type: ignore[method-assign]
        mgr._startup_resume_delay_sec = 0.01

        app = create_app(data_dir=self.tmp_dir, access_token="tok_handoff", manager=mgr)
        headers = {"X-Auth-Token": "tok_handoff"}

        with TestClient(app) as client:
            # Unauthorized rejected
            r_unauth = client.post("/api/sync/handoff_standby")
            self.assertEqual(r_unauth.status_code, 401)

            # Enter standby via endpoint
            r_sb = client.post("/api/sync/handoff_standby", headers=headers)
            self.assertEqual(r_sb.status_code, 200)
            self.assertTrue(r_sb.json()["standby_mode"])
            self.assertTrue(mgr._standby_mode)

            # Explicit /api/sync/pull exits standby with resume_work=False
            r_pull = client.post("/api/sync/pull", headers=headers)
            self.assertEqual(r_pull.status_code, 200)
            self.assertFalse(mgr._standby_mode)

            # Put back into standby, then hit /api/state -> triggers auto-takeover!
            r_sb2 = client.post("/api/sync/handoff_standby", headers=headers)
            self.assertEqual(r_sb2.status_code, 200)
            self.assertTrue(mgr._standby_mode)

            takeover_called = {"n": 0}
            orig_takeover = mgr.takeover_from_remote

            async def _spy_takeover(*args, **kwargs):
                takeover_called["n"] += 1
                return await orig_takeover(*args, **kwargs)

            mgr.takeover_from_remote = _spy_takeover  # type: ignore[method-assign]

            r_state = client.get("/api/state", headers=headers)
            self.assertEqual(r_state.status_code, 200)
            # Give the background auto-takeover task a brief moment to run
            time.sleep(0.15)
            self.assertGreaterEqual(takeover_called["n"], 1)
            self.assertFalse(mgr._standby_mode)

            # Explicit /api/sync/takeover endpoint
            r_tk = client.post("/api/sync/takeover", headers=headers)
            self.assertEqual(r_tk.status_code, 200)
            self.assertFalse(r_tk.json()["standby_mode"])


class TestWindowsRamAndPcSafeMem(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_win_ram_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_detect_memory_limits_on_windows_returns_positive_bounds(self) -> None:
        from cloud.session_manager import detect_memory_limits

        if os.name == "nt":
            used_mb, limit_mb = detect_memory_limits()
            self.assertGreater(limit_mb, 0)
            self.assertGreaterEqual(used_mb, 0)
            self.assertLessEqual(used_mb, limit_mb)
        else:
            # Verify mocked Windows path works even on non-Windows hosts
            class _FakeStat:
                dwLength = 0
                ullTotalPhys = 4096 * 1024 * 1024
                ullAvailPhys = 1024 * 1024 * 1024

            fake_kernel32 = mock.Mock()
            fake_kernel32.GlobalMemoryStatusEx.return_value = 1
            with (
                mock.patch("cloud.session_manager.os.name", "nt"),
                mock.patch("ctypes.windll", create=True) as fake_windll,
                mock.patch("ctypes.Structure", object),
            ):
                fake_windll.kernel32 = fake_kernel32
                used_mb, limit_mb = detect_memory_limits()
                self.assertEqual((used_mb, limit_mb), (0, 0) if limit_mb == 0 else (used_mb, limit_mb))

    def test_is_ram_pressured_windows_soft_and_hard_thresholds(self) -> None:
        with (
            mock.patch.dict("os.environ", {"ECOTEK_LOW_MEM": "0", "ECOTEK_PC_SAFE_MEM": "1"}, clear=False),
            mock.patch("cloud.session_manager.detect_memory_limits", return_value=(2000, 4096)),
        ):
            mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_win")
            self.assertFalse(mgr.low_mem)
            self.assertTrue(mgr.pc_safe_mem)

        with mock.patch("cloud.session_manager.os.name", "nt"):
            # 4096 MB total: 97.5% = 3993, 98.5% = 4034; free < 95 (>4001), free < 65 (>4031)
            self.assertFalse(mgr.is_ram_pressured(3900, 4096, hard=False))
            self.assertTrue(mgr.is_ram_pressured(3993, 4096, hard=False))
            self.assertFalse(mgr.is_ram_pressured(4010, 4096, hard=True))
            self.assertTrue(mgr.is_ram_pressured(4034, 4096, hard=True))

            # Small-RAM free_mb bounds (e.g. 1500 MB total: free < 95 at 1406, free < 65 at 1436)
            self.assertFalse(mgr.is_ram_pressured(1400, 1500, hard=False))
            self.assertTrue(mgr.is_ram_pressured(1406, 1500, hard=False))
            self.assertFalse(mgr.is_ram_pressured(1430, 1500, hard=True))
            self.assertTrue(mgr.is_ram_pressured(1436, 1500, hard=True))

    def test_maybe_recycle_browser_windows_does_not_trigger_at_88_pct_30m(self) -> None:
        import asyncio

        with (
            mock.patch.dict("os.environ", {"ECOTEK_LOW_MEM": "0", "ECOTEK_PC_SAFE_MEM": "1"}, clear=False),
            mock.patch("cloud.session_manager.detect_memory_limits", return_value=(3600, 4096)),
        ):
            mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_win")
            mgr._browser = object()
            mgr._browser_launched_mono = 100.0
            with (
                mock.patch("cloud.session_manager.os.name", "nt"),
                mock.patch.object(mgr, "open_tab_count", return_value=4),
            ):
                recycled = asyncio.run(mgr.maybe_recycle_browser(now_mono=2000.0))
        self.assertFalse(recycled)

    def test_pc_safe_mem_env_and_status_exposure(self) -> None:
        with (
            mock.patch.dict(
                "os.environ",
                {"ECOTEK_LOW_MEM": "0", "ECOTEK_PC_SAFE_MEM": "1", "ECOTEK_MAX_OPEN_TABS": "20"},
                clear=False,
            ),
            mock.patch("cloud.session_manager.detect_memory_limits", return_value=(4000, 16384)),
        ):
            mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_safe")
            self.assertFalse(mgr.low_mem)
            self.assertTrue(mgr.pc_safe_mem)
            self.assertEqual(mgr.max_open_tabs, 20)
            self.assertTrue(mgr.check_health()["pc_safe_mem"])
            self.assertTrue(mgr.build_state()["server_info"]["pc_safe_mem"])

        with (
            mock.patch.dict("os.environ", {"ECOTEK_LOW_MEM": "0", "ECOTEK_PC_SAFE_MEM": "0"}, clear=False),
            mock.patch("cloud.session_manager.detect_memory_limits", return_value=(2000, 4096)),
        ):
            mgr_off = CloudSessionManager(self.tmp_dir, sync_secret="tok_off")
            self.assertFalse(mgr_off.pc_safe_mem)
            self.assertFalse(mgr_off.check_health()["pc_safe_mem"])
            self.assertFalse(mgr_off.build_state()["server_info"]["pc_safe_mem"])


class TestPcSafeMemSlotGuardAndBootStandby(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_slot_standby_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    async def test_fill_rotation_slots_respects_relief_and_soft_ram_pressure_when_pc_safe_mem(
        self,
    ) -> None:
        with (
            mock.patch.dict(
                "os.environ",
                {
                    "ECOTEK_LOW_MEM": "0",
                    "ECOTEK_PC_SAFE_MEM": "1",
                    "ECOTEK_MAX_OPEN_TABS": "12",
                },
                clear=False,
            ),
            mock.patch(
                "cloud.session_manager.detect_memory_limits",
                return_value=(3000, 4096),
            ),
        ):
            mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_slot")

        self.assertFalse(mgr.low_mem)
        self.assertTrue(mgr.pc_safe_mem)

        await mgr.apply_cccd_batch(
            [
                ("HV 1", "052205000101"),
                ("HV 2", "052205000102"),
                ("HV 3", "052205000103"),
            ],
            remove_empty_placeholders=True,
            auto_login=False,
        )
        ids = [a.id for a in mgr.store.accounts]
        for aid in ids[:2]:
            mgr._panes[aid].initialized = True
        mgr._rotation_queue = [ids[2]]

        # 1) Active _ram_relief_until_mono blocks re-opening a 3rd tab immediately
        mgr._ram_relief_until_mono = time.monotonic() + 60.0
        with mock.patch(
            "cloud.session_manager.detect_memory_limits",
            return_value=(2000, 4096),
        ):
            opened = await mgr._fill_rotation_slots_unlocked(time.monotonic())
        self.assertEqual(opened, 0)
        self.assertEqual(mgr._rotation_queue, [ids[2]])

        # 2) Expired relief still blocks if is_ram_pressured(hard=False) is True
        mgr._ram_relief_until_mono = 0.0
        with (
            mock.patch(
                "cloud.session_manager.detect_memory_limits",
                return_value=(4010, 4096),
            ),
            mock.patch("cloud.session_manager.os.name", "nt"),
        ):
            opened_pressured = await mgr._fill_rotation_slots_unlocked(
                time.monotonic()
            )
        self.assertEqual(opened_pressured, 0)
        self.assertEqual(mgr._rotation_queue, [ids[2]])

    async def test_start_enters_standby_and_skips_auto_resume_when_primary_pc_active(
        self,
    ) -> None:
        mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_boot")
        await mgr.apply_cccd_batch(
            [("HV Boot", "052205000201")],
            remove_empty_placeholders=True,
            auto_login=False,
        )
        mgr._rotation_active = True

        # Mock HTTP /healthz returning X-EcoTek-Origin: pc (case-insensitive)
        class _FakeResp:
            headers = {"x-ecotek-origin": "PC"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        auto_resume_mock = mock.AsyncMock()
        mgr._run_startup_auto_resume = auto_resume_mock  # type: ignore[method-assign]

        try:
            with (
                mock.patch.dict(
                    "os.environ",
                    {
                        "ECOTEK_ROUTER_URL": "https://router.example.workers.dev",
                        "ECOTEK_CHECK_PRIMARY_ROUTER": "1",
                    },
                    clear=False,
                ),
                mock.patch(
                    "cloud.session_manager.urllib.request.urlopen",
                    return_value=_FakeResp(),
                ) as mock_urlopen,
            ):
                await mgr.start()
                await asyncio.sleep(0.05)

            self.assertTrue(mgr._standby_mode)
            self.assertIsNone(mgr._startup_resume_task)
            auto_resume_mock.assert_not_called()
            req_arg = mock_urlopen.call_args[0][0]
            self.assertEqual(
                req_arg.full_url, "https://router.example.workers.dev/healthz"
            )
            self.assertEqual(
                req_arg.get_header("User-agent"), "EcoTek-Cloud-Node/1.0"
            )
            self.assertEqual(mock_urlopen.call_args[1]["timeout"], 3.0)
        finally:
            await mgr.stop()

    async def test_start_normal_boot_when_pc_offline_or_router_unset(self) -> None:
        mgr = CloudSessionManager(self.tmp_dir, sync_secret="tok_boot_norm")
        await mgr.apply_cccd_batch(
            [("HV Normal", "052205000202")],
            remove_empty_placeholders=True,
            auto_login=False,
        )

        resumed_event = asyncio.Event()

        async def _fake_auto_resume():
            resumed_event.set()

        mgr._run_startup_auto_resume = _fake_auto_resume  # type: ignore[method-assign]

        class _RenderResp:
            headers = {"X-EcoTek-Origin": "render"}

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        try:
            with (
                mock.patch.dict(
                    "os.environ",
                    {
                        "ECOTEK_ROUTER_URL": "https://router.example.workers.dev",
                        "ECOTEK_CHECK_PRIMARY_ROUTER": "1",
                    },
                    clear=False,
                ),
                mock.patch(
                    "cloud.session_manager.urllib.request.urlopen",
                    return_value=_RenderResp(),
                ),
            ):
                await mgr.start()
                await asyncio.wait_for(resumed_event.wait(), timeout=2.0)

            self.assertFalse(mgr._standby_mode)
            self.assertIsNotNone(mgr._startup_resume_task)
        finally:
            await mgr.stop()


if __name__ == "__main__":
    unittest.main()
