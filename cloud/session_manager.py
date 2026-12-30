"""Async Playwright multi-context browser manager for standalone EcoTek Cloud PWA."""

from __future__ import annotations

import asyncio
from collections import deque
import csv
from datetime import datetime, timedelta, timezone
import gc
import hashlib
import io
import json
import logging
import os
import re
import shutil
import tempfile
import time
import urllib.request
from pathlib import Path
from typing import Any, Callable, Optional
from urllib.parse import urlparse

from PIL import Image
from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from cloud.alerts import AlertNotifier
from cloud.remote_sync import RemoteStateSync, is_placeholder_config

from src.config_store import (
    DEFAULT_URL,
    LOGIN_URL,
    AccountItem,
    ConfigStore,
    clamp_zoom,
)
from src.course_links import (
    COURSES_URL,
    EXTRACT_COURSE_LESSONS_JS,
    CourseItem,
    CourseListState,
    build_course_sync_async_js,
    build_fetch_course_lessons_async_js,
    canonical_course_path,
    is_course_channel_url,
    is_lesson_slide_url,
    normalize_course_title_key,
    normalize_course_url,
    parse_course_lessons_payload,
    parse_courses_payload,
    parse_ecotek_courses_html,
)
from src.lesson_nav import (
    LESSON_NAV_PROBE_JS,
    LessonNavState,
    build_lesson_nav_click_js,
    normalize_nav_direction,
    parse_nav_click_result,
    parse_nav_probe_result,
    summarize_batch_lesson_switch,
)
from src.lesson_timer import (
    LESSON_TIMER_PROBE_JS,
    LessonTimerState,
    parse_probe_result,
    sort_accounts_by_countdown,
)
from src.scroll_pin import (
    SCROLL_PIN_CAPTURE_JS,
    SCROLL_PIN_OBSERVER_JS,
    ScrollPinState,
    build_scroll_restore_js,
    is_lesson_url,
)

logger = logging.getLogger(__name__)
_VN_TZ = timezone(timedelta(hours=7))

DEFAULT_PINNED_PRIORITY_KEYS: tuple[str, ...] = (
    "c:051199010844",  # BUI THI LE HUYEN N (Huyen)
    "c:051300004453",  # NGO PHUONG TRINH DN (Trinh)
    "c:051197004173",  # HO THI XUAN VUI (Vui)
)
DEFAULT_SECONDARY_PRIORITY_KEYS: tuple[str, ...] = (
    "c:052301003015",  # NGO THU HANG NO (Hang)
    "c:052198012803",  # NGUYENTHIAINHI NO (Nhi)
)

_HTTP_ERROR_TITLE_RE = re.compile(
    r"^\s*(?:401|403|404|500|502|503|504)\b|\b(?:403\s*\|\s*ecotek|access\s*denied|forbidden)\b",
    re.IGNORECASE,
)

_NETWORK_ERROR_RE = re.compile(
    r"\bnet::ERR_(?:INTERNET_DISCONNECTED|NAME_NOT_RESOLVED|NETWORK_CHANGED|"
    r"CONNECTION_REFUSED|CONNECTION_RESET|CONNECTION_TIMED_OUT|CONNECTION_CLOSED|"
    r"CONNECTION_ABORTED|ADDRESS_UNREACHABLE|TIMED_OUT|PROXY_CONNECTION_FAILED|"
    r"TUNNEL_CONNECTION_FAILED|DNS_TIMED_OUT|SOCKET_NOT_CONNECTED|FAILED)\b"
    r"|chrome-error://"
    r"|\b(?:getaddrinfo\s+failed|temporary\s+failure\s+in\s+name\s+resolution|"
    r"network\s+is\s+unreachable|name\s+or\s+service\s+not\s+known)\b",
    re.IGNORECASE,
)


def _is_network_error_text(text: str) -> bool:
    return bool(text and _NETWORK_ERROR_RE.search(str(text)))


