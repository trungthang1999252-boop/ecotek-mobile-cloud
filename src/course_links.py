"""Read-only EcoTek course discovery, safe URL validation, and course list state."""

from __future__ import annotations

import html as _html
import json
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urljoin, urlparse

from src.config_store import DEFAULT_URL

COURSES_URL = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1"
COURSES_FALLBACK_URL = "https://hoclythuyetlaixe.eco-tek.com.vn/slides"

_DEFAULT_PARSED = urlparse(DEFAULT_URL)
_ALLOWED_HOST = (_DEFAULT_PARSED.hostname or "hoclythuyetlaixe.eco-tek.com.vn").lower()
_MULTI_SPACE_RE = re.compile(r"\s+")


def normalize_course_url(raw_url: object, base_url: str = DEFAULT_URL) -> str:
    """Validate and normalize an EcoTek course URL; return '' if unsafe or off-origin."""
    raw = str(raw_url or "").strip()
    if not raw or raw.startswith("#"):
        return ""
    low = raw.lower()
    if low.startswith(("javascript:", "data:", "vbscript:", "file:", "mailto:", "tel:")):
        return ""

    base = urlparse(base_url or DEFAULT_URL)
    allowed_host = (base.hostname or _ALLOWED_HOST).lower()
    base_origin = f"{base.scheme or 'https'}://{base.netloc or allowed_host}"

    try:
        if raw.startswith("//"):
            candidate = f"{base.scheme or 'https'}:{raw}"
        elif raw.startswith("/"):
            candidate = urljoin(base_origin + "/", raw)
        elif "://" in raw:
            candidate = raw
        else:
            return ""
        parsed = urlparse(candidate)
    except Exception:
        return ""

    if (parsed.scheme or "").lower() not in ("http", "https"):
        return ""
    if (parsed.hostname or "").lower() != allowed_host:
        return ""
    if not parsed.path:
        return ""
    return parsed._replace(fragment="").geturl()


def _canonical_course_path(raw_url: object) -> str:
    norm = normalize_course_url(raw_url)
    if not norm:
        return ""
    try:
        path = (urlparse(norm).path or "/").rstrip("/") or "/"
        return path.lower()
    except Exception:
        return ""


def canonical_course_path(raw_url: object) -> str:
    """Return canonical lowercase path (without query/fragment) for an EcoTek URL."""
    return _canonical_course_path(raw_url)


def is_lesson_slide_url(raw_url: object) -> bool:
    """Return True if raw_url is a valid EcoTek lesson/slide URL."""
    path = _canonical_course_path(raw_url)
    if not path:
        return False
    return ("/slides/slide/" in path) or path.startswith("/slide/")


def is_course_channel_url(raw_url: object) -> bool:
    """Return True if raw_url is an EcoTek course channel URL (not index/slide/tag)."""
    path = _canonical_course_path(raw_url)
    if not path or not path.startswith("/slides/"):
        return False
    if (
        path in ("/slides", "/slides/all", "/slides/my")
        or path.startswith("/slides/all/")
        or path.startswith("/slides/slide/")
        or path.startswith("/slides/tag/")
        or path.startswith("/slides/channel/tag/")
        or path.startswith("/slides/category/")
        or "/tag/" in path
    ):
        return False
    return True


def normalize_course_title_key(title: object) -> str:
    """Normalize a Vietnamese course title for cross-account matching."""
    text = str(title or "").strip()
    if not text:
        return ""
    text = text.replace("đ", "d").replace("Đ", "D")
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    collapsed = _MULTI_SPACE_RE.sub(" ", stripped).strip().lower()
    return collapsed


def _decode_json_payload(raw_result: object) -> object:
    if raw_result is None:
        return None
    data: object = raw_result
    for _ in range(2):
        if not isinstance(data, str):
            break
        text = data.strip()
        if not text or text == "null":
            return None
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return None
    return data


def parse_courses_payload(raw_result: object) -> dict:
    """Decode course probe/fetch output from dict or 1-2x JSON string."""
    data = _decode_json_payload(raw_result)
    if isinstance(data, dict):
        return data
    return {"status": "error", "courses": []}


def parse_course_lessons_payload(raw_result: object) -> dict:
    """Decode course-lessons probe/fetch output from dict or 1-2x JSON string."""
    data = _decode_json_payload(raw_result)
    if isinstance(data, dict):
        return data
    return {"ok": False, "lessons": []}


@dataclass
class LessonItem:
    title: str
    url: str
    completed: bool = False

    def __post_init__(self) -> None:
        self.title = _MULTI_SPACE_RE.sub(" ", str(self.title or "")).strip() or "Bài học"
        self.url = normalize_course_url(self.url)
        self.completed = bool(self.completed)

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "completed": bool(self.completed),
        }

    def format_label(self) -> str:
        if self.completed:
            return f"{self.title} (✓)"
        return self.title


def _normalize_lessons_list(raw_lessons: object) -> list[LessonItem]:
    if not isinstance(raw_lessons, list):
        return []
    out: list[LessonItem] = []
    seen_paths: set[str] = set()
    for entry in raw_lessons:
        if isinstance(entry, LessonItem):
            url = normalize_course_url(entry.url)
            title = str(entry.title or "").strip()
            completed = bool(entry.completed)
        elif isinstance(entry, dict):
            url = normalize_course_url(entry.get("url") or "")
            title = str(entry.get("title") or "").strip()
            completed = bool(entry.get("completed", False))
        else:
            continue
        if not url or not title:
            continue
        canon = _canonical_course_path(url)
        if not canon or canon in seen_paths:
            continue
        seen_paths.add(canon)
        out.append(LessonItem(title=title, url=url, completed=completed))
    return out


@dataclass
class CourseItem:
    title: str
    url: str
    progress_pct: Optional[int] = None
    completed: bool = False
    lessons: list[LessonItem] = field(default_factory=list)
    first_lesson_url: str = ""

    def __post_init__(self) -> None:
        self.title = _MULTI_SPACE_RE.sub(" ", str(self.title or "")).strip() or "Môn học"
        self.url = normalize_course_url(self.url)
        if self.progress_pct is not None:
            try:
                pct = int(self.progress_pct)
                self.progress_pct = max(0, min(100, pct))
            except (TypeError, ValueError):
                self.progress_pct = None
        self.completed = bool(self.completed or (self.progress_pct == 100))
        self.lessons = _normalize_lessons_list(self.lessons)
        self.first_lesson_url = normalize_course_url(self.first_lesson_url)
        if not self.first_lesson_url and self.lessons:
            self.first_lesson_url = self.lessons[0].url

    def is_100_complete(self) -> bool:
        """Return True when course is explicitly marked Complete/Hoàn thành or at 100%."""
        return bool(
            self.completed
            or (self.progress_pct is not None and int(self.progress_pct) >= 100)
        )

    def preferred_entry_url(self, enter_first_lesson: bool = True) -> str:
        """Return the first lesson URL when enter_first_lesson is True and available, else course URL."""
        if enter_first_lesson:
            if self.first_lesson_url:
                return self.first_lesson_url
            if self.lessons:
                return self.lessons[0].url
        return self.url

    def next_uncompleted_lesson(
        self, completed_paths: Optional[set[str]] = None
    ) -> Optional[LessonItem]:
        """Return the first lesson not marked completed on EcoTek or in completed_paths."""
        done = completed_paths or set()
        for ls in self.lessons:
            if ls.completed:
                continue
            lp = _canonical_course_path(ls.url)
            if lp and lp in done:
                continue
            return ls
        return None

    def find_matching_lesson(
        self, target_url: str, target_title: str = ""
    ) -> Optional[LessonItem]:
        target_canon = _canonical_course_path(target_url)
        if target_canon:
            for ls in self.lessons:
                if _canonical_course_path(ls.url) == target_canon:
                    return ls
        title_key = normalize_course_title_key(target_title)
        if title_key:
            for ls in self.lessons:
                if normalize_course_title_key(ls.title) == title_key:
                    return ls
        return None

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "progress_pct": self.progress_pct,
            "completed": bool(self.completed),
            "first_lesson_url": self.first_lesson_url,
            "lessons": [ls.to_dict() for ls in self.lessons],
        }

    def format_label(self) -> str:
        if self.completed and self.progress_pct is not None:
            return f"{self.title} ({self.progress_pct}% ✓)"
        if self.completed:
            return f"{self.title} (✓)"
        if self.progress_pct is not None:
            return f"{self.title} ({self.progress_pct}%)"
        return self.title


