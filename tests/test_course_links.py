"""Unit tests for EcoTek course discovery, URL allowlist, and CourseListState."""

from __future__ import annotations

import json
import unittest

from src.course_links import (
    COURSE_POLL_JS,
    COURSES_URL,
    EXTRACT_COURSE_LESSONS_JS,
    CourseItem,
    CourseListState,
    LessonItem,
    build_course_kickoff_js,
    build_course_sync_async_js,
    build_fetch_course_lessons_async_js,
    is_course_channel_url,
    is_lesson_slide_url,
    normalize_course_title_key,
    normalize_course_url,
    parse_course_lessons_payload,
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

        self.assertFalse(
            is_course_channel_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides/all/tag/co-ban-1?my=1")
        )
        self.assertFalse(
            is_course_channel_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides/all/tag/nang-cao-2")
        )
        self.assertTrue(
            is_course_channel_url("https://hoclythuyetlaixe.eco-tek.com.vn/slides/phap-luat-gtdb-1")
        )

    def test_parse_ecotek_courses_html_extracts_percent_and_complete_and_excludes_tags(self) -> None:
        from src.course_links import parse_ecotek_courses_html

        sample_html = """
        <html><body>
          <a href="/slides/all/tag/co-ban-1?my=1">Cơ bản</a>
          <div class="card o_wslides_course_card">
            <div class="card-body">
              <a href="/slides/phap-luat-gtdb-1"><h5 class="card-title">[TT14] Pháp luật GTĐB</h5></a>
            </div>
            <div class="card-footer">
              <div class="progress-bar" aria-valuenow="100" style="width:100%"></div>
              <span class="badge">Complete</span>
            </div>
          </div>
          <div class="card o_wslides_course_card">
            <img src="/course.png" style="width: 100%" />
            <div class="card-body">
              <a href="/slides/dao-duc-nguoi-lai-xe-2"><h5 class="card-title">Đạo đức người lái xe</h5></a>
            </div>
            <div class="card-footer">
              <div class="progress-bar" aria-valuenow="18.4" style="width: 18.4%">18 %</div>
            </div>
          </div>
          <div class="card">
            <div class="card-body">
              <a href="/slides/all/tag/nang-cao-2?my=1"><h5 class="card-title">Nâng cao</h5></a>
            </div>
          </div>
        </body></html>
        """
        logged_in, courses = parse_ecotek_courses_html(sample_html)
        self.assertTrue(logged_in)
        self.assertEqual(len(courses), 2)
        self.assertEqual(courses[0]["title"], "[TT14] Pháp luật GTĐB")
        self.assertEqual(courses[0]["progress_pct"], 100)
        self.assertTrue(courses[0]["completed"])
        self.assertEqual(courses[1]["title"], "Đạo đức người lái xe")
        self.assertEqual(courses[1]["progress_pct"], 18)
        self.assertFalse(courses[1]["completed"])
        self.assertIn("isCoursesIndexPage", build_course_sync_async_js())
        self.assertIn("isCoursesIndexPage", build_course_kickoff_js())

        login_html = '<form class="oe_login_form" action="/web/login"><input name="password"></form>'
        ok_login, cs_login = parse_ecotek_courses_html(login_html)
        self.assertFalse(ok_login)
        self.assertEqual(cs_login, [])

        # Odoo guest navbar page (no form, just /web/login link + public demo courses) must return logged_in=False
        guest_html = """
        <html><body>
          <nav><a href="/web/login">Đăng nhập</a></nav>
          <div class="card"><div class="card-body">
            <a href="/slides/mo-phong-1"><h5 class="card-title">Mô Phỏng</h5></a>
          </div></div>
          <div class="card"><div class="card-body">
            <a href="/slides/phap-luat-gtdb-new-copy-2"><h5 class="card-title">Pháp luật GTDB NEW (copy)</h5></a>
          </div></div>
        </body></html>
        """
        ok_guest, cs_guest = parse_ecotek_courses_html(guest_html)
        self.assertFalse(ok_guest)
        self.assertEqual(cs_guest, [])

        # Logged-in page containing BOTH /web/login (e.g. footer) and /web/session/logout must succeed
        logged_html = """
        <html><body>
          <nav><a href="/web/session/logout">Đăng xuất</a></nav>
          <div class="card o_wslides_course_card"><div class="card-body">
            <a href="/slides/tt14-phap-luat-1"><h5 class="card-title">[TT14] Pháp luật</h5></a>
          </div><div class="card-footer">
            <div class="progress-bar" aria-valuenow="8" style="width: 8%">8%</div>
          </div></div>
          <footer><a href="/web/login">Login</a></footer>
        </body></html>
        """
        ok_logged, cs_logged = parse_ecotek_courses_html(logged_html)
        self.assertTrue(ok_logged)
        self.assertEqual(len(cs_logged), 1)
        self.assertEqual(cs_logged[0]["progress_pct"], 8)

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
                "current_lesson_url": "",
                "current_lesson_title": "",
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
        for snippet in (
            kickoff,
            COURSE_POLL_JS,
            async_js,
            EXTRACT_COURSE_LESSONS_JS,
            build_fetch_course_lessons_async_js("/slides/phap-luat-1"),
        ):
            self.assertIn("isLoginDocument", snippet)
            self.assertIn("/slides/slide/", snippet)
            self.assertIn(".o_wslides_slides_list", snippet)
            self.assertIn(".o_wslides_fs_sidebar_list", snippet)
            self.assertIn("extractLessonsFromDoc", snippet)
            self.assertIn("first_lesson_url", snippet)
        self.assertIn(".o_wslides_course_card", kickoff)
        self.assertIn("const force = true;", kickoff)
        self.assertTrue(async_js.startswith("async () =>"))
        async_js_no_lessons = build_course_sync_async_js(force=False, include_lessons=False)
        self.assertIn("const includeLessons = true;", async_js)
        self.assertIn("const includeLessons = false;", async_js_no_lessons)

    def test_sub_lessons_model_resolution_and_preservation(self) -> None:
        self.assertTrue(is_course_channel_url("/slides/phap-luat-1"))
        self.assertFalse(is_course_channel_url("/slides/all?my=1"))
        self.assertFalse(is_course_channel_url("/slides/slide/bai-1-101"))
        self.assertTrue(is_lesson_slide_url("/slides/slide/bai-1-101?fullscreen=1"))
        self.assertFalse(is_lesson_slide_url("/slides/phap-luat-1"))

        c = CourseItem(
            title="Pháp luật GTĐB",
            url="/slides/phap-luat-1",
            lessons=[
                {"title": "Bài 1: Khái niệm", "url": "/slides/slide/bai-1-101", "completed": True},
                {"title": "Bài 1 dup", "url": "/slides/slide/bai-1-101/", "completed": False},
                {"title": "Bài 2: Quy tắc", "url": "/slides/slide/bai-2-102"},
                {"title": "Bad", "url": "javascript:alert(1)"},
            ],
        )
        self.assertEqual(len(c.lessons), 2)
        self.assertIsInstance(c.lessons[0], LessonItem)
        self.assertEqual(
            c.first_lesson_url,
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-1-101",
        )
        self.assertEqual(c.preferred_entry_url(True), c.first_lesson_url)
        self.assertEqual(c.preferred_entry_url(False), c.url)

        st = CourseListState()
        st.update_from_payload(
            {
                "status": "ready",
                "logged_in": True,
                "courses": [c.to_dict()],
                "current_course_url": "/slides/phap-luat-1",
                "current_lesson_url": "/slides/slide/bai-2-102",
                "current_lesson_title": "Bài 2: Quy tắc",
            }
        )
        self.assertTrue(st.is_current_lesson(st.courses[0].lessons[1]))
        self.assertFalse(st.is_current_lesson(st.courses[0].lessons[0]))

        # Subsequent payload omitting lessons preserves cached sub-lessons
        st.update_from_payload(
            {
                "status": "ready",
                "logged_in": True,
                "courses": [{"title": "Pháp luật GTĐB", "url": "/slides/phap-luat-1", "progress_pct": 50}],
            }
        )
        self.assertEqual(len(st.courses[0].lessons), 2)

        # Resolve course -> defaults to first lesson
        res_first = st.resolve_navigation_target("/slides/phap-luat-1", enter_first_lesson=True)
        self.assertEqual(res_first["url"], c.first_lesson_url)
        self.assertEqual(res_first["course_url"], c.url)
        self.assertFalse(res_first["needs_first_lesson_probe"])

        # Resolve course with enter_first_lesson=False -> stays on course overview
        res_ov = st.resolve_navigation_target("/slides/phap-luat-1", enter_first_lesson=False)
        self.assertEqual(res_ov["url"], c.url)
        self.assertFalse(res_ov["needs_first_lesson_probe"])

        # Resolve unknown course -> needs_first_lesson_probe=True
        res_unknown = st.resolve_navigation_target("/slides/dao-duc-9", enter_first_lesson=True)
        self.assertEqual(
            res_unknown["url"],
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/dao-duc-9",
        )
        self.assertTrue(res_unknown["needs_first_lesson_probe"])

        # Resolve direct sub-lesson URL -> navigates directly to that sub-lesson
        res_sub = st.resolve_navigation_target("/slides/slide/bai-2-102", enter_first_lesson=True)
        self.assertEqual(
            res_sub["url"],
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-2-102",
        )
        self.assertEqual(res_sub["course_url"], c.url)
        self.assertFalse(res_sub["needs_first_lesson_probe"])

        # Merge lessons via update_course_lessons & parse_course_lessons_payload
        parsed = parse_course_lessons_payload(
            json.dumps({"ok": True, "lessons": [{"title": "Bài mới", "url": "/slides/slide/bai-3-103"}]})
        )
        self.assertTrue(parsed["ok"])
        self.assertTrue(st.update_course_lessons("/slides/phap-luat-1", parsed["lessons"]))
        self.assertEqual(
            st.courses[0].first_lesson_url,
            "https://hoclythuyetlaixe.eco-tek.com.vn/slides/slide/bai-3-103",
        )


if __name__ == "__main__":
    unittest.main()
