---
title: EcoTek Cloud Studio
emoji: 🚗
colorFrom: blue
colorTo: indigo
sdk: docker
app_port: 7860
pinned: false
---

# EcoTek LTX Multi-Session Studio

Ứng dụng desktop Windows hỗ trợ đăng nhập và học **nhiều tài khoản cùng lúc** trên trang `https://hoclythuyetlaixe.eco-tek.com.vn/` với các phiên trình duyệt **tách biệt hoàn toàn** (dùng nhân Microsoft Edge WebView2 có sẵn trên Windows, hỗ trợ tốt video H.264/MP4/AAC/HLS).

## Cách mở ứng dụng
- **Chạy nhanh (không hiện cửa sổ console):** Nhấp đúp [Chay_App.bat](Chay_App.bat)
- **Chạy kiểm tra log khi cần:** Nhấp đúp [Chay_App_Debug.bat](Chay_App_Debug.bat)

## Tính năng chính
- **Tách biệt phiên 100%:** Mỗi tài khoản sử dụng một `ProfileName` WebView2 riêng (`acc_<id>`), không bị lẫn cookie, không tự đăng xuất chéo và tự động giữ phiên đăng nhập sau khi tắt mở lại app.
- **Chia màn hình đa chế độ:** Chuyển nhanh giữa `1×1`, `1+N` (1 ô chính to + các ô phụ nhỏ), `2×1`, `2×2`, `3×2`, `4×2` (tới 8 ô), `3×3` (tới 9 ô) kèm phân trang, mức Zoom xuống `40%`–`50%`, tùy chọn **`🔍 Phóng to nút bấm web`** và **`📌 Giữ vị trí nút chuyển bài`** trong menu **`⋯`** trên thanh công cụ.
- **Phóng to tạm & Thu về 1 chạm (`0ms`):** Bấm đúp vào thanh tiêu đề bất kỳ ô nào (hoặc bấm nút `⤢` / `Ctrl + Enter`) để bung ô đó lên `1×1` bấm cho chuẩn, rồi nhấn `Esc` hoặc nút **`↩ Về lưới`** trên thanh công cụ để thu về đúng lưới cũ.
- **Bảng Giờ Bài Học Đếm Ngược (`mm:ss`) & Tiện ích thanh công cụ (`⏱`, `⋯`, `F11`):**
  - **`⏱` (`Ctrl+T`):** Ẩn/Hiện bảng **`⏱ GIỜ BÀI HỌC`** bên phải; tự động đọc thời gian thực tế của bài đang chạy (widget đếm ngược EcoTek / video / audio) và **đếm ngược chính xác về `00:00`**, kèm thanh tiến độ hoàn thành, cảnh báo khi bài bị tạm dừng (`⏸`), đổi màu xanh khi về `00:00`, nút chọn mốc cảnh báo sắp hết (`Tắt / 1p / 2p / 3p / 5p`), nút **`⏭ Chuyển hết`** ở chân bảng & nút **`⏭`** trên từng dòng để bấm chuyển bài đồng loạt cho tất cả tài khoản đang mở đủ điều kiện (tự sáng xanh khi web mở khóa) và **tự động đưa tab vừa về `00:00` nhảy lên đầu, các tab còn lại xếp theo thời gian từ ít tới nhiều** (có nút **`↕ Xếp: 00:00 đầu • Ít → Nhiều`** để bật/tắt nhanh).
  - **Liên kết nút chuyển bài ra bên ngoài (`⏮` / `Bài tiếp ⏭` / `⏭ Chuyển hết`):** Đọc trực tiếp trạng thái khóa/mở của nút chuyển bài trên EcoTek và đồng bộ ra thanh tiêu đề từng ô (kể cả khi chia lưới nhỏ `4×2`/`3×3`), thanh công cụ chính, bảng giờ bài học và giao diện điện thoại/Cloud. Mặc định chuyển đồng loạt cho **tất cả các tài khoản đang mở** đủ điều kiện (chuột phải thẻ ở thanh trái hoặc menu `⋯` trên từng ô để chuyển riêng 1 tài khoản), chỉ bấm khi web cho phép (hết giờ/đủ điều kiện).
  - **Liên kết chọn môn học ra bên ngoài (`📚 Môn học` / `Ctrl+Shift+C`):** Tự động đọc danh sách các môn học EcoTek (kèm tiến độ `%` và môn đang học `✓`) ra nút `📚` trên từng ô, thanh công cụ chính, bảng giờ bên phải và giao diện điện thoại/Cloud — hỗ trợ mở nhanh cho 1 tài khoản hoặc mở cùng lúc cho tất cả tài khoản đã mở.
  - Sau khi bấm chuyển sang bài tiếp theo, đồng hồ bài mới được tự động đồng bộ lại nhanh và vị trí tab tự cập nhật lại theo thời gian mới.
  - **`⚡ Mở sẵn tất cả tài khoản` (menu `⋯`):** Tải sẵn toàn bộ tài khoản chạy ngầm từng chiếc để chuyển qua lại tức thì 0ms.
  - **`⏱ Nhảy tới bài sắp xong` (menu `⋯` / `Ctrl+Space`):** Nhảy ngay tới bài đã về `00:00`, đang tạm dừng, hoặc sắp hết giờ nhất.
  - **`F11`:** Ẩn thanh công cụ & thanh trái để tối đa diện tích học (nhấn `F11` hoặc `Esc` để hiện lại).
  - Trên điện thoại (PWA): có sẵn đồng hồ đếm ngược `mm:ss` ở tiêu đề và tab **`⏱ Giờ`** riêng để theo dõi & đồng bộ từ xa.