class CourseListState:
    """Tracks discovered EcoTek courses, sub-lessons, and active course/lesson for one account."""

    def __init__(self) -> None:
        self.courses: list[CourseItem] = []
        self.current_course_url: str = ""
        self.current_course_title: str = ""
        self.current_lesson_url: str = ""
        self.current_lesson_title: str = ""
        self.logged_in: bool = True
        self.fetched_once: bool = False
        self.loading: bool = False
        self.error: str = ""

    def clear(self) -> None:
        self.courses = []
        self.current_course_url = ""
        self.current_course_title = ""
        self.current_lesson_url = ""
        self.current_lesson_title = ""
        self.logged_in = True
        self.fetched_once = False
        self.loading = False
        self.error = ""

    def _snapshot(self) -> tuple:
        return (
            tuple(
                (
                    c.title,
                    c.url,
                    c.progress_pct,
                    c.completed,
                    c.first_lesson_url,
                    tuple((ls.title, ls.url, ls.completed) for ls in c.lessons),
                )
                for c in self.courses
            ),
            self.current_course_url,
            self.current_course_title,
            self.current_lesson_url,
            self.current_lesson_title,
            self.logged_in,
            self.fetched_once,
            self.loading,
            self.error,
        )

    def _merge_course_lessons(
        self,
        course_url: str,
        raw_lessons: object,
        course_title: str = "",
        first_lesson_url: str = "",
    ) -> bool:
        norm_lessons = _normalize_lessons_list(raw_lessons)
        norm_first = normalize_course_url(first_lesson_url)
        if not norm_first and norm_lessons:
            norm_first = norm_lessons[0].url
        if not norm_lessons and not norm_first:
            return False
        match = self.find_matching_course(course_url, course_title)
        if match is None:
            return False
        changed = False
        if norm_lessons and (
            tuple((ls.title, ls.url, ls.completed) for ls in match.lessons)
            != tuple((ls.title, ls.url, ls.completed) for ls in norm_lessons)
        ):
            match.lessons = norm_lessons
            changed = True
        if norm_first and match.first_lesson_url != norm_first:
            match.first_lesson_url = norm_first
            changed = True
        return changed

    def update_course_lessons(
        self,
        course_url: str,
        raw_lessons: list,
        course_title: str = "",
        first_lesson_url: str = "",
    ) -> bool:
        """Merge discovered sub-lessons into the matching CourseItem. Return True if changed."""
        prev = self._snapshot()
        self._merge_course_lessons(
            course_url,
            raw_lessons,
            course_title=course_title,
            first_lesson_url=first_lesson_url,
        )
        return self._snapshot() != prev

    def update_from_payload(self, payload: dict) -> bool:
        """Update state from JS payload. Return True if any tracked field changed."""
        prev = self._snapshot()
        if not isinstance(payload, dict):
            return False

        status = str(payload.get("status") or "").strip().lower()
        cur_url = normalize_course_url(payload.get("current_course_url") or "")
        cur_title = _MULTI_SPACE_RE.sub(
            " ", str(payload.get("current_course_title") or "")
        ).strip()
        if cur_url:
            self.current_course_url = cur_url
            if cur_title:
                self.current_course_title = cur_title
        elif payload.get("clear_current"):
            self.current_course_url = ""
            self.current_course_title = ""

        cur_lesson_url = normalize_course_url(payload.get("current_lesson_url") or "")
        cur_lesson_title = _MULTI_SPACE_RE.sub(
            " ", str(payload.get("current_lesson_title") or "")
        ).strip()
        if cur_lesson_url:
            self.current_lesson_url = cur_lesson_url
            if cur_lesson_title:
                self.current_lesson_title = cur_lesson_title
        elif payload.get("clear_current") or payload.get("clear_current_lesson"):
            self.current_lesson_url = ""
            self.current_lesson_title = ""

        if status == "logged_out" or payload.get("logged_in") is False:
            self.logged_in = False
            self.loading = False
            self.fetched_once = True
            self.courses = []
            self.error = ""
            return self._snapshot() != prev

        if status == "error":
            self.loading = False
            self.error = str(payload.get("error") or "fetch_error")
            return self._snapshot() != prev

        raw_courses = payload.get("courses")
        has_course_list = isinstance(raw_courses, list)
        if status == "loading" and not (has_course_list and len(raw_courses) > 0):
            self.logged_in = True
            self.loading = True
            self.error = ""
            cl = payload.get("course_lessons")
            if isinstance(cl, dict):
                self._merge_course_lessons(
                    str(cl.get("course_url") or ""),
                    cl.get("lessons"),
                    course_title=str(cl.get("course_title") or ""),
                    first_lesson_url=str(cl.get("first_lesson_url") or ""),
                )
            return self._snapshot() != prev

        if status == "ready" or status == "loading" or has_course_list:
            self.logged_in = True
            self.loading = status == "loading"
            self.error = ""
            if status == "ready":
                self.fetched_once = True
            if has_course_list:
                prev_by_path: dict[str, CourseItem] = {}
                for old_c in self.courses:
                    old_canon = _canonical_course_path(old_c.url)
                    if old_canon:
                        prev_by_path[old_canon] = old_c

                parsed_items: list[CourseItem] = []
                seen_paths: set[str] = set()
                for entry in raw_courses:
                    if not isinstance(entry, dict):
                        continue
                    url = normalize_course_url(entry.get("url") or "")
                    if not url:
                        continue
                    canon = _canonical_course_path(url)
                    if not canon or canon in seen_paths:
                        continue
                    seen_paths.add(canon)
                    title = str(entry.get("title") or "").strip()
                    if not title:
                        continue
                    pct = entry.get("progress_pct")
                    completed = bool(entry.get("completed", False))
                    lessons = _normalize_lessons_list(entry.get("lessons"))
                    first_lesson_url = normalize_course_url(
                        entry.get("first_lesson_url") or ""
                    )
                    old_match = prev_by_path.get(canon)
                    if not lessons and old_match is not None and old_match.lessons:
                        lessons = list(old_match.lessons)
                    if (
                        not first_lesson_url
                        and old_match is not None
                        and old_match.first_lesson_url
                    ):
                        first_lesson_url = old_match.first_lesson_url
                    parsed_items.append(
                        CourseItem(
                            title=title,
                            url=url,
                            progress_pct=pct,
                            completed=completed,
                            lessons=lessons,
                            first_lesson_url=first_lesson_url,
                        )
                    )
                if parsed_items or status == "ready":
                    self.courses = parsed_items
                    if self.current_course_url and not self.current_course_title:
                        match = self.find_matching_course(self.current_course_url)
                        if match is not None:
                            self.current_course_title = match.title

            cl = payload.get("course_lessons")
            if isinstance(cl, dict):
                self._merge_course_lessons(
                    str(cl.get("course_url") or ""),
                    cl.get("lessons"),
                    course_title=str(cl.get("course_title") or ""),
                    first_lesson_url=str(cl.get("first_lesson_url") or ""),
                )

        return self._snapshot() != prev

    def is_current(self, course: CourseItem) -> bool:
        if not self.current_course_url:
            return False
        cur_p = _canonical_course_path(self.current_course_url)
        item_p = _canonical_course_path(course.url)
        return bool(cur_p and item_p and cur_p == item_p)

    def is_current_lesson(self, lesson: LessonItem) -> bool:
        if not self.current_lesson_url:
            return False
        cur_p = _canonical_course_path(self.current_lesson_url)
        item_p = _canonical_course_path(lesson.url)
        return bool(cur_p and item_p and cur_p == item_p)

    def find_matching_course(
        self, target_url: str, target_title: str = ""
    ) -> Optional[CourseItem]:
        """Find matching CourseItem in this account by canonical path first, then normalized title."""
        target_canon = _canonical_course_path(target_url)
        if target_canon:
            for item in self.courses:
                if _canonical_course_path(item.url) == target_canon:
                    return item
        title_key = normalize_course_title_key(target_title)
        if title_key:
            for item in self.courses:
                if normalize_course_title_key(item.title) == title_key:
                    return item
        return None

    def find_matching_lesson(
        self, target_url: str, target_title: str = ""
    ) -> tuple[Optional[CourseItem], Optional[LessonItem]]:
        """Find (parent_course, lesson) matching target_url or target_title."""
        target_canon = _canonical_course_path(target_url)
        if target_canon:
            for course in self.courses:
                for ls in course.lessons:
                    if _canonical_course_path(ls.url) == target_canon:
                        return (course, ls)
        title_key = normalize_course_title_key(target_title)
        if title_key:
            for course in self.courses:
                for ls in course.lessons:
                    if normalize_course_title_key(ls.title) == title_key:
                        return (course, ls)
        return (None, None)

    def resolve_navigation_target(
        self,
        target_url: str,
        target_title: str = "",
        enter_first_lesson: bool = True,
        completed_lesson_paths: Optional[set[str]] = None,
    ) -> dict:
        """Resolve a course/lesson URL into the actual navigation URL and metadata."""
        clean = normalize_course_url(target_url)
        if not clean:
            return {
                "url": "",
                "course_url": "",
                "course_title": "",
                "lesson_url": "",
                "lesson_title": "",
                "needs_first_lesson_probe": False,
            }

        if is_lesson_slide_url(clean):
            parent, matched_ls = self.find_matching_lesson(clean, target_title)
            ls_url = matched_ls.url if matched_ls is not None else clean
            ls_title = (
                matched_ls.title
                if matched_ls is not None
                else str(target_title or "").strip()
            )
            return {
                "url": ls_url,
                "course_url": parent.url if parent is not None else "",
                "course_title": parent.title if parent is not None else "",
                "lesson_url": ls_url,
                "lesson_title": ls_title,
                "needs_first_lesson_probe": False,
            }

        if is_course_channel_url(clean):
            match = self.find_matching_course(clean, target_title)
            c_url = match.url if match is not None else clean
            c_title = (
                match.title
                if match is not None
                else str(target_title or "").strip()
            )
            if enter_first_lesson and match is not None:
                if completed_lesson_paths is not None:
                    nxt_ls = match.next_uncompleted_lesson(completed_lesson_paths)
                    if nxt_ls is not None and is_lesson_slide_url(nxt_ls.url):
                        return {
                            "url": nxt_ls.url,
                            "course_url": c_url,
                            "course_title": c_title,
                            "lesson_url": nxt_ls.url,
                            "lesson_title": nxt_ls.title,
                            "needs_first_lesson_probe": False,
                        }
                first_url = match.preferred_entry_url(enter_first_lesson=True)
                if first_url and is_lesson_slide_url(first_url):
                    first_title = match.lessons[0].title if match.lessons else ""
                    return {
                        "url": first_url,
                        "course_url": c_url,
                        "course_title": c_title,
                        "lesson_url": first_url,
                        "lesson_title": first_title,
                        "needs_first_lesson_probe": False,
                    }
            return {
                "url": c_url,
                "course_url": c_url,
                "course_title": c_title,
                "lesson_url": "",
                "lesson_title": "",
                "needs_first_lesson_probe": bool(enter_first_lesson),
            }

        return {
            "url": clean,
            "course_url": "",
            "course_title": "",
            "lesson_url": "",
            "lesson_title": "",
            "needs_first_lesson_probe": False,
        }

    def to_dict(self) -> dict:
        return {
            "courses": [item.to_dict() for item in self.courses],
            "current_course_url": self.current_course_url,
            "current_course_title": self.current_course_title,
            "current_lesson_url": self.current_lesson_url,
            "current_lesson_title": self.current_lesson_title,
            "courses_logged_in": bool(self.logged_in),
            "courses_loading": bool(self.loading),
        }


