"""Unit tests for pinned daily-8h exclusive rotation priority."""

from __future__ import annotations

import asyncio
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from cloud.session_manager import CloudSessionManager
from src.config_store import ConfigStore


def _make_manager(tmp_dir: Path) -> tuple[CloudSessionManager, list[str]]:
    tmp_dir.mkdir(parents=True, exist_ok=True)
    store = ConfigStore(tmp_dir)
    a1 = store.add_account("BUI THI LE HUYEN N", "051199010844")
    a2 = store.add_account("HO THI XUAN VUI", "051197004173")
    a3 = store.add_account("NGO PHUONG TRINH DN", "051300004453")
    a4 = store.add_account("OTHER STUDENT 1", "052091023160")
    a5 = store.add_account("OTHER STUDENT 2", "051089012568")
    store.save()

    mgr = CloudSessionManager(data_dir=tmp_dir)
    mgr.max_open_tabs = 3
    mgr.auto_rotate_enabled = True
    mgr.auto_rotate_next_lesson = True
    mgr.auto_rotate_finish_grace_sec = 0.0
    mgr.auto_sync_progress_on_startup = False
    mgr.pc_safe_mem = False
    mgr.low_mem = False

    for acc in store.accounts:
        pane = mgr._panes[acc.id]
        pane.state_file.parent.mkdir(parents=True, exist_ok=True)
        pane.state_file.write_text('{"cookies": []}', encoding="utf-8")
        pane.login_status = "logged_in"

    return mgr, [a1.id, a2.id, a3.id, a4.id, a5.id]


