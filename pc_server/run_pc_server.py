"""Windows PC server runner for EcoTek Cloud Mobile Studio + Cloudflare Quick Tunnel.

Runs local ``cloud_app.py`` on 127.0.0.1, exposes it via ``cloudflared`` Quick Tunnel,
optionally registers the active tunnel URL with the Cloudflare Worker router,
monitors both processes, and flushes remote state sync on graceful shutdown.
"""

from __future__ import annotations

import argparse
import ctypes
import http.client
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import shutil
import signal
import socket
import ssl
import subprocess
import sys
import threading
import time
from typing import Mapping, Optional
import urllib.error
from urllib.parse import quote, urlparse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ENV_FILE = REPO_ROOT / ".env.pc"
DEFAULT_DATA_DIR = REPO_ROOT / "cloud_data"
DEFAULT_PORT = 7860
DEFAULT_RENDER_URL = "https://ecotek-cloud-phone.onrender.com"
HEALTHZ_TIMEOUT_SEC = 120.0
TUNNEL_READY_TIMEOUT_SEC = 60.0
MONITOR_INTERVAL_SEC = 120.0
HEALTHZ_WATCHDOG_INTERVAL_SEC = 20.0
HEALTHZ_FREEZE_HEARTBEAT_AGE_SEC = 90.0
HEALTHZ_MAX_CONSECUTIVE_FAILS = 3
WAKE_WALL_GAP_SEC = 45.0
PUBLIC_TUNNEL_CHECK_INTERVAL_SEC = 90.0
PUBLIC_TUNNEL_MAX_CONSECUTIVE_FAILS = 3
TUNNEL_PROPAGATION_WAIT_SEC = 20.0
CLOUDFLARED_RESTART_DELAY_SEC = 3.0
CLOUD_APP_RESTART_DELAY_SEC = 5.0
PLACEHOLDER_TOKEN = "CHANGE_ME_FROM_RENDER"

_TRYCLOUDFLARE_RE = re.compile(r"https://(?:[a-z0-9-]+\.)+trycloudflare\.com", re.IGNORECASE)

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


def _normalize_public_tunnel_url(raw: str) -> str:
    """Normalize a configured Named Tunnel public URL (ensuring https:// scheme and no trailing slash)."""
    val = str(raw or "").strip().rstrip("/")
    if not val:
        return ""
    if not val.lower().startswith(("http://", "https://")):
        val = f"https://{val}"
    return val


def extract_trycloudflare_url(text: str) -> Optional[str]:
    """Extract a `https://<id>.trycloudflare.com` URL from a cloudflared output line."""
    if not text:
        return None
    for match in _TRYCLOUDFLARE_RE.finditer(text):
        url = match.group(0).lower()
        if url == "https://api.trycloudflare.com" or url.startswith("https://api."):
            continue
        return url
    return None


def is_tunnel_fatal_log_line(line: str) -> bool:
    """Return True if a cloudflared log line indicates the Quick Tunnel expired or is missing."""
    if not line:
        return False
    lowered = line.lower()
    return "unauthorized: tunnel not found" in lowered or "tunnel not found" in lowered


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


def request_local_takeover(
    port: int,
    access_token: str,
    timeout: float = 20.0,
) -> bool:
    """Ask local PC cloud_app.py to pull Render's latest progress and resume unfinished work."""
    token = access_token.strip()
    if not token:
        return False
    url = f"http://127.0.0.1:{int(port)}/api/sync/takeover"
    try:
        status, _ = _post_json(url, {}, {"X-Auth-Token": token}, timeout=timeout)
        if 200 <= status < 300:
            logger.info("Da dong bo tien do tu Render va ban giao lai cho PC (/api/sync/takeover).")
            return True
        logger.warning("Local takeover tra ve HTTP %d.", status)
        return False
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.warning("Khong the goi local takeover: %s", exc)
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