_SHARED_COURSE_PARSER_JS = r"""
  const GENERIC_TITLES = new Set([
    "xem", "vào học", "tiếp tục", "bắt đầu", "chi tiết", "học ngay",
    "trang chủ", "khóa học", "tất cả", "tất cả khóa học", "khóa học của tôi",
    "courses", "all courses", "my courses", "home", "đăng nhập", "đăng xuất",
    "login", "logout", "view", "start", "continue"
  ]);
  const CLEAN_SPACE = (s) => String(s || "").replace(/\s+/g, " ").trim();

  const canonicalCoursePath = (href, origin) => {
    if (!href) return "";
    const raw = String(href).trim();
    if (!raw || raw.startsWith("#") || /^(?:javascript|data|mailto|tel|vbscript):/i.test(raw)) {
      return "";
    }
    try {
      const u = new URL(raw, origin || location.origin);
      if (origin && u.origin !== origin) return "";
      const p = (u.pathname || "/").replace(/\/+$/, "") || "/";
      const low = p.toLowerCase();
      if (!low.startsWith("/slides/")) return "";
      if (
        low === "/slides"
        || low === "/slides/all"
        || low === "/slides/my"
        || low.startsWith("/slides/all/")
        || low.startsWith("/slides/slide/")
        || low.startsWith("/slides/tag/")
        || low.startsWith("/slides/channel/tag/")
        || low.startsWith("/slides/category/")
        || low.includes("/tag/")
      ) {
        return "";
      }
      return p;
    } catch (e) {
      return "";
    }
  };

  const toAbsoluteCourseUrl = (href, origin) => {
    const p = canonicalCoursePath(href, origin);
    if (!p) return "";
    try {
      const u = new URL(String(href).trim(), origin || location.origin);
      u.hash = "";
      return u.toString();
    } catch (e) {
      return "";
    }
  };

  const isLoginDocument = (doc, urlStr) => {
    const lowUrl = String(urlStr || "").toLowerCase();
    if (lowUrl.includes("/web/login")) return true;
    if (!doc) return false;
    try {
      if (doc.querySelector('form.oe_login_form, form[action*="/web/login"], input[name="password"]')) {
        return true;
      }
      if (
        doc.querySelector('a[href*="/web/login"]')
        && !doc.querySelector('a[href*="/web/session/logout"], .o_user_menu, .ect_countdown')
      ) {
        return true;
      }
      return false;
    } catch (e) {
      return false;
    }
  };

  const extractProgress = (card) => {
    let progress_pct = null;
    let completed = false;
    if (!card) return { progress_pct, completed };
    try {
      const bar = card.querySelector('.progress-bar[aria-valuenow], .progress-bar');
      if (bar) {
        const av = bar.getAttribute("aria-valuenow");
        if (av !== null && av !== "" && !Number.isNaN(Number(av))) {
          progress_pct = Math.max(0, Math.min(100, Math.round(Number(av))));
        } else {
          const st = String(bar.getAttribute("style") || "");
          const m = st.match(/width\s*:\s*(\d{1,3})\s*%/i);
          if (m) progress_pct = Math.max(0, Math.min(100, parseInt(m[1], 10)));
        }
      }
      if (progress_pct === null) {
        const txt = CLEAN_SPACE(card.textContent || "");
        const pm = txt.match(/\b(\d{1,3})\s*%/);
        if (pm) {
          const val = parseInt(pm[1], 10);
          if (val >= 0 && val <= 100) progress_pct = val;
        }
      }
      if (
        card.querySelector(".o_wslides_channel_completion_completed")
        || progress_pct === 100
        || /\bcompleted?\b|hoàn\s*thành|đã\s*hoàn\s*tất/i.test(CLEAN_SPACE(card.textContent || ""))
      ) {
        completed = true;
        if (progress_pct === null) progress_pct = 100;
      }
    } catch (e) {}
    return { progress_pct, completed };
  };

  const extractCoursesFromDoc = (doc, origin) => {
    if (!doc) return [];
    const out = [];
    const seen = new Set();

    // Tier 1: Course cards on /slides/all or /slides
    try {
      const cards = doc.querySelectorAll(
        ".o_wslides_course_card, .o_wslides_channel_card, .o_wslides_slides_grid .card, .card"
      );
      for (const card of cards) {
        const links = card.querySelectorAll('a[href*="/slides/"]');
        let pickedUrl = "";
        let pickedCanon = "";
        let linkTitle = "";
        for (const a of links) {
          const href = a.getAttribute("href") || a.href || "";
          const canon = canonicalCoursePath(href, origin);
          if (!canon) continue;
          const abs = toAbsoluteCourseUrl(href, origin);
          if (!abs) continue;
          if (!pickedUrl) {
            pickedUrl = abs;
            pickedCanon = canon.toLowerCase();
          }
          const t = CLEAN_SPACE(a.textContent || a.getAttribute("title") || "");
          if (t && t.length >= 3 && !GENERIC_TITLES.has(t.toLowerCase())) {
            linkTitle = t;
            break;
          }
        }
        if (!pickedUrl || seen.has(pickedCanon)) continue;

        let title = "";
        const titleEls = card.querySelectorAll(
          ".card-title, .o_wslides_course_card_title, h5, h4, h3"
        );
        for (const el of titleEls) {
          const t = CLEAN_SPACE(el.textContent || "");
          if (t && t.length >= 3 && !GENERIC_TITLES.has(t.toLowerCase())) {
            title = t;
            break;
          }
        }
        if (!title) title = linkTitle;
        if (!title || title.length < 3 || title.length > 140) continue;
        if (GENERIC_TITLES.has(title.toLowerCase())) continue;

        seen.add(pickedCanon);
        const prog = extractProgress(card);
        out.push({
          title,
          url: pickedUrl,
          progress_pct: prog.progress_pct,
          completed: prog.completed
        });
      }
    } catch (e) {}

    // Tier 2: Direct course anchors fallback
    if (!out.length) {
      try {
        const anchors = doc.querySelectorAll('a[href*="/slides/"]');
        for (const a of anchors) {
          if (a.closest && a.closest(".o_wslides_fs_sidebar_list, .o_wslides_slides_list")) continue;
          const href = a.getAttribute("href") || a.href || "";
          const canon = canonicalCoursePath(href, origin);
          if (!canon) continue;
          const key = canon.toLowerCase();
          if (seen.has(key)) continue;
          const title = CLEAN_SPACE(a.textContent || a.getAttribute("title") || a.getAttribute("aria-label") || "");
          if (!title || title.length < 3 || title.length > 140) continue;
          if (GENERIC_TITLES.has(title.toLowerCase())) continue;
          const abs = toAbsoluteCourseUrl(href, origin);
          if (!abs) continue;
          seen.add(key);
          const card = a.closest ? a.closest(".card, .o_wslides_course_card, li, article") : null;
          const prog = extractProgress(card);
          out.push({
            title,
            url: abs,
            progress_pct: prog.progress_pct,
            completed: prog.completed
          });
        }
      } catch (e) {}
    }

    return out;
  };

  const detectCurrentCourse = (doc, loc) => {
    const origin = (loc && loc.origin) ? loc.origin : location.origin;
    const href = (loc && loc.href) ? loc.href : location.href;
    const directCanon = canonicalCoursePath(href, origin);
    if (directCanon) {
      let title = "";
      try {
        const h1 = doc.querySelector(".o_wslides_course_main h1, h1");
        if (h1) title = CLEAN_SPACE(h1.textContent || "");
      } catch (e) {}
      if (!title && doc && doc.title) {
        title = CLEAN_SPACE(String(doc.title).split("|")[0]);
      }
      return {
        current_course_url: toAbsoluteCourseUrl(href, origin),
        current_course_title: title
      };
    }
    try {
      const sels = [
        'ol.breadcrumb a[href*="/slides/"]',
        '.o_wslides_fs_sidebar_header a[href*="/slides/"]',
        '.o_wslides_lesson_header a[href*="/slides/"]',
        'nav a[href*="/slides/"]',
        'a[href*="/slides/"]'
      ];
      for (const sel of sels) {
        const links = doc.querySelectorAll(sel);
        for (const a of links) {
          const aHref = a.getAttribute("href") || a.href || "";
          const canon = canonicalCoursePath(aHref, origin);
          if (!canon) continue;
          const t = CLEAN_SPACE(a.textContent || a.getAttribute("title") || "");
          if (t && GENERIC_TITLES.has(t.toLowerCase())) continue;
          return {
            current_course_url: toAbsoluteCourseUrl(aHref, origin),
            current_course_title: t
          };
        }
      }
    } catch (e) {}
    return { current_course_url: "", current_course_title: "" };
  };

  const NAV_EXCLUDE_RE = /^(?:bài\s*tiếp|tiếp\s*theo|chuyển\s*bài|kế\s*tiếp|bài\s*sau|bài\s*trước|trước\s*đó|quay\s*lại\s*bài|hoàn\s*thành(?:\s*(?:và|&)\s*tiếp)?|next(?:\s*(?:lesson|slide))?|prev(?:ious)?(?:\s*(?:lesson|slide))?)$/i;
  const LESSON_CTA_RE = /(?:bắt\s*đầu\s*học|vào\s*học|học\s*ngay|tiếp\s*tục\s*học|start\s*(?:course|learning)|continue\s*learning)/i;

  const canonicalLessonPath = (href, origin) => {
    if (!href) return "";
    const raw = String(href).trim();
    if (!raw || raw.startsWith("#") || /^(?:javascript|data|mailto|tel|vbscript):/i.test(raw)) {
      return "";
    }
    try {
      const u = new URL(raw, origin || location.origin);
      if (origin && u.origin !== origin) return "";
      const p = (u.pathname || "/").replace(/\/+$/, "") || "/";
      const low = p.toLowerCase();
      if (
        low === "/slides"
        || low === "/slides/all"
        || low === "/slides/my"
        || low.startsWith("/slides/tag/")
        || low.startsWith("/slides/channel/")
        || low.startsWith("/slides/category/")
      ) {
        return "";
      }
      if (low.includes("/slides/slide/") || low.startsWith("/slide/")) {
        return p;
      }
      return "";
    } catch (e) {
      return "";
    }
  };

  const toAbsoluteLessonUrl = (href, origin) => {
    const p = canonicalLessonPath(href, origin);
    if (!p) return "";
    try {
      const u = new URL(String(href).trim(), origin || location.origin);
      u.hash = "";
      return u.toString();
    } catch (e) {
      return "";
    }
  };

  const isLessonCompletedEl = (container, anchor) => {
    try {
      if (container) {
        if (
          container.classList
          && (container.classList.contains("o_wslides_slide_completed")
            || container.classList.contains("completed"))
        ) {
          return true;
        }
        const dc = String(container.getAttribute("data-completed") || "").toLowerCase();
        if (dc === "true" || dc === "1") return true;
        if (
          container.querySelector(
            '.o_wslides_slide_completed, .fa-check-circle, .text-success .fa-check, [data-completed="True"], [data-completed="1"]'
          )
        ) {
          return true;
        }
      }
      if (anchor && anchor.querySelector) {
        if (anchor.querySelector(".fa-check-circle, .text-success .fa-check")) {
          return true;
        }
      }
    } catch (e) {}
    return false;
  };

  const cleanLessonTitle = (raw) => {
    const t = CLEAN_SPACE(raw || "");
    if (!t) return "";
    return t.slice(0, 140);
  };

  const extractLessonsFromDoc = (doc, origin) => {
    if (!doc) return [];
    const out = [];
    const seen = new Set();

    const pushCandidate = (anchor, container, allowGeneric) => {
      if (!anchor) return;
      const href = anchor.getAttribute("href") || anchor.href || "";
      const canon = canonicalLessonPath(href, origin);
      if (!canon) return;
      const key = canon.toLowerCase();
      if (seen.has(key)) return;
      const abs = toAbsoluteLessonUrl(href, origin);
      if (!abs) return;

      let title = "";
      if (container) {
        try {
          const tEl = container.querySelector(
            ".o_wslides_slides_list_slide_name, .o_wslides_fs_sidebar_list_item_title, .o_wslides_slide_name, span.mr-auto, span.me-auto, .text-truncate"
          );
          if (tEl) title = cleanLessonTitle(tEl.textContent || "");
        } catch (e) {}
      }
      if (!title) {
        title = cleanLessonTitle(
          anchor.getAttribute("title")
            || anchor.getAttribute("aria-label")
            || anchor.textContent
            || ""
        );
      }
      if (!title) return;
      if (NAV_EXCLUDE_RE.test(title)) return;
      if (!allowGeneric && GENERIC_TITLES.has(title.toLowerCase())) return;

      seen.add(key);
      out.push({
        title,
        url: abs,
        completed: isLessonCompletedEl(container, anchor)
      });
    };

    // Tier 1: Course overview slide list
    try {
      const items = doc.querySelectorAll(
        ".o_wslides_slides_list .o_wslides_slides_list_slide, .o_wslides_slides_list li"
      );
      for (const item of items) {
        const a = item.querySelector(
          'a.o_wslides_js_slides_list_slide_link[href*="/slides/slide/"], a[href*="/slides/slide/"], a[href*="/slide/"]'
        );
        if (a) pushCandidate(a, item, false);
      }
      if (!out.length) {
        const directLinks = doc.querySelectorAll(
          'a.o_wslides_js_slides_list_slide_link[href*="/slides/slide/"], .o_wslides_slides_list a[href*="/slides/slide/"]'
        );
        for (const a of directLinks) {
          pushCandidate(a, a.closest ? a.closest("li, .o_wslides_slides_list_slide") : null, false);
        }
      }
    } catch (e) {}

    // Tier 2: Fullscreen lesson sidebar list
    if (!out.length) {
      try {
        const sideItems = doc.querySelectorAll(
          ".o_wslides_fs_sidebar_list .o_wslides_fs_sidebar_list_item, .o_wslides_fs_sidebar_list li"
        );
        for (const item of sideItems) {
          const a = item.querySelector('a[href*="/slides/slide/"], a[href*="/slide/"]');
          if (a) pushCandidate(a, item, false);
        }
        if (!out.length) {
          const sideLinks = doc.querySelectorAll('.o_wslides_fs_sidebar_list a[href*="/slides/slide/"]');
          for (const a of sideLinks) {
            pushCandidate(a, a.closest ? a.closest(".o_wslides_fs_sidebar_list_item, li") : null, false);
          }
        }
      } catch (e) {}
    }

    // Tier 3: General content fallback excluding prev/next/complete navigation buttons
    if (!out.length) {
      try {
        const navExcludeSel =
          '#next-slide-button, #prev-slide-button, .o_wslides_fs_slide_next, .o_wslides_fs_slide_prev, .o_wslides_button_complete, a[rel="next"], a[rel="prev"]';
        const cands = doc.querySelectorAll(
          '#wrap a[href*="/slides/slide/"], main a[href*="/slides/slide/"], .o_wslides_course_main a[href*="/slides/slide/"], a[href*="/slides/slide/"]'
        );
        for (const a of cands) {
          if (a.matches && a.matches(navExcludeSel)) continue;
          if (a.closest && a.closest(navExcludeSel)) continue;
          pushCandidate(a, a.closest ? a.closest("li, .card, tr, div") : null, false);
        }
      } catch (e) {}
    }

    return out;
  };

  const findFirstLessonFallbackUrl = (doc, origin) => {
    if (!doc) return "";
    try {
      const cands = doc.querySelectorAll('a[href*="/slides/slide/"], a[href*="/slide/"]');
      for (const a of cands) {
        const abs = toAbsoluteLessonUrl(a.getAttribute("href") || a.href || "", origin);
        if (!abs) continue;
        const txt = CLEAN_SPACE(a.textContent || a.getAttribute("title") || "");
        if (LESSON_CTA_RE.test(txt)) return abs;
      }
    } catch (e) {}
    return "";
  };

  const detectCurrentLesson = (doc, loc) => {
    const origin = (loc && loc.origin) ? loc.origin : location.origin;
    const href = (loc && loc.href) ? loc.href : location.href;
    const canon = canonicalLessonPath(href, origin);
    if (!canon) {
      return { current_lesson_url: "", current_lesson_title: "" };
    }
    let title = "";
    try {
      const sels = [
        ".o_wslides_fs_sidebar_list_item.active .o_wslides_fs_sidebar_list_item_title",
        ".o_wslides_fs_sidebar_list_item.active a",
        ".o_wslides_lesson_header h1, .o_wslides_lesson_header h2, .o_wslides_lesson_header h3",
        ".o_wslides_fs_slide_name",
        "h1"
      ];
      for (const sel of sels) {
        const el = doc.querySelector(sel);
        if (el) {
          const t = cleanLessonTitle(el.textContent || "");
          if (t && !NAV_EXCLUDE_RE.test(t)) {
            title = t;
            break;
          }
        }
      }
    } catch (e) {}
    if (!title && doc && doc.title) {
      title = cleanLessonTitle(String(doc.title).split("|")[0]);
    }
    return {
      current_lesson_url: toAbsoluteLessonUrl(href, origin),
      current_lesson_title: title
    };
  };

  const getLessonsCacheMap = () => {
    if (!window.__ecotekCourseLessonsCache || typeof window.__ecotekCourseLessonsCache !== "object") {
      window.__ecotekCourseLessonsCache = {};
    }
    return window.__ecotekCourseLessonsCache;
  };

  const setCourseLessonsCache = (courseUrl, lessons, firstUrl) => {
    const key = canonicalCoursePath(courseUrl, location.origin).toLowerCase();
    if (!key) return;
    const cache = getLessonsCacheMap();
    const list = Array.isArray(lessons) ? lessons : [];
    const first = firstUrl || (list.length ? list[0].url : "");
    cache[key] = {
      lessons: list,
      first_lesson_url: first || "",
      ts: Date.now()
    };
  };

  const attachCachedLessons = (courses) => {
    const cache = getLessonsCacheMap();
    const now = Date.now();
    return (Array.isArray(courses) ? courses : []).map((c) => {
      const key = canonicalCoursePath(c.url, location.origin).toLowerCase();
      const entry = key ? cache[key] : null;
      if (entry && (now - Number(entry.ts || 0)) < 180000) {
        return Object.assign({}, c, {
          lessons: Array.isArray(entry.lessons) ? entry.lessons : [],
          first_lesson_url: entry.first_lesson_url || (entry.lessons && entry.lessons[0] ? entry.lessons[0].url : "")
        });
      }
      return Object.assign({}, c, {
        lessons: Array.isArray(c.lessons) ? c.lessons : [],
        first_lesson_url: c.first_lesson_url || ""
      });
    });
  };

  const enrichCoursesWithLessons = async (courses, origin, force) => {
    const list = Array.isArray(courses) ? courses : [];
    if (!list.length) return [];
    const cache = getLessonsCacheMap();
    const now = Date.now();
    const needFetch = [];

    for (const c of list) {
      const key = canonicalCoursePath(c.url, origin).toLowerCase();
      const entry = key ? cache[key] : null;
      if (!force && entry && (now - Number(entry.ts || 0)) < 180000) {
        continue;
      }
      needFetch.push(c);
    }

    const fetchOne = async (course) => {
      try {
        const resp = await fetch(course.url, { credentials: "same-origin" });
        if (!resp.ok) return;
        const htmlText = await resp.text();
        const parser = new DOMParser();
        const doc = parser.parseFromString(htmlText, "text/html");
        if (isLoginDocument(doc, resp.url || course.url)) return;
        const lessons = extractLessonsFromDoc(doc, origin);
        const firstUrl = lessons.length ? lessons[0].url : findFirstLessonFallbackUrl(doc, origin);
        setCourseLessonsCache(course.url, lessons, firstUrl);
      } catch (e) {}
    };

    const concurrency = 2;
    let idx = 0;
    const workers = [];
    for (let w = 0; w < Math.min(concurrency, needFetch.length); w++) {
      workers.push((async () => {
        while (idx < needFetch.length) {
          const item = needFetch[idx++];
          await fetchOne(item);
        }
      })());
    }
    await Promise.all(workers);
    return attachCachedLessons(list);
  };
"""