- **Quản lý tiện lợi:**
  - **📷 Đăng nhập hàng loạt từ ảnh CCCD (`📷 ĐN ảnh`):** Chọn hoặc dán ảnh chụp danh sách học viên (`Ctrl+V`), app tự động quét kép bằng **RapidOCR + WinRT OCR** kết hợp kiểm tra cấu trúc CCCD 12 số Việt Nam, hiển thị ảnh cắt từng số để đối chiếu trực quan, lọc trùng tuyệt đối (**1 số CCCD = 1 tab**), tự động mở đúng số tab cần thiết và điền đăng nhập (tên đăng nhập & mật khẩu đều là số CCCD).
  - Lọc nhanh theo tên hoặc CCCD/ghi chú trên thanh trái; bấm `📋` để copy nhanh ghi chú/CCCD.
  - Thêm từng tài khoản hoặc dán hàng loạt dạng `Tên học viên | CCCD / Ghi chú`.
  - Chuột phải vào thẻ tài khoản để đổi tên, copy ghi chú/CCCD, tải lại, về trang chủ, di chuyển thứ tự, đăng xuất riêng hoặc xóa tài khoản.
  - Kiểm soát âm thanh nhanh: nút loa trên từng tài khoản, **🔇 Tắt hết**, **🔊 Chỉ TK**.

## Chia sẻ màn hình & Mở như app trên điện thoại (PWA)
1. Bấm nút **📱 Điện thoại** trên thanh công cụ trên cùng của ứng dụng máy tính.
2. Đảm bảo điện thoại và máy tính kết nối **cùng một mạng Wi-Fi**.
3. Quét mã **QR** (hoặc mở đường link `http://<IP>:8765/?token=<mã_bảo_mật>`) bằng **Safari** (iPhone) hoặc **Chrome** (Android).
4. **Thêm ra Màn hình chính** để dùng như app điện thoại:
   - **iPhone (Safari):** Bấm **Chia sẻ** → chọn **Thêm vào Màn hình chính**.
   - **Android (Chrome):** Bấm **⋮** → chọn **Thêm vào màn hình chính** / **Cài đặt ứng dụng**.
