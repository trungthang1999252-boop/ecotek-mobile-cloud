# Hướng dẫn triển khai App Điện Thoại Độc Lập (Không Cần Bật Máy Tính)

App Cloud chạy **Chromium đa phiên tách biệt** trực tiếp trên máy chủ đám mây, cho phép iPhone/Android mở bằng Safari/Chrome qua mạng 4G/5G hoặc Wi-Fi **khi máy tính đã tắt hoàn toàn**.

Bạn có đủ **quét ảnh CCCD đăng nhập hàng loạt**, **đếm giờ bài học `mm:ss`**, **xem từng ô / lưới**, và **ngủ tab giữ cookie**.

---

## Cách 1: Hugging Face Spaces Free (0đ — KHUYÊN DÙNG cho 4–8+ tài khoản song song)
- **Tài nguyên miễn phí:** **16 GB RAM + 2 vCPU** (chạy mượt 8–10 tài khoản cùng lúc, không lo tràn RAM).
- **Các bước tạo:**
  1. Đăng nhập [huggingface.co](https://huggingface.co/) → bấm **+ New Space**.
  2. Đặt tên (ví dụ `ecotek-mobile-cloud`), chọn **Space SDK = Docker** (Template: *Blank*), để chế độ **Private**.
  3. Tại mục **Settings → Variables and secrets**:
     - Thêm **Secret** tên `ECOTEK_ACCESS_TOKEN` = mã mật khẩu tự đặt của bạn (ví dụ `Thang@2026_Secret`).
     - Thêm **Variable** `ECOTEK_MAX_OPEN_TABS` = `10` và `ECOTEK_LOW_MEM` = `0`.
  4. Đẩy mã nguồn lên Space (hoặc kết nối GitHub repo `trungthang1999252-boop/ecotek-mobile-cloud`).
  5. Khi Space báo **Running**, bấm **⋯ → Embed this Space → Direct URL** (dạng `https://...-ecotek-mobile-cloud.hf.space`), mở kèm `/?token=<mã_của_bạn>` trên **Safari iPhone** → bấm **Chia sẻ → Thêm vào Màn hình chính**.

---

## Cách 2: Render Free (0đ — Triển khai 1 chạm từ GitHub Blueprint)
> **Lưu ý thực tế với Render Free:** Gói miễn phí của Render giới hạn **512 MB RAM** và tự ngủ sau **15 phút không truy cập**. App đã mặc định `ECOTEK_MAX_OPEN_TABS=2` + cơ chế tự ngủ tab nhàn rỗi khi RAM chạm ngưỡng để chống sập OOM; đồng thời **tự động sao lưu danh sách học viên + CCCD trên trình duyệt điện thoại** (`localStorage`) để khi Render khởi động lại chỉ cần bấm **🚀 Khôi phục & Tự ĐN** (1 chạm, không cần quét lại ảnh CCCD).

1. Đăng nhập [dashboard.render.com](https://dashboard.render.com/) bằng tài khoản GitHub.
2. Chọn **New + → Blueprint** → chọn repo private **`ecotek-mobile-cloud`**.
3. Render tự đọc tệp `render.yaml` (đã bật sẵn `ECOTEK_LOW_MEM=1` và `ECOTEK_MAX_OPEN_TABS=2`). Bấm **Apply**.
4. Chờ 3–5 phút build Docker xong. Vào **Environment** của service `ecotek-mobile-cloud` để xem giá trị `ECOTEK_ACCESS_TOKEN` Render vừa tạo.
5. Mở link `https://<ten-service>.onrender.com/?token=<ECOTEK_ACCESS_TOKEN>` bằng Safari trên iPhone → **Chia sẻ → Thêm vào Màn hình chính**.

### Giữ nguyên cả cookie đăng nhập qua mỗi lần Render Free restart (tùy chọn)
Nếu muốn Render tự khôi phục **cả danh sách tài khoản lẫn cookie đã đăng nhập** sau khi ngủ/restart:
1. Tạo 1 **GitHub Private Gist** trống tại [gist.github.com](https://gist.github.com/) (lấy `Gist ID` trên URL) và 1 **GitHub Fine-grained Personal Access Token** có quyền `Gists: Read and write`.
2. Vào **Render → Environment** thêm 2 biến:
   - `ECOTEK_SYNC_GITHUB_TOKEN` = token GitHub vừa tạo
   - `ECOTEK_SYNC_GIST_ID` = ID của Private Gist
   *(Tùy chọn: `ECOTEK_SYNC_SECRET` nếu muốn đặt mật khẩu mã hóa riêng; mặc định dùng luôn `ECOTEK_ACCESS_TOKEN` để mã hóa đầu-cuối trước khi đẩy lên Gist).*

---

## Cách 3: Tự chạy trên VPS Linux (Docker Compose — Ổ cứng lưu phiên vĩnh viễn)
Nếu bạn có VPS Ubuntu/Debian (2–4 GB RAM):

```bash
git clone <url-repo-cua-ban> ecotek-cloud && cd ecotek-cloud
export ECOTEK_ACCESS_TOKEN="mat_khau_cua_ban"
docker compose up -d --build
```
Mở `http://<IP-VPS>:7860/?token=mat_khau_cua_ban` (nên gắn thêm Nginx/Cloudflare SSL để có HTTPS cho iPhone PWA).