def build_course_kickoff_js(force: bool = False) -> str:
    """Build synchronous WebView2 script that returns cached/page courses or starts background fetch."""
    force_js = "true" if force else "false"
    return (
        "(() => {\n"
        + _SHARED_COURSE_PARSER_JS
        + f"\n  const force = {force_js};\n"
        + r"""
  const cur = detectCurrentCourse(document, location);
  const curLesson = detectCurrentLesson(document, location);
  const docLessons = extractLessonsFromDoc(document, location.origin);
  const docFirstUrl = docLessons.length ? docLessons[0].url : findFirstLessonFallbackUrl(document, location.origin);
  if (cur.current_course_url && (docLessons.length > 0 || docFirstUrl)) {
    setCourseLessonsCache(cur.current_course_url, docLessons, docFirstUrl);
  }
  const curLessonsPayload = (cur.current_course_url && (docLessons.length > 0 || docFirstUrl))
    ? {
        course_lessons: {
          course_url: cur.current_course_url,
          course_title: cur.current_course_title || "",
          first_lesson_url: docFirstUrl || "",
          lessons: docLessons
        }
      }
    : {};

  if (isLoginDocument(document, location.href)) {
    window.__ecotekCoursesCache = {
      status: "logged_out",
      logged_in: false,
      courses: [],
      ts: Date.now()
    };
    return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur, curLesson);
  }

  const curPathLow = (location.pathname || "/").replace(/\/+$/, "").toLowerCase() || "/";
  const isCoursesIndexPage = (curPathLow === "/slides" || curPathLow === "/slides/all" || curPathLow === "/slides/my");
  const pageCourses = isCoursesIndexPage ? extractCoursesFromDoc(document, location.origin) : [];
  if (pageCourses.length > 0) {
    const withCached = attachCachedLessons(pageCourses);
    const cacheMap = getLessonsCacheMap();
    const now = Date.now();
    const allHaveFreshLessons = !force && withCached.every((c) => {
      const k = canonicalCoursePath(c.url, location.origin).toLowerCase();
      const ent = k ? cacheMap[k] : null;
      return Boolean(ent && (now - Number(ent.ts || 0)) < 180000);
    });
    if (allHaveFreshLessons) {
      window.__ecotekCoursesCache = {
        status: "ready",
        logged_in: true,
        courses: withCached,
        ts: Date.now()
      };
      return Object.assign({ status: "ready", logged_in: true, courses: withCached }, cur, curLesson, curLessonsPayload);
    }
    const existingCache = window.__ecotekCoursesCache;
    if (existingCache && existingCache.status === "loading" && (Date.now() - Number(existingCache.startedAt || 0)) < 15000) {
      return Object.assign({ status: "loading", logged_in: true, courses: withCached }, cur, curLesson, curLessonsPayload);
    }
    window.__ecotekCoursesCache = {
      status: "loading",
      logged_in: true,
      courses: withCached,
      startedAt: Date.now()
    };
    (async () => {
      try {
        const enriched = await enrichCoursesWithLessons(pageCourses, location.origin, force);
        window.__ecotekCoursesCache = {
          status: "ready",
          logged_in: true,
          courses: enriched,
          ts: Date.now()
        };
      } catch (e) {
        window.__ecotekCoursesCache = {
          status: "ready",
          logged_in: true,
          courses: attachCachedLessons(pageCourses),
          ts: Date.now()
        };
      }
    })();
    return Object.assign({ status: "loading", logged_in: true, courses: withCached }, cur, curLesson, curLessonsPayload);
  }

  const cache = window.__ecotekCoursesCache;
  if (!force && cache && cache.status === "ready" && (Date.now() - Number(cache.ts || 0)) < 180000) {
    return Object.assign(
      { status: "ready", logged_in: Boolean(cache.logged_in), courses: attachCachedLessons(cache.courses || []) },
      cur,
      curLesson,
      curLessonsPayload
    );
  }
  if (cache && cache.status === "loading" && (Date.now() - Number(cache.startedAt || 0)) < 15000) {
    return Object.assign({ status: "loading", logged_in: true }, cur, curLesson, curLessonsPayload);
  }

  window.__ecotekCoursesCache = {
    status: "loading",
    logged_in: true,
    courses: [],
    startedAt: Date.now()
  };

  (async () => {
    const fetchCourseDoc = async (urlPath) => {
      const resp = await fetch(urlPath, { credentials: "same-origin" });
      if (!resp.ok) return { ok: false, loggedOut: false, courses: [] };
      const htmlText = await resp.text();
      const parser = new DOMParser();
      const doc = parser.parseFromString(htmlText, "text/html");
      if (isLoginDocument(doc, resp.url || urlPath)) {
        return { ok: false, loggedOut: true, courses: [] };
      }
      return {
        ok: true,
        loggedOut: false,
        courses: extractCoursesFromDoc(doc, location.origin)
      };
    };

    try {
      let res = await fetchCourseDoc("/slides/all?my=1");
      if (res.loggedOut) {
        window.__ecotekCoursesCache = { status: "logged_out", logged_in: false, courses: [], ts: Date.now() };
        return;
      }
      if (!res.ok) {
        const fb = await fetchCourseDoc("/slides");
        if (fb.loggedOut) {
          window.__ecotekCoursesCache = { status: "logged_out", logged_in: false, courses: [], ts: Date.now() };
          return;
        }
        if (fb.ok && fb.courses.length) res = fb;
      }
      const enriched = res.ok
        ? await enrichCoursesWithLessons(res.courses || [], location.origin, force)
        : [];
      window.__ecotekCoursesCache = {
        status: res.ok ? "ready" : "error",
        logged_in: true,
        courses: enriched,
        ts: Date.now()
      };
    } catch (e) {
      window.__ecotekCoursesCache = {
        status: "error",
        logged_in: true,
        courses: [],
        error: String(e || "fetch_error"),
        ts: Date.now()
      };
    }
  })();

  return Object.assign({ status: "loading", logged_in: true }, cur, curLesson, curLessonsPayload);
})();"""
    )


