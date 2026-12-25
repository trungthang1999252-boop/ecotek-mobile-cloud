"""CLI & Uvicorn entrypoint for standalone EcoTek Cloud Mobile Studio."""

from __future__ import annotations

import argparse
import base64
import http.cookiejar
import json
import logging
from logging.handlers import RotatingFileHandler
import os
import shutil
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
import uvicorn

from cloud.server import create_app
from cloud.session_manager import CloudSessionManager

logger = logging.getLogger("cloud_app")


def _configure_logging(data_dir: Path) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    log_path = data_dir / "cloud.log"
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(
                log_path,
                maxBytes=4 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            ),
        ],
        force=True,
    )


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _make_synthetic_cccd_png(name: str, cccd: str) -> bytes:
    """Create a clear synthetic roster image containing a Vietnamese CCCD for OCR smoke testing."""
    import io

    img = Image.new("RGB", (900, 180), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font = None
    for cand in (
        "C:/Windows/Fonts/arial.ttf",
        "C:/Windows/Fonts/segoeui.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ):
        if Path(cand).exists():
            try:
                font = ImageFont.truetype(cand, 34)
                break
            except Exception:
                pass
    if font is None:
        font = ImageFont.load_default()
    draw.text((30, 65), f"1. {name}    {cccd}", fill=(10, 10, 10), font=font)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def _run_smoke_test() -> int:
    """End-to-end Playwright + FastAPI + OCR subprocess smoke test against a local test HTTP site."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_cloud_smoke_"))
    _configure_logging(tmp_dir)

    result = {
        "ok": False,
        "healthz_ok": False,
        "auth_401_ok": False,
        "login_cookie_ok": False,
        "state_ok": False,
        "cookie_isolation_ok": False,
        "storage_state_persisted_ok": False,
        "frame_jpeg_ok": False,
        "frame_bytes": 0,
        "tap_ok": False,
        "scroll_ok": False,
        "text_key_ok": False,
        "crud_ok": False,
        "sleep_ok": False,
        "ocr_scan_ok": False,
        "apply_login_ok": False,
        "errors": [],
    }

    # Local dummy EcoTek-like HTTP server so smoke test requires zero external internet.
    class _DummyEcoTekHandler(BaseHTTPRequestHandler):
        def log_message(self, format, *args) -> None:
            return

        def do_GET(self) -> None:
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/web/login":
                body = (
                    "<!doctype html><html><head><title>Login | EcoTek</title></head><body>"
                    "<form class='oe_login_form' method='post' action='/web/login'>"
                    "<input id='login' name='login' type='text' />"
                    "<input id='password' name='password' type='password' />"
                    "<button type='submit'>Dang nhap</button>"
                    "</form></body></html>"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return

            tag = (qs.get("set_tag") or [""])[0]
            cookie_hdr = self.headers.get("Cookie", "")
            body = (
                f"<!doctype html><html><head><title>Home | EcoTek</title></head>"
                f"<body style='height:2000px;background:#0F172A;color:#F8FAFC;font-family:sans-serif;padding:24px'>"
                f"<h1 id='tag'>Cookie:{cookie_hdr}</h1>"
                f"<input id='box' type='text' />"
                f"<button id='btn' onclick=\"this.textContent='Clicked'\">Click Me</button>"
                f"</body></html>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            if tag:
                self.send_header("Set-Cookie", f"ecotek_test={tag}; Path=/")
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(length).decode("utf-8", errors="ignore")
            qs = urllib.parse.parse_qs(raw)
            login_val = (qs.get("login") or ["guest"])[0]
            self.send_response(303)
            self.send_header("Location", "/")
            self.send_header("Set-Cookie", f"session_id=ok_{login_val}; Path=/")
            self.end_headers()

    dummy_srv = ThreadingHTTPServer(("127.0.0.1", 0), _DummyEcoTekHandler)
    dummy_port = int(dummy_srv.server_address[1])
    dummy_thread = threading.Thread(target=dummy_srv.serve_forever, daemon=True)
    dummy_thread.start()

    target_base = f"http://127.0.0.1:{dummy_port}"
    token = "smoke_secret_token"
    mgr = CloudSessionManager(
        data_dir=tmp_dir,
        default_url=f"{target_base}/",
        login_url=f"{target_base}/web/login",
    )
    app = create_app(data_dir=tmp_dir, access_token=token, manager=mgr)
    cloud_port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=cloud_port, log_level="warning")
    server = uvicorn.Server(config)
    srv_thread = threading.Thread(target=server.run, daemon=True)
    srv_thread.start()

    base = f"http://127.0.0.1:{cloud_port}"
    try:
        # Wait until /healthz responds 200
        for _ in range(40):
            try:
                with urllib.request.urlopen(f"{base}/healthz", timeout=2) as r:
                    if r.status == 200:
                        result["healthz_ok"] = True
                        break
            except Exception:
                time.sleep(0.25)

        if not result["healthz_ok"]:
            result["errors"].append("Cloud server did not become healthy in time.")
            return 1

        # 1. Unauthenticated /api/state -> 401
        try:
            urllib.request.urlopen(f"{base}/api/state", timeout=3)
            result["errors"].append("Expected 401 without token")
        except urllib.error.HTTPError as exc:
            result["auth_401_ok"] = exc.code == 401
            exc.close()

        # 2. Login via POST /api/auth/login -> cookie works
        jar = http.cookiejar.CookieJar()
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
        login_req = urllib.request.Request(
            f"{base}/api/auth/login",
            data=json.dumps({"token": token}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(login_req, timeout=5) as r:
            result["login_cookie_ok"] = r.status == 200 and bool(
                json.loads(r.read().decode("utf-8")).get("ok")
            )

        def _req(method: str, path: str, body: dict | None = None, timeout: int = 30) -> dict:
            data = json.dumps(body).encode("utf-8") if body is not None else None
            hdrs = {"Content-Type": "application/json"} if body is not None else {}
            r = urllib.request.Request(f"{base}{path}", data=data, headers=hdrs, method=method)
            with opener.open(r, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))

        # 3. Get initial state -> 4 default accounts
        st = _req("GET", "/api/state")
        accs = st.get("accounts") or []
        result["state_ok"] = len(accs) >= 2 and "server_info" in st
        acc1, acc2 = accs[0]["id"], accs[1]["id"]

        # 4. Activate and navigate acc1 and acc2 with distinct cookies to prove isolation
        _req("POST", "/api/activate", {"account_id": acc1})
        _req("POST", "/api/navigate", {"account_id": acc1, "action": "goto", "url": f"{target_base}/?set_tag=ONE"})
        _req("POST", "/api/activate", {"account_id": acc2})
        _req("POST", "/api/navigate", {"account_id": acc2, "action": "goto", "url": f"{target_base}/?set_tag=TWO"})

        # Save storage state by sleeping acc2 and re-reading files + reloading acc1
        p1_cookies = asyncio_val = None
        _req("POST", f"/api/accounts/{acc2}/sleep", {})
        sf2 = tmp_dir / "sessions" / f"acc_{acc2}.json"
        if sf2.exists():
            txt2 = sf2.read_text(encoding="utf-8")
            result["storage_state_persisted_ok"] = "TWO" in txt2
        _req("POST", f"/api/accounts/{acc1}/sleep", {})
        sf1 = tmp_dir / "sessions" / f"acc_{acc1}.json"
        if sf1.exists() and sf2.exists():
            txt1 = sf1.read_text(encoding="utf-8")
            txt2 = sf2.read_text(encoding="utf-8")
            result["cookie_isolation_ok"] = ("ONE" in txt1 and "TWO" not in txt1 and "TWO" in txt2 and "ONE" not in txt2)

        # 5. Re-activate acc1 and capture resized JPEG frame
        _req("POST", "/api/activate", {"account_id": acc1})
        with opener.open(f"{base}/api/frame/{acc1}?w=480&q=60", timeout=10) as r:
            jpg = r.read()
            result["frame_bytes"] = len(jpg)
            result["frame_jpeg_ok"] = r.status == 200 and jpg[:3] == b"\xff\xd8\xff" and len(jpg) > 500

        # 6. Tap, scroll, text, key
        t_res = _req("POST", "/api/tap", {"account_id": acc1, "nx": 0.2, "ny": 0.2})
        s_res = _req("POST", "/api/scroll", {"account_id": acc1, "nx": 0.5, "ny": 0.5, "delta_y": 240})
        x_res = _req("POST", "/api/text", {"account_id": acc1, "text": "038095001234"})
        k_res = _req("POST", "/api/key", {"account_id": acc1, "key": "Enter"})
        result["tap_ok"] = bool(t_res.get("ok"))
        result["scroll_ok"] = bool(s_res.get("ok"))
        result["text_key_ok"] = bool(x_res.get("ok") and k_res.get("ok"))

        # 7. CRUD add / edit / delete + sleep_ok
        add_r = _req("POST", "/api/accounts", {"name": "Smoke Hoc Vien", "note": "038095001234"})
        new_id = (add_r.get("account") or {}).get("id", "")
        upd_r = _req("PUT", f"/api/accounts/{new_id}", {"name": "Smoke Edited", "note": "038095001234"})
        del_r = _req("DELETE", f"/api/accounts/{new_id}")
        result["crud_ok"] = bool(add_r.get("ok") and upd_r.get("ok") and del_r.get("ok"))
        result["sleep_ok"] = sf2.exists()

        # 8. OCR subprocess scan
        png_bytes = _make_synthetic_cccd_png("Nguyen Van Test", "038095001234")
        scan_r = _req(
            "POST",
            "/api/cccd/scan",
            {"images": [{"name": "test_cccd.png", "data_b64": base64.b64encode(png_bytes).decode("ascii")}]},
            timeout=90,
        )
        codes = [e.get("cccd") for e in (scan_r.get("entries") or [])]
        result["ocr_scan_ok"] = bool(scan_r.get("ok") and "038095001234" in codes)

        # 9. Apply CCCD batch + auto-login against local dummy /web/login
        apply_r = _req(
            "POST",
            "/api/cccd/apply_login",
            {
                "entries": [{"name": "Nguyen Van Test", "cccd": "038095001234"}],
                "remove_empty_placeholders": False,
                "move_to_front": True,
                "auto_login": True,
            },
        )
        logged_in = False
        for _ in range(25):
            time.sleep(0.4)
            st2 = _req("GET", "/api/state")
            if any(
                a.get("cccd") == "038095001234" and a.get("login_status") == "logged_in"
                for a in (st2.get("accounts") or [])
            ):
                logged_in = True
                break
        result["apply_login_ok"] = bool(apply_r.get("ok") and logged_in)

        result["ok"] = all(
            [
                result["healthz_ok"],
                result["auth_401_ok"],
                result["login_cookie_ok"],
                result["state_ok"],
                result["cookie_isolation_ok"],
                result["storage_state_persisted_ok"],
                result["frame_jpeg_ok"],
                result["tap_ok"],
                result["scroll_ok"],
                result["text_key_ok"],
                result["crud_ok"],
                result["sleep_ok"],
                result["ocr_scan_ok"],
                result["apply_login_ok"],
                not result["errors"],
            ]
        )
        return 0 if result["ok"] else 1
    except Exception as exc:
        result["errors"].append(str(exc))
        return 1
    finally:
        server.should_exit = True
        srv_thread.join(timeout=6.0)
        dummy_srv.shutdown()
        dummy_srv.server_close()
        root_logger = logging.getLogger()
        for h in list(root_logger.handlers):
            if isinstance(h, logging.FileHandler):
                root_logger.removeHandler(h)
                try:
                    h.close()
                except Exception:
                    pass
        shutil.rmtree(tmp_dir, ignore_errors=True)
        print(json.dumps(result, ensure_ascii=False, indent=2))


def main() -> int:
    parser = argparse.ArgumentParser(description="EcoTek Cloud Mobile Studio")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "7860")))
    parser.add_argument(
        "--data-dir",
        default=os.environ.get("ECOTEK_DATA_DIR", "cloud_data"),
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run end-to-end Playwright + FastAPI + OCR subprocess smoke test.",
    )
    args = parser.parse_args()

    if args.smoke_test:
        return _run_smoke_test()

    data_dir = Path(args.data_dir).resolve()
    _configure_logging(data_dir)
    app = create_app(data_dir=data_dir)
    token = app.state.access_token
    token_src = (
        "ECOTEK_ACCESS_TOKEN env"
        if os.environ.get("ECOTEK_ACCESS_TOKEN", "").strip()
        else f"{data_dir / 'config.json'}"
    )
    q_tok = urllib.parse.quote(token, safe="")
    logger.info("=" * 60)
    logger.info("EcoTek Cloud Mobile Studio starting on http://%s:%d", args.host, args.port)
    logger.info("Access token loaded from %s", token_src)
    logger.info("Mobile share path: /?token=%s", q_tok)
    logger.info("=" * 60)

    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