def _strip_lesson_completion(lessons: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a shallow copy of lesson dicts with completed=False for cross-student sharing."""
    out: list[dict[str, Any]] = []
    for ls in lessons or []:
        if isinstance(ls, dict):
            item = dict(ls)
            item["completed"] = False
            out.append(item)
    return out


def _strip_course_completion(courses: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return a shallow copy of course dicts without per-student completion/progress."""
    out: list[dict[str, Any]] = []
    for c in courses or []:
        if isinstance(c, dict):
            item = dict(c)
            item["completed"] = False
            item["progress_pct"] = None
            if isinstance(item.get("lessons"), list):
                item["lessons"] = _strip_lesson_completion(item["lessons"])
            out.append(item)
    return out

FRAME_CACHE_TTL = 0.08  # seconds
VIEWPORT_WIDTH = 1024
VIEWPORT_HEIGHT = 720
_AUTO_LOGIN_JS_TMPL = r"""((cccd) => {
  const hasCaptcha = Boolean(document.querySelector('iframe[src*="captcha"], .g-recaptcha, .cf-turnstile, .h-captcha'));
  if (hasCaptcha) return { status: 'captcha' };
  const form = document.querySelector('form.oe_login_form, form[action*="/web/login"]');
  const uInput = document.querySelector('input#login, input[name="login"]');
  const pInput = document.querySelector('input#password, input[name="password"]');
  if (!form || !uInput || !pInput) return { status: 'no_form' };
  const setVal = (el, val) => {
    const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;
    if (setter) setter.call(el, val); else el.value = val;
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  };
  setVal(uInput, cccd);
  setVal(pInput, cccd);
  const btn = form.querySelector('button[type="submit"], input[type="submit"]');
  if (btn) btn.click(); else form.submit();
  return { status: 'submitted' };
})"""

_LOGIN_STATE_PROBE_JS = r"""() => {
  const hasCaptcha = Boolean(document.querySelector('iframe[src*="captcha"], .g-recaptcha, .cf-turnstile, .h-captcha'));
  const errEl = document.querySelector('form.oe_login_form .alert-danger, form[action*="/web/login"] .alert-danger, p.alert.alert-danger, .alert.alert-danger');
  const errText = errEl ? String(errEl.innerText || errEl.textContent || '').replace(/\s+/g, ' ').trim() : '';
  const hasForm = Boolean(document.querySelector('form.oe_login_form, form[action*="/web/login"], input#login, input[name="login"]'));
  const loggedIn = !hasForm && Boolean(document.querySelector('a[href*="/web/session/logout"], .o_user_menu, .ect_countdown'));
  return { hasCaptcha, errText, hasForm, loggedIn, readyState: document.readyState || '' };
}"""

_WEB_BOOST_STYLE_ID = "__ecotek_btn_boost__"
_WEB_BOOST_CSS = """
button:not([disabled]),
[role="button"]:not([aria-disabled="true"]),
a.btn,
a.button,
.btn,
.button,
.ant-btn,
.el-button,
.v-btn,
.MuiButtonBase-root,
.page-link,
.pagination a,
.pagination button,
.nav-link,
.nav-item > a,
[role="tab"],
.slick-arrow,
.swiper-button-next,
.swiper-button-prev,
.carousel-control-prev,
.carousel-control-next,
input[type="button"],
input[type="submit"] {
  min-height: 36px !important;
  min-width: 36px !important;
  font-size: max(14px, 1em) !important;
  line-height: 1.25 !important;
  cursor: pointer !important;
  box-sizing: border-box !important;
}
"""


_LOW_MEM_BLOCKED_HOSTS = (
    "youtube.com",
    "youtu.be",
    "youtube-nocookie.com",
    "googlevideo.com",
    "ytimg.com",
    "ggpht.com",
    "doubleclick.net",
    "googlesyndication.com",
    "google-analytics.com",
    "googletagmanager.com",
    "googleadservices.com",
    "facebook.net",
    "vimeo.com",
    "vimeocdn.com",
)


def should_abort_low_mem_request(url: str, resource_type: str = "") -> bool:
    """Return True if a request should be aborted on low-mem hosts to save RAM."""
    rtype = str(resource_type or "").strip().lower()
    if rtype in ("media", "font"):
        return True
    raw = str(url or "").strip().lower()
    if not raw or raw.startswith(("data:", "blob:", "about:")):
        return False
    try:
        host = (urlparse(raw).hostname or "").strip(".").lower()
    except Exception:
        return False
    if not host or host in ("127.0.0.1", "localhost") or host.endswith(".eco-tek.com.vn") or host == "eco-tek.com.vn":
        return False
    return any(host == dom or host.endswith("." + dom) for dom in _LOW_MEM_BLOCKED_HOSTS)


def _is_courses_index_url(url: str) -> bool:
    clean = normalize_course_url(url)
    if not clean:
        return False
    try:
        path = (urlparse(clean).path or "/").rstrip("/").lower()
    except Exception:
        return False
    courses_path = (urlparse(COURSES_URL).path or "/slides/all").rstrip("/").lower()
    return path in (courses_path, "/slides")


def _read_int_file(path: Path) -> Optional[int]:
    try:
        raw = path.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not raw or raw == "max":
        return None
    try:
        val = int(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def detect_memory_limits() -> tuple[int, int]:
    """Return (ram_used_mb, ram_limit_mb) on Linux containers or Windows PCs."""
    if os.name == "nt":
        try:
            import ctypes

            class _MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_uint32),
                    ("dwMemoryLoad", ctypes.c_uint32),
                    ("ullTotalPhys", ctypes.c_uint64),
                    ("ullAvailPhys", ctypes.c_uint64),
                    ("ullTotalPageFile", ctypes.c_uint64),
                    ("ullAvailPageFile", ctypes.c_uint64),
                    ("ullTotalVirtual", ctypes.c_uint64),
                    ("ullAvailVirtual", ctypes.c_uint64),
                    ("ullAvailExtendedVirtual", ctypes.c_uint64),
                ]

            stat = _MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(_MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                limit_mb = int(stat.ullTotalPhys // (1024 * 1024))
                avail_mb = int(stat.ullAvailPhys // (1024 * 1024))
                used_mb = max(0, limit_mb - avail_mb)
                return (used_mb, limit_mb)
        except Exception:
            pass
        return (0, 0)

    limit_mb = 0
    for cg_path in (
        Path("/sys/fs/cgroup/memory.max"),
        Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    ):
        val = _read_int_file(cg_path)
        if val is not None and val < (1 << 48):
            limit_mb = max(1, val // (1024 * 1024))
            break

    if limit_mb == 0:
        try:
            meminfo = Path("/proc/meminfo").read_text(encoding="utf-8")
            m = re.search(r"MemTotal:\s+(\d+)\s+kB", meminfo)
            if m:
                limit_mb = max(1, int(m.group(1)) // 1024)
        except OSError:
            pass

    # Prefer container cgroup working set (accurate, never double-counts shared Chromium pages).
    for cur_path, stat_path, stat_key in (
        (Path("/sys/fs/cgroup/memory.current"), Path("/sys/fs/cgroup/memory.stat"), "inactive_file"),
        (
            Path("/sys/fs/cgroup/memory/memory.usage_in_bytes"),
            Path("/sys/fs/cgroup/memory/memory.stat"),
            "total_inactive_file",
        ),
    ):
        cur_bytes = _read_int_file(cur_path)
        if cur_bytes is not None:
            inactive_bytes = 0
            try:
                stat_txt = stat_path.read_text(encoding="utf-8", errors="ignore")
                m_inact = re.search(rf"^{stat_key}\s+(\d+)", stat_txt, re.M)
                if m_inact:
                    inactive_bytes = int(m_inact.group(1))
            except OSError:
                pass
            cgroup_used_mb = max(0, (cur_bytes - inactive_bytes) // (1024 * 1024))
            return (cgroup_used_mb, limit_mb)

    # Fallback when cgroup usage files are unavailable: prefer Pss (proportional) over VmRSS.
    used_kb = 0
    my_pid = os.getpid()
    proc_root = Path("/proc")
    try:
        for entry in proc_root.iterdir():
            if not entry.name.isdigit():
                continue
            pid = int(entry.name)
            try:
                status_txt = (entry / "status").read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            name_m = re.search(r"^Name:\s+(\S+)", status_txt, re.M)
            ppid_m = re.search(r"^PPid:\s+(\d+)", status_txt, re.M)
            rss_m = re.search(r"^VmRSS:\s+(\d+)\s+kB", status_txt, re.M)
            if not rss_m:
                continue
            proc_name = (name_m.group(1) if name_m else "").lower()
            ppid = int(ppid_m.group(1)) if ppid_m else -1
            if (
                pid == my_pid
                or ppid == my_pid
                or any(tok in proc_name for tok in ("chrom", "headless_shell", "msedge"))
            ):
                pss_kb: Optional[int] = None
                try:
                    rollup_txt = (entry / "smaps_rollup").read_text(
                        encoding="utf-8", errors="ignore"
                    )
                    pss_m = re.search(r"^Pss:\s+(\d+)\s+kB", rollup_txt, re.M)
                    if pss_m:
                        pss_kb = int(pss_m.group(1))
                except OSError:
                    pass
                used_kb += pss_kb if pss_kb is not None else int(rss_m.group(1))
    except OSError:
        pass

    return (used_kb // 1024, limit_mb)


def _resize_jpeg_bytes(raw_data: bytes, max_w: int, quality: int) -> bytes:
    try:
        with Image.open(io.BytesIO(raw_data)) as img:
            if img.mode != "RGB":
                img = img.convert("RGB")
            if max_w > 0 and img.width > max_w:
                target_h = max(100, int(round(img.height * (max_w / float(img.width)))))
                resampling = getattr(Image, "Resampling", Image).BILINEAR
                img = img.resize((max_w, target_h), resampling)
            out = io.BytesIO()
            img.save(out, format="JPEG", quality=quality, optimize=False)
            return out.getvalue()
    except Exception:
        return raw_data


def _atomic_write_text(target: Path, text: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path = tempfile.mkstemp(
        dir=str(target.parent), prefix=f".{target.stem}_", suffix=".tmp"
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, target)
    except Exception:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
        raise


class CloudBrowserPane:
    """Isolated Playwright BrowserContext + Page representing one student session."""

    def __init__(self, manager: CloudSessionManager, account: AccountItem) -> None:
        self._manager = manager
        self.account_id = account.id
        self.account_name = account.name
        self.account_note = account.note
        self.account_cccd = account.effective_cccd
        self.profile_name = account.profile_name
        self.muted = bool(account.muted)
        self.zoom = clamp_zoom(account.zoom)

        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.initialized: bool = False
        self.background_sleep: bool = False
        self.status: str = "idle"  # idle | loading | ready | sleeping | error
        self.init_error: str = ""
        self.network_error: str = ""
        self.page_title: str = ""
        self.current_url: str = DEFAULT_URL
        self.last_url: str = ""
        self.login_status: str = ""  # "" | queued | logging_in | logged_in | captcha | error
        self.login_error: str = ""
        self.can_go_back: bool = False
        self.can_go_forward: bool = False
        self.last_activity_mono: float = time.monotonic()

        self.lesson_timer = LessonTimerState()
        self.lesson_nav = LessonNavState()
        self.course_list = CourseListState()
        self.scroll_pin = ScrollPinState()
        self.completed_lesson_paths: set[str] = set()
        self.completed_course_paths: set[str] = set()
        self.daily_study_date: str = ""
        self.daily_study_sec: int = 0
        self.daily_limit_date: str = ""
        self._daily_study_last_tick_mono: float = 0.0
        self.resume_lesson_url: str = ""
        self._advance_next_lesson_on_open: bool = False
        self._ever_had_page: bool = False
        self._no_timer_since_mono: Optional[float] = None
        self._no_timer_reloaded: bool = False
        self._last_observed_rem: Optional[int] = None
        self._last_rem_change_mono: float = 0.0
        self._last_watchdog_reload_mono: float = 0.0
        self._last_saved_storage_json: str = ""
        self._consecutive_eval_timeouts: int = 0
        self._bg_page_tasks: set[asyncio.Task] = set()
        self.lock = asyncio.Lock()

        self._raw_cache_by_q: dict[int, tuple[float, bytes]] = {}
        self._resized_cache: dict[tuple[int, int], tuple[float, bytes]] = {}
        self._post_refresh_task: Optional[asyncio.Task] = None
        self._scroll_pin_task: Optional[asyncio.Task] = None

    def _spawn_page_task(self, coro: Any) -> asyncio.Task:
        task = asyncio.create_task(coro)
        self._bg_page_tasks.add(task)

        def _on_done(t: asyncio.Task) -> None:
            self._bg_page_tasks.discard(t)
            if not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    logger.debug("Page background task error (%s): %s", self.profile_name, exc)

        task.add_done_callback(_on_done)
        return task

    @staticmethod
    def _store_cache_entry(
        cache: dict[Any, tuple[float, bytes]],
        key: Any,
        data: bytes,
        now: float,
        max_entries: int = 8,
    ) -> None:
        expired = [k for k, (ts, _) in cache.items() if (now - ts) >= FRAME_CACHE_TTL]
        for k in expired:
            cache.pop(k, None)
        while len(cache) >= max_entries and key not in cache:
            oldest_key = min(cache, key=lambda k: cache[k][0])
            cache.pop(oldest_key, None)
        cache[key] = (now, data)

    @property
    def state_file(self) -> Path:
        return self._manager.sessions_dir / f"{self.profile_name}.json"

    def sync_metadata(self, account: AccountItem) -> None:
        self.account_name = account.name
        self.account_note = account.note
        self.account_cccd = account.effective_cccd
        self.muted = bool(account.muted)
        self.zoom = clamp_zoom(account.zoom)

    def invalidate_frame_cache(self) -> None:
        self._raw_cache_by_q.clear()
        self._resized_cache.clear()

    def _schedule_post_action_refresh(self, delay: float = 0.12) -> None:
        if self._post_refresh_task is not None and not self._post_refresh_task.done():
            self._post_refresh_task.cancel()

        async def _run() -> None:
            try:
                await asyncio.sleep(delay)
                await self._refresh_meta_and_timer()
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        self._post_refresh_task = asyncio.create_task(_run())

    def _schedule_scroll_pin_capture(self, delay: float = 0.45) -> None:
        if self._scroll_pin_task is not None and not self._scroll_pin_task.done():
            self._scroll_pin_task.cancel()

        async def _run() -> None:
            try:
                await asyncio.sleep(delay)
                async with self.lock:
                    if (
                        not self.initialized
                        or self.page is None
                        or self.page.is_closed()
                        or not self._manager.store.pin_scroll_enabled
                        or not is_lesson_url(self.current_url)
                    ):
                        return
                    raw = await asyncio.wait_for(
                        self.page.evaluate(SCROLL_PIN_CAPTURE_JS), timeout=6.0
                    )
                    if isinstance(raw, dict):
                        self.scroll_pin.update_from_capture(raw)
            except asyncio.CancelledError:
                pass
            except Exception:
                pass

        self._scroll_pin_task = asyncio.create_task(_run())

    def _safe_storage_state_arg(self) -> Optional[str]:
        sf = self.state_file
        if not sf.exists():
            return None
        try:
            parsed = json.loads(sf.read_text(encoding="utf-8"))
            if isinstance(parsed, dict) and "cookies" in parsed:
                return str(sf)
        except Exception:
            pass
        return None

    async def _apply_page_enhancements(self) -> None:
        page = self.page
        if page is None or page.is_closed():
            return
        try:
            if self._manager.store.web_button_boost:
                await asyncio.wait_for(
                    page.evaluate(
                        """([sid, css]) => {
                            if (!document.head || document.getElementById(sid)) return;
                            const st = document.createElement('style');
                            st.id = sid;
                            st.textContent = css;
                            document.head.appendChild(st);
                        }""",
                        [_WEB_BOOST_STYLE_ID, _WEB_BOOST_CSS],
                    ),
                    timeout=6.0,
                )
        except Exception:
            pass

        try:
            if abs(self.zoom - 1.0) > 0.01:
                await asyncio.wait_for(
                    page.evaluate(
                        "(z) => { if (document.documentElement) document.documentElement.style.zoom = String(z); }",
                        self.zoom,
                    ),
                    timeout=6.0,
                )
        except Exception:
            pass

        try:
            effective_muted = True if self.background_sleep else self.muted
            await asyncio.wait_for(
                page.evaluate(
                    "(m) => { document.querySelectorAll('video, audio').forEach(el => { el.muted = m; }); }",
                    effective_muted,
                ),
                timeout=6.0,
            )
        except Exception:
            pass

        try:
            url = page.url or self.current_url
            if self._manager.store.pin_scroll_enabled and is_lesson_url(url):
                await asyncio.wait_for(
                    page.evaluate(SCROLL_PIN_OBSERVER_JS), timeout=6.0
                )
                if self.scroll_pin.pinned:
                    await asyncio.wait_for(
                        page.evaluate(build_scroll_restore_js(self.scroll_pin)),
                        timeout=6.0,
                    )
        except Exception:
            pass

    def is_logged_in_session(self) -> bool:
        """Return True if this live pane holds an active logged-in / learning session."""
        if not self.initialized or self.page is None or self.page.is_closed():
            return False
        cur = (self.current_url or "").strip().lower()
        if "/web/login" in cur:
            return False
        if self.lesson_timer.has_lesson:
            return True
        if self.login_status == "logged_in":
            return True
        if self.course_list.fetched_once and self.course_list.logged_in:
            return True
        if (
            cur
            and cur != "about:blank"
            and any(tok in cur for tok in ("/slides/", "/slide/", "/my/", "/profile"))
        ):
            return True
        return False

    def is_active_learning_session(self) -> bool:
        """Return True if this live pane is actively in a lesson or running countdown."""
        if not self.initialized or self.page is None or self.page.is_closed():
            return False
        if self.lesson_timer.has_lesson:
            return True
        return is_lesson_slide_url(self.current_url)

    def is_http_error_page(self) -> bool:
        """Return True if the active page title indicates an HTTP error (e.g. 403 | EcoTek)."""
        if not self.initialized or self.lesson_timer.has_lesson:
            return False
        title = str(self.page_title or "").strip()
        return bool(title and _HTTP_ERROR_TITLE_RE.search(title))

    def is_network_error_page(self) -> bool:
        """Return True if this pane hit a Chromium/network outage error (e.g. ERR_INTERNET_DISCONNECTED)."""
        if self.lesson_timer.has_lesson:
            return False
        cur_low = (self.current_url or "").strip().lower()
        if cur_low.startswith("chrome-error://"):
            return True
        if self.page is not None and not self.page.is_closed():
            try:
                if str(self.page.url or "").strip().lower().startswith("chrome-error://"):
                    return True
            except Exception:
                pass
        return _is_network_error_text(self.network_error) or _is_network_error_text(self.init_error)

    async def _detect_logged_in_dom_unlocked(self) -> bool:
        """Lightweight read-only DOM check for logged-in markers on non-login pages."""
        page = self.page
        if not self.initialized or page is None or page.is_closed():
            return False
        cur = (self.current_url or page.url or "").strip().lower()
        if not cur or cur == "about:blank" or "/web/login" in cur:
            return False
        try:
            detected = bool(
                await asyncio.wait_for(
                    page.evaluate(
                        """() => {
                            if (document.querySelector('form.oe_login_form, form[action*="/web/login"], input#login[name="login"]')) {
                                return false;
                            }
                            return Boolean(
                                document.querySelector('a[href*="/web/session/logout"], .o_user_menu, .ect_countdown')
                            );
                        }"""
                    ),
                    timeout=6.0,
                )
            )
        except Exception:
            return False
        if detected and not self.login_status:
            self.login_status = "logged_in"
        return detected

    async def ensure_initialized(
        self,
        initial_url: Optional[str] = None,
        auto_sleep_idle: bool = True,
    ) -> tuple[bool, str]:
        async with self.lock:
            if self.initialized and self.page is not None and not self.page.is_closed():
                self.last_activity_mono = time.monotonic()
                return (True, "")

            ok_cap, cap_err = await self._manager.ensure_tab_capacity(
                exclude_id=self.account_id,
                auto_sleep_idle=auto_sleep_idle,
            )
            if not ok_cap:
                self.init_error = cap_err
                return (False, cap_err)

            browser = await self._manager.ensure_browser()
            storage_arg = self._safe_storage_state_arg()
            target_url = initial_url or self.last_url or self._manager.default_url

            self.background_sleep = False
            self.status = "loading"
            self.init_error = ""
            self.network_error = ""
            try:
                vp = (
                    {"width": 800, "height": 600}
                    if self._manager.low_mem
                    else {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT}
                )
                ctx_kwargs: dict[str, Any] = {
                    "viewport": vp,
                    "locale": "vi-VN",
                    "timezone_id": "Asia/Ho_Chi_Minh",
                    "ignore_https_errors": False,
                }
                if storage_arg:
                    ctx_kwargs["storage_state"] = storage_arg
                ctx = await browser.new_context(**ctx_kwargs)
                if self._manager.low_mem:
                    try:
                        await ctx.route("**/*", self._manager._low_mem_route_handler)
                    except Exception:
                        pass
                page = await ctx.new_page()
                page.set_default_timeout(15000)

                self.context = ctx
                self.page = page

                def _on_frame_nav(frame) -> None:
                    if frame == page.main_frame:
                        new_url = frame.url or self.current_url
                        if new_url != self.current_url:
                            self.current_url = new_url
                            if new_url.startswith(("http://", "https://")):
                                self.last_url = new_url
                            self.invalidate_frame_cache()

                def _on_dom_ready() -> None:
                    self._spawn_page_task(self._apply_page_enhancements())

                def _on_load() -> None:
                    self.status = "sleeping" if self.background_sleep else "ready"
                    self._spawn_page_task(self._refresh_meta_and_timer())

                page.on("framenavigated", _on_frame_nav)
                page.on("domcontentloaded", _on_dom_ready)
                page.on("load", _on_load)

                self.initialized = True
                self._consecutive_eval_timeouts = 0
                self.last_activity_mono = time.monotonic()

                try:
                    await page.goto(target_url, wait_until="domcontentloaded", timeout=25000)
                    self.current_url = page.url or target_url
                    if (self.current_url or "").strip().lower().startswith("chrome-error://"):
                        await self._close_context_unlocked()
                        self.status = "error"
                        self.init_error = "chrome-error"
                        self.network_error = "chrome-error"
                        return (False, "chrome-error")
                    if self.current_url.startswith(("http://", "https://")):
                        self.last_url = self.current_url
                    self.page_title = await page.title()
                    self.init_error = ""
                    self.network_error = ""
                    self.status = "sleeping" if self.background_sleep else "ready"
                except Exception as nav_exc:
                    cur_after_exc = page.url or target_url
                    err_str = str(nav_exc)
                    if _is_network_error_text(err_str) or cur_after_exc.strip().lower().startswith("chrome-error://"):
                        logger.warning(
                            "Initial goto network error for %s: %s",
                            self.profile_name,
                            nav_exc,
                        )
                        await self._close_context_unlocked()
                        self.status = "error"
                        self.init_error = err_str
                        self.network_error = err_str[:240]
                        return (False, err_str)
                    self.current_url = cur_after_exc
                    self.status = (
                        "error"
                        if self.current_url == "about:blank"
                        else ("sleeping" if self.background_sleep else "ready")
                    )
                    self.init_error = err_str
                    logger.warning("Initial goto warning for %s: %s", self.profile_name, nav_exc)

                await self._apply_page_enhancements()
                await self._refresh_meta_and_timer_unlocked()
                self._ever_had_page = True
                self._no_timer_since_mono = None
                self._no_timer_reloaded = False
                self._last_observed_rem = None
                return (True, "")
            except Exception as exc:
                logger.error("Failed initializing context %s: %s", self.profile_name, exc)
                self.initialized = False
                self.status = "error"
                self.init_error = str(exc)
                await self._close_context_unlocked()
                return (False, str(exc))

    async def _close_context_unlocked(self) -> None:
        for t in (self._post_refresh_task, self._scroll_pin_task):
            if t is not None and not t.done():
                t.cancel()
        self._post_refresh_task = None
        self._scroll_pin_task = None
        for t in list(self._bg_page_tasks):
            if not t.done():
                t.cancel()
        self._bg_page_tasks.clear()
        self._consecutive_eval_timeouts = 0
        ctx = self.context
        self.context = None
        self.page = None
        self.initialized = False
        self.background_sleep = False
        self.status = "idle"
        self.invalidate_frame_cache()
        if ctx is not None:
            try:
                await asyncio.wait_for(ctx.close(), timeout=8.0)
            except Exception:
                pass

    async def save_storage_state(self, skip_if_unchanged: bool = False) -> bool:
        async with self.lock:
            return await self._save_storage_state_unlocked(
                skip_if_unchanged=skip_if_unchanged
            )

    async def _save_storage_state_unlocked(
        self, skip_if_unchanged: bool = False
    ) -> bool:
        if not self.initialized or self.context is None:
            return False
        try:
            state_obj = await asyncio.wait_for(
                self.context.storage_state(), timeout=10.0
            )
            serialized = json.dumps(state_obj, ensure_ascii=False, sort_keys=True)
            if (
                skip_if_unchanged
                and serialized == self._last_saved_storage_json
                and self.state_file.exists()
            ):
                return False
            _atomic_write_text(self.state_file, serialized)
            self._last_saved_storage_json = serialized
            self._manager.mark_remote_sync_dirty()
            return True
        except Exception as exc:
            logger.debug("save_storage_state failed for %s: %s", self.profile_name, exc)
            return False

    async def sleep_tab(
        self, mode: str = "auto", close_browser_if_idle: bool = True
    ) -> tuple[bool, str]:
        req_mode = (mode or "auto").strip().lower()
        if req_mode not in ("auto", "background", "deep"):
            req_mode = "auto"

        effective_mode = "deep"
        async with self.lock:
            if not self.initialized or self.page is None or self.page.is_closed():
                self.background_sleep = False
                self.status = "idle"
            else:
                if (self.current_url or "").startswith(("http://", "https://")):
                    self.last_url = self.current_url

                await self._save_storage_state_unlocked()

                if req_mode == "deep":
                    effective_mode = "deep"
                elif req_mode == "background":
                    effective_mode = "background"
                else:
                    is_logged = self.is_logged_in_session() or await self._detect_logged_in_dom_unlocked()
                    effective_mode = "background" if is_logged else "deep"

                if effective_mode == "background":
                    self.background_sleep = True
                    self.status = "sleeping"
                    self.invalidate_frame_cache()
                    try:
                        await asyncio.wait_for(
                            self.page.evaluate(
                                "() => { document.querySelectorAll('video, audio').forEach(el => { el.muted = true; }); }"
                            ),
                            timeout=6.0,
                        )
                    except Exception:
                        pass
                    return (True, "background")

                self.background_sleep = False
                self._no_timer_since_mono = None
                self._no_timer_reloaded = False
                self._last_observed_rem = None
                self.network_error = ""
                await self._close_context_unlocked()
                self.lesson_timer.clear()
                self.lesson_nav.clear()

        if (
            close_browser_if_idle
            and effective_mode == "deep"
            and self._manager.low_mem
            and self._manager.open_tab_count() == 0
        ):
            await self._manager.close_idle_browser()
        return (True, "deep")

    async def wake_tab(self) -> tuple[bool, str]:
        woke_existing = False
        async with self.lock:
            if self.initialized and self.page is not None and not self.page.is_closed():
                self.background_sleep = False
                self.status = "ready"
                self.last_activity_mono = time.monotonic()
                self.invalidate_frame_cache()
                try:
                    await asyncio.wait_for(
                        self.page.evaluate(
                            "(m) => { document.querySelectorAll('video, audio').forEach(el => { el.muted = m; }); }",
                            self.muted,
                        ),
                        timeout=6.0,
                    )
                except Exception:
                    pass
                woke_existing = True
        if woke_existing:
            self._schedule_post_action_refresh(0.05)
            return (True, "")
        return await self.ensure_initialized(initial_url=self.last_url or None)

    async def logout_tab(self) -> bool:
        async with self.lock:
            if self.context is not None:
                try:
                    await asyncio.wait_for(self.context.clear_cookies(), timeout=6.0)
                except Exception:
                    pass
                if self.page is not None and not self.page.is_closed():
                    try:
                        await asyncio.wait_for(
                            self.page.evaluate(
                                "() => { try { localStorage.clear(); sessionStorage.clear(); } catch (e) {} }"
                            ),
                            timeout=5.0,
                        )
                    except Exception:
                        pass
            self._last_saved_storage_json = ""
            try:
                if self.state_file.exists():
                    self.state_file.unlink()
            except OSError:
                pass
            self.lesson_timer.clear()
            self.lesson_nav.clear()
            self.course_list.clear()
            self.scroll_pin.clear()
            self.login_status = ""
            self.login_error = ""
            self.network_error = ""
            self.background_sleep = False
            self.last_url = ""
            self.invalidate_frame_cache()
            if self.initialized and self.page is not None and not self.page.is_closed():
                try:
                    await self.page.goto(
                        self._manager.login_url, wait_until="domcontentloaded", timeout=20000
                    )
                    self.current_url = self.page.url
                    self.page_title = await self.page.title()
                except Exception:
                    pass
            return True

    async def _refresh_meta_and_timer(self) -> None:
        if self.lock.locked():
            return
        async with self.lock:
            await self._refresh_meta_and_timer_unlocked()

    async def _refresh_meta_and_timer_unlocked(self) -> None:
        page = self.page
        if not self.initialized or page is None or page.is_closed():
            return
        try:
            self.current_url = page.url or self.current_url
            if (self.current_url or "").strip().lower().startswith("chrome-error://"):
                self.network_error = "chrome-error"
            elif (self.current_url or "").startswith(("http://", "https://")):
                self.last_url = self.current_url
            self.page_title = await asyncio.wait_for(page.title(), timeout=5.0)
        except Exception:
            pass
        try:
            raw = await asyncio.wait_for(
                page.evaluate(LESSON_TIMER_PROBE_JS), timeout=8.0
            )
            self._consecutive_eval_timeouts = 0
            if isinstance(raw, dict):
                self.lesson_timer.update_from_probe(raw)
            elif raw is not None:
                self.lesson_timer.update_from_probe(parse_probe_result(json.dumps(raw)))
            if self.lesson_timer.has_lesson:
                self.network_error = ""
            if (
                self.lesson_timer.has_lesson
                and not self.lesson_timer.paused
                and self.lesson_timer.is_finished()
            ):
                fin_lp = canonical_course_path(self.current_url)
                if (
                    fin_lp
                    and is_lesson_slide_url(self.current_url)
                    and fin_lp not in self.completed_lesson_paths
                ):
                    self.completed_lesson_paths.add(fin_lp)
                    self.resume_lesson_url = ""
                    self._manager._save_rotation_state()
        except asyncio.TimeoutError:
            self._consecutive_eval_timeouts += 1
            if self._consecutive_eval_timeouts >= 3:
                logger.warning(
                    "Pane %s timed out %d consecutive timer probes — resetting wedged context",
                    self.profile_name,
                    self._consecutive_eval_timeouts,
                )
                cur_u = self.current_url or self.last_url
                if (
                    is_lesson_slide_url(cur_u)
                    and canonical_course_path(cur_u) not in self.completed_lesson_paths
                ):
                    self.resume_lesson_url = cur_u
                await self._close_context_unlocked()
                self._ever_had_page = True
                if (
                    self._manager._rotation_active
                    and self.account_id not in self._manager._rotation_queue
                ):
                    self._manager._rotation_queue = [
                        self.account_id,
                        *self._manager._rotation_queue,
                    ]
                return
        except Exception:
            pass
        try:
            self.can_go_back = bool(
                await asyncio.wait_for(
                    page.evaluate("() => window.history.length > 1"), timeout=5.0
                )
            )
        except Exception:
            pass
        try:
            raw_nav = await asyncio.wait_for(
                page.evaluate(LESSON_NAV_PROBE_JS), timeout=8.0
            )
            self.lesson_nav.update_from_probe(parse_nav_probe_result(raw_nav))
        except Exception:
            pass
        if not self.background_sleep:
            await self._sync_courses_unlocked(force=False)
        cur_low = (self.current_url or "").strip().lower()
        if cur_low and cur_low != "about:blank" and "/web/login" not in cur_low:
            if (
                self.lesson_timer.has_lesson
                or (self.course_list.fetched_once and self.course_list.logged_in)
                or await self._detect_logged_in_dom_unlocked()
            ):
                if self.login_status in ("", "error", "logging_in", "queued"):
                    self.login_status = "logged_in"
                    self.login_error = ""

    def _absorb_ecotek_completed_flags(self) -> bool:
        changed = False
        for c in self.course_list.courses:
            cp = canonical_course_path(c.url)
            if c.completed and cp and cp not in self.completed_course_paths:
                self.completed_course_paths.add(cp)
                changed = True
            for ls in c.lessons:
                lp = canonical_course_path(ls.url)
                if ls.completed and lp and lp not in self.completed_lesson_paths:
                    self.completed_lesson_paths.add(lp)
                    changed = True
        if changed:
            self._manager._save_rotation_state()
        return changed

    async def _sync_courses_unlocked(self, force: bool = False) -> dict[str, Any]:
        page = self.page
        if not self.initialized or page is None or page.is_closed():
            return {"ok": False, "error": "not_initialized"}
        try:
            raw = await asyncio.wait_for(
                page.evaluate(
                    build_course_sync_async_js(
                        force=force, include_lessons=not self._manager.low_mem
                    )
                ),
                timeout=15.0,
            )
            parsed = parse_courses_payload(raw)
            self.course_list.update_from_payload(parsed)
            self._absorb_ecotek_completed_flags()
            return {
                "ok": True,
                "count": len(self.course_list.courses),
                "logged_in": self.course_list.logged_in,
            }
        except Exception as exc:
            logger.debug("Course sync warning for %s: %s", self.profile_name, exc)
            return {"ok": False, "error": str(exc)}

    async def refresh_courses(self) -> dict[str, Any]:
        if not self.initialized:
            ok, err = await self.ensure_initialized()
            if not ok:
                return {"ok": False, "error": err or "not_initialized"}
        async with self.lock:
            return await self._sync_courses_unlocked(force=True)

    def _build_ecotek_cookie_header(self) -> str:
        if not self.state_file.exists():
            return ""
        try:
            state_obj = json.loads(self.state_file.read_text(encoding="utf-8"))
        except Exception:
            return ""
        cookies = state_obj.get("cookies") if isinstance(state_obj, dict) else None
        if not isinstance(cookies, list):
            return ""
        target_host = (urlparse(self._manager.default_url).hostname or "").lower()
        pairs: list[str] = []
        for c in cookies:
            if not isinstance(c, dict):
                continue
            name = str(c.get("name") or "").strip()
            val = str(c.get("value") or "")
            dom = str(c.get("domain") or "").lstrip(".").lower()
            if not name:
                continue
            if dom and target_host and not (target_host == dom or target_host.endswith("." + dom)):
                continue
            pairs.append(f"{name}={val}")
        return "; ".join(pairs)

    def _http_fetch_courses_sync(self, cookie_header: str) -> tuple[bool, list[dict]]:
        headers = {
            "Cookie": cookie_header,
            "User-Agent": "Mozilla/5.0 (Linux; Android 13) EcoTekCloudSync/1.0",
            "Accept": "text/html,application/xhtml+xml",
        }
        base = self._manager.default_url.rstrip("/")
        req = urllib.request.Request(
            f"{base}/slides/all?my=1", headers=headers, method="GET"
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            final_url = str(resp.geturl() or "").lower()
            if "/web/login" in final_url:
                return (False, [])
            html_text = resp.read().decode("utf-8", errors="ignore")
        logged_in, courses = parse_ecotek_courses_html(
            html_text, base_url=self._manager.default_url
        )
        if not logged_in:
            return (False, [])
        return (True, courses)

    async def sync_courses_via_http(self) -> dict[str, Any]:
        """Zero-RAM course % & Complete sync using saved storage_state cookies."""
        cookie_hdr = self._build_ecotek_cookie_header()
        if not cookie_hdr:
            return {"ok": False, "logged_in": False, "error": "no_cookies"}
        try:
            logged_in, courses = await asyncio.to_thread(
                self._http_fetch_courses_sync, cookie_hdr
            )
        except Exception as exc:
            return {"ok": False, "logged_in": True, "error": str(exc)}
        if not logged_in:
            self.course_list.update_from_payload(
                {"status": "logged_out", "logged_in": False}
            )
            self.login_status = "error"
            self.login_error = "Phiên EcoTek hết hạn — đang tự đăng nhập lại"
            return {"ok": False, "logged_in": False, "error": "logged_out"}
        self.course_list.update_from_payload(
            {"status": "ready", "logged_in": True, "courses": courses}
        )
        self._absorb_ecotek_completed_flags()
        return {
            "ok": True,
            "logged_in": True,
            "count": len(self.course_list.courses),
        }

    async def fetch_course_lessons(self, course_url: str) -> dict[str, Any]:
        clean = normalize_course_url(course_url)
        if not clean:
            return {"ok": False, "error": "invalid_course_url", "lessons": []}
        if not self.initialized:
            ok, err = await self.ensure_initialized()
            if not ok:
                return {"ok": False, "error": err or "not_initialized", "lessons": []}
        async with self.lock:
            page = self.page
            if not self.initialized or page is None or page.is_closed():
                return {"ok": False, "error": "not_initialized", "lessons": []}
            try:
                raw = await page.evaluate(build_fetch_course_lessons_async_js(clean))
                parsed = parse_course_lessons_payload(raw)
            except Exception as exc:
                return {"ok": False, "error": str(exc), "lessons": []}
        lessons_raw = parsed.get("lessons") if isinstance(parsed.get("lessons"), list) else []
        first_url = normalize_course_url(parsed.get("first_lesson_url") or "")
        self.course_list.update_course_lessons(
            clean,
            lessons_raw,
            first_lesson_url=first_url,
        )
        self._absorb_ecotek_completed_flags()
        match = self.course_list.find_matching_course(clean)
        lessons_out = [ls.to_dict() for ls in match.lessons] if match is not None else lessons_raw
        resolved_first = (
            match.first_lesson_url
            if match is not None and match.first_lesson_url
            else first_url
        )
        return {
            "ok": bool(parsed.get("ok", True)) or bool(lessons_out),
            "logged_in": bool(parsed.get("logged_in", True)),
            "course_url": clean,
            "first_lesson_url": resolved_first,
            "lessons": lessons_out,
        }

    async def select_course(
        self, url: str, title: str = "", enter_first_lesson: bool = True
    ) -> bool:
        clean = normalize_course_url(url)
        if not clean:
            return False
        if _is_courses_index_url(clean):
            ok = await self.navigate("goto", clean)
            if not ok:
                return False
            cur_low = (self.current_url or "").strip().lower()
            return "/web/login" not in cur_low

        resolved = self.course_list.resolve_navigation_target(
            clean,
            title,
            enter_first_lesson=enter_first_lesson,
            completed_lesson_paths=self.completed_lesson_paths,
        )
        nav_target = resolved["url"] or clean
        ok = await self.navigate("goto", nav_target)
        if not ok or self.is_network_error_page():
            return False
        cur_low = (self.current_url or "").strip().lower()
        if "/web/login" in cur_low:
            return False

        if (
            enter_first_lesson
            and resolved["needs_first_lesson_probe"]
            and is_course_channel_url(self.current_url or nav_target)
        ):
            probe_data: dict[str, Any] = {}
            async with self.lock:
                if self.initialized and self.page is not None and not self.page.is_closed():
                    try:
                        raw = await self.page.evaluate(EXTRACT_COURSE_LESSONS_JS)
                        parsed = parse_course_lessons_payload(raw)
                        if isinstance(parsed, dict):
                            probe_data = parsed
                    except Exception:
                        probe_data = {}
            if probe_data:
                lessons_raw = (
                    probe_data.get("lessons")
                    if isinstance(probe_data.get("lessons"), list)
                    else []
                )
                first_url = normalize_course_url(probe_data.get("first_lesson_url") or "")
                first_title = str(probe_data.get("first_lesson_title") or "").strip()
                self.course_list.update_course_lessons(
                    clean,
                    lessons_raw,
                    course_title=resolved["course_title"] or title,
                    first_lesson_url=first_url,
                )
                self._absorb_ecotek_completed_flags()
                match_probe = self.course_list.find_matching_course(
                    clean, resolved["course_title"] or title
                )
                nxt_ls_probe = (
                    match_probe.next_uncompleted_lesson(self.completed_lesson_paths)
                    if match_probe is not None
                    else None
                )
                if nxt_ls_probe is not None and is_lesson_slide_url(nxt_ls_probe.url):
                    first_url = nxt_ls_probe.url
                    first_title = nxt_ls_probe.title
                elif not first_url and lessons_raw and isinstance(lessons_raw[0], dict):
                    first_url = normalize_course_url(lessons_raw[0].get("url") or "")
                    if not first_title:
                        first_title = str(lessons_raw[0].get("title") or "").strip()
                if (
                    first_url
                    and is_lesson_slide_url(first_url)
                    and canonical_course_path(first_url) != canonical_course_path(self.current_url)
                ):
                    ok_ls = await self.navigate("goto", first_url)
                    cur_after = (self.current_url or "").strip().lower()
                    if ok_ls and "/web/login" not in cur_after:
                        resolved["url"] = first_url
                        resolved["lesson_url"] = first_url
                        if first_title:
                            resolved["lesson_title"] = first_title

        cur_low = (self.current_url or "").strip().lower()
        final_target = resolved["url"] or nav_target
        if (
            not cur_low
            or cur_low == "about:blank"
            or cur_low.rstrip("/") == DEFAULT_URL.rstrip("/").lower()
            or _is_courses_index_url(self.current_url)
        ):
            self.current_url = final_target
            self.last_url = final_target

        eff_course_url = resolved["course_url"]
        eff_course_title = resolved["course_title"]
        if eff_course_url:
            match = self.course_list.find_matching_course(eff_course_url, eff_course_title)
            cur_course_path = (
                canonical_course_path(self.course_list.current_course_url)
                if self.course_list.current_course_url
                else ""
            )
            eff_course_path = canonical_course_path(eff_course_url)
            if cur_course_path != eff_course_path:
                self.course_list.current_course_url = eff_course_url
            resolved_title = str(eff_course_title or "").strip() or (
                match.title if match is not None else self.course_list.current_course_title
            )
            if resolved_title:
                self.course_list.current_course_title = resolved_title

        if resolved["lesson_url"]:
            self.course_list.current_lesson_url = resolved["lesson_url"]
            if resolved["lesson_title"]:
                self.course_list.current_lesson_title = resolved["lesson_title"]
        elif is_lesson_slide_url(self.current_url):
            self.course_list.current_lesson_url = self.current_url
        else:
            self.course_list.current_lesson_url = ""
            self.course_list.current_lesson_title = ""
        return True

    async def capture_jpeg(
        self, max_w: int = 0, quality: int = 75
    ) -> tuple[Optional[bytes], Optional[str]]:
        if self.background_sleep:
            return (None, "sleeping")
        w = max(200, min(1920, int(max_w))) if max_w and int(max_w) > 0 else 0
        q = max(30, min(90, int(quality or 75)))
        need_resize = bool(w > 0 and w < VIEWPORT_WIDTH)
        now = time.monotonic()

        if need_resize:
            rc = self._resized_cache.get((w, q))
            if rc is not None and (now - rc[0]) < FRAME_CACHE_TTL:
                return (rc[1], None)
        else:
            cached = self._raw_cache_by_q.get(q)
            if cached is not None and (now - cached[0]) < FRAME_CACHE_TTL:
                return (cached[1], None)

        async with self.lock:
            if self.background_sleep:
                return (None, "sleeping")
            now = time.monotonic()
            if need_resize:
                rc = self._resized_cache.get((w, q))
                if rc is not None and (now - rc[0]) < FRAME_CACHE_TTL:
                    return (rc[1], None)
                raw_data: Optional[bytes] = None
                c75 = self._raw_cache_by_q.get(75)
                if c75 is not None and (now - c75[0]) < FRAME_CACHE_TTL:
                    raw_data = c75[1]
                else:
                    for ts, buf in self._raw_cache_by_q.values():
                        if (now - ts) < FRAME_CACHE_TTL:
                            raw_data = buf
                            break
                if raw_data is None:
                    if not self.initialized or self.page is None or self.page.is_closed():
                        return (None, "not_initialized")
                    try:
                        raw_data = await asyncio.wait_for(
                            self.page.screenshot(type="jpeg", quality=75),
                            timeout=10.0,
                        )
                        self._store_cache_entry(
                            self._raw_cache_by_q, 75, raw_data, time.monotonic()
                        )
                    except Exception as exc:
                        return (None, str(exc))
                transformed = await asyncio.to_thread(_resize_jpeg_bytes, raw_data, w, q)
                self._store_cache_entry(
                    self._resized_cache, (w, q), transformed, time.monotonic()
                )
                return (transformed, None)

            cached = self._raw_cache_by_q.get(q)
            if cached is not None and (now - cached[0]) < FRAME_CACHE_TTL:
                return (cached[1], None)
            if not self.initialized or self.page is None or self.page.is_closed():
                return (None, "not_initialized")
            try:
                raw_data = await asyncio.wait_for(
                    self.page.screenshot(type="jpeg", quality=q),
                    timeout=10.0,
                )
                self._store_cache_entry(
                    self._raw_cache_by_q, q, raw_data, time.monotonic()
                )
                return (raw_data, None)
            except Exception as exc:
                return (None, str(exc))

    async def dispatch_tap(self, nx: float, ny: float) -> bool:
        async with self.lock:
            if not self.initialized or self.page is None or self.page.is_closed():
                return False
            vp = self.page.viewport_size or {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT}
            cx = max(0.0, min(1.0, float(nx))) * float(vp["width"])
            cy = max(0.0, min(1.0, float(ny))) * float(vp["height"])
            self.last_activity_mono = time.monotonic()
            await self.page.mouse.click(round(cx, 1), round(cy, 1))
            self.invalidate_frame_cache()
        self._schedule_post_action_refresh(0.12)
        return True

    async def dispatch_scroll(self, nx: float, ny: float, delta_y: float) -> bool:
        async with self.lock:
            if not self.initialized or self.page is None or self.page.is_closed():
                return False
            vp = self.page.viewport_size or {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT}
            cx = max(0.0, min(1.0, float(nx))) * float(vp["width"])
            cy = max(0.0, min(1.0, float(ny))) * float(vp["height"])
            dy = max(-1500.0, min(1500.0, float(delta_y)))
            self.last_activity_mono = time.monotonic()
            await self.page.mouse.move(round(cx, 1), round(cy, 1))
            await self.page.mouse.wheel(0, dy)
            self.invalidate_frame_cache()
        if self._manager.store.pin_scroll_enabled and is_lesson_url(self.current_url):
            self._schedule_scroll_pin_capture(0.45)
        return True

    async def dispatch_text(self, text: str) -> bool:
        if not text:
            return False
        async with self.lock:
            if not self.initialized or self.page is None or self.page.is_closed():
                return False
            self.last_activity_mono = time.monotonic()
            await self.page.keyboard.insert_text(str(text))
            self.invalidate_frame_cache()
            return True

    async def dispatch_key(self, key_name: str) -> bool:
        if key_name not in ("Enter", "Backspace", "Tab", "Escape"):
            return False
        async with self.lock:
            if not self.initialized or self.page is None or self.page.is_closed():
                return False
            self.last_activity_mono = time.monotonic()
            await self.page.keyboard.press(key_name)
            self.invalidate_frame_cache()
        if key_name == "Enter":
            await asyncio.sleep(0.15)
            await self._refresh_meta_and_timer()
        return True

    async def switch_lesson(self, direction: str) -> dict[str, Any]:
        norm = normalize_nav_direction(direction)
        if norm is None:
            return {
                "ok": False,
                "clicked": False,
                "reason": "invalid_direction",
                "label": "",
                "direction": "",
            }
        clicked = False
        res = {
            "clicked": False,
            "reason": "not_initialized",
            "label": "",
            "direction": norm,
        }
        async with self.lock:
            if not self.initialized or self.page is None or self.page.is_closed():
                return {
                    "ok": False,
                    "clicked": False,
                    "reason": "not_initialized",
                    "label": "",
                    "direction": norm,
                }
            try:
                raw = await self.page.evaluate(build_lesson_nav_click_js(norm))
                res = parse_nav_click_result(raw)
                clicked = bool(res.get("clicked", False))
                if clicked:
                    self.last_activity_mono = time.monotonic()
                    self.invalidate_frame_cache()
            except Exception as exc:
                logger.debug("switch_lesson(%s) failed for %s: %s", norm, self.profile_name, exc)
                return {
                    "ok": False,
                    "clicked": False,
                    "reason": "script_error",
                    "label": "",
                    "direction": norm,
                }
        self._schedule_post_action_refresh(0.25 if clicked else 0.12)
        return {
            "ok": clicked,
            "clicked": clicked,
            "reason": str(res.get("reason") or ("ok" if clicked else "unknown")),
            "label": str(res.get("label") or ""),
            "direction": str(res.get("direction") or norm),
        }

    async def _wait_after_lesson_switch(self, prev_url: str) -> None:
        if (
            not self.initialized
            or self.page is None
            or self.page.is_closed()
            or not hasattr(self.page, "wait_for_load_state")
        ):
            return
        prev_clean = (prev_url or "").strip()
        for _ in range(16):
            if self.page is None or self.page.is_closed():
                return
            cur_u = (self.page.url or "").strip()
            if cur_u and cur_u != prev_clean:
                break
            await asyncio.sleep(0.25)
        try:
            await self.page.wait_for_load_state("domcontentloaded", timeout=5000)
        except Exception:
            pass
        try:
            await self.page.wait_for_load_state("networkidle", timeout=2500)
        except Exception:
            pass
        if self.page is not None and not self.page.is_closed():
            self.current_url = self.page.url or self.current_url
            if (self.current_url or "").startswith(("http://", "https://")):
                self.last_url = self.current_url
        await self._refresh_meta_and_timer()

    async def navigate(self, action: str, url: str = "") -> bool:
        act = (action or "").lower().strip()
        if not self.initialized:
            target = url if (act == "goto" and url) else self._manager.default_url
            ok, _ = await self.ensure_initialized(initial_url=target)
            return bool(ok and not self.is_network_error_page())

        async with self.lock:
            page = self.page
            if page is None or page.is_closed():
                return False
            self.last_activity_mono = time.monotonic()
            try:
                if act == "back":
                    await page.go_back(wait_until="domcontentloaded", timeout=15000)
                elif act == "forward":
                    await page.go_forward(wait_until="domcontentloaded", timeout=15000)
                elif act == "reload":
                    await page.reload(wait_until="domcontentloaded", timeout=20000)
                elif act == "home":
                    await page.goto(
                        self._manager.default_url, wait_until="domcontentloaded", timeout=20000
                    )
                elif act == "goto":
                    parsed = urlparse(url.strip())
                    if parsed.scheme not in ("http", "https") or not parsed.netloc:
                        return False
                    await page.goto(url.strip(), wait_until="domcontentloaded", timeout=20000)
                else:
                    return False
                self.current_url = page.url or self.current_url
                if (self.current_url or "").strip().lower().startswith("chrome-error://"):
                    self.network_error = "chrome-error"
                    self.init_error = "chrome-error"
                    self.status = "error"
                    return False
                if (self.current_url or "").startswith(("http://", "https://")):
                    self.last_url = self.current_url
                self.network_error = ""
                self.init_error = ""
                self.page_title = await page.title()
                self.status = "sleeping" if self.background_sleep else "ready"
                if act != "reload":
                    self._no_timer_since_mono = None
                    self._no_timer_reloaded = False
                self._last_observed_rem = None
                self.invalidate_frame_cache()
            except Exception as exc:
                err_str = str(exc)
                if _is_network_error_text(err_str):
                    self.network_error = err_str[:240]
                    self.init_error = err_str
                logger.debug("navigate(%s) failed for %s: %s", act, self.profile_name, exc)
                return False
        await self._refresh_meta_and_timer()
        return True

    async def apply_zoom(self, zoom: float) -> None:
        self.zoom = clamp_zoom(zoom)
        async with self.lock:
            if self.initialized and self.page is not None and not self.page.is_closed():
                try:
                    await self.page.evaluate(
                        "(z) => { if (document.documentElement) document.documentElement.style.zoom = String(z); }",
                        self.zoom,
                    )
                    self.invalidate_frame_cache()
                except Exception:
                    pass

    async def apply_mute(self, muted: bool) -> None:
        self.muted = bool(muted)
        effective_muted = True if self.background_sleep else self.muted
        async with self.lock:
            if self.initialized and self.page is not None and not self.page.is_closed():
                try:
                    await self.page.evaluate(
                        "(m) => { document.querySelectorAll('video, audio').forEach(el => { el.muted = m; }); }",
                        effective_muted,
                    )
                except Exception:
                    pass

    async def start_auto_login(self, cccd: str) -> str:
        """Navigate to EcoTek login and submit the 12-digit CCCD once as user & password."""
        digits = "".join(ch for ch in str(cccd or "") if ch.isdigit())
        if len(digits) != 12:
            self.login_status = "error"
            self.login_error = "Số CCCD chưa đủ 12 chữ số"
            return "error"

        if self.initialized and self.background_sleep:
            await self.wake_tab()

        self.login_status = "logging_in"
        self.login_error = ""
        ok, cap_err = await self.ensure_initialized(initial_url=self._manager.login_url)
        if not ok or self.page is None:
            self.login_status = "error"
            if cap_err == "max_tabs_reached":
                self.login_error = "Đạt giới hạn tab đang học — hãy ngủ sâu bớt tab rồi bấm Tự ĐN"
            elif cap_err == "low_ram":
                self.login_error = "RAM Cloud đang gần đầy — hãy ngủ sâu bớt tab rồi bấm Tự ĐN"
            else:
                self.login_error = f"Không mở được phiên trình duyệt ({cap_err or 'lỗi mạng'})"
            return "error"

        async with self.lock:
            page = self.page
            if page is None or page.is_closed():
                self.login_status = "error"
                self.login_error = "Phiên trình duyệt đã đóng"
                return "error"
            try:
                cur_url = (page.url or "").strip()
                cur_low = cur_url.lower()
                if cur_low and cur_low != "about:blank" and "/web/login" not in cur_low:
                    if await self._detect_logged_in_dom_unlocked():
                        self.current_url = cur_url
                        self.login_status = "logged_in"
                        self.login_error = ""
                        self.invalidate_frame_cache()
                        await self._save_storage_state_unlocked()
                        return "logged_in"

                # Ensure /web/login is loaded (with 1 transient retry before submit).
                need_goto = (not cur_low) or (cur_low == "about:blank") or ("/web/login" not in cur_low)
                if not need_goto:
                    try:
                        probe_pre = await page.evaluate(_LOGIN_STATE_PROBE_JS)
                        if isinstance(probe_pre, dict) and not probe_pre.get("hasForm"):
                            need_goto = True
                    except Exception:
                        need_goto = True

                if need_goto:
                    nav_ok = False
                    last_nav_err: Optional[Exception] = None
                    for attempt in range(2):
                        try:
                            await page.goto(
                                self._manager.login_url,
                                wait_until="domcontentloaded",
                                timeout=30000,
                            )
                            nav_ok = True
                            break
                        except Exception as nav_exc:
                            last_nav_err = nav_exc
                            if attempt == 0:
                                await asyncio.sleep(1.0)
                    if not nav_ok and last_nav_err is not None:
                        raise last_nav_err

                post_goto_low = (page.url or "").strip().lower()
                if post_goto_low and post_goto_low != "about:blank" and "/web/login" not in post_goto_low:
                    self.current_url = page.url or self.current_url
                    self.page_title = await page.title()
                    self.login_status = "logged_in"
                    self.login_error = ""
                    self.invalidate_frame_cache()
                    await self._save_storage_state_unlocked()
                    return "logged_in"

                try:
                    await page.wait_for_selector(
                        'input#login, input[name="login"], a[href*="/web/session/logout"], .o_user_menu',
                        timeout=8000,
                    )
                except Exception:
                    pass

                res = await page.evaluate(_AUTO_LOGIN_JS_TMPL, digits)
                res_status = str((res or {}).get("status") or "error")
                if res_status == "captcha":
                    self.login_status = "captcha"
                    self.login_error = "Trang yêu cầu xác minh CAPTCHA"
                    self.invalidate_frame_cache()
                    return "captcha"
                if res_status == "no_form":
                    cur_low = (page.url or "").strip().lower()
                    if cur_low and cur_low != "about:blank" and "/web/login" not in cur_low:
                        self.current_url = page.url or self.current_url
                        self.login_status = "logged_in"
                        self.login_error = ""
                        await self._save_storage_state_unlocked()
                    else:
                        self.login_status = "error"
                        self.login_error = "Không tải được biểu mẫu đăng nhập EcoTek (bấm Tự ĐN để thử lại)"
                    self.invalidate_frame_cache()
                    return self.login_status

                if res_status == "submitted":
                    for step in range(40):
                        await asyncio.sleep(0.5)
                        cur = (page.url or "").strip().lower()
                        if cur and cur != "about:blank" and "/web/login" not in cur:
                            self.current_url = page.url or self.current_url
                            self.page_title = await page.title()
                            self.login_status = "logged_in"
                            self.login_error = ""
                            self.invalidate_frame_cache()
                            await self._save_storage_state_unlocked()
                            return "logged_in"
                        if step >= 2:
                            try:
                                probe = await page.evaluate(_LOGIN_STATE_PROBE_JS)
                            except Exception:
                                probe = None
                            if isinstance(probe, dict):
                                if probe.get("hasCaptcha"):
                                    self.login_status = "captcha"
                                    self.login_error = "Trang yêu cầu xác minh CAPTCHA"
                                    self.invalidate_frame_cache()
                                    return "captcha"
                                if probe.get("loggedIn"):
                                    self.current_url = page.url or self.current_url
                                    self.page_title = await page.title()
                                    self.login_status = "logged_in"
                                    self.login_error = ""
                                    self.invalidate_frame_cache()
                                    await self._save_storage_state_unlocked()
                                    return "logged_in"
                                err_text = str(probe.get("errText") or "").strip()
                                if err_text:
                                    self.current_url = page.url or self.current_url
                                    self.login_status = "error"
                                    self.login_error = f"EcoTek báo lỗi: {err_text[:120]}"
                                    self.invalidate_frame_cache()
                                    return "error"
                    self.current_url = page.url or self.current_url
                    self.login_status = "error"
                    self.login_error = "EcoTek phản hồi chậm hoặc sai CCCD/mật khẩu (bấm Tự ĐN để thử lại)"
                    self.invalidate_frame_cache()
                    return "error"

                self.login_status = "error"
                self.login_error = "Không gửi được biểu mẫu đăng nhập"
                return "error"
            except Exception as exc:
                logger.warning("Auto-login error for %s: %s", self.profile_name, exc)
                self.login_status = "error"
                self.login_error = f"Lỗi tải trang đăng nhập ({str(exc)[:100]})"
                return "error"

    async def check_daily_limit_banner(self) -> tuple[bool, str]:
        """Read-only probe detecting EcoTek 8-hour daily study limit messages on the active page."""
        if not self.initialized or self.page is None or self.page.is_closed():
            return (False, "")
        js = r"""(() => {
  const re = /(?:quá|vượt quá|đạt|đủ|giới hạn|tối đa|hết).{0,40}(?:8\s*(?:giờ|tiếng)|thời gian học.{0,25}(?:trong ngày|mỗi ngày|hôm nay))|8\s*(?:giờ|tiếng).{0,30}(?:trong ngày|mỗi ngày|\/ngày)/i;
  const sels = [".modal.show", ".alert", ".toast", ".o_notification"];
  for (const sel of sels) {
    const els = document.querySelectorAll(sel);
    for (const el of els) {
      if (!el || el.offsetParent === null) continue;
      const txt = String(el.innerText || "").trim();
      if (!txt) continue;
      const m = txt.match(re);
      if (m) return { hit: true, text: txt.slice(0, 180) };
    }
  }
  const body = String((document.body && document.body.innerText) || "").slice(0, 4000);
  const bm = body.match(re);
  if (bm) return { hit: true, text: bm[0].slice(0, 180) };
  return { hit: false, text: "" };
})()"""
        try:
            res = await asyncio.wait_for(self.page.evaluate(js), timeout=3.0)
        except Exception:
            return (False, "")
        if isinstance(res, dict) and res.get("hit"):
            return (True, str(res.get("text") or "").strip())
        return (False, "")


class CloudSessionManager:
    """Manages ConfigStore accounts, isolated Playwright contexts, and background timers."""

    def __init__(
        self,
        data_dir: Path | str,
        default_url: str = DEFAULT_URL,
        login_url: str = LOGIN_URL,
        browser_channel: Optional[str] = None,
        sync_secret: Optional[str] = None,
    ) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.sessions_dir = self.data_dir / "sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)

        self.store = ConfigStore(self.data_dir)
        self.default_url = default_url
        self.login_url = login_url
        self._browser_channel = (
            browser_channel
            if browser_channel is not None
            else os.environ.get("ECOTEK_BROWSER_CHANNEL", "").strip() or None
        )

        _, ram_limit_mb = detect_memory_limits()
        env_low = os.environ.get("ECOTEK_LOW_MEM", "").strip()
        self.low_mem: bool = (env_low == "1") or (
            env_low != "0" and 0 < ram_limit_mb <= 1024
        )
        env_pc_safe = os.environ.get("ECOTEK_PC_SAFE_MEM", "").strip()
        self.pc_safe_mem: bool = (not self.low_mem) and (
            (env_pc_safe == "1")
            or (os.name == "nt" and 0 < ram_limit_mb <= 6144 and env_pc_safe != "0")
        )
        raw_max_tabs = os.environ.get("ECOTEK_MAX_OPEN_TABS", "").strip()
        if raw_max_tabs.isdigit():
            self.max_open_tabs = max(1, min(20, int(raw_max_tabs)))
        else:
            self.max_open_tabs = 2 if self.low_mem else 12
        force_tabs = os.environ.get("ECOTEK_FORCE_MAX_TABS", "").strip() == "1"
        if not force_tabs and 0 < ram_limit_mb <= 640 and self.max_open_tabs > 2:
            logger.warning(
                "Capping max_open_tabs from %d to 2 on %dMB container to prevent OOM (set ECOTEK_FORCE_MAX_TABS=1 to override).",
                self.max_open_tabs,
                ram_limit_mb,
            )
            self.max_open_tabs = 2

        self._started_mono = time.monotonic()
        self._playwright: Optional[Playwright] = None
        self._browser: Optional[Browser] = None
        self._browser_lock = asyncio.Lock()
        self._capacity_lock = asyncio.Lock()
        self._login_lock = asyncio.Lock()
        self._course_lock = asyncio.Lock()
        self._rotation_lock = asyncio.Lock()
        self._takeover_lock = asyncio.Lock()
        self._standby_mode: bool = False
        self._takeover_in_progress: bool = False
        self._auto_takeover_task: Optional[asyncio.Task] = None
        self._bg_task: Optional[asyncio.Task] = None
        self._batch_login_task: Optional[asyncio.Task] = None
        self._startup_resume_task: Optional[asyncio.Task] = None
        self._startup_resume_delay_sec: float = 4.0
        self._self_ping_task: Optional[asyncio.Task] = None
        raw_sp = os.environ.get("ECOTEK_SELF_PING", "").strip().lower()
        self.self_ping_enabled: bool = raw_sp not in ("0", "false", "no", "off")
        raw_sp_url = os.environ.get("ECOTEK_SELF_PING_URL", "").strip()
        render_ext = os.environ.get("RENDER_EXTERNAL_URL", "").strip().rstrip("/")
        self.self_ping_url: str = raw_sp_url or (f"{render_ext}/healthz" if render_ext else "")
        try:
            raw_sp_int = float(os.environ.get("ECOTEK_SELF_PING_INTERVAL_SEC", "240").strip() or "240")
        except ValueError:
            raw_sp_int = 240.0
        self.self_ping_interval_sec: float = max(60.0, raw_sp_int)
        self._last_self_ping_mono: float = 0.0
        self._stop_event = asyncio.Event()

        self.auto_rotate_enabled: bool = True
        self.auto_rotate_next_lesson: bool = True
        self.auto_rotate_next_course: bool = True
        self.auto_rotate_finish_grace_sec: float = 3.0
        self._rotation_active: bool = False
        self._rotation_action: str = ""
        self._rotation_target_url: str = ""
        self._rotation_target_title: str = ""
        self._rotation_enter_first_lesson: bool = True
        self._rotation_shared_lessons: list[dict] = []
        self._rotation_shared_first_url: str = ""
        self._rotation_direction: str = "next"
        self._rotation_participants: list[str] = []
        self._pinned_priority_keys: list[str] = list(DEFAULT_PINNED_PRIORITY_KEYS)
        self._secondary_priority_keys: list[str] = list(DEFAULT_SECONDARY_PRIORITY_KEYS)
        self._pinned_exclusive: bool = True
        self._pinned_exclusive_mode: str = "auto"  # "auto" | "always" | "never"
        self._pinned_daily_limit_sec: int = 8 * 3600
        self._rotation_queue: list[str] = []
        self._rotation_completed_ids: set[str] = set()
        self._rotation_prev_round_ids: set[str] = set()
        self._rotation_total: int = 0
        self._rotation_round: int = 0
        self._rotation_round_progressed: bool = False
        self._rotation_finished_all: bool = False
        self._rotation_current_course_url: str = ""
        self._rotation_current_course_title: str = ""
        self._rotation_visited_course_paths: list[str] = []
        self._rotation_course_index: int = 0

        self.remote_sync = RemoteStateSync.from_env(
            self.data_dir, secret=sync_secret or self.store.mobile_token
        )
        self.alerts = AlertNotifier.from_env()
        self._activity_log: deque[dict[str, Any]] = deque(maxlen=80)
        self._lesson_done_timestamps: deque[float] = deque(maxlen=200)
        self._lessons_completed_session: int = 0
        self._courses_completed_session: int = 0
        self._watchdog_heals_count: int = 0
        self._auto_relogins_count: int = 0
        self._ram_recycles_count: int = 0
        self._ram_peak_mb: int = 0
        self.rotation_strategy: str = "order"
        self.rotation_state_file: Path = self.data_dir / "rotation_state.json"
        self._completed_course_paths: set[str] = set()
        self._pending_resume_after_login: bool = False
        self._pending_autopilot_after_login: bool = False
        self._user_paused_rotation: bool = False
        self._ram_relief_until_mono: float = 0.0
        self._batch_login_retried: set[str] = set()
        self._rotation_retry_counts: dict[str, int] = {}
        self._course_recheck_counts: dict[tuple[str, str], int] = {}
        self._network_backoff_until_mono: float = 0.0
        self._network_outage_streak: int = 0
        self.network_retry_backoff_sec: float = 30.0
        self._last_bg_heartbeat_mono: float = time.monotonic()
        try:
            self.health_stale_threshold_sec: float = max(
                30.0, float(os.environ.get("ECOTEK_HEALTH_STALE_SEC", "180") or "180")
            )
        except ValueError:
            self.health_stale_threshold_sec = 180.0
        self._browser_launched_mono: float = 0.0
        self._browser_idle_since_mono: float = 0.0
        self._browser_recycle_pending: bool = False
        self._browser_recycle_reason: str = ""
        default_browser_age = 4 * 3600 if self.low_mem else 8 * 3600
        try:
            self.browser_max_age_sec: float = max(
                120.0,
                float(
                    os.environ.get(
                        "ECOTEK_BROWSER_MAX_AGE_SEC", str(default_browser_age)
                    )
                    or str(default_browser_age)
                ),
            )
        except ValueError:
            self.browser_max_age_sec = float(default_browser_age)
        try:
            self.browser_ram_drain_min_age_sec: float = max(
                60.0,
                float(
                    os.environ.get("ECOTEK_BROWSER_RAM_DRAIN_AGE_SEC", "900")
                    or "900"
                ),
            )
        except ValueError:
            self.browser_ram_drain_min_age_sec = 900.0
        self._last_rotation_state_digest: str = ""
        self._bg_aux_tasks: set[asyncio.Task] = set()
        self.auto_sync_progress_on_startup: bool = bool(
            os.environ.get("RENDER_EXTERNAL_URL", "").strip()
            or os.environ.get("ECOTEK_AUTO_SYNC_PROGRESS", "").strip() == "1"
        )
        self._progress_sync_task: Optional[asyncio.Task] = None
        self._progress_sync_state: dict[str, Any] = {
            "running": False,
            "done": 0,
            "total": 0,
            "updated": 0,
            "last_at": 0,
            "current_name": "",
            "error": "",
        }
        self.watchdog_frozen_timer_sec: float = 90.0
        self.watchdog_no_timer_reload_sec: float = 50.0
        self.watchdog_no_timer_rotate_sec: float = 100.0
        self._panes: dict[str, CloudBrowserPane] = {}
        self._batch_login_queue: list[tuple[str, str]] = []
        self._sync_panes_from_store()
        self._load_rotation_state()

    def _sync_panes_from_store(self) -> None:
        valid_ids = {acc.id for acc in self.store.accounts}
        for stale_id in [k for k in self._panes if k not in valid_ids]:
            self._panes.pop(stale_id, None)
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if pane is None:
                self._panes[acc.id] = CloudBrowserPane(self, acc)
            else:
                pane.sync_metadata(acc)

    def mark_remote_sync_dirty(self) -> None:
        if self.remote_sync.enabled:
            self.remote_sync.mark_dirty()

    async def sync_remote_now(self) -> dict[str, Any]:
        for pane in list(self._panes.values()):
            if pane.initialized:
                await pane.save_storage_state()
        return await self.remote_sync.push_if_changed(force=True)

    async def _run_startup_auto_resume(self, delay_override: Optional[float] = None) -> None:
        try:
            delay = max(
                0.0,
                float(
                    self._startup_resume_delay_sec
                    if delay_override is None
                    else delay_override
                ),
            )
            if delay > 0:
                await asyncio.sleep(delay)
            if self._stop_event.is_set() or self._user_paused_rotation or self._standby_mode:
                return
            logger.info(
                "Startup auto-resume starting (accounts=%d, active=%s, queue=%d)",
                len(self.store.accounts),
                self._rotation_active,
                len(self._rotation_queue),
            )
            if self._rotation_active or self._rotation_queue:
                await self.run_auto_rotation_step()
            else:
                await self.auto_resume_if_needed()
            logger.info(
                "Startup auto-resume done (open_tabs=%d/%d, queue=%d)",
                self.open_tab_count(),
                self.max_open_tabs,
                len(self._rotation_queue),
            )
            if (
                self.auto_sync_progress_on_startup
                and not self._stop_event.is_set()
                and not self._standby_mode
            ):
                self.start_sync_all_students_progress("all")
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.debug("Startup auto-resume warning: %s", exc)

    async def enter_standby(self) -> dict[str, Any]:
        """Flush state & cookies to remote sync, close all tabs, and enter zero-activity standby."""
        self._standby_mode = True
        self._batch_login_queue.clear()

        for task_attr in (
            "_startup_resume_task",
            "_batch_login_task",
            "_self_ping_task",
            "_progress_sync_task",
        ):
            task = getattr(self, task_attr, None)
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
                except Exception:
                    pass
            setattr(self, task_attr, None)

        self._save_rotation_state(skip_if_unchanged=False)
        for pane in list(self._panes.values()):
            if pane.initialized:
                try:
                    await asyncio.wait_for(pane.save_storage_state(), timeout=12.0)
                except Exception as exc:
                    logger.debug("Standby save_storage_state warning (%s): %s", pane.profile_name, exc)

        sync_res: dict[str, Any] = {"ok": False, "skipped": True, "reason": "disabled"}
        if self.remote_sync.enabled:
            try:
                sync_res = await asyncio.wait_for(
                    self.remote_sync.push_if_changed(force=True), timeout=25.0
                )
            except Exception as exc:
                sync_res = {"ok": False, "pushed": False, "error": str(exc)[:140]}
                logger.warning("Standby remote sync push failed: %s", exc)

        for pane in list(self._panes.values()):
            if pane.initialized:
                try:
                    await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                except Exception as exc:
                    logger.debug("Standby sleep_tab warning (%s): %s", pane.profile_name, exc)

        await self.close_idle_browser(stop_playwright=False)
        logger.info("Entered standby mode (sync_ok=%s)", sync_res.get("ok"))
        return {"ok": True, "standby_mode": True, "sync": sync_res}

    async def takeover_from_remote(
        self, *, force_pull: bool = True, resume_work: bool = True
    ) -> dict[str, Any]:
        """Exit standby, pull latest state from remote, reload panes/checkpoint, and resume work."""
        async with self._takeover_lock:
            self._takeover_in_progress = True
            self._standby_mode = False
            try:
                pull_res: dict[str, Any] = {
                    "ok": False,
                    "restored": False,
                    "skipped": True,
                    "reason": "disabled",
                }
                if self.remote_sync.enabled:
                    pull_res = await asyncio.wait_for(
                        self.remote_sync.pull_if_needed(force=force_pull),
                        timeout=25.0,
                    )

                if pull_res.get("restored") or force_pull:
                    self.store.load()
                    self._sync_panes_from_store()
                    for pane in list(self._panes.values()):
                        if not pane.initialized:
                            pane.last_url = ""
                            pane.resume_lesson_url = ""
                            pane.completed_lesson_paths.clear()
                            pane.completed_course_paths.clear()
                            pane.course_list.current_course_url = ""
                            pane.course_list.current_course_title = ""
                            pane.course_list.current_lesson_url = ""
                            pane.course_list.current_lesson_title = ""
                    self._load_rotation_state()

                if resume_work and not self._stop_event.is_set():
                    if (
                        self._startup_resume_task is not None
                        and not self._startup_resume_task.done()
                    ):
                        self._startup_resume_task.cancel()
                        try:
                            await self._startup_resume_task
                        except asyncio.CancelledError:
                            pass
                        except Exception:
                            pass
                    delay = min(1.5, max(0.0, float(self._startup_resume_delay_sec)))
                    self._startup_resume_task = asyncio.create_task(
                        self._run_startup_auto_resume(delay_override=delay),
                        name="EcoTekTakeoverResume",
                    )

                logger.info(
                    "Takeover from remote complete (restored=%s, resume_work=%s)",
                    pull_res.get("restored"),
                    resume_work,
                )
                return {"ok": True, "standby_mode": False, "sync": pull_res}
            finally:
                self._takeover_in_progress = False

    def schedule_auto_takeover_if_standby(self) -> bool:
        """If currently in standby, trigger background takeover on incoming user traffic."""
        if (
            not self._standby_mode
            or self._takeover_in_progress
            or self._stop_event.is_set()
        ):
            return False
        if self._auto_takeover_task is not None and not self._auto_takeover_task.done():
            return False
        self._auto_takeover_task = asyncio.create_task(
            self.takeover_from_remote(force_pull=True, resume_work=True),
            name="EcoTekAutoTakeover",
        )
        return True

    def _is_primary_pc_active_via_router(self) -> bool:
        """Check router /healthz X-EcoTek-Origin header to detect active primary PC."""
        try:
            if (
                os.name == "nt"
                and os.environ.get("ECOTEK_CHECK_PRIMARY_ROUTER", "").strip() != "1"
            ):
                return False
            router_url = os.environ.get("ECOTEK_ROUTER_URL", "").strip().rstrip("/")
            if not router_url.startswith(("http://", "https://")):
                return False
            req = urllib.request.Request(
                f"{router_url}/healthz",
                headers={"User-Agent": "EcoTek-Cloud-Node/1.0"},
                method="GET",
            )
            with urllib.request.urlopen(req, timeout=3.0) as resp:
                headers = getattr(resp, "headers", None)
                origin = ""
                if headers is not None:
                    if hasattr(headers, "items"):
                        for k, v in headers.items():
                            if str(k).lower() == "x-ecotek-origin":
                                origin = str(v).strip().lower()
                                break
                    elif hasattr(headers, "get"):
                        origin = str(
                            headers.get("X-EcoTek-Origin") or ""
                        ).strip().lower()
                return origin == "pc"
        except Exception:
            return False

    async def _check_primary_pc_active(self) -> bool:
        if (
            os.name == "nt"
            and os.environ.get("ECOTEK_CHECK_PRIMARY_ROUTER", "").strip() != "1"
        ):
            return False
        router_url = os.environ.get("ECOTEK_ROUTER_URL", "").strip().rstrip("/")
        if not router_url.startswith(("http://", "https://")):
            return False
        try:
            return bool(await asyncio.to_thread(self._is_primary_pc_active_via_router))
        except Exception:
            return False

    def _http_self_ping_sync(self, url: str) -> int:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "EcoTek-KeepAlive/1.0"},
            method="GET",
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            resp.read(256)
            return int(getattr(resp, "status", 200))

    async def _run_self_ping_once(self, url: str) -> None:
        try:
            status = await asyncio.to_thread(self._http_self_ping_sync, url)
            logger.info("Self keep-alive ping %s -> HTTP %d", url, status)
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            logger.debug("Self keep-alive ping warning: %s", exc)

    def maybe_schedule_self_ping(self, now_mono: Optional[float] = None) -> bool:
        if (
            self._standby_mode
            or not self.self_ping_enabled
            or not self.self_ping_url.startswith(("http://", "https://"))
            or self._stop_event.is_set()
        ):
            return False
        if not (
            self._rotation_active
            or self.open_tab_count() > 0
            or bool(self._batch_login_queue)
        ):
            return False
        if self._self_ping_task is not None and not self._self_ping_task.done():
            return False
        now = time.monotonic() if now_mono is None else float(now_mono)
        ref_mono = (
            self._last_self_ping_mono
            if self._last_self_ping_mono > 0.0
            else self._started_mono
        )
        if (now - ref_mono) < self.self_ping_interval_sec:
            return False
        self._last_self_ping_mono = now
        self._self_ping_task = asyncio.create_task(
            self._run_self_ping_once(self.self_ping_url), name="EcoTekSelfPing"
        )
        return True

    def _spawn_aux_task(self, coro: Any, name: str = "") -> asyncio.Task:
        task = asyncio.create_task(coro, name=name) if name else asyncio.create_task(coro)
        self._bg_aux_tasks.add(task)

        def _on_done(t: asyncio.Task) -> None:
            self._bg_aux_tasks.discard(t)
            if not t.cancelled():
                exc = t.exception()
                if exc is not None:
                    logger.debug("Aux background task error (%s): %s", name or "aux", exc)

        task.add_done_callback(_on_done)
        return task

    def check_health(self, now_mono: Optional[float] = None) -> dict[str, Any]:
        now = time.monotonic() if now_mono is None else float(now_mono)
        uptime_sec = max(0, int(now - float(self._started_mono)))
        age_sec = max(0.0, now - float(self._last_bg_heartbeat_mono))
        ok = True
        status = "ok"
        if self._bg_task is not None and not self._stop_event.is_set():
            if self._bg_task.done():
                try:
                    loop = asyncio.get_running_loop()
                except RuntimeError:
                    ok = False
                    status = "bg_loop_stopped"
                else:
                    self._last_bg_heartbeat_mono = now
                    self._bg_task = loop.create_task(
                        self._bg_loop(), name="EcoTekCloudBgLoop"
                    )
                    age_sec = 0.0
                    status = "bg_loop_respawned"
                    logger.warning("Healthcheck detected stopped _bg_loop — respawned.")
            elif age_sec > self.health_stale_threshold_sec:
                ok = False
                status = "bg_loop_stale"
        return {
            "ok": ok,
            "status": status,
            "open_tabs": int(self.open_tab_count()),
            "max_open_tabs": int(self.max_open_tabs),
            "pc_safe_mem": bool(self.pc_safe_mem),
            "uptime_sec": uptime_sec,
            "bg_heartbeat_age_sec": round(age_sec, 1),
            "standby_mode": bool(self._standby_mode),
            "takeover_in_progress": bool(self._takeover_in_progress),
        }

    def cleanup_runtime_garbage(
        self, max_temp_age_sec: float = 1800.0, now_wall: Optional[float] = None
    ) -> dict[str, int]:
        now_ts = time.time() if now_wall is None else float(now_wall)
        now_mono = time.monotonic()
        tmp_age_thresh = min(300.0, max(0.0, float(max_temp_age_sec)))
        orphan_sessions = 0
        stale_temp = 0
        cache_entries = 0
        stale_keys = 0

        valid_names = {pane.state_file.name for pane in self._panes.values()}
        try:
            for entry in list(self.sessions_dir.iterdir()):
                if not entry.is_file():
                    continue
                try:
                    age = now_ts - entry.stat().st_mtime
                except OSError:
                    continue
                if entry.name.endswith(".tmp") and age >= tmp_age_thresh:
                    try:
                        entry.unlink()
                        stale_temp += 1
                    except OSError:
                        pass
                elif (
                    valid_names
                    and entry.name.startswith("acc_")
                    and entry.name.endswith(".json")
                    and entry.name not in valid_names
                    and age >= 60.0
                ):
                    try:
                        entry.unlink()
                        orphan_sessions += 1
                    except OSError:
                        pass
        except OSError:
            pass

        try:
            for entry in list(self.data_dir.iterdir()):
                if not entry.is_file() or not entry.name.endswith(".tmp"):
                    continue
                try:
                    if (now_ts - entry.stat().st_mtime) >= tmp_age_thresh:
                        entry.unlink()
                        stale_temp += 1
                except OSError:
                    pass
        except OSError:
            pass

        temp_root = Path(tempfile.gettempdir())
        chromium_prefixes = (
            "playwright-artifacts-",
            "playwright_chromiumdev_profile-",
            ".org.chromium.Chromium.",
        )
        allow_chromium_sweep = os.name != "nt" and self._browser is None
        chromium_age_thresh = max(300.0, float(max_temp_age_sec))
        try:
            for entry in list(temp_root.iterdir()):
                name = entry.name
                is_ocr = name.startswith("ecotek_ocr_")
                is_chrom = allow_chromium_sweep and name.startswith(chromium_prefixes)
                if not is_ocr and not is_chrom:
                    continue
                thresh = max_temp_age_sec if is_ocr else chromium_age_thresh
                try:
                    if (now_ts - entry.stat().st_mtime) < thresh:
                        continue
                    if entry.is_dir():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
                    stale_temp += 1
                except OSError:
                    pass
        except OSError:
            pass

        for pane in list(self._panes.values()):
            for cache in (pane._raw_cache_by_q, pane._resized_cache):
                expired = [
                    k for k, (ts, _) in cache.items() if (now_mono - ts) >= FRAME_CACHE_TTL
                ]
                for k in expired:
                    cache.pop(k, None)
                    cache_entries += 1

        valid_ids = set(self._panes.keys())
        for k in [aid for aid in self._rotation_retry_counts if aid not in valid_ids]:
            self._rotation_retry_counts.pop(k, None)
            stale_keys += 1
        stale_retried = {aid for aid in self._batch_login_retried if aid not in valid_ids}
        if stale_retried:
            self._batch_login_retried -= stale_retried
            stale_keys += len(stale_retried)
        for key in [k for k in self._course_recheck_counts if k[0] not in valid_ids]:
            self._course_recheck_counts.pop(key, None)
            stale_keys += 1

        if orphan_sessions or stale_temp or stale_keys:
            logger.info(
                "Housekeeping cleaned: orphan_sessions=%d, stale_temp=%d, cache_entries=%d, stale_keys=%d",
                orphan_sessions,
                stale_temp,
                cache_entries,
                stale_keys,
            )
        return {
            "orphan_sessions": orphan_sessions,
            "stale_temp": stale_temp,
            "cache_entries": cache_entries,
            "stale_keys": stale_keys,
        }

    async def start(self) -> None:
        self._stop_event.clear()
        self.cleanup_runtime_garbage(max_temp_age_sec=600.0)
        restored = False
        if self.remote_sync.enabled:
            try:
                res = await asyncio.wait_for(
                    self.remote_sync.pull_if_needed(), timeout=15.0
                )
                if res.get("restored"):
                    restored = True
                    self.store.load()
                    self._sync_panes_from_store()
                    self._load_rotation_state()
            except asyncio.TimeoutError:
                logger.warning("RemoteStateSync startup pull timed out after 15s; continuing startup.")
        if await self._check_primary_pc_active():
            self._standby_mode = True
            logger.info(
                "Primary PC is active via router; starting Render in Standby mode (0 tabs)."
            )
        self._last_bg_heartbeat_mono = time.monotonic()
        if self._bg_task is None or self._bg_task.done():
            self._bg_task = asyncio.create_task(self._bg_loop(), name="EcoTekCloudBgLoop")
        if self.self_ping_enabled and self.self_ping_url:
            logger.info(
                "Self keep-alive configured: %s (every %ds)",
                self.self_ping_url,
                int(self.self_ping_interval_sec),
            )
        has_real_accounts = not is_placeholder_config(
            {
                "accounts": [
                    {
                        "name": a.name,
                        "cccd": a.effective_cccd,
                        "note": a.note,
                    }
                    for a in self.store.accounts
                ]
            }
        )
        should_auto_resume = (
            not self._standby_mode
            and (
                restored
                or has_real_accounts
                or self._rotation_active
                or bool(self._rotation_queue)
            )
        )
        if should_auto_resume and (
            self._startup_resume_task is None or self._startup_resume_task.done()
        ):
            self._startup_resume_task = asyncio.create_task(
                self._run_startup_auto_resume(), name="EcoTekStartupResume"
            )

    async def stop(self) -> None:
        self._stop_event.set()
        self._batch_login_queue.clear()
        if not self._standby_mode:
            self._save_rotation_state(skip_if_unchanged=False)
        for task in (
            self._auto_takeover_task,
            self._startup_resume_task,
            self._bg_task,
            self._batch_login_task,
            self._self_ping_task,
            self._progress_sync_task,
        ):
            if task is not None and not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        for task in list(self._bg_aux_tasks):
            if not task.done():
                task.cancel()
                try:
                    await task
                except asyncio.CancelledError:
                    pass
        self._bg_aux_tasks.clear()
        self._auto_takeover_task = None
        self._startup_resume_task = None
        self._bg_task = None
        self._batch_login_task = None
        self._self_ping_task = None
        self._progress_sync_task = None

        for pane in list(self._panes.values()):
            try:
                await pane.sleep_tab(mode="deep")
            except Exception:
                pass

        if self.remote_sync.enabled and not self._standby_mode:
            try:
                await asyncio.wait_for(
                    self.remote_sync.push_if_changed(force=True), timeout=8.0
                )
            except Exception as exc:
                logger.debug("Final remote sync push warning: %s", exc)

        async with self._browser_lock:
            if self._browser is not None:
                try:
                    await asyncio.wait_for(self._browser.close(), timeout=8.0)
                except Exception:
                    pass
                self._browser = None
                self._browser_launched_mono = 0.0
                self._browser_idle_since_mono = 0.0
            if self._playwright is not None:
                try:
                    await asyncio.wait_for(self._playwright.stop(), timeout=8.0)
                except Exception:
                    pass
                self._playwright = None

    async def _low_mem_route_handler(self, route: Any) -> None:
        try:
            req = route.request
            if should_abort_low_mem_request(
                getattr(req, "url", ""),
                getattr(req, "resource_type", ""),
            ):
                await route.abort()
                return
        except Exception:
            pass
        try:
            await route.continue_()
        except Exception:
            pass

    async def ensure_browser(self) -> Browser:
        async with self._browser_lock:
            if self._browser is not None and self._browser.is_connected():
                return self._browser
            if self._playwright is None:
                self._playwright = await async_playwright().start()

            args = [
                "--no-sandbox",
                "--disable-setuid-sandbox",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-software-rasterizer",
                "--disable-extensions",
                "--disable-background-networking",
                "--disable-sync",
                "--disable-default-apps",
                "--disable-translate",
                "--metrics-recording-only",
                "--no-first-run",
                "--mute-audio",
                "--disable-background-timer-throttling",
                "--disable-backgrounding-occluded-windows",
                "--disable-renderer-backgrounding",
            ]
            if self.low_mem:
                args.extend(
                    [
                        "--renderer-process-limit=1",
                        "--js-flags=--max-old-space-size=128",
                        "--disable-breakpad",
                        "--disable-component-update",
                        "--disable-features=BackForwardCache,Translate,MediaRouter",
                        "--disk-cache-size=4194304",
                        "--media-cache-size=1048576",
                        "--disable-canvas-aa",
                        "--disable-gpu-compositing",
                    ]
                )
            elif self.pc_safe_mem:
                args.extend(
                    [
                        "--renderer-process-limit=3",
                        "--js-flags=--max-old-space-size=192",
                        "--disable-breakpad",
                        "--disable-component-update",
                        "--disable-features=BackForwardCache,Translate,MediaRouter",
                        "--disk-cache-size=8388608",
                        "--media-cache-size=2097152",
                        "--disable-canvas-aa",
                        "--disable-gpu-compositing",
                    ]
                )
            else:
                args.extend(
                    [
                        "--disable-breakpad",
                        "--disable-component-update",
                        "--disk-cache-size=33554432",
                        "--media-cache-size=8388608",
                    ]
                )

            channels: list[Optional[str]] = (
                [self._browser_channel]
                if self._browser_channel
                else [None, "msedge", "chrome"]
            )
            last_exc: Optional[Exception] = None
            for ch in channels:
                try:
                    if ch:
                        self._browser = await self._playwright.chromium.launch(
                            headless=True, channel=ch, args=args
                        )
                    else:
                        self._browser = await self._playwright.chromium.launch(
                            headless=True, args=args
                        )
                    self._browser_launched_mono = time.monotonic()
                    self._browser_idle_since_mono = 0.0
                    logger.info("Playwright Chromium launched (channel=%s, low_mem=%s)", ch or "bundled", self.low_mem)
                    return self._browser
                except Exception as exc:
                    last_exc = exc
                    logger.debug("Playwright launch failed for channel=%s: %s", ch, exc)

            raise RuntimeError(f"Unable to launch Playwright Chromium: {last_exc}")

    def open_tab_count(self) -> int:
        return sum(1 for p in self._panes.values() if p.initialized)

    async def close_idle_browser(self, stop_playwright: bool = False) -> bool:
        """Close the Playwright Chromium process when zero tabs are open to free RAM."""
        async with self._browser_lock:
            if self.open_tab_count() > 0 or (
                self._browser is None and (not stop_playwright or self._playwright is None)
            ):
                return False
            browser = self._browser
            self._browser = None
            self._browser_launched_mono = 0.0
            self._browser_idle_since_mono = 0.0
            self._browser_recycle_pending = False
            self._browser_recycle_reason = ""
            if browser is not None:
                try:
                    await asyncio.wait_for(browser.close(), timeout=8.0)
                    logger.info("Closed idle Playwright Chromium process to free RAM")
                except Exception as exc:
                    logger.debug("close_idle_browser warning: %s", exc)
            if stop_playwright and self._playwright is not None:
                pw = self._playwright
                self._playwright = None
                try:
                    await asyncio.wait_for(pw.stop(), timeout=8.0)
                    logger.info("Stopped idle Playwright driver to free RAM")
                except Exception as exc:
                    logger.debug("close_idle_browser playwright stop warning: %s", exc)
                self.cleanup_runtime_garbage(max_temp_age_sec=300.0)
            gc.collect()
            return True

    async def maybe_recycle_browser(
        self,
        now_mono: Optional[float] = None,
        force: bool = False,
        reason: str = "max_age",
    ) -> bool:
        if self._browser is None:
            return False
        now = time.monotonic() if now_mono is None else float(now_mono)
        if self.open_tab_count() == 0 and not force:
            if self.low_mem:
                return await self.close_idle_browser()
            if self._browser_idle_since_mono <= 0.0:
                self._browser_idle_since_mono = now
                return False
            if (now - self._browser_idle_since_mono) >= 180.0:
                return await self.close_idle_browser()
            return False
        self._browser_idle_since_mono = 0.0

        age = (now - self._browser_launched_mono) if self._browser_launched_mono > 0 else 0.0
        ram_used, ram_limit = detect_memory_limits()
        if os.name == "nt" and not self.low_mem:
            early_ram = bool(
                ram_limit > 0
                and age >= 7200.0
                and self.is_ram_pressured(ram_used, ram_limit, hard=True)
            )
        else:
            early_ram = bool(
                ram_limit > 0 and ram_used >= int(ram_limit * 0.85) and age >= 1800.0
            )
        if not force and age < self.browser_max_age_sec and not early_ram:
            if (
                self.low_mem
                and self._rotation_active
                and not self._browser_recycle_pending
                and age >= self.browser_ram_drain_min_age_sec
                and self.is_ram_pressured(ram_used, ram_limit, hard=False)
            ):
                self._browser_recycle_pending = True
                self._browser_recycle_reason = "ram_soft_drain"
                logger.info(
                    "Scheduled graceful Chromium recycle after current tabs finish (ram=%d/%d MB, age=%ds, open_tabs=%d)",
                    ram_used,
                    ram_limit,
                    int(age),
                    self.open_tab_count(),
                )
            return False
        if (
            self._stop_event.is_set()
            or self._login_lock.locked()
            or self._course_lock.locked()
        ):
            return False
        if not force:
            for pane in self._panes.values():
                if (
                    pane.initialized
                    and pane.lesson_timer.has_lesson
                    and not pane.lesson_timer.paused
                ):
                    rem = pane.lesson_timer.remaining_seconds(now_mono=now)
                    if rem is not None and 0 < rem <= 45:
                        return False

        async with self._rotation_lock:
            open_panes = [p for p in self._panes.values() if p.initialized]
            requeued_ids: list[str] = []
            manual_restore: list[tuple[CloudBrowserPane, str, bool]] = []
            for pane in open_panes:
                cur_u = pane.current_url or pane.last_url
                was_bg = pane.background_sleep
                if (
                    is_lesson_slide_url(cur_u)
                    and canonical_course_path(cur_u) not in pane.completed_lesson_paths
                ):
                    pane.resume_lesson_url = cur_u
                await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                if self._rotation_active:
                    requeued_ids.append(pane.account_id)
                else:
                    manual_restore.append((pane, cur_u, was_bg))
            if requeued_ids:
                req_set = set(requeued_ids)
                self._rotation_queue = [
                    *requeued_ids,
                    *[aid for aid in self._rotation_queue if aid not in req_set],
                ]
            async with self._browser_lock:
                if self._browser is not None:
                    try:
                        await asyncio.wait_for(self._browser.close(), timeout=8.0)
                    except Exception:
                        pass
                    self._browser = None
                    self._browser_launched_mono = 0.0
                    self._browser_idle_since_mono = 0.0
                if self._playwright is not None:
                    try:
                        await asyncio.wait_for(self._playwright.stop(), timeout=8.0)
                    except Exception:
                        pass
                    self._playwright = None
            self.cleanup_runtime_garbage(max_temp_age_sec=300.0)
            self._browser_recycle_pending = False
            self._browser_recycle_reason = ""
            self._ram_relief_until_mono = 0.0
            self._ram_recycles_count += 1
            gc.collect()
            if requeued_ids:
                self._save_rotation_state()
            for pane, restore_url, was_bg in manual_restore:
                await pane.ensure_initialized(initial_url=restore_url or None)
                if was_bg:
                    await pane.sleep_tab(mode="background", close_browser_if_idle=False)
            eff_reason = "ram_pressure" if early_ram and age < self.browser_max_age_sec else reason
            self.record_activity(
                "ram_drain",
                f"Đã xả sạch cache Chromium ({eff_reason}, {len(requeued_ids)} tab xếp lại)",
            )
            logger.info(
                "Recycled Chromium browser (reason=%s, age=%ds, requeued=%d, restored=%d)",
                eff_reason,
                int(age),
                len(requeued_ids),
                len(manual_restore),
            )
            return True

    async def prepare_for_ocr(self) -> dict[str, Any]:
        """Reclaim idle browser RAM before launching OCR subprocess on low-mem hosts."""
        if not self.low_mem:
            return {"ok": True, "slept_tabs": 0, "browser_closed": False}

        had_browser = self._browser is not None
        slept_tabs = 0
        for pane in list(self._panes.values()):
            if pane.initialized and not pane.is_active_learning_session():
                ok, mode = await pane.sleep_tab(mode="deep")
                if ok and mode == "deep":
                    slept_tabs += 1

        if self.open_tab_count() == 0:
            await self.close_idle_browser()
        browser_closed = had_browser and (self._browser is None)

        if slept_tabs > 0 or browser_closed:
            gc.collect()
            await asyncio.sleep(0.2)

        ram_used_mb, ram_limit_mb = detect_memory_limits()
        if (
            ram_limit_mb > 0
            and (ram_limit_mb - ram_used_mb) < 200
            and self.open_tab_count() > 0
        ):
            return {
                "ok": False,
                "error": "low_ram_for_ocr",
                "message": (
                    f"RAM Cloud đang cao ({ram_used_mb}/{ram_limit_mb} MB do "
                    f"{self.open_tab_count()} tab đang đếm giờ). Hãy ngủ sâu bớt tab "
                    "hoặc chờ xong bài rồi quét ảnh CCCD."
                ),
                "slept_tabs": slept_tabs,
                "browser_closed": browser_closed,
                "ram_used_mb": ram_used_mb,
                "ram_limit_mb": ram_limit_mb,
            }

        return {
            "ok": True,
            "slept_tabs": slept_tabs,
            "browser_closed": browser_closed,
            "ram_used_mb": ram_used_mb,
            "ram_limit_mb": ram_limit_mb,
        }

    def is_ram_pressured(
        self, ram_used_mb: int, ram_limit_mb: int, hard: bool = False
    ) -> bool:
        if ram_limit_mb <= 0:
            return False
        if self.low_mem:
            if hard:
                return ram_used_mb >= int(ram_limit_mb * 0.86) or (ram_limit_mb - ram_used_mb) < 70
            return ram_used_mb >= int(ram_limit_mb * 0.78) or (ram_limit_mb - ram_used_mb) < 100
        if os.name == "nt":
            free_mb = max(0, ram_limit_mb - ram_used_mb)
            if hard:
                return free_mb < 65 or ram_used_mb >= int(ram_limit_mb * 0.985)
            return free_mb < 95 or ram_used_mb >= int(ram_limit_mb * 0.975)
        if hard:
            return ram_used_mb >= int(ram_limit_mb * 0.88) or (ram_limit_mb - ram_used_mb) < 90
        return ram_used_mb >= int(ram_limit_mb * 0.82) or (ram_limit_mb - ram_used_mb) < 130

    async def reclaim_ram_if_critical(self) -> int:
        ram_used, ram_limit = detect_memory_limits()
        if not self.is_ram_pressured(ram_used, ram_limit, hard=True):
            return 0
        candidates = [
            p
            for p in self._panes.values()
            if p.initialized
            and p.account_id != self.store.active_account_id
            and not p.is_active_learning_session()
        ]
        if candidates:
            candidates.sort(
                key=lambda p: (
                    self._pane_priority_rank(p),
                    0 if p.background_sleep else 1,
                    1 if p.is_logged_in_session() else 0,
                    p.last_activity_mono,
                )
            )
            victim = candidates[0]
            logger.warning(
                "Critical RAM (%d/%d MB): deep-sleeping idle tab %s (%s)",
                ram_used,
                ram_limit,
                victim.account_name,
                victim.account_id,
            )
            ok, mode = await victim.sleep_tab(mode="deep")
            if ok and mode == "deep":
                gc.collect()
                return 1
            return 0

        # Emergency relief valve: if all open tabs are learning and RAM is critical,
        # deep-sleep 1 background learning tab (saving its lesson URL at the front of the queue)
        # so the container avoids an OOM restart.
        if self.open_tab_count() <= 1:
            return 0
        learning_candidates = [
            p
            for p in self._panes.values()
            if p.initialized and p.account_id != self.store.active_account_id
        ]
        if not learning_candidates:
            return 0
        learning_candidates.sort(
            key=lambda p: (
                self._pane_priority_rank(p),
                0 if p.background_sleep else 1,
                -(p.lesson_timer.remaining_seconds() or 0),
                p.last_activity_mono,
            )
        )
        victim = learning_candidates[0]
        cur_u = victim.current_url or victim.last_url
        if is_lesson_slide_url(cur_u):
            victim.resume_lesson_url = cur_u
        logger.warning(
            "Critical RAM (%d/%d MB): emergency deep-sleeping learning tab %s (%s) and requeuing at front",
            ram_used,
            ram_limit,
            victim.account_name,
            victim.account_id,
        )
        ok, mode = await victim.sleep_tab(mode="deep", close_browser_if_idle=False)
        if ok and mode == "deep":
            self._rotation_queue = [
                victim.account_id,
                *[aid for aid in self._rotation_queue if aid != victim.account_id],
            ]
            if victim.account_id not in self._rotation_participants:
                self._rotation_participants.append(victim.account_id)
            self._rotation_active = True
            self._ram_relief_until_mono = time.monotonic() + (
                60.0 if self.pc_safe_mem else 30.0
            )
            self._save_rotation_state()
            gc.collect()
            return 1
        return 0

    async def ensure_tab_capacity(
        self, exclude_id: str, auto_sleep_idle: bool = True
    ) -> tuple[bool, str]:
        async with self._capacity_lock:
            open_panes = [
                p
                for p in self._panes.values()
                if p.initialized and p.account_id != exclude_id
            ]
            ram_used, ram_limit = detect_memory_limits()
            over_limit = len(open_panes) >= self.max_open_tabs
            ram_soft = bool(open_panes) and self.is_ram_pressured(
                ram_used, ram_limit, hard=False
            )
            if not over_limit and not ram_soft:
                return (True, "")
            if not auto_sleep_idle:
                return (False, "max_tabs_reached" if over_limit else "low_ram")

            # Prefer sleeping an inactive pane that has no running lesson countdown.
            pool = [
                p
                for p in open_panes
                if p.account_id != self.store.active_account_id
                and not p.is_active_learning_session()
            ]
            pool.sort(
                key=lambda p: (
                    1 if p.is_logged_in_session() else 0,
                    p.last_activity_mono,
                )
            )
            while pool and (
                len(open_panes) >= self.max_open_tabs
                or (
                    open_panes
                    and self.is_ram_pressured(ram_used, ram_limit, hard=False)
                )
            ):
                victim = pool.pop(0)
                logger.info(
                    "Auto-sleeping idle tab %s (%s) [open=%d/%d, ram=%d/%d MB]",
                    victim.account_name,
                    victim.account_id,
                    len(open_panes),
                    self.max_open_tabs,
                    ram_used,
                    ram_limit,
                )
                await victim.sleep_tab(mode="deep")
                open_panes = [p for p in open_panes if p.account_id != victim.account_id]
                ram_used, ram_limit = detect_memory_limits()

            if len(open_panes) >= self.max_open_tabs:
                return (False, "max_tabs_reached")
            if open_panes and self.is_ram_pressured(ram_used, ram_limit, hard=True):
                return (False, "low_ram")
            return (True, "")

    async def _bg_loop(self) -> None:
        tick = 0
        while not self._stop_event.is_set():
            try:
                self._last_bg_heartbeat_mono = time.monotonic()
                await asyncio.sleep(2.0 if self.low_mem else 1.5)
                if self._stop_event.is_set():
                    break
                tick += 1
                self._last_bg_heartbeat_mono = time.monotonic()

                if self._standby_mode:
                    continue

                # Refresh active lesson timers & page metadata in parallel.
                active_panes = [
                    pane
                    for pane in list(self._panes.values())
                    if pane.initialized and pane.page is not None and not pane.page.is_closed()
                ]
                if active_panes and not self._stop_event.is_set():
                    await asyncio.gather(
                        *(
                            asyncio.wait_for(pane._refresh_meta_and_timer(), timeout=25.0)
                            for pane in active_panes
                        ),
                        return_exceptions=True,
                    )

                if not self._stop_event.is_set():
                    await self.run_auto_rotation_step()
                    if not self._rotation_active:
                        now_bg = time.monotonic()
                        if self._tick_daily_study_counters(now_bg):
                            self._save_rotation_state()
                        await self._heal_manual_open_tabs(now_bg)

                await self.reclaim_ram_if_critical()

                if tick % 15 == 0 and not self._stop_event.is_set():
                    await self.maybe_recycle_browser()

                self.maybe_schedule_self_ping()

                # Save storage state every ~30s (only writing when content actually changed).
                if tick % 12 == 0:
                    for pane in list(self._panes.values()):
                        if pane.initialized:
                            try:
                                await asyncio.wait_for(
                                    pane.save_storage_state(skip_if_unchanged=True),
                                    timeout=12.0,
                                )
                            except Exception:
                                pass
                    self._save_rotation_state(skip_if_unchanged=True)
                    if self.remote_sync.enabled:
                        await asyncio.wait_for(
                            self.remote_sync.push_if_changed(force=False), timeout=35.0
                        )
                elif (
                    tick % 6 == 0
                    and self.remote_sync.enabled
                    and self.remote_sync._dirty
                ):
                    await asyncio.wait_for(
                        self.remote_sync.push_if_changed(force=False), timeout=35.0
                    )

                if tick % 900 == 0:
                    self.cleanup_runtime_garbage(max_temp_age_sec=1800.0)
                self._last_bg_heartbeat_mono = time.monotonic()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self._last_bg_heartbeat_mono = time.monotonic()
                logger.debug("Background loop warning: %s", exc)

    def _ensure_batch_login_worker(self) -> None:
        if self._batch_login_task is not None and not self._batch_login_task.done():
            return
        self._batch_login_task = asyncio.create_task(
            self._run_batch_login_worker(), name="EcoTekCloudBatchLogin"
        )

    def _can_auto_relogin_pane(self, pane: Optional[CloudBrowserPane]) -> bool:
        if pane is None:
            return False
        digits = "".join(ch for ch in str(pane.account_cccd or "") if ch.isdigit())
        if len(digits) != 12:
            return False
        if pane.login_status == "captcha":
            return False
        if str(pane.login_error or "").startswith("EcoTek báo lỗi:"):
            return False
        return True

    async def _run_batch_login_worker(self) -> None:
        delay = 1.2 if self.low_mem else 0.8
        while self._batch_login_queue and not self._stop_event.is_set():
            acc_id, cccd = self._batch_login_queue.pop(0)
            pane = self._panes.get(acc_id)
            if pane is not None:
                async with self._login_lock:
                    if not self._stop_event.is_set():
                        status = await pane.start_auto_login(cccd)
                        should_retry = (
                            status == "error"
                            and acc_id not in self._batch_login_retried
                            and self._can_auto_relogin_pane(pane)
                        )
                        if status == "logged_in":
                            self._batch_login_retried.discard(acc_id)
                            if self._rotation_active:
                                if acc_id not in self._rotation_participants:
                                    self._rotation_participants.append(acc_id)
                                if (
                                    acc_id not in self._rotation_completed_ids
                                    and acc_id not in self._rotation_queue
                                    and not pane.is_active_learning_session()
                                ):
                                    self._rotation_queue.insert(0, acc_id)
                                self._rotation_total = max(
                                    int(self._rotation_total or 0),
                                    len(self._rotation_participants),
                                )
                                self._save_rotation_state()
                        elif should_retry:
                            self._batch_login_retried.add(acc_id)
                            pane.login_status = "queued"
                            pane.login_error = ""
                            self._batch_login_queue.append((acc_id, cccd))
                        has_more = bool(self._batch_login_queue)
                        if (
                            status == "logged_in"
                            and pane.initialized
                            and not pane.is_active_learning_session()
                        ):
                            await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=not has_more
                            )
                        if (
                            status == "logged_in"
                            and pane.state_file.exists()
                            and self.auto_sync_progress_on_startup
                        ):
                            try:
                                await pane.sync_courses_via_http()
                                self._save_rotation_state()
                            except Exception:
                                pass
                        elif (
                            status == "error"
                            and (has_more or should_retry)
                            and pane.initialized
                            and not pane.is_active_learning_session()
                        ):
                            await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=False
                            )
            if self._batch_login_queue and not self._stop_event.is_set():
                await asyncio.sleep(delay)
        if not self._stop_event.is_set() and self.remote_sync.enabled:
            try:
                await self.remote_sync.push_if_changed(force=False)
            except Exception as exc:
                logger.debug("Post-batch-login remote sync warning: %s", exc)
        if not self._stop_event.is_set() and self._pending_resume_after_login:
            self._pending_resume_after_login = False
            self._pending_autopilot_after_login = False
            try:
                await self.run_auto_rotation_step()
            except Exception as exc:
                logger.debug("Auto-resume after batch login warning: %s", exc)
        elif not self._stop_event.is_set() and self._pending_autopilot_after_login:
            self._pending_autopilot_after_login = False
            try:
                await self.auto_pilot_start_if_idle()
            except Exception as exc:
                logger.debug("Auto-pilot after batch login warning: %s", exc)

    def _ordered_accounts(self) -> list[AccountItem]:
        if not self.store.auto_sort_by_timer:
            return list(self.store.accounts)

        def _lookup(acc: AccountItem):
            pane = self._panes.get(acc.id)
            if pane is None:
                return (False, None)
            return (pane.initialized, pane.lesson_timer)

        return sort_accounts_by_countdown(self.store.accounts, _lookup)

    def _pane_progress_key(self, pane: Optional[CloudBrowserPane]) -> str:
        if pane is None:
            return ""
        digits = "".join(ch for ch in str(pane.account_cccd or "") if ch.isdigit())
        if len(digits) == 12:
            return f"c:{digits}"
        name = str(pane.account_name or "").strip().lower()
        return f"n:{name}" if name else ""

    def _find_pane_by_progress_key(self, key: str) -> Optional[CloudBrowserPane]:
        norm_key = str(key or "").strip()
        if not norm_key:
            return None
        for pane in self._panes.values():
            if self._pane_progress_key(pane) == norm_key:
                return pane
        if norm_key.startswith("c:"):
            digits = norm_key[2:]
            for pane in self._panes.values():
                p_digits = "".join(ch for ch in str(pane.account_cccd or "") if ch.isdigit())
                if p_digits == digits:
                    return pane
        elif norm_key.startswith("n:"):
            name = norm_key[2:].strip().lower()
            for pane in self._panes.values():
                if str(pane.account_name or "").strip().lower() == name:
                    return pane
        return None

    def export_learning_checkpoint(self) -> dict[str, Any]:
        self._prune_rotation_ids()
        participant_keys: list[str] = []
        for aid in self._rotation_participants:
            k = self._pane_progress_key(self._panes.get(aid))
            if k and k not in participant_keys:
                participant_keys.append(k)
        queue_keys: list[str] = []
        for aid in self._rotation_queue:
            k = self._pane_progress_key(self._panes.get(aid))
            if k and k not in queue_keys:
                queue_keys.append(k)
        completed_keys: list[str] = []
        for aid in sorted(self._rotation_completed_ids):
            k = self._pane_progress_key(self._panes.get(aid))
            if k and k not in completed_keys:
                completed_keys.append(k)
        prev_round_keys: list[str] = []
        for aid in sorted(self._rotation_prev_round_ids):
            k = self._pane_progress_key(self._panes.get(aid))
            if k and k not in prev_round_keys:
                prev_round_keys.append(k)

        students: dict[str, Any] = {}
        total_completed_lessons = 0
        in_progress_count = 0
        all_completed_courses: set[str] = set(self._completed_course_paths)
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if pane is None:
                continue
            key = self._pane_progress_key(pane)
            if not key:
                continue
            eff_url = (
                pane.current_url
                if pane.initialized and (is_lesson_slide_url(pane.current_url) or is_course_channel_url(pane.current_url))
                else (pane.resume_lesson_url or pane.last_url or pane.current_url)
            )
            eff_lesson_path = canonical_course_path(eff_url) if is_lesson_slide_url(eff_url) else ""
            is_finished_timer = bool(
                pane.initialized
                and pane.lesson_timer.has_lesson
                and pane.lesson_timer.is_finished()
            )
            rem_sec = (
                pane.lesson_timer.remaining_seconds()
                if pane.initialized and pane.lesson_timer.has_lesson
                else None
            )
            in_prog = bool(
                pane.account_id not in self._rotation_completed_ids
                and (
                    bool(pane.resume_lesson_url)
                    or (
                        bool(eff_lesson_path)
                        and eff_lesson_path not in pane.completed_lesson_paths
                        and not is_finished_timer
                        and (rem_sec is None or rem_sec > 0)
                    )
                )
            )
            if in_prog:
                in_progress_count += 1
            total_completed_lessons += len(pane.completed_lesson_paths)
            all_completed_courses.update(pane.completed_course_paths)
            students[key] = {
                "last_url": str(eff_url or ""),
                "current_course_url": str(pane.course_list.current_course_url or ""),
                "current_course_title": str(pane.course_list.current_course_title or ""),
                "current_lesson_url": str(pane.course_list.current_lesson_url or ""),
                "current_lesson_title": str(pane.course_list.current_lesson_title or ""),
                "in_progress": in_prog,
                "remaining_sec": int(rem_sec) if rem_sec is not None else None,
                "daily_study_date": str(pane.daily_study_date or ""),
                "daily_study_sec": int(pane.daily_study_sec or 0),
                "daily_limit_date": str(pane.daily_limit_date or ""),
                "completed_lesson_paths": sorted(pane.completed_lesson_paths),
                "completed_course_paths": sorted(pane.completed_course_paths),
                "courses_progress": [
                    {
                        "url": c.url,
                        "title": c.title,
                        "progress_pct": (100 if c.is_100_complete() else c.progress_pct),
                        "completed": bool(c.is_100_complete()),
                    }
                    for c in pane.course_list.courses
                    if is_course_channel_url(c.url)
                ][:40],
            }

        courses_catalog: list[dict[str, Any]] = []
        seen_c_paths: set[str] = set()
        for pane in self._panes.values():
            for c in pane.course_list.courses:
                cp_c = canonical_course_path(c.url)
                if not cp_c or cp_c in seen_c_paths or not is_course_channel_url(c.url):
                    continue
                seen_c_paths.add(cp_c)
                courses_catalog.append(
                    {
                        "url": c.url,
                        "title": c.title,
                        "progress_pct": None,
                        "completed": False,
                        "first_lesson_url": c.first_lesson_url,
                    }
                )
                if len(courses_catalog) >= 40:
                    break
            if len(courses_catalog) >= 40:
                break

        return {
            "version": 1,
            "saved_at": int(time.time()),
            "auto_rotate": {
                "enabled": bool(self.auto_rotate_enabled),
                "auto_next_lesson": bool(self.auto_rotate_next_lesson),
                "auto_next_course": bool(self.auto_rotate_next_course),
                "strategy": str(self.rotation_strategy or "order"),
                "active": bool(self._rotation_active),
                "action": str(self._rotation_action or "resume"),
                "direction": str(self._rotation_direction or "next"),
                "round": int(self._rotation_round),
                "course_index": int(self._rotation_course_index),
                "current_course_url": str(self._rotation_current_course_url),
                "current_course_title": str(self._rotation_current_course_title),
                "target_url": str(self._rotation_target_url),
                "target_title": str(self._rotation_target_title),
                "enter_first_lesson": bool(self._rotation_enter_first_lesson),
                "visited_course_paths": list(self._rotation_visited_course_paths),
                "completed_course_paths": sorted(self._completed_course_paths),
                "participant_keys": participant_keys,
                "pinned_priority_keys": list(self._pinned_priority_keys),
                "secondary_priority_keys": list(self._secondary_priority_keys),
                "pinned_exclusive": bool(self._pinned_exclusive),
                "pinned_exclusive_mode": str(self._pinned_exclusive_mode or "auto"),
                "pinned_daily_limit_sec": int(self._pinned_daily_limit_sec),
                "queue_keys": queue_keys,
                "completed_keys": completed_keys,
                "prev_round_keys": prev_round_keys,
                "courses_catalog": courses_catalog,
            },
            "students": students,
            "summary": {
                "completed_lessons": total_completed_lessons,
                "completed_courses": len(all_completed_courses),
                "in_progress_students": in_progress_count,
                "completed_students_in_round": len(self._rotation_completed_ids),
            },
        }

    def _save_rotation_state(self, skip_if_unchanged: bool = False) -> bool:
        try:
            payload = self.export_learning_checkpoint()
            stable = {k: v for k, v in payload.items() if k != "saved_at"}
            digest = hashlib.sha256(
                json.dumps(stable, ensure_ascii=False, sort_keys=True).encode("utf-8")
            ).hexdigest()
            if (
                skip_if_unchanged
                and digest == self._last_rotation_state_digest
                and self.rotation_state_file.exists()
            ):
                return False
            _atomic_write_text(
                self.rotation_state_file,
                json.dumps(payload, ensure_ascii=False, indent=2),
            )
            self._last_rotation_state_digest = digest
            self.mark_remote_sync_dirty()
            return True
        except Exception as exc:
            logger.debug("Save rotation_state warning: %s", exc)
            return False

    def _load_rotation_state(self) -> bool:
        if not self.rotation_state_file.exists():
            return False
        try:
            parsed = json.loads(self.rotation_state_file.read_text(encoding="utf-8"))
        except Exception as exc:
            logger.debug("Load rotation_state warning: %s", exc)
            return False
        if not isinstance(parsed, dict):
            return False
        res = self.restore_learning_checkpoint(parsed, resume_after_login=False)
        return bool(res.get("ok"))

    def restore_learning_checkpoint(
        self, checkpoint: dict[str, Any], resume_after_login: bool = True
    ) -> dict[str, Any]:
        if not isinstance(checkpoint, dict):
            return {"ok": False, "error": "invalid_checkpoint"}
        self._user_paused_rotation = False
        self._rotation_retry_counts.clear()
        self._clear_network_outage_unlocked()

        raw_students = checkpoint.get("students")
        restored_students = 0
        if isinstance(raw_students, dict):
            for key, sdata in raw_students.items():
                if not isinstance(sdata, dict):
                    continue
                pane = self._find_pane_by_progress_key(str(key))
                if pane is None:
                    continue
                restored_students += 1
                pane.daily_study_date = str(sdata.get("daily_study_date") or "")
                try:
                    pane.daily_study_sec = max(0, int(sdata.get("daily_study_sec") or 0))
                except (TypeError, ValueError):
                    pane.daily_study_sec = 0
                pane.daily_limit_date = str(sdata.get("daily_limit_date") or "")
                self._reset_pane_daily_if_new_day(pane, self._local_date_str())
                for lp in sdata.get("completed_lesson_paths") or []:
                    cp = canonical_course_path(str(lp))
                    if cp:
                        pane.completed_lesson_paths.add(cp)
                for cp_raw in sdata.get("completed_course_paths") or []:
                    cp = canonical_course_path(str(cp_raw))
                    if cp:
                        pane.completed_course_paths.add(cp)
                raw_cp_list = sdata.get("courses_progress")
                if isinstance(raw_cp_list, list) and raw_cp_list:
                    pane.course_list.update_from_payload(
                        {
                            "status": "ready",
                            "logged_in": True,
                            "courses": raw_cp_list,
                        }
                    )
                    pane._absorb_ecotek_completed_flags()

                last_u = normalize_course_url(str(sdata.get("last_url") or ""))
                if last_u and (is_lesson_slide_url(last_u) or is_course_channel_url(last_u)) and not pane.last_url:
                    pane.last_url = last_u
                cur_cu = normalize_course_url(str(sdata.get("current_course_url") or ""))
                cur_ct = str(sdata.get("current_course_title") or "")
                if cur_cu and is_course_channel_url(cur_cu) and not pane.course_list.current_course_url:
                    pane.course_list.current_course_url = cur_cu
                    if cur_ct and not pane.course_list.current_course_title:
                        pane.course_list.current_course_title = cur_ct
                cur_lu = normalize_course_url(str(sdata.get("current_lesson_url") or ""))
                cur_lt = str(sdata.get("current_lesson_title") or "")
                if cur_lu and is_lesson_slide_url(cur_lu) and not pane.course_list.current_lesson_url:
                    pane.course_list.current_lesson_url = cur_lu
                    if cur_lt and not pane.course_list.current_lesson_title:
                        pane.course_list.current_lesson_title = cur_lt

                if (
                    bool(sdata.get("in_progress"))
                    and last_u
                    and is_lesson_slide_url(last_u)
                    and canonical_course_path(last_u) not in pane.completed_lesson_paths
                ):
                    pane.resume_lesson_url = last_u

        ar = checkpoint.get("auto_rotate")
        if isinstance(ar, dict):
            if "enabled" in ar:
                self.auto_rotate_enabled = bool(ar.get("enabled", True))
            if "auto_next_lesson" in ar:
                self.auto_rotate_next_lesson = bool(ar.get("auto_next_lesson", True))
            if "auto_next_course" in ar:
                self.auto_rotate_next_course = bool(ar.get("auto_next_course", True))
            raw_strat = str(ar.get("strategy") or "order").strip().lower()
            self.rotation_strategy = (
                raw_strat if raw_strat in ("order", "smart", "finish_first") else "order"
            )
            self._rotation_action = str(ar.get("action") or "resume")
            self._rotation_direction = str(ar.get("direction") or "next")
            self._rotation_round = max(0, int(ar.get("round") or 0))
            self._rotation_course_index = max(0, int(ar.get("course_index") or 0))
            self._rotation_current_course_url = str(ar.get("current_course_url") or "")
            self._rotation_current_course_title = str(ar.get("current_course_title") or "")
            self._rotation_target_url = str(ar.get("target_url") or "")
            self._rotation_target_title = str(ar.get("target_title") or "")
            self._rotation_enter_first_lesson = bool(ar.get("enter_first_lesson", True))
            self._rotation_visited_course_paths = [
                cp
                for cp in (
                    canonical_course_path(str(x))
                    for x in (ar.get("visited_course_paths") or [])
                )
                if cp
            ]
            for cp_raw in ar.get("completed_course_paths") or []:
                cp = canonical_course_path(str(cp_raw))
                if cp:
                    self._completed_course_paths.add(cp)
            raw_catalog = ar.get("courses_catalog")
            if isinstance(raw_catalog, list) and raw_catalog:
                clean_catalog = _strip_course_completion(raw_catalog)
                for p in self._panes.values():
                    if not p.course_list.courses:
                        p.course_list.update_from_payload(
                            {
                                "status": "ready",
                                "logged_in": True,
                                "courses": clean_catalog,
                            }
                        )

            completed_ids: set[str] = set()
            for ck in ar.get("completed_keys") or []:
                p = self._find_pane_by_progress_key(str(ck))
                if p is not None:
                    completed_ids.add(p.account_id)
                    p.resume_lesson_url = ""
            self._rotation_completed_ids = completed_ids

            prev_round_ids: set[str] = set()
            for prk in ar.get("prev_round_keys") or []:
                p = self._find_pane_by_progress_key(str(prk))
                if p is not None:
                    prev_round_ids.add(p.account_id)
            self._rotation_prev_round_ids = prev_round_ids

            participants: list[str] = []
            for pk in ar.get("participant_keys") or []:
                p = self._find_pane_by_progress_key(str(pk))
                if p is not None and p.account_id not in participants:
                    participants.append(p.account_id)
            if not participants:
                participants = [
                    acc.id for acc in self.store.accounts if acc.id in self._panes
                ]
            self._rotation_participants = participants

            if "pinned_priority_keys" in ar:
                norm_pinned: list[str] = []
                for pk_raw in ar.get("pinned_priority_keys") or []:
                    nk = self._normalize_pinned_key(str(pk_raw))
                    if nk and nk not in norm_pinned:
                        norm_pinned.append(nk)
                self._pinned_priority_keys = norm_pinned
            if "secondary_priority_keys" in ar:
                norm_sec: list[str] = []
                for sk_raw in ar.get("secondary_priority_keys") or []:
                    nk = self._normalize_pinned_key(str(sk_raw))
                    if nk and nk not in norm_sec and nk not in self._pinned_priority_keys:
                        norm_sec.append(nk)
                self._secondary_priority_keys = norm_sec
            elif "pinned_priority_keys" in ar and any(
                k in DEFAULT_SECONDARY_PRIORITY_KEYS for k in self._pinned_priority_keys
            ):
                sec_set = set(DEFAULT_SECONDARY_PRIORITY_KEYS)
                migrated_sec = [
                    k for k in DEFAULT_SECONDARY_PRIORITY_KEYS if k in self._pinned_priority_keys
                ]
                self._pinned_priority_keys = [
                    k for k in self._pinned_priority_keys if k not in sec_set
                ]
                self._secondary_priority_keys = migrated_sec
            else:
                self._secondary_priority_keys = [
                    k
                    for k in self._secondary_priority_keys
                    if k not in self._pinned_priority_keys
                ]
            if "pinned_exclusive" in ar:
                self._pinned_exclusive = bool(ar.get("pinned_exclusive", True))
            if "pinned_exclusive_mode" in ar:
                raw_mode = str(ar.get("pinned_exclusive_mode") or "auto").strip().lower()
                self._pinned_exclusive_mode = (
                    raw_mode if raw_mode in ("auto", "always", "never") else "auto"
                )
            if "pinned_daily_limit_sec" in ar:
                try:
                    self._pinned_daily_limit_sec = max(
                        60, int(ar.get("pinned_daily_limit_sec") or 8 * 3600)
                    )
                except (TypeError, ValueError):
                    self._pinned_daily_limit_sec = 8 * 3600

            queue_ids_from_cp: list[str] = []
            for qk in ar.get("queue_keys") or []:
                p = self._find_pane_by_progress_key(str(qk))
                if p is not None and p.account_id not in queue_ids_from_cp:
                    queue_ids_from_cp.append(p.account_id)

            any_peer_has_pct = any(
                any(
                    (c.progress_pct or 0) > 0 or c.is_100_complete()
                    for c in q.course_list.courses
                    if is_course_channel_url(c.url)
                )
                for q in self._panes.values()
            )

            def _is_zero_pct_behind(aid: str) -> bool:
                if not any_peer_has_pct:
                    return False
                p = self._panes.get(aid)
                if p is None:
                    return False
                chs = [c for c in p.course_list.courses if is_course_channel_url(c.url)]
                return bool(
                    chs
                    and not p.resume_lesson_url
                    and len(p.completed_lesson_paths) == 0
                    and all(
                        (c.progress_pct or 0) == 0 and not c.is_100_complete()
                        for c in chs
                    )
                )

            if any_peer_has_pct:
                for aid in participants:
                    if _is_zero_pct_behind(aid):
                        completed_ids.discard(aid)

            rebuilt_queue: list[str] = []
            # Priority 1: Interrupted in-progress students first so they finish remaining time.
            for aid in participants + queue_ids_from_cp:
                if aid in completed_ids or aid in rebuilt_queue:
                    continue
                p = self._panes.get(aid)
                if p is not None and p.resume_lesson_url:
                    rebuilt_queue.append(aid)

            # Priority 1.5: Catch-up priority for enrolled students still at 0% while peers already progressed.
            if any_peer_has_pct:
                for aid in participants:
                    if aid in completed_ids or aid in rebuilt_queue:
                        continue
                    if _is_zero_pct_behind(aid):
                        rebuilt_queue.append(aid)

            # Priority 2: Explicitly queued students.
            for aid in queue_ids_from_cp:
                if aid in completed_ids or aid in rebuilt_queue:
                    continue
                rebuilt_queue.append(aid)

            # Priority 3: Any remaining active participants not yet completed.
            if ar.get("active"):
                for aid in participants:
                    if aid in completed_ids or aid in rebuilt_queue:
                        continue
                    rebuilt_queue.append(aid)

            active_t1_restore = self._active_pinned_ids()
            active_t2_restore = self._active_secondary_priority_ids()
            priority_restore = list(active_t1_restore) + list(active_t2_restore)
            if priority_restore:
                for pid in reversed(priority_restore):
                    if pid not in self._rotation_participants:
                        self._rotation_participants.insert(0, pid)
                rebuilt_queue = list(priority_restore) + [
                    aid for aid in rebuilt_queue if aid not in priority_restore
                ]

            self._rotation_queue = rebuilt_queue
            self._rotation_active = bool(ar.get("active") or rebuilt_queue)
            self._rotation_total = len(participants)
            if self._rotation_active:
                self._rotation_round_progressed = True
                self._rotation_finished_all = False

        if resume_after_login and self._rotation_active:
            self._pending_resume_after_login = bool(self._batch_login_queue)

        self._save_rotation_state()
        in_prog_cnt = sum(
            1
            for aid in self._rotation_queue
            if aid in self._panes and bool(self._panes[aid].resume_lesson_url)
        )
        return {
            "ok": True,
            "restored_students": restored_students,
            "in_progress_count": in_prog_cnt,
            "skipped_completed_count": len(self._rotation_completed_ids),
            "queued_count": len(self._rotation_queue),
            "pending_resume_after_login": bool(self._pending_resume_after_login),
        }

    def reset_learning_progress(self) -> dict[str, Any]:
        for pane in self._panes.values():
            pane.completed_lesson_paths.clear()
            pane.completed_course_paths.clear()
            pane.resume_lesson_url = ""
        self._completed_course_paths.clear()
        self._rotation_visited_course_paths.clear()
        self._rotation_completed_ids.clear()
        self._rotation_prev_round_ids.clear()
        self._course_recheck_counts.clear()
        self._pending_resume_after_login = False
        try:
            if self.rotation_state_file.exists():
                self.rotation_state_file.unlink()
        except OSError:
            pass
        self.mark_remote_sync_dirty()
        return {"ok": True}

    async def quick_update_progress(
        self,
        completed_account_ids: Optional[list[str]] = None,
        uncompleted_account_ids: Optional[list[str]] = None,
        completed_course_urls: Optional[list[str]] = None,
        uncompleted_course_urls: Optional[list[str]] = None,
        run_rotation_now: bool = True,
    ) -> dict[str, Any]:
        self._prune_rotation_ids()

        def _norm_path(raw_u: object) -> str:
            s = str(raw_u or "").strip()
            cp = canonical_course_path(s)
            if not cp and s.startswith("/"):
                cp = (s.split("?", 1)[0].split("#", 1)[0].rstrip("/") or "/").lower()
            return cp

        for aid_raw in completed_account_ids or []:
            aid = str(aid_raw or "").strip()
            pane = self._panes.get(aid)
            if pane is None:
                continue
            if pane.initialized:
                await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
            self._rotation_completed_ids.add(aid)
            self._rotation_queue = [q for q in self._rotation_queue if q != aid]
            pane.resume_lesson_url = ""
            if aid not in self._rotation_participants:
                self._rotation_participants.append(aid)
            u = pane.last_url or pane.current_url
            if is_lesson_slide_url(u):
                lp = canonical_course_path(u)
                if lp:
                    pane.completed_lesson_paths.add(lp)

        for aid_raw in uncompleted_account_ids or []:
            aid = str(aid_raw or "").strip()
            pane = self._panes.get(aid)
            if pane is None:
                continue
            self._rotation_completed_ids.discard(aid)
            if (
                self._rotation_active
                and not pane.initialized
                and aid not in self._rotation_queue
                and self._is_course_eligible_pane(pane)
            ):
                self._rotation_queue.append(aid)

        for u in completed_course_urls or []:
            cp = _norm_path(u)
            if not cp:
                continue
            self._completed_course_paths.add(cp)
            if cp not in self._rotation_visited_course_paths:
                self._rotation_visited_course_paths.append(cp)
            for p in self._panes.values():
                p.completed_course_paths.add(cp)

        for u in uncompleted_course_urls or []:
            cp = _norm_path(u)
            if not cp:
                continue
            self._completed_course_paths.discard(cp)
            self._rotation_visited_course_paths = [
                x for x in self._rotation_visited_course_paths if x != cp
            ]
            for p in self._panes.values():
                p.completed_course_paths.discard(cp)

        self._rotation_total = max(
            int(self._rotation_total or 0), len(self._rotation_participants)
        )
        self._save_rotation_state()

        step_res: dict[str, Any] = {}
        if (
            run_rotation_now
            and self.auto_rotate_enabled
            and (self._rotation_active or self._rotation_queue)
        ):
            step_res = await self.run_auto_rotation_step()

        return {
            "ok": True,
            "auto_rotate": self.get_rotation_state(),
            "learning_checkpoint": self.export_learning_checkpoint(),
            "step": step_res,
        }

    def _prune_rotation_ids(self) -> None:
        valid_ids = set(self._panes.keys())
        self._rotation_participants = [
            aid for aid in self._rotation_participants if aid in valid_ids
        ]
        self._rotation_queue = [aid for aid in self._rotation_queue if aid in valid_ids]
        self._rotation_completed_ids = {
            aid for aid in self._rotation_completed_ids if aid in valid_ids
        }
        self._rotation_prev_round_ids = {
            aid for aid in self._rotation_prev_round_ids if aid in valid_ids
        }

    def record_activity(
        self,
        kind: str,
        message: str,
        account_id: str = "",
        account_name: str = "",
    ) -> None:
        self._activity_log.append(
            {
                "ts": int(time.time()),
                "kind": str(kind or "info"),
                "message": str(message or ""),
                "account_id": str(account_id or ""),
                "account_name": str(account_name or ""),
            }
        )

    def get_activity_log(
        self, limit: int = 50, kind: str = ""
    ) -> list[dict[str, Any]]:
        lim = max(1, min(100, int(limit or 50)))
        flt = str(kind or "").strip().lower()
        items = list(reversed(self._activity_log))
        if flt:
            items = [it for it in items if str(it.get("kind") or "").lower() == flt]
        return items[:lim]

    def _compute_student_pct_stats(self, pane: Optional[CloudBrowserPane]) -> tuple[int, int, float, float]:
        """Return (done_courses, total_courses, avg_pct, max_in_progress_pct)."""
        if pane is None:
            return (0, 0, 0.0, 0.0)
        total_c = 0
        done_c = 0
        pct_sum = 0.0
        max_ip = 0.0
        for c in pane.course_list.courses:
            if not is_course_channel_url(c.url):
                continue
            total_c += 1
            is_done = bool(
                c.is_100_complete()
                or canonical_course_path(c.url) in pane.completed_course_paths
            )
            if is_done:
                done_c += 1
                pct_sum += 100.0
            else:
                pv = float(max(0, min(100, int(c.progress_pct)))) if c.progress_pct is not None else 0.0
                pct_sum += pv
                if 0.0 < pv < 100.0 and pv > max_ip:
                    max_ip = pv
        avg_pct = (pct_sum / total_c) if total_c > 0 else 0.0
        return (done_c, total_c, avg_pct, max_ip)

    def get_analytics(self) -> dict[str, Any]:
        self._sync_panes_from_store()
        ram_used, ram_limit = detect_memory_limits()
        if ram_used > self._ram_peak_mb:
            self._ram_peak_mb = int(ram_used)
        if self._browser_recycle_pending:
            ram_level = "draining"
        elif ram_limit > 0 and self.is_ram_pressured(ram_used, ram_limit, hard=True):
            ram_level = "critical"
        elif ram_limit > 0 and ram_used >= int(ram_limit * 0.70):
            ram_level = "elevated"
        else:
            ram_level = "normal"

        ordered = self._ordered_accounts()
        total_students = len(ordered)
        students_all_done = 0
        students_in_progress = 0
        total_courses_done = 0
        total_courses_all = 0
        pct_samples: list[float] = []
        active_rem_samples: list[float] = []
        now_mono = time.monotonic()
        today_str = self._local_date_str()
        daily_study_total_sec = 0

        for acc in ordered:
            pane = self._panes.get(acc.id)
            if pane is not None:
                self._reset_pane_daily_if_new_day(pane, today_str)
                if pane.daily_study_date == today_str:
                    daily_study_total_sec += max(0, int(pane.daily_study_sec or 0))
            done_c, total_c, avg_pct, _ = self._compute_student_pct_stats(pane)
            total_courses_done += done_c
            total_courses_all += total_c
            if total_c > 0:
                pct_samples.append(avg_pct)
                if done_c >= total_c:
                    students_all_done += 1
                elif avg_pct > 0 or (pane is not None and pane.initialized):
                    students_in_progress += 1
            elif pane is not None and pane.initialized:
                students_in_progress += 1
            if pane is not None and pane.initialized and pane.lesson_timer.has_lesson and not pane.lesson_timer.paused:
                rem = pane.lesson_timer.remaining_seconds(now_mono=now_mono)
                if rem is not None and rem > 0:
                    active_rem_samples.append(float(rem))

        overall_avg_pct = round(sum(pct_samples) / len(pct_samples), 1) if pct_samples else 0.0

        now_wall = time.time()
        window_cutoff = now_wall - 3600.0
        recent_done = sum(1 for ts in self._lesson_done_timestamps if ts >= window_cutoff)
        uptime_sec = max(0.0, now_mono - float(self._started_mono))
        if uptime_sec >= 3600.0:
            lessons_per_hour = round(float(recent_done), 1)
        elif uptime_sec >= 60.0 and recent_done > 0:
            lessons_per_hour = round(float(recent_done) * (3600.0 / uptime_sec), 1)
        else:
            lessons_per_hour = float(recent_done)

        slots = max(1, int(self.max_open_tabs or 1))
        avg_slot_sec = (sum(active_rem_samples) / len(active_rem_samples)) if active_rem_samples else 900.0
        open_active = self.open_tab_count()
        queued = len(self._rotation_queue)
        if open_active + queued > 0:
            total_slot_sec = sum(active_rem_samples) + (
                max(0, open_active - len(active_rem_samples)) * avg_slot_sec
            ) + (queued * avg_slot_sec)
            eta_round_minutes = max(1, int(round((total_slot_sec / slots) / 60.0)))
        else:
            eta_round_minutes = 0

        return {
            "total_students": total_students,
            "students_all_done": students_all_done,
            "students_in_progress": students_in_progress,
            "overall_avg_pct": overall_avg_pct,
            "total_courses_done": total_courses_done,
            "total_courses_all": total_courses_all,
            "lessons_completed_session": int(self._lessons_completed_session),
            "courses_completed_session": int(self._courses_completed_session),
            "lessons_per_hour": lessons_per_hour,
            "eta_round_minutes": eta_round_minutes,
            "daily_study_total_sec": int(daily_study_total_sec),
            "daily_study_date": today_str,
            "watchdog_heals_count": int(self._watchdog_heals_count),
            "auto_relogins_count": int(self._auto_relogins_count),
            "ram_recycles_count": int(self._ram_recycles_count),
            "ram_used_mb": int(ram_used),
            "ram_limit_mb": int(ram_limit),
            "ram_peak_mb": int(self._ram_peak_mb),
            "ram_pressure_level": ram_level,
            "alerts_enabled": bool(self.alerts.enabled),
            "alerts_channels": list(self.alerts.channels),
        }

    def _score_account_for_strategy(self, acc_id: str, strategy: str) -> tuple:
        pane = self._panes.get(acc_id)
        if pane is None:
            return (3, 0.0, 0.0)
        is_err = 1 if pane.login_status == "error" else 0
        done_c, total_c, avg_pct, max_ip = self._compute_student_pct_stats(pane)
        all_done = 1 if (total_c > 0 and done_c >= total_c) else 0
        if strategy == "finish_first":
            # Highest progress (<100%) first to reach 100% fastest
            return (all_done, is_err, -avg_pct, -max_ip)
        if strategy == "smart":
            # Students with an in-progress course closest to 100% first, then lowest overall %
            has_ip = 0 if max_ip > 0 else 1
            return (all_done, is_err, has_ip, -max_ip, avg_pct)
        return (0, 0, 0.0, 0.0)

    def _sort_rotation_queue_unlocked(self) -> None:
        strat = str(self.rotation_strategy or "order")
        if strat == "order" or len(self._rotation_queue) <= 1:
            return
        self._rotation_queue = sorted(
            self._rotation_queue,
            key=lambda aid: self._score_account_for_strategy(aid, strat),
        )

    async def prioritize_account(
        self, account_id: str, start_now: bool = False
    ) -> dict[str, Any]:
        self._sync_panes_from_store()
        pane = self._panes.get(account_id)
        if pane is None:
            return {"ok": False, "error": "account_not_found"}
        async with self._rotation_lock:
            self._rotation_completed_ids.discard(account_id)
            self._rotation_prev_round_ids.discard(account_id)
            if account_id not in self._rotation_participants:
                self._rotation_participants.append(account_id)
            if not pane.initialized:
                self._rotation_queue = [
                    account_id,
                    *[aid for aid in self._rotation_queue if aid != account_id],
                ]
                self._rotation_active = True
                self.auto_rotate_enabled = True
                self._user_paused_rotation = False
            self._save_rotation_state()
        self.record_activity(
            "priority",
            f"Ưu tiên {pane.account_name} lên đầu hàng đợi",
            account_id=account_id,
            account_name=pane.account_name,
        )
        if start_now and self.open_tab_count() < self.max_open_tabs:
            await self.run_auto_rotation_step()
        try:
            q_pos = self._rotation_queue.index(account_id) + 1
        except ValueError:
            q_pos = 0
        return {
            "ok": True,
            "account_id": account_id,
            "queue_pos": q_pos,
            "auto_rotate": self.get_rotation_state(),
        }

    async def request_manual_ram_drain(self) -> dict[str, Any]:
        if self.open_tab_count() == 0:
            await self.close_idle_browser(stop_playwright=True)
            self._browser_recycle_pending = False
            self._browser_recycle_reason = ""
            self._ram_recycles_count += 1
            self.record_activity(
                "ram_drain",
                "Đã xả sạch RAM Chromium ngay (0 tab đang mở)",
            )
            return {
                "ok": True,
                "recycled_now": True,
                "drain_pending": False,
                "message": "Đã xả sạch RAM Chromium ngay.",
            }
        self._browser_recycle_pending = True
        self._browser_recycle_reason = "manual_drain"
        self.record_activity(
            "ram_drain",
            "Đã bật chế độ xả RAM an toàn — chờ tab học xong bài sẽ xả sạch Chromium",
        )
        return {
            "ok": True,
            "recycled_now": False,
            "drain_pending": True,
            "message": "Đã bật xả RAM an toàn. Chromium sẽ tự xả sạch khi các tab đang học xong bài.",
        }

    @staticmethod
    def _format_study_duration_vi(sec: int) -> str:
        s = max(0, int(sec or 0))
        if s == 0:
            return "0p"
        if s < 60:
            return "<1p"
        h = s // 3600
        m = (s % 3600) // 60
        return f"{h}h {m:02d}p" if h > 0 else f"{m}p"

    def export_progress_csv(self) -> str:
        matrix = self.get_progress_matrix()
        today_str = self._local_date_str()
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "STT",
                "Họ tên",
                "CCCD / Ghi chú",
                "Số môn 100%",
                "Tổng số môn",
                "% Trung bình",
                "Học hôm nay",
                "Môn đang học",
                "Trạng thái",
                "Chi tiết các môn",
            ]
        )
        for st in matrix.get("students") or []:
            acc_id = str(st.get("id") or "")
            acc = self.store.get_account(acc_id)
            pane = self._panes.get(acc_id)
            if pane is not None:
                self._reset_pane_daily_if_new_day(pane, today_str)
            d_sec = (
                max(0, int(pane.daily_study_sec or 0))
                if (pane is not None and pane.daily_study_date == today_str)
                else 0
            )
            ident = (acc.effective_cccd or acc.note) if acc is not None else ""
            courses = st.get("courses") or []
            total_c = len(courses)
            done_c = int(st.get("completed_courses") or 0)
            avg_pct = (
                round(
                    sum(float(c.get("progress_pct") or 0) for c in courses) / total_c,
                    1,
                )
                if total_c > 0
                else 0.0
            )
            if total_c > 0 and done_c >= total_c:
                status_str = "Hoàn thành 100%"
            elif pane is not None and pane.initialized:
                status_str = "Đang học"
            elif st.get("has_session"):
                status_str = "Đang ngủ giữ cookie"
            else:
                status_str = "Chưa đăng nhập"
            details = " | ".join(
                f"{c.get('title', 'Môn')}: {'100%' if c.get('completed') else str(c.get('progress_pct') if c.get('progress_pct') is not None else 0) + '%'}"
                for c in courses
            )
            writer.writerow(
                [
                    st.get("index", ""),
                    st.get("name", ""),
                    ident,
                    done_c,
                    total_c,
                    f"{avg_pct}%",
                    self._format_study_duration_vi(d_sec),
                    st.get("current_course_title", ""),
                    status_str,
                    details,
                ]
            )
        return "\ufeff" + buf.getvalue()

    def _local_date_str(self) -> str:
        return datetime.now(_VN_TZ).strftime("%Y-%m-%d")

    def _normalize_pinned_key(self, raw: str) -> str:
        s = str(raw or "").strip()
        if not s:
            return ""
        if s.startswith(("c:", "id:")):
            return s
        digits = "".join(ch for ch in s if ch.isdigit())
        if len(digits) == 12:
            return f"c:{digits}"
        s_low = s.lower()
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if pane is None:
                continue
            acc_cccd = "".join(ch for ch in str(acc.effective_cccd or "") if ch.isdigit())
            if acc.id == s or (acc_cccd and acc_cccd == s) or (s_low in str(acc.name or "").lower()):
                return self._pane_progress_key(pane)
        return s

    def _is_pane_pinned(self, pane: CloudBrowserPane) -> bool:
        if not self._pinned_priority_keys:
            return False
        key = self._pane_progress_key(pane)
        if key in self._pinned_priority_keys:
            return True
        cccd = "".join(ch for ch in str(pane.account_cccd or "") if ch.isdigit())
        if len(cccd) == 12 and f"c:{cccd}" in self._pinned_priority_keys:
            return True
        return pane.account_id in self._pinned_priority_keys

    def _is_pane_secondary_priority(self, pane: CloudBrowserPane) -> bool:
        if self._is_pane_pinned(pane) or not self._secondary_priority_keys:
            return False
        key = self._pane_progress_key(pane)
        if key in self._secondary_priority_keys:
            return True
        cccd = "".join(ch for ch in str(pane.account_cccd or "") if ch.isdigit())
        if len(cccd) == 12 and f"c:{cccd}" in self._secondary_priority_keys:
            return True
        return pane.account_id in self._secondary_priority_keys

    def _pane_priority_rank(self, pane: CloudBrowserPane) -> int:
        if self._is_pane_pinned(pane):
            return 2
        if self._is_pane_secondary_priority(pane):
            return 1
        return 0

    def _is_pane_priority(self, pane: CloudBrowserPane) -> bool:
        return self._pane_priority_rank(pane) > 0

    def _reset_pane_daily_if_new_day(
        self, pane: CloudBrowserPane, today_str: str
    ) -> bool:
        if pane.daily_study_date and pane.daily_study_date < today_str:
            pane.daily_study_sec = 0
            pane.daily_study_date = today_str
            pane._daily_study_last_tick_mono = 0.0
        if pane.daily_limit_date and pane.daily_limit_date < today_str:
            pane.daily_limit_date = ""
            return True
        return False

    def _is_pane_daily_limited_today(
        self, pane: CloudBrowserPane, today_str: str
    ) -> bool:
        self._reset_pane_daily_if_new_day(pane, today_str)
        if pane.daily_limit_date == today_str:
            return True
        return bool(
            self._pinned_daily_limit_sec > 0
            and pane.daily_study_date == today_str
            and pane.daily_study_sec >= self._pinned_daily_limit_sec
        )

    def _tick_daily_study_counters(self, now_mono: float) -> bool:
        today_str = self._local_date_str()
        daily_changed = False
        for p_d in self._panes.values():
            cleared = self._reset_pane_daily_if_new_day(p_d, today_str)
            if cleared and self._is_pane_priority(p_d):
                daily_changed = True
                self._rotation_completed_ids.discard(p_d.account_id)
                logger.info(
                    "New day (%s): cleared daily 8h limit for pinned student %s",
                    today_str,
                    p_d.account_name,
                )
            if (
                p_d.initialized
                and p_d.lesson_timer.has_lesson
                and not p_d.lesson_timer.paused
                and not p_d.lesson_timer.is_finished(now_mono=now_mono)
            ):
                if not p_d.daily_study_date or p_d.daily_study_date < today_str:
                    p_d.daily_study_date = today_str
                    p_d.daily_study_sec = 0
                    p_d._daily_study_last_tick_mono = 0.0
                if p_d._daily_study_last_tick_mono > 0:
                    dt = max(0.0, min(60.0, now_mono - p_d._daily_study_last_tick_mono))
                    p_d.daily_study_sec += int(round(dt))
                p_d._daily_study_last_tick_mono = now_mono
                if (
                    self._pinned_daily_limit_sec > 0
                    and p_d.daily_study_sec >= self._pinned_daily_limit_sec
                    and p_d.daily_limit_date != today_str
                ):
                    p_d.daily_limit_date = today_str
                    daily_changed = True
                    logger.info(
                        "Daily 8h study target reached for %s (%ds) — will hand off after current lesson",
                        p_d.account_name,
                        p_d.daily_study_sec,
                    )
            else:
                p_d._daily_study_last_tick_mono = 0.0
        return daily_changed

    def _is_pane_all_courses_complete(self, pane: CloudBrowserPane) -> bool:
        chs = [c for c in pane.course_list.courses if is_course_channel_url(c.url)]
        return bool(
            chs
            and all(
                c.is_100_complete()
                or canonical_course_path(c.url) in pane.completed_course_paths
                for c in chs
            )
        )

    def _active_pinned_ids(self, today_str: Optional[str] = None) -> list[str]:
        if not self._pinned_priority_keys:
            return []
        today = today_str or self._local_date_str()
        out: list[str] = []
        for pk in self._pinned_priority_keys:
            pane = self._find_pane_by_progress_key(pk)
            if pane is None and pk in self._panes:
                pane = self._panes[pk]
            if pane is None or pane.account_id in out:
                continue
            if not (
                self._is_course_eligible_pane(pane)
                or self._can_auto_relogin_pane(pane)
            ):
                continue
            if self._is_pane_daily_limited_today(pane, today):
                continue
            if self._is_pane_all_courses_complete(pane):
                continue
            out.append(pane.account_id)
        return out

    def _active_secondary_priority_ids(self, today_str: Optional[str] = None) -> list[str]:
        if not self._secondary_priority_keys:
            return []
        today = today_str or self._local_date_str()
        t1_set = set(self._active_pinned_ids(today))
        out: list[str] = []
        for sk in self._secondary_priority_keys:
            pane = self._find_pane_by_progress_key(sk)
            if pane is None and sk in self._panes:
                pane = self._panes[sk]
            if pane is None or pane.account_id in out or pane.account_id in t1_set:
                continue
            if not (
                self._is_course_eligible_pane(pane)
                or self._can_auto_relogin_pane(pane)
            ):
                continue
            if self._is_pane_daily_limited_today(pane, today):
                continue
            if self._is_pane_all_courses_complete(pane):
                continue
            out.append(pane.account_id)
        return out

    def _active_priority_ids(self, today_str: Optional[str] = None) -> list[str]:
        return self._active_pinned_ids(today_str) + self._active_secondary_priority_ids(today_str)

    def _rebalance_priority_queue_unlocked(
        self, today_str: str
    ) -> tuple[list[str], list[str]]:
        active_t1 = self._active_pinned_ids(today_str)
        active_t2 = self._active_secondary_priority_ids(today_str)
        if not active_t1 and not active_t2:
            return ([], [])
        for pid in reversed(active_t1 + active_t2):
            if pid not in self._rotation_participants:
                self._rotation_participants.insert(0, pid)
        t1_set = set(active_t1)
        t2_set = set(active_t2)
        t1_unopened = [
            aid
            for aid in self._rotation_queue
            if aid in t1_set and aid in self._panes and not self._panes[aid].initialized
        ]
        for pid in active_t1:
            if pid not in t1_unopened and pid in self._panes and not self._panes[pid].initialized:
                t1_unopened.append(pid)
        t2_unopened = [
            aid
            for aid in self._rotation_queue
            if aid in t2_set and aid in self._panes and not self._panes[aid].initialized
        ]
        for pid in active_t2:
            if pid not in t2_unopened and pid in self._panes and not self._panes[pid].initialized:
                t2_unopened.append(pid)
        rest_q = [
            aid
            for aid in self._rotation_queue
            if aid not in t1_set and aid not in t2_set
        ]
        self._rotation_queue = t1_unopened + t2_unopened + rest_q
        self._rotation_active = True
        self._rotation_finished_all = False
        return (active_t1, active_t2)

    def _is_pinned_exclusive_active(self, today_str: Optional[str] = None) -> bool:
        active_priority = self._active_priority_ids(today_str)
        if not active_priority or not self._pinned_exclusive:
            return False
        mode = str(self._pinned_exclusive_mode or "auto").strip().lower()
        if mode == "always":
            return True
        if mode == "never":
            return False
        # Default "auto": exclusive only on low-mem/Cloud or when max_open_tabs <= priority count;
        # PC Server with extra slots (e.g. 7-8 tabs) runs hybrid fixed-slot mode!
        return bool(self.low_mem or self.max_open_tabs <= len(active_priority))

    def _pinned_mode_label(self, today_str: Optional[str] = None) -> str:
        active_priority = self._active_priority_ids(today_str)
        if self._is_pinned_exclusive_active(today_str):
            return "exclusive"
        if active_priority:
            return "fixed_slots"
        return "off"

    def set_pinned_priority(
        self,
        keys: list[str],
        exclusive: bool = True,
        daily_limit_hours: float = 8.0,
        exclusive_mode: str = "auto",
        secondary_keys: Optional[list[str]] = None,
    ) -> dict[str, Any]:
        norm_keys: list[str] = []
        for raw in keys or []:
            nk = self._normalize_pinned_key(str(raw))
            if nk and nk not in norm_keys:
                norm_keys.append(nk)
        self._pinned_priority_keys = norm_keys
        if secondary_keys is not None:
            norm_sec: list[str] = []
            for raw in secondary_keys or []:
                nk = self._normalize_pinned_key(str(raw))
                if nk and nk not in norm_sec and nk not in self._pinned_priority_keys:
                    norm_sec.append(nk)
            self._secondary_priority_keys = norm_sec
        else:
            self._secondary_priority_keys = [
                k
                for k in self._secondary_priority_keys
                if k not in self._pinned_priority_keys
            ]
        self._pinned_exclusive = bool(exclusive)
        raw_mode = str(exclusive_mode or "auto").strip().lower()
        self._pinned_exclusive_mode = (
            raw_mode if raw_mode in ("auto", "always", "never") else "auto"
        )
        try:
            lim_h = float(daily_limit_hours)
        except (TypeError, ValueError):
            lim_h = 8.0
        self._pinned_daily_limit_sec = max(60, int(round(lim_h * 3600)))

        today_str = self._local_date_str()
        active_pinned = self._active_pinned_ids(today_str)
        active_secondary = self._active_secondary_priority_ids(today_str)
        active_priority = active_pinned + active_secondary
        if active_priority:
            for pid in reversed(active_priority):
                if pid in self._rotation_participants:
                    self._rotation_participants.remove(pid)
                self._rotation_participants.insert(0, pid)
                self._rotation_completed_ids.discard(pid)
            self._rebalance_priority_queue_unlocked(today_str)
            self._rotation_total = max(
                int(self._rotation_total or 0), len(self._rotation_participants)
            )

        self._save_rotation_state()
        self.mark_remote_sync_dirty()
        return {
            "ok": True,
            "pinned_priority_keys": list(self._pinned_priority_keys),
            "secondary_priority_keys": list(self._secondary_priority_keys),
            "pinned_exclusive": bool(self._pinned_exclusive),
            "pinned_exclusive_mode": str(self._pinned_exclusive_mode),
            "pinned_mode": self._pinned_mode_label(today_str),
            "pinned_daily_limit_sec": int(self._pinned_daily_limit_sec),
            "pinned_exclusive_active": bool(self._is_pinned_exclusive_active(today_str)),
            "active_pinned_ids": active_pinned,
            "active_secondary_priority_ids": active_secondary,
        }

    def get_rotation_state(self) -> dict[str, Any]:
        self._prune_rotation_ids()
        today_str = self._local_date_str()
        active_pinned = self._active_pinned_ids(today_str)
        active_secondary = self._active_secondary_priority_ids(today_str)
        return {
            "enabled": bool(self.auto_rotate_enabled),
            "auto_next_lesson": bool(self.auto_rotate_next_lesson),
            "auto_next_course": bool(self.auto_rotate_next_course),
            "strategy": str(self.rotation_strategy or "order"),
            "active": bool(self._rotation_active),
            "round": int(self._rotation_round),
            "course_index": int(self._rotation_course_index),
            "current_course_url": str(self._rotation_current_course_url),
            "current_course_title": str(self._rotation_current_course_title),
            "visited_courses_count": len(self._rotation_visited_course_paths),
            "finished_all": bool(self._rotation_finished_all),
            "action": str(self._rotation_action),
            "target_url": str(self._rotation_target_url),
            "target_title": str(self._rotation_target_title),
            "queue_ids": list(self._rotation_queue),
            "queued_count": len(self._rotation_queue),
            "completed_ids": sorted(self._rotation_completed_ids),
            "completed_count": len(self._rotation_completed_ids),
            "participant_count": len(self._rotation_participants),
            "running_count": self.open_tab_count(),
            "total_count": int(self._rotation_total),
            "max_open_tabs": int(self.max_open_tabs),
            "network_paused": bool(time.monotonic() < self._network_backoff_until_mono),
            "network_outage_streak": int(self._network_outage_streak),
            "pinned_priority_keys": list(self._pinned_priority_keys),
            "secondary_priority_keys": list(self._secondary_priority_keys),
            "pinned_exclusive": bool(self._pinned_exclusive),
            "pinned_exclusive_mode": str(self._pinned_exclusive_mode),
            "pinned_mode": self._pinned_mode_label(today_str),
            "pinned_daily_limit_sec": int(self._pinned_daily_limit_sec),
            "pinned_exclusive_active": bool(self._is_pinned_exclusive_active(today_str)),
            "active_pinned_ids": active_pinned,
            "active_secondary_priority_ids": active_secondary,
        }

    def set_auto_rotate(
        self,
        enabled: Optional[bool] = None,
        auto_next_lesson: Optional[bool] = None,
        auto_next_course: Optional[bool] = None,
        strategy: Optional[str] = None,
    ) -> dict[str, Any]:
        if enabled is not None:
            self.auto_rotate_enabled = bool(enabled)
        if auto_next_lesson is not None:
            self.auto_rotate_next_lesson = bool(auto_next_lesson)
        if auto_next_course is not None:
            self.auto_rotate_next_course = bool(auto_next_course)
        if strategy is not None:
            norm_s = str(strategy).strip().lower()
            if norm_s in ("order", "smart", "finish_first"):
                self.rotation_strategy = norm_s
                self._sort_rotation_queue_unlocked()
                self._save_rotation_state()
                self.record_activity("strategy", f"Đổi chiến lược xoay vòng: {norm_s}")
        if not self.auto_rotate_enabled:
            self._user_paused_rotation = True
            self._rotation_active = False
            self._rotation_queue.clear()
            self._rotation_participants.clear()
            self._rotation_prev_round_ids.clear()
            self._rotation_visited_course_paths.clear()
            self._rotation_course_index = 0
            self._rotation_current_course_url = ""
            self._rotation_current_course_title = ""
            self._rotation_finished_all = False
        return self.get_rotation_state()

    def stop_auto_rotation(self) -> dict[str, Any]:
        self._user_paused_rotation = True
        self._rotation_active = False
        self._rotation_queue.clear()
        self._rotation_participants.clear()
        self._rotation_prev_round_ids.clear()
        self._rotation_retry_counts.clear()
        self._course_recheck_counts.clear()
        self._clear_network_outage_unlocked()
        self._rotation_visited_course_paths.clear()
        self._rotation_course_index = 0
        self._rotation_current_course_url = ""
        self._rotation_current_course_title = ""
        self._rotation_finished_all = False
        return self.get_rotation_state()

    async def start_auto_rotation_now(self) -> dict[str, Any]:
        self._user_paused_rotation = False
        self.auto_rotate_enabled = True
        self._rotation_retry_counts.clear()
        self._clear_network_outage_unlocked()
        self._prune_rotation_ids()
        open_panes: list[CloudBrowserPane] = []
        saved_panes: list[CloudBrowserPane] = []
        seen_ids: set[str] = set()
        for acc in self.store.accounts:
            p = self._panes.get(acc.id)
            if p is None:
                continue
            seen_ids.add(acc.id)
            if p.initialized:
                open_panes.append(p)
            elif self._is_course_eligible_pane(p):
                saved_panes.append(p)
        for aid, p in self._panes.items():
            if aid in seen_ids or p is None:
                continue
            if p.initialized:
                open_panes.append(p)
            elif self._is_course_eligible_pane(p):
                saved_panes.append(p)

        if not open_panes and not saved_panes:
            self._rotation_active = False
            self._rotation_queue.clear()
            self._rotation_participants.clear()
            return self.get_rotation_state()

        if not self._rotation_target_url:
            self._rotation_action = "resume"
        all_p = open_panes + saved_panes
        self._rotation_active = True
        self._rotation_participants = [p.account_id for p in all_p]
        self._rotation_queue = [p.account_id for p in saved_panes]
        self._sort_rotation_queue_unlocked()
        self._rotation_completed_ids = set()
        self._rotation_prev_round_ids.clear()
        self._rotation_total = len(all_p)
        self._rotation_round = 1
        self._rotation_round_progressed = True
        self._rotation_finished_all = False
        cur_c_url = ""
        cur_c_title = ""
        for p in all_p:
            if p.course_list.current_course_url and is_course_channel_url(
                p.course_list.current_course_url
            ):
                cur_c_url = p.course_list.current_course_url
                cur_c_title = p.course_list.current_course_title
                break
        if cur_c_url:
            self._rotation_current_course_url = cur_c_url
            self._rotation_current_course_title = cur_c_title
            cp = canonical_course_path(cur_c_url)
            self._rotation_visited_course_paths = [cp] if cp else []
            self._rotation_course_index = 1
        self._save_rotation_state()
        await self.run_auto_rotation_step()
        return self.get_rotation_state()

    def _pick_next_course_for_rotation(
        self, participant_ids: list[str]
    ) -> Optional[dict[str, Any]]:
        ordered_panes: list[CloudBrowserPane] = []
        seen_p: set[str] = set()
        for aid in participant_ids:
            p = self._panes.get(aid)
            if p is not None and aid not in seen_p:
                ordered_panes.append(p)
                seen_p.add(aid)
        for aid, p in self._panes.items():
            if p is not None and aid not in seen_p:
                ordered_panes.append(p)
                seen_p.add(aid)

        catalog: list[dict[str, Any]] = []
        by_path: dict[str, dict[str, Any]] = {}
        for p in ordered_panes:
            for c in p.course_list.courses:
                if not is_course_channel_url(c.url):
                    continue
                cp = canonical_course_path(c.url)
                if not cp:
                    continue
                ex = by_path.get(cp)
                if ex is None:
                    entry = {
                        "path": cp,
                        "url": c.url,
                        "title": c.title,
                        "progress_pct": c.progress_pct,
                        "completed": bool(c.completed),
                        "lessons": [ls.to_dict() for ls in c.lessons],
                        "first_lesson_url": c.first_lesson_url,
                    }
                    by_path[cp] = entry
                    catalog.append(entry)
                else:
                    if not ex["lessons"] and c.lessons:
                        ex["lessons"] = [ls.to_dict() for ls in c.lessons]
                        ex["first_lesson_url"] = c.first_lesson_url
                    if c.completed:
                        ex["completed"] = True

        if not catalog:
            return None

        visited = set(self._rotation_visited_course_paths) | set(self._completed_course_paths)
        participant_panes = [
            self._panes[aid] for aid in participant_ids if aid in self._panes
        ]
        cur_p = canonical_course_path(self._rotation_current_course_url)
        start_idx = 0
        if cur_p:
            for idx, item in enumerate(catalog):
                if item["path"] == cur_p:
                    start_idx = idx + 1
                    break

        reordered = catalog[start_idx:] + catalog[:start_idx]
        candidates: list[dict[str, Any]] = []
        for item in reordered:
            if item["path"] in visited or item["completed"]:
                continue
            if participant_panes and all(
                item["path"] in p.completed_course_paths for p in participant_panes
            ):
                continue
            candidates.append(item)
        if not candidates:
            return None
        # Prefer partially completed (in-progress) courses before 0% courses.
        in_prog_c = [
            it
            for it in candidates
            if it.get("progress_pct") is not None and 0 < int(it["progress_pct"]) < 100
        ]
        chosen = in_prog_c[0] if in_prog_c else candidates[0]
        return {
            "url": chosen["url"],
            "title": chosen["title"],
            "lessons": chosen["lessons"],
            "first_lesson_url": chosen["first_lesson_url"],
        }

    def _record_network_outage_unlocked(
        self, now: float, pane: CloudBrowserPane, detail: str = ""
    ) -> float:
        self._network_outage_streak += 1
        backoff = min(
            120.0,
            max(1.0, float(self.network_retry_backoff_sec))
            * (2 ** min(self._network_outage_streak - 1, 2)),
        )
        self._network_backoff_until_mono = max(
            self._network_backoff_until_mono, now + backoff
        )
        if self._network_outage_streak == 1:
            self.record_activity(
                "network_pause",
                f"Mất mạng tạm thời — giữ hàng đợi & chờ thử lại ({pane.account_name})",
                account_id=pane.account_id,
                account_name=pane.account_name,
            )
        return backoff

    def _clear_network_outage_unlocked(self) -> None:
        self._network_outage_streak = 0
        self._network_backoff_until_mono = 0.0

    def _pane_has_known_incomplete_course(
        self, pane: CloudBrowserPane, course_path: str
    ) -> bool:
        if not course_path:
            return False
        for c in pane.course_list.courses:
            if canonical_course_path(c.url) != course_path:
                continue
            if c.is_100_complete():
                return False
            if c.progress_pct is not None and int(c.progress_pct) < 100:
                return True
            return False
        return False

    def _mark_course_completed_if_eligible_unlocked(self, cur_cp: str) -> bool:
        if not cur_cp:
            return False
        any_known_incomplete = False
        for aid in self._rotation_participants:
            p = self._panes.get(aid)
            if p is None:
                continue
            if self._pane_has_known_incomplete_course(p, cur_cp):
                any_known_incomplete = True
            else:
                p.completed_course_paths.add(cur_cp)
        if any_known_incomplete:
            logger.info(
                "Skipping completed_course_paths mark for %s (at least one student <100%%)",
                cur_cp,
            )
            return False
        self._completed_course_paths.add(cur_cp)
        return True

    async def _try_advance_next_course_unlocked(
        self, now: float
    ) -> tuple[bool, int]:
        if not self.auto_rotate_next_course:
            return (False, 0)
        if (
            self._network_outage_streak > 0
            or now < self._network_backoff_until_mono
        ):
            return (False, 0)
        cur_cp = canonical_course_path(self._rotation_current_course_url)
        if cur_cp:
            self._mark_course_completed_if_eligible_unlocked(cur_cp)
            self._save_rotation_state()
        next_participants = [
            aid
            for aid in self._rotation_participants
            if aid in self._panes and self._is_course_eligible_pane(self._panes[aid])
        ]
        if not next_participants:
            return (False, 0)
        has_any_courses = any(
            bool(self._panes[aid].course_list.courses)
            for aid in next_participants
            if aid in self._panes
        )
        if not has_any_courses:
            try:
                await self.refresh_courses(next_participants[0])
            except Exception:
                pass
        nxt = self._pick_next_course_for_rotation(next_participants)
        if nxt is None:
            return (False, 0)
        if not nxt.get("lessons"):
            try:
                res_ls = await self.fetch_course_lessons(next_participants[0], nxt["url"])
                if isinstance(res_ls, dict) and res_ls.get("ok") and res_ls.get("lessons"):
                    nxt["lessons"] = list(res_ls["lessons"])
                    if res_ls.get("first_lesson_url"):
                        nxt["first_lesson_url"] = str(res_ls["first_lesson_url"])
            except Exception:
                pass

        cp = canonical_course_path(nxt["url"])
        if cp and cp not in self._rotation_visited_course_paths:
            self._rotation_visited_course_paths.append(cp)
        self._rotation_course_index = max(1, self._rotation_course_index + 1)
        self._rotation_current_course_url = nxt["url"]
        self._rotation_current_course_title = nxt["title"]
        self._rotation_action = "select_course"
        self._rotation_target_url = nxt["url"]
        self._rotation_target_title = nxt["title"]
        self._rotation_enter_first_lesson = True
        self._rotation_shared_lessons = list(nxt["lessons"])
        self._rotation_shared_first_url = nxt["first_lesson_url"]
        self._rotation_queue = list(next_participants)
        self._rotation_completed_ids = set()
        self._rotation_prev_round_ids.clear()
        self._rotation_retry_counts.clear()
        self._rotation_total = len(next_participants)
        self._rotation_round = 1
        self._rotation_round_progressed = False

        opened = await self._fill_rotation_slots_unlocked(now)
        return (True, opened)

    async def _fill_rotation_slots_unlocked(self, now: float) -> int:
        if self._browser_recycle_pending:
            return 0
        if now < self._network_backoff_until_mono:
            return 0
        rotated_in = 0
        today_str = self._local_date_str()
        while self._rotation_queue and self.open_tab_count() < self.max_open_tabs:
            if (self.low_mem or self.pc_safe_mem) and self.open_tab_count() >= 2:
                if time.monotonic() < self._ram_relief_until_mono:
                    break
                ram_used, ram_limit = detect_memory_limits()
                if self.is_ram_pressured(ram_used, ram_limit, hard=False):
                    break
            pinned_only = self._is_pinned_exclusive_active(today_str)
            if pinned_only:
                active_t1_set = set(self._active_pinned_ids(today_str))
                pop_idx = next(
                    (i for i, aid in enumerate(self._rotation_queue) if aid in active_t1_set),
                    -1,
                )
                if pop_idx < 0:
                    active_t2_set = set(self._active_secondary_priority_ids(today_str))
                    pop_idx = next(
                        (i for i, aid in enumerate(self._rotation_queue) if aid in active_t2_set),
                        -1,
                    )
                if pop_idx < 0:
                    break
                next_id = self._rotation_queue.pop(pop_idx)
            else:
                next_id = self._rotation_queue.pop(0)
            pane = self._panes.get(next_id)
            if pane is None or pane.initialized:
                continue
            if self._is_pane_daily_limited_today(pane, today_str):
                continue
            if not self._is_course_eligible_pane(pane):
                if (
                    self._can_auto_relogin_pane(pane)
                    and self._rotation_retry_counts.get(next_id, 0) < 1
                ):
                    self._rotation_retry_counts[next_id] = 1
                    try:
                        re_st = await pane.start_auto_login(pane.account_cccd)
                    except Exception:
                        re_st = "error"
                    if pane.initialized and not pane.is_active_learning_session():
                        await pane.sleep_tab(
                            mode="deep", close_browser_if_idle=False
                        )
                    if re_st == "logged_in":
                        self._rotation_queue.insert(0, next_id)
                continue

            ok = False
            skipped_completed = False
            last_switch_reason = ""
            had_network_error = False
            init_err_msg = ""
            consumed_resume_url = ""
            want_advance_lesson = bool(pane._advance_next_lesson_on_open)
            if pane.resume_lesson_url:
                consumed_resume_url = pane.resume_lesson_url
                try:
                    ok, init_err_msg = await pane.ensure_initialized(
                        initial_url=consumed_resume_url
                    )
                except Exception as exc:
                    init_err_msg = str(exc)
                    ok = False
                if pane.is_network_error_page() or _is_network_error_text(init_err_msg):
                    had_network_error = True
                    ok = False
                elif ok:
                    pane.resume_lesson_url = ""
                    self._rotation_round_progressed = True
            elif (
                self._rotation_action == "select_course"
                and self._rotation_target_url
                and not want_advance_lesson
            ):
                match = pane.course_list.find_matching_course(
                    self._rotation_target_url, self._rotation_target_title
                )
                target = (
                    match.url if match is not None else self._rotation_target_url
                )
                eff_title = (
                    match.title
                    if match is not None
                    else self._rotation_target_title
                )
                target_cp = canonical_course_path(target)
                is_already_100 = bool(
                    (match is not None and match.is_100_complete())
                    or (target_cp and target_cp in pane.completed_course_paths)
                )
                if is_already_100:
                    if target_cp:
                        pane.completed_course_paths.add(target_cp)
                    if self.auto_rotate_next_course:
                        nxt_own = self._pick_next_course_for_student(
                            pane, exclude_path=target_cp
                        )
                        if nxt_own is not None:
                            target = nxt_own.url
                            eff_title = nxt_own.title
                            target_cp = canonical_course_path(target)
                            match = nxt_own
                            logger.info(
                                "Student %s already 100%% Complete on target — independently jumping to '%s'",
                                pane.account_name,
                                eff_title,
                            )
                        else:
                            self._mark_pane_finished_round_unlocked(pane.account_id)
                            continue
                    else:
                        self._mark_pane_finished_round_unlocked(pane.account_id)
                        continue
                if (
                    self._rotation_enter_first_lesson
                    and self._rotation_shared_lessons
                    and (
                        match is None
                        or canonical_course_path(match.url)
                        == canonical_course_path(self._rotation_target_url)
                    )
                ):
                    pane.course_list.update_course_lessons(
                        target,
                        _strip_lesson_completion(self._rotation_shared_lessons),
                        course_title=eff_title,
                        first_lesson_url=self._rotation_shared_first_url,
                    )
                try:
                    ok = bool(
                        await pane.select_course(
                            target,
                            title=eff_title,
                            enter_first_lesson=self._rotation_enter_first_lesson,
                        )
                    )
                except Exception as exc:
                    init_err_msg = str(exc)
                    ok = False
                if not ok and (
                    pane.is_network_error_page()
                    or _is_network_error_text(pane.init_error)
                    or _is_network_error_text(init_err_msg)
                ):
                    had_network_error = True
                if ok:
                    self._rotation_round_progressed = True
                    # Skip lessons already completed by this student in earlier sessions.
                    for _hop in range(15):
                        cur_lp = canonical_course_path(pane.current_url)
                        if (
                            not is_lesson_slide_url(pane.current_url)
                            or not cur_lp
                            or cur_lp not in pane.completed_lesson_paths
                        ):
                            break
                        prev_u = pane.current_url
                        res_sw = await pane.switch_lesson("next")
                        if not res_sw.get("clicked"):
                            if target_cp:
                                pane.completed_course_paths.add(target_cp)
                            await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=False
                            )
                            self._rotation_completed_ids.add(pane.account_id)
                            skipped_completed = True
                            ok = False
                            break
                        pane.lesson_timer.clear()
                        try:
                            await pane._wait_after_lesson_switch(prev_u)
                        except Exception:
                            pass
                    if (
                        ok
                        and self._rotation_enter_first_lesson
                        and not self._rotation_shared_first_url
                        and is_course_channel_url(target)
                    ):
                        m_after = pane.course_list.find_matching_course(target, eff_title)
                        if m_after is not None and m_after.first_lesson_url:
                            self._rotation_shared_first_url = m_after.first_lesson_url
                            self._rotation_shared_lessons = _strip_lesson_completion(
                                [ls.to_dict() for ls in m_after.lessons]
                            )
            elif self._rotation_action == "switch_lesson" or want_advance_lesson:
                if not is_lesson_slide_url(pane.last_url):
                    ok, skipped_completed = await self._enter_student_own_course_unlocked(
                        pane, now
                    )
                else:
                    prev_url = pane.last_url or pane.current_url
                    try:
                        ok_init, init_err_msg = await pane.ensure_initialized(
                            initial_url=pane.last_url or None
                        )
                    except Exception as exc:
                        init_err_msg = str(exc)
                        ok_init = False
                    if pane.is_network_error_page() or _is_network_error_text(init_err_msg):
                        had_network_error = True
                        ok = False
                    elif ok_init and pane.is_http_error_page():
                        ok = await self._recover_from_http_error_unlocked(
                            pane,
                            self._rotation_current_course_title
                            or self._rotation_target_title,
                        )
                        if ok:
                            self._rotation_round_progressed = True
                    elif ok_init:
                        try:
                            res_sw = await pane.switch_lesson(
                                self._rotation_direction or "next"
                            )
                        except Exception:
                            res_sw = {"clicked": False, "reason": "script_error"}
                        last_switch_reason = str(res_sw.get("reason") or "")
                        if res_sw.get("clicked"):
                            pane.lesson_timer.clear()
                            try:
                                await pane._wait_after_lesson_switch(prev_url)
                            except Exception:
                                pass
                            ok = True
                            for _hop in range(15):
                                cur_lp = canonical_course_path(pane.current_url)
                                if (
                                    not is_lesson_slide_url(pane.current_url)
                                    or not cur_lp
                                    or cur_lp not in pane.completed_lesson_paths
                                ):
                                    break
                                prev_u2 = pane.current_url
                                res_sw2 = await pane.switch_lesson("next")
                                if not res_sw2.get("clicked"):
                                    last_switch_reason = str(res_sw2.get("reason") or "")
                                    ok = False
                                    break
                                pane.lesson_timer.clear()
                                try:
                                    await pane._wait_after_lesson_switch(prev_u2)
                                except Exception:
                                    pass
                            if ok:
                                self._rotation_round_progressed = True
                        elif res_sw.get("reason") == "disabled" or (
                            pane.lesson_timer.has_lesson
                            and not pane.lesson_timer.is_finished(now_mono=now)
                        ):
                            ok = True
                            self._rotation_round_progressed = True
                        elif last_switch_reason == "not_found":
                            adv_status = await self._verify_and_advance_student_course_unlocked(
                                pane, now
                            )
                            if adv_status in ("advanced_course", "looped_incomplete"):
                                ok = True
                            elif adv_status == "student_all_done":
                                await pane.sleep_tab(
                                    mode="deep", close_browser_if_idle=False
                                )
                                self._mark_pane_finished_round_unlocked(pane.account_id)
                                skipped_completed = True
                                ok = False
                            else:
                                ok = False
                        else:
                            ok = False
            else:
                try:
                    ok, init_err_msg = await pane.ensure_initialized(
                        initial_url=pane.last_url or None
                    )
                except Exception as exc:
                    init_err_msg = str(exc)
                    ok = False
                if pane.is_network_error_page() or _is_network_error_text(init_err_msg):
                    had_network_error = True
                    ok = False
                elif ok:
                    self._rotation_round_progressed = True

            if pane.is_network_error_page() or _is_network_error_text(init_err_msg):
                had_network_error = True
                ok = False

            if skipped_completed:
                pane._advance_next_lesson_on_open = False
                continue

            if ok and pane.is_http_error_page():
                recovered = await self._recover_from_http_error_unlocked(
                    pane,
                    self._rotation_target_title or self._rotation_current_course_title,
                )
                if not recovered:
                    ok = False

            cur_low = (pane.current_url or "").strip().lower()
            if not ok or "/web/login" in cur_low:
                if had_network_error:
                    if consumed_resume_url:
                        pane.resume_lesson_url = consumed_resume_url
                    err_detail = (
                        pane.network_error
                        or pane.init_error
                        or init_err_msg
                        or "network_error"
                    )
                    if pane.initialized:
                        await pane.sleep_tab(
                            mode="deep", close_browser_if_idle=False
                        )
                    pane.network_error = ""
                    pane.init_error = ""
                    if not pane.initialized:
                        pane.status = "idle"
                    if next_id not in self._rotation_queue:
                        self._rotation_queue.insert(0, next_id)
                    backoff = self._record_network_outage_unlocked(
                        now, pane, err_detail
                    )
                    logger.warning(
                        "Rotation paused %.0fs due to network outage on %s (%s); kept queue=%d",
                        backoff,
                        pane.account_name,
                        err_detail[:120],
                        len(self._rotation_queue),
                    )
                    self._save_rotation_state()
                    break
                if pane.initialized:
                    await pane.sleep_tab(
                        mode="deep", close_browser_if_idle=False
                    )
                if not ok and pane.init_error in ("low_ram", "max_tabs_reached"):
                    self._rotation_queue.insert(0, next_id)
                    break
                if (
                    "/web/login" in cur_low
                    and self._can_auto_relogin_pane(pane)
                    and self._rotation_retry_counts.get(next_id, 0) < 1
                ):
                    self._rotation_retry_counts[next_id] = 1
                    try:
                        re_st = await pane.start_auto_login(pane.account_cccd)
                    except Exception:
                        re_st = "error"
                    if pane.initialized and not pane.is_active_learning_session():
                        await pane.sleep_tab(
                            mode="deep", close_browser_if_idle=False
                        )
                    if re_st == "logged_in":
                        self._rotation_queue.insert(0, next_id)
                    continue
                is_end_of_course = (
                    self._rotation_action == "switch_lesson"
                    and last_switch_reason == "not_found"
                )
                if (
                    not ok
                    and not is_end_of_course
                    and "/web/login" not in cur_low
                    and self._rotation_retry_counts.get(next_id, 0) < 1
                ):
                    self._rotation_retry_counts[next_id] = 1
                    if next_id not in self._rotation_queue:
                        self._rotation_queue.append(next_id)
                    if len(self._rotation_queue) == 1:
                        break
                continue

            pane._advance_next_lesson_on_open = False
            active_pane = self._panes.get(self.store.active_account_id)
            if active_pane is None or not active_pane.initialized:
                self.store.set_active_account(pane.account_id, save=False)
            elif pane.account_id != self.store.active_account_id:
                await pane.sleep_tab(
                    mode="background", close_browser_if_idle=False
                )
            self._clear_network_outage_unlocked()
            rotated_in += 1
            logger.info(
                "Rotation IN: %s (action=%s, open=%d/%d, queue=%d)",
                pane.account_name,
                self._rotation_action or "resume",
                self.open_tab_count(),
                self.max_open_tabs,
                len(self._rotation_queue),
            )
        return rotated_in

    async def _enter_student_own_course_unlocked(
        self, pane: CloudBrowserPane, now: float
    ) -> tuple[bool, bool]:
        """Open a student's own enrolled course when last_url is missing/stale (e.g. /tag/ or index)."""
        if not any(is_course_channel_url(c.url) for c in pane.course_list.courses):
            if pane.state_file.exists() and not pane.initialized:
                try:
                    await pane.sync_courses_via_http()
                except Exception:
                    pass
            if not any(is_course_channel_url(c.url) for c in pane.course_list.courses):
                try:
                    await pane.refresh_courses()
                except Exception:
                    pass

        target_c: Optional[CourseItem] = None
        if is_course_channel_url(pane.course_list.current_course_url):
            m = pane.course_list.find_matching_course(
                pane.course_list.current_course_url,
                pane.course_list.current_course_title,
            )
            if m is not None and is_course_channel_url(m.url) and not m.is_100_complete():
                target_c = m
        if target_c is None and (
            self._rotation_current_course_url or self._rotation_current_course_title
        ):
            m = pane.course_list.find_matching_course(
                self._rotation_current_course_url,
                self._rotation_current_course_title,
            )
            if m is not None and is_course_channel_url(m.url) and not m.is_100_complete():
                target_c = m
        if target_c is None:
            target_c = self._pick_next_course_for_student(pane)

        if target_c is None:
            if any(is_course_channel_url(c.url) for c in pane.course_list.courses):
                if pane.initialized:
                    await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                self._mark_pane_finished_round_unlocked(pane.account_id)
                return (False, True)
            return (False, False)

        try:
            ok_sel = bool(
                await pane.select_course(
                    target_c.url, title=target_c.title, enter_first_lesson=True
                )
            )
        except Exception:
            ok_sel = False
        if ok_sel and pane.is_http_error_page():
            ok_sel = await self._recover_from_http_error_unlocked(pane, target_c.title)
        if not ok_sel or "/web/login" in (pane.current_url or "").lower():
            return (False, False)

        for _hop in range(15):
            cur_lp = canonical_course_path(pane.current_url)
            if (
                not is_lesson_slide_url(pane.current_url)
                or not cur_lp
                or cur_lp not in pane.completed_lesson_paths
            ):
                break
            prev_u = pane.current_url
            res_sw = await pane.switch_lesson("next")
            if not res_sw.get("clicked"):
                adv = await self._verify_and_advance_student_course_unlocked(pane, now)
                if adv in ("advanced_course", "looped_incomplete"):
                    ok_sel = True
                    break
                if adv == "student_all_done":
                    await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                    self._mark_pane_finished_round_unlocked(pane.account_id)
                    return (False, True)
                return (False, False)
            pane.lesson_timer.clear()
            try:
                await pane._wait_after_lesson_switch(prev_u)
            except Exception:
                pass

        self._rotation_round_progressed = True
        self._save_rotation_state()
        logger.info(
            "Entered own course '%s' for %s (%s)",
            pane.course_list.current_course_title or target_c.title,
            pane.account_name,
            pane.current_url,
        )
        return (True, False)

    def _pick_next_course_for_student(
        self, pane: CloudBrowserPane, exclude_path: str = ""
    ) -> Optional[CourseItem]:
        cands: list[CourseItem] = []
        for c in pane.course_list.courses:
            if not is_course_channel_url(c.url):
                continue
            cp = canonical_course_path(c.url)
            if not cp or cp == exclude_path:
                continue
            if c.is_100_complete() or cp in pane.completed_course_paths:
                continue
            cands.append(c)
        if not cands:
            return None
        in_prog = [
            c
            for c in cands
            if c.progress_pct is not None and 0 < int(c.progress_pct) < 100
        ]
        return in_prog[0] if in_prog else cands[0]

    async def _verify_and_advance_student_course_unlocked(
        self, pane: CloudBrowserPane, now: float
    ) -> str:
        """Verify fresh %/Complete on THIS student's current course.
        Loops back to incomplete lessons if <100%; advances THIS student independently when 100% Complete."""
        try:
            if pane.initialized and not pane.lock.locked():
                async with pane.lock:
                    await pane._sync_courses_unlocked(force=True)
            else:
                await pane.sync_courses_via_http()
        except Exception:
            pass

        cur_c: Optional[CourseItem] = None
        if is_course_channel_url(pane.course_list.current_course_url):
            cur_c = pane.course_list.find_matching_course(
                pane.course_list.current_course_url,
                pane.course_list.current_course_title,
            )
            if cur_c is None:
                cur_cp_own = canonical_course_path(pane.course_list.current_course_url)
                for c in pane.course_list.courses:
                    if canonical_course_path(c.url) == cur_cp_own:
                        cur_c = c
                        break
        if cur_c is None:
            rot_u = self._rotation_current_course_url or self._rotation_target_url
            rot_t = self._rotation_current_course_title or self._rotation_target_title
            if rot_u or rot_t:
                cur_c = pane.course_list.find_matching_course(rot_u, rot_t)
                if cur_c is None and rot_u:
                    cur_cp_fallback = canonical_course_path(rot_u)
                    for c in pane.course_list.courses:
                        if canonical_course_path(c.url) == cur_cp_fallback:
                            cur_c = c
                            break
        if cur_c is None:
            own_c = self._pick_next_course_for_student(pane)
            if own_c is not None:
                try:
                    ok_own = bool(
                        await pane.select_course(
                            own_c.url, title=own_c.title, enter_first_lesson=True
                        )
                    )
                except Exception:
                    ok_own = False
                if (
                    ok_own
                    and not pane.is_http_error_page()
                    and "/web/login" not in (pane.current_url or "").lower()
                ):
                    pane._no_timer_since_mono = None
                    pane._no_timer_reloaded = False
                    self._rotation_round_progressed = True
                    self._save_rotation_state()
                    logger.info(
                        "Student %s enrolled in different course set — entering own course '%s'",
                        pane.account_name,
                        own_c.title,
                    )
                    return "advanced_course"
            elif any(is_course_channel_url(c.url) for c in pane.course_list.courses):
                return "student_all_done"
            return "none"

        cur_cp = canonical_course_path(cur_c.url)
        if cur_c.is_100_complete():
            if cur_cp:
                pane.completed_course_paths.add(cur_cp)
            self._courses_completed_session += 1
            self.record_activity(
                "course_done",
                f"{pane.account_name} đạt 100% môn '{cur_c.title}'",
                account_id=pane.account_id,
                account_name=pane.account_name,
            )
            self.alerts.notify(
                f"course_done:{pane.account_id}:{cur_cp}",
                f"🎓 {pane.account_name} đã hoàn thành 100% môn: {cur_c.title}",
                title="EcoTek • Hoàn thành môn học",
                level="success",
            )
            logger.info(
                "Course 100%% Complete for %s: '%s'", pane.account_name, cur_c.title
            )
            if self.auto_rotate_next_course:
                nxt_c = self._pick_next_course_for_student(pane, exclude_path=cur_cp)
                if nxt_c is not None:
                    try:
                        ok_nxt = bool(
                            await pane.select_course(
                                nxt_c.url, title=nxt_c.title, enter_first_lesson=True
                            )
                        )
                    except Exception:
                        ok_nxt = False
                    if (
                        ok_nxt
                        and not pane.is_http_error_page()
                        and "/web/login" not in (pane.current_url or "").lower()
                    ):
                        pane._no_timer_since_mono = None
                        pane._no_timer_reloaded = False
                        self._rotation_round_progressed = True
                        self._save_rotation_state()
                        logger.info(
                            "Student %s independently advanced to next course '%s'",
                            pane.account_name,
                            nxt_c.title,
                        )
                        return "advanced_course"
                else:
                    self._save_rotation_state()
                    logger.info(
                        "Student %s completed ALL enrolled courses (100%% Complete)",
                        pane.account_name,
                    )
                    return "student_all_done"
            self._save_rotation_state()
            return "course_done"

        if cur_c.progress_pct is not None and int(cur_c.progress_pct) < 100:
            key = (pane.account_id, cur_cp)
            attempts = self._course_recheck_counts.get(key, 0)
            if attempts < 3:
                self._course_recheck_counts[key] = attempts + 1
                try:
                    await pane.fetch_course_lessons(cur_c.url)
                except Exception:
                    pass
                cur_c_ref = pane.course_list.find_matching_course(cur_c.url, cur_c.title) or cur_c
                target_ls = next((ls for ls in cur_c_ref.lessons if not ls.completed), None)
                if target_ls is not None and is_lesson_slide_url(target_ls.url):
                    lp = canonical_course_path(target_ls.url)
                    if lp:
                        pane.completed_lesson_paths.discard(lp)
                    try:
                        ok_go = bool(await pane.navigate("goto", target_ls.url))
                    except Exception:
                        ok_go = False
                    if ok_go and not pane.is_http_error_page():
                        pane.lesson_timer.clear()
                        self._rotation_round_progressed = True
                        self._save_rotation_state()
                        logger.info(
                            "Course '%s' at %d%% (<100%%) for %s — looping back to incomplete lesson '%s'",
                            cur_c_ref.title,
                            int(cur_c.progress_pct),
                            pane.account_name,
                            target_ls.title,
                        )
                        return "looped_incomplete"
        elif not cur_c.is_100_complete() and cur_c.progress_pct is None:
            key = (pane.account_id, cur_cp)
            attempts = self._course_recheck_counts.get(key, 0)
            if attempts < 3 and not cur_c.lessons:
                self._course_recheck_counts[key] = attempts + 1
                try:
                    await pane.fetch_course_lessons(cur_c.url)
                except Exception:
                    pass
            cur_c_ref = pane.course_list.find_matching_course(cur_c.url, cur_c.title) or cur_c
            nxt_ls = cur_c_ref.next_uncompleted_lesson(pane.completed_lesson_paths)
            if nxt_ls is not None and is_lesson_slide_url(nxt_ls.url):
                try:
                    ok_go = bool(await pane.navigate("goto", nxt_ls.url))
                except Exception:
                    ok_go = False
                if ok_go and not pane.is_http_error_page():
                    pane.lesson_timer.clear()
                    self._rotation_round_progressed = True
                    self._save_rotation_state()
                    logger.info(
                        "Course '%s' (no %% yet) for %s — entering next uncompleted lesson '%s'",
                        cur_c_ref.title,
                        pane.account_name,
                        nxt_ls.title,
                    )
                    return "looped_incomplete"
        return "none"

    async def sync_student_course_progress(self, acc_id: str) -> dict[str, Any]:
        pane = self._panes.get(str(acc_id or "").strip())
        if pane is None:
            return {"ok": False, "error": "account_not_found"}
        if pane.initialized and not pane.lock.locked():
            async with pane.lock:
                res = await pane._sync_courses_unlocked(force=True)
        elif pane.state_file.exists():
            res = await pane.sync_courses_via_http()
        else:
            return {"ok": False, "error": "no_session"}
        if res.get("ok"):
            self._save_rotation_state()
        elif res.get("error") == "logged_out":
            self._save_rotation_state()
            if not pane.initialized and self._can_auto_relogin_pane(pane):
                logger.warning(
                    "Progress sync detected expired session for %s — queuing auto-relogin",
                    pane.account_name,
                )
                self.queue_auto_login_accounts([pane.account_id], auto_start_learning=False)
        return res

    async def _run_sync_all_students_progress(self, target_ids: list[str]) -> None:
        updated = 0
        statuses: dict[str, str] = {}
        try:
            for idx, aid in enumerate(target_ids, start=1):
                if self._stop_event.is_set():
                    break
                pane = self._panes.get(aid)
                if pane is None:
                    self._progress_sync_state["done"] = idx
                    continue
                self._progress_sync_state["current_name"] = pane.account_name
                res = await self.sync_student_course_progress(aid)
                if res.get("ok"):
                    updated += 1
                    chs = [c for c in pane.course_list.courses if is_course_channel_url(c.url)]
                    if not chs:
                        statuses[aid] = f"{pane.account_name}:0m"
                    else:
                        best = max(
                            chs,
                            key=lambda c: (
                                100
                                if c.is_100_complete()
                                else (int(c.progress_pct) if c.progress_pct is not None else -1)
                            ),
                        )
                        if best.is_100_complete():
                            pct_lbl = "100%"
                        elif best.progress_pct is not None:
                            pct_lbl = f"{int(best.progress_pct)}%"
                        else:
                            pct_lbl = "--%"
                        statuses[aid] = f"{pane.account_name}:{pct_lbl}({len(chs)})"
                else:
                    statuses[aid] = f"{pane.account_name}:{res.get('error') or 'err'}"
                self._progress_sync_state["done"] = idx
                self._progress_sync_state["updated"] = updated
                if idx < len(target_ids):
                    await asyncio.sleep(0.15)
            self._progress_sync_state["error"] = ""
            detail = ", ".join(statuses[aid] for aid in target_ids[:15] if aid in statuses)
            logger.info(
                "Synced course %% progress for %d/%d students%s",
                updated,
                len(target_ids),
                (f" | {detail}" if detail else ""),
            )
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self._progress_sync_state["error"] = str(exc)[:120]
            logger.warning("Progress sync all warning: %s", exc)
        finally:
            self._progress_sync_state["running"] = False
            self._progress_sync_state["current_name"] = ""
            self._progress_sync_state["last_at"] = int(time.time())
            self._save_rotation_state()

    def start_sync_all_students_progress(self, account_id: str = "all") -> dict[str, Any]:
        target_id = str(account_id or "").strip() or "all"
        if self._progress_sync_task is not None and not self._progress_sync_task.done():
            return {
                "ok": True,
                "already_running": True,
                "progress_sync": dict(self._progress_sync_state),
            }
        if target_id.lower() != "all":
            if target_id not in self._panes:
                return {"ok": False, "error": "account_not_found"}
            target_ids = [target_id]
        else:
            target_ids = [
                acc.id
                for acc in self.store.accounts
                if acc.id in self._panes
                and (self._panes[acc.id].initialized or self._panes[acc.id].state_file.exists())
            ]
        self._progress_sync_state = {
            "running": True,
            "done": 0,
            "total": len(target_ids),
            "updated": 0,
            "last_at": int(self._progress_sync_state.get("last_at") or 0),
            "current_name": "",
            "error": "",
        }
        self._progress_sync_task = asyncio.create_task(
            self._run_sync_all_students_progress(target_ids),
            name="EcoTekSyncProgressAll",
        )
        return {
            "ok": True,
            "started": True,
            "progress_sync": dict(self._progress_sync_state),
        }

    def get_progress_matrix(self) -> dict[str, Any]:
        self._sync_panes_from_store()
        students_out: list[dict[str, Any]] = []
        for idx, acc in enumerate(self._ordered_accounts(), start=1):
            pane = self._panes.get(acc.id)
            if pane is None:
                continue
            courses_out: list[dict[str, Any]] = []
            completed_c = 0
            for c in pane.course_list.courses:
                if not is_course_channel_url(c.url):
                    continue
                is_done = bool(
                    c.is_100_complete()
                    or canonical_course_path(c.url) in pane.completed_course_paths
                )
                if is_done:
                    completed_c += 1
                courses_out.append(
                    {
                        "title": c.title,
                        "url": c.url,
                        "progress_pct": 100 if is_done else c.progress_pct,
                        "completed": is_done,
                    }
                )
            students_out.append(
                {
                    "id": acc.id,
                    "index": idx,
                    "name": acc.name,
                    "completed_courses": completed_c,
                    "total_courses": len(courses_out),
                    "current_course_title": str(pane.course_list.current_course_title or ""),
                    "has_session": bool(pane.initialized or pane.state_file.exists()),
                    "courses": courses_out,
                }
            )
        return {
            "ok": True,
            "progress_sync": dict(self._progress_sync_state),
            "students": students_out,
        }

    async def _recover_from_http_error_unlocked(
        self, pane: CloudBrowserPane, preferred_title: str = ""
    ) -> bool:
        logger.warning(
            "HTTP error page (%s) for %s on %s — refreshing student's own courses",
            pane.page_title,
            pane.account_name,
            pane.current_url,
        )
        bad_url = canonical_course_path(pane.current_url)
        pane.course_list.courses = []
        try:
            await pane.refresh_courses()
        except Exception:
            return False
        if not pane.course_list.logged_in or "/web/login" in (pane.current_url or "").lower():
            return False

        own_course = (
            pane.course_list.find_matching_course("", preferred_title)
            if preferred_title
            else None
        )
        if own_course is not None and (
            not is_course_channel_url(own_course.url)
            or (bad_url and canonical_course_path(own_course.url) == bad_url)
        ):
            own_course = None
        if own_course is None and preferred_title:
            pref_key = normalize_course_title_key(preferred_title)
            if pref_key:
                for c in pane.course_list.courses:
                    if (
                        not is_course_channel_url(c.url)
                        or c.completed
                        or (bad_url and canonical_course_path(c.url) == bad_url)
                    ):
                        continue
                    c_key = normalize_course_title_key(c.title)
                    if c_key and (pref_key in c_key or c_key in pref_key):
                        own_course = c
                        break
        if own_course is None:
            for c in pane.course_list.courses:
                cp = canonical_course_path(c.url)
                if (
                    is_course_channel_url(c.url)
                    and not c.completed
                    and cp not in pane.completed_course_paths
                    and (not bad_url or cp != bad_url)
                ):
                    own_course = c
                    break
        if own_course is None:
            logger.warning(
                "HTTP error recovery found no matching enrolled course for %s (own_courses=%d)",
                pane.account_name,
                len(pane.course_list.courses),
            )
            return False

        try:
            ok = bool(
                await pane.select_course(
                    own_course.url,
                    title=own_course.title,
                    enter_first_lesson=True,
                )
            )
        except Exception:
            return False
        if (
            ok
            and not pane.is_http_error_page()
            and "/web/login" not in (pane.current_url or "").lower()
        ):
            pane._no_timer_since_mono = None
            pane._no_timer_reloaded = False
            logger.info(
                "Recovered %s from 403/error onto own course '%s' (%s)",
                pane.account_name,
                own_course.title,
                pane.current_url,
            )
            return True
        return False

    async def _heal_manual_open_tabs(self, now: float) -> int:
        healed = 0
        for pane in list(self._panes.values()):
            if not pane.initialized:
                continue
            if pane._ever_had_page and (pane.page is None or pane.page.is_closed()):
                logger.warning(
                    "Manual watchdog: closed/crashed page for %s — marking idle",
                    pane.account_name,
                )
                pane.initialized = False
                pane.background_sleep = False
                pane.page = None
                pane.context = None
                pane.status = "idle"
                self._watchdog_heals_count += 1
                self.record_activity(
                    "watchdog_heal",
                    f"Watchdog reset tab bị đóng: {pane.account_name}",
                    account_id=pane.account_id,
                    account_name=pane.account_name,
                )
                healed += 1
                continue
            if pane.page is None:
                continue
            t = pane.lesson_timer
            if t.has_lesson and not t.paused and not t.is_finished(now_mono=now):
                raw_rem = int(round(max(0.0, float(t._sync_rem))))
                if raw_rem > 0:
                    if pane._last_observed_rem is None or raw_rem != pane._last_observed_rem:
                        pane._last_observed_rem = raw_rem
                        pane._last_rem_change_mono = now
                    elif (
                        (now - pane._last_rem_change_mono) >= self.watchdog_frozen_timer_sec
                        and (now - pane._last_watchdog_reload_mono) >= 180.0
                    ):
                        logger.warning(
                            "Manual watchdog: countdown frozen at %ds for %s (%s) — reloading slide",
                            raw_rem,
                            pane.account_name,
                            pane.account_id,
                        )
                        pane._last_watchdog_reload_mono = now
                        pane._last_rem_change_mono = now
                        try:
                            await pane.navigate("reload")
                        except Exception:
                            pass
                        self._watchdog_heals_count += 1
                        self.record_activity(
                            "watchdog_heal",
                            f"Watchdog tải lại tab đóng băng giờ: {pane.account_name}",
                            account_id=pane.account_id,
                            account_name=pane.account_name,
                        )
                        healed += 1
        return healed

    async def _heal_stuck_open_tabs_unlocked(self, now: float) -> int:
        if not self._rotation_active:
            return 0
        healed = 0
        for pane in list(self._panes.values()):
            if not pane.initialized:
                continue

            # 1. Dead/crashed Playwright page: free slot and requeue at front.
            if pane._ever_had_page and (pane.page is None or pane.page.is_closed()):
                logger.warning(
                    "Watchdog: closed/crashed page for %s — requeuing at front",
                    pane.account_name,
                )
                cur_u = pane.last_url or pane.current_url
                if (
                    is_lesson_slide_url(cur_u)
                    and canonical_course_path(cur_u) not in pane.completed_lesson_paths
                ):
                    pane.resume_lesson_url = cur_u
                pane.initialized = False
                pane.background_sleep = False
                pane.page = None
                pane.context = None
                pane.status = "sleeping"
                self._rotation_queue = [
                    pane.account_id,
                    *[aid for aid in self._rotation_queue if aid != pane.account_id],
                ]
                self._watchdog_heals_count += 1
                self.record_activity(
                    "watchdog_heal",
                    f"Watchdog khôi phục tab lỗi/sập: {pane.account_name}",
                    account_id=pane.account_id,
                    account_name=pane.account_name,
                )
                healed += 1
                continue

            # 2. Mid-session expired cookie redirected to /web/login.
            cur_low = (pane.current_url or "").strip().lower()
            if "/web/login" in cur_low:
                logger.warning(
                    "Watchdog: expired session on /web/login for %s — auto-relogging in",
                    pane.account_name,
                )
                last_u = pane.last_url
                if (
                    is_lesson_slide_url(last_u)
                    and canonical_course_path(last_u) not in pane.completed_lesson_paths
                ):
                    pane.resume_lesson_url = last_u
                await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                if (
                    self._can_auto_relogin_pane(pane)
                    and self._rotation_retry_counts.get(pane.account_id, 0) < 1
                ):
                    self._rotation_retry_counts[pane.account_id] = 1
                    try:
                        re_st = await pane.start_auto_login(pane.account_cccd)
                    except Exception:
                        re_st = "error"
                    if pane.initialized and not pane.is_active_learning_session():
                        await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                    if re_st == "logged_in":
                        self._auto_relogins_count += 1
                        self.record_activity(
                            "relogin",
                            f"Tự đăng nhập lại thành công: {pane.account_name}",
                            account_id=pane.account_id,
                            account_name=pane.account_name,
                        )
                        self._rotation_queue = [
                            pane.account_id,
                            *[aid for aid in self._rotation_queue if aid != pane.account_id],
                        ]
                self._watchdog_heals_count += 1
                healed += 1
                continue

            # 2.2. Network outage error page (e.g. ERR_INTERNET_DISCONNECTED / chrome-error://):
            # sleep cleanly, keep resume_lesson_url, requeue at front, and back off without marking done.
            if pane.is_network_error_page():
                cur_u = pane.last_url or pane.current_url
                if (
                    is_lesson_slide_url(cur_u)
                    and canonical_course_path(cur_u) not in pane.completed_lesson_paths
                ):
                    pane.resume_lesson_url = cur_u
                err_detail = pane.network_error or pane.init_error or "network_error"
                await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                pane.network_error = ""
                pane.init_error = ""
                self._rotation_queue = [
                    pane.account_id,
                    *[aid for aid in self._rotation_queue if aid != pane.account_id],
                ]
                backoff = self._record_network_outage_unlocked(now, pane, err_detail)
                logger.warning(
                    "Watchdog: network error for %s (%s) — requeuing & pausing %.0fs without marking done",
                    pane.account_name,
                    err_detail[:120],
                    backoff,
                )
                self._save_rotation_state()
                self._watchdog_heals_count += 1
                healed += 1
                continue

            # 2.5. HTTP error page (e.g. 403 | EcoTek): refresh own courses and recover once, else rotate out cleanly.
            if pane.is_http_error_page():
                if self._rotation_retry_counts.get(pane.account_id, 0) < 1:
                    self._rotation_retry_counts[pane.account_id] = 1
                    recovered = await self._recover_from_http_error_unlocked(
                        pane,
                        self._rotation_target_title or self._rotation_current_course_title,
                    )
                    if recovered:
                        healed += 1
                        continue
                    if (
                        "/web/login" in (pane.current_url or "").lower()
                        or not pane.course_list.logged_in
                    ):
                        await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                        if self._can_auto_relogin_pane(pane):
                            try:
                                re_st = await pane.start_auto_login(pane.account_cccd)
                            except Exception:
                                re_st = "error"
                            if pane.initialized and not pane.is_active_learning_session():
                                await pane.sleep_tab(
                                    mode="deep", close_browser_if_idle=False
                                )
                            if re_st == "logged_in":
                                self._rotation_queue = [
                                    pane.account_id,
                                    *[
                                        aid
                                        for aid in self._rotation_queue
                                        if aid != pane.account_id
                                    ],
                                ]
                        healed += 1
                        continue
                else:
                    logger.warning(
                        "Watchdog: %s still on error page (%s) after recovery — sleeping tab so rotation continues",
                        pane.account_name,
                        pane.page_title,
                    )
                    ok_s, mode_s = await pane.sleep_tab(
                        mode="deep", close_browser_if_idle=False
                    )
                    if ok_s and mode_s == "deep":
                        pane.resume_lesson_url = ""
                        self._mark_pane_finished_round_unlocked(pane.account_id)
                        self._save_rotation_state()
                    healed += 1
                    continue

            if pane.page is None:
                continue

            t = pane.lesson_timer
            # 3. Frozen live countdown (strictly skip paused/inactivity-popup tabs).
            if t.has_lesson and not t.paused and not t.is_finished(now_mono=now):
                pane._no_timer_since_mono = None
                pane._no_timer_reloaded = False
                raw_rem = int(round(max(0.0, float(t._sync_rem))))
                if raw_rem > 0:
                    if pane._last_observed_rem is None or raw_rem != pane._last_observed_rem:
                        if (
                            pane._last_observed_rem is not None
                            and raw_rem < pane._last_observed_rem
                        ):
                            self._rotation_retry_counts.pop(pane.account_id, None)
                        pane._last_observed_rem = raw_rem
                        pane._last_rem_change_mono = now
                    elif (
                        (now - pane._last_rem_change_mono) >= self.watchdog_frozen_timer_sec
                        and (now - pane._last_watchdog_reload_mono) >= 180.0
                    ):
                        logger.warning(
                            "Watchdog: countdown frozen at %ds for %s (%s) — reloading slide",
                            raw_rem,
                            pane.account_name,
                            pane.account_id,
                        )
                        pane._last_watchdog_reload_mono = now
                        pane._last_rem_change_mono = now
                        try:
                            await pane.navigate("reload")
                        except Exception:
                            pass
                        healed += 1
                continue

            # 4. Stuck on untimed/error page while rotation is active.
            if not t.has_lesson and pane.login_status == "logged_in":
                if pane._no_timer_since_mono is None:
                    pane._no_timer_since_mono = now
                else:
                    elapsed_nt = now - pane._no_timer_since_mono
                    if elapsed_nt >= 20.0 and is_lesson_slide_url(pane.current_url):
                        hit_limit, limit_msg = await pane.check_daily_limit_banner()
                        if hit_limit:
                            today_str = self._local_date_str()
                            pane.daily_limit_date = today_str
                            pane._daily_study_last_tick_mono = 0.0
                            logger.info(
                                "EcoTek 8h daily limit banner detected for %s: %s",
                                pane.account_name,
                                limit_msg,
                            )
                            ok_s, mode_s = await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=False
                            )
                            if ok_s and mode_s == "deep":
                                pane.resume_lesson_url = ""
                                self._rotation_queue = [
                                    aid
                                    for aid in self._rotation_queue
                                    if aid != pane.account_id
                                ]
                                self._mark_pane_finished_round_unlocked(pane.account_id)
                                self._save_rotation_state()
                                self.record_activity(
                                    "daily_limit",
                                    f"Đạt giới hạn 8h/ngày (EcoTek): {pane.account_name}",
                                    account_id=pane.account_id,
                                    account_name=pane.account_name,
                                )
                                healed += 1
                                continue
                    if (
                        elapsed_nt >= self.watchdog_no_timer_reload_sec
                        and not pane._no_timer_reloaded
                    ):
                        logger.warning(
                            "Watchdog: untimed slide for %s after %ds — reloading",
                            pane.account_name,
                            int(elapsed_nt),
                        )
                        pane._no_timer_reloaded = True
                        pane._last_watchdog_reload_mono = now
                        try:
                            await pane.navigate("reload")
                        except Exception:
                            pass
                        if pane.is_network_error_page():
                            cur_u = pane.last_url or pane.current_url
                            if (
                                is_lesson_slide_url(cur_u)
                                and canonical_course_path(cur_u) not in pane.completed_lesson_paths
                            ):
                                pane.resume_lesson_url = cur_u
                            err_detail = pane.network_error or pane.init_error or "network_error"
                            await pane.sleep_tab(mode="deep", close_browser_if_idle=False)
                            pane.network_error = ""
                            pane.init_error = ""
                            self._rotation_queue = [
                                pane.account_id,
                                *[aid for aid in self._rotation_queue if aid != pane.account_id],
                            ]
                            backoff = self._record_network_outage_unlocked(now, pane, err_detail)
                            logger.warning(
                                "Watchdog: reload hit network error for %s (%s) — requeuing & pausing %.0fs without marking done",
                                pane.account_name,
                                err_detail[:120],
                                backoff,
                            )
                            self._save_rotation_state()
                            self._watchdog_heals_count += 1
                            healed += 1
                            continue
                        healed += 1
                    elif elapsed_nt >= self.watchdog_no_timer_rotate_sec:
                        switched = False
                        if is_lesson_slide_url(pane.current_url):
                            prev_u = pane.current_url
                            try:
                                res_sw = await pane.switch_lesson("next")
                            except Exception:
                                res_sw = {"clicked": False}
                            if res_sw.get("clicked"):
                                pane.lesson_timer.clear()
                                try:
                                    await pane._wait_after_lesson_switch(prev_u)
                                except Exception:
                                    pass
                                pane._no_timer_since_mono = None
                                pane._no_timer_reloaded = False
                                switched = True
                                healed += 1
                        if not switched:
                            logger.warning(
                                "Watchdog: untimed slide for %s stuck %ds — rotating out",
                                pane.account_name,
                                int(elapsed_nt),
                            )
                            fin_url = pane.last_url or pane.current_url
                            fin_lp = canonical_course_path(fin_url)
                            ok_s, mode_s = await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=False
                            )
                            if ok_s and mode_s == "deep":
                                if fin_lp and is_lesson_slide_url(fin_url):
                                    pane.completed_lesson_paths.add(fin_lp)
                                pane.resume_lesson_url = ""
                                self._mark_pane_finished_round_unlocked(pane.account_id)
                                self._save_rotation_state()
                                healed += 1
        return healed

    def _mark_pane_finished_round_unlocked(self, account_id: str) -> bool:
        """Record a pane finishing its current lesson.
        If it was a straggler from the previous round, enqueue it for the active next round
        instead of marking it completed for the active round. Returns True if requeued."""
        if account_id in self._rotation_prev_round_ids:
            self._rotation_prev_round_ids.discard(account_id)
            if (
                self._rotation_active
                and account_id not in self._rotation_queue
                and account_id not in self._rotation_completed_ids
            ):
                self._rotation_queue.append(account_id)
            return True
        self._rotation_completed_ids.add(account_id)
        self._rotation_queue = [
            aid for aid in self._rotation_queue if aid != account_id
        ]
        self._lessons_completed_session += 1
        self._lesson_done_timestamps.append(time.time())
        pane = self._panes.get(account_id)
        acc_name = pane.account_name if pane is not None else account_id
        self.record_activity(
            "lesson_done",
            f"Hoàn thành 1 bài: {acc_name}",
            account_id=account_id,
            account_name=acc_name,
        )
        return False

    async def run_auto_rotation_step(
        self, now_mono: Optional[float] = None
    ) -> dict[str, Any]:
        now_pre = time.monotonic() if now_mono is None else float(now_mono)
        has_finished_open = any(
            p.initialized
            and p.lesson_timer.has_lesson
            and not p.lesson_timer.paused
            and p.lesson_timer.is_finished(now_mono=now_pre)
            for p in self._panes.values()
        )
        today_pre = self._local_date_str()
        has_pinned_new_day = any(
            self._is_pane_priority(p)
            and bool(p.daily_limit_date)
            and p.daily_limit_date != today_pre
            for p in self._panes.values()
        )
        if not self.auto_rotate_enabled or (
            not self._rotation_active
            and not self._rotation_queue
            and not has_finished_open
            and not has_pinned_new_day
        ):
            return {
                "rotated_out": 0,
                "rotated_in": 0,
                "active": False,
                "round": self._rotation_round,
                "course_index": self._rotation_course_index,
                "advanced_round": False,
                "advanced_course": False,
            }
        if self._course_lock.locked() or self._login_lock.locked():
            return {
                "rotated_out": 0,
                "rotated_in": 0,
                "active": self._rotation_active,
                "round": self._rotation_round,
                "course_index": self._rotation_course_index,
                "advanced_round": False,
                "advanced_course": False,
            }

        async with self._rotation_lock:
            self._prune_rotation_ids()
            now = time.monotonic() if now_mono is None else float(now_mono)
            today_str = self._local_date_str()
            if self._tick_daily_study_counters(now):
                self._save_rotation_state()
            rotated_out = 0
            rotated_in = 0
            advanced_round = False
            advanced_course = False

            # Phase 0: Self-heal crashed, expired-cookie, frozen, or untimed stuck tabs.
            await self._heal_stuck_open_tabs_unlocked(now)

            # Phase A: Deep-sleep tabs that finished their lesson + grace period.
            for pane in list(self._panes.values()):
                if not pane.initialized:
                    continue
                t = pane.lesson_timer
                req_grace = 0.0 if t.source == "ect_completed" else self.auto_rotate_finish_grace_sec
                if (
                    t.has_lesson
                    and not t.paused
                    and t.is_finished(now_mono=now)
                    and (now - t.finished_timestamp(now_mono=now)) >= req_grace
                ):
                    ok_s, mode_s = await pane.sleep_tab(
                        mode="deep", close_browser_if_idle=False
                    )
                    if ok_s and mode_s == "deep":
                        pane._daily_study_last_tick_mono = 0.0
                        fin_url = pane.last_url or pane.current_url
                        fin_lp = canonical_course_path(fin_url)
                        if fin_lp and is_lesson_slide_url(fin_url):
                            pane.completed_lesson_paths.add(fin_lp)
                        pane.resume_lesson_url = ""
                        rotated_out += 1
                        if self._is_pane_priority(pane):
                            if (
                                not self._is_pane_daily_limited_today(pane, today_str)
                                and not self._is_pane_all_courses_complete(pane)
                            ):
                                pane._advance_next_lesson_on_open = bool(
                                    self.auto_rotate_next_lesson
                                )
                                self._rotation_queue = [
                                    aid
                                    for aid in self._rotation_queue
                                    if aid != pane.account_id
                                ]
                                self._rotation_queue.append(pane.account_id)
                                self._rotation_completed_ids.discard(pane.account_id)
                                self._lessons_completed_session += 1
                                self._lesson_done_timestamps.append(time.time())
                                self._rotation_round_progressed = True
                                self._rotation_active = True
                                logger.info(
                                    "Priority OUT (tier=%d, requeued tail of tier): %s (daily_study=%ds)",
                                    self._pane_priority_rank(pane),
                                    pane.account_name,
                                    pane.daily_study_sec,
                                )
                            else:
                                pane._advance_next_lesson_on_open = False
                                self._rotation_queue = [
                                    aid
                                    for aid in self._rotation_queue
                                    if aid != pane.account_id
                                ]
                                self._mark_pane_finished_round_unlocked(pane.account_id)
                                logger.info(
                                    "Priority student %s finished for today (tier=%d, daily_study=%ds, limit_date=%s)",
                                    pane.account_name,
                                    self._pane_priority_rank(pane),
                                    pane.daily_study_sec,
                                    pane.daily_limit_date,
                                )
                                if not self._is_pinned_exclusive_active(today_str):
                                    # All priority students finished today — transition to remaining eligible students.
                                    others = [
                                        aid
                                        for aid in self._rotation_participants
                                        if aid in self._panes
                                        and not self._is_pane_priority(self._panes[aid])
                                        and not self._panes[aid].initialized
                                        and aid not in self._rotation_queue
                                        and self._is_course_eligible_pane(self._panes[aid])
                                        and not self._is_pane_daily_limited_today(
                                            self._panes[aid], today_str
                                        )
                                        and not self._is_pane_all_courses_complete(
                                            self._panes[aid]
                                        )
                                    ]
                                    if others:
                                        self._rotation_queue.extend(others)
                                        self._rotation_active = True
                                        self._rotation_finished_all = False
                        else:
                            requeued_prev = self._mark_pane_finished_round_unlocked(
                                pane.account_id
                            )
                            if requeued_prev:
                                logger.info(
                                    "Rotation OUT (prev round finished): %s -> queued for round %d",
                                    pane.account_name,
                                    self._rotation_round,
                                )
                            else:
                                logger.info(
                                    "Rotation OUT (finished): %s (completed=%d/%d)",
                                    pane.account_name,
                                    len(self._rotation_completed_ids),
                                    self._rotation_total,
                                )
                        if (
                            self.auto_sync_progress_on_startup
                            and not self._stop_event.is_set()
                            and pane.state_file.exists()
                        ):
                            self._spawn_aux_task(
                                self.sync_student_course_progress(pane.account_id),
                                name=f"EcoTekSyncPct_{pane.account_id}",
                            )
            if rotated_out > 0:
                self._save_rotation_state()

            if (
                self._browser_recycle_pending
                and self.open_tab_count() > 0
                and self._browser_recycle_reason == "ram_soft_drain"
            ):
                ram_now, ram_limit = detect_memory_limits()
                if ram_limit > 0 and ram_now <= int(ram_limit * 0.60):
                    self._browser_recycle_pending = False
                    self._browser_recycle_reason = ""
                    self._ram_relief_until_mono = 0.0
                    logger.info(
                        "Cancelled graceful Chromium recycle: RAM already recovered (%d/%d MB, open_tabs=%d)",
                        ram_now,
                        ram_limit,
                        self.open_tab_count(),
                    )

            if self._browser_recycle_pending and self.open_tab_count() == 0:
                ram_before, ram_limit = detect_memory_limits()
                await self.close_idle_browser(stop_playwright=True)
                self._browser_recycle_pending = False
                self._browser_recycle_reason = ""
                self._ram_relief_until_mono = 0.0
                ram_after, _ = detect_memory_limits()
                logger.info(
                    "Gracefully recycled Chromium at 0 open tabs (zero progress lost, ram=%d->%d/%d MB)",
                    ram_before,
                    ram_after,
                    ram_limit,
                )

            # Ensure active Tier 1 -> Tier 2 priority students stay at the front of the queue
            # in both hybrid fixed-slot mode (PC) and exclusive mode (Cloud / Render).
            self._rebalance_priority_queue_unlocked(today_str)
            pinned_exclusive_now = self._is_pinned_exclusive_active(today_str)

            # Phase B: Fill open tab slots up to max_open_tabs from rotation queue.
            rotated_in += await self._fill_rotation_slots_unlocked(now)

            # Phase B.5: Pipelined next-round fill — if current queue is empty and slots are free (< max_open_tabs),
            # immediately start Round N+1 for already-completed students so all max_open_tabs stay busy.
            if (
                self._rotation_active
                and self.auto_rotate_next_lesson
                and not pinned_exclusive_now
                and not self._browser_recycle_pending
                and not self._rotation_queue
                and 0 < self.open_tab_count() < self.max_open_tabs
                and self._rotation_completed_ids
                and self._rotation_round_progressed
            ):
                can_pipeline = True
                if (self.low_mem or self.pc_safe_mem) and self.open_tab_count() >= 2:
                    if time.monotonic() < self._ram_relief_until_mono:
                        can_pipeline = False
                    else:
                        ram_used, ram_limit = detect_memory_limits()
                        if self.is_ram_pressured(ram_used, ram_limit, hard=False):
                            can_pipeline = False
                if can_pipeline:
                    ready_next = [
                        aid
                        for aid in self._rotation_participants
                        if aid in self._rotation_completed_ids
                        and aid in self._panes
                        and not self._panes[aid].initialized
                        and self._is_course_eligible_pane(self._panes[aid])
                        and not self._is_pane_daily_limited_today(self._panes[aid], today_str)
                        and not self._is_pane_all_courses_complete(self._panes[aid])
                    ]
                    if ready_next:
                        still_open = {
                            p.account_id
                            for p in self._panes.values()
                            if p.initialized and not self._is_pane_priority(p)
                        }
                        self._rotation_prev_round_ids.update(still_open)
                        self._rotation_round += 1
                        self._rotation_action = "switch_lesson"
                        self._rotation_direction = "next"
                        self._rotation_target_url = ""
                        self._rotation_target_title = ""
                        self._rotation_queue = list(ready_next)
                        self._rotation_completed_ids = set()
                        self._rotation_retry_counts.clear()
                        self._rotation_total = len(self._rotation_participants)
                        self._rotation_round_progressed = False
                        advanced_round = True
                        logger.info(
                            "Rotation PIPELINE NEXT LESSON: round=%d, ready=%d, prev_round_open=%d",
                            self._rotation_round,
                            len(ready_next),
                            len(still_open),
                        )
                        self._save_rotation_state()
                        rotated_in += await self._fill_rotation_slots_unlocked(now)

            # Phase C: Advance to next lesson round, or next course, or stop cleanly.
            if (
                self._rotation_active
                and not pinned_exclusive_now
                and not self._rotation_queue
                and self.open_tab_count() == 0
                and now >= self._network_backoff_until_mono
                and self._network_outage_streak == 0
            ):
                if (
                    self.auto_rotate_next_lesson
                    and self._rotation_completed_ids
                    and self._rotation_round_progressed
                ):
                    next_participants = [
                        aid
                        for aid in self._rotation_participants
                        if aid in self._panes
                        and self._is_course_eligible_pane(self._panes[aid])
                        and not self._is_pane_daily_limited_today(self._panes[aid], today_str)
                        and not self._is_pane_all_courses_complete(self._panes[aid])
                    ]
                    if next_participants:
                        self._rotation_round += 1
                        self._rotation_action = "switch_lesson"
                        self._rotation_direction = "next"
                        self._rotation_target_url = ""
                        self._rotation_target_title = ""
                        self._rotation_queue = list(next_participants)
                        self._rotation_completed_ids = set()
                        self._rotation_prev_round_ids.clear()
                        self._rotation_retry_counts.clear()
                        self._rotation_total = len(next_participants)
                        self._rotation_round_progressed = False
                        advanced_round = True
                        logger.info(
                            "Rotation NEXT LESSON: round=%d, participants=%d",
                            self._rotation_round,
                            len(next_participants),
                        )
                        rotated_in += await self._fill_rotation_slots_unlocked(now)

                if not self._rotation_queue and self.open_tab_count() == 0:
                    adv_c, opened_c = await self._try_advance_next_course_unlocked(now)
                    if adv_c and opened_c > 0:
                        advanced_course = True
                        logger.info(
                            "Rotation NEXT COURSE: #%d %s",
                            self._rotation_course_index,
                            self._rotation_current_course_title
                            or self._rotation_current_course_url,
                        )
                        rotated_in += opened_c

                if (
                    not self._rotation_queue
                    and self.open_tab_count() == 0
                    and now >= self._network_backoff_until_mono
                    and self._network_outage_streak == 0
                ):
                    cur_cp = canonical_course_path(self._rotation_current_course_url)
                    if cur_cp:
                        self._mark_course_completed_if_eligible_unlocked(cur_cp)
                    self._rotation_active = False
                    logger.info("Rotation FINISHED ALL courses")
                    self.record_activity(
                        "round_done",
                        "Đã hoàn thành toàn bộ các môn học trong hàng đợi!",
                    )
                    self.alerts.notify(
                        "round_done",
                        "🏆 Tất cả học viên trong hàng đợi đã hoàn thành toàn bộ môn học!",
                        title="EcoTek • Hoàn tất học tự động",
                        level="success",
                    )
                    self._rotation_finished_all = bool(
                        self.auto_rotate_next_lesson
                        or self.auto_rotate_next_course
                    )
                    self._save_rotation_state()
                    if self.low_mem:
                        await self.close_idle_browser()

            return {
                "rotated_out": rotated_out,
                "rotated_in": rotated_in,
                "active": self._rotation_active,
                "round": self._rotation_round,
                "course_index": self._rotation_course_index,
                "advanced_round": advanced_round,
                "advanced_course": advanced_course,
            }

    def build_state(self) -> dict[str, Any]:
        self._sync_panes_from_store()
        self._prune_rotation_ids()
        today_str = self._local_date_str()
        ram_used, ram_limit = detect_memory_limits()
        ordered = self._ordered_accounts()
        queue_pos_map = {
            aid: i + 1 for i, aid in enumerate(self._rotation_queue)
        }
        accounts_out: list[dict[str, Any]] = []
        for idx, acc in enumerate(ordered, start=1):
            pane = self._panes.get(acc.id)
            is_init = bool(pane is not None and pane.initialized)
            has_timer = bool(pane is not None and is_init and pane.lesson_timer.has_lesson)
            rem_val = pane.lesson_timer.remaining_seconds() if has_timer else None
            is_paused = bool(pane is not None and has_timer and pane.lesson_timer.paused)
            is_finished = bool(
                pane is not None and has_timer and pane.lesson_timer.is_finished()
            )
            needs_attn = bool(
                pane is not None
                and has_timer
                and pane.lesson_timer.needs_attention(self.store.reminder_minutes)
            )
            countdown_mmss = pane.lesson_timer.format_mmss() if has_timer else "--:--"
            countdown_short = pane.lesson_timer.format_short() if has_timer else ""
            progress_pct = (
                int(round(pane.lesson_timer.progress_ratio() * 100)) if has_timer else 0
            )
            timer_note = pane.lesson_timer.status_note() if has_timer else ""
            has_saved_session = bool(pane is not None and pane.state_file.exists())
            is_bg_sleep = bool(pane is not None and is_init and pane.background_sleep)
            sleep_mode = (
                "background"
                if is_bg_sleep
                else ("deep" if (not is_init and has_saved_session) else "none")
            )
            is_logged = bool(pane is not None and pane.is_logged_in_session())
            q_pos = queue_pos_map.get(acc.id, 0)
            if q_pos > 0:
                rot_state = "queued"
            elif acc.id in self._rotation_completed_ids and not is_init:
                rot_state = "completed"
            elif self._rotation_active and is_init:
                rot_state = "running"
            else:
                rot_state = ""

            accounts_out.append(
                {
                    "id": acc.id,
                    "index": idx,
                    "name": acc.name,
                    "note": acc.note,
                    "cccd": acc.effective_cccd,
                    "zoom": acc.zoom,
                    "status": pane.status if pane is not None else "idle",
                    "login_status": pane.login_status if pane is not None else "",
                    "login_error": pane.login_error if pane is not None else "",
                    "page_title": pane.page_title if pane is not None else "",
                    "current_url": pane.current_url if pane is not None else self.default_url,
                    "muted": pane.muted if pane is not None else acc.muted,
                    "playing": False,
                    "initialized": is_init,
                    "sleeping": is_bg_sleep,
                    "sleep_mode": sleep_mode,
                    "logged_in": is_logged,
                    "has_saved_session": has_saved_session,
                    "can_go_back": pane.can_go_back if pane is not None else False,
                    "can_go_forward": pane.can_go_forward if pane is not None else False,
                    "elapsed_sec": int(rem_val) if rem_val is not None else 0,
                    "elapsed_text": countdown_short,
                    "elapsed_mmss": countdown_mmss,
                    "needs_attention": needs_attn,
                    "has_lesson_timer": has_timer,
                    "remaining_sec": rem_val,
                    "total_sec": pane.lesson_timer.total_sec if has_timer else 0,
                    "timer_paused": is_paused,
                    "timer_finished": is_finished,
                    "progress_pct": progress_pct,
                    "timer_note": timer_note,
                    "rotation_state": rot_state,
                    "queue_pos": q_pos,
                    "is_pinned": self._is_pane_pinned(pane) if pane is not None else False,
                    "is_secondary_priority": (
                        self._is_pane_secondary_priority(pane) if pane is not None else False
                    ),
                    "priority_tier": self._pane_priority_rank(pane) if pane is not None else 0,
                    "daily_study_sec": (
                        int(pane.daily_study_sec or 0)
                        if (
                            pane is not None
                            and not self._reset_pane_daily_if_new_day(pane, today_str)
                            and pane.daily_study_date == today_str
                        )
                        else (
                            int(pane.daily_study_sec or 0)
                            if (pane is not None and pane.daily_study_date == today_str)
                            else 0
                        )
                    ),
                    "daily_limit_reached": (
                        self._is_pane_daily_limited_today(pane, today_str)
                        if pane is not None
                        else False
                    ),
                    "completed_lessons_count": len(pane.completed_lesson_paths) if pane is not None else 0,
                    "completed_courses_count": len(pane.completed_course_paths) if pane is not None else 0,
                    "courses_total_count": (
                        sum(1 for c in pane.course_list.courses if is_course_channel_url(c.url))
                        if pane is not None
                        else 0
                    ),
                    "courses_completed_count": (
                        sum(
                            1
                            for c in pane.course_list.courses
                            if is_course_channel_url(c.url)
                            and (
                                c.is_100_complete()
                                or canonical_course_path(c.url) in pane.completed_course_paths
                            )
                        )
                        if pane is not None
                        else 0
                    ),
                    **(
                        pane.lesson_nav.to_dict()
                        if is_init and pane is not None
                        else LessonNavState().to_dict()
                    ),
                    **(
                        pane.course_list.to_dict()
                        if pane is not None
                        else CourseListState().to_dict()
                    ),
                }
            )

        return {
            "accounts": accounts_out,
            "active_account_id": self.store.active_account_id,
            "layout_mode": self.store.layout_mode,
            "reminder_minutes": self.store.reminder_minutes,
            "auto_sort_by_timer": self.store.auto_sort_by_timer,
            "auto_rotate": self.get_rotation_state(),
            "learning_checkpoint": self.export_learning_checkpoint(),
            "analytics": self.get_analytics(),
            "recent_activity": self.get_activity_log(limit=15),
            "server_info": {
                "mode": "cloud",
                "low_mem": self.low_mem,
                "pc_safe_mem": bool(self.pc_safe_mem),
                "open_tabs": self.open_tab_count(),
                "sleeping_tabs": sum(
                    1
                    for p in self._panes.values()
                    if p.initialized and p.background_sleep
                ),
                "max_open_tabs": self.max_open_tabs,
                "browser_recycle_pending": bool(self._browser_recycle_pending),
                "ram_used_mb": ram_used,
                "ram_limit_mb": ram_limit,
                "uptime_sec": int(time.monotonic() - self._started_mono),
                "remote_sync_enabled": bool(self.remote_sync.enabled),
                "remote_sync_backend": str(getattr(self.remote_sync, "backend", "")),
                "remote_sync_status": str(self.remote_sync.status),
                "remote_sync_last_at": int(self.remote_sync.last_sync_at),
                "remote_sync_error": str(self.remote_sync.last_error),
                "standby_mode": bool(self._standby_mode),
                "takeover_in_progress": bool(self._takeover_in_progress),
                "progress_sync": dict(self._progress_sync_state),
            },
        }

    # ------------------------------------------------------------------
    # Account & Browser Control Actions
    # ------------------------------------------------------------------
    async def activate_account(
        self, acc_id: str, wake: bool = True
    ) -> tuple[bool, str]:
        if self.store.get_account(acc_id) is None:
            return (False, "account_not_found")
        self.store.set_active_account(acc_id, save=True)
        pane = self._panes.get(acc_id)
        if pane is None:
            self._sync_panes_from_store()
            pane = self._panes.get(acc_id)
        if pane is None:
            return (False, "account_not_found")
        if pane.initialized and pane.background_sleep and not wake:
            return (True, "")
        return await pane.wake_tab()

    async def wake_account(self, acc_id: str) -> tuple[bool, str]:
        pane = self._panes.get(acc_id)
        if pane is None:
            self._sync_panes_from_store()
            pane = self._panes.get(acc_id)
        if pane is None:
            return (False, "account_not_found")
        return await pane.wake_tab()

    async def capture_frame(
        self, acc_id: str, max_w: int = 0, quality: int = 75
    ) -> tuple[Optional[bytes], Optional[str]]:
        pane = self._panes.get(acc_id)
        if pane is None:
            return (None, "account_not_found")
        if not pane.initialized:
            return (None, "not_initialized")
        if pane.background_sleep:
            return (None, "sleeping")
        return await pane.capture_jpeg(max_w=max_w, quality=quality)

    async def navigate_account(self, acc_id: str, action: str, url: str = "") -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        return await pane.navigate(action, url)

    async def dispatch_tap(self, acc_id: str, nx: float, ny: float) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        return await pane.dispatch_tap(nx, ny)

    async def dispatch_scroll(
        self, acc_id: str, nx: float, ny: float, delta_y: float
    ) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        return await pane.dispatch_scroll(nx, ny, delta_y)

    async def dispatch_text(self, acc_id: str, text: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        return await pane.dispatch_text(text)

    async def dispatch_key(self, acc_id: str, key_name: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        return await pane.dispatch_key(key_name)

    async def switch_lesson(
        self, acc_id: str, direction: str, apply_all: bool = False
    ) -> dict[str, Any]:
        norm = normalize_nav_direction(direction)
        target_id = str(acc_id or "").strip()
        want_all = bool(apply_all) or (not target_id or target_id.lower() == "all")
        if norm is None:
            return {
                "ok": False,
                "clicked": False,
                "apply_all": want_all,
                "switched_count": 0,
                "open_count": 0,
                "total_count": 0,
                "background_slept_count": 0,
                "deep_slept_count": 0,
                "waiting_slot_count": 0,
                "max_open_tabs": self.max_open_tabs,
                "skipped_count": 0,
                "reason": "invalid_direction",
                "label": "",
                "direction": "",
            }
        if want_all:
            async with self._course_lock:
                open_panes: list[CloudBrowserPane] = []
                saved_panes: list[CloudBrowserPane] = []
                seen_ids: set[str] = set()
                for acc in self.store.accounts:
                    p = self._panes.get(acc.id)
                    if p is None:
                        continue
                    seen_ids.add(acc.id)
                    if p.initialized:
                        open_panes.append(p)
                    elif self._is_course_eligible_pane(p):
                        saved_panes.append(p)
                for aid, p in self._panes.items():
                    if aid in seen_ids or p is None:
                        continue
                    if p.initialized:
                        open_panes.append(p)
                    elif self._is_course_eligible_pane(p):
                        saved_panes.append(p)

                open_panes.sort(
                    key=lambda p: 0 if p.account_id == self.store.active_account_id else 1
                )
                ordered_panes = open_panes + saved_panes
                if not ordered_panes:
                    summary = summarize_batch_lesson_switch([], norm, open_count=0)
                    summary["total_count"] = 0
                    summary["background_slept_count"] = 0
                    summary["deep_slept_count"] = 0
                    summary["waiting_slot_count"] = 0
                    summary["max_open_tabs"] = self.max_open_tabs
                    return summary

                run_panes = ordered_panes[: self.max_open_tabs]
                waiting_panes = ordered_panes[self.max_open_tabs :]
                results: list[dict] = []
                background_slept_count = 0

                for idx, pane in enumerate(run_panes):
                    has_more = idx < (len(run_panes) - 1)
                    was_init = pane.initialized
                    was_bg_sleep = bool(was_init and pane.background_sleep)
                    prev_url = pane.current_url

                    if not was_init:
                        ok_init, init_err = await pane.ensure_initialized(
                            initial_url=pane.last_url or None
                        )
                        if not ok_init:
                            results.append(
                                {
                                    "clicked": False,
                                    "reason": init_err or "not_initialized",
                                    "direction": norm,
                                    "label": "",
                                }
                            )
                            continue
                        prev_url = pane.current_url

                    try:
                        res = await pane.switch_lesson(norm)
                    except Exception:
                        res = {
                            "clicked": False,
                            "reason": "script_error",
                            "direction": norm,
                            "label": "",
                        }
                    results.append(res)
                    clicked = bool(res.get("clicked", False))
                    close_if_idle = (not has_more) and (not bool(self._batch_login_queue))

                    if clicked:
                        await pane._wait_after_lesson_switch(prev_url)
                        if (
                            pane.account_id != self.store.active_account_id
                            or was_bg_sleep
                        ):
                            ok_s, mode = await pane.sleep_tab(
                                mode="background", close_browser_if_idle=False
                            )
                            if ok_s and mode == "background":
                                background_slept_count += 1
                    else:
                        if not was_init:
                            await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=close_if_idle
                            )

                summary = summarize_batch_lesson_switch(
                    results, norm, open_count=len(run_panes)
                )
                if self.auto_rotate_enabled and summary.get("clicked") and (
                    waiting_panes or self.auto_rotate_next_lesson or self.auto_rotate_next_course
                ):
                    self._rotation_active = True
                    self._rotation_action = "switch_lesson"
                    self._rotation_direction = norm
                    self._rotation_target_url = ""
                    self._rotation_target_title = ""
                    self._rotation_participants = [p.account_id for p in ordered_panes]
                    self._rotation_queue = [p.account_id for p in waiting_panes]
                    self._rotation_completed_ids = set()
                    self._rotation_prev_round_ids.clear()
                    self._rotation_retry_counts.clear()
                    self._rotation_total = len(ordered_panes)
                    self._rotation_round = 1
                    self._rotation_round_progressed = True
                    self._rotation_finished_all = False
                    cur_c_url = ""
                    cur_c_title = ""
                    for p in run_panes:
                        if p.course_list.current_course_url and is_course_channel_url(
                            p.course_list.current_course_url
                        ):
                            cur_c_url = p.course_list.current_course_url
                            cur_c_title = p.course_list.current_course_title
                            break
                    if cur_c_url:
                        self._rotation_current_course_url = cur_c_url
                        self._rotation_current_course_title = cur_c_title
                        cp = canonical_course_path(cur_c_url)
                        if cp and cp not in self._rotation_visited_course_paths:
                            self._rotation_visited_course_paths.append(cp)
                        self._rotation_course_index = max(1, self._rotation_course_index)
                elif not self.auto_rotate_enabled:
                    self._rotation_active = False
                    self._rotation_queue = []
                    self._rotation_participants = []
                    self._rotation_visited_course_paths = []
                    self._rotation_course_index = 0
                    self._rotation_current_course_url = ""
                    self._rotation_current_course_title = ""
                    self._rotation_completed_ids = set()
                    self._rotation_total = 0
                    self._rotation_round = 0
                    self._rotation_finished_all = False

                summary["total_count"] = len(ordered_panes)
                summary["background_slept_count"] = background_slept_count
                summary["deep_slept_count"] = 0
                summary["waiting_slot_count"] = len(waiting_panes)
                summary["max_open_tabs"] = self.max_open_tabs
                summary["auto_rotate_active"] = self._rotation_active
                self._save_rotation_state()
                return summary

        pane = self._panes.get(target_id)
        if pane is None:
            return {
                "ok": False,
                "clicked": False,
                "apply_all": False,
                "switched_count": 0,
                "open_count": 0,
                "skipped_count": 0,
                "reason": "account_not_found",
                "label": "",
                "direction": norm,
            }
        res = await pane.switch_lesson(norm)
        clicked = bool(res.get("clicked", False))
        return {
            **res,
            "apply_all": False,
            "switched_count": 1 if clicked else 0,
            "open_count": 1,
            "skipped_count": 0 if clicked else 1,
        }

    def _is_course_eligible_pane(self, pane: CloudBrowserPane) -> bool:
        return bool(
            pane.initialized
            or pane.state_file.exists()
            or pane.login_status == "logged_in"
        )

    async def _deep_sleep_after_course(
        self,
        pane: CloudBrowserPane,
        close_browser_if_idle: bool = True,
        force_yield: bool = False,
    ) -> bool:
        if not pane.initialized:
            return False
        if pane.is_active_learning_session() and not force_yield:
            return False
        if (
            force_yield
            and pane.page is not None
            and not pane.page.is_closed()
            and hasattr(pane.page, "wait_for_load_state")
        ):
            try:
                await pane.page.wait_for_load_state("networkidle", timeout=2000)
            except Exception:
                pass
        ok_sleep, mode = await pane.sleep_tab(
            mode="deep", close_browser_if_idle=close_browser_if_idle
        )
        return bool(ok_sleep and mode == "deep")

    async def refresh_courses(self, acc_id: str) -> dict[str, Any]:
        target_id = str(acc_id or "").strip()
        if not target_id or target_id.lower() == "all":
            open_panes: list[CloudBrowserPane] = []
            seen_ids: set[str] = set()
            for acc in self.store.accounts:
                p = self._panes.get(acc.id)
                if p is not None and p.initialized:
                    open_panes.append(p)
                    seen_ids.add(acc.id)
            for aid, p in self._panes.items():
                if aid not in seen_ids and p is not None and p.initialized:
                    open_panes.append(p)
            if open_panes:
                raw_results = await asyncio.gather(
                    *(p.refresh_courses() for p in open_panes),
                    return_exceptions=True,
                )
                count = sum(
                    1 for res in raw_results if isinstance(res, dict) and res.get("ok")
                )
                return {"ok": True, "refreshed": count, "open_count": len(open_panes)}

            cand: Optional[CloudBrowserPane] = None
            active_pane = self._panes.get(self.store.active_account_id)
            if active_pane is not None and self._is_course_eligible_pane(active_pane):
                cand = active_pane
            else:
                for acc in self.store.accounts:
                    p = self._panes.get(acc.id)
                    if p is not None and self._is_course_eligible_pane(p):
                        cand = p
                        break
            if cand is None:
                return {"ok": True, "refreshed": 0, "open_count": 0}
            res = await cand.refresh_courses()
            slept = await self._deep_sleep_after_course(
                cand, close_browser_if_idle=not bool(self._batch_login_queue)
            )
            return {
                "ok": bool(res.get("ok")),
                "refreshed": 1 if res.get("ok") else 0,
                "open_count": 0,
                "deep_slept": slept,
            }

        pane = self._panes.get(target_id)
        if pane is None:
            return {"ok": False, "error": "account_not_found"}
        was_init = pane.initialized
        res = await pane.refresh_courses()
        if not was_init:
            await self._deep_sleep_after_course(
                pane, close_browser_if_idle=not bool(self._batch_login_queue)
            )
        res.setdefault("refreshed", 1 if res.get("ok") else 0)
        res.setdefault("open_count", 1 if pane.initialized else 0)
        return res

    async def fetch_course_lessons(
        self, acc_id: str, course_url: str
    ) -> dict[str, Any]:
        clean = normalize_course_url(course_url)
        if not clean:
            return {"ok": False, "error": "invalid_course_url", "lessons": []}
        target_id = str(acc_id or "").strip()
        cand: Optional[CloudBrowserPane] = None
        if not target_id or target_id.lower() == "all":
            clean_p = canonical_course_path(clean)
            for p in self._panes.values():
                m = p.course_list.find_matching_course(clean)
                if m is not None and m.lessons:
                    return {
                        "ok": True,
                        "logged_in": True,
                        "course_url": clean,
                        "first_lesson_url": m.first_lesson_url,
                        "lessons": [ls.to_dict() for ls in m.lessons],
                    }
            for acc in self.store.accounts:
                p = self._panes.get(acc.id)
                if p is not None and p.initialized:
                    cand = p
                    break
            if cand is None:
                active_p = self._panes.get(self.store.active_account_id)
                if active_p is not None and self._is_course_eligible_pane(active_p):
                    cand = active_p
                else:
                    for acc in self.store.accounts:
                        p = self._panes.get(acc.id)
                        if p is not None and self._is_course_eligible_pane(p):
                            cand = p
                            break
            if cand is None:
                return {"ok": False, "error": "no_eligible_account", "lessons": []}
        else:
            cand = self._panes.get(target_id)
            if cand is None:
                return {"ok": False, "error": "account_not_found", "lessons": []}

        was_init = cand.initialized
        res = await cand.fetch_course_lessons(clean)
        if res.get("ok") and res.get("lessons"):
            shared_clean = _strip_lesson_completion(res["lessons"])
            for p in self._panes.values():
                if p is not cand:
                    p.course_list.update_course_lessons(
                        clean,
                        shared_clean,
                        first_lesson_url=str(res.get("first_lesson_url") or ""),
                    )
        if not was_init:
            await self._deep_sleep_after_course(
                cand, close_browser_if_idle=not bool(self._batch_login_queue)
            )
        return res

    async def select_course(
        self,
        acc_id: str,
        url: str,
        title: str = "",
        apply_all: bool = False,
        enter_first_lesson: bool = True,
    ) -> dict[str, Any]:
        clean = normalize_course_url(url)
        if not clean:
            return {"ok": False, "error": "invalid_course_url"}
        target_id = str(acc_id or "").strip()
        want_all = bool(apply_all) or (target_id.lower() == "all")
        async with self._course_lock:
            if want_all:
                open_panes: list[CloudBrowserPane] = []
                saved_panes: list[CloudBrowserPane] = []
                seen_ids: set[str] = set()
                for acc in self.store.accounts:
                    p = self._panes.get(acc.id)
                    if p is None:
                        continue
                    seen_ids.add(acc.id)
                    if p.initialized:
                        open_panes.append(p)
                    elif self._is_course_eligible_pane(p):
                        saved_panes.append(p)
                for aid, p in self._panes.items():
                    if aid in seen_ids or p is None:
                        continue
                    if p.initialized:
                        open_panes.append(p)
                    elif self._is_course_eligible_pane(p):
                        saved_panes.append(p)

                open_panes.sort(
                    key=lambda p: 0 if p.account_id == self.store.active_account_id else 1
                )
                ordered_panes = open_panes + saved_panes
                if not ordered_panes:
                    return {
                        "ok": True,
                        "applied_count": 0,
                        "open_count": 0,
                        "total_count": 0,
                        "running_count": 0,
                        "background_slept_count": 0,
                        "deep_slept_count": 0,
                        "waiting_slot_count": 0,
                        "max_open_tabs": self.max_open_tabs,
                        "entered_lesson_count": 0,
                        "entered_lesson_title": "",
                        "enter_first_lesson": bool(enter_first_lesson),
                        "apply_all": True,
                        "url": clean,
                    }

                shared_lessons: list[dict] = []
                shared_first_url = ""
                if enter_first_lesson and is_course_channel_url(clean):
                    for p in ordered_panes:
                        m = p.course_list.find_matching_course(clean, title)
                        if m is not None and m.first_lesson_url:
                            shared_first_url = m.first_lesson_url
                            shared_lessons = _strip_lesson_completion(
                                [ls.to_dict() for ls in m.lessons]
                            )
                            break

                is_index = _is_courses_index_url(clean)
                target_cp = canonical_course_path(clean) if is_course_channel_url(clean) else ""
                target_lp = canonical_course_path(clean) if is_lesson_slide_url(clean) else ""
                first_lp = (
                    canonical_course_path(shared_first_url)
                    if enter_first_lesson and shared_first_url
                    else ""
                )
                already_done_panes: list[CloudBrowserPane] = []
                todo_panes: list[CloudBrowserPane] = []
                if not is_index:
                    for p in ordered_panes:
                        m_done = (
                            p.course_list.find_matching_course(clean, title)
                            if target_cp
                            else None
                        )
                        all_lessons_done = bool(
                            m_done is not None
                            and m_done.lessons
                            and m_done.next_uncompleted_lesson(p.completed_lesson_paths) is None
                        )
                        is_done = bool(
                            (target_cp and target_cp in p.completed_course_paths)
                            or (target_lp and target_lp in p.completed_lesson_paths)
                            or all_lessons_done
                        )
                        if is_done:
                            already_done_panes.append(p)
                        else:
                            todo_panes.append(p)
                else:
                    todo_panes = list(ordered_panes)

                run_panes = todo_panes[: self.max_open_tabs]
                waiting_panes = todo_panes[self.max_open_tabs :]
                failed_run_panes: list[CloudBrowserPane] = []
                applied_count = 0
                background_slept_count = 0
                entered_lesson_count = 0
                entered_lesson_title = ""
                for idx, pane in enumerate(run_panes):
                    match = pane.course_list.find_matching_course(clean, title)
                    target = match.url if match is not None else clean
                    eff_title = match.title if match is not None else title
                    if (
                        enter_first_lesson
                        and shared_lessons
                        and (match is None or canonical_course_path(match.url) == canonical_course_path(clean))
                    ):
                        pane.course_list.update_course_lessons(
                            target,
                            shared_lessons,
                            course_title=eff_title,
                            first_lesson_url=shared_first_url,
                        )
                    try:
                        ok = bool(
                            await pane.select_course(
                                target,
                                title=eff_title,
                                enter_first_lesson=bool(enter_first_lesson),
                            )
                        )
                    except Exception:
                        ok = False
                    if ok:
                        applied_count += 1
                        if (
                            pane.course_list.current_lesson_url
                            or is_lesson_slide_url(pane.current_url)
                            or is_lesson_slide_url(pane.last_url)
                        ):
                            entered_lesson_count += 1
                            if not entered_lesson_title and pane.course_list.current_lesson_title:
                                entered_lesson_title = pane.course_list.current_lesson_title
                        if (
                            enter_first_lesson
                            and not shared_first_url
                            and is_course_channel_url(target)
                        ):
                            m_after = pane.course_list.find_matching_course(target, eff_title)
                            if m_after is not None and m_after.first_lesson_url:
                                shared_first_url = m_after.first_lesson_url
                                shared_lessons = _strip_lesson_completion(
                                    [ls.to_dict() for ls in m_after.lessons]
                                )
                        if (
                            not is_index
                            and pane.account_id != self.store.active_account_id
                        ):
                            ok_bg, mode_bg = await pane.sleep_tab(
                                mode="background", close_browser_if_idle=False
                            )
                            if ok_bg and mode_bg == "background":
                                background_slept_count += 1
                    elif not is_index:
                        if pane.initialized:
                            await pane.sleep_tab(
                                mode="deep", close_browser_if_idle=False
                            )
                        failed_run_panes.append(pane)

                if not is_index and self.auto_rotate_enabled and (
                    waiting_panes
                    or failed_run_panes
                    or self.auto_rotate_next_lesson
                    or self.auto_rotate_next_course
                ):
                    self._user_paused_rotation = False
                    self._rotation_active = True
                    self._rotation_action = "select_course"
                    self._rotation_target_url = clean
                    self._rotation_target_title = title
                    self._rotation_enter_first_lesson = bool(enter_first_lesson)
                    self._rotation_shared_lessons = list(shared_lessons)
                    self._rotation_shared_first_url = shared_first_url
                    self._rotation_participants = [p.account_id for p in ordered_panes]
                    self._rotation_queue = [
                        p.account_id for p in waiting_panes + failed_run_panes
                    ]
                    self._rotation_completed_ids = {p.account_id for p in already_done_panes}
                    self._rotation_prev_round_ids.clear()
                    self._rotation_retry_counts.clear()
                    self._rotation_total = len(ordered_panes)
                    self._rotation_round = 1
                    self._rotation_round_progressed = True
                    self._rotation_finished_all = False
                    cur_c_url = clean if is_course_channel_url(clean) else ""
                    cur_c_title = title
                    if not cur_c_url:
                        for p in run_panes:
                            if p.course_list.current_course_url and is_course_channel_url(
                                p.course_list.current_course_url
                            ):
                                cur_c_url = p.course_list.current_course_url
                                cur_c_title = p.course_list.current_course_title or cur_c_title
                                break
                    self._rotation_current_course_url = cur_c_url
                    self._rotation_current_course_title = cur_c_title
                    cp = canonical_course_path(cur_c_url)
                    self._rotation_visited_course_paths = [cp] if cp else []
                    self._rotation_course_index = 1 if cp else 0
                elif is_index or not self.auto_rotate_enabled:
                    self._rotation_active = False
                    self._rotation_queue = []
                    self._rotation_participants = []
                    self._rotation_visited_course_paths = []
                    self._rotation_course_index = 0
                    self._rotation_current_course_url = ""
                    self._rotation_current_course_title = ""
                    self._rotation_completed_ids = set()
                    self._rotation_total = 0
                    self._rotation_round = 0
                    self._rotation_finished_all = False

                self._save_rotation_state()
                return {
                    "ok": True,
                    "applied_count": applied_count,
                    "open_count": len(run_panes),
                    "total_count": len(ordered_panes),
                    "running_count": applied_count,
                    "background_slept_count": background_slept_count,
                    "deep_slept_count": 0,
                    "waiting_slot_count": len(waiting_panes),
                    "max_open_tabs": self.max_open_tabs,
                    "auto_rotate_active": self._rotation_active,
                    "entered_lesson_count": entered_lesson_count,
                    "entered_lesson_title": entered_lesson_title,
                    "enter_first_lesson": bool(enter_first_lesson),
                    "apply_all": True,
                    "url": clean,
                }

            pane = self._panes.get(target_id)
            if pane is None:
                return {"ok": False, "error": "account_not_found"}
            was_bg_sleep = bool(pane.initialized and pane.background_sleep)
            match = pane.course_list.find_matching_course(clean, title)
            target = match.url if match is not None else clean
            eff_title = match.title if match is not None else title
            ok = await pane.select_course(
                target, title=eff_title, enter_first_lesson=bool(enter_first_lesson)
            )
            if (
                ok
                and not _is_courses_index_url(target)
                and was_bg_sleep
                and pane.account_id != self.store.active_account_id
            ):
                await pane.sleep_tab(mode="background", close_browser_if_idle=False)
            resp: dict[str, Any] = {
                "ok": ok,
                "applied_count": 1 if ok else 0,
                "open_count": 1 if pane.initialized else 0,
                "deep_slept": False,
                "background_slept": bool(pane.initialized and pane.background_sleep),
                "entered_lesson_url": pane.course_list.current_lesson_url,
                "entered_lesson_title": pane.course_list.current_lesson_title,
                "enter_first_lesson": bool(enter_first_lesson),
                "apply_all": False,
                "url": clean,
            }
            if not ok and pane.init_error in ("max_tabs_reached", "low_ram"):
                resp["error"] = pane.init_error
            return resp

    async def zoom_account(self, acc_id: str, delta: float) -> bool:
        acc = self.store.get_account(acc_id)
        pane = self._panes.get(acc_id)
        if acc is None or pane is None:
            return False
        acc.zoom = clamp_zoom(acc.zoom + float(delta))
        self.store.save()
        await pane.apply_zoom(acc.zoom)
        return True

    async def mute_account(self, acc_id: str, mode: str) -> bool:
        m = (mode or "toggle").lower().strip()
        if m == "mute_all":
            for acc in self.store.accounts:
                acc.muted = True
                p = self._panes.get(acc.id)
                if p is not None:
                    await p.apply_mute(True)
            self.store.save()
            return True
        if m == "solo":
            if self.store.get_account(acc_id) is None:
                return False
            for acc in self.store.accounts:
                target_mute = acc.id != acc_id
                acc.muted = target_mute
                p = self._panes.get(acc.id)
                if p is not None:
                    await p.apply_mute(target_mute)
            self.store.save()
            return True

        acc = self.store.get_account(acc_id)
        pane = self._panes.get(acc_id)
        if acc is None or pane is None:
            return False
        if m == "mute":
            acc.muted = True
        elif m == "unmute":
            acc.muted = False
        else:
            acc.muted = not acc.muted
        self.store.save()
        await pane.apply_mute(acc.muted)
        return True

    async def preload_all(self) -> dict[str, Any]:
        self._sync_panes_from_store()
        opened = 0
        stopped_at_limit = False
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if pane is None:
                continue
            if pane.initialized:
                continue
            ok, err = await pane.ensure_initialized(auto_sleep_idle=False)
            if ok:
                opened += 1
            elif err == "max_tabs_reached":
                stopped_at_limit = True
                break
        return {
            "ok": True,
            "opened": opened,
            "open_tabs": self.open_tab_count(),
            "max_open_tabs": self.max_open_tabs,
            "stopped_at_limit": stopped_at_limit,
        }

    async def reset_timer(self, acc_id: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None or not pane.initialized:
            return False
        pane.lesson_timer.clear()
        await pane._refresh_meta_and_timer()
        return True

    async def reset_all_timers(self) -> bool:
        for pane in list(self._panes.values()):
            if pane.initialized:
                pane.lesson_timer.clear()
                await pane._refresh_meta_and_timer()
        return True

    def set_reminder_minutes(self, minutes: int) -> bool:
        if minutes != 0 and not (1 <= int(minutes) <= 60):
            return False
        self.store.set_reminder_minutes(int(minutes), save=True)
        return True

    def set_auto_sort(self, enabled: bool) -> bool:
        self.store.set_auto_sort_by_timer(bool(enabled), save=True)
        return True

    # ------------------------------------------------------------------
    # Standalone Account CRUD & Batch CCCD Login
    # ------------------------------------------------------------------
    def queue_auto_login_accounts(
        self, account_ids: list[str], auto_start_learning: bool = True
    ) -> list[str]:
        queued: list[str] = []
        id_set = {str(aid) for aid in account_ids if aid}
        if not id_set:
            return queued
        self._batch_login_queue = [
            item for item in self._batch_login_queue if item[0] not in id_set
        ]
        for acc in self.store.accounts:
            if acc.id not in id_set:
                continue
            cccd = acc.effective_cccd
            if len(cccd) != 12:
                continue
            pane = self._panes.get(acc.id)
            if pane is not None:
                pane.login_status = "queued"
                pane.login_error = ""
            self._batch_login_retried.discard(acc.id)
            self._batch_login_queue.append((acc.id, cccd))
            queued.append(acc.id)
        if queued:
            if auto_start_learning and not self._rotation_active:
                self._user_paused_rotation = False
                self._pending_autopilot_after_login = True
            self._ensure_batch_login_worker()
        return queued

    def add_account(self, name: str, note: str = "") -> AccountItem:
        item = self.store.add_account(name, note)
        self._sync_panes_from_store()
        self.mark_remote_sync_dirty()
        return item

    def add_accounts_batch(self, lines: list[str]) -> list[AccountItem]:
        created = self.store.add_accounts_batch(lines)
        self._sync_panes_from_store()
        if created:
            self.mark_remote_sync_dirty()
        return created

    def update_account(self, acc_id: str, name: str, note: str) -> Optional[AccountItem]:
        item = self.store.update_account(acc_id, name, note)
        self._sync_panes_from_store()
        if item is not None:
            self.mark_remote_sync_dirty()
        return item

    async def delete_account(self, acc_id: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is not None:
            await pane.sleep_tab(mode="deep")
            pane._last_saved_storage_json = ""
            try:
                if pane.state_file.exists():
                    pane.state_file.unlink()
            except OSError:
                pass
        ok = self.store.delete_account(acc_id)
        self._rotation_participants = [
            aid for aid in self._rotation_participants if aid != acc_id
        ]
        self._rotation_queue = [aid for aid in self._rotation_queue if aid != acc_id]
        self._rotation_completed_ids.discard(acc_id)
        self._rotation_prev_round_ids.discard(acc_id)
        self._sync_panes_from_store()
        if ok:
            self.mark_remote_sync_dirty()
        return ok

    def move_account(self, acc_id: str, delta: int) -> bool:
        ok = self.store.move_account(acc_id, delta)
        if ok:
            self.mark_remote_sync_dirty()
        return ok

    async def sleep_account(
        self, acc_id: str, mode: str = "auto"
    ) -> tuple[bool, str]:
        pane = self._panes.get(acc_id)
        if pane is None:
            return (False, "")
        return await pane.sleep_tab(mode=mode)

    async def sleep_idle_accounts(self, mode: str = "auto") -> dict[str, int]:
        req_mode = (mode or "auto").strip().lower()
        if req_mode not in ("auto", "background", "deep"):
            req_mode = "auto"
        background_count = 0
        deep_count = 0
        for acc_id, pane in list(self._panes.items()):
            if acc_id == self.store.active_account_id:
                continue
            if not pane.initialized:
                continue
            if req_mode in ("auto", "background") and pane.background_sleep:
                continue
            ok, actual = await pane.sleep_tab(mode=req_mode)
            if ok:
                if actual == "background":
                    background_count += 1
                else:
                    deep_count += 1
        return {
            "slept_count": background_count + deep_count,
            "background_count": background_count,
            "deep_count": deep_count,
        }

    async def logout_account(self, acc_id: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        ok = await pane.logout_tab()
        self._rotation_participants = [
            aid for aid in self._rotation_participants if aid != acc_id
        ]
        self._rotation_queue = [aid for aid in self._rotation_queue if aid != acc_id]
        self._rotation_completed_ids.discard(acc_id)
        if ok:
            self.mark_remote_sync_dirty()
        return ok

    async def login_account(self, acc_id: str, cccd: str = "") -> tuple[bool, str]:
        acc = self.store.get_account(acc_id)
        pane = self._panes.get(acc_id)
        if acc is None or pane is None:
            return (False, "account_not_found")
        digits = "".join(ch for ch in str(cccd or acc.effective_cccd) if ch.isdigit())
        if len(digits) != 12:
            return (False, "invalid_cccd")
        acc.cccd = digits
        if not acc.note:
            acc.note = digits
        self.store.save()
        pane.sync_metadata(acc)
        self.mark_remote_sync_dirty()
        self._batch_login_queue = [
            item for item in self._batch_login_queue if item[0] != acc_id
        ]
        async with self._login_lock:
            status = await pane.start_auto_login(digits)
            if (
                status == "logged_in"
                and pane.initialized
                and not pane.is_active_learning_session()
            ):
                await pane.sleep_tab(
                    mode="deep", close_browser_if_idle=not bool(self._batch_login_queue)
                )
        return (status in ("logged_in", "logging_in"), status)

    async def auto_pilot_start_if_idle(self) -> dict[str, Any]:
        if self._rotation_active or self._rotation_queue:
            return await self.run_auto_rotation_step()
        eligible = [
            self._panes[acc.id]
            for acc in self.store.accounts
            if acc.id in self._panes and self._is_course_eligible_pane(self._panes[acc.id])
        ]
        if not eligible:
            return {"ok": False, "reason": "no_eligible_accounts"}

        # Priority 1: Resume any students who already have an interrupted lesson URL.
        resume_panes = [
            p
            for p in eligible
            if p.resume_lesson_url
            and is_lesson_slide_url(p.resume_lesson_url)
            and canonical_course_path(p.resume_lesson_url) not in p.completed_lesson_paths
        ]
        if resume_panes:
            self._user_paused_rotation = False
            self._rotation_active = True
            self._rotation_action = "resume"
            self._rotation_participants = [p.account_id for p in eligible]
            ordered_q = [p.account_id for p in resume_panes if not p.initialized]
            for p in eligible:
                if not p.initialized and p.account_id not in ordered_q:
                    ordered_q.append(p.account_id)
            self._rotation_queue = ordered_q
            self._rotation_total = len(eligible)
            self._rotation_round = max(1, self._rotation_round)
            self._rotation_round_progressed = True
            self._rotation_finished_all = False
            self._save_rotation_state()
            return await self.run_auto_rotation_step()

        # Priority 2: Discover courses & lessons, prioritize in-progress course, skip completed lessons.
        has_catalog = any(bool(p.course_list.courses) for p in eligible)
        if not has_catalog:
            try:
                await self.refresh_courses(eligible[0].account_id)
            except Exception:
                pass
        nxt = self._pick_next_course_for_rotation([p.account_id for p in eligible])
        if nxt is None:
            return {"ok": True, "finished_all": True}
        if not nxt.get("lessons"):
            try:
                await self.fetch_course_lessons(eligible[0].account_id, nxt["url"])
            except Exception:
                pass
        return await self.select_course(
            "all",
            nxt["url"],
            title=nxt["title"],
            apply_all=True,
            enter_first_lesson=True,
        )

    async def auto_resume_if_needed(self) -> dict[str, Any]:
        if self._user_paused_rotation:
            return {"ok": True, "action": "user_paused"}
        if self._rotation_active or self._batch_login_queue:
            return {"ok": True, "action": "already_running"}

        queued_login: list[str] = []
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if pane is None:
                continue
            digits = "".join(ch for ch in str(acc.effective_cccd or "") if ch.isdigit())
            if (
                len(digits) == 12
                and not pane.initialized
                and not pane.state_file.exists()
                and pane.login_status not in ("logged_in", "queued", "logging_in", "captcha")
            ):
                pane.login_status = "queued"
                pane.login_error = ""
                self._batch_login_retried.discard(acc.id)
                self._batch_login_queue.append((acc.id, digits))
                queued_login.append(acc.id)

        if queued_login:
            self._pending_autopilot_after_login = True
            self._ensure_batch_login_worker()
            return {"ok": True, "action": "queued_login", "count": len(queued_login)}

        if self.auto_rotate_enabled and not self._rotation_finished_all:
            res = await self.auto_pilot_start_if_idle()
            return {"ok": True, "action": "resumed_learning", "detail": res}

        return {"ok": True, "action": "idle"}

    async def apply_cccd_batch(
        self,
        entries: list[tuple[str, str]],
        remove_empty_placeholders: bool = False,
        move_to_front: bool = True,
        auto_login: bool = True,
        auto_start_learning: bool = False,
    ) -> dict[str, Any]:
        # Clean up any removed placeholder session files.
        before_ids = {acc.id for acc in self.store.accounts}
        batch_accounts, removed_ids = self.store.sync_batch_cccd_accounts(
            entries=entries,
            remove_empty_placeholders=remove_empty_placeholders,
            move_to_front=move_to_front,
        )
        for rid in removed_ids:
            pane = self._panes.get(rid)
            if pane is not None:
                await pane.sleep_tab(mode="deep")
                pane._last_saved_storage_json = ""
                try:
                    if pane.state_file.exists():
                        pane.state_file.unlink()
                except OSError:
                    pass
        self._sync_panes_from_store()
        if batch_accounts or removed_ids:
            self.mark_remote_sync_dirty()

        queued_ids: list[str] = []
        if auto_login and batch_accounts:
            batch_id_set = {acc.id for acc in batch_accounts}
            self._batch_login_queue = [
                item for item in self._batch_login_queue if item[0] not in batch_id_set
            ]
            for acc in batch_accounts:
                cccd = acc.effective_cccd
                if len(cccd) != 12:
                    continue
                pane = self._panes.get(acc.id)
                if pane is not None:
                    pane.login_status = "queued"
                    pane.login_error = ""
                self._batch_login_retried.discard(acc.id)
                self._batch_login_queue.append((acc.id, cccd))
                queued_ids.append(acc.id)
            if queued_ids:
                if auto_start_learning:
                    self._user_paused_rotation = False
                    self._pending_autopilot_after_login = True
                self._ensure_batch_login_worker()

        return {
            "ok": True,
            "applied_count": len(batch_accounts),
            "removed_ids": removed_ids,
            "queued_login_ids": queued_ids,
            "new_ids": [acc.id for acc in batch_accounts if acc.id not in before_ids],
        }
