"""Main WinForms window for EcoTek LTX Multi-Session Studio."""

from __future__ import annotations

import logging
import threading
from typing import Callable, Optional

from src.account_pane import AccountPane
from src.config_store import (
    DEFAULT_URL,
    LAYOUT_GRID,
    LAYOUT_LABELS,
    AccountItem,
    ConfigStore,
    clamp_zoom,
)
from src.dialogs import (
    AccountDialog,
    BatchAddDialog,
    BatchImageLoginDialog,
    MobileShareDialog,
    ShortcutsHelpDialog,
)
from src.course_links import (
    COURSES_URL,
    CourseItem,
    CourseListState,
    normalize_course_url,
)
from src.lesson_nav import (
    LessonNavState,
    normalize_nav_direction,
    summarize_batch_lesson_switch,
)
from src.lesson_timer import sort_accounts_by_countdown
from src.mobile_server import MobileCompanionServer
from src.webview_env import (
    Color,
    ContentAlignment,
    Font,
    FontStyle,
    Padding,
    Point,
    Rectangle,
    Size,
    WinForms,
    set_double_buffered,
)

logger = logging.getLogger(__name__)

# Color palette
_SIDEBAR_BG = Color.FromArgb(255, 15, 23, 42)          # #0F172A
_SIDEBAR_CARD = Color.FromArgb(255, 30, 41, 59)        # #1E293B
_SIDEBAR_CARD_ACTIVE = Color.FromArgb(255, 30, 58, 138)  # #1E3A8A
_SIDEBAR_ACCENT = Color.FromArgb(255, 59, 130, 246)    # #3B82F6
_SIDEBAR_BTN_PRIMARY = Color.FromArgb(255, 37, 99, 235)  # #2563EB
_SIDEBAR_BTN_SECONDARY = Color.FromArgb(255, 51, 65, 85)  # #334155
_SIDEBAR_TEXT = Color.FromArgb(255, 248, 250, 252)     # #F8FAFC
_SIDEBAR_MUTED = Color.FromArgb(255, 148, 163, 184)    # #94A3B8
_SIDEBAR_SUB = Color.FromArgb(255, 203, 213, 225)      # #CBD5E1

_TOOLBAR_BG = Color.FromArgb(255, 248, 250, 252)       # #F8FAFC
_TOOLBAR_BORDER = Color.FromArgb(255, 226, 232, 240)   # #E2E8F0
_TOOLBAR_TEXT = Color.FromArgb(255, 15, 23, 42)        # #0F172A
_TOOLBAR_BTN_BG = Color.FromArgb(255, 241, 245, 249)   # #F1F5F9
_TOOLBAR_BTN_ACTIVE = Color.FromArgb(255, 37, 99, 235) # #2563EB
_TOOLBAR_BTN_HOVER = Color.FromArgb(255, 226, 232, 240)

_VIEWPORT_BG = Color.FromArgb(255, 11, 17, 32)         # #0B1120

_STATUS_COLORS = {
    "idle": Color.FromArgb(255, 100, 116, 139),        # slate
    "loading": Color.FromArgb(255, 245, 158, 11),      # amber
    "ready": Color.FromArgb(255, 34, 197, 94),         # green
    "error": Color.FromArgb(255, 239, 68, 68),         # red
}

_GRID_ZOOM_OPTIONS = [
    ("100%", 1.0),
    ("85%", 0.85),
    ("80%", 0.8),
    ("75%", 0.75),
    ("65%", 0.65),
    ("60%", 0.6),
    ("55%", 0.55),
    ("50%", 0.5),
]

_SIDEBAR_WIDTH = 256
_CARD_HEIGHT = 66
_CARD_GAP = 6
_GRID_GAP = 4


class _MobileAdapter:
    """Thread-safe bridge exposing MainForm actions to MobileCompanionServer."""

    def __init__(self, form: MainForm) -> None:
        self._form = form

    def get_state(self) -> dict:
        return self._form.build_mobile_state()

    def capture_frame(
        self, acc_id: str, timeout: float = 6.0
    ) -> tuple[Optional[bytes], Optional[str]]:
        return self._form.capture_account_frame(acc_id, timeout=timeout)

    def activate_account(self, acc_id: str) -> bool:
        return bool(self._form.run_on_ui(lambda: self._form._mobile_activate(acc_id)))

    def navigate_account(self, acc_id: str, action: str, url: str = "") -> bool:
        return bool(
            self._form.run_on_ui(lambda: self._form._mobile_navigate(acc_id, action, url))
        )

    def mute_account(self, acc_id: str, mode: str) -> bool:
        return bool(self._form.run_on_ui(lambda: self._form._mobile_mute(acc_id, mode)))

    def set_layout(self, mode: str) -> bool:
        return bool(self._form.run_on_ui(lambda: self._form._mobile_set_layout(mode)))

    def dispatch_tap(self, acc_id: str, nx: float, ny: float) -> bool:
        return bool(self._form.run_on_ui(lambda: self._form._mobile_tap(acc_id, nx, ny)))

    def dispatch_scroll(
        self, acc_id: str, nx: float, ny: float, delta_y: float
    ) -> bool:
        return bool(
            self._form.run_on_ui(
                lambda: self._form._mobile_scroll(acc_id, nx, ny, delta_y)
            )
        )

    def dispatch_text(self, acc_id: str, text: str) -> bool:
        return bool(
            self._form.run_on_ui(lambda: self._form._mobile_text(acc_id, text))
        )

    def dispatch_key(self, acc_id: str, key_name: str) -> bool:
        return bool(
            self._form.run_on_ui(lambda: self._form._mobile_key(acc_id, key_name))
        )

    def preload_all(self) -> bool:
        return bool(self._form.run_on_ui(lambda: self._form.preload_all_accounts()))

    def zoom_account(self, acc_id: str, delta: float) -> bool:
        return bool(
            self._form.run_on_ui(lambda: self._form._mobile_zoom(acc_id, delta))
        )

    def reset_timer(self, acc_id: str) -> bool:
        return bool(
            self._form.run_on_ui(lambda: self._form._mobile_reset_timer(acc_id))
        )

    def set_reminder_minutes(self, minutes: int) -> bool:
        return bool(
            self._form.run_on_ui(lambda: self._form._mobile_set_reminder(minutes))
        )

    def reset_all_timers(self) -> bool:
        return bool(self._form.run_on_ui(lambda: self._form.reset_all_timers()))

    def set_auto_sort(self, enabled: bool) -> bool:
        res = self._form.run_on_ui(
            lambda: (self._form.set_auto_sort_by_timer(bool(enabled)), True)[1]
        )
        return bool(res)

    def switch_lesson(
        self, acc_id: str, direction: str, apply_all: bool = False
    ) -> dict:
        if apply_all or not acc_id or str(acc_id).strip().lower() == "all":
            return self._form.switch_all_open_lessons_sync(direction)
        return self._form.switch_account_lesson_sync(acc_id, direction)

    def refresh_courses(self, acc_id: str) -> dict:
        return self._form.refresh_courses_sync(acc_id)

    def select_course(
        self,
        acc_id: str,
        url: str,
        title: str = "",
        apply_all: bool = False,
        enter_first_lesson: bool = True,
    ) -> dict:
        return self._form.select_course_sync(
            acc_id,
            url,
            title=title,
            apply_all=apply_all,
            enter_first_lesson=enter_first_lesson,
        )

    def fetch_course_lessons(self, acc_id: str, course_url: str) -> dict:
        return self._form.fetch_course_lessons_sync(acc_id, course_url)


