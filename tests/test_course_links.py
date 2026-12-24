"""Unit tests for EcoTek course discovery, URL allowlist, and CourseListState."""

from __future__ import annotations

import json
import unittest

from src.course_links import (
    COURSE_POLL_JS,
    COURSES_URL,
    CourseItem,
    CourseListState,
    build_course_kickoff_js,
    build_course_sync_async_js,
    normalize_course_title_key,
    normalize_course_url,
    parse_courses_payload,
)


class TestCourseLinks(unittest.TestCase):
    def test_normalize_course_url_allowlist(self) -> None:
        self.assertEqual(
            normalize_course_url("/slides/phap-luat-gtdb-12"),
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-12",
        )
        self.assertEqual(
            normalize_course_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1#top"),
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
        )
        self.assertEqual(
            normalize_course_url("//hoclythuyetlaixe.eco-tek.com.vn/slides/mon-2"),
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/mon-2",
        )

        for unsafe in (
            "",
            "#section",
            "javascript:alert(1)",
            "data:text/html,hi",
            "file:///C:/Windows/win.ini",
            "https://evil.example.com/slides/all",
            "//evil.example.com/slides/all",
            "slides/no-leading-slash",
        ):
            self.assertEqual(normalize_course_url(unsafe), "", f"Should reject {unsafe!r}")

    def test_normalize_course_title_key_vietnamese(self) -> None:
        self.assertEqual(
            normalize_course_title_key("  Đạo Đức   Người Lái Xe  "),
            "dao duc nguoi lai xe",
        )
        self.assertEqual(
            normalize_course_title_key("Pháp luật giao thông đường bộ"),
            normalize_course_title_key("Phap luat giao thong duong bo"),
        )

    def test_parse_courses_payload_variants(self) -> None:
        obj = {
            "status": "ready",
            "logged_in": True,
            "courses": [{"title": "Pháp luật GTĐB", "url": "/slides/pl-1", "progress_pct": 50}],
        }
        self.assertEqual(parse_courses_payload(obj), obj)
        self.assertEqual(parse_courses_payload(json.dumps(obj)), obj)
        self.assertEqual(parse_courses_payload(json.dumps(json.dumps(obj))), obj)
        self.assertEqual(parse_courses_payload(None), {"status": "error", "courses": []})
        self.assertEqual(parse_courses_payload("null"), {"status": "error", "courses": []})
        self.assertEqual(parse_courses_payload("{bad"), {"status": "error", "courses": []})

    def test_course_list_state_lifecycle_and_matching(self) -> None:
        st = CourseListState()
        self.assertEqual(
            st.to_dict(),
            {
                "courses": [],
                "current_course_url": "",
                "current_course_title": "",
                "courses_logged_in": True,
                "courses_loading": False,
            },
        )

        # Initial loading state updates current course while marking loading
        self.assertTrue(
            st.update_from_payload(
                {
                    "status": "loading",
                    "logged_in": True,
                    "current_course_url": "/slides/phap-luat-1",
                    "current_course_title": "Pháp luật giao thông",
                }
            )
        )
        self.assertTrue(st.loading)
        self.assertEqual(
            st.current_course_url,
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
        )

        # Ready payload populates deduplicated, validated course items
        ready_payload = {
            "status": "ready",
            "logged_in": True,
            "current_course_url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1/",
            "current_course_title": "Pháp luật giao thông",
            "courses": [
                {
                    "title": "Pháp luật giao thông",
                    "url": "https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-1",
                    "progress_pct": 100,
                    "completed": True,
                },
                {
                    "title": "Pháp luật giao thông (dup)",
                    "url": "/slides/phap-luat-1/",
                    "progress_pct": 100,
                },
                {
                    "title": "Đạo đức người lái xe",
                    "url": "/slides/dao-duc-2",
                    "progress_pct": 40,
                    "completed": False,
                },
                {
                    "title": "Bad external",
                    "url": "https://evil.example/slides/hack",
                },
            ],
        }
        self.assertTrue(st.update_from_payload(ready_payload))
        self.assertFalse(st.loading)
        self.assertTrue(st.fetched_once)
        self.assertEqual(len(st.courses), 2)
        self.assertTrue(st.is_current(st.courses[0]))
        self.assertFalse(st.is_current(st.courses[1]))
        self.assertEqual(st.courses[0].format_label(), "Pháp luật giao thông (100% ✓)")
        self.assertEqual(st.courses[1].format_label(), "Đạo đức người lái xe (40%)")

        # Identical payload reports False (no change)
        self.assertFalse(st.update_from_payload(ready_payload))

        # Lesson page payload updating only current_course_url preserves courses
        self.assertTrue(
            st.update_from_payload(
                {
                    "status": "loading",
                    "logged_in": True,
                    "current_course_url": "/slides/dao-duc-2",
                    "current_course_title": "Đạo đức người lái xe",
                }
            )
        )
        self.assertEqual(len(st.courses), 2)
        self.assertTrue(st.is_current(st.courses[1]))

        # Cross-account matching by canonical path or normalized Vietnamese title
        m_url = st.find_matching_course("https://hoclythuyetlaixe.eco-tek.com.vn/slides/dao-duc-2/")
        self.assertIsNotNone(m_url)
        self.assertEqual(m_url.title, "Đạo đức người lái xe")

        m_title = st.find_matching_course(
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/other-id-99",
            "Dao Duc Nguoi Lai Xe",
        )
        self.assertIsNotNone(m_title)
        self.assertEqual(m_title.url, "https://hoclythuyetlaixe.eco-tek.com.vn/slides/dao-duc-2")

        # Logged out clears courses
        self.assertTrue(st.update_from_payload({"status": "logged_out", "logged_in": False}))
        self.assertFalse(st.logged_in)
        self.assertEqual(st.courses, [])

        st.clear()
        self.assertTrue(st.logged_in)
        self.assertEqual(st.current_course_url, "")

    def test_js_builders_contain_ecotek_selectors(self) -> None:
        self.assertIn("/slides/all?my=1", COURSES_URL)
        kickoff = build_course_kickoff_js(force=True)
        async_js = build_course_sync_async_js(force=False)
        for snippet in (kickoff, COURSE_POLL_JS, async_js):
            self.assertIn(".o_wslides_course_card", snippet)
            self.assertIn("isLoginDocument", snippet)
            self.assertIn("/slides/slide/", snippet)
        self.assertIn("const force = true;", kickoff)
        self.assertTrue(async_js.startswith("async () =>"))


if __name__ == "__main__":
    unittest.main()