COURSE_POLL_JS = (
    "(() => {\n"
    + _SHARED_COURSE_PARSER_JS
    + r"""
  const cur = detectCurrentCourse(document, location);
  const curLesson = detectCurrentLesson(document, location);
  if (isLoginDocument(document, location.href)) {
    return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur, curLesson);
  }
  const cache = window.__ecotekCoursesCache;
  if (!cache) {
    return Object.assign({ status: "loading", logged_in: true }, cur, curLesson);
  }
  if (cache.status === "loading") {
    const partial = Array.isArray(cache.courses) ? attachCachedLessons(cache.courses) : [];
    return Object.assign({ status: "loading", logged_in: true, courses: partial }, cur, curLesson);
  }
  return Object.assign(
    {
      status: cache.status || "ready",
      logged_in: cache.logged_in !== false,
      courses: Array.isArray(cache.courses) ? attachCachedLessons(cache.courses) : [],
      error: cache.error || ""
    },
    cur,
    curLesson
  );
})();"""
)


def build_course_sync_async_js(force: bool = False, include_lessons: bool = True) -> str:
    """Build Playwright-compatible async JS expression that fetches and parses EcoTek courses + lessons."""
    force_js = "true" if force else "false"
    include_lessons_js = "true" if include_lessons else "false"
    return (
        "async () => {\n"
        + _SHARED_COURSE_PARSER_JS
        + f"\n  const force = {force_js};\n  const includeLessons = {include_lessons_js};\n"
        + r"""
  const cur = detectCurrentCourse(document, location);
  const curLesson = detectCurrentLesson(document, location);
  const docLessons = extractLessonsFromDoc(document, location.origin);
  const docFirstUrl = docLessons.length ? docLessons[0].url : findFirstLessonFallbackUrl(document, location.origin);
  if (cur.current_course_url && (docLessons.length > 0 || docFirstUrl)) {
    setCourseLessonsCache(cur.current_course_url, docLessons, docFirstUrl);
  }
  const curLessonsPayload = (cur.current_course_url && (docLessons.length > 0 || docFirstUrl))
    ? {
        course_lessons: {
          course_url: cur.current_course_url,
          course_title: cur.current_course_title || "",
          first_lesson_url: docFirstUrl || "",
          lessons: docLessons
        }
      }
    : {};

  if (isLoginDocument(document, location.href)) {
    window.__ecotekCoursesCache = {
      status: "logged_out",
      logged_in: false,
      courses: [],
      ts: Date.now()
    };
    return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur, curLesson);
  }

  const curPathLow = (location.pathname || "/").replace(/\/+$/, "").toLowerCase() || "/";
  const isCoursesIndexPage = (curPathLow === "/slides" || curPathLow === "/slides/all" || curPathLow === "/slides/my");
  const pageCourses = isCoursesIndexPage ? extractCoursesFromDoc(document, location.origin) : [];
  if (pageCourses.length > 0) {
    const enrichedPage = includeLessons
      ? await enrichCoursesWithLessons(pageCourses, location.origin, force)
      : attachCachedLessons(pageCourses);
    window.__ecotekCoursesCache = {
      status: "ready",
      logged_in: true,
      courses: enrichedPage,
      ts: Date.now()
    };
    return Object.assign({ status: "ready", logged_in: true, courses: enrichedPage }, cur, curLesson, curLessonsPayload);
  }

  const cache = window.__ecotekCoursesCache;
  if (!force && cache && cache.status === "ready" && (Date.now() - Number(cache.ts || 0)) < 180000) {
    return Object.assign(
      { status: "ready", logged_in: Boolean(cache.logged_in), courses: attachCachedLessons(cache.courses || []) },
      cur,
      curLesson,
      curLessonsPayload
    );
  }

  const fetchCourseDoc = async (urlPath) => {
    const resp = await fetch(urlPath, { credentials: "same-origin" });
    if (!resp.ok) return { ok: false, loggedOut: false, courses: [] };
    const htmlText = await resp.text();
    const parser = new DOMParser();
    const doc = parser.parseFromString(htmlText, "text/html");
    if (isLoginDocument(doc, resp.url || urlPath)) {
      return { ok: false, loggedOut: true, courses: [] };
    }
    return {
      ok: true,
      loggedOut: false,
      courses: extractCoursesFromDoc(doc, location.origin)
    };
  };

  try {
    let res = await fetchCourseDoc("/slides/all?my=1");
    if (res.loggedOut) {
      window.__ecotekCoursesCache = { status: "logged_out", logged_in: false, courses: [], ts: Date.now() };
      return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur, curLesson);
    }
    if (!res.ok) {
      const fb = await fetchCourseDoc("/slides");
      if (fb.loggedOut) {
        window.__ecotekCoursesCache = { status: "logged_out", logged_in: false, courses: [], ts: Date.now() };
        return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur, curLesson);
      }
      if (fb.ok && fb.courses.length) res = fb;
    }
    const enriched = res.ok
      ? (includeLessons
        ? await enrichCoursesWithLessons(res.courses || [], location.origin, force)
        : attachCachedLessons(res.courses || []))
      : [];
    const payload = {
      status: res.ok ? "ready" : "error",
      logged_in: true,
      courses: enriched,
      ts: Date.now()
    };
    window.__ecotekCoursesCache = payload;
    return Object.assign(
      { status: payload.status, logged_in: true, courses: payload.courses },
      cur,
      curLesson,
      curLessonsPayload
    );
  } catch (e) {
    return Object.assign(
      { status: "error", logged_in: true, courses: [], error: String(e || "fetch_error") },
      cur,
      curLesson,
      curLessonsPayload
    );
  }
}"""
    )