5. Mã bảo mật được lưu cố định trong `data/config.json`, nên biểu tượng trên màn hình chính dùng lâu dài không mất quyền sau khi tắt mở lại app. Có thể bấm **Đổi mã bảo mật** bất cứ lúc nào nếu muốn thu hồi link cũ.
6. **Cập nhật phiên bản mới về app điện thoại:** Khi có bản cập nhật giao diện mới trên máy tính, điện thoại sẽ tự hiện thanh thông báo **✨ Có bản cập nhật mới — Cập nhật ngay** (hoặc mở menu **⋯** → bấm **🔄 Cập nhật app điện thoại** để tải lại sạch cache mà không cần ghim lại icon). Trên máy tính cũng có nút **🔄 Cập nhật bản mới lên ĐT** trong cửa sổ **📱 Điện thoại**.

> **Lưu ý Windows Firewall:** Nếu mạng Wi-Fi đang ở chế độ *Public*, Windows Firewall có thể chặn kết nối từ điện thoại tới cổng `8765`. Khi đó hãy cho phép cổng TCP `8765` trong Windows Defender Firewall hoặc chuyển Wi-Fi nhà sang chế độ *Private*.

## Phím tắt nhanh
| Phím tắt | Tác dụng |
| :--- | :--- |
| `Ctrl + 1` .. `Ctrl + 9` | Chuyển nhanh tới tài khoản 1..9 |
| `Ctrl + 0` | Mở nhanh bố cục lưới `4×2` |
| `Ctrl + Shift + 0` | Mở nhanh bố cục `1+N` (1 ô chính to + các ô phụ nhỏ) |
| `Ctrl + Enter` / Bấm đúp tiêu đề ô | Phóng to tạm ô lên `1×1` hoặc thu về lưới cũ |
| `Esc` | Quay lại bố cục nhiều bảng trước đó sau khi phóng to tạm |
| `Ctrl + Space` | Nhảy tới bài đã hết giờ `00:00`, tạm dừng, hoặc sắp xong nhất |
| `F11` | Bật/Tắt chế độ Toàn khung gọn |
| `Ctrl + Alt + ← / →` hoặc `Ctrl + PageUp / PageDown` | Tài khoản trước / Tài khoản sau |
| `Ctrl + Shift + ← / →` | Chuyển Bài trước / Bài tiếp đồng loạt cho tất cả TK đang mở |
| `Ctrl + Shift + C` | Mở danh sách chọn môn học EcoTek |
| `Ctrl + N` | Thêm tài khoản mới |
| `Ctrl + B` | Ẩn / Hiện thanh danh sách bên trái |
| `Ctrl + T` | Ẩn / Hiện bảng giờ bài học đếm ngược `mm:ss` bên phải |
| `Ctrl + M` | Tắt / Bật tiếng tài khoản đang chọn |
| `Ctrl + Shift + M` | Tắt tiếng tất cả tài khoản |
| `F5` | Tải lại tài khoản đang chọn |

## Nơi lưu dữ liệu
- Cấu hình danh sách tài khoản: `data/config.json`
- Phiên đăng nhập & cookie từng tài khoản: `data/webview_profiles/`
- Nhật ký hoạt động: `data/app.log`

## Chạy độc lập trên điện thoại khi tắt máy tính (Cloud Mode)
- Ứng dụng đã có sẵn phiên bản Cloud Docker (`cloud_app.py` + `cloud/`) hỗ trợ chạy trên **Hugging Face Spaces Free (16 GB RAM)**, **Render Free**, hoặc **VPS Docker**, giữ nguyên **quét ảnh CCCD hàng loạt** và **đếm giờ bài học 24/7**. Xem hướng dẫn chi tiết tại [DEPLOY_CLOUD.md](DEPLOY_CLOUD.md).

> **Lưu ý:** Ứng dụng sử dụng trình duyệt WebView2 nguyên bản — không giả lập camera, không tự động vượt kiểm tra điểm danh hay tự làm bài thi.
