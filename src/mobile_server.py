"""Embedded LAN HTTP companion server for mobile screen sharing & PWA control."""

from __future__ import annotations

import hashlib
import hmac
import http.cookies
import importlib
import io
import json
import logging
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from PIL import Image, ImageDraw
import qrcode

from src.course_links import normalize_course_url
import src.mobile_ui as mobile_ui_mod

logger = logging.getLogger(__name__)

COOKIE_NAME = "ecotek_token"
FRAME_CACHE_TTL = 0.06  # seconds (60ms)


def detect_lan_ip() -> str:
    """Best-effort detection of the primary Wi-Fi/LAN IPv4 address."""
    sock = None
    try:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        sock.settimeout(0.5)
        sock.connect(("8.8.8.8", 80))
        ip = sock.getsockname()[0]
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    finally:
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except OSError:
        pass
    return "127.0.0.1"


def generate_app_icon_png(size: int) -> bytes:
    """Generate a crisp PWA icon PNG in memory without external asset files."""
    img = Image.new("RGBA", (size, size), (15, 23, 42, 255))
    draw = ImageDraw.Draw(img)
    pad = max(4, size // 12)
    radius = max(12, size // 5)
    # Outer blue badge
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=radius,
        fill=(37, 99, 235, 255),
    )
    # Inner dark 2x2 grid tiles symbolizing multi-session learning
    inner_pad = int(size * 0.24)
    gap = max(6, size // 18)
    tile_w = (size - inner_pad * 2 - gap) // 2
    tile_r = max(4, size // 24)
    colors = [
        (248, 250, 252, 255),
        (147, 197, 253, 255),
        (147, 197, 253, 255),
        (34, 197, 94, 255),
    ]
    idx = 0
    for r in range(2):
        for c in range(2):
            x0 = inner_pad + c * (tile_w + gap)
            y0 = inner_pad + r * (tile_w + gap)
            draw.rounded_rectangle(
                [x0, y0, x0 + tile_w, y0 + tile_w],
                radius=tile_r,
                fill=colors[idx],
            )
            idx += 1
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def generate_qr_png(url: str, box_size: int = 8) -> bytes:
    """Generate a PNG QR code for the given mobile share URL."""
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=box_size,
        border=2,
    )
    qr.add_data(url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="#0F172A", back_color="#FFFFFF")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        # Ignore abrupt client disconnects common on mobile Safari/Chrome.
        pass


class MobileCompanionServer:
    """Hosts the authenticated mobile PWA and live frame proxy over Wi-Fi LAN."""

    def __init__(
        self,
        adapter,
        token: str,
        preferred_port: int = 8765,
        bind_host: str = "0.0.0.0",
    ) -> None:
        self._adapter = adapter
        self._token = str(token or "")
        self._preferred_port = 8765 if preferred_port is None else int(preferred_port)
        self._bind_host = bind_host

        self._server: Optional[_QuietThreadingHTTPServer] = None
        self._thread: Optional[threading.Thread] = None
        self._actual_port: int = self._preferred_port
        self._lan_ip: str = detect_lan_ip()

        self._frame_cache: dict[str, tuple[float, bytes]] = {}
        self._resized_cache: dict[tuple[str, int, int], tuple[float, bytes]] = {}
        self._cache_meta_lock = threading.Lock()
        self._capture_locks: dict[str, threading.Lock] = {}
        self._ui_lock = threading.Lock()
        self._ui_reload_seq: int = 0
        self._ui_base_hash: str = self._compute_ui_hash()

        self._icon_192 = generate_app_icon_png(192)
        self._icon_512 = generate_app_icon_png(512)

    def _compute_ui_hash(self) -> str:
        try:
            sample = mobile_ui_mod.render_mobile_html("__ver__", app_version="0")
            return hashlib.sha256(sample.encode("utf-8")).hexdigest()[:8]
        except Exception:
            return "00000000"

    @property
    def ui_version(self) -> str:
        if self._ui_reload_seq == 0:
            return self._ui_base_hash
        return f"{self._ui_base_hash}-{self._ui_reload_seq}"

    def reload_mobile_ui(self, force_bump: bool = False) -> tuple[str, bool]:
        with self._ui_lock:
            prev_version = self.ui_version
            try:
                importlib.invalidate_caches()
                importlib.reload(mobile_ui_mod)
            except Exception as exc:
                logger.warning("Failed reloading mobile_ui module: %s", exc)
            new_hash = self._compute_ui_hash()
            if new_hash != self._ui_base_hash:
                self._ui_base_hash = new_hash
                self._ui_reload_seq = 0
            elif force_bump:
                self._ui_reload_seq += 1
            with self._cache_meta_lock:
                self._frame_cache.clear()
                self._resized_cache.clear()
            curr_version = self.ui_version
            return (curr_version, curr_version != prev_version)

    @property
    def is_running(self) -> bool:
        return self._server is not None and self._thread is not None and self._thread.is_alive()

    @property
    def port(self) -> int:
        return self._actual_port

    @property
    def lan_ip(self) -> str:
        return self._lan_ip

    @property
    def token(self) -> str:
        return self._token

    def set_token(self, new_token: str) -> None:
        self._token = str(new_token or "")

    def get_share_url(self, localhost: bool = False) -> str:
        host = "127.0.0.1" if localhost else self._lan_ip
        q_tok = urllib.parse.quote(self._token, safe="")
        return f"http://{host}:{self._actual_port}/?token={q_tok}"

    def start(self) -> bool:
        if self.is_running:
            return True
        self._lan_ip = detect_lan_ip()
        handler_cls = self._build_handler_class()
        ports_to_try = (
            [0]
            if self._preferred_port == 0
            else list(range(self._preferred_port, min(65535, self._preferred_port + 11)))
        )
        last_err: Optional[Exception] = None
        for p in ports_to_try:
            try:
                srv = _QuietThreadingHTTPServer((self._bind_host, p), handler_cls)
                self._server = srv
                self._actual_port = int(srv.server_address[1])
                t = threading.Thread(
                    target=srv.serve_forever,
                    name="EcoTekMobileServer",
                    daemon=True,
                )
                self._thread = t
                t.start()
                logger.info(
                    "MobileCompanionServer listening on %s:%d (share=%s)",
                    self._bind_host,
                    self._actual_port,
                    self.get_share_url(),
                )
                return True
            except OSError as exc:
                last_err = exc
        logger.error("Failed starting MobileCompanionServer: %s", last_err)
        return False

    def stop(self) -> None:
        srv = self._server
        self._server = None
        if srv is not None:
            try:
                srv.shutdown()
            except Exception:
                pass
            try:
                srv.server_close()
            except Exception:
                pass
        t = self._thread
        self._thread = None
        if t is not None and t.is_alive():
            t.join(timeout=1.5)
        with self._cache_meta_lock:
            self._frame_cache.clear()
            self._resized_cache.clear()
        logger.info("MobileCompanionServer stopped.")

    def _get_capture_lock(self, acc_id: str) -> threading.Lock:
        with self._cache_meta_lock:
            lock = self._capture_locks.get(acc_id)
            if lock is None:
                lock = threading.Lock()
                self._capture_locks[acc_id] = lock
            return lock

    def _resize_jpeg(self, raw_data: bytes, max_w: int, quality: int) -> bytes:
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

    def get_frame_cached(
        self, acc_id: str, max_w: int = 0, quality: int = 75
    ) -> tuple[Optional[bytes], Optional[str]]:
        w = max(200, min(1920, int(max_w))) if max_w and int(max_w) > 0 else 0
        q = max(30, min(90, int(quality or 75)))
        want_transform = w > 0 or q != 75

        now = time.monotonic()
        with self._cache_meta_lock:
            if want_transform:
                rc = self._resized_cache.get((acc_id, w, q))
                if rc is not None and (now - rc[0]) < FRAME_CACHE_TTL:
                    return (rc[1], None)
            else:
                cached = self._frame_cache.get(acc_id)
                if cached is not None and (now - cached[0]) < FRAME_CACHE_TTL:
                    return (cached[1], None)

        lock = self._get_capture_lock(acc_id)
        with lock:
            now = time.monotonic()
            raw_data: Optional[bytes] = None
            with self._cache_meta_lock:
                if want_transform:
                    rc = self._resized_cache.get((acc_id, w, q))
                    if rc is not None and (now - rc[0]) < FRAME_CACHE_TTL:
                        return (rc[1], None)
                cached = self._frame_cache.get(acc_id)
                if cached is not None and (now - cached[0]) < FRAME_CACHE_TTL:
                    raw_data = cached[1]

            if raw_data is None:
                raw_data, err = self._adapter.capture_frame(acc_id, timeout=6.0)
                if not raw_data:
                    return (None, err or "capture_failed")
                with self._cache_meta_lock:
                    self._frame_cache[acc_id] = (time.monotonic(), raw_data)

            if not want_transform:
                return (raw_data, None)

            transformed = self._resize_jpeg(raw_data, w, q)
            with self._cache_meta_lock:
                self._resized_cache[(acc_id, w, q)] = (time.monotonic(), transformed)
            return (transformed, None)

    def _invalidate_cache(self, acc_id: str) -> None:
        with self._cache_meta_lock:
            self._frame_cache.pop(acc_id, None)
            stale_keys = [k for k in self._resized_cache if k[0] == acc_id]
            for k in stale_keys:
                self._resized_cache.pop(k, None)

    def _is_valid_token(self, candidate: str) -> bool:
        expected = self._token
        if not expected or not candidate:
            return False
        return hmac.compare_digest(str(candidate), expected)

    def _build_handler_class(self):
        parent = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def setup(self) -> None:
                super().setup()
                try:
                    self.request.settimeout(12.0)
                except OSError:
                    pass

            def log_message(self, format, *args) -> None:
                return

            def _extract_token(self, query_params: dict[str, list[str]]) -> tuple[str, bool]:
                # Returns (token_value, came_from_query).
                q_vals = query_params.get("token")
                if q_vals and q_vals[0]:
                    return (q_vals[0], True)
                hdr = self.headers.get("X-Auth-Token", "").strip()
                if hdr:
                    return (hdr, False)
                cookie_hdr = self.headers.get("Cookie", "")
                if cookie_hdr:
                    jar = http.cookies.SimpleCookie()
                    try:
                        jar.load(cookie_hdr)
                    except http.cookies.CookieError:
                        return ("", False)
                    morsel = jar.get(COOKIE_NAME)
                    if morsel is not None:
                        return (morsel.value, False)
                return ("", False)

            def _send_bytes(
                self,
                status: int,
                body: bytes,
                content_type: str,
                set_cookie_token: Optional[str] = None,
                cache_control: str = "no-store",
            ) -> None:
                self.send_response(status)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                if cache_control == "no-store":
                    self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
                    self.send_header("Pragma", "no-cache")
                else:
                    self.send_header("Cache-Control", cache_control)
                conn_hdr = (self.headers.get("Connection") or "").lower()
                keep_alive = self.request_version == "HTTP/1.1" and "close" not in conn_hdr
                if keep_alive:
                    self.send_header("Connection", "keep-alive")
                    self.send_header("Keep-Alive", "timeout=12, max=200")
                    self.close_connection = False
                else:
                    self.send_header("Connection", "close")
                    self.close_connection = True
                if set_cookie_token is not None:
                    q_tok = urllib.parse.quote(set_cookie_token, safe="")
                    self.send_header(
                        "Set-Cookie",
                        f"{COOKIE_NAME}={q_tok}; Path=/; Max-Age=31536000; HttpOnly; SameSite=Lax",
                    )
                self.end_headers()
                self.wfile.write(body)

            def _send_json(
                self,
                status: int,
                payload: dict,
                set_cookie_token: Optional[str] = None,
            ) -> None:
                data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
                self._send_bytes(
                    status,
                    data,
                    "application/json; charset=utf-8",
                    set_cookie_token=set_cookie_token,
                )

            def _read_json_body(self) -> dict:
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    return {}
                if length <= 0 or length > 65536:
                    return {}
                raw = self.rfile.read(length)
                try:
                    obj = json.loads(raw.decode("utf-8"))
                    return obj if isinstance(obj, dict) else {}
                except (UnicodeDecodeError, json.JSONDecodeError):
                    return {}

            def _check_auth(self, query_params: dict[str, list[str]]) -> tuple[bool, Optional[str]]:
                tok, from_query = self._extract_token(query_params)
                if not parent._is_valid_token(tok):
                    return (False, None)
                return (True, tok if from_query else None)

            def do_GET(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query)

                # PWA icons stay public so OS home screen fetch always works.
                if path == "/icon-192.png":
                    self._send_bytes(
                        200,
                        parent._icon_192,
                        "image/png",
                        cache_control="public, max-age=86400",
                    )
                    return
                if path == "/icon-512.png":
                    self._send_bytes(
                        200,
                        parent._icon_512,
                        "image/png",
                        cache_control="public, max-age=86400",
                    )
                    return

                ok, cookie_tok = self._check_auth(query)
                if not ok:
                    if path.startswith("/api/"):
                        self._send_json(401, {"error": "unauthorized"})
                    else:
                        msg = (
                            "<!doctype html><html lang='vi'><meta charset='utf-8'>"
                            "<meta name='viewport' content='width=device-width,initial-scale=1'>"
                            "<body style='background:#0F172A;color:#F8FAFC;font-family:sans-serif;padding:32px;text-align:center'>"
                            "<h2>Chưa có quyền truy cập</h2>"
                            "<p>Hãy quét lại mã QR hoặc mở link đầy đủ từ nút <b>📱 Điện thoại</b> trên máy tính.</p>"
                            "</body></html>"
                        ).encode("utf-8")
                        self._send_bytes(401, msg, "text/html; charset=utf-8")
                    return

                if path == "/":
                    html_bytes = mobile_ui_mod.render_mobile_html(
                        parent.token, app_version=parent.ui_version
                    ).encode("utf-8")
                    self._send_bytes(
                        200,
                        html_bytes,
                        "text/html; charset=utf-8",
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/manifest.json":
                    q_tok = urllib.parse.quote(parent.token, safe="")
                    manifest = {
                        "name": "EcoTek LTX Multi-Session",
                        "short_name": "EcoTek Multi",
                        "description": "Xem màn hình học và điều khiển nhiều tài khoản EcoTek từ điện thoại.",
                        "start_url": f"/?token={q_tok}",
                        "scope": "/",
                        "display": "standalone",
                        "background_color": "#0B1120",
                        "theme_color": "#0F172A",
                        "icons": [
                            {
                                "src": "/icon-192.png",
                                "sizes": "192x192",
                                "type": "image/png",
                                "purpose": "any maskable",
                            },
                            {
                                "src": "/icon-512.png",
                                "sizes": "512x512",
                                "type": "image/png",
                                "purpose": "any maskable",
                            },
                        ],
                    }
                    self._send_json(200, manifest, set_cookie_token=cookie_tok)
                    return

                if path == "/api/state":
                    state = dict(parent._adapter.get_state() or {})
                    state["ui_version"] = parent.ui_version
                    self._send_json(200, state, set_cookie_token=cookie_tok)
                    return

                if path == "/api/version":
                    self._send_json(
                        200,
                        {"ok": True, "ui_version": parent.ui_version},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path.startswith("/api/frame/"):
                    acc_id = urllib.parse.unquote(path[len("/api/frame/") :]).strip()
                    if not acc_id:
                        self._send_json(400, {"error": "missing_account_id"})
                        return
                    try:
                        max_w = int((query.get("w") or ["0"])[0] or 0)
                    except ValueError:
                        max_w = 0
                    try:
                        quality = int((query.get("q") or ["75"])[0] or 75)
                    except ValueError:
                        quality = 75
                    data, err = parent.get_frame_cached(acc_id, max_w=max_w, quality=quality)
                    if data is None:
                        status = 404 if err == "account_not_found" else 503
                        self._send_json(status, {"error": err or "no_frame"})
                        return
                    self._send_bytes(
                        200,
                        data,
                        "image/jpeg",
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/update_app":
                    ver, changed = parent.reload_mobile_ui(force_bump=False)
                    self._send_json(
                        200,
                        {"ok": True, "ui_version": ver, "updated": changed},
                        set_cookie_token=cookie_tok,
                    )
                    return

                self._send_json(404, {"error": "not_found"})

            def do_POST(self) -> None:
                parsed = urllib.parse.urlparse(self.path)
                path = parsed.path
                query = urllib.parse.parse_qs(parsed.query)

                ok, cookie_tok = self._check_auth(query)
                if not ok:
                    self._send_json(401, {"error": "unauthorized"})
                    return

                body = self._read_json_body()
                acc_id = str(body.get("account_id") or "")

                if path == "/api/activate":
                    success = bool(parent._adapter.activate_account(acc_id))
                    self._send_json(
                        200 if success else 404,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/navigate":
                    action = str(body.get("action") or "")
                    url = str(body.get("url") or "")
                    success = bool(parent._adapter.navigate_account(acc_id, action, url))
                    parent._invalidate_cache(acc_id)
                    self._send_json(
                        200 if success else 400,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/mute":
                    mode = str(body.get("mode") or "toggle")
                    success = bool(parent._adapter.mute_account(acc_id, mode))
                    self._send_json(
                        200 if success else 400,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/layout":
                    mode = str(body.get("mode") or "")
                    success = bool(parent._adapter.set_layout(mode))
                    self._send_json(
                        200 if success else 400,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/tap":
                    try:
                        nx = float(body.get("nx"))
                        ny = float(body.get("ny"))
                    except (TypeError, ValueError):
                        self._send_json(400, {"error": "invalid_coords"})
                        return
                    success = bool(parent._adapter.dispatch_tap(acc_id, nx, ny))
                    parent._invalidate_cache(acc_id)
                    self._send_json(
                        200 if success else 404,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/scroll":
                    try:
                        nx = float(body.get("nx", 0.5))
                        ny = float(body.get("ny", 0.5))
                        delta_y = float(body.get("delta_y", 300.0))
                    except (TypeError, ValueError):
                        self._send_json(400, {"error": "invalid_scroll"})
                        return
                    success = bool(parent._adapter.dispatch_scroll(acc_id, nx, ny, delta_y))
                    parent._invalidate_cache(acc_id)
                    self._send_json(
                        200 if success else 404,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/text":
                    text = str(body.get("text") or "")
                    if not text:
                        self._send_json(400, {"error": "empty_text"})
                        return
                    success = bool(parent._adapter.dispatch_text(acc_id, text))
                    parent._invalidate_cache(acc_id)
                    self._send_json(
                        200 if success else 404,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/key":
                    key_name = str(body.get("key") or "")
                    success = bool(parent._adapter.dispatch_key(acc_id, key_name))
                    parent._invalidate_cache(acc_id)
                    self._send_json(
                        200 if success else 400,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/preload_all":
                    success = bool(parent._adapter.preload_all())
                    self._send_json(
                        200 if success else 500,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/zoom":
                    try:
                        delta = max(-0.5, min(0.5, float(body.get("delta", 0.0))))
                    except (TypeError, ValueError):
                        self._send_json(400, {"error": "invalid_zoom"})
                        return
                    success = bool(parent._adapter.zoom_account(acc_id, delta))
                    parent._invalidate_cache(acc_id)
                    self._send_json(
                        200 if success else 404,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/reset_timer":
                    success = bool(parent._adapter.reset_timer(acc_id))
                    self._send_json(
                        200 if success else 404,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/reset_all_timers":
                    success = bool(parent._adapter.reset_all_timers())
                    self._send_json(
                        200 if success else 500,
                        {"ok": success},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/reminder":
                    try:
                        minutes = int(body.get("minutes"))
                    except (TypeError, ValueError):
                        self._send_json(400, {"error": "invalid_minutes"})
                        return
                    success = bool(parent._adapter.set_reminder_minutes(minutes))
                    self._send_json(
                        200 if success else 400,
                        {"ok": success, "reminder_minutes": minutes} if success else {"error": "invalid_minutes"},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/auto_sort":
                    enabled = bool(body.get("enabled", True))
                    success = bool(parent._adapter.set_auto_sort(enabled))
                    self._send_json(
                        200 if success else 400,
                        {"ok": success, "auto_sort_by_timer": enabled} if success else {"error": "failed"},
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/lesson_switch":
                    direction = str(body.get("direction") or "").strip().lower()
                    if direction not in ("next", "prev"):
                        self._send_json(400, {"ok": False, "error": "invalid_direction"})
                        return
                    target_id = acc_id.strip()
                    apply_all = bool(body.get("apply_all", False)) or (
                        not target_id or target_id.lower() == "all"
                    )
                    try:
                        raw_res = parent._adapter.switch_lesson(
                            target_id, direction, apply_all=apply_all
                        )
                    except TypeError:
                        raw_res = parent._adapter.switch_lesson(target_id, direction)
                    if isinstance(raw_res, dict):
                        clicked = bool(raw_res.get("clicked", raw_res.get("ok", False)))
                        reason = str(raw_res.get("reason") or ("ok" if clicked else "unknown"))
                        label = str(raw_res.get("label") or "")
                        out_dir = str(raw_res.get("direction") or direction)
                        out_apply_all = bool(raw_res.get("apply_all", apply_all))
                        default_open = 0 if reason in ("no_open_accounts", "account_not_found") else 1
                        open_count = int(raw_res.get("open_count", default_open))
                        switched_count = int(raw_res.get("switched_count", 1 if clicked else 0))
                        skipped_count = int(
                            raw_res.get("skipped_count", max(0, open_count - switched_count))
                        )
                    else:
                        clicked = bool(raw_res)
                        reason = "ok" if clicked else "failed"
                        label = ""
                        out_dir = direction
                        out_apply_all = bool(apply_all)
                        open_count = 1
                        switched_count = 1 if clicked else 0
                        skipped_count = 0 if clicked else 1
                    if out_apply_all:
                        with parent._cache_meta_lock:
                            parent._frame_cache.clear()
                            parent._resized_cache.clear()
                    else:
                        parent._invalidate_cache(target_id)
                    status_code = 404 if reason == "account_not_found" else 200
                    self._send_json(
                        status_code,
                        {
                            "ok": clicked,
                            "clicked": clicked,
                            "reason": reason,
                            "label": label,
                            "direction": out_dir,
                            "apply_all": out_apply_all,
                            "switched_count": switched_count,
                            "open_count": open_count,
                            "skipped_count": skipped_count,
                        },
                        set_cookie_token=cookie_tok,
                    )
                    return

                if path == "/api/courses/refresh":
                    target_id = acc_id or "all"
                    res = parent._adapter.refresh_courses(target_id)
                    if isinstance(res, dict):
                        ok_flag = bool(res.get("ok", True))
                        err_code = str(res.get("error") or "")
                        status_code = (
                            404
                            if err_code == "account_not_found"
                            else (200 if ok_flag else 400)
                        )
                        self._send_json(status_code, res, set_cookie_token=cookie_tok)
                    else:
                        self._send_json(
                            200, {"ok": bool(res)}, set_cookie_token=cookie_tok
                        )
                    return

                if path == "/api/courses/select":
                    raw_url = str(body.get("url") or "")
                    clean_url = normalize_course_url(raw_url)
                    if not clean_url:
                        self._send_json(
                            400, {"ok": False, "error": "invalid_course_url"}
                        )
                        return
                    title = str(body.get("title") or "")
                    apply_all = bool(body.get("apply_all", False)) or (
                        acc_id.strip().lower() == "all"
                    )
                    raw_enter_first = body.get("enter_first_lesson", True)
                    enter_first = True if raw_enter_first is None else bool(raw_enter_first)
                    if not enter_first:
                        res = parent._adapter.select_course(
                            acc_id,
                            clean_url,
                            title,
                            apply_all,
                            enter_first_lesson=False,
                        )
                    else:
                        res = parent._adapter.select_course(
                            acc_id, clean_url, title, apply_all
                        )
                    if apply_all:
                        with parent._cache_meta_lock:
                            parent._frame_cache.clear()
                            parent._resized_cache.clear()
                    else:
                        parent._invalidate_cache(acc_id)
                    if isinstance(res, dict):
                        ok_flag = bool(res.get("ok", False))
                        err_code = str(res.get("error") or "")
                        status_code = (
                            404
                            if err_code == "account_not_found"
                            else (200 if ok_flag else 400)
                        )
                        self._send_json(status_code, res, set_cookie_token=cookie_tok)
                    else:
                        self._send_json(
                            200 if res else 400,
                            {"ok": bool(res), "url": clean_url},
                            set_cookie_token=cookie_tok,
                        )
                    return

                if path == "/api/courses/lessons":
                    raw_url = str(body.get("course_url") or body.get("url") or "")
                    clean_url = normalize_course_url(raw_url)
                    if not clean_url:
                        self._send_json(
                            400,
                            {"ok": False, "error": "invalid_course_url", "lessons": []},
                        )
                        return
                    target_id = acc_id or "all"
                    if hasattr(parent._adapter, "fetch_course_lessons"):
                        res = parent._adapter.fetch_course_lessons(target_id, clean_url)
                    else:
                        res = parent._adapter.refresh_courses(target_id)
                    if isinstance(res, dict):
                        ok_flag = bool(res.get("ok", True))
                        err_code = str(res.get("error") or "")
                        status_code = (
                            404
                            if err_code == "account_not_found"
                            else (200 if ok_flag else 400)
                        )
                        self._send_json(status_code, res, set_cookie_token=cookie_tok)
                    else:
                        self._send_json(
                            200,
                            {"ok": bool(res), "lessons": []},
                            set_cookie_token=cookie_tok,
                        )
                    return

                if path == "/api/update_app":
                    ver, changed = parent.reload_mobile_ui(force_bump=False)
                    self._send_json(
                        200,
                        {"ok": True, "ui_version": ver, "updated": changed},
                        set_cookie_token=cookie_tok,
                    )
                    return

                self._send_json(404, {"error": "not_found"})

        return Handler