def _resolve_via_doh(hostname: str, timeout: float = 4.0) -> Optional[str]:
    """Resolve an IPv4 A record via Cloudflare DNS-over-HTTPS (1.1.1.1)."""
    host = hostname.strip()
    if not host:
        return None
    doh_url = f"https://1.1.1.1/dns-query?name={quote(host, safe='')}&type=A"
    req = urllib.request.Request(
        doh_url,
        headers={
            "Accept": "application/dns-json",
            "User-Agent": "EcoTek-PC-Router/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if int(resp.status) != 200:
                return None
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None
    if not isinstance(payload, dict):
        return None
    for ans in payload.get("Answer") or []:
        if isinstance(ans, dict) and int(ans.get("type") or 0) == 1:
            ip = str(ans.get("data") or "").strip()
            if ip:
                return ip
    return None


def _check_https_healthz_direct(
    ip: str, hostname: str, port: int = 443, timeout: float = 6.0
) -> bool:
    """Connect directly to `ip:port` with TLS SNI `hostname` and check GET /healthz == 200."""
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((ip, int(port)), timeout=timeout) as raw_sock:
            with ctx.wrap_socket(raw_sock, server_hostname=hostname) as tls_sock:
                tls_sock.settimeout(timeout)
                req_bytes = (
                    f"GET /healthz HTTP/1.1\r\n"
                    f"Host: {hostname}\r\n"
                    f"User-Agent: EcoTek-PC-Router/1.0\r\n"
                    f"Connection: close\r\n\r\n"
                ).encode("ascii")
                tls_sock.sendall(req_bytes)
                head = tls_sock.recv(512).decode("iso-8859-1", errors="replace")
                first_line = head.splitlines()[0].strip() if head else ""
                return first_line.startswith("HTTP/1.1 200") or first_line.startswith("HTTP/1.0 200")
    except (OSError, TimeoutError, ssl.SSLError, http.client.HTTPException):
        return False


def check_public_tunnel_healthz(tunnel_url: str, timeout: float = 6.0) -> bool:
    """Return True if `{tunnel_url}/healthz` responds with HTTP 200 (with 1.1.1.1 DoH DNS fallback)."""
    base = tunnel_url.strip().rstrip("/")
    if not base:
        return False
    url = f"{base}/healthz"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "EcoTek-PC-Router/1.0"},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return int(resp.status) == 200
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, socket.gaierror):
            parsed = urlparse(base)
            if parsed.scheme.lower() == "https" and parsed.hostname:
                ip = _resolve_via_doh(parsed.hostname, timeout=min(4.0, timeout))
                if ip:
                    return _check_https_healthz_direct(
                        ip,
                        parsed.hostname,
                        port=parsed.port or 443,
                        timeout=timeout,
                    )
        return False
    except socket.gaierror:
        parsed = urlparse(base)
        if parsed.scheme.lower() == "https" and parsed.hostname:
            ip = _resolve_via_doh(parsed.hostname, timeout=min(4.0, timeout))
            if ip:
                return _check_https_healthz_direct(
                    ip,
                    parsed.hostname,
                    port=parsed.port or 443,
                    timeout=timeout,
                )
        return False
    except (urllib.error.HTTPError, TimeoutError, OSError):
        return False