EXTRACT_COURSE_LESSONS_JS = (
    "(() => {\n"
    + _SHARED_COURSE_PARSER_JS
    + r"""
  const cur = detectCurrentCourse(document, location);
  const curLesson = detectCurrentLesson(document, location);
  const lessons = extractLessonsFromDoc(document, location.origin);
  const firstUrl = lessons.length ? lessons[0].url : findFirstLessonFallbackUrl(document, location.origin);
  const firstTitle = lessons.length ? lessons[0].title : "";
  if (cur.current_course_url && (lessons.length > 0 || firstUrl)) {
    setCourseLessonsCache(cur.current_course_url, lessons, firstUrl);
  }
  return {
    ok: Boolean(lessons.length > 0 || firstUrl),
    course_url: cur.current_course_url || "",
    course_title: cur.current_course_title || "",
    current_lesson_url: curLesson.current_lesson_url || "",
    current_lesson_title: curLesson.current_lesson_title || "",
    first_lesson_url: firstUrl || "",
    first_lesson_title: firstTitle || "",
    lessons
  };
})();"""
)


def build_fetch_course_lessons_async_js(course_url: str) -> str:
    """Build Playwright async JS that fetches a course page and extracts its ordered sub-lessons."""
    clean = normalize_course_url(course_url)
    if not clean:
        raise ValueError(f"Invalid course URL: {course_url!r}")
    url_js = json.dumps(clean)
    return (
        "async () => {\n"
        + _SHARED_COURSE_PARSER_JS
        + f"\n  const targetUrl = {url_js};\n"
        + r"""
  if (isLoginDocument(document, location.href)) {
    return { ok: false, logged_in: false, course_url: targetUrl, first_lesson_url: "", lessons: [] };
  }
  const targetCanon = canonicalCoursePath(targetUrl, location.origin).toLowerCase();
  const curCanon = canonicalCoursePath(location.href, location.origin).toLowerCase();
  if (targetCanon && curCanon === targetCanon) {
    const lessons = extractLessonsFromDoc(document, location.origin);
    const firstUrl = lessons.length ? lessons[0].url : findFirstLessonFallbackUrl(document, location.origin);
    if (lessons.length > 0 || firstUrl) {
      setCourseLessonsCache(targetUrl, lessons, firstUrl);
      return { ok: true, logged_in: true, course_url: targetUrl, first_lesson_url: firstUrl || "", lessons };
    }
  }
  try {
    const resp = await fetch(targetUrl, { credentials: "same-origin" });
    if (!resp.ok) {
      return { ok: false, logged_in: true, course_url: targetUrl, first_lesson_url: "", lessons: [], error: "http_" + resp.status };
    }
    const htmlText = await resp.text();
    const parser = new DOMParser();
    const doc = parser.parseFromString(htmlText, "text/html");
    if (isLoginDocument(doc, resp.url || targetUrl)) {
      return { ok: false, logged_in: false, course_url: targetUrl, first_lesson_url: "", lessons: [] };
    }
    const lessons = extractLessonsFromDoc(doc, location.origin);
    const firstUrl = lessons.length ? lessons[0].url : findFirstLessonFallbackUrl(doc, location.origin);
    setCourseLessonsCache(targetUrl, lessons, firstUrl);
    return { ok: true, logged_in: true, course_url: targetUrl, first_lesson_url: firstUrl || "", lessons };
  } catch (e) {
    return { ok: false, logged_in: true, course_url: targetUrl, first_lesson_url: "", lessons: [], error: String(e || "fetch_error") };
  }
}"""
    )


