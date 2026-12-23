"""Unit tests for switch-button and scroll position pinning."""

from __future__ import annotations

import unittest

from src.scroll_pin import (
    SCROLL_PIN_CAPTURE_JS,
    SCROLL_PIN_OBSERVER_JS,
    ScrollPinState,
    build_scroll_restore_js,
    is_lesson_url,
)


class TestScrollPin(unittest.TestCase):
    def test_is_lesson_url(self) -> None:
        self.assertTrue(
            is_lesson_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-123")
        )
        self.assertTrue(
            is_lesson_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-124?fullscreen=1")
        )
        self.assertTrue(is_lesson_url("https://example.com/slide/demo-5"))

        self.assertFalse(is_lesson_url(""))
        self.assertFalse(is_lesson_url("https://hoclythuyetlaixe.eco-tek.com.vn/"))
        self.assertFalse(is_lesson_url("https://hoclythuyetlaixe.eco-tek.com.vn/web/login"))
        self.assertFalse(is_lesson_url("https://hoclythuyetlaixe.eco-tek.com.vn/web/signup"))
        self.assertFalse(is_lesson_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides"))

    def test_scroll_pin_state_lifecycle(self) -> None:
        st = ScrollPinState()
        self.assertFalse(st.pinned)

        # Ignore top-of-page unanchored noise
        self.assertFalse(
            st.update_from_capture(
                {
                    "pinned": False,
                    "anchored": False,
                    "scroll_x": 0,
                    "scroll_y": 10,
                    "ts": 1000,
                }
            )
        )
        self.assertFalse(st.pinned)

        # Accept anchored switch button capture even at scroll_y=0
        self.assertTrue(
            st.update_from_capture(
                {
                    "pinned": True,
                    "anchored": True,
                    "anchor_selector": "#next-slide-button",
                    "anchor_vx": 220,
                    "anchor_vy": 410,
                    "scroll_x": 0,
                    "scroll_y": 0,
                    "container_hint": "#wrapwrap",
                    "ts": 2000,
                }
            )
        )
        self.assertTrue(st.pinned)
        self.assertTrue(st.anchored)
        self.assertEqual(st.anchor_selector, "#next-slide-button")
        self.assertEqual((st.anchor_vx, st.anchor_vy), (220.0, 410.0))
        self.assertEqual(st.container_hint, "#wrapwrap")

        # Ignore stale older timestamp
        self.assertFalse(
            st.update_from_capture(
                {
                    "pinned": True,
                    "anchored": False,
                    "scroll_y": 999,
                    "ts": 1500,
                }
            )
        )
        self.assertEqual(st.scroll_y, 0.0)

        # Update with fresher scrolled position
        self.assertTrue(
            st.update_from_capture(
                {
                    "pinned": True,
                    "anchored": False,
                    "scroll_x": 20,
                    "scroll_y": 540,
                    "container_hint": "window",
                    "ts": 3000,
                }
            )
        )
        self.assertFalse(st.anchored)
        self.assertEqual((st.scroll_x, st.scroll_y), (20.0, 540.0))
        d = st.to_js_dict()
        self.assertTrue(d["pinned"])
        self.assertEqual(d["scroll_y"], 540.0)

        st.clear()
        self.assertFalse(st.pinned)
        self.assertEqual(st.ts, 0.0)

    def test_js_builders(self) -> None:
        self.assertIn("__ecotekPinObserverInstalled", SCROLL_PIN_OBSERVER_JS)
        self.assertIn("__ecotekPinHelpers", SCROLL_PIN_CAPTURE_JS)

        st = ScrollPinState()
        st.update_from_capture(
            {
                "anchored": True,
                "anchor_selector": "#next-slide-button",
                "anchor_vx": 150,
                "anchor_vy": 300,
                "scroll_y": 420,
                "ts": 5000,
            }
        )
        restore_js = build_scroll_restore_js(st.to_js_dict())
        self.assertIn("#next-slide-button", restore_js)
        self.assertIn("__ecotekRestoringPin", restore_js)
        self.assertIn("sessionStorage", restore_js)

        clear_js = build_scroll_restore_js(None, clear_storage=True)
        self.assertIn("removeItem", clear_js)


if __name__ == "__main__":
    unittest.main()