def is_pid_alive(
    pid: int,
    *,
    expected_python: bool = False,
    max_creation_time: Optional[float] = None,
) -> bool:
    """Return True if a process with ``pid`` is currently running and matches optional checks."""
    if pid <= 0:
        return False
    if os.name == "nt":
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        ERROR_ACCESS_DENIED = 5
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not handle:
            if expected_python:
                return False
            return int(kernel32.GetLastError()) == ERROR_ACCESS_DENIED
        try:
            exit_code = ctypes.c_ulong(0)
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code))
            if not (bool(ok) and int(exit_code.value) == STILL_ACTIVE):
                return False

            if expected_python:
                buf_len = ctypes.c_ulong(1024)
                buf = ctypes.create_unicode_buffer(1024)
                if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(buf_len)):
                    basename = Path(buf.value).name.lower()
                    if not basename.startswith("python") and basename != "py.exe":
                        return False

            if max_creation_time is not None:
                class _FILETIME(ctypes.Structure):
                    _fields_ = [
                        ("dwLowDateTime", ctypes.c_uint32),
                        ("dwHighDateTime", ctypes.c_uint32),
                    ]

                creation = _FILETIME()
                exit_t = _FILETIME()
                kernel_t = _FILETIME()
                user_t = _FILETIME()
                if kernel32.GetProcessTimes(
                    handle,
                    ctypes.byref(creation),
                    ctypes.byref(exit_t),
                    ctypes.byref(kernel_t),
                    ctypes.byref(user_t),
                ):
                    ft_val = (int(creation.dwHighDateTime) << 32) | int(creation.dwLowDateTime)
                    creation_ts = (ft_val / 10_000_000.0) - 11644473600.0
                    if creation_ts > max_creation_time:
                        return False

            return True
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def acquire_lockfile(lock_path: Path) -> bool:
    """Create ``lock_path`` with current PID if no other live instance holds it."""
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    current_pid = os.getpid()
    if lock_path.is_file():
        lock_mtime: Optional[float] = None
        try:
            lock_mtime = lock_path.stat().st_mtime
        except OSError:
            lock_mtime = None
        try:
            raw = lock_path.read_text(encoding="utf-8").strip()
            existing_pid = int(raw) if raw else 0
        except (OSError, ValueError):
            existing_pid = 0
        if existing_pid and existing_pid != current_pid:
            max_ct = (lock_mtime + 15.0) if lock_mtime is not None else None
            if is_pid_alive(
                existing_pid,
                expected_python=True,
                max_creation_time=max_ct,
            ):
                logger.info(
                    "EcoTek PC Server dang chay (PID %d, lockfile %s). Bo qua khoi dong trung lap.",
                    existing_pid,
                    lock_path,
                )
                return False
            logger.info(
                "Bo qua lockfile cu/khong hop le (PID %d) va ghi de.",
                existing_pid,
            )
    lock_path.write_text(f"{current_pid}\n", encoding="utf-8")
    return True


def release_lockfile(lock_path: Path) -> None:
    """Remove ``lock_path`` only if it is still owned by the current process."""
    try:
        if not lock_path.is_file():
            return
        raw = lock_path.read_text(encoding="utf-8").strip()
        if raw == str(os.getpid()):
            lock_path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Khong the xoa lockfile %s: %s", lock_path, exc)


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


class _TunnelReader:
    """Reads cloudflared log stream, captures the trycloudflare URL, and detects fatal errors."""

    def __init__(self, stream: object) -> None:
        self.stream = stream
        self.found_url: Optional[str] = None
        self.ready_event = threading.Event()
        self.registered_event = threading.Event()
        self.fatal_error_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def start(self) -> threading.Thread:
        self._thread = threading.Thread(
            target=self.run,
            name="cloudflared-reader",
            daemon=True,
        )
        self._thread.start()
        return self._thread

    def process_line(self, line: str) -> None:
        clean = line.rstrip()
        if not self.found_url:
            url = extract_trycloudflare_url(clean)
            if url:
                self.found_url = url
                self.ready_event.set()
        if "registered tunnel connection" in clean.lower():
            self.registered_event.set()
            logger.info("[cloudflared] %s", clean)
        if is_tunnel_fatal_log_line(clean):
            logger.warning("[cloudflared-fatal] %s", clean)
            self.fatal_error_event.set()
        elif clean and ("ERR" in clean or "trycloudflare.com" in clean):
            logger.info("[cloudflared] %s", clean)

    def run(self) -> None:
        try:
            if self.stream is None:
                return
            for line in self.stream:  # type: ignore[union-attr]
                self.process_line(line)
        except Exception:
            pass
        finally:
            self.ready_event.set()


