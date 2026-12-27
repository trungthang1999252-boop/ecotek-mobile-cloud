"""Windows PC server runner for EcoTek Cloud Mobile Studio + Cloudflare Quick Tunnel.

Runs local ``cloud_app.py`` on 127.0.0.1, exposes it via ``cloudflared`` Quick Tunnel,
optionally registers the active tunnel URL with the Cloudflare Worker router,
monitors both processes, and flushes remote state sync on graceful shutdown.
"""

from __future__ import annotations

import argparse
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
from typing import Mapping, Optional
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env.pc"
DEFAULT_DATA_DIR = REPO_ROOT / "cloud_data"
DEFAULT_PORT = 7860
DEFAULT_RENDER_URL = "https://ecotek-cloud-phone.onrender.com"
HEALTHZ_TIMEOUT_SEC = 45.0
TUNNEL_READY_TIMEOUT_SEC = 45.0
MONITOR_INTERVAL_SEC = 120.0
HEALTHZ_WATCHDOG_INTERVAL_SEC = 20.0
HEALTHZ_FREEZE_HEARTBEAT_AGE_SEC = 90.0
HEALTHZ_MAX_CONSECUTIVE_FAILS = 3
CLOUDFLARED_RESTART_DELAY_SEC = 3.0
CLOUD_APP_RESTART_DELAY_SEC = 5.0
PLACEHOLDER_TOKEN = "CHANGE_ME_FROM_RENDER"

_TRYCLOUDFLARE_RE = re.compile(r"https://[a-z0-9-]+\.trycloudflare\.com", re.IGNORECASE)

_COMMON_CLOUDFLARED_PATHS = (
    r"C:\Program Files (x86)\cloudflared\cloudflared.exe",
    r"C:\Program Files\cloudflared\cloudflared.exe",
)

logger = logging.getLogger("pc_server")


