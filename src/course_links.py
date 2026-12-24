"""Read-only EcoTek course discovery, safe URL validation, and course list state."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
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


@dataclass
class CourseItem:
    title: str
    url: str
    progress_pct: Optional[int] = None
    completed: bool = False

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

    def to_dict(self) -> dict:
        return {
            "title": self.title,
            "url": self.url,
            "progress_pct": self.progress_pct,
            "completed": bool(self.completed),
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
    """Tracks discovered EcoTek courses and the active course for one account."""

    def __init__(self) -> None:
        self.courses: list[CourseItem] = []
        self.current_course_url: str = ""
        self.current_course_title: str = ""
        self.logged_in: bool = True
        self.fetched_once: bool = False
        self.loading: bool = False
        self.error: str = ""

    def clear(self) -> None:
        self.courses = []
        self.current_course_url = ""
        self.current_course_title = ""
        self.logged_in = True
        self.fetched_once = False
        self.loading = False
        self.error = ""

    def _snapshot(self) -> tuple:
        return (
            tuple(
                (c.title, c.url, c.progress_pct, c.completed)
                for c in self.courses
            ),
            self.current_course_url,
            self.current_course_title,
            self.logged_in,
            self.fetched_once,
            self.loading,
            self.error,
        )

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

        if status == "logged_out" or payload.get("logged_in") is False:
            self.logged_in = False
            self.loading = False
            self.fetched_once = True
            self.courses = []
            self.error = ""
            return self._snapshot() != prev

        if status == "loading":
            self.logged_in = True
            self.loading = True
            self.error = ""
            return self._snapshot() != prev

        if status == "error":
            self.loading = False
            self.error = str(payload.get("error") or "fetch_error")
            return self._snapshot() != prev

        if status == "ready" or isinstance(payload.get("courses"), list):
            self.logged_in = True
            self.loading = False
            self.error = ""
            self.fetched_once = True
            raw_courses = payload.get("courses")
            if isinstance(raw_courses, list):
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
                    parsed_items.append(
                        CourseItem(
                            title=title,
                            url=url,
                            progress_pct=pct,
                            completed=completed,
                        )
                    )
                if parsed_items or status == "ready":
                    self.courses = parsed_items
                    if self.current_course_url and not self.current_course_title:
                        match = self.find_matching_course(self.current_course_url)
                        if match is not None:
                            self.current_course_title = match.title

        return self._snapshot() != prev

    def is_current(self, course: CourseItem) -> bool:
        if not self.current_course_url:
            return False
        cur_p = _canonical_course_path(self.current_course_url)
        item_p = _canonical_course_path(course.url)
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

    def to_dict(self) -> dict:
        return {
            "courses": [item.to_dict() for item in self.courses],
            "current_course_url": self.current_course_url,
            "current_course_title": self.current_course_title,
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
        || low.startsWith("/slides/slide/")
        || low.startsWith("/slides/tag/")
        || low.startsWith("/slides/channel/tag/")
        || low.startsWith("/slides/category/")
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
      return Boolean(
        doc.querySelector('form.oe_login_form, form[action*="/web/login"], input[name="password"]')
      );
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
        || /hoàn\s*thành|completed/i.test(CLEAN_SPACE(card.textContent || ""))
      ) {
        completed = true;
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
  if (isLoginDocument(document, location.href)) {
    window.__ecotekCoursesCache = {
      status: "logged_out",
      logged_in: false,
      courses: [],
      ts: Date.now()
    };
    return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur);
  }

  const pageCourses = extractCoursesFromDoc(document, location.origin);
  if (pageCourses.length > 0) {
    window.__ecotekCoursesCache = {
      status: "ready",
      logged_in: true,
      courses: pageCourses,
      ts: Date.now()
    };
    return Object.assign({ status: "ready", logged_in: true, courses: pageCourses }, cur);
  }

  const cache = window.__ecotekCoursesCache;
  if (!force && cache && cache.status === "ready" && (Date.now() - Number(cache.ts || 0)) < 180000) {
    return Object.assign(
      { status: "ready", logged_in: Boolean(cache.logged_in), courses: cache.courses || [] },
      cur
    );
  }
  if (cache && cache.status === "loading" && (Date.now() - Number(cache.startedAt || 0)) < 15000) {
    return Object.assign({ status: "loading", logged_in: true }, cur);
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
      if (!res.ok || !res.courses.length) {
        const fb = await fetchCourseDoc("/slides");
        if (fb.loggedOut) {
          window.__ecotekCoursesCache = { status: "logged_out", logged_in: false, courses: [], ts: Date.now() };
          return;
        }
        if (fb.ok && fb.courses.length) res = fb;
      }
      window.__ecotekCoursesCache = {
        status: res.ok ? "ready" : "error",
        logged_in: true,
        courses: res.courses || [],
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

  return Object.assign({ status: "loading", logged_in: true }, cur);
})();"""
    )