_GENERIC_TITLE_KEYS = {
    "xem", "vao hoc", "tiep tuc", "bat dau", "chi tiet", "hoc ngay",
    "trang chu", "khoa hoc", "tat ca", "tat ca khoa hoc", "khoa hoc cua toi",
    "courses", "all courses", "my courses", "home", "dang nhap", "dang xuat",
    "login", "logout", "view", "start", "continue",
}
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_HTML_LOGIN_FORM_RE = re.compile(
    r'class=["\'][^"\']*oe_login_form|form[^>]+action=["\'][^"\']*/web/login|input[^>]+name=["\']password["\']',
    re.IGNORECASE,
)
_HTML_LOGIN_LINK_RE = re.compile(
    r'href=["\'][^"\']*/web/login(?:\?|["\'])',
    re.IGNORECASE,
)
_HTML_LOGGED_IN_MARKER_RE = re.compile(
    r"/web/session/logout|o_user_menu|ect_countdown|o_wslides_channel_completion",
    re.IGNORECASE,
)
_HTML_COMPLETE_RE = re.compile(
    r"o_wslides_channel_completion_completed",
    re.IGNORECASE,
)
_HTML_COMPLETE_TEXT_RE = re.compile(
    r"\bcompleted?\b|hoàn\s*thành|đã\s*hoàn\s*tất",
    re.IGNORECASE,
)
_HTML_PROGRESS_BAR_TAG_RE = re.compile(
    r"<[^>]*\b(?:progress-bar|progressbar)\b[^>]*>",
    re.IGNORECASE,
)
_HTML_ARIA_PCT_RE = re.compile(r'aria-valuenow=["\'](\d{1,3}(?:\.\d+)?)["\']', re.IGNORECASE)
_HTML_WIDTH_PCT_RE = re.compile(r"width\s*:\s*(\d{1,3}(?:\.\d+)?)\s*%", re.IGNORECASE)
_HTML_TEXT_PCT_RE = re.compile(r"\b(\d{1,3})\s*%")
_HTML_HREF_SLIDES_RE = re.compile(
    r'<a\b[^>]*\bhref=["\']([^"\']*?/slides/[^"\']*)["\'][^>]*>(.*?)</a>',
    re.IGNORECASE | re.DOTALL,
)
_HTML_CARD_TITLE_RE = re.compile(
    r'<(?:h[345]|div|span|a)\b[^>]*class=["\'][^"\']*(?:card-title|o_wslides_course_card_title)[^"\']*["\'][^>]*>(.*?)</(?:h[345]|div|span|a)>',
    re.IGNORECASE | re.DOTALL,
)
_HTML_HEADING_RE = re.compile(r"<h[345]\b[^>]*>(.*?)</h[345]>", re.IGNORECASE | re.DOTALL)