def _configure_logging(log_file: Optional[Path]) -> None:
    handlers: list[logging.Handler] = []
    if sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    if log_file is not None:
        log_file.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(
            RotatingFileHandler(
                log_file,
                maxBytes=4 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
        )
    if not handlers:
        handlers.append(logging.NullHandler())

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _strip_unquoted_inline_comment(raw: str) -> str:
    """Remove trailing `# comment` outside quotes when preceded by whitespace."""
    for idx, ch in enumerate(raw):
        if ch == "#" and (idx == 0 or raw[idx - 1].isspace()):
            return raw[:idx].rstrip()
    return raw.rstrip()


def _parse_env_value(raw_val: str) -> str:
    val = raw_val.strip()
    if not val:
        return ""

    quote = val[0]
    if quote in ('"', "'") and len(val) >= 2:
        escaped = False
        end_idx = -1
        for i in range(1, len(val)):
            ch = val[i]
            if quote == '"' and ch == "\\" and not escaped:
                escaped = True
                continue
            if ch == quote and not escaped:
                end_idx = i
                break
            escaped = False
        if end_idx != -1:
            inner = val[1:end_idx]
            if quote == '"':
                inner = (
                    inner.replace(r"\\", "\x00")
                    .replace(r"\"", '"')
                    .replace(r"\n", "\n")
                    .replace(r"\r", "\r")
                    .replace(r"\t", "\t")
                    .replace("\x00", "\\")
                )
            return inner

    return _strip_unquoted_inline_comment(val)


def parse_env_file(path: Path | str) -> dict[str, str]:
    """Parse KEY=VALUE lines from an env file, ignoring comments and blank lines."""
    env_path = Path(path)
    if not env_path.is_file():
        return {}

    parsed: dict[str, str] = {}
    text = env_path.read_text(encoding="utf-8-sig")
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("export "):
            stripped = stripped[7:].lstrip()
        if "=" not in stripped:
            continue
        key_raw, val_raw = stripped.split("=", 1)
        key = key_raw.strip()
        if not key:
            continue
        parsed[key] = _parse_env_value(val_raw)
    return parsed


def build_subprocess_env(
    env_file_vars: Mapping[str, str],
    base_env: Optional[Mapping[str, str]] = None,
    *,
    override: bool = False,
) -> dict[str, str]:
    """Merge `.env.pc` variables into subprocess env without clobbering OS env by default."""
    merged = dict(os.environ if base_env is None else base_env)
    for key, value in env_file_vars.items():
        if override or key not in merged:
            merged[key] = value
    merged.setdefault("ECOTEK_LOW_MEM", "0")
    merged.setdefault("ECOTEK_MAX_OPEN_TABS", "10")
    merged.setdefault("PYTHONUTF8", "1")
    merged.setdefault("PYTHONIOENCODING", "utf-8")
    return merged


def extract_trycloudflare_url(text: str) -> Optional[str]:
    """Extract a `https://<id>.trycloudflare.com` URL from a cloudflared output line."""
    if not text:
        return None
    match = _TRYCLOUDFLARE_RE.search(text)
    if not match:
        return None
    return match.group(0).lower()


def find_cloudflared_binary() -> Optional[str]:
    """Locate `cloudflared` on PATH or standard Windows install paths."""
    found = shutil.which("cloudflared")
    if found:
        return found

    local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
    candidates = list(_COMMON_CLOUDFLARED_PATHS)
    if local_app_data:
        candidates.append(str(Path(local_app_data) / "cloudflared" / "cloudflared.exe"))
    user_profile = os.environ.get("USERPROFILE", "").strip()
    if user_profile:
        candidates.append(str(Path(user_profile) / "cloudflared" / "cloudflared.exe"))

    for cand in candidates:
        if Path(cand).is_file():
            return cand
    return None


def _post_json(
    url: str,
    payload: Optional[dict[str, object]],
    headers: Mapping[str, str],
    *,
    timeout: float = 10.0,
) -> tuple[int, str]:
    data = json.dumps(payload if payload is not None else {}).encode("utf-8")
    req_headers = {
        "Content-Type": "application/json",
        "User-Agent": "EcoTek-PC-Router/1.0",
        **dict(headers),
    }
    req = urllib.request.Request(url, data=data, headers=req_headers, method="POST")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read().decode("utf-8", errors="replace")
        return int(resp.status), body


def register_router_url(
    router_url: str,
    router_secret: str,
    pc_url: str,
    *,
    retries: int = 3,
    timeout: float = 10.0,
    retry_delay: float = 1.5,
) -> bool:
    """POST `{pc_url}` to `{router_url}/_router/register`, retrying transient errors."""
    base = router_url.strip().rstrip("/")
    secret = router_secret.strip()
    target_pc = pc_url.strip()
    if not base or not secret or not target_pc:
        return False

    endpoint = f"{base}/_router/register"
    max_attempts = 1 + max(0, int(retries))
    for attempt in range(1, max_attempts + 1):
        try:
            status, _ = _post_json(
                endpoint,
                {"pc_url": target_pc},
                {"X-Router-Secret": secret},
                timeout=timeout,
            )
            if 200 <= status < 300:
                return True
            logger.warning("Router register HTTP %s (attempt %d/%d)", status, attempt, max_attempts)
        except urllib.error.HTTPError as exc:
            if 400 <= exc.code < 500 and exc.code != 429:
                logger.error("Router register rejected with HTTP %d", exc.code)
                return False
            logger.warning(
                "Router register transient HTTP %d (attempt %d/%d)",
                exc.code,
                attempt,
                max_attempts,
            )
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            logger.warning(
                "Router register network error (attempt %d/%d): %s",
                attempt,
                max_attempts,
                exc,
            )

        if attempt < max_attempts and retry_delay > 0:
            time.sleep(retry_delay)

    return False


def unregister_router_url(
    router_url: str,
    router_secret: str,
    *,
    timeout: float = 8.0,
) -> bool:
    """POST `{router_url}/_router/unregister` with `X-Router-Secret`."""
    base = router_url.strip().rstrip("/")
    secret = router_secret.strip()
    if not base or not secret:
        return False

    endpoint = f"{base}/_router/unregister"
    try:
        status, _ = _post_json(endpoint, {}, {"X-Router-Secret": secret}, timeout=timeout)
        return 200 <= status < 300
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Router unregister error: %s", exc)
        return False


def request_remote_handoff_standby(
    render_url: str,
    access_token: str,
    *,
    timeout: float = 25.0,
) -> bool:
    """Ask Render to flush its latest state to remote sync and enter standby before PC starts."""
    base = render_url.strip().rstrip("/")
    token = access_token.strip()
    if not base or not token:
        return False
    endpoint = f"{base}/api/sync/handoff_standby"
    try:
        status, _ = _post_json(
            endpoint,
            {},
            {"X-Auth-Token": token},
            timeout=timeout,
        )
        if 200 <= status < 300:
            logger.info("Da yeu cau Render chuyen sang Standby va dong bo len GitLab (%s).", base)
            return True
        logger.warning("Render handoff_standby tra ve HTTP %d.", status)
        return False
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.info("Bo qua handoff_standby tren Render (co the Render dang ngu/khong phan hoi): %s", exc)
        return False


def request_remote_takeover(
    render_url: str,
    access_token: str,
    *,
    timeout: float = 25.0,
) -> bool:
    """Wake Render and trigger remote takeover so it pulls PC's latest state and resumes work."""
    base = render_url.strip().rstrip("/")
    token = access_token.strip()
    if not base or not token:
        return False
    endpoint = f"{base}/api/sync/takeover"
    try:
        status, _ = _post_json(
            endpoint,
            {},
            {"X-Auth-Token": token},
            timeout=timeout,
        )
        if 200 <= status < 300:
            logger.info("Da ban giao quyen chay tiep sang Render (%s).", base)
            return True
        logger.warning("Render takeover tra ve HTTP %d.", status)
        return False
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Khong the goi takeover tren Render: %s", exc)
        return False


def request_local_handoff_standby(
    port: int,
    access_token: str,
    *,
    timeout: float = 25.0,
) -> bool:
    """Ask local PC cloud_app.py to flush checkpoint/cookies to GitLab and close tabs cleanly."""
    token = access_token.strip()
    if not token:
        return False
    url = f"http://127.0.0.1:{int(port)}/api/sync/handoff_standby"
    try:
        status, _ = _post_json(url, {}, {"X-Auth-Token": token}, timeout=timeout)
        return 200 <= status < 300
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Khong the goi local handoff_standby khi tat: %s", exc)
        return False


def flush_sync_push(port: int, access_token: str, *, timeout: float = 15.0) -> bool:
    """Trigger `/api/sync/push` on the local server using `X-Auth-Token` before shutdown."""
    token = access_token.strip()
    if not token:
        return False
    url = f"http://127.0.0.1:{int(port)}/api/sync/push"
    req = urllib.request.Request(
        url,
        data=b"{}",
        headers={
            "Content-Type": "application/json",
            "X-Auth-Token": token,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= int(resp.status) < 300
    except urllib.error.HTTPError as exc:
        if exc.code == 400:
            # Remote sync disabled on local instance — not an error during shutdown.
            logger.info("Bo qua sync push khi tat (tinh nang sync chua bat tren server local).")
            return True
        logger.warning("Sync push tra ve HTTP %d khi tat.", exc.code)
        return False
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Khong the gui sync push khi tat: %s", exc)
        return False


def check_local_healthz_detail(port: int, timeout: float = 4.0) -> tuple[bool, dict]:
    """Fetch `http://127.0.0.1:<port>/healthz` and return `(healthy, parsed_json_dict)`.

    Considers the server unhealthy when HTTP status != 200 or
    `bg_heartbeat_age_sec > 90` (deadlocked/frozen event loop).
    """
    url = f"http://127.0.0.1:{int(port)}/healthz"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(resp.status)
            raw = resp.read().decode("utf-8", errors="replace")
            try:
                data = json.loads(raw) if raw.strip() else {}
            except ValueError:
                data = {}
            if not isinstance(data, dict):
                data = {}
            if status != 200:
                return (False, data)
            try:
                hb_age = float(data.get("bg_heartbeat_age_sec") or 0.0)
            except (TypeError, ValueError):
                hb_age = 0.0
            if hb_age > HEALTHZ_FREEZE_HEARTBEAT_AGE_SEC:
                return (False, data)
            return (True, data)
    except urllib.error.HTTPError as exc:
        data = {}
        try:
            raw = exc.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            pass
        return (False, data)
    except (urllib.error.URLError, TimeoutError, OSError):
        return (False, {})


def check_local_healthz(port: int, *, timeout: float = 2.5) -> bool:
    """Return True if `http://127.0.0.1:<port>/healthz` responds with HTTP 200."""
    url = f"http://127.0.0.1:{int(port)}/healthz"
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status) == 200
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError):
        return False


def _creation_flags() -> int:
    if os.name == "nt":
        return int(getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return 0


def _start_cloud_app(
    port: int,
    data_dir: Path,
    sub_env: Mapping[str, str],
) -> tuple[subprocess.Popen[bytes], object]:
    data_dir.mkdir(parents=True, exist_ok=True)
    stdio_log_path = data_dir / "pc_cloud_app_stdio.log"
    stdio_file = open(stdio_log_path, "ab")
    cmd = [
        sys.executable,
        str(REPO_ROOT / "cloud_app.py"),
        "--host",
        "127.0.0.1",
        "--port",
        str(port),
        "--data-dir",
        str(data_dir),
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        env=dict(sub_env),
        stdout=stdio_file,
        stderr=subprocess.STDOUT,
        creationflags=_creation_flags(),
    )
    return proc, stdio_file


def _wait_for_healthz(
    port: int,
    proc: subprocess.Popen[bytes],
    stop_event: threading.Event,
    timeout_sec: float = HEALTHZ_TIMEOUT_SEC,
) -> bool:
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if stop_event.is_set():
            return False
        if proc.poll() is not None:
            return False
        if check_local_healthz(port):
            return True
        stop_event.wait(0.5)
    return False


def _start_cloudflared(
    cloudflared_bin: str,
    port: int,
    stop_event: threading.Event,
    timeout_sec: float = TUNNEL_READY_TIMEOUT_SEC,
) -> tuple[Optional[subprocess.Popen[str]], Optional[str]]:
    cmd = [
        cloudflared_bin,
        "tunnel",
        "--url",
        f"http://127.0.0.1:{port}",
        "--no-autoupdate",
    ]
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=_creation_flags(),
    )

    found_url: dict[str, Optional[str]] = {"url": None}
    ready_event = threading.Event()

    def _reader() -> None:
        assert proc.stdout is not None
        try:
            for line in proc.stdout:
                clean = line.rstrip()
                if not found_url["url"]:
                    url = extract_trycloudflare_url(clean)
                    if url:
                        found_url["url"] = url
                        ready_event.set()
                if clean and ("ERR" in clean or "trycloudflare.com" in clean):
                    logger.info("[cloudflared] %s", clean)
        except Exception:
            pass
        finally:
            ready_event.set()

    reader_thread = threading.Thread(target=_reader, name="cloudflared-reader", daemon=True)
    reader_thread.start()

    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if stop_event.is_set():
            _terminate_process(proc, "cloudflared")
            return None, None
        if found_url["url"]:
            return proc, found_url["url"]
        if proc.poll() is not None and ready_event.is_set():
            break
        ready_event.wait(0.25)

    if found_url["url"]:
        return proc, found_url["url"]

    _terminate_process(proc, "cloudflared")
    return None, None


def _terminate_process(proc: Optional[subprocess.Popen], name: str, timeout: float = 6.0) -> None:
    if proc is None or proc.poll() is not None:
        return
    try:
        logger.info("Dang dung %s (PID %s)...", name, proc.pid)
        proc.terminate()
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        logger.warning("%s khong phan hoi, buoc dung (kill)...", name)
        try:
            proc.kill()
            proc.wait(timeout=3.0)
        except Exception:
            pass
    except Exception as exc:
        logger.warning("Loi khi dung %s: %s", name, exc)


def _save_tunnel_url(data_dir: Path, tunnel_url: str) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    out_file = data_dir / "pc_tunnel_url.txt"
    out_file.write_text(f"{tunnel_url}\n", encoding="utf-8")


def _validate_config(env_file: Path, merged_env: Mapping[str, str]) -> tuple[bool, str]:
    if not env_file.is_file() and not merged_env.get("ECOTEK_ACCESS_TOKEN", "").strip():
        logger.error(
            "Chua tim thay file cau hinh '.env.pc' tai: %s\n"
            "Hay sao chep 'pc_server\\env.pc.example' thanh '.env.pc' va dien ECOTEK_ACCESS_TOKEN.",
            env_file,
        )
        return False, ""

    token = merged_env.get("ECOTEK_ACCESS_TOKEN", "").strip()
    if not token or token == PLACEHOLDER_TOKEN:
        logger.error(
            "ECOTEK_ACCESS_TOKEN chua duoc cau hinh (dang la '%s' hoac bi bo trong).\n"
            "Vui long mo file '%s' va dien ma token giong voi Render.",
            token or "<trong>",
            env_file,
        )
        return False, ""

    if not env_file.is_file():
        logger.warning("Khong co file %s, dang dung bien moi truong he thong.", env_file)
    return True, token


def run_server(args: argparse.Namespace) -> int:
    os.chdir(REPO_ROOT)
    data_dir = Path(args.data_dir)
    if not data_dir.is_absolute():
        data_dir = (REPO_ROOT / data_dir).resolve()

    log_file = Path(args.log_file) if args.log_file else (data_dir / "pc_server.log")
    if not log_file.is_absolute():
        log_file = (REPO_ROOT / log_file).resolve()
    _configure_logging(log_file)

    env_file = Path(args.env_file)
    if not env_file.is_absolute():
        env_file = (REPO_ROOT / env_file).resolve()

    env_vars = parse_env_file(env_file)
    sub_env = build_subprocess_env(env_vars)

    ok, access_token = _validate_config(env_file, sub_env)
    if not ok:
        return 1

    router_url = sub_env.get("ECOTEK_ROUTER_URL", "").strip()
    router_secret = sub_env.get("ECOTEK_ROUTER_SECRET", "").strip()
    render_url = sub_env.get("ECOTEK_RENDER_URL", "").strip() or DEFAULT_RENDER_URL
    use_router = bool(router_url and router_secret)
    if (router_url and not router_secret) or (router_secret and not router_url):
        logger.warning(
            "Can thiet lap ca ECOTEK_ROUTER_URL va ECOTEK_ROUTER_SECRET de dang ky router. "
            "Tam thoi bo qua dang ky router."
        )

    cloudflared_bin: Optional[str] = None
    if not args.no_tunnel:
        cloudflared_bin = find_cloudflared_binary()
        if not cloudflared_bin:
            logger.error(
                "Khong tim thay 'cloudflared.exe' trong PATH hoac C:\\Program Files\\cloudflared.\n"
                "Vui long cai dat bang lenh: winget install Cloudflare.cloudflared\n"
                "Hoac chay thu cuc bo voi co --no-tunnel."
            )
            return 1

    stop_event = threading.Event()

    def _handle_signal(signum: int, _frame: object) -> None:
        logger.info("Nhan tin hieu dung (%s), dang dong server an toan...", signum)
        stop_event.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _handle_signal)

    port = int(args.port)
    cloud_proc: Optional[subprocess.Popen[bytes]] = None
    cloud_stdio = None
    tunnel_proc: Optional[subprocess.Popen[str]] = None
    active_tunnel_url = ""

    def _close_cloud_stdio() -> None:
        nonlocal cloud_stdio
        if cloud_stdio is not None:
            try:
                cloud_stdio.close()
            except Exception:
                pass
            cloud_stdio = None

    def _launch_tunnel() -> bool:
        nonlocal tunnel_proc, active_tunnel_url
        if args.no_tunnel or not cloudflared_bin:
            return True
        logger.info("Dang mo Cloudflare Quick Tunnel toi http://127.0.0.1:%d ...", port)
        proc, url = _start_cloudflared(cloudflared_bin, port, stop_event)
        if not proc or not url:
            logger.error("Khong lay duoc URL *.trycloudflare.com tu cloudflared.")
            return False
        tunnel_proc = proc
        active_tunnel_url = url
        _save_tunnel_url(data_dir, active_tunnel_url)
        logger.info("Tunnel PC dang hoat dong tai: %s", active_tunnel_url)
        logger.info("Da luu URL vao: %s", data_dir / "pc_tunnel_url.txt")
        if use_router:
            if register_router_url(router_url, router_secret, active_tunnel_url):
                logger.info("Da dang ky PC URL len Router: %s", router_url)
            else:
                logger.warning("Dang ky Router that bai (se thu lai sau moi 120s).")
        return True

    try:
        if render_url:
            logger.info("Dang yeu cau Render tam dung (Standby) va dong bo truoc khi PC chay...")
            request_remote_handoff_standby(render_url, access_token)

        logger.info("Dang khoi dong EcoTek Cloud app tren http://127.0.0.1:%d ...", port)
        cloud_proc, cloud_stdio = _start_cloud_app(port, data_dir, sub_env)
        if not _wait_for_healthz(port, cloud_proc, stop_event, HEALTHZ_TIMEOUT_SEC):
            if not stop_event.is_set():
                logger.error(
                    "cloud_app.py khong san sang tai /healthz sau %.0fs. Xem log: %s",
                    HEALTHZ_TIMEOUT_SEC,
                    data_dir / "pc_cloud_app_stdio.log",
                )
            return 1

        logger.info("EcoTek local server da san sang (HTTP 200 /healthz).")
        if not args.no_tunnel:
            if not _launch_tunnel() and not stop_event.is_set():
                logger.warning("Se thu khoi dong lai cloudflared sau %.0fs...", CLOUDFLARED_RESTART_DELAY_SEC)

        last_periodic_check = time.monotonic()
        last_health_check = time.monotonic()
        unhealthy_streak = 0
        while not stop_event.is_set():
            stop_event.wait(1.0)
            if stop_event.is_set():
                break

            if cloud_proc is None or cloud_proc.poll() is not None:
                code = cloud_proc.poll() if cloud_proc else -1
                logger.error(
                    "cloud_app.py da thoat dot ngot (ma %s). Se khoi dong lai sau %.0fs...",
                    code,
                    CLOUD_APP_RESTART_DELAY_SEC,
                )
                _close_cloud_stdio()
                unhealthy_streak = 0
                if stop_event.wait(CLOUD_APP_RESTART_DELAY_SEC):
                    break
                cloud_proc, cloud_stdio = _start_cloud_app(port, data_dir, sub_env)
                if _wait_for_healthz(port, cloud_proc, stop_event, HEALTHZ_TIMEOUT_SEC):
                    logger.info("Da khoi dong lai cloud_app.py thanh cong.")
                else:
                    logger.error("Khoi dong lai cloud_app.py that bai.")
                last_health_check = time.monotonic()
                continue

            if not args.no_tunnel and (tunnel_proc is None or tunnel_proc.poll() is not None):
                code = tunnel_proc.poll() if tunnel_proc else -1
                logger.warning(
                    "cloudflared da dung (ma %s). Se khoi dong lai sau %.0fs...",
                    code,
                    CLOUDFLARED_RESTART_DELAY_SEC,
                )
                if stop_event.wait(CLOUDFLARED_RESTART_DELAY_SEC):
                    break
                _launch_tunnel()
                last_periodic_check = time.monotonic()
                continue

            now = time.monotonic()
            if now - last_health_check >= HEALTHZ_WATCHDOG_INTERVAL_SEC:
                last_health_check = now
                healthy, health_detail = check_local_healthz_detail(port)
                if healthy:
                    unhealthy_streak = 0
                else:
                    unhealthy_streak += 1
                    hb_age = health_detail.get("bg_heartbeat_age_sec")
                    logger.warning(
                        "Watchdog /healthz khong dat (%d/%d, bg_heartbeat_age_sec=%s).",
                        unhealthy_streak,
                        HEALTHZ_MAX_CONSECUTIVE_FAILS,
                        hb_age,
                    )
                    if unhealthy_streak >= HEALTHZ_MAX_CONSECUTIVE_FAILS:
                        logger.warning(
                            "cloud_app.py bi treo/khong phan hoi %d lan lien tiep (%ds). "
                            "Dang khoi dong lai tien trinh...",
                            unhealthy_streak,
                            int(HEALTHZ_WATCHDOG_INTERVAL_SEC * HEALTHZ_MAX_CONSECUTIVE_FAILS),
                        )
                        _terminate_process(cloud_proc, "cloud_app")
                        _close_cloud_stdio()
                        unhealthy_streak = 0
                        if stop_event.wait(2.0):
                            break
                        cloud_proc, cloud_stdio = _start_cloud_app(port, data_dir, sub_env)
                        if _wait_for_healthz(port, cloud_proc, stop_event, HEALTHZ_TIMEOUT_SEC):
                            logger.info("Watchdog da khoi dong lai cloud_app.py thanh cong.")
                        else:
                            logger.error("Watchdog khoi dong lai cloud_app.py that bai.")
                        last_health_check = time.monotonic()
                        continue

            if now - last_periodic_check >= MONITOR_INTERVAL_SEC:
                last_periodic_check = now
                if not args.no_tunnel and use_router and active_tunnel_url:
                    if register_router_url(router_url, router_secret, active_tunnel_url):
                        logger.info("Da lam moi dang ky PC URL voi Router.")
                    else:
                        logger.warning("Lam moi dang ky Router that bai.")

        return 0
    finally:
        logger.info("Bat dau quy trinh tat an toan...")
        if cloud_proc is not None and cloud_proc.poll() is None:
            if request_local_handoff_standby(port, access_token):
                logger.info("Da luu tien do, dong bo GitLab va dong tab local (/api/sync/handoff_standby).")
            elif flush_sync_push(port, access_token):
                logger.info("Da dong bo du lieu moi nhat (/api/sync/push) truoc khi tat.")
        if use_router:
            if unregister_router_url(router_url, router_secret):
                logger.info("Da go dang ky PC URL khoi Router.")
        if render_url:
            request_remote_takeover(render_url, access_token)
        _terminate_process(tunnel_proc, "cloudflared")
        _terminate_process(cloud_proc, "cloud_app")
        _close_cloud_stdio()
        logger.info("EcoTek PC Server da dung hoan toan.")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description="Khoi chay EcoTek PC Server va Cloudflare Quick Tunnel"
    )
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="Cong local (mac dinh 7860)")
    parser.add_argument(
        "--data-dir",
        default=str(DEFAULT_DATA_DIR),
        help="Thu muc luu du lieu cloud_data",
    )
    parser.add_argument(
        "--env-file",
        default=str(DEFAULT_ENV_FILE),
        help="Duong dan file .env.pc",
    )
    parser.add_argument(
        "--log-file",
        default="",
        help="Duong dan file log runner (mac dinh <data-dir>/pc_server.log)",
    )
    parser.add_argument(
        "--no-tunnel",
        action="store_true",
        help="Chi chay local khong mo cloudflared tunnel (dung de kiem thu)",
    )
    args = parser.parse_args(argv)
    return run_server(args)


if __name__ == "__main__":
    raise SystemExit(main())
