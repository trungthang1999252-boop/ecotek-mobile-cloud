"""Modern WinForms dialogs for account management and shortcut help."""

from __future__ import annotations

import io
import threading
import webbrowser
from typing import Callable, Optional

from src.cccd_scanner import (
    ScannedCccdEntry,
    ScanResult,
    is_valid_vn_cccd,
    scan_cccd_images,
)
from src.mobile_server import MobileCompanionServer, generate_qr_png
from src.webview_env import (
    Color,
    DrawingImage,
    Font,
    FontStyle,
    MemoryStream,
    Padding,
    Point,
    Size,
    WinForms,
)

_BG_COLOR = Color.FromArgb(255, 248, 250, 252)
_TEXT_DARK = Color.FromArgb(255, 15, 23, 42)
_TEXT_MUTED = Color.FromArgb(255, 71, 85, 105)
_PRIMARY = Color.FromArgb(255, 37, 99, 235)
_SECONDARY_BG = Color.FromArgb(255, 226, 232, 240)
_BORDER = Color.FromArgb(255, 203, 213, 225)


def _style_button(
    btn: WinForms.Button,
    bg: Color,
    fg: Color,
    font_size: float = 9.5,
    bold: bool = False,
) -> WinForms.Button:
    btn.FlatStyle = WinForms.FlatStyle.Flat
    btn.FlatAppearance.BorderSize = 0
    btn.BackColor = bg
    btn.ForeColor = fg
    btn.Cursor = WinForms.Cursors.Hand
    style = FontStyle.Bold if bold else FontStyle.Regular
    btn.Font = Font("Segoe UI", font_size, style)
    return btn


class AccountDialog(WinForms.Form):
    """Dialog for adding or editing a single account."""

    def __init__(
        self,
        parent: WinForms.Control | None,
        title: str,
        name: str = "",
        note: str = "",
    ) -> None:
        super().__init__()
        self.Text = title
        self.ClientSize = Size(420, 210)
        self.FormBorderStyle = WinForms.FormBorderStyle.FixedDialog
        self.MaximizeBox = False
        self.MinimizeBox = False
        self.ShowInTaskbar = False
        self.StartPosition = (
            WinForms.FormStartPosition.CenterParent
            if parent is not None
            else WinForms.FormStartPosition.CenterScreen
        )
        self.BackColor = _BG_COLOR
        self.Font = Font("Segoe UI", 9.5)

        lbl_name = WinForms.Label()
        lbl_name.Text = "Tên hiển thị tài khoản:"
        lbl_name.Location = Point(20, 18)
        lbl_name.Size = Size(380, 20)
        lbl_name.ForeColor = _TEXT_DARK
        lbl_name.Font = Font("Segoe UI", 9.5, FontStyle.Bold)

        self.txt_name = WinForms.TextBox()
        self.txt_name.Text = name
        self.txt_name.Location = Point(20, 42)
        self.txt_name.Size = Size(380, 28)
        self.txt_name.BorderStyle = WinForms.BorderStyle.FixedSingle

        lbl_note = WinForms.Label()
        lbl_note.Text = "Ghi chú / CCCD / Hạng bằng (tùy chọn, dễ phân biệt & copy):"
        lbl_note.Location = Point(20, 82)
        lbl_note.Size = Size(380, 20)
        lbl_note.ForeColor = _TEXT_MUTED

        self.txt_note = WinForms.TextBox()
        self.txt_note.Text = note
        self.txt_note.Location = Point(20, 106)
        self.txt_note.Size = Size(380, 28)
        self.txt_note.BorderStyle = WinForms.BorderStyle.FixedSingle

        self.btn_ok = _style_button(WinForms.Button(), _PRIMARY, Color.White, 9.5, True)
        self.btn_ok.Text = "Lưu"
        self.btn_ok.Location = Point(220, 152)
        self.btn_ok.Size = Size(86, 36)
        self.btn_ok.DialogResult = WinForms.DialogResult.OK

        self.btn_cancel = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.5, False
        )
        self.btn_cancel.Text = "Hủy"
        self.btn_cancel.Location = Point(314, 152)
        self.btn_cancel.Size = Size(86, 36)
        self.btn_cancel.DialogResult = WinForms.DialogResult.Cancel

        self.Controls.Add(lbl_name)
        self.Controls.Add(self.txt_name)
        self.Controls.Add(lbl_note)
        self.Controls.Add(self.txt_note)
        self.Controls.Add(self.btn_ok)
        self.Controls.Add(self.btn_cancel)

        self.AcceptButton = self.btn_ok
        self.CancelButton = self.btn_cancel

    @property
    def account_name(self) -> str:
        return (self.txt_name.Text or "").strip()

    @property
    def account_note(self) -> str:
        return (self.txt_note.Text or "").strip()


class BatchAddDialog(WinForms.Form):
    """Dialog for pasting multiple accounts at once (one per line)."""

    def __init__(self, parent: WinForms.Control | None) -> None:
        super().__init__()
        self.Text = "Thêm nhiều tài khoản cùng lúc"
        self.ClientSize = Size(480, 340)
        self.FormBorderStyle = WinForms.FormBorderStyle.FixedDialog
        self.MaximizeBox = False
        self.MinimizeBox = False
        self.ShowInTaskbar = False
        self.StartPosition = (
            WinForms.FormStartPosition.CenterParent
            if parent is not None
            else WinForms.FormStartPosition.CenterScreen
        )
        self.BackColor = _BG_COLOR
        self.Font = Font("Segoe UI", 9.5)

        lbl_hint = WinForms.Label()
        lbl_hint.Text = (
            "Mỗi dòng là một tài khoản. Có thể ghi dạng:\r\n"
            "  Tên học viên   hoặc   Tên học viên | CCCD / Ghi chú"
        )
        lbl_hint.Location = Point(20, 14)
        lbl_hint.Size = Size(440, 42)
        lbl_hint.ForeColor = _TEXT_MUTED

        self.txt_lines = WinForms.TextBox()
        self.txt_lines.Multiline = True
        self.txt_lines.AcceptsReturn = True
        self.txt_lines.ScrollBars = WinForms.ScrollBars.Vertical
        self.txt_lines.Location = Point(20, 62)
        self.txt_lines.Size = Size(440, 210)
        self.txt_lines.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.txt_lines.Font = Font("Consolas", 10.0)
        self.txt_lines.Text = "Nguyễn Văn A | B2\r\nTrần Thị B | B1"

        self.btn_ok = _style_button(WinForms.Button(), _PRIMARY, Color.White, 9.5, True)
        self.btn_ok.Text = "Thêm danh sách"
        self.btn_ok.Location = Point(236, 286)
        self.btn_ok.Size = Size(130, 36)
        self.btn_ok.DialogResult = WinForms.DialogResult.OK

        self.btn_cancel = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.5, False
        )
        self.btn_cancel.Text = "Hủy"
        self.btn_cancel.Location = Point(374, 286)
        self.btn_cancel.Size = Size(86, 36)
        self.btn_cancel.DialogResult = WinForms.DialogResult.Cancel

        self.Controls.Add(lbl_hint)
        self.Controls.Add(self.txt_lines)
        self.Controls.Add(self.btn_ok)
        self.Controls.Add(self.btn_cancel)

        self.CancelButton = self.btn_cancel

    @property
    def lines(self) -> list[str]:
        raw = self.txt_lines.Text or ""
        return [line.strip() for line in raw.replace("\r\n", "\n").split("\n") if line.strip()]