def _strip_html_text(fragment: str) -> str:
    return _MULTI_SPACE_RE.sub(
        " ", _html.unescape(_HTML_TAG_RE.sub(" ", str(fragment or "")))
    ).strip()


def _extract_card_progress_html(card_html: str, card_text: str) -> tuple[Optional[int], bool]:
    pct: Optional[int] = None
    bar_tags = _HTML_PROGRESS_BAR_TAG_RE.findall(card_html)
    for tag in bar_tags:
        m_aria = _HTML_ARIA_PCT_RE.search(tag)
        if m_aria:
            pct = max(0, min(100, int(round(float(m_aria.group(1))))))
            break
    if pct is None:
        for tag in bar_tags:
            m_w = _HTML_WIDTH_PCT_RE.search(tag)
            if m_w:
                pct = max(0, min(100, int(round(float(m_w.group(1))))))
                break
    if pct is None:
        m_aria_any = _HTML_ARIA_PCT_RE.search(card_html)
        if m_aria_any:
            pct = max(0, min(100, int(round(float(m_aria_any.group(1))))))
    if pct is None:
        m_t = _HTML_TEXT_PCT_RE.search(card_text)
        if m_t:
            val = int(m_t.group(1))
            if 0 <= val <= 100:
                pct = val
    completed = bool(
        (pct is not None and pct >= 100)
        or _HTML_COMPLETE_RE.search(card_html)
        or _HTML_COMPLETE_TEXT_RE.search(card_text)
    )
    if completed and pct is None:
        pct = 100
    return (pct, completed)


def _split_course_card_chunks(html_text: str) -> list[str]:
    """Split EcoTek /slides/all HTML into rough card chunks without external HTML deps."""
    marker_re = re.compile(
        r'<div\b[^>]*class=["\'](?:[^"\']*\s)?(?:o_wslides_course_card|o_wslides_channel_card|card)(?:\s[^"\']*)?["\']',
        re.IGNORECASE,
    )
    positions = [m.start() for m in marker_re.finditer(html_text)]
    if not positions:
        return []
    chunks: list[str] = []
    for idx, start in enumerate(positions):
        end = positions[idx + 1] if idx + 1 < len(positions) else min(len(html_text), start + 6000)
        chunks.append(html_text[start : min(end, start + 6000)])
    return chunks


def parse_ecotek_courses_html(
    html_text: str, base_url: str = DEFAULT_URL
) -> tuple[bool, list[dict]]:
    """Parse EcoTek /slides/all?my=1 HTML into (logged_in, course_dicts)."""
    raw = str(html_text or "")
    if not raw.strip():
        return (True, [])
    if _HTML_LOGIN_FORM_RE.search(raw):
        return (False, [])
    if _HTML_LOGIN_LINK_RE.search(raw) and not _HTML_LOGGED_IN_MARKER_RE.search(raw):
        return (False, [])

    out: list[dict] = []
    seen_paths: set[str] = set()

    chunks = _split_course_card_chunks(raw)
    if chunks:
        for chunk in chunks:
            picked_url = ""
            picked_canon = ""
            anchor_title = ""
            for m_a in _HTML_HREF_SLIDES_RE.finditer(chunk):
                href = _html.unescape(m_a.group(1) or "")
                abs_url = normalize_course_url(href, base_url=base_url)
                if not abs_url or not is_course_channel_url(abs_url):
                    continue
                canon = canonical_course_path(abs_url)
                if not canon:
                    continue
                if not picked_url:
                    picked_url = abs_url
                    picked_canon = canon
                txt = _strip_html_text(m_a.group(2) or "")
                t_key = normalize_course_title_key(txt)
                if txt and len(txt) >= 3 and t_key not in _GENERIC_TITLE_KEYS:
                    anchor_title = txt
                    break
            if not picked_url or picked_canon in seen_paths:
                continue

            title = ""
            for pat in (_HTML_CARD_TITLE_RE, _HTML_HEADING_RE):
                for m_t in pat.finditer(chunk):
                    t = _strip_html_text(m_t.group(1) or "")
                    if t and len(t) >= 3 and normalize_course_title_key(t) not in _GENERIC_TITLE_KEYS:
                        title = t
                        break
                if title:
                    break
            if not title:
                title = anchor_title
            if not title or len(title) < 3 or len(title) > 140:
                continue
            if normalize_course_title_key(title) in _GENERIC_TITLE_KEYS:
                continue

            card_text = _strip_html_text(chunk)
            pct, completed = _extract_card_progress_html(chunk, card_text)
            seen_paths.add(picked_canon)
            out.append(
                {
                    "title": title,
                    "url": picked_url,
                    "progress_pct": pct,
                    "completed": completed,
                }
            )

    if not out:
        for m_a in _HTML_HREF_SLIDES_RE.finditer(raw):
            href = _html.unescape(m_a.group(1) or "")
            abs_url = normalize_course_url(href, base_url=base_url)
            if not abs_url or not is_course_channel_url(abs_url):
                continue
            canon = canonical_course_path(abs_url)
            if not canon or canon in seen_paths:
                continue
            title = _strip_html_text(m_a.group(2) or "")
            if not title or len(title) < 3 or len(title) > 140:
                continue
            if normalize_course_title_key(title) in _GENERIC_TITLE_KEYS:
                continue
            win_s = max(0, m_a.start() - 200)
            win_e = min(len(raw), m_a.end() + 600)
            snippet = raw[win_s:win_e]
            pct, completed = _extract_card_progress_html(snippet, _strip_html_text(snippet))
            seen_paths.add(canon)
            out.append(
                {
                    "title": title,
                    "url": abs_url,
                    "progress_pct": pct,
                    "completed": completed,
                }
            )

    return (True, out)