def _start_cloudflared(
    cloudflared_bin: str,
    port: int,
    stop_event: threading.Event,
    timeout_sec: float = TUNNEL_READY_TIMEOUT_SEC,
) -> tuple[Optional[subprocess.Popen[str]], Optional[str], Optional[threading.Event]]:
    cmd = [
        cloudflared_bin,
        "tunnel",
        "--protocol",
        "http2",
        "--edge-ip-version",
        "4",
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

    reader = _TunnelReader(proc.stdout)
    reader.start()

    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if stop_event.is_set():
            _terminate_process(proc, "cloudflared")
            return None, None, None
        if reader.found_url:
            return proc, reader.found_url, reader.fatal_error_event
        if proc.poll() is not None and reader.ready_event.is_set():
            break
        reader.ready_event.wait(0.25)

    if reader.found_url:
        return proc, reader.found_url, reader.fatal_error_event

    _terminate_process(proc, "cloudflared")
    return None, None, None


def _start_cloudflared_named(
    cloudflared_bin: str,
    tunnel_token: str,
    public_url: str,
    stop_event: threading.Event,
    timeout_sec: float = TUNNEL_READY_TIMEOUT_SEC,
) -> tuple[Optional[subprocess.Popen[str]], Optional[str], Optional[threading.Event]]:
    """Start a persistent Cloudflare Named Tunnel passing token via TUNNEL_TOKEN env (never CLI args)."""
    norm_url = _normalize_public_tunnel_url(public_url)
    tok = tunnel_token.strip()
    if not tok or not norm_url:
        return None, None, None
    cmd = [
        cloudflared_bin,
        "tunnel",
        "--protocol",
        "http2",
        "--edge-ip-version",
        "4",
        "--no-autoupdate",
        "run",
    ]
    cf_env = dict(os.environ)
    cf_env["TUNNEL_TOKEN"] = tok
    proc = subprocess.Popen(
        cmd,
        cwd=str(REPO_ROOT),
        env=cf_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        creationflags=_creation_flags(),
    )

    reader = _TunnelReader(proc.stdout)
    reader.start()

    start_mono = time.monotonic()
    deadline = start_mono + timeout_sec
    grace_sec = min(12.0, timeout_sec)
    while time.monotonic() < deadline:
        if stop_event.is_set():
            _terminate_process(proc, "cloudflared")
            return None, None, None
        if proc.poll() is not None:
            return None, None, None
        if reader.registered_event.is_set():
            return proc, norm_url, reader.fatal_error_event
        if (
            not reader.fatal_error_event.is_set()
            and (time.monotonic() - start_mono) >= grace_sec
            and proc.poll() is None
        ):
            return proc, norm_url, reader.fatal_error_event
        reader.registered_event.wait(0.25)

    if proc.poll() is None and not reader.fatal_error_event.is_set():
        return proc, norm_url, reader.fatal_error_event

    _terminate_process(proc, "cloudflared")
    return None, None, None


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

    lock_file = data_dir / "pc_server.lock"
    if not acquire_lockfile(lock_file):
        return 0

    try:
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

        static_public_url = _normalize_public_tunnel_url(
            sub_env.get("ECOTEK_STATIC_PUBLIC_URL", "")
        )
        cloudflared_bin: Optional[str] = None
        if not args.no_tunnel and not static_public_url:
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
        tunnel_fatal_event: Optional[threading.Event] = None
        active_tunnel_url = ""
        last_tunnel_reachable = False
        named_tunnel_token = sub_env.get("ECOTEK_TUNNEL_TOKEN", "").strip()
        named_tunnel_url = _normalize_public_tunnel_url(
            sub_env.get("ECOTEK_TUNNEL_PUBLIC_URL", "")
        )

        def _close_cloud_stdio() -> None:
            nonlocal cloud_stdio
            if cloud_stdio is not None:
                try:
                    cloud_stdio.close()
                except Exception:
                    pass
                cloud_stdio = None

        def _launch_tunnel() -> bool:
            nonlocal tunnel_proc, active_tunnel_url, tunnel_fatal_event, last_tunnel_reachable
            if args.no_tunnel:
                last_tunnel_reachable = True
                return True
            last_tunnel_reachable = False
            if static_public_url:
                tunnel_proc = None
                tunnel_fatal_event = None
                active_tunnel_url = static_public_url
                _save_tunnel_url(data_dir, active_tunnel_url)
                logger.info(
                    "Dung URL cong khai co dinh (bo qua cloudflared): %s",
                    active_tunnel_url,
                )
                logger.info("Da luu URL vao: %s", data_dir / "pc_tunnel_url.txt")
                if check_public_tunnel_healthz(active_tunnel_url, timeout=6.0):
                    last_tunnel_reachable = True
                    logger.info("URL cong khai co dinh da san sang (/healthz 200): %s", active_tunnel_url)
                else:
                    logger.warning(
                        "URL cong khai co dinh chua phan hoi /healthz (%s) — van dang ky voi Router va theo doi lai.",
                        active_tunnel_url,
                    )
                if use_router:
                    if register_router_url(router_url, router_secret, active_tunnel_url):
                        logger.info("Da dang ky PC URL len Router: %s", router_url)
                    else:
                        logger.warning("Dang ky Router that bai (se thu lai sau moi 120s).")
                return True
            if not cloudflared_bin:
                last_tunnel_reachable = True
                return True
            if named_tunnel_token and named_tunnel_url:
                logger.info("Dang mo Cloudflare Named Tunnel co dinh (%s)...", named_tunnel_url)
                proc, url, fatal_ev = _start_cloudflared_named(
                    cloudflared_bin,
                    named_tunnel_token,
                    named_tunnel_url,
                    stop_event,
                )
                if not proc or not url:
                    logger.error("Khong khoi dong duoc Cloudflare Named Tunnel (%s).", named_tunnel_url)
                    return False
            else:
                if named_tunnel_token and not named_tunnel_url:
                    logger.warning(
                        "Da dat ECOTEK_TUNNEL_TOKEN nhung thieu ECOTEK_TUNNEL_PUBLIC_URL -> tam chuyen sang Quick Tunnel."
                    )
                logger.info("Dang mo Cloudflare Quick Tunnel toi http://127.0.0.1:%d ...", port)
                proc, url, fatal_ev = _start_cloudflared(cloudflared_bin, port, stop_event)
                if not proc or not url:
                    logger.error("Khong lay duoc URL *.trycloudflare.com tu cloudflared.")
                    return False
            tunnel_proc = proc
            tunnel_fatal_event = fatal_ev
            active_tunnel_url = url
            _save_tunnel_url(data_dir, active_tunnel_url)
            logger.info("Tunnel PC dang hoat dong tai: %s", active_tunnel_url)
            logger.info("Da luu URL vao: %s", data_dir / "pc_tunnel_url.txt")

            deadline = time.monotonic() + TUNNEL_PROPAGATION_WAIT_SEC
            while time.monotonic() < deadline:
                if stop_event.is_set() or proc.poll() is not None:
                    break
                if check_public_tunnel_healthz(active_tunnel_url, timeout=5.0):
                    last_tunnel_reachable = True
                    logger.info("Tunnel PC da xac minh cong khai (/healthz 200): %s", active_tunnel_url)
                    break
                if stop_event.wait(2.0):
                    break
            if not last_tunnel_reachable and not stop_event.is_set():
                logger.warning(
                    "Tunnel PC chua xac minh duoc /healthz sau %.0fs (%s) — giu nguyen tunnel, khong ep Render Standby.",
                    TUNNEL_PROPAGATION_WAIT_SEC,
                    active_tunnel_url,
                )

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

            last_loop_wall = time.time()
            last_periodic_check = time.monotonic()
            last_health_check = time.monotonic()
            last_public_tunnel_check = time.monotonic()
            unhealthy_streak = 0
            public_tunnel_fail_streak = 0

            def _restart_tunnel(reason: str) -> None:
                nonlocal tunnel_proc, active_tunnel_url, tunnel_fatal_event
                nonlocal last_periodic_check, last_public_tunnel_check, public_tunnel_fail_streak
                nonlocal last_tunnel_reachable
                if args.no_tunnel:
                    return
                if static_public_url:
                    logger.warning("%s (static URL mode — kiem tra lai va lam moi Router)", reason)
                    public_tunnel_fail_streak = 0
                    last_tunnel_reachable = check_public_tunnel_healthz(static_public_url, timeout=6.0)
                    if use_router:
                        register_router_url(router_url, router_secret, static_public_url)
                    if last_tunnel_reachable and render_url and not stop_event.is_set():
                        request_remote_handoff_standby(render_url, access_token)
                    now_mono = time.monotonic()
                    last_periodic_check = now_mono
                    last_public_tunnel_check = now_mono
                    return
                logger.warning("%s", reason)
                _terminate_process(tunnel_proc, "cloudflared")
                tunnel_proc = None
                tunnel_fatal_event = None
                active_tunnel_url = ""
                last_tunnel_reachable = False
                public_tunnel_fail_streak = 0
                if stop_event.wait(CLOUDFLARED_RESTART_DELAY_SEC):
                    return
                if _launch_tunnel() and last_tunnel_reachable and render_url and not stop_event.is_set():
                    request_remote_handoff_standby(render_url, access_token)
                now_mono = time.monotonic()
                last_periodic_check = now_mono
                last_public_tunnel_check = now_mono

            while not stop_event.is_set():
                stop_event.wait(1.0)
                if stop_event.is_set():
                    break

                now_wall = time.time()
                wall_gap = now_wall - last_loop_wall
                last_loop_wall = now_wall
                if wall_gap > WAKE_WALL_GAP_SEC:
                    logger.warning(
                        "Phat hien may tinh vua thuc day sau %.0fs ngu/tam dung -> ban giao lai tu Render va mo lai tunnel...",
                        wall_gap,
                    )
                    if render_url:
                        request_remote_handoff_standby(render_url, access_token)
                    if cloud_proc is None or cloud_proc.poll() is not None:
                        _close_cloud_stdio()
                        cloud_proc, cloud_stdio = _start_cloud_app(port, data_dir, sub_env)
                        _wait_for_healthz(port, cloud_proc, stop_event, HEALTHZ_TIMEOUT_SEC)
                    if not stop_event.is_set():
                        request_local_takeover(port, access_token)
                    if not stop_event.is_set() and not args.no_tunnel:
                        _restart_tunnel("Khoi dong lai cloudflared sau khi may thuc day...")
                    unhealthy_streak = 0
                    now_mono = time.monotonic()
                    last_health_check = now_mono
                    last_periodic_check = now_mono
                    last_public_tunnel_check = now_mono
                    last_loop_wall = time.time()
                    continue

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

                if not args.no_tunnel and not static_public_url:
                    if tunnel_fatal_event is not None and tunnel_fatal_event.is_set():
                        _restart_tunnel(
                            "cloudflared bao loi tunnel het han/khong ton tai (Tunnel not found) -> dang tao tunnel moi..."
                        )
                        continue
                    if tunnel_proc is None or tunnel_proc.poll() is not None:
                        code = tunnel_proc.poll() if tunnel_proc else -1
                        _restart_tunnel(
                            f"cloudflared da dung (ma {code}). Se khoi dong lai sau {CLOUDFLARED_RESTART_DELAY_SEC:.0f}s..."
                        )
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

                if (
                    not args.no_tunnel
                    and active_tunnel_url
                    and (now - last_public_tunnel_check >= PUBLIC_TUNNEL_CHECK_INTERVAL_SEC)
                ):
                    last_public_tunnel_check = now
                    if check_local_healthz(port):
                        if check_public_tunnel_healthz(active_tunnel_url):
                            public_tunnel_fail_streak = 0
                        else:
                            public_tunnel_fail_streak += 1
                            logger.warning(
                                "Public tunnel %s khong phan hoi /healthz (%d/%d).",
                                active_tunnel_url,
                                public_tunnel_fail_streak,
                                PUBLIC_TUNNEL_MAX_CONSECUTIVE_FAILS,
                            )
                            if public_tunnel_fail_streak >= PUBLIC_TUNNEL_MAX_CONSECUTIVE_FAILS:
                                _restart_tunnel(
                                    f"Public tunnel {active_tunnel_url} mat ket noi {public_tunnel_fail_streak} lan lien tiep -> dang mo lai tunnel moi..."
                                )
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
    finally:
        release_lockfile(lock_file)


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