class ShortcutsHelpDialog(WinForms.Form):
    """Quick reference dialog for keyboard shortcuts and usage tips."""

    def __init__(self, parent: WinForms.Control | None) -> None:
        super().__init__()
        self.Text = "Hướng dẫn & Phím tắt"
        self.ClientSize = Size(540, 490)
        self.FormBorderStyle = WinForms.FormBorderStyle.FixedDialog
        self.MaximizeBox = False
        self.MinimizeBox = False
        self.ShowInTaskbar = False
        self.StartPosition = (
            WinForms.FormStartPosition.CenterParent
            if parent is not None
            else WinForms.FormStartPosition.CenterScreen
        )
        self.BackColor = _BG_COLOR
        self.Font = Font("Segoe UI", 9.5)

        lbl_title = WinForms.Label()
        lbl_title.Text = "EcoTek LTX Multi-Session Studio"
        lbl_title.Location = Point(20, 14)
        lbl_title.Size = Size(500, 26)
        lbl_title.ForeColor = _TEXT_DARK
        lbl_title.Font = Font("Segoe UI", 12.0, FontStyle.Bold)

        box = WinForms.TextBox()
        box.Multiline = True
        box.ReadOnly = True
        box.ScrollBars = WinForms.ScrollBars.Vertical
        box.BackColor = Color.White
        box.ForeColor = _TEXT_DARK
        box.BorderStyle = WinForms.BorderStyle.FixedSingle
        box.Location = Point(20, 48)
        box.Size = Size(500, 374)
        box.Font = Font("Segoe UI", 9.5)
        box.Padding = Padding(8)
        box.Text = (
            "PHÍM TẮT NHANH:\r\n"
            "  • Ctrl + 1 .. Ctrl + 9       : Chuyển nhanh tới tài khoản 1..9\r\n"
            "  • Ctrl + 0                   : Mở nhanh lưới 4×2 (xem tới 8 tài khoản)\r\n"
            "  • Ctrl + Shift + 0           : Mở bố cục 1+N (1 ô chính to + các ô phụ nhỏ)\r\n"
            "  • Ctrl + Enter / Đúp tiêu đề : Phóng to tạm 1×1 để bấm dễ — bấm lại để thu về\r\n"
            "  • Esc                        : Thu ngay về bố cục nhiều bảng trước đó\r\n"
            "  • Ctrl + Space               : Nhảy tới bài đã hết giờ / tạm dừng / sắp xong nhất\r\n"
            "  • F11                        : Toàn khung gọn — ẩn thanh trên & thanh trái (F11/Esc để hiện lại)\r\n"
            "  • Ctrl + Alt + ← / →         : Tài khoản trước / Tài khoản sau\r\n"
            "  • Ctrl + Shift + ← / →       : Chuyển bài trước / bài tiếp đồng loạt cho tất cả TK đang mở\r\n"
            "  • Ctrl + Shift + C           : Mở danh sách chọn môn học EcoTek\r\n"
            "  • Ctrl + PageUp / PageDown   : Tài khoản trước / Tài khoản sau\r\n"
            "  • Ctrl + N                   : Thêm tài khoản mới\r\n"
            "  • Ctrl + B                   : Ẩn / Hiện thanh danh sách bên trái\r\n"
            "  • Ctrl + T                   : Ẩn / Hiện bảng giờ bài học đếm ngược mm:ss bên phải\r\n"
            "  • Ctrl + M / Ctrl + Shift + M: Tắt tiếng TK đang chọn / Tắt tiếng hết\r\n"
            "  • F5                         : Tải lại trang tài khoản đang chọn\r\n"
            "\r\n"
            "MẸO BẤM DỄ KHI CHIA NHIỀU BẢNG:\r\n"
            "  • Bấm đúp thanh tiêu đề của bất kỳ ô nào (hoặc nút ⤢) để phóng to 1×1,\r\n"
            "    bấm xong chỉ cần nhấn Esc hoặc '↩ Về lưới' để quay lại đúng lưới cũ.\r\n"
            "  • Chọn bố cục '1+N' để vừa học to ở ô chính bên trái vừa theo dõi ô phụ bên phải.\r\n"
            "  • Bật '🔍 Phóng to nút bấm web' trong menu '⋯' trên thanh công cụ để làm to nút web khi chia lưới.\r\n"
            "  • Bật '📌 Giữ vị trí nút chuyển bài' trong menu '⋯' để tự cố định vị trí nút chuyển bài.\r\n"
            "  • Nút '⏭ / Bài tiếp ⏭ / ⏭ Chuyển hết' trên tiêu đề ô, thanh công cụ và bảng giờ tự động chuyển bài đồng loạt cho tất cả tài khoản đang mở đủ điều kiện (chuột phải sidebar hoặc menu '⋯' trên ô để chuyển riêng 1 TK).\r\n"
            "  • Nút '📚 Môn học' trên thanh công cụ, tiêu đề từng ô và bảng giờ giúp chọn môn đang học hoặc mở cùng lúc cho tất cả tài khoản đã mở.\r\n"
            "  • Bấm '📷 ĐN ảnh' để quét ảnh danh sách CCCD (RapidOCR + WinRT), tự mở đủ tab & đăng nhập.\r\n"
            "  • Bấm nút '⏱' trên thanh công cụ (hoặc Ctrl+T) để ẩn/hiện bảng '⏱ GIỜ BÀI HỌC' bên phải;\r\n"
            "    bảng đếm ngược chính xác về 00:00 (xanh lá khi xong, cam nếu bị tạm dừng).\r\n"
            "  • Dùng '⏱ Nhảy tới bài sắp xong' trong menu '⋯' (hoặc Ctrl+Space) để nhảy ngay tới bài đã hết giờ.\r\n"
            "  • Dùng '⚡ Mở sẵn tất cả tài khoản' trong menu '⋯' để tải ngầm sẵn mọi tài khoản — chuyển 0ms.\r\n"
            "  • Chuột phải vào thẻ ở thanh trái để đổi tên, copy CCCD, đăng xuất riêng hoặc xóa."
        )
        box.SelectionStart = 0
        box.SelectionLength = 0

        btn_close = _style_button(WinForms.Button(), _PRIMARY, Color.White, 9.5, True)
        btn_close.Text = "Đóng"
        btn_close.Location = Point(430, 438)
        btn_close.Size = Size(90, 34)
        btn_close.DialogResult = WinForms.DialogResult.OK

        self.Controls.Add(lbl_title)
        self.Controls.Add(box)
        self.Controls.Add(btn_close)
        self.AcceptButton = btn_close
        self.CancelButton = btn_close


