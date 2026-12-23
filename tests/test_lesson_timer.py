"""Unit tests for EcoTek lesson countdown parsing and state tracking."""

from __future__ import annotations

import json
import unittest

from src.lesson_timer import (
    LessonTimerState,
    format_duration_mmss,
    parse_probe_result,
    sort_accounts_by_countdown,
)


class TestLessonTimer(unittest.TestCase):
    def test_format_duration_mmss(self) -> None:
        self.assertEqual(format_duration_mmss(None), "--:--")
        self.assertEqual(format_duration_mmss(0), "00:00")
        self.assertEqual(format_duration_mmss(65), "01:05")
        self.assertEqual(format_duration_mmss(3661), "1:01:01")
        self.assertEqual(format_duration_mmss(-10), "00:00")

    def test_parse_probe_result(self) -> None:
        self.assertEqual(parse_probe_result(None), {"found": False})
        self.assertEqual(parse_probe_result("null"), {"found": False})
        self.assertEqual(parse_probe_result("not-json"), {"found": False})
        self.assertEqual(parse_probe_result("[1, 2, 3]"), {"found": False})

        payload = {"found": True, "source": "ect_countdown", "remaining_sec": 120}
        single_json = json.dumps(payload)
        double_json = json.dumps(single_json)
        self.assertEqual(parse_probe_result(single_json), payload)
        self.assertEqual(parse_probe_result(double_json), payload)

    def test_countdown_ticking_clamping_and_progress(self) -> None:
        st = LessonTimerState()
        self.assertFalse(st.has_lesson)
        self.assertIsNone(st.remaining_seconds(now_mono=100.0))
        self.assertEqual(st.format_mmss(now_mono=100.0), "--:--")
        self.assertEqual(st.progress_ratio(now_mono=100.0), 0.0)

        st.update_from_probe(
            {
                "found": True,
                "source": "media",
                "remaining_sec": 120,
                "total_sec": 240,
                "paused": False,
                "finished": False,
                "slide_key": "/slides/slide/bai-1-101",
            },
            now_mono=100.0,
        )
        self.assertTrue(st.has_lesson)
        self.assertEqual(st.total_sec, 240)
        self.assertEqual(st.remaining_seconds(now_mono=100.0), 120)
        self.assertAlmostEqual(st.progress_ratio(now_mono=100.0), 0.5, places=3)
        self.assertEqual(st.format_mmss(now_mono=100.0), "02:00")

        # Counts down smoothly and clamps cleanly at 00:00
        self.assertEqual(st.remaining_seconds(now_mono=130.0), 90)
        self.assertEqual(st.format_mmss(now_mono=130.0), "01:30")
        self.assertEqual(st.remaining_seconds(now_mono=220.0), 0)
        self.assertEqual(st.remaining_seconds(now_mono=500.0), 0)
        self.assertTrue(st.is_finished(now_mono=220.0))
        self.assertEqual(st.progress_ratio(now_mono=220.0), 1.0)
        self.assertEqual(st.format_short(now_mono=220.0), "00:00✓")
        self.assertIn("hết giờ", st.status_note(now_mono=220.0).lower())

    def test_paused_state_freezes_and_resets_on_slide_change_or_clear(self) -> None:
        st = LessonTimerState()
        st.update_from_probe(
            {
                "found": True,
                "source": "ect_countdown",
                "remaining_sec": 180,
                "total_sec": 0,
                "paused": True,
                "finished": False,
                "slide_key": "/slides/slide/bai-1-101",
            },
            now_mono=10.0,
        )
        self.assertEqual(st.total_sec, 180)
        self.assertEqual(st.remaining_seconds(now_mono=10.0), 180)
        self.assertEqual(st.remaining_seconds(now_mono=95.0), 180)
        self.assertFalse(st.is_finished(now_mono=95.0))
        self.assertEqual(st.format_short(now_mono=95.0), "⏸03:00")
        self.assertIn("tạm dừng", st.status_note(now_mono=95.0).lower())

        # Changing slide_key resets total_sec rather than retaining previous lesson max
        st.update_from_probe(
            {
                "found": True,
                "source": "ect_countdown",
                "remaining_sec": 60,
                "total_sec": 0,
                "paused": False,
                "finished": False,
                "slide_key": "/slides/slide/bai-2-102",
            },
            now_mono=100.0,
        )
        self.assertEqual(st.total_sec, 60)
        self.assertEqual(st.remaining_seconds(now_mono=100.0), 60)

        # Leaving lesson page (found=False) clears state
        st.update_from_probe({"found": False}, now_mono=105.0)
        self.assertFalse(st.has_lesson)
        self.assertEqual(st.total_sec, 0)
        self.assertIsNone(st.remaining_seconds(now_mono=105.0))

    def test_needs_attention_and_priority_sort_key(self) -> None:
        st_done = LessonTimerState()
        st_done.update_from_probe(
            {"found": True, "remaining_sec": 0, "finished": True, "slide_key": "a"},
            now_mono=0.0,
        )

        st_paused = LessonTimerState()
        st_paused.update_from_probe(
            {"found": True, "remaining_sec": 400, "paused": True, "slide_key": "b"},
            now_mono=0.0,
        )

        st_soon = LessonTimerState()
        st_soon.update_from_probe(
            {"found": True, "remaining_sec": 30, "paused": False, "slide_key": "c"},
            now_mono=0.0,
        )

        st_later = LessonTimerState()
        st_later.update_from_probe(
            {"found": True, "remaining_sec": 300, "paused": False, "slide_key": "d"},
            now_mono=0.0,
        )

        st_none = LessonTimerState()

        # Attention checks
        self.assertTrue(st_done.needs_attention(0, now_mono=0.0))
        self.assertTrue(st_paused.needs_attention(0, now_mono=0.0))
        self.assertFalse(st_soon.needs_attention(0, now_mono=0.0))
        self.assertTrue(st_soon.needs_attention(1, now_mono=0.0))
        self.assertFalse(st_later.needs_attention(2, now_mono=0.0))
        self.assertTrue(st_later.needs_attention(5, now_mono=0.0))
        self.assertFalse(st_none.needs_attention(5, now_mono=0.0))

        # Priority order: finished < paused < 30s < 5m < no lesson
        keys = [
            st_none.priority_sort_key(0.0),
            st_later.priority_sort_key(0.0),
            st_paused.priority_sort_key(0.0),
            st_soon.priority_sort_key(0.0),
            st_done.priority_sort_key(0.0),
        ]
        self.assertEqual(
            sorted(keys),
            [
                st_done.priority_sort_key(0.0),
                st_paused.priority_sort_key(0.0),
                st_soon.priority_sort_key(0.0),
                st_later.priority_sort_key(0.0),
                st_none.priority_sort_key(0.0),
            ],
        )

    def test_countdown_sort_fifo_and_slide_reset(self) -> None:
        # Build states for 6 tabs covering every tier
        # A: 120s (will reach 0 first at t=120)
        # B: 0s finished early at t=10
        # C: 45s active
        # D: 45s paused (same remaining as C -> preserve original order C before D)
        # E: initialized but no lesson
        # F: uninitialized
        st_a = LessonTimerState()
        st_a.update_from_probe(
            {"found": True, "remaining_sec": 120, "slide_key": "sA"}, now_mono=100.0
        )
        st_b = LessonTimerState()
        st_b.update_from_probe(
            {"found": True, "remaining_sec": 0, "finished": True, "slide_key": "sB"},
            now_mono=10.0,
        )
        st_c = LessonTimerState()
        st_c.update_from_probe(
            {"found": True, "remaining_sec": 45, "paused": False, "slide_key": "sC"},
            now_mono=100.0,
        )
        st_d = LessonTimerState()
        st_d.update_from_probe(
            {"found": True, "remaining_sec": 45, "paused": True, "slide_key": "sD"},
            now_mono=100.0,
        )
        st_e = LessonTimerState()
        st_f = LessonTimerState()

        timers = {
            "A": (True, st_a),
            "B": (True, st_b),
            "C": (True, st_c),
            "D": (True, st_d),
            "E": (True, st_e),
            "F": (False, st_f),
        }
        accounts = ["A", "B", "C", "D", "E", "F"]

        # At t=100: B(00:00) -> C(45s) -> D(45s paused, keeps original index order) -> A(120s) -> E -> F
        self.assertEqual(
            sort_accounts_by_countdown(accounts, lambda x: timers[x], now_mono=100.0),
            ["B", "C", "D", "A", "E", "F"],
        )

        # At t=150: C hits 0 (100+45=145), D stays paused at 45s, A is at 70s
        # B finished at 10.0 < C finished at 145.0 -> FIFO keeps B before C
        self.assertEqual(
            sort_accounts_by_countdown(accounts, lambda x: timers[x], now_mono=150.0),
            ["B", "C", "D", "A", "E", "F"],
        )

        # Even if probe confirms C finished at t=152 (after D or anything else), FIFO estimate preserves t=145.0
        st_c.update_from_probe(
            {"found": True, "remaining_sec": 0, "finished": True, "slide_key": "sC"},
            now_mono=152.0,
        )
        self.assertEqual(st_c.finished_at_mono, 145.0)

        # At t=225: A hits 0 (100+120=220), B=10, C=145, A=220
        self.assertEqual(
            sort_accounts_by_countdown(accounts, lambda x: timers[x], now_mono=225.0),
            ["B", "C", "A", "D", "E", "F"],
        )

        # When B advances to a new slide (240s), B immediately drops to its ascending time slot (240s > D=45s)
        st_b.update_from_probe(
            {"found": True, "remaining_sec": 240, "paused": False, "slide_key": "sB2"},
            now_mono=225.0,
        )
        self.assertIsNone(st_b.finished_at_mono)
        self.assertEqual(
            sort_accounts_by_countdown(accounts, lambda x: timers[x], now_mono=225.0),
            ["C", "A", "D", "B", "E", "F"],
        )


if __name__ == "__main__":
    unittest.main()
