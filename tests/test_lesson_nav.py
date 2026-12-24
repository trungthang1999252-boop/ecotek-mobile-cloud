"""Unit tests for EcoTek lesson switch-button probe and safe click helpers."""

from __future__ import annotations

import json
import unittest

from src.lesson_nav import (
    LESSON_NAV_PROBE_JS,
    LessonNavState,
    build_lesson_nav_click_js,
    normalize_nav_direction,
    parse_nav_click_result,
    parse_nav_probe_result,
    summarize_batch_lesson_switch,
)


class TestLessonNav(unittest.TestCase):
    def test_normalize_nav_direction(self) -> None:
        self.assertEqual(normalize_nav_direction("next"), "next")
        self.assertEqual(normalize_nav_direction(" NEXT "), "next")
        self.assertEqual(normalize_nav_direction("prev"), "prev")
        self.assertEqual(normalize_nav_direction(" Prev "), "prev")
        self.assertIsNone(normalize_nav_direction(""))
        self.assertIsNone(normalize_nav_direction("home"))
        self.assertIsNone(normalize_nav_direction(None))

    def test_parse_probe_and_click_results(self) -> None:
        probe_obj = {
            "found": True,
            "slide_key": "/slides/slide/bai-1-101",
            "prev": {"exists": True, "visible": True, "enabled": True, "label": "Bài trước"},
            "next": {"exists": True, "visible": True, "enabled": False, "label": "Bài tiếp"},
        }
        self.assertEqual(parse_nav_probe_result(probe_obj), probe_obj)
        self.assertEqual(parse_nav_probe_result(json.dumps(probe_obj)), probe_obj)
        self.assertEqual(parse_nav_probe_result(json.dumps(json.dumps(probe_obj))), probe_obj)
        self.assertEqual(parse_nav_probe_result(None), {"found": False})
        self.assertEqual(parse_nav_probe_result("null"), {"found": False})
        self.assertEqual(parse_nav_probe_result("{bad-json"), {"found": False})

        click_obj = {
            "clicked": True,
            "reason": "ok",
            "direction": "next",
            "selector": "#next-slide-button",
            "label": "Bài tiếp",
        }
        self.assertEqual(parse_nav_click_result(click_obj), click_obj)
        self.assertEqual(parse_nav_click_result(json.dumps(click_obj)), click_obj)
        self.assertEqual(parse_nav_click_result(json.dumps(json.dumps(click_obj))), click_obj)
        bad_click = parse_nav_click_result("null")
        self.assertFalse(bad_click["clicked"])
        self.assertEqual(bad_click["reason"], "invalid_response")

    def test_lesson_nav_state_lifecycle_and_change_detection(self) -> None:
        st = LessonNavState()
        self.assertEqual(
            st.to_dict(),
            {
                "has_prev_lesson": False,
                "can_prev_lesson": False,
                "prev_lesson_label": "",
                "has_next_lesson": False,
                "can_next_lesson": False,
                "next_lesson_label": "",
            },
        )

        locked_probe = {
            "found": True,
            "slide_key": "/slides/slide/bai-2-102",
            "prev": {"exists": True, "visible": True, "enabled": True, "label": "Bài trước"},
            "next": {"exists": True, "visible": True, "enabled": False, "label": "Bài tiếp theo"},
        }
        self.assertTrue(st.update_from_probe(locked_probe))
        self.assertTrue(st.has_prev)
        self.assertTrue(st.can_prev)
        self.assertEqual(st.prev_label, "Bài trước")
        self.assertTrue(st.has_next)
        self.assertFalse(st.can_next)
        self.assertEqual(st.next_label, "Bài tiếp theo")

        # Identical probe reports no change
        self.assertFalse(st.update_from_probe(locked_probe))

        # Unlocking next button triggers change
        unlocked_probe = dict(locked_probe)
        unlocked_probe["next"] = {
            "exists": True,
            "visible": True,
            "enabled": True,
            "label": "Bài tiếp theo",
        }
        self.assertTrue(st.update_from_probe(unlocked_probe))
        self.assertTrue(st.can_next)
        self.assertTrue(st.to_dict()["can_next_lesson"])

        # Missing/not found clears state
        self.assertTrue(st.update_from_probe({"found": False}))
        self.assertFalse(st.has_next)
        self.assertFalse(st.can_next)
        self.assertEqual(st.next_label, "")
        self.assertFalse(st.update_from_probe({"found": False}))

        st.clear()
        self.assertEqual(st.slide_key, "")

    def test_js_builders_and_safety_guards(self) -> None:
        for sel in (
            "#next-slide-button",
            "#prev-slide-button",
            ".o_wslides_fs_slide_next",
            ".o_wslides_fs_slide_prev",
            ".o_wslides_button_complete",
            ".o_wslides_fs_sidebar_list",
            "aria-disabled",
        ):
            self.assertIn(sel, LESSON_NAV_PROBE_JS)

        js_next = build_lesson_nav_click_js("next")
        js_prev = build_lesson_nav_click_js("prev")
        self.assertIn('"next"', js_next)
        self.assertIn('"prev"', js_prev)
        self.assertIn("target.click()", js_next)
        self.assertIn('reason: "disabled"', js_next)
        self.assertIn('reason: "hidden"', js_next)
        self.assertIn('reason: "not_found"', js_next)

        with self.assertRaises(ValueError):
            build_lesson_nav_click_js("invalid")

    def test_summarize_batch_lesson_switch(self) -> None:
        empty = summarize_batch_lesson_switch([], "next", open_count=0)
        self.assertEqual(
            empty,
            {
                "ok": False,
                "clicked": False,
                "apply_all": True,
                "switched_count": 0,
                "open_count": 0,
                "skipped_count": 0,
                "reason": "no_open_accounts",
                "label": "",
                "direction": "next",
            },
        )

        mixed = summarize_batch_lesson_switch(
            [
                {"clicked": True, "reason": "ok", "label": "Bài 2", "direction": "next"},
                {"clicked": False, "reason": "disabled", "label": "Bài 3", "direction": "next"},
                {"clicked": True, "reason": "ok", "label": "Bài 4", "direction": "next"},
            ],
            "NEXT",
            open_count=3,
        )
        self.assertTrue(mixed["ok"])
        self.assertTrue(mixed["clicked"])
        self.assertTrue(mixed["apply_all"])
        self.assertEqual(mixed["switched_count"], 2)
        self.assertEqual(mixed["open_count"], 3)
        self.assertEqual(mixed["skipped_count"], 1)
        self.assertEqual(mixed["reason"], "ok")
        self.assertEqual(mixed["label"], "Bài 2")
        self.assertEqual(mixed["direction"], "next")

        all_locked = summarize_batch_lesson_switch(
            [
                {"clicked": False, "reason": "not_found", "label": "", "direction": "next"},
                {"clicked": False, "reason": "disabled", "label": "Bài tiếp", "direction": "next"},
            ],
            "next",
            open_count=2,
        )
        self.assertFalse(all_locked["ok"])
        self.assertFalse(all_locked["clicked"])
        self.assertEqual(all_locked["switched_count"], 0)
        self.assertEqual(all_locked["open_count"], 2)
        self.assertEqual(all_locked["skipped_count"], 2)
        self.assertEqual(all_locked["reason"], "disabled")
        self.assertEqual(all_locked["label"], "Bài tiếp")

        all_missing = summarize_batch_lesson_switch(
            [
                {"clicked": False, "reason": "not_found", "label": "", "direction": "prev"},
                {"clicked": False, "reason": "not_found", "label": "", "direction": "prev"},
            ],
            "prev",
            open_count=2,
        )
        self.assertFalse(all_missing["ok"])
        self.assertEqual(all_missing["reason"], "not_found")
        self.assertEqual(all_missing["direction"], "prev")


if __name__ == "__main__":
    unittest.main()