COURSE_POLL_JS = (
    "(() => {\n"
    + _SHARED_COURSE_PARSER_JS
    + r"""
  const cur = detectCurrentCourse(document, location);
  if (isLoginDocument(document, location.href)) {
    return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur);
  }
  const cache = window.__ecotekCoursesCache;
  if (!cache) {
    return Object.assign({ status: "loading", logged_in: true }, cur);
  }
  if (cache.status === "loading") {
    return Object.assign({ status: "loading", logged_in: true }, cur);
  }
  return Object.assign(
    {
      status: cache.status || "ready",
      logged_in: cache.logged_in !== false,
      courses: Array.isArray(cache.courses) ? cache.courses : [],
      error: cache.error || ""
    },
    cur
  );
})();"""
)


def build_course_sync_async_js(force: bool = False) -> str:
    """Build Playwright-compatible async JS expression that fetches and parses EcoTek courses."""
    force_js = "true" if force else "false"
    return (
        "async () => {\n"
        + _SHARED_COURSE_PARSER_JS
        + f"\n  const force = {force_js};\n"
        + r"""
  const cur = detectCurrentCourse(document, location);
  if (isLoginDocument(document, location.href)) {
    window.__ecotekCoursesCache = {
      status: "logged_out",
      logged_in: false,
      courses: [],
      ts: Date.now()
    };
    return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur);
  }

  const pageCourses = extractCoursesFromDoc(document, location.origin);
  if (pageCourses.length > 0) {
    window.__ecotekCoursesCache = {
      status: "ready",
      logged_in: true,
      courses: pageCourses,
      ts: Date.now()
    };
    return Object.assign({ status: "ready", logged_in: true, courses: pageCourses }, cur);
  }

  const cache = window.__ecotekCoursesCache;
  if (!force && cache && cache.status === "ready" && (Date.now() - Number(cache.ts || 0)) < 180000) {
    return Object.assign(
      { status: "ready", logged_in: Boolean(cache.logged_in), courses: cache.courses || [] },
      cur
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
      return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur);
    }
    if (!res.ok || !res.courses.length) {
      const fb = await fetchCourseDoc("/slides");
      if (fb.loggedOut) {
        window.__ecotekCoursesCache = { status: "logged_out", logged_in: false, courses: [], ts: Date.now() };
        return Object.assign({ status: "logged_out", logged_in: false, courses: [] }, cur);
      }
      if (fb.ok && fb.courses.length) res = fb;
    }
    const payload = {
      status: res.ok ? "ready" : "error",
      logged_in: true,
      courses: res.courses || [],
      ts: Date.now()
    };
    window.__ecotekCoursesCache = payload;
    return Object.assign(
      { status: payload.status, logged_in: true, courses: payload.courses },
      cur
    );
  } catch (e) {
    return Object.assign(
      { status: "error", logged_in: true, courses: [], error: String(e || "fetch_error") },
      cur
    );
  }
}"""
    )