class MainForm(WinForms.Form):
    """Main application window managing multiple isolated EcoTek WebView2 sessions."""

    def __init__(
        self,
        store: ConfigStore,
        on_shown_callback: Optional[Callable[[MainForm], None]] = None,
    ) -> None:
        super().__init__()
        self.store = store
        self._on_shown_callback = on_shown_callback
        self._form_shown = False
        self._closing = False
        self._page_index = 0
        self._panes: dict[str, AccountPane] = {}
        self._cards: dict[str, dict] = {}
        self._updating_url_box = False
        self._updating_zoom_combo = False
        self._context_target_id: str = ""
        self._keep_handlers: list = []
        self._focus_mode: bool = False
        self._search_filter: str = ""
        self._timer_rows: dict[str, dict] = {}
        self._reminder_buttons: dict[int, WinForms.Button] = {}
        self._elapsed_tick_count: int = 0
        self._preload_queue: list[str] = []
        self._batch_login_queue: list[tuple[str, str]] = []
        self._batch_login_pending_ids: set[str] = set()
        self._batch_login_total: int = 0
        self._batch_login_done: int = 0
        self._quick_expanded_from: Optional[str] = None
        self._quick_expanded_page: int = 0
        self._last_multi_layout: str = (
            store.layout_mode if store.layout_mode != "1x1" else "4x2"
        )
        self._focus_swap_pending: bool = False
        self._last_ordered_ids: list[str] = []
        self._toolbar_lesson_next_full: bool = True

        self._mobile_adapter = _MobileAdapter(self)
        self.mobile_server = MobileCompanionServer(
            adapter=self._mobile_adapter,
            token=self.store.mobile_token,
            preferred_port=self.store.mobile_port,
        )

        self.Text = "EcoTek LTX Multi-Session Studio — Học lý thuyết nhiều tài khoản"
        self.MinimumSize = Size(900, 600)
        self.Size = Size(self.store.window_width, self.store.window_height)
        self.StartPosition = WinForms.FormStartPosition.CenterScreen
        self.BackColor = _VIEWPORT_BG
        self.Font = Font("Segoe UI", 9.0)
        self.KeyPreview = True
        if self.store.window_maximized:
            self.WindowState = WinForms.FormWindowState.Maximized

        self.tool_tip = WinForms.ToolTip()
        self.tool_tip.AutoPopDelay = 6000
        self.tool_tip.InitialDelay = 350

        self._build_sidebar()
        self._build_timer_panel()
        self._build_toolbar()
        self._build_viewport()
        self._build_context_menu()

        # WinForms Dock Z-order: Fill must be at index 0 (BringToFront).
        self.Controls.Add(self.viewport_panel)
        self.Controls.Add(self.toolbar_panel)
        self.Controls.Add(self.sidebar_panel)
        self.Controls.Add(self.timer_panel)
        self.viewport_panel.BringToFront()

        self.sidebar_panel.Visible = not self.store.sidebar_collapsed
        self.timer_panel.Visible = bool(self.store.timer_panel_open)
        self._sync_timer_panel_button()
        self._sync_reminder_buttons()

        # Timers for background preloading and manual elapsed-time badges.
        self._preload_timer = WinForms.Timer()
        self._preload_timer.Interval = 450
        self._h_preload_tick = self._on_preload_tick
        self._preload_timer.Tick += self._h_preload_tick

        self._batch_login_timer = WinForms.Timer()
        self._batch_login_timer.Interval = 800
        self._h_batch_login_tick = self._on_batch_login_tick
        self._batch_login_timer.Tick += self._h_batch_login_tick

        self._elapsed_timer = WinForms.Timer()
        self._elapsed_timer.Interval = 1000
        self._h_elapsed_tick = self._on_elapsed_tick
        self._elapsed_timer.Tick += self._h_elapsed_tick
        self._elapsed_timer.Start()

        # Create panes for all saved accounts (not yet initialized until visible + shown).
        for idx, acc in enumerate(self.store.accounts, start=1):
            self._create_pane_for_account(acc, idx)

        self._render_sidebar_cards()
        self._sync_layout_buttons()
        self._sync_zoom_combo()
        self._sync_web_boost_button()
        self._sync_pin_scroll_button()
        self._sync_auto_sort_button()
        self._sync_return_grid_button()
        self._sync_focus_button()

        # Form events (keep strong refs).
        self._h_shown = self._on_form_shown
        self._h_closing = self._on_form_closing
        self._h_keydown = self._on_form_keydown
        self._h_vp_resize = self._on_viewport_resize
        self._h_tb_resize = self._on_toolbar_resize

        self.Shown += self._h_shown
        self.FormClosing += self._h_closing
        self.KeyDown += self._h_keydown
        self.viewport_panel.Resize += self._h_vp_resize
        self.toolbar_panel.Resize += self._h_tb_resize

        # Ensure initial page points to active account.
        ordered_init = self.get_ordered_accounts()
        self._last_ordered_ids = [acc.id for acc in ordered_init]
        if self.store.active_account_id:
            self._page_index = self.store.page_for_account(
                self.store.active_account_id,
                self.store.layout_mode,
                accounts_override=ordered_init,
            )

        self._layout_toolbar_controls()
        self._update_active_ui()

    # ------------------------------------------------------------------
    # UI Construction
    # ------------------------------------------------------------------
    def _make_toolbar_btn(
        self,
        text: str,
        width: int,
        tooltip: str,
        handler: Callable[[object, object], None],
        bg: Color = _TOOLBAR_BTN_BG,
        fg: Color = _TOOLBAR_TEXT,
        bold: bool = False,
    ) -> WinForms.Button:
        btn = WinForms.Button()
        btn.Text = text
        btn.Size = Size(width, 34)
        btn.FlatStyle = WinForms.FlatStyle.Flat
        btn.FlatAppearance.BorderSize = 1
        btn.FlatAppearance.BorderColor = _TOOLBAR_BORDER
        btn.FlatAppearance.MouseOverBackColor = _TOOLBAR_BTN_HOVER
        btn.BackColor = bg
        btn.ForeColor = fg
        btn.Font = Font("Segoe UI", 9.25, FontStyle.Bold if bold else FontStyle.Regular)
        btn.Cursor = WinForms.Cursors.Hand
        btn.TabStop = False
        btn.Click += handler
        self._keep_handlers.append(handler)
        if tooltip:
            self.tool_tip.SetToolTip(btn, tooltip)
        return btn

    def _build_sidebar(self) -> None:
        self.sidebar_panel = WinForms.Panel()
        self.sidebar_panel.Dock = WinForms.DockStyle.Left
        self.sidebar_panel.Width = _SIDEBAR_WIDTH
        self.sidebar_panel.BackColor = _SIDEBAR_BG
        set_double_buffered(self.sidebar_panel)

        # Header
        sb_header = WinForms.Panel()
        sb_header.Dock = WinForms.DockStyle.Top
        sb_header.Height = 168
        sb_header.BackColor = _SIDEBAR_BG

        lbl_brand = WinForms.Label()
        lbl_brand.Text = "HỌC LÝ THUYẾT MULTI"
        lbl_brand.Location = Point(14, 12)
        lbl_brand.Size = Size(176, 24)
        lbl_brand.ForeColor = _SIDEBAR_TEXT
        lbl_brand.Font = Font("Segoe UI", 10.5, FontStyle.Bold)

        self.lbl_acc_count = WinForms.Label()
        self.lbl_acc_count.Text = "0 TK"
        self.lbl_acc_count.Location = Point(192, 14)
        self.lbl_acc_count.Size = Size(52, 20)
        self.lbl_acc_count.ForeColor = Color.FromArgb(255, 191, 219, 254)
        self.lbl_acc_count.BackColor = Color.FromArgb(255, 30, 58, 138)
        self.lbl_acc_count.Font = Font("Segoe UI", 8.0, FontStyle.Bold)
        self.lbl_acc_count.TextAlign = ContentAlignment.MiddleCenter

        self.btn_add_acc = WinForms.Button()
        self.btn_add_acc.Text = "+ Thêm TK"
        self.btn_add_acc.Location = Point(12, 48)
        self.btn_add_acc.Size = Size(112, 34)
        self.btn_add_acc.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_add_acc.FlatAppearance.BorderSize = 0
        self.btn_add_acc.BackColor = _SIDEBAR_BTN_PRIMARY
        self.btn_add_acc.ForeColor = Color.White
        self.btn_add_acc.Font = Font("Segoe UI", 9.0, FontStyle.Bold)
        self.btn_add_acc.Cursor = WinForms.Cursors.Hand
        self.btn_add_acc.TabStop = False
        h_add = lambda s, e: self.prompt_add_account()
        self.btn_add_acc.Click += h_add
        self._keep_handlers.append(h_add)
        self.tool_tip.SetToolTip(self.btn_add_acc, "Thêm 1 tài khoản mới (Ctrl+N)")

        self.btn_batch_add = WinForms.Button()
        self.btn_batch_add.Text = "+ Hàng loạt"
        self.btn_batch_add.Location = Point(132, 48)
        self.btn_batch_add.Size = Size(112, 34)
        self.btn_batch_add.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_batch_add.FlatAppearance.BorderSize = 0
        self.btn_batch_add.BackColor = _SIDEBAR_BTN_SECONDARY
        self.btn_batch_add.ForeColor = _SIDEBAR_TEXT
        self.btn_batch_add.Font = Font("Segoe UI", 9.0, FontStyle.Regular)
        self.btn_batch_add.Cursor = WinForms.Cursors.Hand
        self.btn_batch_add.TabStop = False
        h_batch = lambda s, e: self.prompt_batch_add()
        self.btn_batch_add.Click += h_batch
        self._keep_handlers.append(h_batch)
        self.tool_tip.SetToolTip(self.btn_batch_add, "Dán danh sách nhiều tài khoản cùng lúc")

        self.btn_sb_img_login = WinForms.Button()
        self.btn_sb_img_login.Text = "📷 Đăng nhập từ ảnh CCCD"
        self.btn_sb_img_login.Location = Point(12, 88)
        self.btn_sb_img_login.Size = Size(232, 32)
        self.btn_sb_img_login.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_sb_img_login.FlatAppearance.BorderSize = 0
        self.btn_sb_img_login.BackColor = Color.FromArgb(255, 79, 70, 229)
        self.btn_sb_img_login.ForeColor = Color.White
        self.btn_sb_img_login.Font = Font("Segoe UI", 8.75, FontStyle.Bold)
        self.btn_sb_img_login.Cursor = WinForms.Cursors.Hand
        self.btn_sb_img_login.TabStop = False
        h_sb_img = lambda s, e: self.prompt_batch_image_login()
        self.btn_sb_img_login.Click += h_sb_img
        self._keep_handlers.append(h_sb_img)
        self.tool_tip.SetToolTip(
            self.btn_sb_img_login,
            "Quét ảnh danh sách CCCD, mở đủ tab và tự động đăng nhập",
        )

        self.txt_search = WinForms.TextBox()
        self.txt_search.Location = Point(12, 128)
        self.txt_search.Size = Size(232, 26)
        self.txt_search.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.txt_search.BackColor = _SIDEBAR_CARD
        self.txt_search.ForeColor = _SIDEBAR_TEXT
        self.txt_search.Font = Font("Segoe UI", 8.75)
        try:
            self.txt_search.PlaceholderText = "Lọc nhanh tên / CCCD..."
        except Exception:
            pass
        h_search = self._on_search_changed
        self.txt_search.TextChanged += h_search
        self._keep_handlers.append(h_search)
        self.tool_tip.SetToolTip(self.txt_search, "Gõ tên hoặc CCCD/ghi chú để lọc danh sách")

        divider_top = WinForms.Panel()
        divider_top.Dock = WinForms.DockStyle.Bottom
        divider_top.Height = 1
        divider_top.BackColor = _SIDEBAR_CARD

        sb_header.Controls.Add(lbl_brand)
        sb_header.Controls.Add(self.lbl_acc_count)
        sb_header.Controls.Add(self.btn_add_acc)
        sb_header.Controls.Add(self.btn_batch_add)
        sb_header.Controls.Add(self.btn_sb_img_login)
        sb_header.Controls.Add(self.txt_search)
        sb_header.Controls.Add(divider_top)

        # Footer quick prev/next switcher
        sb_footer = WinForms.Panel()
        sb_footer.Dock = WinForms.DockStyle.Bottom
        sb_footer.Height = 52
        sb_footer.BackColor = _SIDEBAR_BG

        divider_bot = WinForms.Panel()
        divider_bot.Dock = WinForms.DockStyle.Top
        divider_bot.Height = 1
        divider_bot.BackColor = _SIDEBAR_CARD

        self.btn_prev_acc = WinForms.Button()
        self.btn_prev_acc.Text = "◀ TK trước"
        self.btn_prev_acc.Location = Point(12, 10)
        self.btn_prev_acc.Size = Size(112, 32)
        self.btn_prev_acc.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_prev_acc.FlatAppearance.BorderSize = 0
        self.btn_prev_acc.BackColor = _SIDEBAR_CARD
        self.btn_prev_acc.ForeColor = _SIDEBAR_TEXT
        self.btn_prev_acc.Font = Font("Segoe UI", 8.75, FontStyle.Bold)
        self.btn_prev_acc.Cursor = WinForms.Cursors.Hand
        self.btn_prev_acc.TabStop = False
        h_prev = lambda s, e: self.cycle_account(-1)
        self.btn_prev_acc.Click += h_prev
        self._keep_handlers.append(h_prev)
        self.tool_tip.SetToolTip(self.btn_prev_acc, "Tài khoản trước (Ctrl+Alt+←)")

        self.btn_next_acc = WinForms.Button()
        self.btn_next_acc.Text = "TK sau ▶"
        self.btn_next_acc.Location = Point(132, 10)
        self.btn_next_acc.Size = Size(112, 32)
        self.btn_next_acc.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_next_acc.FlatAppearance.BorderSize = 0
        self.btn_next_acc.BackColor = _SIDEBAR_CARD
        self.btn_next_acc.ForeColor = _SIDEBAR_TEXT
        self.btn_next_acc.Font = Font("Segoe UI", 8.75, FontStyle.Bold)
        self.btn_next_acc.Cursor = WinForms.Cursors.Hand
        self.btn_next_acc.TabStop = False
        h_next = lambda s, e: self.cycle_account(1)
        self.btn_next_acc.Click += h_next
        self._keep_handlers.append(h_next)
        self.tool_tip.SetToolTip(self.btn_next_acc, "Tài khoản tiếp theo (Ctrl+Alt+→)")

        sb_footer.Controls.Add(divider_bot)
        sb_footer.Controls.Add(self.btn_prev_acc)
        sb_footer.Controls.Add(self.btn_next_acc)

        # Scrollable list container
        self.account_list_panel = WinForms.Panel()
        self.account_list_panel.Dock = WinForms.DockStyle.Fill
        self.account_list_panel.AutoScroll = True
        self.account_list_panel.BackColor = _SIDEBAR_BG
        set_double_buffered(self.account_list_panel)

        h_list_resize = lambda s, e: self._reposition_sidebar_cards()
        self.account_list_panel.Resize += h_list_resize
        self._keep_handlers.append(h_list_resize)

        # Right border separating sidebar from content
        sb_border = WinForms.Panel()
        sb_border.Dock = WinForms.DockStyle.Right
        sb_border.Width = 1
        sb_border.BackColor = Color.FromArgb(255, 30, 41, 59)

        self.sidebar_panel.Controls.Add(self.account_list_panel)
        self.sidebar_panel.Controls.Add(sb_footer)
        self.sidebar_panel.Controls.Add(sb_header)
        self.sidebar_panel.Controls.Add(sb_border)
        self.account_list_panel.BringToFront()

    def _build_toolbar(self) -> None:
        self.toolbar_panel = WinForms.Panel()
        self.toolbar_panel.Dock = WinForms.DockStyle.Top
        self.toolbar_panel.Height = 50
        self.toolbar_panel.BackColor = _TOOLBAR_BG
        set_double_buffered(self.toolbar_panel)

        tb_border = WinForms.Panel()
        tb_border.Dock = WinForms.DockStyle.Bottom
        tb_border.Height = 1
        tb_border.BackColor = _TOOLBAR_BORDER
        self.toolbar_panel.Controls.Add(tb_border)

        # Left navigation buttons
        self.btn_toggle_sb = self._make_toolbar_btn(
            "☰", 34, "Ẩn/Hiện danh sách tài khoản (Ctrl+B)", lambda s, e: self.toggle_sidebar(), bold=True
        )
        self.btn_nav_back = self._make_toolbar_btn(
            "←", 32, "Quay lại", lambda s, e: self._active_pane_action(lambda p: p.go_back())
        )
        self.btn_nav_fwd = self._make_toolbar_btn(
            "→", 32, "Tiến tới", lambda s, e: self._active_pane_action(lambda p: p.go_forward())
        )
        self.btn_nav_reload = self._make_toolbar_btn(
            "↻", 32, "Tải lại (F5)", lambda s, e: self._active_pane_action(lambda p: p.reload())
        )
        self.btn_nav_home = self._make_toolbar_btn(
            "🏠", 34, "Về trang chủ EcoTek", lambda s, e: self._active_pane_action(lambda p: p.go_home())
        )
        self.toolbar_courses_menu = WinForms.ContextMenuStrip()
        self._toolbar_course_handlers: list = []
        self.btn_courses = self._make_toolbar_btn(
            "📚 Môn học ▾",
            98,
            "Chọn môn học EcoTek (Ctrl+Shift+C)",
            lambda s, e: self.show_toolbar_courses_menu(),
            bold=True,
        )
        self.btn_lesson_prev = self._make_toolbar_btn(
            "⏮",
            30,
            "Bài trước cho TẤT CẢ TK đang mở (liên kết nút web) • Ctrl+Shift+←",
            lambda s, e: self.switch_active_lesson("prev"),
            bold=True,
        )
        self.btn_lesson_next = self._make_toolbar_btn(
            "Bài tiếp ⏭",
            96,
            "Bài tiếp theo cho TẤT CẢ TK đang mở (liên kết nút web) • Ctrl+Shift+→",
            lambda s, e: self.switch_active_lesson("next"),
            bold=True,
        )

        self.txt_url = WinForms.TextBox()
        self.txt_url.Height = 28
        self.txt_url.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.txt_url.Font = Font("Segoe UI", 9.0)
        self.txt_url.Text = DEFAULT_URL
        self.txt_url.ForeColor = _TOOLBAR_TEXT
        self.txt_url.BackColor = Color.White
        h_url_key = self._on_url_keydown
        self.txt_url.KeyDown += h_url_key
        self._keep_handlers.append(h_url_key)
        self.tool_tip.SetToolTip(self.txt_url, "Nhập đường dẫn rồi nhấn Enter để mở cho tài khoản đang chọn")

        # Middle layout buttons
        self.layout_buttons: dict[str, WinForms.Button] = {}
        for mode, label in [
            ("1x1", "1×1"),
            ("focus", "1+N"),
            ("2x1", "2×1"),
            ("2x2", "2×2"),
            ("3x2", "3×2"),
            ("4x2", "4×2"),
            ("3x3", "3×3"),
        ]:
            tip = (
                "Bố cục 1 ô chính to + các ô phụ nhỏ (Ctrl+Shift+0)"
                if mode == "focus"
                else f"Bố cục hiển thị {label}"
            )
            w_btn = 46 if mode == "focus" else 40
            btn = self._make_toolbar_btn(
                label,
                w_btn,
                tip,
                lambda s, e, m=mode: self.set_layout_mode(m),
                bold=True,
            )
            self.layout_buttons[mode] = btn

        # Pagination cluster (shown in grid/focus modes when total_pages > 1)
        self.btn_page_prev = self._make_toolbar_btn(
            "◀", 38, "Trang lưới trước", lambda s, e: self.change_grid_page(-1), bold=True
        )
        self.btn_page_prev.Font = Font("Segoe UI", 10.0, FontStyle.Bold)
        self.lbl_page = WinForms.Label()
        self.lbl_page.Size = Size(48, 34)
        self.lbl_page.TextAlign = ContentAlignment.MiddleCenter
        self.lbl_page.ForeColor = _TOOLBAR_TEXT
        self.lbl_page.Font = Font("Segoe UI", 8.5, FontStyle.Bold)
        self.lbl_page.Text = "1/1"
        self.btn_page_next = self._make_toolbar_btn(
            "▶", 38, "Trang lưới sau", lambda s, e: self.change_grid_page(1), bold=True
        )
        self.btn_page_next.Font = Font("Segoe UI", 10.0, FontStyle.Bold)

        self.btn_return_grid = self._make_toolbar_btn(
            "↩ Về lưới",
            92,
            "Quay lại bố cục nhiều bảng trước đó (Esc hoặc Ctrl+Enter)",
            lambda s, e: self.return_from_quick_expand(),
            bg=Color.FromArgb(255, 5, 150, 105),
            fg=Color.White,
            bold=True,
        )
        self.btn_return_grid.FlatAppearance.BorderColor = Color.FromArgb(255, 16, 185, 129)
        self.btn_return_grid.FlatAppearance.MouseOverBackColor = Color.FromArgb(255, 4, 120, 87)
        self.btn_return_grid.Visible = False

        # Right zoom + audio + utility controls
        self.lbl_zoom = WinForms.Label()
        self.lbl_zoom.Text = "Zoom:"
        self.lbl_zoom.Size = Size(38, 32)
        self.lbl_zoom.TextAlign = ContentAlignment.MiddleRight
        self.lbl_zoom.ForeColor = Color.FromArgb(255, 71, 85, 105)
        self.lbl_zoom.Font = Font("Segoe UI", 8.5)

        self.cmb_zoom = WinForms.ComboBox()
        self.cmb_zoom.DropDownStyle = WinForms.ComboBoxStyle.DropDownList
        self.cmb_zoom.Size = Size(60, 28)
        self.cmb_zoom.Font = Font("Segoe UI", 8.75)
        self.cmb_zoom.TabStop = False
        for label, _ in _GRID_ZOOM_OPTIONS:
            self.cmb_zoom.Items.Add(label)
        h_zoom = self._on_zoom_combo_changed
        self.cmb_zoom.SelectedIndexChanged += h_zoom
        self._keep_handlers.append(h_zoom)
        self.tool_tip.SetToolTip(
            self.cmb_zoom, "Mức thu phóng chung khi chia lưới (từ 100% xuống 50%)"
        )

        self.btn_mute_all = self._make_toolbar_btn(
            "🔇 Tắt hết",
            70,
            "Tắt tiếng tất cả tài khoản (Ctrl+Shift+M)",
            lambda s, e: self.mute_all(),
        )
        self.btn_solo_audio = self._make_toolbar_btn(
            "🔊 Chỉ TK",
            74,
            "Chỉ bật tiếng tài khoản đang chọn, tắt tất cả tài khoản khác",
            lambda s, e: self.solo_active_audio(),
        )
        self.btn_batch_img_login = self._make_toolbar_btn(
            "📷 ĐN ảnh",
            84,
            "Quét ảnh danh sách CCCD, tự động mở đủ tab và đăng nhập hàng loạt",
            lambda s, e: self.prompt_batch_image_login(),
            bg=Color.FromArgb(255, 79, 70, 229),
            fg=Color.White,
            bold=True,
        )
        self.btn_batch_img_login.FlatAppearance.BorderColor = Color.FromArgb(255, 99, 102, 241)
        self.btn_batch_img_login.FlatAppearance.MouseOverBackColor = Color.FromArgb(255, 67, 56, 202)
        self.btn_mobile = self._make_toolbar_btn(
            "📱 Điện thoại",
            94,
            "Tạo link & mã QR chia sẻ màn hình học lên điện thoại",
            lambda s, e: self.show_mobile_share_dialog(),
            bold=True,
        )
        self.btn_timer_panel = self._make_toolbar_btn(
            "⏱",
            34,
            "Ẩn/Hiện bảng giờ bài học đếm ngược mm:ss bên phải (Ctrl+T)",
            lambda s, e: self.toggle_timer_panel(),
            bold=True,
        )
        self.btn_tools = self._make_toolbar_btn(
            "⋯",
            32,
            "Tùy chọn thêm: Mở hết, Nút to, Giữ vị trí, Toàn khung (F11)",
            lambda s, e: self._show_tools_menu(),
            bold=True,
        )
        self.btn_help = self._make_toolbar_btn(
            "?",
            30,
            "Hướng dẫn & Phím tắt",
            lambda s, e: self.show_help_dialog(),
            bold=True,
        )

        for ctrl in [
            self.btn_toggle_sb,
            self.btn_nav_back,
            self.btn_nav_fwd,
            self.btn_nav_reload,
            self.btn_nav_home,
            self.btn_courses,
            self.btn_lesson_prev,
            self.btn_lesson_next,
            self.txt_url,
            *self.layout_buttons.values(),
            self.btn_page_prev,
            self.lbl_page,
            self.btn_page_next,
            self.btn_return_grid,
            self.lbl_zoom,
            self.cmb_zoom,
            self.btn_mute_all,
            self.btn_solo_audio,
            self.btn_batch_img_login,
            self.btn_mobile,
            self.btn_timer_panel,
            self.btn_tools,
            self.btn_help,
        ]:
            self.toolbar_panel.Controls.Add(ctrl)

        self._build_tools_menu()

    def _build_tools_menu(self) -> None:
        self.tools_menu = WinForms.ContextMenuStrip()
        self.tools_items: dict[str, WinForms.ToolStripMenuItem] = {}

        def add_item(
            key: str,
            text: str,
            handler: Callable[[object, object], None],
            checkable: bool = False,
        ) -> None:
            item = WinForms.ToolStripMenuItem(text)
            item.CheckOnClick = False
            if checkable:
                item.Checked = False
            item.Click += handler
            self._keep_handlers.append(handler)
            self.tools_menu.Items.Add(item)
            self.tools_items[key] = item

        add_item(
            "batch_img_login",
            "📷 Đăng nhập hàng loạt từ ảnh CCCD",
            lambda s, e: self.prompt_batch_image_login(),
        )
        add_item(
            "preload",
            "⚡ Mở sẵn tất cả tài khoản",
            lambda s, e: self.preload_all_accounts(),
        )
        add_item(
            "longest",
            "⏱ Nhảy tới bài sắp xong (Ctrl+Space)",
            lambda s, e: self.jump_to_longest_waiting(),
        )
        self.tools_menu.Items.Add(WinForms.ToolStripSeparator())
        add_item(
            "web_boost",
            "🔍 Phóng to nút bấm web khi chia lưới",
            lambda s, e: self.toggle_web_button_boost(),
            checkable=True,
        )
        add_item(
            "pin_scroll",
            "📌 Giữ vị trí nút chuyển bài",
            lambda s, e: self.toggle_pin_scroll(),
            checkable=True,
        )
        add_item(
            "auto_sort",
            "↕ Tự xếp tab theo giờ (00:00 lên đầu)",
            lambda s, e: self.toggle_auto_sort_by_timer(),
            checkable=True,
        )
        self.tools_menu.Items.Add(WinForms.ToolStripSeparator())
        add_item(
            "timer",
            "⏱ Bảng giờ bài học (Ctrl+T)",
            lambda s, e: self.toggle_timer_panel(),
            checkable=True,
        )
        add_item(
            "focus",
            "⤢ Toàn khung gọn (F11)",
            lambda s, e: self.toggle_focus_mode(),
            checkable=True,
        )

    def _show_tools_menu(self) -> None:
        self._sync_web_boost_button()
        self._sync_pin_scroll_button()
        self._sync_auto_sort_button()
        self._sync_timer_panel_button()
        self._sync_focus_button()
        self.tools_menu.Show(self.btn_tools, Point(0, self.btn_tools.Height))

    def _layout_toolbar_controls(self) -> None:
        w = self.toolbar_panel.ClientSize.Width
        y_btn = 8
        y_txt = 12
        compact_tb = w < 1140
        ultra_compact = w < 980

        if not self._batch_login_queue:
            if w < 1080:
                self.btn_batch_img_login.Text = "📷 ĐN"
                self.btn_batch_img_login.Width = 58
            else:
                self.btn_batch_img_login.Text = "📷 ĐN ảnh"
                self.btn_batch_img_login.Width = 84

        if ultra_compact:
            self.btn_mute_all.Text = "🔇"
            self.btn_mute_all.Width = 34
            self.btn_solo_audio.Text = "🔊"
            self.btn_solo_audio.Width = 34
            self.btn_mobile.Text = "📱"
            self.btn_mobile.Width = 34
        else:
            self.btn_mute_all.Text = "🔇 Tắt hết"
            self.btn_mute_all.Width = 70
            self.btn_solo_audio.Text = "🔊 Chỉ TK"
            self.btn_solo_audio.Width = 74
            self.btn_mobile.Text = "📱 Điện thoại"
            self.btn_mobile.Width = 94

        # Left side
        x = 8
        for ctrl, gap in [
            (self.btn_toggle_sb, 6),
            (self.btn_nav_back, 3),
            (self.btn_nav_fwd, 3),
            (self.btn_nav_reload, 3),
            (self.btn_nav_home, 6),
        ]:
            ctrl.Location = Point(x, y_btn)
            x += ctrl.Width + gap
        home_right = x

        # Right side (pack right-to-left)
        show_zoom_lbl = w >= 1260
        self.lbl_zoom.Visible = show_zoom_lbl
        rx = w - 8
        right_items = [
            (self.btn_help, 0),
            (self.btn_tools, 4),
            (self.btn_timer_panel, 4),
            (self.btn_mobile, 4),
            (self.btn_batch_img_login, 4),
            (self.btn_solo_audio, 4),
            (self.btn_mute_all, 4),
            (self.cmb_zoom, 4 if show_zoom_lbl else 6),
        ]
        if show_zoom_lbl:
            right_items.append((self.lbl_zoom, 2))
        for ctrl, gap in right_items:
            rx -= ctrl.Width
            cy = y_txt if ctrl is self.cmb_zoom else y_btn
            ctrl.Location = Point(rx, cy)
            rx -= gap

        # Pagination cluster (optional) or quick-return button
        mode = self.store.layout_mode
        ordered = self.get_ordered_accounts()
        if mode == "focus":
            _, _, _, total_pages = self.store.get_focus_slice(
                self.store.active_account_id,
                self._page_index,
                accounts_override=ordered,
            )
        else:
            _, _, total_pages = self.store.get_visible_slice(
                mode,
                self._page_index,
                accounts_override=ordered,
            )
        show_pager = mode != "1x1" and total_pages > 1
        self.btn_page_prev.Visible = show_pager
        self.lbl_page.Visible = show_pager
        self.btn_page_next.Visible = show_pager
        pager_w = 32 if compact_tb else 38
        self.btn_page_prev.Width = pager_w
        self.btn_page_next.Width = pager_w
        self.lbl_page.Width = 42 if compact_tb else 48
        if show_pager:
            rx -= 6
            for ctrl, gap in [
                (self.btn_page_next, 2),
                (self.lbl_page, 2),
                (self.btn_page_prev, 6),
            ]:
                rx -= ctrl.Width
                ctrl.Location = Point(rx, y_btn)
                rx -= gap
        elif self.btn_return_grid.Visible:
            rx -= 6
            rx -= self.btn_return_grid.Width
            self.btn_return_grid.Location = Point(rx, y_btn)

        # Layout buttons immediately before right cluster
        rx -= 6
        layout_gap = 2 if compact_tb else 3
        for m in ("3x3", "4x2", "3x2", "2x2", "2x1", "focus", "1x1"):
            btn = self.layout_buttons[m]
            if compact_tb:
                btn.Width = 40 if m == "focus" else 34
            else:
                btn.Width = 46 if m == "focus" else 40
            rx -= btn.Width
            btn.Location = Point(rx, y_btn)
            rx -= layout_gap
        layout_left = rx - 6

        # External course selector + web lesson switch buttons placed safely between Home and layout cluster
        avail_after_home = layout_left - home_right
        if avail_after_home >= 314:
            self.btn_courses.Visible = True
            self.btn_courses.Text = "📚 Môn học ▾"
            self.btn_courses.Width = 98
            self.btn_courses.Location = Point(home_right, y_btn)
            cur_x = home_right + self.btn_courses.Width + 3
            self.btn_lesson_prev.Visible = True
            self.btn_lesson_prev.Location = Point(cur_x, y_btn)
            self.btn_lesson_next.Visible = True
            self.btn_lesson_next.Width = 96
            self.btn_lesson_next.Location = Point(
                cur_x + self.btn_lesson_prev.Width + 3, y_btn
            )
            self._toolbar_lesson_next_full = True
            url_left = cur_x + self.btn_lesson_prev.Width + 3 + self.btn_lesson_next.Width + 6
        elif avail_after_home >= 244:
            self.btn_courses.Visible = True
            self.btn_courses.Text = "📚 Môn"
            self.btn_courses.Width = 64
            self.btn_courses.Location = Point(home_right, y_btn)
            cur_x = home_right + self.btn_courses.Width + 3
            self.btn_lesson_prev.Visible = True
            self.btn_lesson_prev.Location = Point(cur_x, y_btn)
            self.btn_lesson_next.Visible = True
            self.btn_lesson_next.Width = 96
            self.btn_lesson_next.Location = Point(
                cur_x + self.btn_lesson_prev.Width + 3, y_btn
            )
            self._toolbar_lesson_next_full = True
            url_left = cur_x + self.btn_lesson_prev.Width + 3 + self.btn_lesson_next.Width + 6
        elif avail_after_home >= 150:
            self.btn_courses.Visible = True
            self.btn_courses.Text = "📚"
            self.btn_courses.Width = 34
            self.btn_courses.Location = Point(home_right, y_btn)
            cur_x = home_right + self.btn_courses.Width + 3
            self.btn_lesson_prev.Visible = True
            self.btn_lesson_prev.Location = Point(cur_x, y_btn)
            self.btn_lesson_next.Visible = True
            self.btn_lesson_next.Width = 36
            self.btn_lesson_next.Location = Point(
                cur_x + self.btn_lesson_prev.Width + 3, y_btn
            )
            self._toolbar_lesson_next_full = False
            url_left = cur_x + self.btn_lesson_prev.Width + 3 + self.btn_lesson_next.Width + 6
        elif avail_after_home >= 80:
            self.btn_courses.Visible = True
            self.btn_courses.Text = "📚"
            self.btn_courses.Width = 34
            self.btn_courses.Location = Point(home_right, y_btn)
            cur_x = home_right + self.btn_courses.Width + 3
            self.btn_lesson_prev.Visible = False
            self.btn_lesson_next.Visible = True
            self.btn_lesson_next.Width = 36
            self.btn_lesson_next.Location = Point(cur_x, y_btn)
            self._toolbar_lesson_next_full = False
            url_left = cur_x + self.btn_lesson_next.Width + 6
        elif avail_after_home >= 42:
            self.btn_courses.Visible = False
            self.btn_lesson_prev.Visible = False
            self.btn_lesson_next.Visible = True
            self.btn_lesson_next.Width = 36
            self.btn_lesson_next.Location = Point(home_right, y_btn)
            self._toolbar_lesson_next_full = False
            url_left = home_right + self.btn_lesson_next.Width + 6
        else:
            self.btn_courses.Visible = False
            self.btn_lesson_prev.Visible = False
            self.btn_lesson_next.Visible = False
            self._toolbar_lesson_next_full = False
            url_left = home_right

        # URL box fills remaining gap safely
        url_avail = layout_left - url_left
        self.txt_url.Visible = url_avail >= 60
        if self.txt_url.Visible:
            self.txt_url.Location = Point(url_left, y_txt)
            self.txt_url.Width = url_avail
        self._update_toolbar_lesson_nav()

    def _build_timer_panel(self) -> None:
        self.timer_panel = WinForms.Panel()
        self.timer_panel.Dock = WinForms.DockStyle.Right
        self.timer_panel.Width = 238
        self.timer_panel.BackColor = _SIDEBAR_BG
        set_double_buffered(self.timer_panel)

        left_border = WinForms.Panel()
        left_border.Dock = WinForms.DockStyle.Left
        left_border.Width = 1
        left_border.BackColor = Color.FromArgb(255, 30, 41, 59)

        tp_header = WinForms.Panel()
        tp_header.Dock = WinForms.DockStyle.Top
        tp_header.Height = 124
        tp_header.BackColor = _SIDEBAR_BG

        lbl_tp_title = WinForms.Label()
        lbl_tp_title.Text = "⏱ GIỜ BÀI HỌC"
        lbl_tp_title.Location = Point(12, 10)
        lbl_tp_title.Size = Size(184, 22)
        lbl_tp_title.ForeColor = _SIDEBAR_TEXT
        lbl_tp_title.Font = Font("Segoe UI", 9.5, FontStyle.Bold)

        btn_tp_close = WinForms.Button()
        btn_tp_close.Text = "✕"
        btn_tp_close.Location = Point(202, 8)
        btn_tp_close.Size = Size(26, 24)
        btn_tp_close.FlatStyle = WinForms.FlatStyle.Flat
        btn_tp_close.FlatAppearance.BorderSize = 0
        btn_tp_close.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
        btn_tp_close.BackColor = _SIDEBAR_BG
        btn_tp_close.ForeColor = _SIDEBAR_MUTED
        btn_tp_close.Font = Font("Segoe UI", 8.5, FontStyle.Bold)
        btn_tp_close.Cursor = WinForms.Cursors.Hand
        btn_tp_close.TabStop = False
        h_tp_close = lambda s, e: self.toggle_timer_panel()
        btn_tp_close.Click += h_tp_close
        self._keep_handlers.append(h_tp_close)
        self.tool_tip.SetToolTip(btn_tp_close, "Ẩn bảng đồng hồ (Ctrl+T)")

        lbl_rem = WinForms.Label()
        lbl_rem.Text = "Cảnh báo sắp hết:"
        lbl_rem.Location = Point(12, 36)
        lbl_rem.Size = Size(130, 16)
        lbl_rem.ForeColor = _SIDEBAR_MUTED
        lbl_rem.Font = Font("Segoe UI", 7.75)

        self._reminder_buttons = {}
        x_rem = 12
        for minutes, label in [(0, "Tắt"), (1, "1p"), (2, "2p"), (3, "3p"), (5, "5p")]:
            btn = WinForms.Button()
            btn.Text = label
            btn.Location = Point(x_rem, 54)
            btn.Size = Size(40, 22)
            btn.FlatStyle = WinForms.FlatStyle.Flat
            btn.FlatAppearance.BorderSize = 1
            btn.FlatAppearance.BorderColor = Color.FromArgb(255, 51, 65, 85)
            btn.BackColor = _SIDEBAR_CARD
            btn.ForeColor = _SIDEBAR_TEXT
            btn.Font = Font("Segoe UI", 7.75, FontStyle.Bold)
            btn.Cursor = WinForms.Cursors.Hand
            btn.TabStop = False
            h_rem = lambda s, e, m=minutes: self.set_reminder_minutes(m)
            btn.Click += h_rem
            self._keep_handlers.append(h_rem)
            self._reminder_buttons[minutes] = btn
            tp_header.Controls.Add(btn)
            x_rem += 43

        lbl_tp_sub = WinForms.Label()
        lbl_tp_sub.Text = "Đếm ngược trực tiếp từ bài đang chạy về 00:00"
        lbl_tp_sub.Location = Point(12, 79)
        lbl_tp_sub.Size = Size(216, 15)
        lbl_tp_sub.ForeColor = _SIDEBAR_MUTED
        lbl_tp_sub.Font = Font("Segoe UI", 7.25)

        self.btn_auto_sort = WinForms.Button()
        self.btn_auto_sort.Text = "↕ Xếp: 00:00 đầu • Ít → Nhiều"
        self.btn_auto_sort.Location = Point(12, 96)
        self.btn_auto_sort.Size = Size(214, 24)
        self.btn_auto_sort.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_auto_sort.FlatAppearance.BorderSize = 1
        self.btn_auto_sort.FlatAppearance.BorderColor = _SIDEBAR_ACCENT
        self.btn_auto_sort.BackColor = _SIDEBAR_BTN_PRIMARY
        self.btn_auto_sort.ForeColor = Color.White
        self.btn_auto_sort.Font = Font("Segoe UI", 7.75, FontStyle.Bold)
        self.btn_auto_sort.Cursor = WinForms.Cursors.Hand
        self.btn_auto_sort.TabStop = False
        h_sort = lambda s, e: self.toggle_auto_sort_by_timer()
        self.btn_auto_sort.Click += h_sort
        self._keep_handlers.append(h_sort)
        self.tool_tip.SetToolTip(
            self.btn_auto_sort,
            "Bật/Tắt tự động đưa tab về 00:00 lên đầu và xếp thời gian từ ít tới nhiều",
        )

        tp_div_top = WinForms.Panel()
        tp_div_top.Dock = WinForms.DockStyle.Bottom
        tp_div_top.Height = 1
        tp_div_top.BackColor = _SIDEBAR_CARD

        tp_header.Controls.Add(lbl_tp_title)
        tp_header.Controls.Add(btn_tp_close)
        tp_header.Controls.Add(lbl_rem)
        tp_header.Controls.Add(lbl_tp_sub)
        tp_header.Controls.Add(self.btn_auto_sort)
        tp_header.Controls.Add(tp_div_top)

        tp_footer = WinForms.Panel()
        tp_footer.Dock = WinForms.DockStyle.Bottom
        tp_footer.Height = 82
        tp_footer.BackColor = _SIDEBAR_BG

        tp_div_bot = WinForms.Panel()
        tp_div_bot.Dock = WinForms.DockStyle.Top
        tp_div_bot.Height = 1
        tp_div_bot.BackColor = _SIDEBAR_CARD

        self.btn_timer_switch_all = WinForms.Button()
        self.btn_timer_switch_all.Text = "⏭ Chuyển bài tất cả"
        self.btn_timer_switch_all.Location = Point(10, 8)
        self.btn_timer_switch_all.Size = Size(218, 30)
        self.btn_timer_switch_all.FlatStyle = WinForms.FlatStyle.Flat
        self.btn_timer_switch_all.FlatAppearance.BorderSize = 0
        self.btn_timer_switch_all.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
        self.btn_timer_switch_all.BackColor = _SIDEBAR_CARD
        self.btn_timer_switch_all.ForeColor = _SIDEBAR_MUTED
        self.btn_timer_switch_all.Font = Font("Segoe UI", 8.5, FontStyle.Bold)
        self.btn_timer_switch_all.Cursor = WinForms.Cursors.Hand
        self.btn_timer_switch_all.TabStop = False
        self.btn_timer_switch_all.Enabled = False
        h_tsa = lambda s, e: self.switch_all_open_lessons("next")
        self.btn_timer_switch_all.Click += h_tsa
        self._keep_handlers.append(h_tsa)
        self.tool_tip.SetToolTip(
            self.btn_timer_switch_all,
            "Chuyển bài tiếp cho tất cả tài khoản đang mở đủ điều kiện (Ctrl+Shift+→)",
        )

        btn_reset_all = WinForms.Button()
        btn_reset_all.Text = "↻ Đồng bộ hết"
        btn_reset_all.Location = Point(10, 44)
        btn_reset_all.Size = Size(106, 30)
        btn_reset_all.FlatStyle = WinForms.FlatStyle.Flat
        btn_reset_all.FlatAppearance.BorderSize = 0
        btn_reset_all.BackColor = _SIDEBAR_CARD
        btn_reset_all.ForeColor = _SIDEBAR_TEXT
        btn_reset_all.Font = Font("Segoe UI", 8.25, FontStyle.Bold)
        btn_reset_all.Cursor = WinForms.Cursors.Hand
        btn_reset_all.TabStop = False
        h_ra = lambda s, e: self.sync_all_lesson_timers()
        btn_reset_all.Click += h_ra
        self._keep_handlers.append(h_ra)

        btn_jump_long = WinForms.Button()
        btn_jump_long.Text = "⏱ Sắp xong"
        btn_jump_long.Location = Point(122, 44)
        btn_jump_long.Size = Size(106, 30)
        btn_jump_long.FlatStyle = WinForms.FlatStyle.Flat
        btn_jump_long.FlatAppearance.BorderSize = 0
        btn_jump_long.BackColor = _SIDEBAR_BTN_PRIMARY
        btn_jump_long.ForeColor = Color.White
        btn_jump_long.Font = Font("Segoe UI", 8.25, FontStyle.Bold)
        btn_jump_long.Cursor = WinForms.Cursors.Hand
        btn_jump_long.TabStop = False
        h_jl = lambda s, e: self.jump_to_longest_waiting()
        btn_jump_long.Click += h_jl
        self._keep_handlers.append(h_jl)

        tp_footer.Controls.Add(tp_div_bot)
        tp_footer.Controls.Add(self.btn_timer_switch_all)
        tp_footer.Controls.Add(btn_reset_all)
        tp_footer.Controls.Add(btn_jump_long)

        self.timer_list_panel = WinForms.Panel()
        self.timer_list_panel.Dock = WinForms.DockStyle.Fill
        self.timer_list_panel.AutoScroll = True
        self.timer_list_panel.BackColor = _SIDEBAR_BG
        set_double_buffered(self.timer_list_panel)

        h_tl_resize = lambda s, e: self._reposition_timer_rows()
        self.timer_list_panel.Resize += h_tl_resize
        self._keep_handlers.append(h_tl_resize)

        self.timer_panel.Controls.Add(self.timer_list_panel)
        self.timer_panel.Controls.Add(tp_footer)
        self.timer_panel.Controls.Add(tp_header)
        self.timer_panel.Controls.Add(left_border)
        self.timer_list_panel.BringToFront()

    def _render_timer_rows(self) -> None:
        if self.IsDisposed:
            return
        self.timer_list_panel.SuspendLayout()
        for info in self._timer_rows.values():
            try:
                info["panel"].Dispose()
            except Exception:
                pass
        self._timer_rows.clear()
        self.timer_list_panel.Controls.Clear()

        for idx, acc in enumerate(self.store.accounts, start=1):
            row = WinForms.Panel()
            row.Height = 58
            row.BackColor = _SIDEBAR_CARD
            row.Cursor = WinForms.Cursors.Hand
            set_double_buffered(row)

            stripe = WinForms.Panel()
            stripe.Dock = WinForms.DockStyle.Left
            stripe.Width = 4
            stripe.BackColor = Color.Transparent

            lbl_name = WinForms.Label()
            lbl_name.Text = f"#{idx} {acc.name}"
            lbl_name.Location = Point(10, 7)
            lbl_name.Size = Size(124, 19)
            lbl_name.ForeColor = _SIDEBAR_TEXT
            lbl_name.Font = Font("Segoe UI", 8.5, FontStyle.Bold)
            lbl_name.AutoEllipsis = True
            lbl_name.Cursor = WinForms.Cursors.Hand

            lbl_clock = WinForms.Label()
            lbl_clock.Text = "--:--"
            lbl_clock.Location = Point(132, 5)
            lbl_clock.Size = Size(82, 22)
            lbl_clock.ForeColor = _SIDEBAR_MUTED
            lbl_clock.Font = Font("Consolas", 11.0, FontStyle.Bold)
            lbl_clock.TextAlign = ContentAlignment.MiddleRight
            lbl_clock.Cursor = WinForms.Cursors.Hand

            lbl_status = WinForms.Label()
            lbl_status.Text = "Chưa mở"
            lbl_status.Location = Point(10, 27)
            lbl_status.Size = Size(166, 15)
            lbl_status.ForeColor = _SIDEBAR_MUTED
            lbl_status.Font = Font("Segoe UI", 7.5)
            lbl_status.AutoEllipsis = True
            lbl_status.Cursor = WinForms.Cursors.Hand

            prog_bg = WinForms.Panel()
            prog_bg.Location = Point(10, 46)
            prog_bg.Size = Size(166, 4)
            prog_bg.BackColor = Color.FromArgb(255, 15, 23, 42)

            prog_fill = WinForms.Panel()
            prog_fill.Location = Point(0, 0)
            prog_fill.Size = Size(0, 4)
            prog_fill.BackColor = _SIDEBAR_ACCENT
            prog_bg.Controls.Add(prog_fill)

            btn_courses = WinForms.Button()
            btn_courses.Text = "📚"
            btn_courses.Location = Point(124, 28)
            btn_courses.Size = Size(26, 22)
            btn_courses.FlatStyle = WinForms.FlatStyle.Flat
            btn_courses.FlatAppearance.BorderSize = 0
            btn_courses.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
            btn_courses.BackColor = _SIDEBAR_CARD
            btn_courses.ForeColor = _SIDEBAR_TEXT
            btn_courses.Font = Font("Segoe UI", 8.25)
            btn_courses.Cursor = WinForms.Cursors.Hand
            btn_courses.TabStop = False
            h_crs = lambda s, e, aid=acc.id: self._open_timer_row_courses_menu(aid)
            btn_courses.Click += h_crs
            self._keep_handlers.append(h_crs)
            self.tool_tip.SetToolTip(btn_courses, "Chọn môn học EcoTek")

            btn_next = WinForms.Button()
            btn_next.Text = "⏭"
            btn_next.Location = Point(152, 28)
            btn_next.Size = Size(28, 22)
            btn_next.FlatStyle = WinForms.FlatStyle.Flat
            btn_next.FlatAppearance.BorderSize = 0
            btn_next.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
            btn_next.BackColor = _SIDEBAR_CARD
            btn_next.ForeColor = _SIDEBAR_MUTED
            btn_next.Font = Font("Segoe UI", 8.25, FontStyle.Bold)
            btn_next.Cursor = WinForms.Cursors.Hand
            btn_next.TabStop = False
            btn_next.Enabled = False
            h_next = lambda s, e: self.switch_all_open_lessons("next")
            btn_next.Click += h_next
            self._keep_handlers.append(h_next)
            self.tool_tip.SetToolTip(
                btn_next, "Chuyển bài tiếp cho tất cả tài khoản đang mở đủ điều kiện"
            )

            btn_reset = WinForms.Button()
            btn_reset.Text = "↻"
            btn_reset.Location = Point(182, 28)
            btn_reset.Size = Size(24, 22)
            btn_reset.FlatStyle = WinForms.FlatStyle.Flat
            btn_reset.FlatAppearance.BorderSize = 0
            btn_reset.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
            btn_reset.BackColor = _SIDEBAR_CARD
            btn_reset.ForeColor = _SIDEBAR_SUB
            btn_reset.Font = Font("Segoe UI", 8.5, FontStyle.Bold)
            btn_reset.Cursor = WinForms.Cursors.Hand
            btn_reset.TabStop = False
            h_rst = lambda s, e, aid=acc.id: self._reset_single_timer(aid)
            btn_reset.Click += h_rst
            self._keep_handlers.append(h_rst)
            self.tool_tip.SetToolTip(btn_reset, "Đồng bộ lại giờ từ bài đang chạy")

            h_click = lambda s, e, aid=acc.id: self.activate_account(aid, ensure_visible=True)
            self._keep_handlers.append(h_click)
            for w in (row, stripe, lbl_name, lbl_clock, lbl_status, prog_bg, prog_fill):
                w.Click += h_click

            row.Controls.Add(stripe)
            row.Controls.Add(lbl_name)
            row.Controls.Add(lbl_clock)
            row.Controls.Add(lbl_status)
            row.Controls.Add(prog_bg)
            row.Controls.Add(btn_courses)
            row.Controls.Add(btn_next)
            row.Controls.Add(btn_reset)
            self.timer_list_panel.Controls.Add(row)
            self._timer_rows[acc.id] = {
                "panel": row,
                "stripe": stripe,
                "lbl_name": lbl_name,
                "lbl_clock": lbl_clock,
                "lbl_status": lbl_status,
                "prog_bg": prog_bg,
                "prog_fill": prog_fill,
                "btn_courses": btn_courses,
                "btn_next": btn_next,
                "btn_reset": btn_reset,
            }

        self._reposition_timer_rows()
        self._update_timer_rows_visuals()
        self.timer_list_panel.ResumeLayout(True)

    def _reposition_timer_rows(self) -> None:
        avail_w = max(160, self.timer_list_panel.ClientSize.Width - 14)
        y = 8 + int(self.timer_list_panel.AutoScrollPosition.Y)
        for acc in self.get_ordered_accounts():
            info = self._timer_rows.get(acc.id)
            if info is None:
                continue
            row = info["panel"]
            row.Location = Point(7, y)
            row.Width = avail_w
            info["lbl_clock"].Location = Point(avail_w - 86, 5)
            info["lbl_name"].Width = max(60, avail_w - 98)
            info["lbl_status"].Width = max(54, avail_w - 96)
            info["prog_bg"].Width = max(54, avail_w - 96)
            info["btn_courses"].Location = Point(avail_w - 84, 28)
            info["btn_next"].Location = Point(avail_w - 56, 28)
            info["btn_reset"].Location = Point(avail_w - 26, 28)
            y += 64

    def _update_timer_rows_visuals(self) -> None:
        for idx, acc in enumerate(self.get_ordered_accounts(), start=1):
            info = self._timer_rows.get(acc.id)
            if info is None or info["panel"].IsDisposed:
                continue
            pane = self._panes.get(acc.id)
            is_active = acc.id == self.store.active_account_id
            is_init = bool(pane is not None and pane.is_initialized)
            has_timer = bool(pane is not None and is_init and pane.has_lesson_timer())
            is_finished = bool(pane is not None and is_init and pane.is_lesson_finished())
            is_paused = bool(pane is not None and is_init and pane.is_lesson_paused())
            needs_attn = bool(
                pane is not None
                and is_init
                and pane.lesson_needs_attention(self.store.reminder_minutes)
            )

            if is_active:
                bg = _SIDEBAR_CARD_ACTIVE
            elif is_finished:
                bg = Color.FromArgb(255, 20, 48, 36)
            else:
                bg = _SIDEBAR_CARD
            if info["panel"].BackColor != bg:
                info["panel"].BackColor = bg
            if info["btn_courses"].BackColor != bg:
                info["btn_courses"].BackColor = bg
            if info["btn_reset"].BackColor != bg:
                info["btn_reset"].BackColor = bg

            if is_finished:
                stripe_col = Color.FromArgb(255, 34, 197, 94)
            elif is_paused:
                stripe_col = Color.FromArgb(255, 251, 146, 60)
            elif needs_attn:
                stripe_col = Color.FromArgb(255, 245, 158, 11)
            elif is_active:
                stripe_col = _SIDEBAR_ACCENT
            else:
                stripe_col = Color.Transparent
            if info["stripe"].BackColor != stripe_col:
                info["stripe"].BackColor = stripe_col

            name_txt = f"#{idx} {acc.name}"
            if info["lbl_name"].Text != name_txt:
                info["lbl_name"].Text = name_txt

            if not is_init or not has_timer:
                clock_txt = "--:--"
            elif is_paused:
                clock_txt = f"⏸ {pane.format_countdown_mmss()}"
            else:
                clock_txt = pane.format_countdown_mmss()
            if info["lbl_clock"].Text != clock_txt:
                info["lbl_clock"].Text = clock_txt

            if not is_init or not has_timer:
                clock_col = _SIDEBAR_MUTED
            elif is_finished:
                clock_col = Color.FromArgb(255, 74, 222, 128)
            elif is_paused:
                clock_col = Color.FromArgb(255, 251, 146, 60)
            elif needs_attn:
                clock_col = Color.FromArgb(255, 253, 224, 71)
            elif is_active:
                clock_col = Color.White
            else:
                clock_col = Color.FromArgb(255, 147, 197, 253)
            if info["lbl_clock"].ForeColor != clock_col:
                info["lbl_clock"].ForeColor = clock_col

            if not is_init:
                sub_txt = "Chưa mở"
            elif pane is not None and pane.lesson_status_note():
                sub_txt = pane.lesson_status_note()
            elif pane is not None and pane.page_title:
                sub_txt = pane.page_title
            else:
                sub_txt = "Chưa vào bài học"
            if info["lbl_status"].Text != sub_txt:
                info["lbl_status"].Text = sub_txt

            bg_w = max(1, int(info["prog_bg"].Width))
            if not is_init or not has_timer:
                fill_w = 0
            else:
                fill_w = int(round(bg_w * pane.lesson_progress_ratio()))
            if info["prog_fill"].Width != fill_w:
                info["prog_fill"].Width = fill_w

            if is_finished:
                fill_col = Color.FromArgb(255, 34, 197, 94)
            elif is_paused:
                fill_col = Color.FromArgb(255, 251, 146, 60)
            elif needs_attn:
                fill_col = Color.FromArgb(255, 245, 158, 11)
            else:
                fill_col = _SIDEBAR_ACCENT
            if info["prog_fill"].BackColor != fill_col:
                info["prog_fill"].BackColor = fill_col

            can_next = bool(pane is not None and pane.can_next_lesson)
            has_next = bool(pane is not None and pane.has_next_lesson)
            btn_next = info["btn_next"]
            if btn_next.Enabled != can_next:
                btn_next.Enabled = can_next
            if can_next and is_finished:
                next_bg = Color.FromArgb(255, 22, 163, 74)
                next_hover = Color.FromArgb(255, 34, 197, 94)
                next_fg = Color.White
            elif can_next:
                next_bg = Color.FromArgb(255, 37, 99, 235)
                next_hover = Color.FromArgb(255, 59, 130, 246)
                next_fg = Color.White
            else:
                next_bg = bg
                next_hover = _SIDEBAR_BTN_SECONDARY
                next_fg = Color.FromArgb(255, 100, 116, 139)
            if btn_next.BackColor != next_bg:
                btn_next.BackColor = next_bg
            if btn_next.FlatAppearance.MouseOverBackColor != next_hover:
                btn_next.FlatAppearance.MouseOverBackColor = next_hover
            if btn_next.ForeColor != next_fg:
                btn_next.ForeColor = next_fg

            if can_next:
                lbl_n = pane.next_lesson_label or "Bài tiếp"
                next_tip = f"Chuyển bài tiếp cho tất cả TK đang mở đủ điều kiện ({lbl_n})"
            elif has_next:
                next_tip = "Nút chuyển bài trên web đang khóa (chờ hết giờ)"
            else:
                next_tip = "Chưa có nút chuyển bài trên trang này"
            if getattr(btn_next, "_last_tip", "") != next_tip:
                setattr(btn_next, "_last_tip", next_tip)
                self.tool_tip.SetToolTip(btn_next, next_tip)

            btn_crs = info["btn_courses"]
            if pane is not None and pane.course_list.current_course_title:
                crs_tip = f"Chọn môn học (Đang học: {pane.course_list.current_course_title})"
            elif pane is not None and pane.course_list.courses:
                crs_tip = f"Chọn môn học EcoTek ({len(pane.course_list.courses)} môn)"
            else:
                crs_tip = "Chọn môn học EcoTek"
            if getattr(btn_crs, "_last_tip", "") != crs_tip:
                setattr(btn_crs, "_last_tip", crs_tip)
                self.tool_tip.SetToolTip(btn_crs, crs_tip)

    def _sync_reminder_buttons(self) -> None:
        current = self.store.reminder_minutes
        for val, btn in self._reminder_buttons.items():
            if val == current:
                btn.BackColor = _SIDEBAR_BTN_PRIMARY
                btn.ForeColor = Color.White
                btn.FlatAppearance.BorderColor = _SIDEBAR_ACCENT
            else:
                btn.BackColor = _SIDEBAR_CARD
                btn.ForeColor = _SIDEBAR_MUTED
                btn.FlatAppearance.BorderColor = Color.FromArgb(255, 51, 65, 85)

    def _sync_timer_panel_button(self) -> None:
        if self.IsDisposed:
            return
        is_open = bool(self.timer_panel.Visible)
        if is_open:
            self.btn_timer_panel.BackColor = _TOOLBAR_BTN_ACTIVE
            self.btn_timer_panel.ForeColor = Color.White
            self.btn_timer_panel.FlatAppearance.BorderColor = _TOOLBAR_BTN_ACTIVE
            self.btn_timer_panel.FlatAppearance.MouseOverBackColor = _TOOLBAR_BTN_ACTIVE
        else:
            self.btn_timer_panel.BackColor = _TOOLBAR_BTN_BG
            self.btn_timer_panel.ForeColor = _TOOLBAR_TEXT
            self.btn_timer_panel.FlatAppearance.BorderColor = _TOOLBAR_BORDER
            self.btn_timer_panel.FlatAppearance.MouseOverBackColor = _TOOLBAR_BTN_HOVER
        if hasattr(self, "tools_items") and "timer" in self.tools_items:
            self.tools_items["timer"].Checked = is_open

    def toggle_timer_panel(self) -> None:
        new_open = not self.timer_panel.Visible
        self.timer_panel.Visible = new_open
        self.store.timer_panel_open = new_open
        self.store.save()
        self._sync_timer_panel_button()
        self.layout_panes()

    def set_reminder_minutes(self, minutes: int) -> int:
        val = self.store.set_reminder_minutes(minutes, save=True)
        self._sync_reminder_buttons()
        self._update_timer_rows_visuals()
        self._update_all_card_visuals()
        return val

    def _reset_single_timer(self, acc_id: str) -> None:
        pane = self._panes.get(acc_id)
        if pane is not None:
            pane.sync_lesson_timer(on_done=self._on_timer_sync_complete)
            pane.sync_lesson_nav(on_done=self._on_nav_sync_complete)
            self._refresh_timer_views()

    def _on_nav_sync_complete(self) -> None:
        if self._closing or self.IsDisposed:
            return
        self._update_timer_rows_visuals()
        self._update_active_ui()

    def _get_open_panes(self) -> list[AccountPane]:
        panes: list[AccountPane] = []
        seen_ids: set[str] = set()
        for acc in self.get_ordered_accounts():
            pane = self._panes.get(acc.id)
            if pane is not None and pane.is_initialized and not pane.IsDisposed:
                panes.append(pane)
                seen_ids.add(acc.id)
        for aid, pane in self._panes.items():
            if (
                aid not in seen_ids
                and pane is not None
                and pane.is_initialized
                and not pane.IsDisposed
            ):
                panes.append(pane)
        return panes

    def _on_pane_lesson_switch(self, acc_id: str, direction: str) -> None:
        self.switch_all_open_lessons(direction)

    def switch_account_lesson(self, acc_id: str, direction: str) -> bool:
        norm = normalize_nav_direction(direction)
        pane = self._panes.get(acc_id)
        if norm is None or pane is None or pane.IsDisposed:
            return False
        return pane.click_lesson_switch(norm)

    def switch_all_open_lessons(self, direction: str) -> int:
        norm = normalize_nav_direction(direction)
        if norm is None:
            return 0
        count = 0
        for pane in self._get_open_panes():
            if pane.click_lesson_switch(norm):
                count += 1
        return count

    def switch_active_lesson(self, direction: str) -> bool:
        return self.switch_all_open_lessons(direction) > 0

    def switch_all_open_lessons_sync(
        self, direction: str, timeout: float = 4.0
    ) -> dict:
        norm = normalize_nav_direction(direction)
        if norm is None:
            return {
                "ok": False,
                "clicked": False,
                "apply_all": True,
                "switched_count": 0,
                "open_count": 0,
                "skipped_count": 0,
                "reason": "invalid_direction",
                "label": "",
                "direction": "",
            }
        done = threading.Event()
        lock = threading.Lock()
        results: list[dict] = []
        open_count_box = [0]
        remaining = [0]

        def _kickoff() -> bool:
            open_panes = self._get_open_panes()
            with lock:
                open_count_box[0] = len(open_panes)
                remaining[0] = len(open_panes)
            if not open_panes:
                done.set()
                return True
            for pane in open_panes:
                called = [False]

                def _make_cb(flag: list[bool]):
                    def _cb(res: dict) -> None:
                        finish_now = False
                        with lock:
                            if flag[0]:
                                return
                            flag[0] = True
                            if isinstance(res, dict):
                                results.append(res)
                            remaining[0] -= 1
                            finish_now = remaining[0] <= 0
                        if finish_now:
                            done.set()

                    return _cb

                pane.click_lesson_switch(norm, on_done=_make_cb(called))
            return True

        started = self.run_on_ui(_kickoff, timeout=2.0)
        if started is None:
            return {
                "ok": False,
                "clicked": False,
                "apply_all": True,
                "switched_count": 0,
                "open_count": 0,
                "skipped_count": 0,
                "reason": "ui_unavailable",
                "label": "",
                "direction": norm,
            }
        done.wait(timeout=timeout)
        with lock:
            snapshot = list(results)
            total_open = open_count_box[0]
        return summarize_batch_lesson_switch(snapshot, norm, open_count=total_open)

    def switch_account_lesson_sync(
        self, acc_id: str, direction: str, timeout: float = 3.0
    ) -> dict:
        norm = normalize_nav_direction(direction)
        if norm is None:
            return {
                "ok": False,
                "clicked": False,
                "reason": "invalid_direction",
                "label": "",
                "direction": "",
            }
        done = threading.Event()
        box: dict = {
            "result": {
                "clicked": False,
                "reason": "timeout",
                "label": "",
                "direction": norm,
            }
        }

        def _cb(res: dict) -> None:
            if isinstance(res, dict):
                box["result"] = res
            done.set()

        def _kickoff() -> bool:
            pane = self._panes.get(acc_id)
            if pane is None or pane.IsDisposed:
                _cb(
                    {
                        "clicked": False,
                        "reason": "account_not_found",
                        "label": "",
                        "direction": norm,
                    }
                )
                return False
            if not pane.is_initialized:
                _cb(
                    {
                        "clicked": False,
                        "reason": "not_initialized",
                        "label": "",
                        "direction": norm,
                    }
                )
                return False
            return pane.click_lesson_switch(norm, on_done=_cb)

        started = self.run_on_ui(_kickoff, timeout=2.0)
        if started is None:
            return {
                "ok": False,
                "clicked": False,
                "reason": "ui_unavailable",
                "label": "",
                "direction": norm,
            }
        done.wait(timeout=timeout)
        res = box["result"]
        clicked = bool(res.get("clicked", False))
        return {
            "ok": clicked,
            "clicked": clicked,
            "reason": str(res.get("reason") or ("ok" if clicked else "unknown")),
            "label": str(res.get("label") or ""),
            "direction": str(res.get("direction") or norm),
        }

    def _open_timer_row_courses_menu(self, acc_id: str) -> None:
        pane = self._panes.get(acc_id)
        info = self._timer_rows.get(acc_id)
        if pane is None or pane.IsDisposed or info is None:
            return
        anchor = info.get("btn_courses")
        pane.show_courses_menu(anchor)

    def _collect_unique_courses(self) -> list[CourseItem]:
        collected: list[CourseItem] = []
        by_url: dict[str, CourseItem] = {}
        ordered_panes: list[AccountPane] = []
        active_pane = self._panes.get(self.store.active_account_id)
        if active_pane is not None:
            ordered_panes.append(active_pane)
        for acc in self.get_ordered_accounts():
            p = self._panes.get(acc.id)
            if p is not None and p is not active_pane:
                ordered_panes.append(p)
        for p in ordered_panes:
            for c in p.course_list.courses:
                clean = normalize_course_url(c.url)
                if not clean:
                    continue
                existing = by_url.get(clean)
                if existing is None:
                    clone = CourseItem(
                        title=c.title,
                        url=c.url,
                        progress_pct=c.progress_pct,
                        completed=c.completed,
                        lessons=list(c.lessons),
                        first_lesson_url=c.first_lesson_url,
                    )
                    by_url[clean] = clone
                    collected.append(clone)
                elif not existing.lessons and c.lessons:
                    existing.lessons = list(c.lessons)
                    existing.first_lesson_url = c.first_lesson_url or c.lessons[0].url
        return collected

    def select_course_for_all_open(
        self, url: str, title: str = "", enter_first_lesson: bool = True
    ) -> int:
        clean = normalize_course_url(url)
        if not clean:
            return 0
        count = 0
        for pane in self._panes.values():
            if not pane.is_initialized or pane.IsDisposed:
                continue
            match = pane.course_list.find_matching_course(clean, title)
            target = match.url if match is not None else clean
            eff_title = match.title if match is not None else title
            if pane.select_course(
                target, title=eff_title, enter_first_lesson=enter_first_lesson
            ):
                count += 1
        return count

    def refresh_courses_for_all_open(self) -> int:
        count = 0
        for pane in self._panes.values():
            if pane.is_initialized and not pane.IsDisposed:
                pane.sync_courses(force=True)
                count += 1
        return count

    def show_toolbar_courses_menu(self) -> None:
        if self._closing or self.IsDisposed:
            return
        self.toolbar_courses_menu.SuspendLayout()
        self._toolbar_course_handlers.clear()
        self.toolbar_courses_menu.Items.Clear()

        active_acc = self.store.get_account(self.store.active_account_id)
        active_pane = (
            self._panes.get(active_acc.id) if active_acc is not None else None
        )
        if active_pane is not None and active_pane.is_initialized and not active_pane.course_list.courses:
            active_pane.sync_courses(force=False)

        if active_acc is not None:
            idx = self.store.get_index(active_acc.id) + 1
            header = WinForms.ToolStripMenuItem(
                f"📚 Môn học — #{idx} {active_acc.name}"
            )
            header.Enabled = False
            self.toolbar_courses_menu.Items.Add(header)
            self.toolbar_courses_menu.Items.Add(WinForms.ToolStripSeparator())

        if active_pane is None:
            item_none = WinForms.ToolStripMenuItem("Chưa có tài khoản đang chọn")
            item_none.Enabled = False
            self.toolbar_courses_menu.Items.Add(item_none)
        elif not active_pane.course_list.logged_in:
            item_out = WinForms.ToolStripMenuItem("🔒 Hãy đăng nhập EcoTek để xem môn học")
            item_out.Enabled = False
            self.toolbar_courses_menu.Items.Add(item_out)
        elif active_pane.course_list.courses:
            for course in active_pane.course_list.courses:
                is_cur = active_pane.course_list.is_current(course)
                prefix = "✓ " if is_cur else "• "
                item = WinForms.ToolStripMenuItem(prefix + course.format_label())
                item.Checked = is_cur
                h = (
                    lambda s, e, p=active_pane, u=course.url, t=course.title: p.select_course(
                        u, title=t, enter_first_lesson=True
                    )
                )
                item.Click += h
                self._toolbar_course_handlers.append(h)
                if course.lessons:
                    first_ls = course.lessons[0]
                    sub_first = WinForms.ToolStripMenuItem(
                        f"▶ Bài 1 (Mặc định): {first_ls.title}"
                    )
                    sub_first.Font = Font(sub_first.Font, FontStyle.Bold)
                    h_first = (
                        lambda s, e, p=active_pane, lu=first_ls.url, lt=first_ls.title: p.select_course(
                            lu, title=lt, enter_first_lesson=False
                        )
                    )
                    sub_first.Click += h_first
                    self._toolbar_course_handlers.append(h_first)
                    item.DropDownItems.Add(sub_first)
                    item.DropDownItems.Add(WinForms.ToolStripSeparator())

                    for idx, lesson in enumerate(course.lessons, start=1):
                        is_cur_ls = active_pane.course_list.is_current_lesson(lesson)
                        ls_prefix = "✓ " if is_cur_ls else ""
                        sub_ls = WinForms.ToolStripMenuItem(
                            f"{ls_prefix}{idx}. {lesson.format_label()}"
                        )
                        sub_ls.Checked = is_cur_ls
                        h_ls = (
                            lambda s, e, p=active_pane, lu=lesson.url, lt=lesson.title: p.select_course(
                                lu, title=lt, enter_first_lesson=False
                            )
                        )
                        sub_ls.Click += h_ls
                        self._toolbar_course_handlers.append(h_ls)
                        item.DropDownItems.Add(sub_ls)

                    item.DropDownItems.Add(WinForms.ToolStripSeparator())
                    sub_ov = WinForms.ToolStripMenuItem("📋 Mở trang tổng quan môn")
                    h_ov = (
                        lambda s, e, p=active_pane, u=course.url, t=course.title: p.select_course(
                            u, title=t, enter_first_lesson=False
                        )
                    )
                    sub_ov.Click += h_ov
                    self._toolbar_course_handlers.append(h_ov)
                    item.DropDownItems.Add(sub_ov)
                self.toolbar_courses_menu.Items.Add(item)
        elif active_pane.course_list.loading:
            item_load = WinForms.ToolStripMenuItem("⏳ Đang tải danh sách môn học...")
            item_load.Enabled = False
            self.toolbar_courses_menu.Items.Add(item_load)
        else:
            item_empty = WinForms.ToolStripMenuItem("Chưa có danh sách môn — bấm Tải lại bên dưới")
            item_empty.Enabled = False
            self.toolbar_courses_menu.Items.Add(item_empty)

        open_panes = [p for p in self._panes.values() if p.is_initialized and not p.IsDisposed]
        unique_courses = self._collect_unique_courses()
        if len(open_panes) >= 1:
            self.toolbar_courses_menu.Items.Add(WinForms.ToolStripSeparator())
            sub_all = WinForms.ToolStripMenuItem(
                f"⚡ Mở môn cho TẤT CẢ ({len(open_panes)} TK đã mở)"
            )
            for course in unique_courses:
                sub_item = WinForms.ToolStripMenuItem(course.title)
                h_all = (
                    lambda s, e, u=course.url, t=course.title: self.select_course_for_all_open(
                        u, t, enter_first_lesson=True
                    )
                )
                sub_item.Click += h_all
                self._toolbar_course_handlers.append(h_all)
                if course.lessons:
                    first_ls = course.lessons[0]
                    sub_first = WinForms.ToolStripMenuItem(
                        f"▶ Bài 1 (Mặc định): {first_ls.title}"
                    )
                    sub_first.Font = Font(sub_first.Font, FontStyle.Bold)
                    h_first_all = (
                        lambda s, e, lu=first_ls.url, lt=first_ls.title: self.select_course_for_all_open(
                            lu, lt, enter_first_lesson=False
                        )
                    )
                    sub_first.Click += h_first_all
                    self._toolbar_course_handlers.append(h_first_all)
                    sub_item.DropDownItems.Add(sub_first)
                    sub_item.DropDownItems.Add(WinForms.ToolStripSeparator())

                    for idx, lesson in enumerate(course.lessons, start=1):
                        sub_ls = WinForms.ToolStripMenuItem(f"{idx}. {lesson.title}")
                        h_ls_all = (
                            lambda s, e, lu=lesson.url, lt=lesson.title: self.select_course_for_all_open(
                                lu, lt, enter_first_lesson=False
                            )
                        )
                        sub_ls.Click += h_ls_all
                        self._toolbar_course_handlers.append(h_ls_all)
                        sub_item.DropDownItems.Add(sub_ls)

                    sub_item.DropDownItems.Add(WinForms.ToolStripSeparator())
                    sub_ov = WinForms.ToolStripMenuItem("📋 Mở trang tổng quan môn")
                    h_ov_all = (
                        lambda s, e, u=course.url, t=course.title: self.select_course_for_all_open(
                            u, t, enter_first_lesson=False
                        )
                    )
                    sub_ov.Click += h_ov_all
                    self._toolbar_course_handlers.append(h_ov_all)
                    sub_item.DropDownItems.Add(sub_ov)
                sub_all.DropDownItems.Add(sub_item)
            if unique_courses:
                sub_all.DropDownItems.Add(WinForms.ToolStripSeparator())
            sub_home_all = WinForms.ToolStripMenuItem(
                "📋 Mở trang danh sách môn cho TẤT CẢ"
            )
            h_home_all = lambda s, e: self.select_course_for_all_open(
                COURSES_URL, "Danh sách môn học"
            )
            sub_home_all.Click += h_home_all
            self._toolbar_course_handlers.append(h_home_all)
            sub_all.DropDownItems.Add(sub_home_all)
            self.toolbar_courses_menu.Items.Add(sub_all)

        self.toolbar_courses_menu.Items.Add(WinForms.ToolStripSeparator())
        if active_pane is not None:
            item_home = WinForms.ToolStripMenuItem("📋 Mở trang danh sách môn học (EcoTek)")
            h_home = lambda s, e, p=active_pane: p.open_courses_home()
            item_home.Click += h_home
            self._toolbar_course_handlers.append(h_home)
            self.toolbar_courses_menu.Items.Add(item_home)

        item_ref = WinForms.ToolStripMenuItem("↻ Tải lại danh sách môn học")
        h_ref = lambda s, e: self.refresh_courses_for_all_open()
        item_ref.Click += h_ref
        self._toolbar_course_handlers.append(h_ref)
        self.toolbar_courses_menu.Items.Add(item_ref)

        self.toolbar_courses_menu.ResumeLayout(True)
        anchor = (
            self.btn_courses
            if self.btn_courses.Visible
            else (self.toolbar_panel if self.toolbar_panel.Visible else self)
        )
        self.toolbar_courses_menu.Show(anchor, Point(0, anchor.Height))

    def refresh_courses_sync(self, acc_id: str) -> dict:
        def _run() -> dict:
            target_id = str(acc_id or "").strip()
            if not target_id or target_id == "all":
                cnt = self.refresh_courses_for_all_open()
                return {"ok": True, "refreshed": cnt}
            pane = self._panes.get(target_id)
            if pane is None or pane.IsDisposed:
                return {"ok": False, "error": "account_not_found"}
            if pane.is_initialized:
                pane.sync_courses(force=True)
                return {"ok": True, "refreshed": 1}
            return {"ok": True, "refreshed": 0}

        res = self.run_on_ui(_run, timeout=2.0)
        return res if isinstance(res, dict) else {"ok": False, "error": "ui_unavailable"}

    def fetch_course_lessons_sync(self, acc_id: str, course_url: str) -> dict:
        clean = normalize_course_url(course_url)
        if not clean:
            return {"ok": False, "error": "invalid_course_url", "lessons": []}

        def _run() -> dict:
            target_id = str(acc_id or "").strip()
            candidates: list[AccountPane] = []
            if target_id and target_id.lower() != "all":
                p = self._panes.get(target_id)
                if p is None or p.IsDisposed:
                    return {"ok": False, "error": "account_not_found", "lessons": []}
                candidates.append(p)
            else:
                active_p = self._panes.get(self.store.active_account_id)
                if active_p is not None and not active_p.IsDisposed:
                    candidates.append(active_p)
                candidates.extend(
                    p for p in self._panes.values() if p is not active_p and not p.IsDisposed
                )
            for p in candidates:
                m = p.course_list.find_matching_course(clean)
                if m is not None and m.lessons:
                    return {
                        "ok": True,
                        "course_url": clean,
                        "first_lesson_url": m.first_lesson_url,
                        "lessons": [ls.to_dict() for ls in m.lessons],
                    }
            for p in candidates:
                if p.is_initialized:
                    p.sync_courses(force=True)
                    return {"ok": True, "course_url": clean, "first_lesson_url": "", "lessons": []}
            return {"ok": True, "course_url": clean, "first_lesson_url": "", "lessons": []}

        res = self.run_on_ui(_run, timeout=2.0)
        return res if isinstance(res, dict) else {"ok": False, "error": "ui_unavailable", "lessons": []}

    def select_course_sync(
        self,
        acc_id: str,
        url: str,
        title: str = "",
        apply_all: bool = False,
        enter_first_lesson: bool = True,
    ) -> dict:
        clean = normalize_course_url(url)
        if not clean:
            return {"ok": False, "error": "invalid_course_url"}

        want_all = bool(apply_all) or (str(acc_id or "").strip().lower() == "all")

        def _run() -> dict:
            if want_all:
                open_cnt = len(self._get_open_panes())
                cnt = self.select_course_for_all_open(
                    clean, title, enter_first_lesson=bool(enter_first_lesson)
                )
                return {
                    "ok": True,
                    "applied_count": cnt,
                    "open_count": open_cnt,
                    "apply_all": True,
                    "enter_first_lesson": bool(enter_first_lesson),
                    "url": clean,
                }
            pane = self._panes.get(acc_id)
            if pane is None or pane.IsDisposed:
                return {"ok": False, "error": "account_not_found"}
            ok = pane.select_course(
                clean, title=title, enter_first_lesson=bool(enter_first_lesson)
            )
            return {
                "ok": ok,
                "applied_count": 1 if ok else 0,
                "open_count": 1 if pane.is_initialized else 0,
                "apply_all": False,
                "enter_first_lesson": bool(enter_first_lesson),
                "url": clean,
            }

        res = self.run_on_ui(_run, timeout=2.5)
        return res if isinstance(res, dict) else {"ok": False, "error": "ui_unavailable"}

    def _refresh_timer_views(self) -> None:
        if self._closing or self.IsDisposed:
            return
        self._update_timer_rows_visuals()
        self._update_all_card_visuals()

    def _on_timer_sync_complete(self) -> None:
        if self._closing or self.IsDisposed:
            return
        self._apply_timer_sort_if_needed()
        self._refresh_timer_views()

    def get_ordered_accounts(
        self, now_mono: Optional[float] = None
    ) -> list[AccountItem]:
        if not self.store.auto_sort_by_timer:
            return list(self.store.accounts)

        def _lookup(acc: AccountItem):
            pane = self._panes.get(acc.id)
            if pane is None:
                return (False, None)
            return (pane.is_initialized, pane.lesson_timer)

        return sort_accounts_by_countdown(
            self.store.accounts, _lookup, now_mono=now_mono
        )

    def _apply_timer_sort_if_needed(self, force: bool = False) -> bool:
        if self._closing or self.IsDisposed:
            return False
        ordered = self.get_ordered_accounts()
        new_ids = [acc.id for acc in ordered]
        if not force and new_ids == self._last_ordered_ids:
            return False
        self._last_ordered_ids = new_ids
        for idx, acc in enumerate(ordered, start=1):
            pane = self._panes.get(acc.id)
            if pane is not None:
                pane.update_metadata(idx, acc)
        self._reposition_timer_rows()
        self._update_timer_rows_visuals()
        self._reposition_sidebar_cards()
        self._update_all_card_visuals()
        self.layout_panes()
        return True

    def set_auto_sort_by_timer(self, enabled: bool) -> bool:
        val = self.store.set_auto_sort_by_timer(bool(enabled), save=True)
        self._sync_auto_sort_button()
        self._apply_timer_sort_if_needed(force=True)
        return val

    def toggle_auto_sort_by_timer(self) -> bool:
        return self.set_auto_sort_by_timer(not self.store.auto_sort_by_timer)

    def _sync_auto_sort_button(self) -> None:
        if self.IsDisposed:
            return
        enabled = bool(self.store.auto_sort_by_timer)
        if hasattr(self, "btn_auto_sort") and not self.btn_auto_sort.IsDisposed:
            if enabled:
                self.btn_auto_sort.Text = "↕ Xếp: 00:00 đầu • Ít → Nhiều"
                self.btn_auto_sort.BackColor = _SIDEBAR_BTN_PRIMARY
                self.btn_auto_sort.ForeColor = Color.White
                self.btn_auto_sort.FlatAppearance.BorderColor = _SIDEBAR_ACCENT
            else:
                self.btn_auto_sort.Text = "↕ Tự xếp theo giờ: Đang tắt"
                self.btn_auto_sort.BackColor = _SIDEBAR_CARD
                self.btn_auto_sort.ForeColor = _SIDEBAR_MUTED
                self.btn_auto_sort.FlatAppearance.BorderColor = Color.FromArgb(
                    255, 51, 65, 85
                )
        if hasattr(self, "tools_items") and "auto_sort" in self.tools_items:
            self.tools_items["auto_sort"].Checked = enabled

    def sync_all_lesson_timers(self) -> bool:
        for pane in self._panes.values():
            if pane.is_initialized:
                pane.sync_lesson_timer(on_done=self._on_timer_sync_complete)
                pane.sync_lesson_nav(on_done=self._on_nav_sync_complete)
                if self.store.pin_scroll_enabled:
                    pane.capture_scroll_pin()
        return True

    def reset_all_timers(self) -> bool:
        self.sync_all_lesson_timers()
        self._apply_timer_sort_if_needed()
        self._refresh_timer_views()
        return True

    def _build_viewport(self) -> None:
        self.viewport_panel = WinForms.Panel()
        self.viewport_panel.Dock = WinForms.DockStyle.Fill
        self.viewport_panel.BackColor = _VIEWPORT_BG
        set_double_buffered(self.viewport_panel)

    def _build_context_menu(self) -> None:
        self.ctx_menu = WinForms.ContextMenuStrip()
        self.ctx_items: dict[str, WinForms.ToolStripMenuItem] = {}

        def add_item(key: str, text: str, handler: Callable[[object, object], None]) -> None:
            item = WinForms.ToolStripMenuItem(text)
            item.Click += handler
            self._keep_handlers.append(handler)
            self.ctx_menu.Items.Add(item)
            self.ctx_items[key] = item

        add_item("edit", "Đổi tên / Sửa ghi chú", lambda s, e: self._ctx_edit())
        add_item("copy_note", "Copy ghi chú / CCCD", lambda s, e: self._ctx_copy_note())
        self.ctx_menu.Items.Add(WinForms.ToolStripSeparator())
        add_item("reload", "Tải lại trang", lambda s, e: self._ctx_reload())
        add_item("home", "Về trang chủ EcoTek", lambda s, e: self._ctx_home())
        add_item("courses", "📚 Chọn môn học...", lambda s, e: self._ctx_courses())
        add_item(
            "next_lesson",
            "⏭ Bài tiếp riêng TK này (web)",
            lambda s, e: self._ctx_lesson_switch("next"),
        )
        add_item(
            "prev_lesson",
            "⏮ Bài trước riêng TK này (web)",
            lambda s, e: self._ctx_lesson_switch("prev"),
        )
        add_item(
            "auto_login",
            "🔐 Đăng nhập tự động lại (CCCD)",
            lambda s, e: self._ctx_auto_login(),
        )
        add_item("mute", "Tắt / Bật tiếng", lambda s, e: self._ctx_toggle_mute())
        self.ctx_menu.Items.Add(WinForms.ToolStripSeparator())
        add_item("move_up", "Di chuyển lên", lambda s, e: self._ctx_move(-1))
        add_item("move_down", "Di chuyển xuống", lambda s, e: self._ctx_move(1))
        self.ctx_menu.Items.Add(WinForms.ToolStripSeparator())
        add_item("clear_session", "Đăng xuất / Xóa phiên tài khoản này", lambda s, e: self._ctx_clear_session())
        add_item("delete", "Xóa tài khoản", lambda s, e: self._ctx_delete())

    # ------------------------------------------------------------------
    # Sidebar Card Rendering
    # ------------------------------------------------------------------
    def _create_pane_for_account(self, account: AccountItem, index_1based: int) -> AccountPane:
        zoom = account.zoom if self.store.layout_mode == "1x1" else self.store.grid_zoom
        pane = AccountPane(
            account=account,
            index_1based=index_1based,
            profiles_root=str(self.store.profiles_dir),
            initial_zoom=zoom,
            on_activate=self._on_pane_activated,
            on_state_change=self._on_pane_state_changed,
            on_expand=self._on_pane_expand,
            on_zoom_delta=self._on_pane_zoom_delta,
            on_shortcut=self._handle_shortcut_keyevent,
            on_initialized=self._on_pane_initialized,
            on_lesson_switch=self._on_pane_lesson_switch,
        )
        pane.attach_tooltip(self.tool_tip)
        pane.set_pin_scroll_enabled(self.store.pin_scroll_enabled)
        pane.Visible = False
        self.viewport_panel.Controls.Add(pane)
        self._panes[account.id] = pane
        return pane

    def _render_sidebar_cards(self) -> None:
        self.account_list_panel.SuspendLayout()
        for info in self._cards.values():
            card = info["panel"]
            try:
                card.Dispose()
            except Exception:
                pass
        self._cards.clear()
        self.account_list_panel.Controls.Clear()

        ordered = self.get_ordered_accounts()
        self._last_ordered_ids = [acc.id for acc in ordered]
        for idx, acc in enumerate(ordered, start=1):
            card_info = self._create_sidebar_card(acc, idx)
            self._cards[acc.id] = card_info
            self.account_list_panel.Controls.Add(card_info["panel"])
            if acc.id in self._panes:
                self._panes[acc.id].update_metadata(idx, acc)

        self.lbl_acc_count.Text = f"{len(self.store.accounts)} TK"
        self._reposition_sidebar_cards()
        self._update_all_card_visuals()
        self.account_list_panel.ResumeLayout(True)
        self._render_timer_rows()

    def _create_sidebar_card(self, account: AccountItem, index_1based: int) -> dict:
        card = WinForms.Panel()
        card.Height = _CARD_HEIGHT
        card.BackColor = _SIDEBAR_CARD
        card.Cursor = WinForms.Cursors.Hand
        set_double_buffered(card)

        stripe = WinForms.Panel()
        stripe.Dock = WinForms.DockStyle.Left
        stripe.Width = 4
        stripe.BackColor = Color.Transparent

        badge = WinForms.Label()
        badge.Text = str(index_1based)
        badge.Location = Point(10, 10)
        badge.Size = Size(22, 22)
        badge.BackColor = Color.FromArgb(255, 51, 65, 85)
        badge.ForeColor = _SIDEBAR_TEXT
        badge.Font = Font("Segoe UI", 8.25, FontStyle.Bold)
        badge.TextAlign = ContentAlignment.MiddleCenter
        badge.Cursor = WinForms.Cursors.Hand

        dot = WinForms.Label()
        dot.Text = "●"
        dot.Location = Point(15, 38)
        dot.Size = Size(14, 16)
        dot.ForeColor = _STATUS_COLORS["idle"]
        dot.Font = Font("Segoe UI", 8.5)
        dot.TextAlign = ContentAlignment.MiddleCenter
        dot.Cursor = WinForms.Cursors.Hand

        lbl_name = WinForms.Label()
        lbl_name.Text = account.name
        lbl_name.Location = Point(38, 8)
        lbl_name.Size = Size(146, 20)
        lbl_name.ForeColor = _SIDEBAR_TEXT
        lbl_name.Font = Font("Segoe UI", 9.0, FontStyle.Bold)
        lbl_name.AutoEllipsis = True
        lbl_name.Cursor = WinForms.Cursors.Hand

        lbl_note = WinForms.Label()
        lbl_note.Text = account.note or f"Phiên: {account.profile_name}"
        lbl_note.Location = Point(38, 27)
        lbl_note.Size = Size(146, 15)
        lbl_note.ForeColor = _SIDEBAR_MUTED
        lbl_note.Font = Font("Segoe UI", 7.75)
        lbl_note.AutoEllipsis = True
        lbl_note.Cursor = WinForms.Cursors.Hand

        lbl_page = WinForms.Label()
        lbl_page.Text = "Chưa mở"
        lbl_page.Location = Point(38, 43)
        lbl_page.Size = Size(176, 16)
        lbl_page.ForeColor = _SIDEBAR_SUB
        lbl_page.Font = Font("Segoe UI", 7.75)
        lbl_page.AutoEllipsis = True
        lbl_page.Cursor = WinForms.Cursors.Hand

        btn_copy_note = WinForms.Button()
        btn_copy_note.Text = "📋"
        btn_copy_note.Size = Size(24, 24)
        btn_copy_note.Location = Point(160, 10)
        btn_copy_note.FlatStyle = WinForms.FlatStyle.Flat
        btn_copy_note.FlatAppearance.BorderSize = 0
        btn_copy_note.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
        btn_copy_note.BackColor = _SIDEBAR_CARD
        btn_copy_note.ForeColor = _SIDEBAR_MUTED
        btn_copy_note.Font = Font("Segoe UI", 8.0)
        btn_copy_note.Cursor = WinForms.Cursors.Hand
        btn_copy_note.TabStop = False
        btn_copy_note.Visible = bool(account.note)
        h_copy = lambda s, e, aid=account.id: self._copy_account_note(aid)
        btn_copy_note.Click += h_copy
        self._keep_handlers.append(h_copy)
        self.tool_tip.SetToolTip(btn_copy_note, "Copy ghi chú / CCCD")

        btn_mute = WinForms.Button()
        btn_mute.Text = "🔇" if account.muted else "🔊"
        btn_mute.Size = Size(28, 26)
        btn_mute.Location = Point(188, 10)
        btn_mute.FlatStyle = WinForms.FlatStyle.Flat
        btn_mute.FlatAppearance.BorderSize = 0
        btn_mute.FlatAppearance.MouseOverBackColor = _SIDEBAR_BTN_SECONDARY
        btn_mute.BackColor = _SIDEBAR_CARD
        btn_mute.ForeColor = _SIDEBAR_TEXT
        btn_mute.Font = Font("Segoe UI", 8.5)
        btn_mute.Cursor = WinForms.Cursors.Hand
        btn_mute.TabStop = False
        h_mute = lambda s, e, aid=account.id: self._toggle_account_mute(aid)
        btn_mute.Click += h_mute
        self._keep_handlers.append(h_mute)
        self.tool_tip.SetToolTip(btn_mute, "Tắt / Bật tiếng tài khoản này")

        acc_id = account.id

        def on_mouse_up(sender, args, aid=acc_id):
            if args.Button == WinForms.MouseButtons.Left:
                self.activate_account(aid, ensure_visible=True)
            elif args.Button == WinForms.MouseButtons.Right:
                self._show_card_context_menu(aid, sender, args.Location)

        self._keep_handlers.append(on_mouse_up)
        for widget in (card, stripe, badge, dot, lbl_name, lbl_note, lbl_page):
            widget.MouseUp += on_mouse_up

        card.Controls.Add(stripe)
        card.Controls.Add(badge)
        card.Controls.Add(dot)
        card.Controls.Add(lbl_name)
        card.Controls.Add(lbl_note)
        card.Controls.Add(lbl_page)
        card.Controls.Add(btn_copy_note)
        card.Controls.Add(btn_mute)

        return {
            "panel": card,
            "stripe": stripe,
            "badge": badge,
            "dot": dot,
            "lbl_name": lbl_name,
            "lbl_note": lbl_note,
            "lbl_page": lbl_page,
            "btn_copy": btn_copy_note,
            "btn_mute": btn_mute,
        }

    def _reposition_sidebar_cards(self) -> None:
        avail_w = max(160, self.account_list_panel.ClientSize.Width - 16)
        q = self._search_filter.strip().lower()
        y = 8 + int(self.account_list_panel.AutoScrollPosition.Y)
        for acc in self.get_ordered_accounts():
            info = self._cards.get(acc.id)
            if info is None:
                continue
            card = info["panel"]
            matches = (
                not q
                or q in acc.name.lower()
                or q in acc.note.lower()
            )
            card.Visible = matches
            if not matches:
                continue
            card.Location = Point(8, y)
            card.Width = avail_w
            right_pad = 98 if acc.note else 74
            info["lbl_name"].Width = max(60, avail_w - right_pad)
            info["lbl_note"].Width = max(60, avail_w - right_pad)
            info["lbl_page"].Width = max(80, avail_w - 48)
            info["btn_copy"].Location = Point(avail_w - 60, 11)
            info["btn_mute"].Location = Point(avail_w - 34, 10)
            y += _CARD_HEIGHT + _CARD_GAP

    def _update_all_card_visuals(self) -> None:
        for idx, acc in enumerate(self.get_ordered_accounts(), start=1):
            self._update_card_visual(acc.id, idx)

    def _update_card_visual(self, acc_id: str, index_1based: Optional[int] = None) -> None:
        info = self._cards.get(acc_id)
        acc = self.store.get_account(acc_id)
        if info is None or acc is None:
            return
        if index_1based is None:
            ordered = self.get_ordered_accounts()
            pos = next((i for i, a in enumerate(ordered) if a.id == acc_id), -1)
            index_1based = (pos + 1) if pos >= 0 else (self.store.get_index(acc_id) + 1)

        is_active = acc_id == self.store.active_account_id
        pane = self._panes.get(acc_id)
        bg = _SIDEBAR_CARD_ACTIVE if is_active else _SIDEBAR_CARD

        info["panel"].BackColor = bg
        info["stripe"].BackColor = _SIDEBAR_ACCENT if is_active else Color.Transparent
        info["badge"].Text = str(index_1based)
        info["badge"].BackColor = _SIDEBAR_ACCENT if is_active else Color.FromArgb(255, 51, 65, 85)
        info["lbl_name"].Text = acc.name
        info["lbl_note"].Text = acc.note or f"Phiên: {acc.profile_name}"
        info["btn_copy"].BackColor = bg
        info["btn_copy"].Visible = bool(acc.note)
        info["btn_mute"].BackColor = bg

        status = pane.status if pane is not None else "idle"
        info["dot"].ForeColor = _STATUS_COLORS.get(status, _STATUS_COLORS["idle"])

        muted = pane.is_muted if pane is not None else acc.muted
        playing = pane.is_playing_audio if pane is not None else False
        if muted:
            info["btn_mute"].Text = "🔇"
            info["btn_mute"].ForeColor = Color.FromArgb(255, 252, 165, 165)
        elif playing:
            info["btn_mute"].Text = "🎵"
            info["btn_mute"].ForeColor = Color.FromArgb(255, 134, 239, 172)
        else:
            info["btn_mute"].Text = "🔊"
            info["btn_mute"].ForeColor = _SIDEBAR_TEXT

        has_timer = bool(pane is not None and pane.has_lesson_timer())
        is_finished = bool(pane is not None and pane.is_lesson_finished())
        is_paused = bool(pane is not None and pane.is_lesson_paused())
        needs_attn = bool(
            pane is not None
            and pane.lesson_needs_attention(self.store.reminder_minutes)
        )
        countdown_badge = pane.format_countdown_short() if has_timer else ""
        elapsed_prefix = f"[{countdown_badge}] " if countdown_badge else ""

        if pane is not None:
            if status == "error":
                page_txt = "Lỗi tải trang"
            elif status == "loading":
                page_txt = elapsed_prefix + (pane.page_title or "Đang tải...")
            elif pane.page_title:
                page_txt = elapsed_prefix + pane.page_title
            elif pane.is_initialized:
                page_txt = elapsed_prefix + "Đang mở EcoTek"
            else:
                page_txt = "Chưa mở"
            info["lbl_page"].Text = page_txt
            if is_finished:
                page_col = Color.FromArgb(255, 134, 239, 172)
            elif is_paused:
                page_col = Color.FromArgb(255, 253, 186, 116)
            elif needs_attn:
                page_col = Color.FromArgb(255, 253, 224, 71)
            else:
                page_col = _SIDEBAR_SUB
            info["lbl_page"].ForeColor = page_col
            pane.set_active_style(is_active)
            pane.update_elapsed_display(self.store.reminder_minutes)
        else:
            info["lbl_page"].Text = "Chưa mở"
            info["lbl_page"].ForeColor = _SIDEBAR_SUB

    # ------------------------------------------------------------------
    # Context Menu
    # ------------------------------------------------------------------
    def _show_card_context_menu(self, acc_id: str, control: WinForms.Control, loc: Point) -> None:
        acc = self.store.get_account(acc_id)
        if acc is None:
            return
        self._context_target_id = acc_id
        idx = self.store.get_index(acc_id)
        pane = self._panes.get(acc_id)
        muted = pane.is_muted if pane is not None else acc.muted

        self.ctx_items["copy_note"].Enabled = bool(acc.note)
        self.ctx_items["next_lesson"].Enabled = bool(pane is not None and pane.can_next_lesson)
        self.ctx_items["prev_lesson"].Enabled = bool(pane is not None and pane.can_prev_lesson)
        self.ctx_items["auto_login"].Enabled = bool(acc.effective_cccd)
        self.ctx_items["mute"].Text = "Bật tiếng" if muted else "Tắt tiếng"
        self.ctx_items["move_up"].Enabled = idx > 0
        self.ctx_items["move_down"].Enabled = 0 <= idx < len(self.store.accounts) - 1
        self.ctx_menu.Show(control, loc)

    def _ctx_edit(self) -> None:
        acc = self.store.get_account(self._context_target_id)
        if acc is None:
            return
        dlg = AccountDialog(self, "Đổi tên / Sửa ghi chú", acc.name, acc.note)
        try:
            if dlg.ShowDialog(self) == WinForms.DialogResult.OK and dlg.account_name:
                self.store.update_account(acc.id, dlg.account_name, dlg.account_note)
                pane = self._panes.get(acc.id)
                if pane is not None:
                    pane.update_metadata(self.store.get_index(acc.id) + 1, acc)
                self._update_card_visual(acc.id)
        finally:
            dlg.Dispose()

    def _ctx_copy_note(self) -> None:
        acc = self.store.get_account(self._context_target_id)
        if acc is not None and acc.note:
            try:
                WinForms.Clipboard.SetText(acc.note)
            except Exception as exc:
                logger.warning("Clipboard copy failed: %s", exc)

    def _ctx_reload(self) -> None:
        pane = self._panes.get(self._context_target_id)
        if pane is not None:
            pane.reload()

    def _ctx_home(self) -> None:
        pane = self._panes.get(self._context_target_id)
        if pane is not None:
            pane.go_home()

    def _ctx_courses(self) -> None:
        pane = self._panes.get(self._context_target_id)
        if pane is None or pane.IsDisposed:
            return
        if pane.Visible:
            anchor = pane.btn_courses if pane.btn_courses.Visible else pane
        else:
            anchor = self.btn_courses if self.btn_courses.Visible else self.toolbar_panel
        pane.show_courses_menu(anchor)

    def _ctx_lesson_switch(self, direction: str) -> None:
        if self._context_target_id:
            self.switch_account_lesson(self._context_target_id, direction)

    def _ctx_auto_login(self) -> None:
        acc = self.store.get_account(self._context_target_id)
        pane = self._panes.get(self._context_target_id)
        if acc is None or pane is None or pane.IsDisposed:
            return
        cccd = acc.effective_cccd
        if not cccd:
            return
        self._batch_login_pending_ids.discard(acc.id)
        vp_w = max(900, int(self.viewport_panel.ClientSize.Width))
        vp_h = max(600, int(self.viewport_panel.ClientSize.Height))
        if pane.Width < 200 or pane.Height < 200:
            pane.Bounds = Rectangle(0, 0, vp_w, vp_h)
        was_visible = pane.Visible
        pane.Visible = True
        pane.start_auto_login(cccd)
        if not was_visible:
            self._bring_visible_panes_to_front()

    def _ctx_toggle_mute(self) -> None:
        self._toggle_account_mute(self._context_target_id)

    def _ctx_move(self, delta: int) -> None:
        if self.store.move_account(self._context_target_id, delta):
            self._render_sidebar_cards()
            self._apply_timer_sort_if_needed(force=True)

    def _ctx_clear_session(self) -> None:
        acc = self.store.get_account(self._context_target_id)
        pane = self._panes.get(self._context_target_id)
        if acc is None or pane is None:
            return
        ans = WinForms.MessageBox.Show(
            self,
            f"Bạn có chắc muốn đăng xuất và xóa cookie/dữ liệu phiên của '{acc.name}'?\n"
            "(Các tài khoản khác không bị ảnh hưởng.)",
            "Xác nhận đăng xuất",
            WinForms.MessageBoxButtons.YesNo,
            WinForms.MessageBoxIcon.Question,
        )
        if ans == WinForms.DialogResult.Yes:
            pane.clear_session_data()

    def _ctx_delete(self) -> None:
        acc = self.store.get_account(self._context_target_id)
        if acc is None:
            return
        ans = WinForms.MessageBox.Show(
            self,
            f"Bạn có chắc muốn xóa tài khoản '{acc.name}' cùng toàn bộ phiên đăng nhập của tài khoản này?",
            "Xác nhận xóa tài khoản",
            WinForms.MessageBoxButtons.YesNo,
            WinForms.MessageBoxIcon.Warning,
        )
        if ans != WinForms.DialogResult.Yes:
            return

        self._preload_queue = [aid for aid in self._preload_queue if aid != acc.id]
        self._batch_login_queue = [
            (aid, code) for aid, code in self._batch_login_queue if aid != acc.id
        ]
        self._batch_login_pending_ids.discard(acc.id)

        pane = self._panes.pop(acc.id, None)
        if pane is not None:
            try:
                self.viewport_panel.Controls.Remove(pane)
            except Exception:
                pass
            pane.delete_profile_and_dispose()

        self.store.delete_account(acc.id)

        # ConfigStore creates a fallback account if the last one was deleted.
        for idx, item in enumerate(self.store.accounts, start=1):
            if item.id not in self._panes:
                self._create_pane_for_account(item, idx)

        self._page_index = self.store.page_for_account(
            self.store.active_account_id,
            self.store.layout_mode,
            accounts_override=self.get_ordered_accounts(),
        )
        self._render_sidebar_cards()
        self.layout_panes()
        self._update_active_ui()

    # ------------------------------------------------------------------
    # Layout & Switching Engine
    # ------------------------------------------------------------------
    def _is_deferred_for_batch_login(self, acc_id: str) -> bool:
        return acc_id in self._batch_login_pending_ids

    def layout_panes(self) -> None:
        if self._closing or self.IsDisposed:
            return
        mode = self.store.layout_mode
        cols, rows = LAYOUT_GRID[mode]
        ordered = self.get_ordered_accounts()
        main_acc: Optional[AccountItem] = None
        side_accounts: list[AccountItem] = []

        if mode == "1x1":
            active = self.store.get_account(self.store.active_account_id)
            visible_accounts = [active] if active is not None else ordered[:1]
            total_pages = 1
            self._page_index = 0
        elif mode == "focus":
            main_acc, side_accounts, self._page_index, total_pages = (
                self.store.get_focus_slice(
                    self.store.active_account_id,
                    self._page_index,
                    accounts_override=ordered,
                )
            )
            visible_accounts = ([main_acc] if main_acc is not None else []) + side_accounts
        else:
            visible_accounts, self._page_index, total_pages = self.store.get_visible_slice(
                mode,
                self._page_index,
                accounts_override=ordered,
            )

        visible_ids = {acc.id for acc in visible_accounts}
        raw_vp_w = int(self.viewport_panel.ClientSize.Width)
        raw_vp_h = int(self.viewport_panel.ClientSize.Height)

        # Preserve WebView2 dimensions while window is minimized so CapturePreviewAsync stays sharp.
        if (
            self.WindowState == WinForms.FormWindowState.Minimized
            or raw_vp_w < 200
            or raw_vp_h < 200
        ):
            for aid, pane in self._panes.items():
                if aid in visible_ids:
                    pane.Visible = True
                    if self._form_shown and not self._is_deferred_for_batch_login(aid):
                        pane.ensure_initialized()
                elif pane.Visible:
                    pane.Visible = False
            self.lbl_page.Text = f"{self._page_index + 1}/{total_pages}"
            return

        vp_w = raw_vp_w
        vp_h = raw_vp_h

        self.viewport_panel.SuspendLayout()

        # Hide non-visible panes WITHOUT disposing them (instant 0ms switch back).
        for aid, pane in self._panes.items():
            if aid not in visible_ids and pane.Visible:
                pane.Visible = False

        if mode == "1x1":
            for acc in visible_accounts:
                pane = self._panes.get(acc.id)
                if pane is None:
                    continue
                pane.Bounds = Rectangle(0, 0, max(50, vp_w), max(50, vp_h))
                pane.set_compact_header(False)
                pane.set_pane_role("single")
                pane.set_active_style(acc.id == self.store.active_account_id)
                pane.set_zoom(acc.zoom)
                pane.set_web_button_boost(False)
                pane.Visible = True
                pane.BringToFront()
                if self._form_shown and not self._is_deferred_for_batch_login(pane.account_id):
                    pane.ensure_initialized()
        elif mode == "focus":
            gap = _GRID_GAP
            if main_acc is not None:
                main_pane = self._panes.get(main_acc.id)
                if not side_accounts:
                    if main_pane is not None:
                        main_pane.Bounds = Rectangle(0, 0, max(50, vp_w), max(50, vp_h))
                        main_pane.set_compact_header(True)
                        main_pane.set_pane_role("focus_main")
                        main_pane.set_active_style(True)
                        main_pane.set_zoom(main_acc.zoom)
                        main_pane.set_web_button_boost(False)
                        main_pane.update_header_density()
                        main_pane.Visible = True
                        main_pane.BringToFront()
                        if self._form_shown and not self._is_deferred_for_batch_login(
                            main_pane.account_id
                        ):
                            main_pane.ensure_initialized()
                else:
                    side_cols = 1 if len(side_accounts) <= 3 else 2
                    side_rows = max(1, (len(side_accounts) + side_cols - 1) // side_cols)
                    target_side = int(vp_w * (0.30 if side_cols == 1 else 0.36))
                    min_side = 240 if side_cols == 1 else 320
                    max_side = 380 if side_cols == 1 else 480
                    side_total_w = max(min_side, min(max_side, target_side))
                    min_main_w = max(360, int(vp_w * 0.55))
                    if vp_w - side_total_w - gap * 3 < min_main_w:
                        side_total_w = max(180, vp_w - min_main_w - gap * 3)
                    main_w = max(240, vp_w - side_total_w - gap * 3)
                    main_h = max(100, vp_h - gap * 2)

                    if main_pane is not None:
                        main_pane.Bounds = Rectangle(gap, gap, main_w, main_h)
                        main_pane.set_compact_header(True)
                        main_pane.set_pane_role("focus_main")
                        main_pane.set_active_style(True)
                        main_pane.set_zoom(main_acc.zoom)
                        main_pane.set_web_button_boost(False)
                        main_pane.update_header_density()
                        main_pane.Visible = True
                        main_pane.BringToFront()
                        if self._form_shown and not self._is_deferred_for_batch_login(
                            main_pane.account_id
                        ):
                            main_pane.ensure_initialized()

                    side_x0 = gap + main_w + gap
                    avail_side_w = max(100, vp_w - gap - side_x0)
                    cell_w = max(80, (avail_side_w - gap * (side_cols - 1)) // side_cols)
                    cell_h = max(80, (vp_h - gap * (side_rows + 1)) // side_rows)
                    for slot_idx, acc in enumerate(side_accounts):
                        pane = self._panes.get(acc.id)
                        if pane is None:
                            continue
                        r = slot_idx // side_cols
                        c = slot_idx % side_cols
                        x = side_x0 + c * (cell_w + gap)
                        y = gap + r * (cell_h + gap)
                        w = (vp_w - gap - x) if c == side_cols - 1 else cell_w
                        h = (vp_h - gap - y) if r == side_rows - 1 else cell_h
                        pane.Bounds = Rectangle(x, y, max(50, w), max(50, h))
                        pane.set_compact_header(True)
                        pane.set_pane_role("focus_side")
                        pane.set_active_style(False)
                        pane.set_zoom(self.store.grid_zoom)
                        pane.set_web_button_boost(self.store.web_button_boost)
                        pane.update_header_density()
                        pane.Visible = True
                        pane.BringToFront()
                        if self._form_shown and not self._is_deferred_for_batch_login(
                            pane.account_id
                        ):
                            pane.ensure_initialized()
        else:
            gap = _GRID_GAP
            cell_w = max(100, (vp_w - gap * (cols + 1)) // cols)
            cell_h = max(100, (vp_h - gap * (rows + 1)) // rows)
            for slot_idx, acc in enumerate(visible_accounts):
                pane = self._panes.get(acc.id)
                if pane is None:
                    continue
                r = slot_idx // cols
                c = slot_idx % cols
                x = gap + c * (cell_w + gap)
                y = gap + r * (cell_h + gap)
                # Fill remainder on right/bottom edges cleanly
                w = (vp_w - gap - x) if c == cols - 1 else cell_w
                h = (vp_h - gap - y) if r == rows - 1 else cell_h

                pane.Bounds = Rectangle(x, y, max(50, w), max(50, h))
                pane.set_compact_header(True)
                pane.set_pane_role("grid")
                pane.set_active_style(acc.id == self.store.active_account_id)
                pane.set_zoom(self.store.grid_zoom)
                pane.set_web_button_boost(self.store.web_button_boost)
                pane.update_header_density()
                pane.Visible = True
                pane.BringToFront()
                if self._form_shown and not self._is_deferred_for_batch_login(
                    pane.account_id
                ):
                    pane.ensure_initialized()

        self.viewport_panel.ResumeLayout(True)

        self.lbl_page.Text = f"{self._page_index + 1}/{total_pages}"
        self.btn_page_prev.Enabled = self._page_index > 0
        self.btn_page_next.Enabled = self._page_index < total_pages - 1
        self._layout_toolbar_controls()

    def set_layout_mode(self, mode: str, preserve_quick_expand: bool = False) -> None:
        if mode not in LAYOUT_GRID:
            return
        if not preserve_quick_expand:
            self._quick_expanded_from = None
        if mode != "1x1":
            self._last_multi_layout = mode
        self.store.set_layout_mode(mode, save=True)
        if self.store.active_account_id:
            self._page_index = self.store.page_for_account(
                self.store.active_account_id,
                mode,
                accounts_override=self.get_ordered_accounts(),
            )
        self._sync_layout_buttons()
        self._sync_return_grid_button()
        self._layout_toolbar_controls()
        self.layout_panes()

    def expand_pane_temporarily(self, acc_id: str) -> None:
        current_mode = self.store.layout_mode
        if current_mode != "1x1":
            self._quick_expanded_from = current_mode
            self._quick_expanded_page = self._page_index
            self._last_multi_layout = current_mode
        self.store.set_active_account(acc_id, save=False)
        self.set_layout_mode("1x1", preserve_quick_expand=True)
        self._update_all_card_visuals()
        self._update_timer_rows_visuals()
        self._update_active_ui()

    def return_from_quick_expand(self) -> bool:
        target_mode = self._quick_expanded_from
        if not target_mode or target_mode == "1x1" or target_mode not in LAYOUT_GRID:
            return False
        target_page = self._quick_expanded_page
        self._quick_expanded_from = None
        self.store.set_layout_mode(target_mode, save=True)
        self._page_index = target_page
        self._sync_layout_buttons()
        self._sync_return_grid_button()
        self._layout_toolbar_controls()
        self.layout_panes()
        self._update_all_card_visuals()
        self._update_timer_rows_visuals()
        self._update_active_ui()
        return True

    def toggle_quick_expand(self) -> None:
        if self.store.layout_mode == "1x1":
            if not self.return_from_quick_expand():
                fallback = (
                    self._last_multi_layout
                    if self._last_multi_layout in LAYOUT_GRID and self._last_multi_layout != "1x1"
                    else "4x2"
                )
                self.set_layout_mode(fallback)
        elif self.store.active_account_id:
            self.expand_pane_temporarily(self.store.active_account_id)

    def toggle_web_button_boost(self) -> bool:
        new_val = self.store.set_web_button_boost(not self.store.web_button_boost, save=True)
        self._sync_web_boost_button()
        self.layout_panes()
        return new_val

    def toggle_pin_scroll(self) -> bool:
        new_val = self.store.set_pin_scroll_enabled(
            not self.store.pin_scroll_enabled, save=True
        )
        for pane in self._panes.values():
            pane.set_pin_scroll_enabled(new_val)
        self._sync_pin_scroll_button()
        return new_val

    def _sync_pin_scroll_button(self) -> None:
        if self.IsDisposed:
            return
        if hasattr(self, "tools_items") and "pin_scroll" in self.tools_items:
            self.tools_items["pin_scroll"].Checked = bool(self.store.pin_scroll_enabled)

    def _sync_return_grid_button(self) -> None:
        if self.IsDisposed:
            return
        if self.store.layout_mode == "1x1" and self._quick_expanded_from:
            lbl = LAYOUT_LABELS.get(self._quick_expanded_from, self._quick_expanded_from)
            self.btn_return_grid.Text = f"↩ Về {lbl}"
            self.btn_return_grid.Visible = True
        else:
            self.btn_return_grid.Visible = False

    def _sync_web_boost_button(self) -> None:
        if self.IsDisposed:
            return
        if hasattr(self, "tools_items") and "web_boost" in self.tools_items:
            self.tools_items["web_boost"].Checked = bool(self.store.web_button_boost)

    def _sync_layout_buttons(self) -> None:
        current = self.store.layout_mode
        for mode, btn in self.layout_buttons.items():
            if mode == current:
                btn.BackColor = _TOOLBAR_BTN_ACTIVE
                btn.ForeColor = Color.White
                btn.FlatAppearance.BorderColor = _TOOLBAR_BTN_ACTIVE
            else:
                btn.BackColor = _TOOLBAR_BTN_BG
                btn.ForeColor = _TOOLBAR_TEXT
                btn.FlatAppearance.BorderColor = _TOOLBAR_BORDER

    def _sync_zoom_combo(self) -> None:
        self._updating_zoom_combo = True
        try:
            best_idx = 2  # 80% default
            best_diff = 999.0
            for idx, (_, val) in enumerate(_GRID_ZOOM_OPTIONS):
                diff = abs(val - self.store.grid_zoom)
                if diff < best_diff:
                    best_diff = diff
                    best_idx = idx
            self.cmb_zoom.SelectedIndex = best_idx
        finally:
            self._updating_zoom_combo = False

    def change_grid_page(self, delta: int) -> None:
        mode = self.store.layout_mode
        if mode == "1x1":
            return
        ordered = self.get_ordered_accounts()
        if mode == "focus":
            _, _, _, total_pages = self.store.get_focus_slice(
                self.store.active_account_id,
                self._page_index,
                accounts_override=ordered,
            )
        else:
            _, _, total_pages = self.store.get_visible_slice(
                mode,
                self._page_index,
                accounts_override=ordered,
            )
        new_page = max(0, min(total_pages - 1, self._page_index + delta))
        if new_page != self._page_index:
            self._page_index = new_page
            self.layout_panes()

    def activate_account(self, acc_id: str, ensure_visible: bool = False) -> None:
        if not self.store.set_active_account(acc_id, save=False):
            return
        if self.store.layout_mode == "focus":
            self.layout_panes()
        elif ensure_visible and self.store.layout_mode != "1x1":
            target_page = self.store.page_for_account(
                acc_id,
                self.store.layout_mode,
                accounts_override=self.get_ordered_accounts(),
            )
            if target_page != self._page_index:
                self._page_index = target_page
                self.layout_panes()
        elif self.store.layout_mode == "1x1":
            self.layout_panes()
        self._update_all_card_visuals()
        self._update_timer_rows_visuals()
        self._update_active_ui()

    def cycle_account(self, delta: int) -> None:
        ordered = self.get_ordered_accounts()
        count = len(ordered)
        if count == 0:
            return
        active_id = self.store.active_account_id
        idx = next((i for i, a in enumerate(ordered) if a.id == active_id), 0)
        next_idx = (idx + delta) % count
        self.activate_account(ordered[next_idx].id, ensure_visible=True)

    def activate_account_by_number(self, number_1based: int) -> None:
        ordered = self.get_ordered_accounts()
        idx = number_1based - 1
        if 0 <= idx < len(ordered):
            self.activate_account(ordered[idx].id, ensure_visible=True)

    def toggle_sidebar(self) -> None:
        if self._focus_mode:
            self._focus_mode = False
            self.toolbar_panel.Visible = True
            self._sync_focus_button()
        collapsed = not self.store.sidebar_collapsed
        self.store.sidebar_collapsed = collapsed
        self.sidebar_panel.Visible = not collapsed
        self.store.save()
        self.layout_panes()

    def toggle_focus_mode(self) -> None:
        """Hide top toolbar and left sidebar for a clean full viewport."""
        self._focus_mode = not self._focus_mode
        self.toolbar_panel.Visible = not self._focus_mode
        self.sidebar_panel.Visible = (not self._focus_mode) and (not self.store.sidebar_collapsed)
        self._sync_focus_button()
        self.layout_panes()

    def _sync_focus_button(self) -> None:
        if self.IsDisposed:
            return
        if hasattr(self, "tools_items") and "focus" in self.tools_items:
            self.tools_items["focus"].Checked = bool(self._focus_mode)

    def jump_to_longest_waiting(self) -> None:
        """Switch to the lesson most urgently needing attention (00:00, paused, or lowest remaining)."""
        candidates: list[tuple[tuple[int, int], str]] = []
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if pane is not None and pane.is_initialized and pane.has_lesson_timer():
                candidates.append((pane.lesson_timer.priority_sort_key(), acc.id))

        if not candidates:
            self.cycle_account(1)
            return

        active_id = self.store.active_account_id
        other_candidates = [c for c in candidates if c[1] != active_id]
        pool = other_candidates if other_candidates else candidates
        pool.sort(key=lambda item: item[0])
        self.activate_account(pool[0][1], ensure_visible=True)

    def preload_all_accounts(self) -> bool:
        """Queue all uninitialized accounts for staggered background initialization."""
        if self._closing or self.IsDisposed:
            return False
        for acc in self.store.accounts:
            pane = self._panes.get(acc.id)
            if (
                pane is not None
                and not pane.is_initialized
                and not pane._init_started
                and acc.id not in self._preload_queue
                and not self._is_deferred_for_batch_login(acc.id)
            ):
                self._preload_queue.append(acc.id)
        if self._preload_queue:
            if hasattr(self, "tools_items") and "preload" in self.tools_items:
                self.tools_items["preload"].Text = f"⚡ Đang mở ({len(self._preload_queue)})..."
            self._preload_timer.Start()
        return True

    def _on_preload_tick(self, sender, args) -> None:
        if self._closing or self.IsDisposed:
            self._preload_timer.Stop()
            return
        while self._preload_queue:
            aid = self._preload_queue.pop(0)
            if self._is_deferred_for_batch_login(aid):
                continue
            pane = self._panes.get(aid)
            if pane is None or pane.is_initialized or pane._init_started:
                continue
            vp_w = max(900, int(self.viewport_panel.ClientSize.Width))
            vp_h = max(600, int(self.viewport_panel.ClientSize.Height))
            if pane.Width < 200 or pane.Height < 200:
                pane.Bounds = Rectangle(0, 0, vp_w, vp_h)
            was_visible = pane.Visible
            pane.Visible = True
            pane.ensure_initialized()
            # Keep currently active/visible layout panes on top without flickering.
            if not was_visible:
                self._bring_visible_panes_to_front()
            break

        if self._preload_queue:
            if hasattr(self, "tools_items") and "preload" in self.tools_items:
                self.tools_items["preload"].Text = f"⚡ Đang mở ({len(self._preload_queue)})..."
        else:
            if hasattr(self, "tools_items") and "preload" in self.tools_items:
                self.tools_items["preload"].Text = "⚡ Mở sẵn tất cả tài khoản"
            self._preload_timer.Stop()

    def _bring_visible_panes_to_front(self) -> None:
        mode = self.store.layout_mode
        ordered = self.get_ordered_accounts()
        if mode == "1x1":
            active = self.store.get_account(self.store.active_account_id)
            vis = [active] if active is not None else ordered[:1]
        elif mode == "focus":
            main_acc, side_accs, _, _ = self.store.get_focus_slice(
                self.store.active_account_id,
                self._page_index,
                accounts_override=ordered,
            )
            vis = ([main_acc] if main_acc is not None else []) + side_accs
        else:
            vis, _, _ = self.store.get_visible_slice(
                mode, self._page_index, accounts_override=ordered
            )
        for acc in vis:
            pane = self._panes.get(acc.id)
            if pane is not None and pane.Visible:
                pane.BringToFront()

    def _on_elapsed_tick(self, sender, args) -> None:
        if self._closing or self.IsDisposed:
            return
        self._elapsed_tick_count += 1
        fast_synced_ids: set[str] = set()
        for aid, pane in self._panes.items():
            if pane.is_initialized and pane.consume_fast_timer_sync():
                pane.sync_lesson_timer(on_done=self._on_timer_sync_complete)
                pane.sync_lesson_nav(on_done=self._on_nav_sync_complete)
                fast_synced_ids.add(aid)
        self._apply_timer_sort_if_needed()
        self._update_timer_rows_visuals()
        for pane in self._panes.values():
            if pane.Visible and pane.is_initialized:
                pane.update_elapsed_display(self.store.reminder_minutes)
        if self._elapsed_tick_count % 2 == 0:
            for aid, pane in self._panes.items():
                if pane.is_initialized:
                    if aid not in fast_synced_ids:
                        pane.sync_lesson_timer(on_done=self._on_timer_sync_complete)
                        pane.sync_lesson_nav(on_done=self._on_nav_sync_complete)
                    if self.store.pin_scroll_enabled:
                        pane.capture_scroll_pin()
        if self._elapsed_tick_count % 5 == 0:
            self._update_all_card_visuals()

    def _on_search_changed(self, sender, args) -> None:
        self._search_filter = str(self.txt_search.Text or "")
        self._reposition_sidebar_cards()

    def _copy_account_note(self, acc_id: str) -> None:
        acc = self.store.get_account(acc_id)
        if acc is not None and acc.note:
            try:
                WinForms.Clipboard.SetText(acc.note)
            except Exception as exc:
                logger.warning("Clipboard copy failed: %s", exc)

    def get_pane(self, acc_id: str) -> Optional[AccountPane]:
        return self._panes.get(acc_id)

    # ------------------------------------------------------------------
    # Actions & Audio
    # ------------------------------------------------------------------
    def prompt_add_account(self) -> None:
        default_name = f"Học viên {len(self.store.accounts) + 1}"
        dlg = AccountDialog(self, "Thêm tài khoản mới", default_name, "")
        try:
            if dlg.ShowDialog(self) == WinForms.DialogResult.OK:
                acc = self.store.add_account(dlg.account_name or default_name, dlg.account_note)
                self._create_pane_for_account(acc, len(self.store.accounts))
                self._render_sidebar_cards()
                self.activate_account(acc.id, ensure_visible=True)
        finally:
            dlg.Dispose()

    def prompt_batch_add(self) -> None:
        dlg = BatchAddDialog(self)
        try:
            if dlg.ShowDialog(self) == WinForms.DialogResult.OK and dlg.lines:
                created = self.store.add_accounts_batch(dlg.lines)
                if created:
                    base_idx = len(self.store.accounts) - len(created)
                    for offset, acc in enumerate(created, start=1):
                        self._create_pane_for_account(acc, base_idx + offset)
                    self._render_sidebar_cards()
                    self.activate_account(created[0].id, ensure_visible=True)
        finally:
            dlg.Dispose()

    @staticmethod
    def _best_layout_for_count(count: int) -> str:
        if count <= 1:
            return "1x1"
        if count == 2:
            return "2x1"
        if count <= 4:
            return "2x2"
        if count <= 6:
            return "3x2"
        if count <= 8:
            return "4x2"
        return "3x3"

    def prompt_batch_image_login(self) -> None:
        dlg = BatchImageLoginDialog(self)
        try:
            if dlg.ShowDialog(self) == WinForms.DialogResult.OK and dlg.selected_entries:
                self.start_batch_image_login(
                    dlg.selected_entries,
                    auto_layout=dlg.auto_layout,
                    remove_empty_placeholders=dlg.remove_empty_placeholders,
                )
        finally:
            dlg.Dispose()

    def start_batch_image_login(
        self,
        entries: list[tuple[str, str]],
        auto_layout: bool = True,
        remove_empty_placeholders: bool = False,
    ) -> list[str]:
        """Create/map 1-to-1 accounts per unique CCCD and queue staggered auto-login."""
        batch_accounts, removed_ids = self.store.sync_batch_cccd_accounts(
            entries,
            remove_empty_placeholders=remove_empty_placeholders,
            move_to_front=auto_layout,
        )
        if not batch_accounts:
            return []

        if removed_ids:
            removed_set = set(removed_ids)
            self._preload_queue = [
                aid for aid in self._preload_queue if aid not in removed_set
            ]
            self._batch_login_queue = [
                (aid, code)
                for aid, code in self._batch_login_queue
                if aid not in removed_set
            ]
            self._batch_login_pending_ids.difference_update(removed_set)
            for rid in removed_ids:
                pane = self._panes.pop(rid, None)
                if pane is not None:
                    try:
                        self.viewport_panel.Controls.Remove(pane)
                    except Exception:
                        pass
                    pane.delete_profile_and_dispose()

        for idx, acc in enumerate(self.store.accounts, start=1):
            pane = self._panes.get(acc.id)
            if pane is None:
                self._create_pane_for_account(acc, idx)
            else:
                pane.update_metadata(idx, acc)

        new_queue: list[tuple[str, str]] = []
        seen_cccds: set[str] = set()
        seen_ids: set[str] = set()
        for acc in batch_accounts:
            cccd = acc.effective_cccd
            if len(cccd) != 12 or cccd in seen_cccds or acc.id in seen_ids:
                continue
            seen_cccds.add(cccd)
            seen_ids.add(acc.id)
            new_queue.append((acc.id, cccd))

        for prev_aid, prev_cccd in self._batch_login_queue:
            if (
                prev_aid not in seen_ids
                and prev_cccd not in seen_cccds
                and prev_aid in self._panes
            ):
                seen_ids.add(prev_aid)
                seen_cccds.add(prev_cccd)
                new_queue.append((prev_aid, prev_cccd))

        self._batch_login_timer.Stop()
        self._batch_login_queue = new_queue
        self._batch_login_pending_ids = {aid for aid, _ in self._batch_login_queue}
        for aid, cccd in self._batch_login_queue:
            pane = self._panes.get(aid)
            if pane is not None and not pane.IsDisposed:
                pane.prepare_batch_login(cccd)

        if auto_layout:
            target_mode = self._best_layout_for_count(len(batch_accounts))
            self._quick_expanded_from = None
            if target_mode != "1x1":
                self._last_multi_layout = target_mode
            self.store.set_layout_mode(target_mode, save=True)
            self._page_index = 0
            self._sync_layout_buttons()
            self._sync_return_grid_button()
            self._layout_toolbar_controls()

        self._render_sidebar_cards()
        self.layout_panes()
        self._update_active_ui()

        launched_ids = [aid for aid, _ in self._batch_login_queue]
        self._batch_login_total = len(self._batch_login_queue)
        self._batch_login_done = 0
        if self._batch_login_queue:
            self._dispatch_next_batch_login()
            if self._batch_login_queue:
                self._batch_login_timer.Start()
        return launched_ids

    def _update_batch_login_btn_status(self) -> None:
        if self.IsDisposed:
            return
        if self._batch_login_queue:
            self.btn_batch_img_login.Text = (
                f"📷 ĐN ({self._batch_login_done}/{self._batch_login_total})"
            )
            self.btn_batch_img_login.Width = 96

    def _dispatch_next_batch_login(self) -> None:
        if not self._batch_login_queue:
            self._batch_login_timer.Stop()
            self._layout_toolbar_controls()
            return

        aid, cccd = self._batch_login_queue.pop(0)
        self._batch_login_pending_ids.discard(aid)
        self._batch_login_done += 1
        pane = self._panes.get(aid)
        if pane is not None and not pane.IsDisposed:
            vp_w = max(900, int(self.viewport_panel.ClientSize.Width))
            vp_h = max(600, int(self.viewport_panel.ClientSize.Height))
            if pane.Width < 200 or pane.Height < 200:
                pane.Bounds = Rectangle(0, 0, vp_w, vp_h)
            was_visible = pane.Visible
            pane.Visible = True
            pane.start_auto_login(cccd)
            if not was_visible:
                self._bring_visible_panes_to_front()

        self._update_batch_login_btn_status()
        if not self._batch_login_queue:
            self._batch_login_timer.Stop()
            self._layout_toolbar_controls()

    def _on_batch_login_tick(self, sender, args) -> None:
        if self._closing or self.IsDisposed:
            self._batch_login_timer.Stop()
            return
        self._dispatch_next_batch_login()

    def show_help_dialog(self) -> None:
        dlg = ShortcutsHelpDialog(self)
        try:
            dlg.ShowDialog(self)
        finally:
            dlg.Dispose()

    def show_mobile_share_dialog(self) -> None:
        dlg = MobileShareDialog(
            parent=self,
            server=self.mobile_server,
            store=self.store,
            on_toggle_server=self._set_mobile_server_enabled,
            on_regenerate_token=self._regenerate_mobile_token,
        )
        try:
            dlg.ShowDialog(self)
        finally:
            dlg.Dispose()

    def _set_mobile_server_enabled(self, enabled: bool) -> bool:
        self.store.mobile_enabled = bool(enabled)
        self.store.save()
        if enabled:
            ok = self.mobile_server.start()
        else:
            self.mobile_server.stop()
            ok = True
        self._sync_mobile_button()
        return ok

    def _regenerate_mobile_token(self) -> str:
        new_tok = self.store.regenerate_mobile_token(save=True)
        self.mobile_server.set_token(new_tok)
        return new_tok

    def _sync_mobile_button(self) -> None:
        if self.IsDisposed:
            return
        if self.mobile_server.is_running:
            self.btn_mobile.BackColor = Color.FromArgb(255, 5, 150, 105)
            self.btn_mobile.ForeColor = Color.White
            self.btn_mobile.FlatAppearance.BorderColor = Color.FromArgb(255, 5, 150, 105)
            self.btn_mobile.FlatAppearance.MouseOverBackColor = Color.FromArgb(255, 4, 120, 87)
        else:
            self.btn_mobile.BackColor = _TOOLBAR_BTN_BG
            self.btn_mobile.ForeColor = _TOOLBAR_TEXT
            self.btn_mobile.FlatAppearance.BorderColor = _TOOLBAR_BORDER
            self.btn_mobile.FlatAppearance.MouseOverBackColor = _TOOLBAR_BTN_HOVER

    # ------------------------------------------------------------------
    # Mobile Companion Thread-Safe UI Bridge
    # ------------------------------------------------------------------
    def run_on_ui(self, fn: Callable[[], object], timeout: float = 4.0):
        if self._closing or self.IsDisposed:
            return None
        if not self.InvokeRequired:
            return fn()
        done = threading.Event()
        box: dict = {"value": None, "error": None}

        def _exec() -> None:
            try:
                if not self._closing and not self.IsDisposed:
                    box["value"] = fn()
            except Exception as exc:
                box["error"] = exc
                logger.warning("run_on_ui error: %s", exc)
            finally:
                done.set()

        try:
            self.BeginInvoke(WinForms.MethodInvoker(_exec))
        except Exception:
            return None
        done.wait(timeout=timeout)
        return box["value"]

    def build_mobile_state(self) -> dict:
        def _snapshot() -> dict:
            accounts = []
            for idx, acc in enumerate(self.get_ordered_accounts(), start=1):
                pane = self._panes.get(acc.id)
                is_init = pane.is_initialized if pane is not None else False
                has_timer = bool(pane is not None and is_init and pane.has_lesson_timer())
                rem_val = pane.remaining_seconds() if has_timer else None
                is_paused = bool(pane is not None and has_timer and pane.is_lesson_paused())
                is_finished = bool(pane is not None and has_timer and pane.is_lesson_finished())
                needs_attn = bool(
                    pane is not None
                    and has_timer
                    and pane.lesson_needs_attention(self.store.reminder_minutes)
                )
                countdown_mmss = pane.format_countdown_mmss() if has_timer else "--:--"
                countdown_short = pane.format_countdown_short() if has_timer else ""
                progress_pct = (
                    int(round(pane.lesson_progress_ratio() * 100)) if has_timer else 0
                )
                timer_note = pane.lesson_status_note() if has_timer else ""
                accounts.append(
                    {
                        "id": acc.id,
                        "index": idx,
                        "name": acc.name,
                        "note": acc.note,
                        "status": pane.status if pane is not None else "idle",
                        "page_title": pane.page_title if pane is not None else "",
                        "current_url": pane.current_url if pane is not None else DEFAULT_URL,
                        "muted": pane.is_muted if pane is not None else acc.muted,
                        "playing": pane.is_playing_audio if pane is not None else False,
                        "initialized": is_init,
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
                        **(
                            pane.lesson_nav.to_dict()
                            if (pane is not None and is_init)
                            else LessonNavState().to_dict()
                        ),
                        **(
                            pane.course_list.to_dict()
                            if (pane is not None and is_init)
                            else CourseListState().to_dict()
                        ),
                    }
                )
            return {
                "accounts": accounts,
                "active_account_id": self.store.active_account_id,
                "layout_mode": self.store.layout_mode,
                "reminder_minutes": self.store.reminder_minutes,
                "auto_sort_by_timer": bool(self.store.auto_sort_by_timer),
                "port": self.mobile_server.port,
            }

        res = self.run_on_ui(_snapshot, timeout=2.5)
        if isinstance(res, dict):
            return res
        return {"accounts": [], "active_account_id": "", "layout_mode": self.store.layout_mode}

    def capture_account_frame(
        self, acc_id: str, timeout: float = 6.0
    ) -> tuple[Optional[bytes], Optional[str]]:
        done = threading.Event()
        result: dict = {"data": None, "err": "timeout"}

        def _cb(data: Optional[bytes], err: Optional[str]) -> None:
            result["data"] = data
            result["err"] = err
            done.set()

        def _kickoff() -> bool:
            pane = self._panes.get(acc_id)
            if pane is None:
                _cb(None, "account_not_found")
                return False
            if not pane.is_initialized:
                pane.ensure_initialized()
                _cb(None, "not_initialized")
                return False
            pane.capture_jpeg_async(_cb)
            return True

        started = self.run_on_ui(_kickoff, timeout=2.0)
        if started is None:
            return (None, "ui_unavailable")
        done.wait(timeout=timeout)
        return (result["data"], result["err"])

    def _mobile_activate(self, acc_id: str) -> bool:
        if self.store.get_account(acc_id) is None:
            return False
        self.activate_account(acc_id, ensure_visible=True)
        return True

    def _mobile_navigate(self, acc_id: str, action: str, url: str = "") -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        act = (action or "").lower()
        if act == "back":
            pane.go_back()
        elif act == "forward":
            pane.go_forward()
        elif act == "reload":
            pane.reload()
        elif act == "home":
            pane.go_home()
        elif act == "url" and url:
            pane.navigate(url)
        else:
            return False
        return True

    def _mobile_mute(self, acc_id: str, mode: str) -> bool:
        m = (mode or "toggle").lower()
        if m == "mute_all":
            self.mute_all()
            return True
        if m == "solo":
            if acc_id and self.store.get_account(acc_id) is not None:
                self.store.set_active_account(acc_id, save=False)
            self.solo_active_audio()
            return True
        pane = self._panes.get(acc_id)
        acc = self.store.get_account(acc_id)
        if pane is None and acc is None:
            return False
        if m == "toggle":
            self._toggle_account_mute(acc_id)
        elif m == "mute":
            if pane is not None:
                pane.set_muted(True)
            if acc is not None:
                acc.muted = True
                self.store.save()
            self._update_card_visual(acc_id)
        elif m == "unmute":
            if pane is not None:
                pane.set_muted(False)
            if acc is not None:
                acc.muted = False
                self.store.save()
            self._update_card_visual(acc_id)
        else:
            return False
        return True

    def _mobile_set_layout(self, mode: str) -> bool:
        if mode not in LAYOUT_GRID:
            return False
        self.set_layout_mode(mode)
        return True

    def _mobile_tap(self, acc_id: str, nx: float, ny: float) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        pane.dispatch_tap(nx, ny)
        return True

    def _mobile_scroll(self, acc_id: str, nx: float, ny: float, delta_y: float) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        pane.dispatch_scroll(nx, ny, delta_y)
        return True

    def _mobile_text(self, acc_id: str, text: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        pane.dispatch_text(text)
        return True

    def _mobile_key(self, acc_id: str, key_name: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        if key_name not in ("Enter", "Backspace", "Tab", "Escape"):
            return False
        pane.dispatch_key(key_name)
        return True

    def _mobile_zoom(self, acc_id: str, delta: float) -> bool:
        if self.store.get_account(acc_id) is None and self._panes.get(acc_id) is None:
            return False
        self._on_pane_zoom_delta(acc_id, float(delta))
        return True

    def _mobile_reset_timer(self, acc_id: str) -> bool:
        pane = self._panes.get(acc_id)
        if pane is None:
            return False
        self._reset_single_timer(acc_id)
        return True

    def _mobile_set_reminder(self, minutes: int) -> bool:
        try:
            val = int(minutes)
        except (TypeError, ValueError):
            return False
        if not (val == 0 or 1 <= val <= 60):
            return False
        self.set_reminder_minutes(val)
        return True

    def _active_pane_action(self, fn: Callable[[AccountPane], None]) -> None:
        pane = self._panes.get(self.store.active_account_id)
        if pane is not None:
            fn(pane)

    def _toggle_account_mute(self, acc_id: str) -> None:
        acc = self.store.get_account(acc_id)
        pane = self._panes.get(acc_id)
        if pane is not None:
            new_muted = pane.toggle_mute()
            if acc is not None:
                acc.muted = new_muted
                self.store.save()
        elif acc is not None:
            acc.muted = not acc.muted
            self.store.save()
        self._update_card_visual(acc_id)

    def mute_all(self) -> None:
        for acc in self.store.accounts:
            acc.muted = True
            pane = self._panes.get(acc.id)
            if pane is not None:
                pane.set_muted(True)
        self.store.save()
        self._update_all_card_visuals()

    def solo_active_audio(self) -> None:
        active_id = self.store.active_account_id
        for acc in self.store.accounts:
            should_mute = acc.id != active_id
            acc.muted = should_mute
            pane = self._panes.get(acc.id)
            if pane is not None:
                pane.set_muted(should_mute)
        self.store.save()
        self._update_all_card_visuals()

    def _update_toolbar_lesson_nav(self) -> None:
        if self.IsDisposed:
            return
        open_panes = self._get_open_panes()
        open_count = len(open_panes)
        ready_prev = sum(1 for p in open_panes if p.can_prev_lesson)
        ready_next = sum(1 for p in open_panes if p.can_next_lesson)
        done_ready_next = sum(
            1 for p in open_panes if p.can_next_lesson and p.is_lesson_finished()
        )
        any_has_next = any(p.has_next_lesson for p in open_panes)

        can_prev_any = ready_prev > 0
        self.btn_lesson_prev.Enabled = can_prev_any
        self.btn_lesson_prev.BackColor = _TOOLBAR_BTN_BG
        self.btn_lesson_prev.FlatAppearance.BorderColor = _TOOLBAR_BORDER
        if can_prev_any:
            self.btn_lesson_prev.ForeColor = _TOOLBAR_TEXT
            self.btn_lesson_prev.FlatAppearance.MouseOverBackColor = _TOOLBAR_BTN_HOVER
            prev_tip = f"Chuyển bài trước cho TẤT CẢ TK đang mở ({ready_prev}/{open_count} sẵn sàng) • Ctrl+Shift+←"
        else:
            self.btn_lesson_prev.ForeColor = _SIDEBAR_MUTED
            self.btn_lesson_prev.FlatAppearance.MouseOverBackColor = _TOOLBAR_BTN_BG
            prev_tip = "Bài trước cho TẤT CẢ TK đang mở (chưa có TK sẵn sàng) • Ctrl+Shift+←"
        if getattr(self.btn_lesson_prev, "_last_tip", "") != prev_tip:
            setattr(self.btn_lesson_prev, "_last_tip", prev_tip)
            self.tool_tip.SetToolTip(self.btn_lesson_prev, prev_tip)

        can_next_any = ready_next > 0
        self.btn_lesson_next.Enabled = can_next_any
        if can_next_any and done_ready_next > 0:
            n_bg = Color.FromArgb(255, 22, 163, 74)
            n_hover = Color.FromArgb(255, 21, 128, 61)
            n_border = n_bg
            n_fg = Color.White
        elif can_next_any:
            n_bg = _TOOLBAR_BTN_ACTIVE
            n_hover = Color.FromArgb(255, 29, 78, 216)
            n_border = _TOOLBAR_BTN_ACTIVE
            n_fg = Color.White
        else:
            n_bg = _TOOLBAR_BTN_BG
            n_hover = _TOOLBAR_BTN_BG
            n_border = _TOOLBAR_BORDER
            n_fg = _SIDEBAR_MUTED
        self.btn_lesson_next.BackColor = n_bg
        self.btn_lesson_next.ForeColor = n_fg
        self.btn_lesson_next.FlatAppearance.BorderColor = n_border
        self.btn_lesson_next.FlatAppearance.MouseOverBackColor = n_hover
        if getattr(self, "_toolbar_lesson_next_full", True):
            want_txt = (
                f"Bài tiếp ({ready_next}) ⏭"
                if (open_count > 1 and can_next_any)
                else "Bài tiếp ⏭"
            )
        else:
            want_txt = "⏭"
        if self.btn_lesson_next.Text != want_txt:
            self.btn_lesson_next.Text = want_txt
        if can_next_any:
            next_tip = f"Chuyển bài tiếp cho TẤT CẢ TK đang mở ({ready_next}/{open_count} sẵn sàng) • Ctrl+Shift+→"
        elif any_has_next:
            next_tip = "Nút chuyển bài trên các TK đang khóa (chờ hết giờ) • Ctrl+Shift+→"
        elif open_count == 0:
            next_tip = "Chuyển bài tiếp cho TẤT CẢ TK đang mở (chưa có TK nào mở) • Ctrl+Shift+→"
        else:
            next_tip = "Bài tiếp cho TẤT CẢ TK đang mở (chưa phát hiện nút) • Ctrl+Shift+→"
        if getattr(self.btn_lesson_next, "_last_tip", "") != next_tip:
            setattr(self.btn_lesson_next, "_last_tip", next_tip)
            self.tool_tip.SetToolTip(self.btn_lesson_next, next_tip)

        if hasattr(self, "btn_timer_switch_all"):
            btn_all = self.btn_timer_switch_all
            if btn_all.Enabled != can_next_any:
                btn_all.Enabled = can_next_any
            want_all_txt = (
                f"⏭ Chuyển hết ({ready_next}/{open_count})"
                if can_next_any
                else "⏭ Chuyển bài tất cả"
            )
            if btn_all.Text != want_all_txt:
                btn_all.Text = want_all_txt
            if can_next_any and done_ready_next > 0:
                all_bg = Color.FromArgb(255, 22, 163, 74)
                all_hover = Color.FromArgb(255, 34, 197, 94)
                all_fg = Color.White
            elif can_next_any:
                all_bg = Color.FromArgb(255, 37, 99, 235)
                all_hover = Color.FromArgb(255, 59, 130, 246)
                all_fg = Color.White
            else:
                all_bg = _SIDEBAR_CARD
                all_hover = _SIDEBAR_BTN_SECONDARY
                all_fg = _SIDEBAR_MUTED
            if btn_all.BackColor != all_bg:
                btn_all.BackColor = all_bg
            if btn_all.FlatAppearance.MouseOverBackColor != all_hover:
                btn_all.FlatAppearance.MouseOverBackColor = all_hover
            if btn_all.ForeColor != all_fg:
                btn_all.ForeColor = all_fg

    def _update_active_ui(self) -> None:
        pane = self._panes.get(self.store.active_account_id)
        if pane is not None:
            if not self.txt_url.Focused:
                self._updating_url_box = True
                try:
                    self.txt_url.Text = pane.current_url or DEFAULT_URL
                finally:
                    self._updating_url_box = False
            self.btn_nav_back.Enabled = pane.can_go_back
            self.btn_nav_fwd.Enabled = pane.can_go_forward
        else:
            self.btn_nav_back.Enabled = False
            self.btn_nav_fwd.Enabled = False

        self._update_toolbar_lesson_nav()

        cur_course = pane.course_list.current_course_title if pane is not None else ""
        if cur_course:
            crs_tip = f"Môn hiện tại: {cur_course} • Bấm để chọn/đổi môn (Ctrl+Shift+C)"
        elif pane is not None and pane.course_list.courses:
            crs_tip = f"Chọn môn học EcoTek ({len(pane.course_list.courses)} môn) • Ctrl+Shift+C"
        else:
            crs_tip = "Chọn môn học EcoTek (Ctrl+Shift+C)"
        if getattr(self.btn_courses, "_last_tip", "") != crs_tip:
            setattr(self.btn_courses, "_last_tip", crs_tip)
            self.tool_tip.SetToolTip(self.btn_courses, crs_tip)

    # ------------------------------------------------------------------
    # Callbacks from AccountPane & Form events
    # ------------------------------------------------------------------
    def _on_pane_activated(self, acc_id: str) -> None:
        if self._closing or acc_id == self.store.active_account_id:
            return
        self.store.set_active_account(acc_id, save=False)
        self._update_all_card_visuals()
        self._update_timer_rows_visuals()
        self._update_active_ui()
        if self.store.layout_mode == "focus" and not self._focus_swap_pending:
            self._focus_swap_pending = True
            try:
                self.BeginInvoke(WinForms.MethodInvoker(self._apply_deferred_focus_swap))
            except Exception:
                self._focus_swap_pending = False

    def _apply_deferred_focus_swap(self) -> None:
        self._focus_swap_pending = False
        if self._closing or self.IsDisposed:
            return
        if self.store.layout_mode == "focus":
            self.layout_panes()

    def _on_pane_state_changed(self, acc_id: str) -> None:
        if self._closing or self.IsDisposed:
            return

        def _apply():
            if self._closing or self.IsDisposed:
                return
            self._update_card_visual(acc_id)
            self._update_timer_rows_visuals()
            if acc_id == self.store.active_account_id:
                self._update_active_ui()
            else:
                self._update_toolbar_lesson_nav()

        if self.InvokeRequired:
            self.BeginInvoke(WinForms.MethodInvoker(_apply))
        else:
            _apply()

    def _on_pane_initialized(self, acc_id: str) -> None:
        if self._closing or self.IsDisposed:
            return

        def _apply():
            if self._closing or self.IsDisposed:
                return
            if not self._apply_timer_sort_if_needed():
                self.layout_panes()
                self._update_all_card_visuals()
                self._update_timer_rows_visuals()

        if self.InvokeRequired:
            self.BeginInvoke(WinForms.MethodInvoker(_apply))
        else:
            _apply()

    def _on_pane_expand(self, acc_id: str) -> None:
        self.expand_pane_temporarily(acc_id)

    def _on_pane_zoom_delta(self, acc_id: str, delta: float) -> None:
        mode = self.store.layout_mode
        if mode == "1x1" or (mode == "focus" and acc_id == self.store.active_account_id):
            acc = self.store.get_account(acc_id)
            if acc is not None:
                acc.zoom = clamp_zoom(acc.zoom + delta)
                self.store.save()
                pane = self._panes.get(acc_id)
                if pane is not None:
                    pane.set_zoom(acc.zoom)
        else:
            new_z = self.store.set_grid_zoom(self.store.grid_zoom + delta, save=True)
            self._sync_zoom_combo()
            ordered = self.get_ordered_accounts()
            if mode == "focus":
                _, visible, _, _ = self.store.get_focus_slice(
                    self.store.active_account_id,
                    self._page_index,
                    accounts_override=ordered,
                )
            else:
                visible, _, _ = self.store.get_visible_slice(
                    mode, self._page_index, accounts_override=ordered
                )
            for acc in visible:
                pane = self._panes.get(acc.id)
                if pane is not None:
                    pane.set_zoom(new_z)

    def _on_zoom_combo_changed(self, sender, args) -> None:
        if self._updating_zoom_combo:
            return
        idx = self.cmb_zoom.SelectedIndex
        if 0 <= idx < len(_GRID_ZOOM_OPTIONS):
            _, zoom_val = _GRID_ZOOM_OPTIONS[idx]
            self.store.set_grid_zoom(zoom_val, save=True)
            mode = self.store.layout_mode
            if mode != "1x1":
                ordered = self.get_ordered_accounts()
                if mode == "focus":
                    _, visible, _, _ = self.store.get_focus_slice(
                        self.store.active_account_id,
                        self._page_index,
                        accounts_override=ordered,
                    )
                else:
                    visible, _, _ = self.store.get_visible_slice(
                        mode, self._page_index, accounts_override=ordered
                    )
                for acc in visible:
                    pane = self._panes.get(acc.id)
                    if pane is not None:
                        pane.set_zoom(zoom_val)

    def _on_url_keydown(self, sender, args) -> None:
        if args.KeyCode == WinForms.Keys.Enter:
            args.SuppressKeyPress = True
            target = (self.txt_url.Text or "").strip()
            if target:
                self._active_pane_action(lambda p: p.navigate(target))

    def _on_form_keydown(self, sender, args) -> None:
        if self.txt_url.Focused or self.txt_search.Focused:
            return
        self._handle_shortcut_keyevent(args)

    def _handle_shortcut_keyevent(self, args) -> None:
        if args is None or self._closing:
            return
        key = args.KeyCode
        ctrl = bool(args.Control)
        alt = bool(args.Alt)
        shift = bool(args.Shift)

        if key == WinForms.Keys.Escape and not ctrl and not alt and not shift:
            if self._quick_expanded_from is not None:
                self.return_from_quick_expand()
                args.Handled = True
                args.SuppressKeyPress = True
            elif self._focus_mode:
                self.toggle_focus_mode()
                args.Handled = True
                args.SuppressKeyPress = True
            return

        if key == WinForms.Keys.F5 and not ctrl and not alt:
            self._active_pane_action(lambda p: p.reload())
            args.Handled = True
            return

        if key == WinForms.Keys.F11 and not ctrl and not alt:
            self.toggle_focus_mode()
            args.Handled = True
            args.SuppressKeyPress = True
            return

        if not ctrl:
            return

        if key == WinForms.Keys.Return and not alt and not shift:
            self.toggle_quick_expand()
            args.Handled = True
            args.SuppressKeyPress = True
            return

        if key == WinForms.Keys.Space and not alt and not shift:
            self.jump_to_longest_waiting()
            args.Handled = True
            args.SuppressKeyPress = True
            return

        if (key == WinForms.Keys.D0 or key == WinForms.Keys.NumPad0) and not alt and shift:
            self.set_layout_mode("focus")
            args.Handled = True
            args.SuppressKeyPress = True
            return

        if (key == WinForms.Keys.D0 or key == WinForms.Keys.NumPad0) and not alt and not shift:
            self.set_layout_mode("4x2")
            args.Handled = True
            args.SuppressKeyPress = True
            return

        # Ctrl+1..Ctrl+9
        if not alt and not shift:
            num_map = {
                WinForms.Keys.D1: 1,
                WinForms.Keys.D2: 2,
                WinForms.Keys.D3: 3,
                WinForms.Keys.D4: 4,
                WinForms.Keys.D5: 5,
                WinForms.Keys.D6: 6,
                WinForms.Keys.D7: 7,
                WinForms.Keys.D8: 8,
                WinForms.Keys.D9: 9,
                WinForms.Keys.NumPad1: 1,
                WinForms.Keys.NumPad2: 2,
                WinForms.Keys.NumPad3: 3,
                WinForms.Keys.NumPad4: 4,
                WinForms.Keys.NumPad5: 5,
                WinForms.Keys.NumPad6: 6,
                WinForms.Keys.NumPad7: 7,
                WinForms.Keys.NumPad8: 8,
                WinForms.Keys.NumPad9: 9,
            }
            if key in num_map:
                self.activate_account_by_number(num_map[key])
                args.Handled = True
                args.SuppressKeyPress = True
                return

        if shift and not alt and key == WinForms.Keys.C:
            self.show_toolbar_courses_menu()
            args.Handled = True
            args.SuppressKeyPress = True
            return

        if shift and not alt and key == WinForms.Keys.Left:
            self.switch_active_lesson("prev")
            args.Handled = True
            args.SuppressKeyPress = True
            return
        if shift and not alt and key == WinForms.Keys.Right:
            self.switch_active_lesson("next")
            args.Handled = True
            args.SuppressKeyPress = True
            return

        if (alt and key == WinForms.Keys.Left) or (not alt and key == WinForms.Keys.PageUp):
            self.cycle_account(-1)
            args.Handled = True
            args.SuppressKeyPress = True
        elif (alt and key == WinForms.Keys.Right) or (not alt and key == WinForms.Keys.PageDown):
            self.cycle_account(1)
            args.Handled = True
            args.SuppressKeyPress = True
        elif key == WinForms.Keys.N and not alt and not shift:
            self.prompt_add_account()
            args.Handled = True
            args.SuppressKeyPress = True
        elif key == WinForms.Keys.B and not alt and not shift:
            self.toggle_sidebar()
            args.Handled = True
            args.SuppressKeyPress = True
        elif key == WinForms.Keys.T and not alt and not shift:
            self.toggle_timer_panel()
            args.Handled = True
            args.SuppressKeyPress = True
        elif key == WinForms.Keys.M and not alt and shift:
            self.mute_all()
            args.Handled = True
            args.SuppressKeyPress = True
        elif key == WinForms.Keys.M and not alt and not shift:
            if self.store.active_account_id:
                self._toggle_account_mute(self.store.active_account_id)
            args.Handled = True
            args.SuppressKeyPress = True

    def _on_viewport_resize(self, sender, args) -> None:
        if not self._closing:
            self.layout_panes()

    def _on_toolbar_resize(self, sender, args) -> None:
        if not self._closing:
            self._layout_toolbar_controls()

    def _on_form_shown(self, sender, args) -> None:
        self._form_shown = True
        self.layout_panes()
        if self.store.mobile_enabled:
            self.mobile_server.start()
        self._sync_mobile_button()
        if self._on_shown_callback is not None:
            self._on_shown_callback(self)

    def _on_form_closing(self, sender, args) -> None:
        self._closing = True
        try:
            self._preload_timer.Stop()
            self._preload_timer.Dispose()
            self._batch_login_timer.Stop()
            self._batch_login_timer.Dispose()
            self._elapsed_timer.Stop()
            self._elapsed_timer.Dispose()
        except Exception:
            pass
        try:
            self.mobile_server.stop()
        except Exception as exc:
            logger.warning("Failed stopping mobile_server on close: %s", exc)
        try:
            is_max = self.WindowState == WinForms.FormWindowState.Maximized
            self.store.window_maximized = is_max
            if not is_max and self.WindowState == WinForms.FormWindowState.Normal:
                self.store.window_width = max(900, int(self.Width))
                self.store.window_height = max(600, int(self.Height))
            self.store.save()
        except Exception as exc:
            logger.warning("Failed saving config on close: %s", exc)

        for pane in list(self._panes.values()):
            pane.dispose_clean()
        self._panes.clear()
        try:
            self._toolbar_course_handlers.clear()
            self.toolbar_courses_menu.Dispose()
        except Exception:
            pass
