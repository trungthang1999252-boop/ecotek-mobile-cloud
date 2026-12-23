"""Isolated single-account browser pane wrapping WebView2 and a compact header bar."""

from __future__ import annotations

import json
import logging
import time
from typing import Callable, Optional

from src.config_store import DEFAULT_URL, LOGIN_URL, AccountItem, clamp_zoom
from src.lesson_timer import (
    LESSON_TIMER_PROBE_JS,
    LessonTimerState,
    parse_probe_result,
)
from src.scroll_pin import (
    SCROLL_PIN_CAPTURE_JS,
    SCROLL_PIN_OBSERVER_JS,
    ScrollPinState,
    build_scroll_restore_js,
    is_lesson_url,
)
from src.webview_env import (
    Action,
    Color,
    ContentAlignment,
    CoreWebView2CapturePreviewImageFormat,
    Font,
    FontStyle,
    MemoryStream,
    Padding,
    Point,
    Size,
    String,
    Task,
    TaskScheduler,
    WebView2,
    WinForms,
    create_creation_properties,
    set_double_buffered,
)

logger = logging.getLogger(__name__)

_HEADER_ACTIVE = Color.FromArgb(255, 29, 78, 216)      # #1D4ED8
_HEADER_INACTIVE = Color.FromArgb(255, 30, 41, 59)     # #1E293B
_BTN_HOVER_ACTIVE = Color.FromArgb(255, 37, 99, 235)
_BTN_HOVER_INACTIVE = Color.FromArgb(255, 51, 65, 85)
_ACCENT_BTN_ACTIVE = Color.FromArgb(255, 59, 130, 246)     # #3B82F6
_ACCENT_BTN_INACTIVE = Color.FromArgb(255, 37, 99, 235)    # #2563EB
_ACCENT_BTN_HOVER = Color.FromArgb(255, 96, 165, 250)      # #60A5FA
_PANE_BG = Color.FromArgb(255, 15, 23, 42)             # #0F172A
_BORDER_ACTIVE = Color.FromArgb(255, 59, 130, 246)     # #3B82F6
_BORDER_INACTIVE = Color.FromArgb(255, 30, 41, 59)     # #1E293B
_TEXT_LIGHT = Color.FromArgb(255, 248, 250, 252)
_TEXT_SUB = Color.FromArgb(255, 203, 213, 225)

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
button:not([disabled]):hover,
[role="button"]:not([aria-disabled="true"]):hover,
a:hover,
.btn:hover,
.page-link:hover,
.nav-link:hover,
[role="tab"]:hover,
input[type="button"]:hover,
input[type="submit"]:hover {
  outline: 3px solid #38BDF8 !important;
  outline-offset: 2px !important;
  box-shadow: 0 0 0 4px rgba(56, 189, 248, 0.35) !important;
}
::-webkit-scrollbar {
  width: 14px !important;
  height: 14px !important;
}
::-webkit-scrollbar-thumb {
  background: rgba(148, 163, 184, 0.65) !important;
  border-radius: 7px !important;
}
"""


class AccountPane(WinForms.Panel):
    """WinForms control hosting one isolated WebView2 session for an AccountItem."""

    def __init__(
        self,
        account: AccountItem,
        index_1based: int,
        profiles_root: str,
        initial_zoom: float = 1.0,
        on_activate: Optional[Callable[[str], None]] = None,
        on_state_change: Optional[Callable[[str], None]] = None,
        on_expand: Optional[Callable[[str], None]] = None,
        on_zoom_delta: Optional[Callable[[str, float], None]] = None,
        on_shortcut: Optional[Callable[[WinForms.KeyEventArgs], None]] = None,
        on_initialized: Optional[Callable[[str], None]] = None,
    ) -> None:
        super().__init__()
        self.account_id = account.id
        self.account_name = account.name
        self.account_note = account.note
        self.profile_name = account.profile_name
        self.index_1based = index_1based
        self.profiles_root = profiles_root

        self._on_activate = on_activate
        self._on_state_change = on_state_change
        self._on_expand = on_expand
        self._on_zoom_delta = on_zoom_delta
        self._on_shortcut = on_shortcut
        self._on_initialized = on_initialized

        self._init_started = False
        self._initialized = False
        self._init_error: str = ""
        self._muted = bool(account.muted)
        self._target_zoom = clamp_zoom(initial_zoom)
        self._active = False
        self._disposing_cleanly = False
        self._pane_role: str = "grid"
        self._web_button_boost: bool = False
        self._keep_handlers: list = []

        self.page_title: str = ""
        self.current_url: str = DEFAULT_URL
        self.status: str = "idle"  # idle | loading | ready | error
        self.is_playing_audio: bool = False
        self.can_go_back: bool = False
        self.can_go_forward: bool = False
        self.profile_path: str = ""
        self.last_activity_ts: float = time.monotonic()
        self._last_url: str = DEFAULT_URL
        self._last_title: str = ""
        self._reminder_minutes: int = 5
        self.lesson_timer = LessonTimerState()
        self._timer_sync_in_flight: bool = False
        self._fast_timer_sync_ticks: int = 0
        self.scroll_pin = ScrollPinState()
        self._pin_scroll_enabled: bool = True
        self._scroll_restore_until_mono: float = 0.0
        self._scroll_capture_in_flight: bool = False
        self._initial_nav_url: str = DEFAULT_URL
        self._pending_login_cccd: str = ""
        self._login_attempts: int = 0
        self.login_status: str = ""

        # Panel shell (1px frame using Padding for crisp active border).
        self.BackColor = _BORDER_INACTIVE
        self.Padding = Padding(1)
        set_double_buffered(self)

        # Compact header bar (shown in grid/focus modes, hidden in 1x1 mode).
        self.header_panel = WinForms.Panel()
        self.header_panel.Dock = WinForms.DockStyle.Top
        self.header_panel.Height = 36
        self.header_panel.BackColor = _HEADER_INACTIVE
        self.header_panel.Cursor = WinForms.Cursors.Hand
        set_double_buffered(self.header_panel)

        self.btn_panel = WinForms.FlowLayoutPanel()
        self.btn_panel.Dock = WinForms.DockStyle.Right
        self.btn_panel.AutoSize = True
        self.btn_panel.AutoSizeMode = WinForms.AutoSizeMode.GrowAndShrink
        self.btn_panel.WrapContents = False
        self.btn_panel.FlowDirection = WinForms.FlowDirection.LeftToRight
        self.btn_panel.Padding = Padding(0, 3, 3, 3)
        self.btn_panel.Margin = Padding(0)
        self.btn_panel.BackColor = _HEADER_INACTIVE

        self.btn_back = self._make_mini_btn("←", "Quay lại", self._handle_back_click, width=34)
        self.btn_fwd = self._make_mini_btn("→", "Tiến tới", self._handle_fwd_click, width=34)
        self.btn_reload = self._make_mini_btn("↻", "Tải lại", self._handle_reload_click, width=34)
        self.btn_home = self._make_mini_btn("🏠", "Trang chủ EcoTek", self._handle_home_click, width=34)
        self.btn_mute = self._make_mini_btn("🔊", "Tắt/Bật tiếng", self._handle_mute_click, width=36)
        self.btn_reset_timer = self._make_mini_btn(
            "↺", "Đồng bộ giờ bài học", self._handle_reset_timer_click, width=34
        )
        self.btn_zoom_out = self._make_mini_btn(
            "−", "Thu nhỏ", self._handle_zoom_out_click, width=32, bold=True
        )
        self.btn_zoom_in = self._make_mini_btn(
            "+", "Phóng to chữ", self._handle_zoom_in_click, width=32, bold=True
        )
        self.btn_more = self._make_mini_btn(
            "⋯", "Thêm thao tác cho ô này", self._handle_more_click, width=36, bold=True
        )
        self.btn_promote = self._make_mini_btn(
            "↖",
            "Đưa ô này lên khung chính to",
            self._handle_promote_click,
            width=40,
            bold=True,
            accent=True,
        )
        self.btn_expand = self._make_mini_btn(
            "⤢",
            "Phóng to ô này để bấm dễ (hoặc bấm đúp tiêu đề) • Esc để về lưới",
            self._handle_expand_click,
            width=44,
            bold=True,
            accent=True,
        )

        self._mini_buttons = [
            self.btn_back,
            self.btn_fwd,
            self.btn_reload,
            self.btn_home,
            self.btn_mute,
            self.btn_reset_timer,
            self.btn_zoom_out,
            self.btn_zoom_in,
            self.btn_more,
            self.btn_promote,
            self.btn_expand,
        ]
        for btn in self._mini_buttons:
            self.btn_panel.Controls.Add(btn)

        self.more_menu = WinForms.ContextMenuStrip()
        self._add_more_menu_item("← Quay lại", self._handle_back_click)
        self._add_more_menu_item("→ Tiến tới", self._handle_fwd_click)
        self._add_more_menu_item("↻ Tải lại trang", self._handle_reload_click)
        self._add_more_menu_item("🏠 Về trang chủ EcoTek", self._handle_home_click)
        self.more_menu.Items.Add(WinForms.ToolStripSeparator())
        self._add_more_menu_item("↻ Đồng bộ giờ bài học", self._handle_reset_timer_click)
        self._add_more_menu_item("📌 Bỏ ghim vị trí cuộn ô này", self._handle_clear_pin_click)
        self._add_more_menu_item("🔍 Phóng to chữ (+10%)", self._handle_zoom_in_click)
        self._add_more_menu_item("🔍 Thu nhỏ chữ (−10%)", self._handle_zoom_out_click)
        self.more_menu.Items.Add(WinForms.ToolStripSeparator())
        self._add_more_menu_item("⤢ Phóng to toàn khung 1×1", self._handle_expand_click)

        self.lbl_title = WinForms.Label()
        self.lbl_title.Dock = WinForms.DockStyle.Fill
        self.lbl_title.ForeColor = _TEXT_LIGHT
        self.lbl_title.BackColor = _HEADER_INACTIVE
        self.lbl_title.Font = Font("Segoe UI", 9.0, FontStyle.Bold)
        self.lbl_title.TextAlign = ContentAlignment.MiddleLeft
        self.lbl_title.AutoEllipsis = True
        self.lbl_title.Padding = Padding(8, 0, 4, 0)
        self.lbl_title.Cursor = WinForms.Cursors.Hand

        self.header_panel.Controls.Add(self.lbl_title)
        self.header_panel.Controls.Add(self.btn_panel)

        # Keep strong references to header click and double-click delegates.
        self._header_click_handler = lambda s, e: self._notify_activate()
        self._header_dblclick_handler = self._handle_header_double_click
        self._header_resize_handler = lambda s, e: self.update_header_density()
        self.header_panel.Click += self._header_click_handler
        self.lbl_title.Click += self._header_click_handler
        self.header_panel.MouseDoubleClick += self._header_dblclick_handler
        self.lbl_title.MouseDoubleClick += self._header_dblclick_handler
        self.Resize += self._header_resize_handler

        # Error fallback overlay (hidden unless WebView2 init fails).
        self.lbl_error = WinForms.Label()
        self.lbl_error.Dock = WinForms.DockStyle.Fill
        self.lbl_error.BackColor = _PANE_BG
        self.lbl_error.ForeColor = Color.FromArgb(255, 252, 165, 165)
        self.lbl_error.Font = Font("Segoe UI", 10.0)
        self.lbl_error.TextAlign = ContentAlignment.MiddleCenter
        self.lbl_error.Padding = Padding(24)
        self.lbl_error.Visible = False

        # WebView2 host control.
        self.webview = WebView2()
        self.webview.Dock = WinForms.DockStyle.Fill
        self.webview.DefaultBackgroundColor = _PANE_BG
        self.webview.CreationProperties = create_creation_properties(
            profiles_root, self.profile_name
        )

        # Store strong references to WebView2 control event handlers.
        self._init_completed_handler = self._on_init_completed
        self._wv_focus_handler = lambda s, e: self._notify_activate()
        self._wv_click_handler = lambda s, e: self._notify_activate()
        self._wv_keydown_handler = self._on_webview_keydown

        self.webview.CoreWebView2InitializationCompleted += self._init_completed_handler
        self.webview.GotFocus += self._wv_focus_handler
        self.webview.Click += self._wv_click_handler
        self.webview.KeyDown += self._wv_keydown_handler

        # CoreWebView2 handlers (kept as instance attributes to prevent GC).
        self._title_changed_handler = self._on_title_changed
        self._source_changed_handler = self._on_source_changed
        self._history_changed_handler = self._on_history_changed
        self._audio_changed_handler = self._on_audio_changed
        self._muted_changed_handler = self._on_muted_changed
        self._new_window_handler = self._on_new_window_requested
        self._nav_starting_handler = self._on_navigation_starting
        self._nav_completed_handler = self._on_navigation_completed
        self._pending_async_refs: list = []
        try:
            self._ui_scheduler = TaskScheduler.FromCurrentSynchronizationContext()
        except Exception:
            self._ui_scheduler = None

        # WinForms dock order: Fill added first, Top added second (at higher z-index?
        # In WinForms Docking uses reverse Controls order — Fill must be brought to front!).
        self.Controls.Add(self.webview)
        self.Controls.Add(self.lbl_error)
        self.Controls.Add(self.header_panel)
        self.webview.BringToFront()
        self.lbl_error.BringToFront()
        self.lbl_error.Visible = False

        self._refresh_header_text()
        self._refresh_mute_button()
        self.update_header_density()

    def _make_mini_btn(
        self,
        text: str,
        tooltip: str,
        handler: Callable[[object, object], None],
        width: int = 34,
        bold: bool = False,
        accent: bool = False,
    ) -> WinForms.Button:
        btn = WinForms.Button()
        btn.Text = text
        btn.Size = Size(width, 30)
        btn.Margin = Padding(2, 0, 2, 0)
        btn.FlatStyle = WinForms.FlatStyle.Flat
        btn.FlatAppearance.BorderSize = 0
        btn.FlatAppearance.MouseOverBackColor = (
            _ACCENT_BTN_HOVER if accent else _BTN_HOVER_INACTIVE
        )
        btn.BackColor = _ACCENT_BTN_INACTIVE if accent else _HEADER_INACTIVE
        btn.ForeColor = Color.White if accent else _TEXT_LIGHT
        btn.Font = Font("Segoe UI", 9.5, FontStyle.Bold if bold else FontStyle.Regular)
        btn.TextAlign = ContentAlignment.MiddleCenter
        btn.TabStop = False
        btn.Cursor = WinForms.Cursors.Hand
        btn.Click += handler
        self._keep_handlers.append(handler)
        setattr(btn, "_tooltip_text", tooltip)
        setattr(btn, "_is_accent", accent)
        return btn

    def _add_more_menu_item(
        self, text: str, handler: Callable[[object, object], None]
    ) -> None:
        item = WinForms.ToolStripMenuItem(text)
        item.Click += handler
        self._keep_handlers.append(handler)
        self.more_menu.Items.Add(item)

    def attach_tooltip(self, tool_tip: WinForms.ToolTip) -> None:
        for btn in self._mini_buttons:
            tip = getattr(btn, "_tooltip_text", "")
            if tip:
                tool_tip.SetToolTip(btn, tip)

    # ------------------------------------------------------------------
    # Mini button handlers
    # ------------------------------------------------------------------
    def _notify_activate_unless_side(self) -> None:
        if self._pane_role != "focus_side":
            self._notify_activate()

    def _handle_header_double_click(self, sender, args) -> None:
        try:
            if args is not None and args.Button != WinForms.MouseButtons.Left:
                return
        except Exception:
            pass
        self._handle_expand_click(sender, args)

    def _handle_back_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        self.go_back()

    def _handle_fwd_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        self.go_forward()

    def _handle_reload_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        self.reload()

    def _handle_home_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        self.go_home()

    def _handle_mute_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        self.toggle_mute()

    def _handle_reset_timer_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        self.reset_activity_timer()
        self._notify_state_change()

    def _handle_zoom_out_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        if self._on_zoom_delta is not None:
            self._on_zoom_delta(self.account_id, -0.1)
        else:
            self.set_zoom(self._target_zoom - 0.1)

    def _handle_zoom_in_click(self, sender, args) -> None:
        self._notify_activate_unless_side()
        if self._on_zoom_delta is not None:
            self._on_zoom_delta(self.account_id, 0.1)
        else:
            self.set_zoom(self._target_zoom + 0.1)

    def _handle_more_click(self, sender, args) -> None:
        if not self.IsDisposed:
            self.more_menu.Show(self.btn_more, Point(0, self.btn_more.Height))

    def _handle_promote_click(self, sender, args) -> None:
        self._notify_activate()

    def _handle_expand_click(self, sender, args) -> None:
        self._notify_activate()
        if self._on_expand is not None:
            self._on_expand(self.account_id)

    # ------------------------------------------------------------------
    # Lifecycle & Initialization
    # ------------------------------------------------------------------
    @property
    def is_initialized(self) -> bool:
        return self._initialized

    @property
    def init_error(self) -> str:
        return self._init_error

    @property
    def is_muted(self) -> bool:
        return self._muted

    def ensure_initialized(self) -> None:
        """Lazily initialize CoreWebView2 only after pane is visible."""
        if (
            self._disposing_cleanly
            or self.IsDisposed
            or self._init_started
            or self._initialized
            or not self.Visible
        ):
            return
        self._init_started = True
        self.status = "loading"
        self._notify_state_change()
        try:
            self.webview.EnsureCoreWebView2Async(None)
        except Exception as exc:
            self._init_started = False
            self._init_error = str(exc)
            self.status = "error"
            logger.exception("Failed calling EnsureCoreWebView2Async for %s", self.profile_name)
            self._show_error(f"Không khởi tạo được trình duyệt cho {self.account_name}:\n{exc}")
            self._notify_state_change()

    def _on_init_completed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        if not args.IsSuccess:
            err = args.InitializationException
            msg = str(err) if err is not None else "Lỗi khởi tạo WebView2 không xác định."
            self._init_error = msg
            self.status = "error"
            logger.error("CoreWebView2 init failed for %s: %s", self.profile_name, msg)
            self._show_error(
                f"Không khởi tạo được phiên '{self.account_name}' ({self.profile_name}).\n\n{msg}"
            )
            self._notify_state_change()
            return

        core = self.webview.CoreWebView2
        if core is None:
            self._init_error = "CoreWebView2 is None after initialization."
            self.status = "error"
            self._notify_state_change()
            return

        try:
            self.profile_path = str(core.Profile.ProfilePath or "")
        except Exception:
            self.profile_path = ""

        try:
            settings = core.Settings
            settings.AreDefaultContextMenusEnabled = True
            settings.AreDevToolsEnabled = True
            settings.IsStatusBarEnabled = False
            settings.IsZoomControlEnabled = True
        except Exception as exc:
            logger.warning("Failed configuring CoreWebView2 settings: %s", exc)

        core.DocumentTitleChanged += self._title_changed_handler
        core.SourceChanged += self._source_changed_handler
        core.HistoryChanged += self._history_changed_handler
        core.IsDocumentPlayingAudioChanged += self._audio_changed_handler
        core.IsMutedChanged += self._muted_changed_handler
        core.NewWindowRequested += self._new_window_handler
        core.NavigationStarting += self._nav_starting_handler
        core.NavigationCompleted += self._nav_completed_handler

        self._initialized = True
        self._init_error = ""
        self.lbl_error.Visible = False
        self.last_activity_ts = time.monotonic()

        self.set_muted(self._muted)
        self.set_zoom(self._target_zoom)

        try:
            core.Navigate(self._initial_nav_url or DEFAULT_URL)
        except Exception as exc:
            logger.exception("Initial navigation failed for %s", self.profile_name)
            self._init_error = str(exc)
            self.status = "error"

        logger.info(
            "Initialized WebView2 profile=%s path=%s",
            self.profile_name,
            self.profile_path,
        )
        self._notify_state_change()
        if self._on_initialized is not None and not self._disposing_cleanly:
            self._on_initialized(self.account_id)

    def _show_error(self, message: str) -> None:
        if self.IsDisposed:
            return
        self.lbl_error.Text = message
        self.lbl_error.Visible = True
        self.lbl_error.BringToFront()

    # ------------------------------------------------------------------
    # CoreWebView2 event handlers
    # ------------------------------------------------------------------
    def _on_title_changed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            new_title = str(sender.DocumentTitle or "").strip()
            self.page_title = new_title
            if new_title and new_title != self._last_title:
                self._last_title = new_title
                self.last_activity_ts = time.monotonic()
        except Exception:
            pass
        self._refresh_header_text()
        self._notify_state_change()
        if self._web_button_boost:
            self._apply_web_button_boost()

    def _on_source_changed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        url_changed = False
        try:
            new_url = str(sender.Source or DEFAULT_URL)
            self.current_url = new_url
            if new_url and new_url != self._last_url:
                self._last_url = new_url
                self.last_activity_ts = time.monotonic()
                url_changed = True
        except Exception:
            pass
        self._refresh_header_text()
        self._notify_state_change()
        if self._web_button_boost:
            self._apply_web_button_boost()
        if url_changed and self._pin_scroll_enabled and is_lesson_url(self.current_url):
            self._scroll_restore_until_mono = time.monotonic() + 2.0
            self._install_and_restore_scroll_pin()

    def _on_history_changed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            self.can_go_back = bool(sender.CanGoBack)
            self.can_go_forward = bool(sender.CanGoForward)
        except Exception:
            pass
        self._notify_state_change()

    def _on_audio_changed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            self.is_playing_audio = bool(sender.IsDocumentPlayingAudio)
        except Exception:
            pass
        self._refresh_header_text()
        self._notify_state_change()
        if self._web_button_boost:
            self._apply_web_button_boost()

    def _on_muted_changed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            self._muted = bool(sender.IsMuted)
        except Exception:
            pass
        self._refresh_mute_button()
        self._notify_state_change()

    def _on_new_window_requested(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            uri = str(args.Uri or "").strip()
            args.Handled = True
            if uri:
                sender.Navigate(uri)
        except Exception as exc:
            logger.warning("NewWindowRequested handling error: %s", exc)

    def _on_navigation_starting(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        self.status = "loading"
        self.lesson_timer.clear()
        self._scroll_restore_until_mono = time.monotonic() + 3.0
        self._notify_state_change()

    def _on_navigation_completed(self, sender, args) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            self.status = "ready" if args.IsSuccess else "error"
            new_url = str(sender.Source or self.current_url)
            new_title = str(sender.DocumentTitle or self.page_title).strip()
            if new_url != self._last_url or (new_title and new_title != self._last_title):
                self._last_url = new_url
                if new_title:
                    self._last_title = new_title
                self.last_activity_ts = time.monotonic()
            self.current_url = new_url
            self.page_title = new_title
            self.can_go_back = bool(sender.CanGoBack)
            self.can_go_forward = bool(sender.CanGoForward)
        except Exception:
            self.status = "ready"
        self._refresh_header_text()
        self._notify_state_change()
        if self._web_button_boost:
            self._apply_web_button_boost()
        self._install_scroll_pin_observer()
        if self._pin_scroll_enabled and is_lesson_url(self.current_url):
            self._scroll_restore_until_mono = time.monotonic() + 2.0
            self._restore_pinned_scroll()
        self._fast_timer_sync_ticks = 5 if is_lesson_url(self.current_url) else 0
        self.sync_lesson_timer()
        self._try_auto_login_step()

    def _on_webview_keydown(self, sender, args) -> None:
        if self._on_shortcut is not None:
            self._on_shortcut(args)

    # ------------------------------------------------------------------
    # Navigation & Controls
    # ------------------------------------------------------------------
    def _core(self):
        if self._disposing_cleanly or self.IsDisposed or self.webview.IsDisposed:
            return None
        return self.webview.CoreWebView2

    def navigate(self, url: str) -> None:
        target = (url or "").strip()
        if not target:
            return
        if "://" not in target:
            target = "https://" + target
        core = self._core()
        if core is not None:
            try:
                core.Navigate(target)
            except Exception as exc:
                logger.warning("Navigate failed for %s: %s", target, exc)
        else:
            self.current_url = target
            self.ensure_initialized()

    def go_home(self) -> None:
        self.navigate(DEFAULT_URL)

    def go_back(self) -> None:
        core = self._core()
        if core is not None and core.CanGoBack:
            try:
                core.GoBack()
            except Exception as exc:
                logger.warning("GoBack failed: %s", exc)

    def go_forward(self) -> None:
        core = self._core()
        if core is not None and core.CanGoForward:
            try:
                core.GoForward()
            except Exception as exc:
                logger.warning("GoForward failed: %s", exc)

    def reload(self) -> None:
        core = self._core()
        if core is not None:
            try:
                core.Reload()
            except Exception as exc:
                logger.warning("Reload failed: %s", exc)
        else:
            self.ensure_initialized()

    def set_muted(self, muted: bool) -> None:
        self._muted = bool(muted)
        core = self._core()
        if core is not None:
            try:
                core.IsMuted = self._muted
            except Exception as exc:
                logger.warning("Setting IsMuted failed: %s", exc)
        self._refresh_mute_button()

    def toggle_mute(self) -> bool:
        self.set_muted(not self._muted)
        self._notify_state_change()
        return self._muted

    def is_playing_audio_now(self) -> bool:
        core = self._core()
        if core is not None:
            try:
                self.is_playing_audio = bool(core.IsDocumentPlayingAudio)
            except Exception:
                pass
        return self.is_playing_audio

    def set_zoom(self, factor: float) -> None:
        self._target_zoom = clamp_zoom(factor)
        if self._disposing_cleanly or self.IsDisposed or self.webview.IsDisposed:
            return
        try:
            self.webview.ZoomFactor = float(self._target_zoom)
        except Exception as exc:
            logger.debug("ZoomFactor deferred for %s: %s", self.profile_name, exc)

    def _update_border_padding(self) -> None:
        if self.IsDisposed:
            return
        if not self.header_panel.Visible or self._pane_role == "single":
            pad = 0
        elif self._active:
            pad = 2
        else:
            pad = 1
        if self.Padding.Left != pad:
            self.Padding = Padding(pad)

    def set_compact_header(self, visible: bool) -> None:
        if not self.IsDisposed:
            self.header_panel.Visible = bool(visible)
            self._update_border_padding()

    def set_pane_role(self, role: str) -> None:
        self._pane_role = str(role or "grid")
        self._update_border_padding()
        self.update_header_density()

    def update_header_density(self) -> None:
        if self.IsDisposed or not self.header_panel.Visible:
            return
        w = int(self.ClientSize.Width)
        if self._pane_role == "focus_side":
            visible_set = {self.btn_mute, self.btn_more, self.btn_promote}
            if w >= 280:
                visible_set.add(self.btn_reload)
        elif w >= 540:
            visible_set = {
                self.btn_back,
                self.btn_reload,
                self.btn_home,
                self.btn_mute,
                self.btn_reset_timer,
                self.btn_zoom_out,
                self.btn_zoom_in,
                self.btn_expand,
            }
        elif w >= 310:
            visible_set = {
                self.btn_back,
                self.btn_reload,
                self.btn_mute,
                self.btn_more,
                self.btn_expand,
            }
        elif w >= 230:
            visible_set = {
                self.btn_reload,
                self.btn_mute,
                self.btn_more,
                self.btn_expand,
            }
        else:
            visible_set = {
                self.btn_mute,
                self.btn_more,
                self.btn_expand,
            }

        self.btn_panel.SuspendLayout()
        for btn in self._mini_buttons:
            want = btn in visible_set
            if btn.Visible != want:
                btn.Visible = want
        self.btn_panel.ResumeLayout(True)

    def set_web_button_boost(self, enabled: bool) -> None:
        new_val = bool(enabled)
        changed = new_val != self._web_button_boost
        self._web_button_boost = new_val
        if self._initialized and (changed or new_val):
            self._apply_web_button_boost()

    def _apply_web_button_boost(self) -> None:
        core = self._core()
        if core is None:
            return
        style_id_js = json.dumps(_WEB_BOOST_STYLE_ID)
        if self._web_button_boost:
            css_js = json.dumps(_WEB_BOOST_CSS)
            script = (
                "(() => {"
                f"const id = {style_id_js};"
                f"const css = {css_js};"
                "const applyDoc = (doc) => {"
                "  if (!doc) return;"
                "  const parent = doc.head || doc.documentElement;"
                "  if (!parent) return;"
                "  let el = doc.getElementById(id);"
                "  if (!el) {"
                "    el = doc.createElement('style');"
                "    el.id = id;"
                "    parent.appendChild(el);"
                "  }"
                "  if (el.textContent !== css) el.textContent = css;"
                "};"
                "try { applyDoc(document); } catch (e) {}"
                "try {"
                "  document.querySelectorAll('iframe').forEach((f) => {"
                "    try { if (f.contentDocument) applyDoc(f.contentDocument); } catch (e) {}"
                "  });"
                "} catch (e) {}"
                "})();"
            )
        else:
            script = (
                "(() => {"
                f"const id = {style_id_js};"
                "const removeDoc = (doc) => {"
                "  if (!doc) return;"
                "  const el = doc.getElementById(id);"
                "  if (el && el.parentNode) el.parentNode.removeChild(el);"
                "};"
                "try { removeDoc(document); } catch (e) {}"
                "try {"
                "  document.querySelectorAll('iframe').forEach((f) => {"
                "    try { if (f.contentDocument) removeDoc(f.contentDocument); } catch (e) {}"
                "  });"
                "} catch (e) {}"
                "})();"
            )
        try:
            core.ExecuteScriptAsync(script)
        except Exception as exc:
            logger.debug("ExecuteScriptAsync boost failed for %s: %s", self.profile_name, exc)

    def set_active_style(self, active: bool) -> None:
        self._active = bool(active)
        if self.IsDisposed:
            return
        bg = _HEADER_ACTIVE if self._active else _HEADER_INACTIVE
        hover = _BTN_HOVER_ACTIVE if self._active else _BTN_HOVER_INACTIVE
        accent_bg = _ACCENT_BTN_ACTIVE if self._active else _ACCENT_BTN_INACTIVE
        self.BackColor = _BORDER_ACTIVE if self._active else _BORDER_INACTIVE
        self.header_panel.BackColor = bg
        self.btn_panel.BackColor = bg
        self.lbl_title.BackColor = bg
        self._update_border_padding()
        for btn in self._mini_buttons:
            if getattr(btn, "_is_accent", False):
                btn.BackColor = accent_bg
                btn.FlatAppearance.MouseOverBackColor = _ACCENT_BTN_HOVER
                btn.ForeColor = Color.White
            else:
                btn.BackColor = bg
                btn.FlatAppearance.MouseOverBackColor = hover

    def update_metadata(self, index_1based: int, account: AccountItem) -> None:
        self.index_1based = index_1based
        self.account_name = account.name
        self.account_note = account.note
        self._refresh_header_text()

    def set_pin_scroll_enabled(self, enabled: bool) -> None:
        self._pin_scroll_enabled = bool(enabled)

    def clear_pinned_scroll(self) -> None:
        self.scroll_pin.clear()
        core = self._core()
        if core is not None and self._initialized:
            try:
                core.ExecuteScriptAsync(
                    build_scroll_restore_js(None, clear_storage=True)
                )
            except Exception as exc:
                logger.debug(
                    "Clear pinned scroll failed for %s: %s", self.profile_name, exc
                )

    def _handle_clear_pin_click(self, sender, args) -> None:
        self.clear_pinned_scroll()

    def _install_scroll_pin_observer(self) -> None:
        core = self._core()
        if core is None:
            return
        try:
            core.ExecuteScriptAsync(SCROLL_PIN_OBSERVER_JS)
        except Exception as exc:
            logger.debug(
                "Install scroll pin observer failed for %s: %s",
                self.profile_name,
                exc,
            )

    def _restore_pinned_scroll(self) -> None:
        core = self._core()
        if core is None:
            return
        try:
            pin_dict = self.scroll_pin.to_js_dict() if self.scroll_pin.pinned else None
            core.ExecuteScriptAsync(build_scroll_restore_js(pin_dict))
        except Exception as exc:
            logger.debug(
                "Restore pinned scroll failed for %s: %s", self.profile_name, exc
            )

    def _install_and_restore_scroll_pin(self) -> None:
        self._install_scroll_pin_observer()
        self._restore_pinned_scroll()

    def capture_scroll_pin(self) -> None:
        """Passively capture the pinned switch-button/scroll position from the page."""
        if (
            self._disposing_cleanly
            or self.IsDisposed
            or not self._initialized
            or not self._pin_scroll_enabled
            or self._scroll_capture_in_flight
            or time.monotonic() < self._scroll_restore_until_mono
            or not is_lesson_url(self.current_url)
        ):
            return
        core = self._core()
        if core is None:
            return

        self._scroll_capture_in_flight = True
        done_ref: list = []

        def _on_captured(task) -> None:
            raw_res = None
            ok = False
            try:
                if not task.IsFaulted and not task.IsCanceled:
                    raw_res = str(task.Result or "")
                    ok = True
            except Exception as exc:
                logger.debug(
                    "Scroll pin capture error for %s: %s", self.profile_name, exc
                )
            finally:
                if done_ref:
                    self._release_delegate(done_ref[0])

            def _apply() -> None:
                self._scroll_capture_in_flight = False
                if self._disposing_cleanly or self.IsDisposed:
                    return
                if ok:
                    parsed = parse_probe_result(raw_res)
                    self.scroll_pin.update_from_capture(parsed)

            try:
                if self.InvokeRequired:
                    self.BeginInvoke(WinForms.MethodInvoker(_apply))
                else:
                    _apply()
            except Exception:
                self._scroll_capture_in_flight = False

        try:
            action = Action[Task[String]](_on_captured)
            done_ref.append(action)
            self._track_delegate(action)
            task = core.ExecuteScriptAsync(SCROLL_PIN_CAPTURE_JS)
            if self._ui_scheduler is not None:
                task.ContinueWith(action, self._ui_scheduler)
            else:
                task.ContinueWith(action)
        except Exception as exc:
            self._scroll_capture_in_flight = False
            if done_ref:
                self._release_delegate(done_ref[0])
            logger.debug(
                "ExecuteScriptAsync scroll pin capture failed for %s: %s",
                self.profile_name,
                exc,
            )

    def start_auto_login(self, cccd: str) -> bool:
        """Navigate to EcoTek login and submit the 12-digit CCCD once as user & password."""
        digits = "".join(ch for ch in str(cccd or "") if ch.isdigit())
        if len(digits) != 12:
            return False
        self._pending_login_cccd = digits
        self._login_attempts = 0
        self.login_status = "logging_in"
        if self._initialized:
            self.navigate(LOGIN_URL)
        else:
            self._initial_nav_url = LOGIN_URL
            self.ensure_initialized()
        self._refresh_header_text()
        self._notify_state_change()
        return True

    def _try_auto_login_step(self) -> None:
        if not self._pending_login_cccd or self._disposing_cleanly or self.IsDisposed:
            return
        if self.status == "error":
            self._pending_login_cccd = ""
            self.login_status = "error"
            self._refresh_header_text()
            self._notify_state_change()
            return

        url_low = (self.current_url or "").lower()
        if "/web/login" not in url_low:
            self._pending_login_cccd = ""
            self.login_status = "logged_in"
            self._refresh_header_text()
            self._notify_state_change()
            return

        if self._login_attempts >= 1:
            self._pending_login_cccd = ""
            self.login_status = "error"
            self._refresh_header_text()
            self._notify_state_change()
            return

        core = self._core()
        if core is None:
            return

        cccd_val = self._pending_login_cccd
        self._login_attempts = 1
        cccd_js = json.dumps(cccd_val)
        script = (
            "(() => {"
            f"const cccd = {cccd_js};"
            "const hasCaptcha = Boolean(document.querySelector('iframe[src*=\"captcha\"], .g-recaptcha, .cf-turnstile, .h-captcha'));"
            "if (hasCaptcha) return { status: 'captcha' };"
            "const form = document.querySelector('form.oe_login_form, form[action*=\"/web/login\"]');"
            "const uInput = document.querySelector('input#login, input[name=\"login\"]');"
            "const pInput = document.querySelector('input#password, input[name=\"password\"]');"
            "if (!form || !uInput || !pInput) return { status: 'no_form' };"
            "const setVal = (el, val) => {"
            "  const setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype, 'value')?.set;"
            "  if (setter) setter.call(el, val); else el.value = val;"
            "  el.dispatchEvent(new Event('input', { bubbles: true }));"
            "  el.dispatchEvent(new Event('change', { bubbles: true }));"
            "};"
            "setVal(uInput, cccd);"
            "setVal(pInput, cccd);"
            "const btn = form.querySelector('button[type=\"submit\"], input[type=\"submit\"]');"
            "if (btn) btn.click(); else form.submit();"
            "return { status: 'submitted' };"
            "})();"
        )

        done_ref: list = []

        def _on_login_js(task) -> None:
            res_status = "submitted"
            try:
                if not task.IsFaulted and not task.IsCanceled:
                    parsed = parse_probe_result(str(task.Result or ""))
                    res_status = str(parsed.get("status") or "submitted")
            except Exception as exc:
                logger.debug("Auto-login JS failed for %s: %s", self.profile_name, exc)
                res_status = "error"
            finally:
                if done_ref:
                    self._release_delegate(done_ref[0])

            def _apply() -> None:
                if self._disposing_cleanly or self.IsDisposed:
                    return
                if res_status == "captcha":
                    self._pending_login_cccd = ""
                    self.login_status = "captcha"
                elif res_status == "no_form":
                    self._pending_login_cccd = ""
                    self.login_status = "logged_in"
                elif res_status == "error":
                    self._pending_login_cccd = ""
                    self.login_status = "error"
                self._refresh_header_text()
                self._notify_state_change()

            try:
                if self.InvokeRequired:
                    self.BeginInvoke(WinForms.MethodInvoker(_apply))
                else:
                    _apply()
            except Exception:
                pass

        try:
            action = Action[Task[String]](_on_login_js)
            done_ref.append(action)
            self._track_delegate(action)
            task = core.ExecuteScriptAsync(script)
            if self._ui_scheduler is not None:
                task.ContinueWith(action, self._ui_scheduler)
            else:
                task.ContinueWith(action)
        except Exception as exc:
            if done_ref:
                self._release_delegate(done_ref[0])
            self._pending_login_cccd = ""
            self.login_status = "error"
            logger.debug(
                "ExecuteScriptAsync auto-login failed for %s: %s",
                self.profile_name,
                exc,
            )

    def sync_lesson_timer(
        self, on_done: Optional[Callable[[], None]] = None
    ) -> None:
        """Read-only sync of the running lesson countdown from the active webpage."""
        if self._disposing_cleanly or self.IsDisposed or self._timer_sync_in_flight:
            return
        core = self._core()
        if core is None:
            return

        self._timer_sync_in_flight = True
        done_ref: list = []

        def _on_script_done(task) -> None:
            raw_res = None
            ok = False
            try:
                if not task.IsFaulted and not task.IsCanceled:
                    raw_res = str(task.Result or "")
                    ok = True
            except Exception as exc:
                logger.debug("Lesson timer probe error for %s: %s", self.profile_name, exc)
            finally:
                if done_ref:
                    self._release_delegate(done_ref[0])

            def _apply() -> None:
                self._timer_sync_in_flight = False
                if self._disposing_cleanly or self.IsDisposed:
                    return
                if ok:
                    parsed = parse_probe_result(raw_res)
                    self.lesson_timer.update_from_probe(parsed)
                    self._refresh_header_text()
                if on_done is not None:
                    on_done()

            try:
                if self.InvokeRequired:
                    self.BeginInvoke(WinForms.MethodInvoker(_apply))
                else:
                    _apply()
            except Exception:
                self._timer_sync_in_flight = False

        try:
            action = Action[Task[String]](_on_script_done)
            done_ref.append(action)
            self._track_delegate(action)
            task = core.ExecuteScriptAsync(LESSON_TIMER_PROBE_JS)
            if self._ui_scheduler is not None:
                task.ContinueWith(action, self._ui_scheduler)
            else:
                task.ContinueWith(action)
        except Exception as exc:
            self._timer_sync_in_flight = False
            if done_ref:
                self._release_delegate(done_ref[0])
            logger.debug(
                "ExecuteScriptAsync lesson timer failed for %s: %s",
                self.profile_name,
                exc,
            )

    def has_lesson_timer(self) -> bool:
        return self._initialized and self.lesson_timer.has_lesson

    def remaining_seconds(self) -> Optional[int]:
        if not self._initialized:
            return None
        return self.lesson_timer.remaining_seconds()

    def is_lesson_finished(self) -> bool:
        return self._initialized and self.lesson_timer.is_finished()

    def is_lesson_paused(self) -> bool:
        return (
            self._initialized
            and self.lesson_timer.has_lesson
            and self.lesson_timer.paused
        )

    def lesson_progress_ratio(self) -> float:
        if not self._initialized:
            return 0.0
        return self.lesson_timer.progress_ratio()

    def lesson_needs_attention(self, reminder_minutes: int) -> bool:
        if not self._initialized:
            return False
        return self.lesson_timer.needs_attention(reminder_minutes)

    def format_countdown_mmss(self) -> str:
        if not self._initialized:
            return "--:--"
        return self.lesson_timer.format_mmss()

    def format_countdown_short(self) -> str:
        if not self._initialized:
            return ""
        return self.lesson_timer.format_short()

    def lesson_status_note(self) -> str:
        if not self._initialized:
            return ""
        return self.lesson_timer.status_note()

    def consume_fast_timer_sync(self) -> bool:
        if self._fast_timer_sync_ticks > 0:
            self._fast_timer_sync_ticks -= 1
            return True
        return False

    def reset_activity_timer(self) -> None:
        """Refresh timestamp and trigger an immediate lesson countdown sync."""
        self.last_activity_ts = time.monotonic()
        self.sync_lesson_timer()
        self._try_auto_login_step()
        self._refresh_header_text()

    def elapsed_seconds(self) -> int:
        """Return elapsed seconds since last navigation/title change (0 if uninitialized)."""
        if not self._initialized:
            return 0
        return max(0, int(time.monotonic() - self.last_activity_ts))

    def format_elapsed(self) -> str:
        return self.format_countdown_short()

    def format_elapsed_mmss(self) -> str:
        return self.format_countdown_mmss()

    def update_elapsed_display(self, reminder_minutes: int) -> None:
        self._reminder_minutes = int(reminder_minutes)
        self._refresh_header_text()

    def _refresh_header_text(self) -> None:
        if self.IsDisposed:
            return
        audio_badge = " 🎵" if (self.is_playing_audio and not self._muted) else ""
        countdown_badge = self.format_countdown_short()
        time_part = f" • {countdown_badge}" if countdown_badge else ""
        login_badge = ""
        if self.login_status == "logging_in":
            login_badge = " • 🔐 Đang ĐN…"
        elif self.login_status == "error":
            login_badge = " • ⚠ Lỗi ĐN"
        elif self.login_status == "captcha":
            login_badge = " • ⚠ Xác minh"
        base = f"#{self.index_1based} {self.account_name}{time_part}{login_badge}{audio_badge}"
        if self.page_title:
            short_title = (
                self.page_title[:36] + "…"
                if len(self.page_title) > 37
                else self.page_title
            )
            new_text = f"{base}  •  {short_title}"
        else:
            new_text = base

        if self.lbl_title.Text != new_text:
            self.lbl_title.Text = new_text

        if self.is_lesson_finished():
            desired_fg = Color.FromArgb(255, 134, 239, 172)     # #86EFAC green
        elif self.is_lesson_paused():
            desired_fg = Color.FromArgb(255, 253, 186, 116)     # #FDBA74 orange
        elif self.lesson_needs_attention(self._reminder_minutes):
            desired_fg = Color.FromArgb(255, 253, 230, 138)     # #FDE68A amber
        else:
            desired_fg = _TEXT_LIGHT
        if self.lbl_title.ForeColor != desired_fg:
            self.lbl_title.ForeColor = desired_fg

    def _refresh_mute_button(self) -> None:
        if self.IsDisposed:
            return
        self.btn_mute.Text = "🔇" if self._muted else "🔊"
        self.btn_mute.ForeColor = (
            Color.FromArgb(255, 252, 165, 165) if self._muted else _TEXT_LIGHT
        )

    def clear_session_data(self) -> None:
        """Sign out / wipe browsing data for this account profile only."""
        core = self._core()
        if core is None:
            return
        try:
            task = core.Profile.ClearBrowsingDataAsync()
            if task is not None:
                done_ref: list = []

                def _on_cleared(t) -> None:
                    if done_ref:
                        self._release_delegate(done_ref[0])
                    self._safe_navigate_home()

                action = Action[Task](_on_cleared)
                done_ref.append(action)
                self._track_delegate(action)
                if self._ui_scheduler is not None:
                    task.ContinueWith(action, self._ui_scheduler)
                else:
                    task.ContinueWith(action)
            else:
                self.go_home()
        except Exception as exc:
            logger.warning("ClearBrowsingDataAsync failed for %s: %s", self.profile_name, exc)
            self.go_home()

    def _safe_navigate_home(self) -> None:
        if self._disposing_cleanly or self.IsDisposed:
            return
        try:
            if self.InvokeRequired:
                self.BeginInvoke(WinForms.MethodInvoker(self.go_home))
            else:
                self.go_home()
        except Exception:
            pass

    def delete_profile_and_dispose(self) -> None:
        """Delete WebView2 profile data and dispose controls (used on account deletion)."""
        self._disposing_cleanly = True
        core = None
        try:
            if not self.webview.IsDisposed:
                core = self.webview.CoreWebView2
        except Exception:
            core = None

        if core is not None:
            try:
                core.Profile.Delete()
            except Exception as exc:
                logger.warning("Profile.Delete failed for %s: %s", self.profile_name, exc)

        self.dispose_clean()

    def dispose_clean(self) -> None:
        """Dispose WebView2 cleanly without deleting profile data."""
        self._disposing_cleanly = True
        try:
            if not self.webview.IsDisposed:
                self.webview.CoreWebView2InitializationCompleted -= self._init_completed_handler
                self.webview.GotFocus -= self._wv_focus_handler
                self.webview.Click -= self._wv_click_handler
                self.webview.KeyDown -= self._wv_keydown_handler
                self.webview.Dispose()
        except Exception:
            pass
        try:
            self.more_menu.Dispose()
        except Exception:
            pass
        try:
            if not self.IsDisposed:
                self.Dispose()
        except Exception:
            pass

    def _notify_activate(self) -> None:
        if not self._disposing_cleanly and self._on_activate is not None:
            self._on_activate(self.account_id)

    def _notify_state_change(self) -> None:
        if not self._disposing_cleanly and self._on_state_change is not None:
            self._on_state_change(self.account_id)

    # ------------------------------------------------------------------
    # Mobile Companion Capture & 1-to-1 CDP Input Helpers
    # ------------------------------------------------------------------
    def _track_delegate(self, ref):
        self._pending_async_refs.append(ref)
        if len(self._pending_async_refs) > 64:
            self._pending_async_refs = self._pending_async_refs[-32:]
        return ref

    def _release_delegate(self, ref) -> None:
        try:
            self._pending_async_refs.remove(ref)
        except ValueError:
            pass

    def capture_jpeg_async(
        self, callback: Callable[[Optional[bytes], Optional[str]], None]
    ) -> None:
        """Capture a JPEG preview frame of this WebView2 without blocking the UI thread."""
        core = self._core()
        if core is None:
            callback(None, "not_initialized")
            return

        ms = MemoryStream()
        done_ref: list = []

        def _on_captured(task) -> None:
            data: Optional[bytes] = None
            err: Optional[str] = None
            try:
                if task.IsFaulted:
                    exc = task.Exception
                    err = str(exc.GetBaseException() if exc is not None else "capture_faulted")
                elif task.IsCanceled:
                    err = "capture_canceled"
                else:
                    raw_arr = ms.ToArray()
                    data = bytes(raw_arr)
            except Exception as exc:
                err = str(exc)
            finally:
                try:
                    ms.Dispose()
                except Exception:
                    pass
                if done_ref:
                    self._release_delegate(done_ref[0])
            callback(data, err)

        try:
            action = Action[Task](_on_captured)
            done_ref.append(action)
            self._track_delegate(action)
            task = core.CapturePreviewAsync(CoreWebView2CapturePreviewImageFormat.Jpeg, ms)
            if self._ui_scheduler is not None:
                task.ContinueWith(action, self._ui_scheduler)
            else:
                task.ContinueWith(action)
        except Exception as exc:
            if done_ref:
                self._release_delegate(done_ref[0])
            try:
                ms.Dispose()
            except Exception:
                pass
            callback(None, str(exc))

    def _call_cdp(self, method: str, params: dict) -> None:
        core = self._core()
        if core is None:
            return
        try:
            core.CallDevToolsProtocolMethodAsync(method, json.dumps(params))
        except Exception as exc:
            logger.debug("CDP %s failed for %s: %s", method, self.profile_name, exc)

    def _with_css_viewport(self, callback: Callable[[float, float], None]) -> None:
        core = self._core()
        if core is None:
            return

        fallback_w = float(max(1, self.webview.ClientSize.Width))
        fallback_h = float(max(1, self.webview.ClientSize.Height))
        done_ref: list = []

        def _on_metrics(task) -> None:
            w, h = fallback_w, fallback_h
            try:
                if not task.IsFaulted and not task.IsCanceled:
                    raw_json = str(task.Result or "{}")
                    parsed = json.loads(raw_json)
                    vp = parsed.get("cssVisualViewport") or parsed.get("cssLayoutViewport") or {}
                    cw = float(vp.get("clientWidth") or 0)
                    ch = float(vp.get("clientHeight") or 0)
                    if cw > 1 and ch > 1:
                        w, h = cw, ch
            except Exception:
                pass
            finally:
                if done_ref:
                    self._release_delegate(done_ref[0])

            def _invoke_cb() -> None:
                if not self._disposing_cleanly and not self.IsDisposed:
                    callback(w, h)

            try:
                if self.InvokeRequired:
                    self.BeginInvoke(WinForms.MethodInvoker(_invoke_cb))
                else:
                    _invoke_cb()
            except Exception:
                pass

        try:
            action = Action[Task[String]](_on_metrics)
            done_ref.append(action)
            self._track_delegate(action)
            task = core.CallDevToolsProtocolMethodAsync("Page.getLayoutMetrics", "{}")
            if self._ui_scheduler is not None:
                task.ContinueWith(action, self._ui_scheduler)
            else:
                task.ContinueWith(action)
        except Exception:
            if done_ref:
                self._release_delegate(done_ref[0])
            callback(fallback_w, fallback_h)

    def dispatch_tap(self, nx: float, ny: float) -> None:
        """Dispatch a single manual 1-to-1 click at normalized coordinates (0..1)."""
        clamped_x = max(0.0, min(1.0, float(nx)))
        clamped_y = max(0.0, min(1.0, float(ny)))

        def _send(w: float, h: float) -> None:
            x = round(clamped_x * w, 1)
            y = round(clamped_y * h, 1)
            self._call_cdp("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": x, "y": y})
            self._call_cdp(
                "Input.dispatchMouseEvent",
                {
                    "type": "mousePressed",
                    "x": x,
                    "y": y,
                    "button": "left",
                    "buttons": 1,
                    "clickCount": 1,
                },
            )
            self._call_cdp(
                "Input.dispatchMouseEvent",
                {
                    "type": "mouseReleased",
                    "x": x,
                    "y": y,
                    "button": "left",
                    "buttons": 0,
                    "clickCount": 1,
                },
            )

        self._with_css_viewport(_send)

    def dispatch_scroll(self, nx: float, ny: float, delta_y: float) -> None:
        """Dispatch a manual vertical scroll event at normalized coordinates."""
        clamped_x = max(0.0, min(1.0, float(nx)))
        clamped_y = max(0.0, min(1.0, float(ny)))
        dy = max(-1500.0, min(1500.0, float(delta_y)))

        def _send(w: float, h: float) -> None:
            x = round(clamped_x * w, 1)
            y = round(clamped_y * h, 1)
            self._call_cdp(
                "Input.dispatchMouseEvent",
                {
                    "type": "mouseWheel",
                    "x": x,
                    "y": y,
                    "deltaX": 0,
                    "deltaY": dy,
                },
            )

        self._with_css_viewport(_send)

    def dispatch_text(self, text: str) -> None:
        """Insert text into the currently focused field of this pane via CDP."""
        if not text:
            return
        self._call_cdp("Input.insertText", {"text": str(text)})

    def dispatch_key(self, key_name: str) -> None:
        """Dispatch a supported single key press (Enter, Backspace, Tab, Escape)."""
        key_map = {
            "Enter": ("Enter", "Enter", 13, "\r"),
            "Backspace": ("Backspace", "Backspace", 8, ""),
            "Tab": ("Tab", "Tab", 9, "\t"),
            "Escape": ("Escape", "Escape", 27, ""),
        }
        spec = key_map.get(str(key_name or ""))
        if spec is None:
            return
        key, code, vk, text = spec
        down_params = {
            "type": "rawKeyDown",
            "key": key,
            "code": code,
            "windowsVirtualKeyCode": vk,
            "nativeVirtualKeyCode": vk,
        }
        if text:
            down_params["text"] = text
            down_params["unmodifiedText"] = text
        self._call_cdp("Input.dispatchKeyEvent", down_params)
        self._call_cdp(
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "key": key,
                "code": code,
                "windowsVirtualKeyCode": vk,
                "nativeVirtualKeyCode": vk,
            },
        )