class TestPinnedDailyPriority(unittest.IsolatedAsyncioTestCase):
    async def test_blocks_non_pinned_and_keeps_open_non_pinned_until_done(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            today = mgr._local_date_str()
            mgr.set_pinned_priority(
                keys=[f"c:051199010844", f"c:051197004173", f"c:051300004453"],
                exclusive=True,
                daily_limit_hours=8.0,
            )

            # Simulate other1 already open in middle of a lesson, and all 3 pinned students waiting or 1 open.
            p_other1 = mgr._panes[other1]
            p_other1.initialized = True
            p_other1.lesson_timer.has_lesson = True
            p_other1.lesson_timer.paused = False
            p_other1.lesson_timer._sync_rem = 600.0
            p_other1.lesson_timer._sync_at = time.monotonic()

            p_vui = mgr._panes[vui]
            p_vui.initialized = True
            p_vui.lesson_timer.has_lesson = True
            p_vui.lesson_timer.paused = False
            p_vui.lesson_timer._sync_rem = 300.0
            p_vui.lesson_timer._sync_at = time.monotonic()

            # Simulate Huyen & Trinh reached daily limit? No, set max_open_tabs=3, Huyen & Trinh should fill ONLY 1 slot (not other2!).
            mgr.max_open_tabs = 3
            mgr._rotation_queue = [other2]  # non-pinned queued
            mgr._rotation_participants = [other1, other2, huyen, vui, trinh]

            opened_ids: list[str] = []

            async def fake_ensure_init(self_pane, initial_url=""):
                self_pane.initialized = True
                self_pane.lesson_timer.has_lesson = True
                self_pane.lesson_timer.paused = False
                self_pane.lesson_timer._sync_rem = 900.0
                self_pane.lesson_timer._sync_at = time.monotonic()
                opened_ids.append(self_pane.account_id)
                return (True, "")

            with patch.object(type(p_vui), "ensure_initialized", fake_ensure_init), \
                 patch.object(type(p_vui), "switch_lesson", new=AsyncMock(return_value={"clicked": True})), \
                 patch.object(type(p_vui), "_wait_after_lesson_switch", new=AsyncMock(return_value=True)), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                await mgr.run_auto_rotation_step()

            # other1 stayed open (not evicted mid-lesson), and only Huyen (pinned) filled the free slot, NOT other2.
            self.assertTrue(p_other1.initialized)
            self.assertIn(huyen, opened_ids)
            self.assertNotIn(other2, opened_ids)
            self.assertTrue(mgr._is_pinned_exclusive_active(today))

            # Simulate Cloud low-mem mode where exclusive mode stays active even if max_open_tabs > 3.
            p_other1.initialized = False
            mgr._panes[trinh].initialized = False
            mgr._panes[huyen].initialized = True
            mgr._panes[vui].initialized = True
            mgr.low_mem = True
            mgr.max_open_tabs = 4
            # Even if we call _fill_rotation_slots_unlocked with only non-pinned in queue, it breaks!
            mgr._rotation_queue = [other2]
            opened_ids.clear()
            with patch.object(type(p_vui), "ensure_initialized", fake_ensure_init):
                cnt = await mgr._fill_rotation_slots_unlocked(time.monotonic())
            self.assertEqual(cnt, 0)
            self.assertFalse(mgr._panes[other2].initialized)

    async def test_pc_hybrid_fixed_slots_rotates_others_simultaneously(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            other3 = mgr.store.add_account("OTHER STUDENT 3", "051088003710").id
            other4 = mgr.store.add_account("OTHER STUDENT 4", "052093020002").id
            mgr._sync_panes_from_store()
            for aid in (other3, other4):
                p = mgr._panes[aid]
                p.state_file.parent.mkdir(parents=True, exist_ok=True)
                p.state_file.write_text('{"cookies": []}', encoding="utf-8")
                p.login_status = "logged_in"

            # PC mode: low_mem=False, max_open_tabs=7 (> 3 pinned students).
            mgr.low_mem = False
            mgr.max_open_tabs = 7
            today = mgr._local_date_str()
            res_pin = mgr.set_pinned_priority(
                keys=["c:051199010844", "c:051197004173", "c:051300004453"],
                exclusive=True,
                exclusive_mode="auto",
                daily_limit_hours=8.0,
            )
            self.assertFalse(res_pin["pinned_exclusive_active"])
            self.assertEqual(res_pin["pinned_mode"], "fixed_slots")

            mgr._rotation_participants = [huyen, vui, trinh, other1, other2, other3, other4]
            mgr._rotation_queue = [other1, other2, other3, other4]

            opened_order: list[str] = []

            async def fake_init(self_pane, initial_url=""):
                self_pane.initialized = True
                self_pane.lesson_timer.has_lesson = True
                self_pane.lesson_timer.paused = False
                self_pane.lesson_timer.source = "ect_countdown"
                self_pane.lesson_timer._sync_rem = 600.0
                self_pane.lesson_timer._sync_mono = time.monotonic()
                opened_order.append(self_pane.account_id)
                return (True, "")

            async def fake_sleep(self_pane, mode="deep", close_browser_if_idle=False):
                self_pane.initialized = False
                return (True, "deep")

            with patch.object(type(mgr._panes[huyen]), "ensure_initialized", fake_init), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                await mgr.run_auto_rotation_step()

            # First 3 slots are the 3 pinned students, remaining 4 slots simultaneously run the others!
            self.assertEqual(opened_order[:3], [huyen, vui, trinh])
            self.assertEqual(set(opened_order[3:]), {other1, other2, other3, other4})
            self.assertEqual(mgr.open_tab_count(), 7)

            # When a pinned student finishes a lesson under 8h on PC, they immediately re-open their next lesson
            # ahead of any queued non-pinned student.
            p_huyen = mgr._panes[huyen]
            p_huyen.daily_study_date = today
            p_huyen.daily_study_sec = 1800
            p_huyen.lesson_timer.source = "ect_completed"
            p_huyen.lesson_timer._sync_rem = 0.0
            p_huyen.lesson_timer._sync_at = time.monotonic() - 10.0

            opened_order.clear()
            with patch.object(type(p_huyen), "sleep_tab", fake_sleep), \
                 patch.object(type(p_huyen), "ensure_initialized", fake_init), \
                 patch.object(type(p_huyen), "switch_lesson", new=AsyncMock(return_value={"clicked": True})), \
                 patch.object(type(p_huyen), "_wait_after_lesson_switch", new=AsyncMock(return_value=True)), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                await mgr.run_auto_rotation_step()

            self.assertEqual(opened_order, [huyen])
            self.assertTrue(p_huyen.initialized)
            self.assertNotIn(huyen, mgr._rotation_completed_ids)

    async def test_cloud_low_mem_uses_exclusive_mode(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            mgr.low_mem = True
            mgr.max_open_tabs = 2
            res_pin = mgr.set_pinned_priority(
                keys=["c:051199010844", "c:051197004173", "c:051300004453"],
                exclusive=True,
                exclusive_mode="auto",
                daily_limit_hours=8.0,
            )
            self.assertTrue(res_pin["pinned_exclusive_active"])
            self.assertEqual(res_pin["pinned_mode"], "exclusive")

            mgr._rotation_participants = [other1, other2, huyen, vui, trinh]
            mgr._rotation_queue = [other1, other2]
            opened: list[str] = []

            async def fake_init(self_pane, initial_url=""):
                self_pane.initialized = True
                self_pane.lesson_timer.has_lesson = True
                self_pane.lesson_timer.paused = False
                self_pane.lesson_timer._sync_rem = 600.0
                self_pane.lesson_timer._sync_at = time.monotonic()
                opened.append(self_pane.account_id)
                return (True, "")

            with patch.object(type(mgr._panes[huyen]), "ensure_initialized", fake_init), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                await mgr.run_auto_rotation_step()

            self.assertEqual(opened, [huyen, vui])
            self.assertFalse(mgr._panes[other1].initialized)
            self.assertFalse(mgr._panes[other2].initialized)

    async def test_pinned_requeues_front_under_8h(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            today = mgr._local_date_str()
            mgr.set_pinned_priority(
                keys=[f"c:051199010844", f"c:051197004173", f"c:051300004453"],
                exclusive=True,
                daily_limit_hours=8.0,
            )

            p_huyen = mgr._panes[huyen]
            p_huyen.initialized = True
            p_huyen.daily_study_date = today
            p_huyen.daily_study_sec = 3600  # 1 hour < 8 hours
            p_huyen.last_url = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101"
            p_huyen.lesson_timer.has_lesson = True
            p_huyen.lesson_timer.paused = False
            p_huyen.lesson_timer.source = "ect_completed"
            p_huyen.lesson_timer._sync_rem = 0.0
            p_huyen.lesson_timer._sync_at = time.monotonic() - 10.0

            async def fake_sleep(self_pane, mode="deep", close_browser_if_idle=False):
                self_pane.initialized = False
                return (True, "deep")

            async def fake_init(self_pane, initial_url=""):
                self_pane.initialized = True
                self_pane.lesson_timer.has_lesson = True
                self_pane.lesson_timer.paused = False
                self_pane.lesson_timer.source = "ect_countdown"
                self_pane.lesson_timer._sync_rem = 600.0
                self_pane.lesson_timer._sync_at = time.monotonic()
                return (True, "")

            mgr._rotation_queue = [other1]
            with patch.object(type(p_huyen), "sleep_tab", fake_sleep), \
                 patch.object(type(p_huyen), "ensure_initialized", fake_init), \
                 patch.object(type(p_huyen), "switch_lesson", new=AsyncMock(return_value={"clicked": True})), \
                 patch.object(type(p_huyen), "_wait_after_lesson_switch", new=AsyncMock(return_value=True)), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                res = await mgr.run_auto_rotation_step()

            self.assertEqual(res["rotated_out"], 1)
            self.assertNotIn(huyen, mgr._rotation_completed_ids)
            self.assertTrue(p_huyen.initialized)  # immediately reopened!
            self.assertFalse(mgr._panes[other1].initialized)

    async def test_reaching_8h_transitions_to_others_and_next_day_resets(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            today = mgr._local_date_str()
            mgr.set_pinned_priority(
                keys=[f"c:051199010844", f"c:051197004173", f"c:051300004453"],
                exclusive=True,
                daily_limit_hours=8.0,
            )

            # Mark Vui & Trinh already at 8h limit today; Huyen finishes her lesson at 28800s.
            for pid in (vui, trinh):
                p = mgr._panes[pid]
                p.daily_study_date = today
                p.daily_study_sec = 28800
                p.daily_limit_date = today

            p_huyen = mgr._panes[huyen]
            p_huyen.initialized = True
            p_huyen.daily_study_date = today
            p_huyen.daily_study_sec = 28800
            p_huyen.daily_limit_date = today
            p_huyen.lesson_timer.has_lesson = True
            p_huyen.lesson_timer.paused = False
            p_huyen.lesson_timer.source = "ect_completed"
            p_huyen.lesson_timer._sync_rem = 0.0
            p_huyen.lesson_timer._sync_at = time.monotonic() - 10.0

            async def fake_sleep(self_pane, mode="deep", close_browser_if_idle=False):
                self_pane.initialized = False
                return (True, "deep")

            async def fake_init(self_pane, initial_url=""):
                self_pane.initialized = True
                self_pane.lesson_timer.has_lesson = True
                self_pane.lesson_timer.paused = False
                self_pane.lesson_timer.source = "ect_countdown"
                self_pane.lesson_timer._sync_rem = 600.0
                self_pane.lesson_timer._sync_at = time.monotonic()
                return (True, "")

            mgr._rotation_participants = [huyen, vui, trinh, other1, other2]
            mgr._rotation_queue = []

            with patch.object(type(p_huyen), "sleep_tab", fake_sleep), \
                 patch.object(type(p_huyen), "ensure_initialized", fake_init), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                await mgr.run_auto_rotation_step()

            # All 3 pinned students done -> exclusive mode off, others start studying!
            self.assertFalse(mgr._is_pinned_exclusive_active(today))
            self.assertIn(huyen, mgr._rotation_completed_ids)
            self.assertTrue(mgr._panes[other1].initialized or mgr._panes[other2].initialized)

            # Simulate next day rollover: set daily_study_date and daily_limit_date to yesterday.
            yesterday = "2026-12-28"
            for pid in (huyen, vui, trinh):
                p = mgr._panes[pid]
                p.initialized = False
                p.daily_study_date = yesterday
                p.daily_limit_date = yesterday
            mgr._panes[other1].initialized = False
            mgr._panes[other2].initialized = False
            mgr._rotation_active = False
            mgr._rotation_queue = []

            with patch.object(type(p_huyen), "ensure_initialized", fake_init), \
                 patch.object(mgr, "_enter_student_own_course_unlocked", new=AsyncMock(return_value=(True, False))):
                await mgr.run_auto_rotation_step()

            # On the new day, limits reset to 0 and all 3 pinned students are exclusively active again!
            for pid in (huyen, vui, trinh):
                self.assertEqual(mgr._panes[pid].daily_study_sec, 0)
                self.assertEqual(mgr._panes[pid].daily_limit_date, "")
                self.assertTrue(mgr._panes[pid].initialized)
            self.assertTrue(mgr._is_pinned_exclusive_active(today))

    async def test_ram_eviction_prefers_non_pinned(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            mgr.set_pinned_priority(
                keys=[f"c:051199010844"],
                exclusive=True,
                daily_limit_hours=8.0,
            )
            p_huyen = mgr._panes[huyen]
            p_other = mgr._panes[other1]
            p_huyen.initialized = True
            p_other.initialized = True
            p_huyen.background_sleep = True
            p_other.background_sleep = False
            p_huyen.lesson_timer.has_lesson = True
            p_other.lesson_timer.has_lesson = True
            p_huyen.lesson_timer._sync_rem = 1200.0
            p_other.lesson_timer._sync_rem = 100.0
            p_huyen.lesson_timer._sync_at = time.monotonic()
            p_other.lesson_timer._sync_at = time.monotonic()
            mgr.store.active_account_id = vui

            evicted: list[str] = []

            async def fake_sleep(self_pane, mode="deep", close_browser_if_idle=False):
                evicted.append(self_pane.account_id)
                self_pane.initialized = False
                return (True, "deep")

            with patch("cloud.session_manager.detect_memory_limits", return_value=(3990, 4000)), \
                 patch.object(type(p_huyen), "sleep_tab", fake_sleep):
                await mgr.reclaim_ram_if_critical()

            self.assertEqual(evicted, [other1])
            self.assertTrue(p_huyen.initialized)

    def test_checkpoint_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            mgr, (huyen, vui, trinh, other1, other2) = _make_manager(Path(td))
            today = mgr._local_date_str()
            mgr.set_pinned_priority(
                keys=[f"c:051199010844", f"c:051197004173", f"c:051300004453"],
                exclusive=True,
                daily_limit_hours=8.0,
                exclusive_mode="auto",
            )
            mgr._panes[huyen].daily_study_date = today
            mgr._panes[huyen].daily_study_sec = 4321
            mgr._panes[vui].daily_limit_date = today
            mgr._panes[vui].daily_study_date = today
            mgr._panes[vui].daily_study_sec = 28800

            cp = mgr.export_learning_checkpoint()

            mgr2, (h2, v2, t2, o1_2, o2_2) = _make_manager(Path(td) / "restore")
            mgr2.restore_learning_checkpoint(cp)
            self.assertEqual(
                mgr2._pinned_priority_keys,
                ["c:051199010844", "c:051197004173", "c:051300004453"],
            )
            self.assertTrue(mgr2._pinned_exclusive)
            self.assertEqual(mgr2._pinned_exclusive_mode, "auto")
            self.assertEqual(mgr2._pinned_daily_limit_sec, 28800)
            self.assertEqual(mgr2._panes[h2].daily_study_sec, 4321)
            self.assertEqual(mgr2._panes[v2].daily_limit_date, today)
            self.assertEqual(mgr2._panes[v2].daily_study_sec, 28800)


if __name__ == "__main__":
    unittest.main()