class MobileShareDialog(WinForms.Form):
    """Dialog showing LAN share URL, QR code, and Home Screen PWA guide."""

    def __init__(
        self,
        parent: WinForms.Control | None,
        server: MobileCompanionServer,
        store,
        on_toggle_server: Callable[[bool], bool],
        on_regenerate_token: Callable[[], str],
    ) -> None:
        super().__init__()
        self._server = server
        self._store = store
        self._on_toggle_server = on_toggle_server
        self._on_regenerate_token = on_regenerate_token
        self._qr_image = None
        self._keep_handlers: list = []

        self.Text = "Mở trên điện thoại & Chia sẻ màn hình"
        self.ClientSize = Size(560, 420)
        self.FormBorderStyle = WinForms.FormBorderStyle.FixedDialog
        self.MaximizeBox = False
        self.MinimizeBox = False
        self.ShowInTaskbar = False
        self.StartPosition = (
            WinForms.FormStartPosition.CenterParent
            if parent is not None
            else WinForms.FormStartPosition.CenterScreen
        )
        self.BackColor = _BG_COLOR
        self.Font = Font("Segoe UI", 9.5)

        self.lbl_status = WinForms.Label()
        self.lbl_status.Location = Point(20, 14)
        self.lbl_status.Size = Size(370, 26)
        self.lbl_status.Font = Font("Segoe UI", 10.5, FontStyle.Bold)

        self.btn_toggle = _style_button(
            WinForms.Button(), Color.FromArgb(255, 220, 38, 38), Color.White, 9.0, True
        )
        self.btn_toggle.Location = Point(400, 12)
        self.btn_toggle.Size = Size(140, 32)
        h_toggle = lambda s, e: self._handle_toggle()
        self.btn_toggle.Click += h_toggle
        self._keep_handlers.append(h_toggle)

        lbl_url = WinForms.Label()
        lbl_url.Text = "Link truy cập qua cùng mạng Wi-Fi:"
        lbl_url.Location = Point(20, 52)
        lbl_url.Size = Size(300, 20)
        lbl_url.ForeColor = _TEXT_MUTED

        self.txt_url = WinForms.TextBox()
        self.txt_url.ReadOnly = True
        self.txt_url.Location = Point(20, 74)
        self.txt_url.Size = Size(428, 28)
        self.txt_url.BackColor = Color.White
        self.txt_url.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.txt_url.Font = Font("Consolas", 9.25)

        self.btn_copy = _style_button(WinForms.Button(), _PRIMARY, Color.White, 9.0, True)
        self.btn_copy.Text = "Copy link"
        self.btn_copy.Location = Point(454, 72)
        self.btn_copy.Size = Size(86, 30)
        h_copy = lambda s, e: self._handle_copy()
        self.btn_copy.Click += h_copy
        self._keep_handlers.append(h_copy)

        self.btn_open_pc = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.0, False
        )
        self.btn_open_pc.Text = "Mở thử trên PC"
        self.btn_open_pc.Location = Point(20, 112)
        self.btn_open_pc.Size = Size(132, 32)
        h_open = lambda s, e: self._handle_open_pc()
        self.btn_open_pc.Click += h_open
        self._keep_handlers.append(h_open)

        self.btn_regen = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.0, False
        )
        self.btn_regen.Text = "Đổi mã bảo mật"
        self.btn_regen.Location = Point(160, 112)
        self.btn_regen.Size = Size(132, 32)
        h_regen = lambda s, e: self._handle_regen()
        self.btn_regen.Click += h_regen
        self._keep_handlers.append(h_regen)

        self.btn_push_update = _style_button(
            WinForms.Button(), Color.FromArgb(255, 5, 150, 105), Color.White, 9.0, True
        )
        self.btn_push_update.Text = "🔄 Cập nhật bản mới lên ĐT"
        self.btn_push_update.Location = Point(300, 112)
        self.btn_push_update.Size = Size(240, 32)
        h_push = lambda s, e: self._handle_push_update()
        self.btn_push_update.Click += h_push
        self._keep_handlers.append(h_push)

        # QR Box (left)
        self.pic_qr = WinForms.PictureBox()
        self.pic_qr.Location = Point(20, 160)
        self.pic_qr.Size = Size(220, 220)
        self.pic_qr.BackColor = Color.White
        self.pic_qr.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.pic_qr.SizeMode = WinForms.PictureBoxSizeMode.Zoom

        # Guide panel (right)
        lbl_guide_title = WinForms.Label()
        lbl_guide_title.Text = "Thêm ra Màn hình chính (như app):"
        lbl_guide_title.Location = Point(258, 160)
        lbl_guide_title.Size = Size(282, 22)
        lbl_guide_title.ForeColor = _TEXT_DARK
        lbl_guide_title.Font = Font("Segoe UI", 9.5, FontStyle.Bold)

        lbl_guide = WinForms.Label()
        lbl_guide.Location = Point(258, 186)
        lbl_guide.Size = Size(282, 160)
        lbl_guide.ForeColor = _TEXT_MUTED
        lbl_guide.Font = Font("Segoe UI", 9.0)
        lbl_guide.Text = (
            "1. Đảm bảo điện thoại và máy tính bắt cùng 1 mạng Wi-Fi.\r\n\r\n"
            "2. Quét mã QR bên trái (hoặc gõ link ở trên) bằng Safari / Chrome.\r\n\r\n"
            "3. Ghim ra màn hình chính:\r\n"
            "   • iPhone (Safari): Chia sẻ → Thêm vào Màn hình chính.\r\n"
            "   • Android (Chrome): ⋮ → Thêm vào màn hình chính.\r\n\r\n"
            "Lưu ý Firewall: Nếu điện thoại không vào được do mạng Wi-Fi đang đặt chế độ Public, "
            "hãy cho phép cổng trong Windows Defender Firewall (TCP)."
        )

        self.btn_close = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.5, True
        )
        self.btn_close.Text = "Đóng"
        self.btn_close.Location = Point(450, 354)
        self.btn_close.Size = Size(90, 34)
        self.btn_close.DialogResult = WinForms.DialogResult.OK

        self.Controls.Add(self.lbl_status)
        self.Controls.Add(self.btn_toggle)
        self.Controls.Add(lbl_url)
        self.Controls.Add(self.txt_url)
        self.Controls.Add(self.btn_copy)
        self.Controls.Add(self.btn_open_pc)
        self.Controls.Add(self.btn_regen)
        self.Controls.Add(self.btn_push_update)
        self.Controls.Add(self.pic_qr)
        self.Controls.Add(lbl_guide_title)
        self.Controls.Add(lbl_guide)
        self.Controls.Add(self.btn_close)

        self.AcceptButton = self.btn_close
        self.CancelButton = self.btn_close
        self.FormClosed += lambda s, e: self._dispose_qr()

        self._refresh_state()

    def _dispose_qr(self) -> None:
        if self._qr_image is not None:
            try:
                self.pic_qr.Image = None
                self._qr_image.Dispose()
            except Exception:
                pass
            self._qr_image = None

    def _refresh_state(self) -> None:
        running = self._server.is_running
        url = self._server.get_share_url()
        self.txt_url.Text = url
        if running:
            self.lbl_status.Text = f"● Đang chia sẻ tại cổng {self._server.port}"
            self.lbl_status.ForeColor = Color.FromArgb(255, 22, 163, 74)
            self.btn_toggle.Text = "Tắt chia sẻ"
            self.btn_toggle.BackColor = Color.FromArgb(255, 220, 38, 38)
            self.btn_open_pc.Enabled = True
            self.btn_copy.Enabled = True
            self.btn_push_update.Enabled = True
            self.btn_push_update.Text = "🔄 Cập nhật bản mới lên ĐT"
            self._render_qr(url)
        else:
            self.lbl_status.Text = "● Đang tắt chia sẻ điện thoại"
            self.lbl_status.ForeColor = Color.FromArgb(255, 100, 116, 139)
            self.btn_toggle.Text = "Bật chia sẻ"
            self.btn_toggle.BackColor = Color.FromArgb(255, 22, 163, 74)
            self.btn_open_pc.Enabled = False
            self.btn_copy.Enabled = False
            self.btn_push_update.Enabled = False
            self.btn_push_update.Text = "🔄 Cập nhật bản mới lên ĐT"
            self._dispose_qr()

    def _render_qr(self, url: str) -> None:
        self._dispose_qr()
        try:
            png_bytes = generate_qr_png(url, box_size=8)
            ms = MemoryStream(bytes(png_bytes))
            self._qr_image = DrawingImage.FromStream(ms)
            self.pic_qr.Image = self._qr_image
        except Exception:
            pass

    def _handle_toggle(self) -> None:
        want_enable = not self._server.is_running
        self._on_toggle_server(want_enable)
        self._refresh_state()

    def _handle_copy(self) -> None:
        try:
            WinForms.Clipboard.SetText(self.txt_url.Text)
            self.btn_copy.Text = "Đã copy!"
        except Exception:
            pass

    def _handle_open_pc(self) -> None:
        if self._server.is_running:
            webbrowser.open(self._server.get_share_url(localhost=True))

    def _handle_push_update(self) -> None:
        if self._server.is_running:
            ver, _ = self._server.reload_mobile_ui(force_bump=True)
            self.btn_push_update.Text = f"✓ Đã gửi cập nhật ({ver})"

    def _handle_regen(self) -> None:
        ans = WinForms.MessageBox.Show(
            self,
            "Đổi mã bảo mật sẽ làm link/biểu tượng cũ trên điện thoại cần quét lại mã QR.\nBạn có muốn tiếp tục?",
            "Xác nhận đổi mã",
            WinForms.MessageBoxButtons.YesNo,
            WinForms.MessageBoxIcon.Question,
        )
        if ans == WinForms.DialogResult.Yes:
            self._on_regenerate_token()
            self.btn_copy.Text = "Copy link"
            self._refresh_state()


class BatchImageLoginDialog(WinForms.Form):
    """Dialog to scan CCCD list images with dual OCR, verify 1-to-1, and auto-login."""

    def __init__(self, parent: WinForms.Control | None) -> None:
        super().__init__()
        self._sources: list = []
        self._row_entries: list[Optional[ScannedCccdEntry]] = []
        self._full_img = None
        self._crop_img = None
        self._scanning = False
        self._updating_grid = False
        self._selected_entries: list[tuple[str, str]] = []
        self._keep_handlers: list = []

        self.Text = "Đăng nhập hàng loạt từ ảnh danh sách CCCD"
        self.ClientSize = Size(900, 640)
        self.FormBorderStyle = WinForms.FormBorderStyle.FixedDialog
        self.MaximizeBox = False
        self.MinimizeBox = False
        self.ShowInTaskbar = False
        self.KeyPreview = True
        self.StartPosition = (
            WinForms.FormStartPosition.CenterParent
            if parent is not None
            else WinForms.FormStartPosition.CenterScreen
        )
        self.BackColor = _BG_COLOR
        self.Font = Font("Segoe UI", 9.0)

        # Top bar
        self.btn_pick_files = _style_button(WinForms.Button(), _PRIMARY, Color.White, 9.25, True)
        self.btn_pick_files.Text = "📁 Chọn ảnh danh sách..."
        self.btn_pick_files.Location = Point(16, 12)
        self.btn_pick_files.Size = Size(176, 36)
        h_pick = lambda s, e: self._on_pick_files()
        self.btn_pick_files.Click += h_pick
        self._keep_handlers.append(h_pick)

        self.btn_paste_img = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.0, True
        )
        self.btn_paste_img.Text = "📋 Dán ảnh (Ctrl+V)"
        self.btn_paste_img.Location = Point(200, 12)
        self.btn_paste_img.Size = Size(148, 36)
        h_paste = lambda s, e: self._on_paste_image()
        self.btn_paste_img.Click += h_paste
        self._keep_handlers.append(h_paste)

        self.btn_rescan = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.0, False
        )
        self.btn_rescan.Text = "🔄 Quét lại"
        self.btn_rescan.Location = Point(356, 12)
        self.btn_rescan.Size = Size(96, 36)
        self.btn_rescan.Enabled = False
        h_rescan = lambda s, e: self._on_rescan()
        self.btn_rescan.Click += h_rescan
        self._keep_handlers.append(h_rescan)

        self.lbl_scan_status = WinForms.Label()
        self.lbl_scan_status.Location = Point(462, 14)
        self.lbl_scan_status.Size = Size(422, 32)
        self.lbl_scan_status.ForeColor = _TEXT_MUTED
        self.lbl_scan_status.Font = Font("Segoe UI", 8.75)
        self.lbl_scan_status.Text = (
            "Chọn ảnh hoặc dán ảnh chụp danh sách (Ctrl+V) để quét kép RapidOCR + WinRT."
        )

        # Left preview pane
        lbl_full = WinForms.Label()
        lbl_full.Text = "Xem trước ảnh gốc:"
        lbl_full.Location = Point(16, 56)
        lbl_full.Size = Size(324, 20)
        lbl_full.ForeColor = _TEXT_DARK
        lbl_full.Font = Font("Segoe UI", 9.0, FontStyle.Bold)

        self.pic_full = WinForms.PictureBox()
        self.pic_full.Location = Point(16, 78)
        self.pic_full.Size = Size(324, 310)
        self.pic_full.BackColor = Color.White
        self.pic_full.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.pic_full.SizeMode = WinForms.PictureBoxSizeMode.Zoom

        lbl_crop = WinForms.Label()
        lbl_crop.Text = "Ảnh cắt số CCCD đang chọn (đối chiếu trực quan):"
        lbl_crop.Location = Point(16, 396)
        lbl_crop.Size = Size(324, 20)
        lbl_crop.ForeColor = _TEXT_DARK
        lbl_crop.Font = Font("Segoe UI", 8.75, FontStyle.Bold)

        self.pic_crop = WinForms.PictureBox()
        self.pic_crop.Location = Point(16, 418)
        self.pic_crop.Size = Size(324, 86)
        self.pic_crop.BackColor = Color.White
        self.pic_crop.BorderStyle = WinForms.BorderStyle.FixedSingle
        self.pic_crop.SizeMode = WinForms.PictureBoxSizeMode.Zoom

        self.lbl_crop_info = WinForms.Label()
        self.lbl_crop_info.Location = Point(16, 508)
        self.lbl_crop_info.Size = Size(324, 36)
        self.lbl_crop_info.ForeColor = _TEXT_MUTED
        self.lbl_crop_info.Font = Font("Segoe UI", 8.25)
        self.lbl_crop_info.Text = ""

        # Right DataGridView pane
        lbl_grid = WinForms.Label()
        lbl_grid.Text = "Danh sách CCCD đã quét (mỗi CCCD chỉ 1 tab — sửa trực tiếp nếu cần):"
        lbl_grid.Location = Point(354, 56)
        lbl_grid.Size = Size(530, 20)
        lbl_grid.ForeColor = _TEXT_DARK
        lbl_grid.Font = Font("Segoe UI", 9.0, FontStyle.Bold)

        self.grid = WinForms.DataGridView()
        self.grid.Location = Point(354, 78)
        self.grid.Size = Size(530, 392)
        self.grid.AllowUserToAddRows = False
        self.grid.AllowUserToDeleteRows = False
        self.grid.RowHeadersVisible = False
        self.grid.MultiSelect = False
        self.grid.BackgroundColor = Color.White
        self.grid.SelectionMode = WinForms.DataGridViewSelectionMode.FullRowSelect
        self.grid.AutoSizeColumnsMode = getattr(
            WinForms.DataGridViewAutoSizeColumnsMode, "None"
        )
        self.grid.EditMode = WinForms.DataGridViewEditMode.EditOnEnter

        col_sel = WinForms.DataGridViewCheckBoxColumn()
        col_sel.Name = "sel"
        col_sel.HeaderText = "Chọn"
        col_sel.Width = 44

        col_stt = WinForms.DataGridViewTextBoxColumn()
        col_stt.Name = "stt"
        col_stt.HeaderText = "STT"
        col_stt.Width = 38
        col_stt.ReadOnly = True

        col_name = WinForms.DataGridViewTextBoxColumn()
        col_name.Name = "name"
        col_name.HeaderText = "Họ tên"
        col_name.Width = 172

        col_cccd = WinForms.DataGridViewTextBoxColumn()
        col_cccd.Name = "cccd"
        col_cccd.HeaderText = "Số CCCD (12 số)"
        col_cccd.Width = 138

        col_status = WinForms.DataGridViewTextBoxColumn()
        col_status.Name = "status"
        col_status.HeaderText = "Kiểm chứng"
        col_status.Width = 118
        col_status.ReadOnly = True

        for col in (col_sel, col_stt, col_name, col_cccd, col_status):
            self.grid.Columns.Add(col)

        h_sel = lambda s, e: self._on_grid_selection_changed()
        h_val = lambda s, e: self._on_grid_cell_changed(e)
        h_dirty = lambda s, e: self._on_grid_dirty_state_changed()
        self.grid.SelectionChanged += h_sel
        self.grid.CellValueChanged += h_val
        self.grid.CurrentCellDirtyStateChanged += h_dirty
        self._keep_handlers.extend([h_sel, h_val, h_dirty])

        # Row buttons
        self.btn_add_row = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 8.75, False
        )
        self.btn_add_row.Text = "+ Thêm dòng"
        self.btn_add_row.Location = Point(354, 476)
        self.btn_add_row.Size = Size(104, 30)
        h_ar = lambda s, e: self._on_add_row()
        self.btn_add_row.Click += h_ar
        self._keep_handlers.append(h_ar)

        self.btn_del_row = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 8.75, False
        )
        self.btn_del_row.Text = "✕ Xóa dòng"
        self.btn_del_row.Location = Point(464, 476)
        self.btn_del_row.Size = Size(100, 30)
        h_dr = lambda s, e: self._on_delete_row()
        self.btn_del_row.Click += h_dr
        self._keep_handlers.append(h_dr)

        self.btn_check_all = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 8.75, False
        )
        self.btn_check_all.Text = "✓ Chọn hết"
        self.btn_check_all.Location = Point(570, 476)
        self.btn_check_all.Size = Size(100, 30)
        h_ca = lambda s, e: self._on_toggle_all_checked()
        self.btn_check_all.Click += h_ca
        self._keep_handlers.append(h_ca)

        # Options & summary
        self.chk_auto_layout = WinForms.CheckBox()
        self.chk_auto_layout.Checked = True
        self.chk_auto_layout.Location = Point(354, 514)
        self.chk_auto_layout.Size = Size(530, 22)
        self.chk_auto_layout.Text = "Đưa nhóm tab lên đầu & tự chia lưới vừa đủ số tab"
        self.chk_auto_layout.ForeColor = _TEXT_DARK

        self.chk_remove_empty = WinForms.CheckBox()
        self.chk_remove_empty.Checked = True
        self.chk_remove_empty.Location = Point(354, 538)
        self.chk_remove_empty.Size = Size(530, 22)
        self.chk_remove_empty.Text = (
            "Xóa các tab mẫu trống chưa có CCCD (chỉ giữ đúng số tab theo danh sách)"
        )
        self.chk_remove_empty.ForeColor = _TEXT_DARK

        self.lbl_summary = WinForms.Label()
        self.lbl_summary.Location = Point(16, 550)
        self.lbl_summary.Size = Size(324, 74)
        self.lbl_summary.ForeColor = _TEXT_DARK
        self.lbl_summary.Font = Font("Segoe UI", 8.75, FontStyle.Bold)
        self.lbl_summary.Text = "Chưa có dữ liệu CCCD."

        self.btn_launch = _style_button(
            WinForms.Button(), Color.FromArgb(255, 5, 150, 105), Color.White, 9.5, True
        )
        self.btn_launch.Text = "🚀 Mở tab & Đăng nhập"
        self.btn_launch.Location = Point(576, 580)
        self.btn_launch.Size = Size(204, 40)
        self.btn_launch.Enabled = False
        h_launch = lambda s, e: self._on_launch()
        self.btn_launch.Click += h_launch
        self._keep_handlers.append(h_launch)

        self.btn_cancel = _style_button(
            WinForms.Button(), _SECONDARY_BG, _TEXT_DARK, 9.5, False
        )
        self.btn_cancel.Text = "Đóng"
        self.btn_cancel.Location = Point(788, 580)
        self.btn_cancel.Size = Size(96, 40)
        self.btn_cancel.DialogResult = WinForms.DialogResult.Cancel

        for ctrl in (
            self.btn_pick_files,
            self.btn_paste_img,
            self.btn_rescan,
            self.lbl_scan_status,
            lbl_full,
            self.pic_full,
            lbl_crop,
            self.pic_crop,
            self.lbl_crop_info,
            lbl_grid,
            self.grid,
            self.btn_add_row,
            self.btn_del_row,
            self.btn_check_all,
            self.chk_auto_layout,
            self.chk_remove_empty,
            self.lbl_summary,
            self.btn_launch,
            self.btn_cancel,
        ):
            self.Controls.Add(ctrl)

        self.CancelButton = self.btn_cancel
        h_kd = self._on_dialog_keydown
        h_fc = lambda s, e: self._dispose_images()
        self.KeyDown += h_kd
        self.FormClosed += h_fc
        self._keep_handlers.extend([h_kd, h_fc])

    @property
    def selected_entries(self) -> list[tuple[str, str]]:
        return list(self._selected_entries)

    @property
    def auto_layout(self) -> bool:
        return bool(self.chk_auto_layout.Checked)

    @property
    def remove_empty_placeholders(self) -> bool:
        return bool(self.chk_remove_empty.Checked)

    def _dispose_full_img(self) -> None:
        if self._full_img is not None:
            try:
                self.pic_full.Image = None
                self._full_img.Dispose()
            except Exception:
                pass
            self._full_img = None

    def _dispose_crop_img(self) -> None:
        if self._crop_img is not None:
            try:
                self.pic_crop.Image = None
                self._crop_img.Dispose()
            except Exception:
                pass
            self._crop_img = None

    def _dispose_images(self) -> None:
        self._dispose_full_img()
        self._dispose_crop_img()

    def _set_full_preview(self, source) -> None:
        self._dispose_full_img()
        try:
            if isinstance(source, (bytes, bytearray)):
                ms = MemoryStream(bytes(source))
                self._full_img = DrawingImage.FromStream(ms)
            else:
                self._full_img = DrawingImage.FromFile(str(source))
            self.pic_full.Image = self._full_img
        except Exception:
            pass

    def _set_crop_preview(self, png_bytes: bytes) -> None:
        self._dispose_crop_img()
        if not png_bytes:
            return
        try:
            ms = MemoryStream(bytes(png_bytes))
            self._crop_img = DrawingImage.FromStream(ms)
            self.pic_crop.Image = self._crop_img
        except Exception:
            pass

    def _on_dialog_keydown(self, sender, args) -> None:
        if (
            args.Control
            and args.KeyCode == WinForms.Keys.V
            and not self.grid.IsCurrentCellInEditMode
        ):
            self._on_paste_image()
            args.Handled = True
            args.SuppressKeyPress = True

    def _on_pick_files(self) -> None:
        if self._scanning:
            return
        ofd = WinForms.OpenFileDialog()
        ofd.Title = "Chọn ảnh danh sách CCCD"
        ofd.Filter = "Ảnh danh sách (*.png;*.jpg;*.jpeg;*.bmp;*.webp)|*.png;*.jpg;*.jpeg;*.bmp;*.webp|Tất cả (*.*)|*.*"
        ofd.Multiselect = True
        try:
            if ofd.ShowDialog(self) == WinForms.DialogResult.OK and ofd.FileNames:
                paths = [str(p) for p in ofd.FileNames]
                if paths:
                    self._start_scan(paths)
        finally:
            ofd.Dispose()

    def _on_paste_image(self) -> None:
        if self._scanning:
            return
        try:
            if not WinForms.Clipboard.ContainsImage():
                self.lbl_scan_status.Text = "Clipboard hiện chưa có ảnh. Hãy chụp/copy ảnh trước rồi bấm Ctrl+V."
                return
            img = WinForms.Clipboard.GetImage()
            if img is None:
                return
            ms = MemoryStream()
            try:
                from System.Drawing.Imaging import ImageFormat

                img.Save(ms, ImageFormat.Png)
                png_bytes = bytes(ms.ToArray())
            finally:
                ms.Dispose()
                img.Dispose()
            if png_bytes:
                self._start_scan([png_bytes])
        except Exception as exc:
            self.lbl_scan_status.Text = f"Không đọc được ảnh từ Clipboard: {exc}"

    def _on_rescan(self) -> None:
        if self._sources and not self._scanning:
            self._start_scan(self._sources)

    def _start_scan(self, sources: list) -> None:
        self._sources = list(sources)
        self._scanning = True
        self.btn_pick_files.Enabled = False
        self.btn_paste_img.Enabled = False
        self.btn_rescan.Enabled = False
        self.btn_launch.Enabled = False
        self.lbl_scan_status.ForeColor = _PRIMARY
        self.lbl_scan_status.Text = f"⏳ Đang quét kép (RapidOCR + WinRT) {len(sources)} ảnh..."
        self._set_full_preview(sources[0])

        def _worker() -> None:
            scan_res = None
            err_msg = ""
            try:
                scan_res = scan_cccd_images(sources)
            except Exception as exc:
                err_msg = str(exc)

            def _done() -> None:
                if self.IsDisposed:
                    return
                self._apply_scan_result(scan_res, err_msg)

            try:
                if not self.IsDisposed:
                    self.BeginInvoke(WinForms.MethodInvoker(_done))
            except Exception:
                pass

        threading.Thread(target=_worker, daemon=True).start()

    def _apply_scan_result(
        self, scan_res: Optional[ScanResult], err_msg: str
    ) -> None:
        self._scanning = False
        self.btn_pick_files.Enabled = True
        self.btn_paste_img.Enabled = True
        self.btn_rescan.Enabled = bool(self._sources)

        if err_msg or scan_res is None:
            self.lbl_scan_status.ForeColor = Color.FromArgb(255, 220, 38, 38)
            self.lbl_scan_status.Text = f"Lỗi quét ảnh: {err_msg}"
            self._revalidate_grid()
            return

        self._updating_grid = True
        try:
            self.grid.Rows.Clear()
            self._row_entries.clear()
            for idx, entry in enumerate(scan_res.entries, start=1):
                r_idx = self.grid.Rows.Add(
                    True,
                    str(idx),
                    entry.name,
                    entry.cccd,
                    "",
                )
                self._row_entries.append(entry)
        finally:
            self._updating_grid = False

        engines_txt = " + ".join(scan_res.engines_used) or "OCR"
        dup_txt = (
            f" • Đã lọc {scan_res.duplicates_removed} CCCD trùng"
            if scan_res.duplicates_removed
            else ""
        )
        self.lbl_scan_status.ForeColor = Color.FromArgb(255, 22, 163, 74)
        self.lbl_scan_status.Text = (
            f"✓ Quét xong ({engines_txt}): tìm thấy {len(scan_res.entries)} CCCD duy nhất{dup_txt}."
        )

        self._revalidate_grid()
        if self.grid.Rows.Count > 0:
            self.grid.CurrentCell = self.grid.Rows[0].Cells[2]
            self._on_grid_selection_changed()

    def _on_grid_selection_changed(self) -> None:
        if self.grid.CurrentRow is None:
            self._set_crop_preview(b"")
            self.lbl_crop_info.Text = ""
            return
        r_idx = int(self.grid.CurrentRow.Index)
        if 0 <= r_idx < len(self._row_entries):
            entry = self._row_entries[r_idx]
            if entry is not None:
                self._set_crop_preview(entry.crop_png)
                r_txt = entry.rapid_read or "—"
                w_txt = entry.winrt_read or "—"
                self.lbl_crop_info.Text = (
                    f"RapidOCR: {r_txt}   |   WinRT: {w_txt}   (độ tin cậy {int(round(entry.confidence * 100))}%)"
                )
                return
        self._set_crop_preview(b"")
        self.lbl_crop_info.Text = "Dòng thêm thủ công (chưa có ảnh cắt)."

    def _on_grid_dirty_state_changed(self) -> None:
        if self.grid.IsCurrentCellDirty and self.grid.CurrentCell is not None:
            if int(self.grid.CurrentCell.ColumnIndex) == 0:
                self.grid.CommitEdit(WinForms.DataGridViewDataErrorContexts.Commit)

    def _on_grid_cell_changed(self, args) -> None:
        if self._updating_grid or args is None or args.RowIndex < 0:
            return
        if args.ColumnIndex == 3:
            cell = self.grid.Rows[args.RowIndex].Cells[3]
            digits = "".join(ch for ch in str(cell.Value or "") if ch.isdigit())
            self._updating_grid = True
            try:
                cell.Value = digits
            finally:
                self._updating_grid = False
        self._revalidate_grid()

    def _on_add_row(self) -> None:
        self._updating_grid = True
        try:
            idx = self.grid.Rows.Add(True, str(self.grid.Rows.Count + 1), "", "", "")
            self._row_entries.append(None)
        finally:
            self._updating_grid = False
        self._revalidate_grid()
        if 0 <= idx < self.grid.Rows.Count:
            self.grid.CurrentCell = self.grid.Rows[idx].Cells[2]

    def _on_delete_row(self) -> None:
        if self.grid.CurrentRow is None:
            return
        r_idx = int(self.grid.CurrentRow.Index)
        if 0 <= r_idx < self.grid.Rows.Count:
            self._updating_grid = True
            try:
                self.grid.Rows.RemoveAt(r_idx)
                if 0 <= r_idx < len(self._row_entries):
                    self._row_entries.pop(r_idx)
            finally:
                self._updating_grid = False
            self._revalidate_grid()
            self._on_grid_selection_changed()

    def _on_toggle_all_checked(self) -> None:
        if self.grid.Rows.Count == 0:
            return
        any_unchecked = any(
            not bool(self.grid.Rows[i].Cells[0].Value)
            for i in range(self.grid.Rows.Count)
        )
        self._updating_grid = True
        try:
            for i in range(self.grid.Rows.Count):
                self.grid.Rows[i].Cells[0].Value = any_unchecked
        finally:
            self._updating_grid = False
        self._revalidate_grid()

    def _revalidate_grid(self) -> None:
        checked_counts: dict[str, int] = {}
        for i in range(self.grid.Rows.Count):
            checked = bool(self.grid.Rows[i].Cells[0].Value)
            cccd = "".join(
                ch for ch in str(self.grid.Rows[i].Cells[3].Value or "") if ch.isdigit()
            )
            if checked and cccd:
                checked_counts[cccd] = checked_counts.get(cccd, 0) + 1

        verified_cnt = 0
        check_cnt = 0
        checked_total = 0
        invalid_checked = 0
        dup_checked = 0

        self._updating_grid = True
        try:
            for i in range(self.grid.Rows.Count):
                row = self.grid.Rows[i]
                row.Cells[1].Value = str(i + 1)
                checked = bool(row.Cells[0].Value)
                cccd = "".join(
                    ch for ch in str(row.Cells[3].Value or "") if ch.isdigit()
                )
                entry = self._row_entries[i] if i < len(self._row_entries) else None

                valid_12 = len(cccd) == 12 and cccd.isdigit()
                valid_vn = is_valid_vn_cccd(cccd) if valid_12 else False
                is_dup = checked and valid_12 and checked_counts.get(cccd, 0) > 1

                if checked:
                    checked_total += 1

                if not valid_12:
                    if checked:
                        invalid_checked += 1
                    status_txt = "✕ Sai 12 số"
                    bg = Color.FromArgb(255, 254, 226, 226)
                elif is_dup:
                    dup_checked += 1
                    status_txt = "✕ Trùng CCCD"
                    bg = Color.FromArgb(255, 254, 226, 226)
                elif not valid_vn:
                    if checked:
                        check_cnt += 1
                    status_txt = "⚠ Kiểm tra (mã tỉnh/năm)"
                    bg = Color.FromArgb(255, 254, 243, 199)
                elif entry is not None and entry.cccd == cccd and entry.status == "verified":
                    if checked:
                        verified_cnt += 1
                    status_txt = "✓ Khớp 2 OCR"
                    bg = Color.FromArgb(255, 220, 252, 231)
                elif entry is not None and entry.cccd == cccd and entry.status == "high":
                    if checked:
                        verified_cnt += 1
                    status_txt = "✓ Tin cậy cao"
                    bg = Color.FromArgb(255, 239, 246, 255)
                else:
                    if entry is None or entry.cccd != cccd:
                        if checked:
                            verified_cnt += 1
                        status_txt = "✎ Đã kiểm/sửa"
                        bg = Color.FromArgb(255, 239, 246, 255)
                    else:
                        if checked:
                            check_cnt += 1
                        status_txt = "⚠ Kiểm tra"
                        bg = Color.FromArgb(255, 254, 243, 199)

                row.Cells[4].Value = status_txt
                for c_idx in range(self.grid.Columns.Count):
                    row.Cells[c_idx].Style.BackColor = bg
        finally:
            self._updating_grid = False

        if self.grid.Rows.Count == 0:
            self.lbl_summary.Text = "Chưa có dữ liệu CCCD."
            self.lbl_summary.ForeColor = _TEXT_MUTED
        elif invalid_checked > 0 or dup_checked > 0:
            self.lbl_summary.Text = (
                f"⚠ Có {invalid_checked} dòng sai 12 số, {dup_checked} dòng trùng CCCD.\r\n"
                "Hãy sửa hoặc bỏ chọn trước khi đăng nhập."
            )
            self.lbl_summary.ForeColor = Color.FromArgb(255, 220, 38, 38)
        else:
            self.lbl_summary.Text = (
                f"Sẵn sàng mở {checked_total} tab duy nhất (1 CCCD = 1 tab)\r\n"
                f"Khớp chuẩn: {verified_cnt}  •  Cần kiểm tra: {check_cnt}"
            )
            self.lbl_summary.ForeColor = Color.FromArgb(255, 21, 128, 61)

        self.btn_launch.Enabled = (
            not self._scanning
            and checked_total > 0
            and invalid_checked == 0
            and dup_checked == 0
        )

    def _on_launch(self) -> None:
        self._revalidate_grid()
        entries: list[tuple[str, str]] = []
        seen: set[str] = set()
        for i in range(self.grid.Rows.Count):
            row = self.grid.Rows[i]
            if not bool(row.Cells[0].Value):
                continue
            name = str(row.Cells[2].Value or "").strip()
            cccd = "".join(ch for ch in str(row.Cells[3].Value or "") if ch.isdigit())
            if len(cccd) != 12 or cccd in seen:
                return
            seen.add(cccd)
            entries.append((name, cccd))
        if not entries:
            return
        self._selected_entries = entries
        self.DialogResult = WinForms.DialogResult.OK
        self.Close()
