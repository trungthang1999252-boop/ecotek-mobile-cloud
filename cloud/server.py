"""FastAPI HTTP server hosting the standalone EcoTek Cloud Mobile PWA and APIs."""

from __future__ import annotations

import asyncio
import base64
import contextvars
import hashlib
import hmac
import importlib
import json
import os
import subprocess
import threading
import time
import urllib.parse
import zlib
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

import cloud.cloud_ui as cloud_ui_mod
from cloud.ocr_worker import scan_image_bytes_subprocess
from cloud.session_manager import CloudSessionManager
from src.course_links import normalize_course_url
from src.mobile_server import COOKIE_NAME, generate_app_icon_png

_NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
}


def _compute_ui_version() -> str:
    try:
        sample = cloud_ui_mod.render_cloud_html("__ver__", app_version="0")
        return hashlib.sha256(sample.encode("utf-8")).hexdigest()[:8]
    except Exception:
        return "cloud001"


def _is_https_request(request: Request) -> bool:
    xfp = (request.headers.get("x-forwarded-proto") or "").split(",")[0].strip().lower()
    return xfp == "https" or request.url.scheme == "https"


def _set_auth_cookie(response: Response, token: str, is_https: bool = False) -> None:
    q_tok = urllib.parse.quote(token, safe="")
    response.set_cookie(
        key=COOKIE_NAME,
        value=q_tok,
        max_age=31536000,
        path="/",
        httponly=True,
        secure=bool(is_https),
        samesite="none" if is_https else "lax",
    )


async def _read_json_body_limited(
    request: Request, max_bytes: int
) -> tuple[dict[str, Any], bool]:
    cl_raw = (request.headers.get("content-length") or "").strip()
    if cl_raw:
        try:
            if int(cl_raw) > max_bytes:
                return ({}, True)
        except ValueError:
            pass
    try:
        buf = bytearray()
        async for chunk in request.stream():
            if not chunk:
                continue
            buf.extend(chunk)
            if len(buf) > max_bytes:
                return ({}, True)
        if not buf:
            return ({}, False)
        parsed = json.loads(buf.decode("utf-8"))
        return (parsed if isinstance(parsed, dict) else {}, False)
    except Exception:
        return ({}, False)


async def _read_json_body(request: Request) -> dict[str, Any]:
    data, too_large = await _read_json_body_limited(request, 2 * 1024 * 1024)
    return {} if too_large else data


def _run_safe_git_pull(repo_root: Path) -> dict[str, Any]:
    """Run a fast-forward-only git pull from gitlab (fallback origin) without prompting."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}

    def _rev() -> str:
        try:
            r = subprocess.run(
                ["git", "rev-parse", "--short", "HEAD"],
                cwd=str(repo_root),
                env=env,
                timeout=5,
                capture_output=True,
                text=True,
                check=False,
            )
            return r.stdout.strip() if r.returncode == 0 else ""
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
            return ""

    before_head = _rev()
    last_err = ""
    pulled_remote = ""
    ok = False
    for remote in ("gitlab", "origin"):
        try:
            res = subprocess.run(
                ["git", "pull", "--ff-only", remote, "main"],
                cwd=str(repo_root),
                env=env,
                timeout=15,
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0:
                ok = True
                pulled_remote = remote
                break
            last_err = (res.stderr or res.stdout or "").strip()[:240]
        except (FileNotFoundError, subprocess.TimeoutExpired, OSError) as exc:
            last_err = str(exc)[:240]
            break

    after_head = _rev()
    changed = bool(before_head and after_head and before_head != after_head)
    return {
        "attempted": True,
        "ok": ok,
        "remote": pulled_remote,
        "before": before_head,
        "after": after_head,
        "changed": changed,
        "note": "" if ok else last_err,
    }


def _has_newer_code_on_disk(repo_root: Path, started_at: float) -> bool:
    for rel in ("cloud/cloud_ui.py", "cloud/server.py", "cloud/session_manager.py"):
        fp = repo_root / rel
        try:
            if fp.is_file() and fp.stat().st_mtime > started_at + 1.0:
                return True
        except OSError:
            pass
    return False


def create_app(
    data_dir: Path | str | None = None,
    access_token: str | None = None,
    manager: Any = None,
) -> FastAPI:
    """Create the standalone EcoTek Cloud FastAPI application."""
    resolved_dir = Path(
        data_dir or os.environ.get("ECOTEK_DATA_DIR", "cloud_data")
    ).resolve()
    env_tok = os.environ.get("ECOTEK_ACCESS_TOKEN", "").strip()
    sync_secret_arg = (
        str(access_token).strip()
        if access_token is not None and str(access_token).strip()
        else env_tok
    ) or None
    mgr = (
        manager
        if manager is not None
        else CloudSessionManager(resolved_dir, sync_secret=sync_secret_arg)
    )

    active_token = (
        str(access_token).strip()
        if access_token is not None and str(access_token).strip()
        else (env_tok or mgr.store.mobile_token)
    )

    server_started_at = time.time()
    state_meta = {
        "token": active_token,
        "ui_version": _compute_ui_version(),
        "icon_192": generate_app_icon_png(192),
        "icon_512": generate_app_icon_png(512),
    }

    def _is_valid_token(candidate: str) -> bool:
        expected = state_meta["token"]
        if not expected or not candidate:
            return False
        return hmac.compare_digest(str(candidate), expected)

    def _extract_token(request: Request) -> tuple[str, bool]:
        q_tok = (request.query_params.get("token") or "").strip()
        if q_tok:
            return (q_tok, True)
        hdr = (request.headers.get("X-Auth-Token") or "").strip()
        if hdr:
            return (hdr, False)
        cookie_val = (request.cookies.get(COOKIE_NAME) or "").strip()
        if cookie_val:
            return (urllib.parse.unquote(cookie_val), False)
        return ("", False)

    _https_ctx: contextvars.ContextVar[bool] = contextvars.ContextVar(
        "ecotek_https_req", default=False
    )

    def _check_auth(request: Request) -> tuple[bool, Optional[str]]:
        _https_ctx.set(_is_https_request(request))
        cand, from_query = _extract_token(request)
        if not _is_valid_token(cand):
            return (False, None)
        return (True, cand if from_query else None)

    def _json(
        payload: dict[str, Any],
        status_code: int = 200,
        cookie_tok: Optional[str] = None,
    ) -> JSONResponse:
        resp = JSONResponse(
            content=payload,
            status_code=status_code,
            headers=_NO_STORE_HEADERS,
        )
        if cookie_tok is not None:
            _set_auth_cookie(resp, cookie_tok, is_https=_https_ctx.get())
        return resp

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if hasattr(mgr, "start"):
            await mgr.start()
        try:
            yield
        finally:
            if hasattr(mgr, "stop"):
                await mgr.stop()

    app = FastAPI(title="EcoTek Cloud Mobile Studio", lifespan=lifespan)
    app.state.manager = mgr
    app.state.access_token = active_token
    ocr_lock = asyncio.Lock()

    @app.api_route("/healthz", methods=["GET", "HEAD"])
    async def healthz(request: Request) -> Response:
        if hasattr(mgr, "check_health"):
            payload = mgr.check_health()
            code = 200 if payload.get("ok", True) else 503
            if request.method == "HEAD":
                return Response(status_code=code, headers=_NO_STORE_HEADERS)
            return JSONResponse(payload, status_code=code, headers=_NO_STORE_HEADERS)
        if request.method == "HEAD":
            return Response(status_code=200, headers=_NO_STORE_HEADERS)
        if (
            hasattr(mgr, "open_tab_count")
            and hasattr(mgr, "max_open_tabs")
            and hasattr(mgr, "_started_mono")
        ):
            open_tabs = int(mgr.open_tab_count())
            max_open_tabs = int(mgr.max_open_tabs)
            uptime_sec = max(0, int(time.monotonic() - float(mgr._started_mono)))
        else:
            st = mgr.build_state() if hasattr(mgr, "build_state") else {}
            si = st.get("server_info") or {}
            open_tabs = int(si.get("open_tabs", 0))
            max_open_tabs = int(si.get("max_open_tabs", 4))
            uptime_sec = int(si.get("uptime_sec", 0))
        return JSONResponse(
            {
                "ok": True,
                "open_tabs": open_tabs,
                "max_open_tabs": max_open_tabs,
                "uptime_sec": uptime_sec,
            },
            headers=_NO_STORE_HEADERS,
        )

    @app.get("/robots.txt")
    async def robots() -> Response:
        return Response("User-agent: *\nDisallow: /\n", media_type="text/plain")

    @app.get("/icon-192.png")
    async def icon_192() -> Response:
        return Response(
            content=state_meta["icon_192"],
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.get("/icon-512.png")
    async def icon_512() -> Response:
        return Response(
            content=state_meta["icon_512"],
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=86400"},
        )

    @app.post("/api/auth/login")
    async def auth_login(request: Request) -> Response:
        is_https = _is_https_request(request)
        _https_ctx.set(is_https)
        ct = (request.headers.get("content-type") or "").lower()
        raw = await request.body()
        token_val = ""
        is_json = "application/json" in ct
        if is_json:
            try:
                obj = json.loads(raw.decode("utf-8"))
                token_val = str(obj.get("token") or "").strip()
            except Exception:
                token_val = ""
        else:
            qs = urllib.parse.parse_qs(raw.decode("utf-8", errors="ignore"))
            vals = qs.get("token")
            token_val = str(vals[0]).strip() if vals else ""

        if not _is_valid_token(token_val):
            if is_json:
                return _json({"ok": False, "error": "unauthorized"}, status_code=401)
            return HTMLResponse(
                cloud_ui_mod.render_login_html("Mã truy cập không đúng."),
                status_code=401,
                headers=_NO_STORE_HEADERS,
            )

        if is_json:
            return _json({"ok": True}, status_code=200, cookie_tok=token_val)
        q_tok = urllib.parse.quote(token_val, safe="")
        resp = RedirectResponse(url=f"/?token={q_tok}", status_code=303)
        _set_auth_cookie(resp, token_val, is_https=is_https)
        return resp

    @app.post("/api/auth/logout")
    async def auth_logout(request: Request) -> JSONResponse:
        is_https = _is_https_request(request)
        resp = JSONResponse({"ok": True}, headers=_NO_STORE_HEADERS)
        resp.delete_cookie(
            COOKIE_NAME,
            path="/",
            secure=bool(is_https),
            samesite="none" if is_https else "lax",
        )
        return resp

    @app.api_route("/", methods=["GET", "HEAD"])
    async def root(request: Request) -> Response:
        if request.method == "HEAD":
            return Response(status_code=200, headers=_NO_STORE_HEADERS)
        ok, cookie_tok = _check_auth(request)
        if not ok:
            supplied_bad = bool((request.query_params.get("token") or "").strip())
            msg = "Mã truy cập không hợp lệ hoặc đã hết hạn." if supplied_bad else ""
            return HTMLResponse(
                cloud_ui_mod.render_login_html(msg),
                status_code=401 if supplied_bad else 200,
                headers=_NO_STORE_HEADERS,
            )
        if getattr(mgr, "_standby_mode", False) and hasattr(
            mgr, "schedule_auto_takeover_if_standby"
        ):
            mgr.schedule_auto_takeover_if_standby()
        html_str = cloud_ui_mod.render_cloud_html(
            state_meta["token"], app_version=state_meta["ui_version"]
        )
        resp = HTMLResponse(html_str, status_code=200, headers=_NO_STORE_HEADERS)
        if cookie_tok is not None:
            _set_auth_cookie(resp, cookie_tok, is_https=_https_ctx.get())
        return resp

    @app.get("/manifest.json")
    async def manifest(request: Request) -> Response:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        q_tok = urllib.parse.quote(state_meta["token"], safe="")
        data = {
            "name": "EcoTek Cloud Multi-Session",
            "short_name": "EcoTek Cloud",
            "description": "App học đa tài khoản EcoTek độc lập 24/7 trên Cloud.",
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
        return _json(data, cookie_tok=cookie_tok)

    @app.get("/api/version")
    async def api_version(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        return _json(
            {"ok": True, "ui_version": state_meta["ui_version"]},
            cookie_tok=cookie_tok,
        )

    @app.get("/api/state")
    async def api_state(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if getattr(mgr, "_standby_mode", False) and hasattr(
            mgr, "schedule_auto_takeover_if_standby"
        ):
            mgr.schedule_auto_takeover_if_standby()
        state = dict(mgr.build_state() or {})
        state["ui_version"] = state_meta["ui_version"]
        return _json(state, cookie_tok=cookie_tok)

    @app.get("/api/frame/{acc_id}")
    async def api_frame(request: Request, acc_id: str) -> Response:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        try:
            max_w = int(request.query_params.get("w") or 0)
        except ValueError:
            max_w = 0
        try:
            quality = int(request.query_params.get("q") or 75)
        except ValueError:
            quality = 75
        data, err = await mgr.capture_frame(acc_id, max_w=max_w, quality=quality)
        if not data:
            status = 404 if err == "account_not_found" else 503
            return _json({"error": err or "no_frame"}, status_code=status)
        crc = zlib.crc32(data) & 0xFFFFFFFF
        etag = f'"{crc:08x}-{len(data)}"'
        inm = (request.headers.get("if-none-match") or "").strip()
        if inm == etag:
            resp = Response(
                status_code=304,
                headers={**_NO_STORE_HEADERS, "ETag": etag},
            )
            if cookie_tok is not None:
                _set_auth_cookie(resp, cookie_tok, is_https=_https_ctx.get())
            return resp
        resp = Response(
            content=data,
            media_type="image/jpeg",
            headers={**_NO_STORE_HEADERS, "ETag": etag},
        )
        if cookie_tok is not None:
            _set_auth_cookie(resp, cookie_tok, is_https=_https_ctx.get())
        return resp

    @app.post("/api/activate")
    async def api_activate(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        acc_id = str(body.get("account_id") or "")
        raw_wake = body.get("wake")
        wake = True if raw_wake is None else bool(raw_wake)
        try:
            success, err = await mgr.activate_account(acc_id, wake=wake)
        except TypeError:
            success, err = await mgr.activate_account(acc_id)
        if not success:
            code = 404 if err == "account_not_found" else (429 if err in ("max_tabs_reached", "low_ram") else 500)
            return _json({"ok": False, "error": err}, status_code=code, cookie_tok=cookie_tok)
        return _json({"ok": True}, cookie_tok=cookie_tok)

    @app.post("/api/navigate")
    async def api_navigate(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        success = await mgr.navigate_account(
            str(body.get("account_id") or ""),
            str(body.get("action") or ""),
            str(body.get("url") or ""),
        )
        return _json({"ok": bool(success)}, status_code=200 if success else 400, cookie_tok=cookie_tok)

    @app.post("/api/tap")
    async def api_tap(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        try:
            nx = float(body.get("nx"))
            ny = float(body.get("ny"))
        except (TypeError, ValueError):
            return _json({"error": "invalid_coords"}, status_code=400)
        success = await mgr.dispatch_tap(str(body.get("account_id") or ""), nx, ny)
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/scroll")
    async def api_scroll(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        try:
            nx = float(body.get("nx", 0.5))
            ny = float(body.get("ny", 0.5))
            delta_y = float(body.get("delta_y", 300.0))
        except (TypeError, ValueError):
            return _json({"error": "invalid_scroll"}, status_code=400)
        success = await mgr.dispatch_scroll(str(body.get("account_id") or ""), nx, ny, delta_y)
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/text")
    async def api_text(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        text = str(body.get("text") or "")
        if not text:
            return _json({"error": "empty_text"}, status_code=400)
        success = await mgr.dispatch_text(str(body.get("account_id") or ""), text)
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/key")
    async def api_key(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        success = await mgr.dispatch_key(
            str(body.get("account_id") or ""), str(body.get("key") or "")
        )
        return _json({"ok": bool(success)}, status_code=200 if success else 400, cookie_tok=cookie_tok)

    @app.post("/api/zoom")
    async def api_zoom(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        try:
            delta = max(-0.5, min(0.5, float(body.get("delta", 0.0))))
        except (TypeError, ValueError):
            return _json({"error": "invalid_zoom"}, status_code=400)
        success = await mgr.zoom_account(str(body.get("account_id") or ""), delta)
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/mute")
    async def api_mute(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        success = await mgr.mute_account(
            str(body.get("account_id") or ""), str(body.get("mode") or "toggle")
        )
        return _json({"ok": bool(success)}, status_code=200 if success else 400, cookie_tok=cookie_tok)

    @app.post("/api/preload_all")
    async def api_preload_all(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        res = await mgr.preload_all()
        return _json(res, cookie_tok=cookie_tok)

    @app.post("/api/reset_timer")
    async def api_reset_timer(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        success = await mgr.reset_timer(str(body.get("account_id") or ""))
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/reset_all_timers")
    async def api_reset_all_timers(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        success = await mgr.reset_all_timers()
        return _json({"ok": bool(success)}, status_code=200 if success else 500, cookie_tok=cookie_tok)

    @app.post("/api/reminder")
    async def api_reminder(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        try:
            minutes = int(body.get("minutes"))
        except (TypeError, ValueError):
            return _json({"error": "invalid_minutes"}, status_code=400)
        success = bool(mgr.set_reminder_minutes(minutes))
        return _json(
            {"ok": True, "reminder_minutes": minutes} if success else {"error": "invalid_minutes"},
            status_code=200 if success else 400,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/auto_sort")
    async def api_auto_sort(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        enabled = bool(body.get("enabled", True))
        success = bool(mgr.set_auto_sort(enabled))
        return _json(
            {"ok": True, "auto_sort_by_timer": enabled} if success else {"error": "failed"},
            status_code=200 if success else 400,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/auto_rotate")
    async def api_auto_rotate(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        action = str(body.get("action") or "").strip().lower()
        step_res: dict[str, Any] = {}
        if action == "start":
            rot = await mgr.start_auto_rotation_now()
        elif action == "stop":
            rot = mgr.stop_auto_rotation()
        elif action == "step":
            step_res = await mgr.run_auto_rotation_step()
            rot = mgr.get_rotation_state()
        else:
            enabled_arg = body["enabled"] if "enabled" in body else None
            next_arg = body["auto_next_lesson"] if "auto_next_lesson" in body else None
            course_arg = body["auto_next_course"] if "auto_next_course" in body else None
            strat_arg = body["strategy"] if "strategy" in body else None
            if (
                enabled_arg is None
                and next_arg is None
                and course_arg is None
                and strat_arg is None
            ):
                enabled_arg = True
            try:
                rot = mgr.set_auto_rotate(
                    enabled=bool(enabled_arg) if enabled_arg is not None else None,
                    auto_next_lesson=bool(next_arg) if next_arg is not None else None,
                    auto_next_course=bool(course_arg) if course_arg is not None else None,
                    strategy=str(strat_arg) if strat_arg is not None else None,
                )
            except TypeError:
                rot = mgr.set_auto_rotate(
                    enabled=bool(enabled_arg) if enabled_arg is not None else None,
                    auto_next_lesson=bool(next_arg) if next_arg is not None else None,
                    auto_next_course=bool(course_arg) if course_arg is not None else None,
                )
        payload: dict[str, Any] = {"ok": True, "auto_rotate": rot}
        if step_res:
            payload["step"] = step_res
        return _json(payload, cookie_tok=cookie_tok)

    @app.post("/api/rotation/restore")
    async def api_rotation_restore(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        checkpoint = body.get("checkpoint")
        if not isinstance(checkpoint, dict):
            return _json({"ok": False, "error": "invalid_checkpoint"}, status_code=400, cookie_tok=cookie_tok)
        resume_now = bool(body.get("resume_now", True))
        if not hasattr(mgr, "restore_learning_checkpoint"):
            return _json({"ok": False, "error": "unsupported"}, status_code=400, cookie_tok=cookie_tok)
        cp_res = mgr.restore_learning_checkpoint(checkpoint, resume_after_login=resume_now)
        if resume_now and not getattr(mgr, "_batch_login_queue", None) and cp_res.get("queued_count", 0) > 0:
            await mgr.run_auto_rotation_step()
        return _json({"ok": True, "restored": cp_res, "auto_rotate": mgr.get_rotation_state()}, cookie_tok=cookie_tok)

    @app.post("/api/rotation/reset_progress")
    async def api_rotation_reset_progress(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        res = mgr.reset_learning_progress() if hasattr(mgr, "reset_learning_progress") else {"ok": True}
        return _json(res, cookie_tok=cookie_tok)

    @app.post("/api/rotation/quick_update")
    async def api_rotation_quick_update(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        if not hasattr(mgr, "quick_update_progress"):
            return _json({"ok": False, "error": "unsupported"}, status_code=400, cookie_tok=cookie_tok)
        res = await mgr.quick_update_progress(
            completed_account_ids=body.get("completed_account_ids") if isinstance(body.get("completed_account_ids"), list) else None,
            uncompleted_account_ids=body.get("uncompleted_account_ids") if isinstance(body.get("uncompleted_account_ids"), list) else None,
            completed_course_urls=body.get("completed_course_urls") if isinstance(body.get("completed_course_urls"), list) else None,
            uncompleted_course_urls=body.get("uncompleted_course_urls") if isinstance(body.get("uncompleted_course_urls"), list) else None,
            run_rotation_now=bool(body.get("run_rotation_now", True)),
        )
        return _json(res, cookie_tok=cookie_tok)

    @app.post("/api/auto_resume")
    async def api_auto_resume(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        res = await mgr.auto_resume_if_needed() if hasattr(mgr, "auto_resume_if_needed") else {"ok": True, "action": "unsupported"}
        return _json(res, cookie_tok=cookie_tok)

    @app.post("/api/lesson_switch")
    async def api_lesson_switch(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        acc_id = str(body.get("account_id") or "").strip()
        direction = str(body.get("direction") or "").strip().lower()
        if direction not in ("next", "prev"):
            return _json({"ok": False, "error": "invalid_direction"}, status_code=400, cookie_tok=cookie_tok)
        apply_all = bool(body.get("apply_all", False)) or (
            not acc_id or acc_id.lower() == "all"
        )
        try:
            raw_res = await mgr.switch_lesson(acc_id, direction, apply_all=apply_all)
        except TypeError:
            raw_res = await mgr.switch_lesson(acc_id, direction)
        if isinstance(raw_res, dict):
            clicked = bool(raw_res.get("clicked", raw_res.get("ok", False)))
            reason = str(raw_res.get("reason") or ("ok" if clicked else "unknown"))
            label = str(raw_res.get("label") or "")
            out_dir = str(raw_res.get("direction") or direction)
            out_apply_all = bool(raw_res.get("apply_all", apply_all))
            default_open = 0 if reason in ("no_open_accounts", "account_not_found") else 1
            open_count = int(raw_res.get("open_count", default_open))
            total_count = int(raw_res.get("total_count", open_count))
            background_slept_count = int(raw_res.get("background_slept_count", 0))
            deep_slept_count = int(raw_res.get("deep_slept_count", 0))
            waiting_slot_count = int(raw_res.get("waiting_slot_count", 0))
            max_open_tabs = int(
                raw_res.get("max_open_tabs", getattr(mgr, "max_open_tabs", 0))
            )
            auto_rotate_active = bool(raw_res.get("auto_rotate_active", False))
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
            total_count = 1
            background_slept_count = 0
            deep_slept_count = 0
            waiting_slot_count = 0
            max_open_tabs = int(getattr(mgr, "max_open_tabs", 0))
            auto_rotate_active = False
            switched_count = 1 if clicked else 0
            skipped_count = 0 if clicked else 1
        status_code = 404 if reason == "account_not_found" else 200
        return _json(
            {
                "ok": clicked,
                "clicked": clicked,
                "reason": reason,
                "label": label,
                "direction": out_dir,
                "apply_all": out_apply_all,
                "switched_count": switched_count,
                "open_count": open_count,
                "total_count": total_count,
                "background_slept_count": background_slept_count,
                "deep_slept_count": deep_slept_count,
                "waiting_slot_count": waiting_slot_count,
                "max_open_tabs": max_open_tabs,
                "auto_rotate_active": auto_rotate_active,
                "skipped_count": skipped_count,
            },
            status_code=status_code,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/courses/refresh")
    async def api_courses_refresh(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        target_id = str(body.get("account_id") or "").strip() or "all"
        res = await mgr.refresh_courses(target_id)
        if isinstance(res, dict):
            ok_flag = bool(res.get("ok", True))
            err_code = str(res.get("error") or "")
            status_code = (
                404
                if err_code == "account_not_found"
                else (200 if ok_flag else 400)
            )
            return _json(res, status_code=status_code, cookie_tok=cookie_tok)
        return _json({"ok": bool(res)}, cookie_tok=cookie_tok)

    @app.post("/api/courses/select")
    async def api_courses_select(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        acc_id = str(body.get("account_id") or "")
        clean_url = normalize_course_url(str(body.get("url") or ""))
        if not clean_url:
            return _json(
                {"ok": False, "error": "invalid_course_url"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        title = str(body.get("title") or "")
        apply_all = bool(body.get("apply_all", False)) or (
            acc_id.strip().lower() == "all"
        )
        raw_enter_first = body.get("enter_first_lesson", True)
        enter_first = True if raw_enter_first is None else bool(raw_enter_first)
        if not enter_first:
            res = await mgr.select_course(
                acc_id, clean_url, title, apply_all, enter_first_lesson=False
            )
        else:
            res = await mgr.select_course(acc_id, clean_url, title, apply_all)
        if isinstance(res, dict):
            ok_flag = bool(res.get("ok", False))
            err_code = str(res.get("error") or "")
            status_code = (
                404
                if err_code == "account_not_found"
                else (
                    429
                    if err_code in ("max_tabs_reached", "low_ram")
                    else (200 if ok_flag else 400)
                )
            )
            return _json(res, status_code=status_code, cookie_tok=cookie_tok)
        return _json(
            {"ok": bool(res), "url": clean_url},
            status_code=200 if res else 400,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/courses/lessons")
    async def api_courses_lessons(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        acc_id = str(body.get("account_id") or "").strip() or "all"
        clean_url = normalize_course_url(str(body.get("course_url") or body.get("url") or ""))
        if not clean_url:
            return _json(
                {"ok": False, "error": "invalid_course_url", "lessons": []},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.fetch_course_lessons(acc_id, clean_url)
        if isinstance(res, dict):
            ok_flag = bool(res.get("ok", False))
            err_code = str(res.get("error") or "")
            status_code = (
                404
                if err_code == "account_not_found"
                else (
                    429
                    if err_code in ("max_tabs_reached", "low_ram")
                    else (200 if ok_flag else 400)
                )
            )
            return _json(res, status_code=status_code, cookie_tok=cookie_tok)
        return _json({"ok": False, "lessons": []}, status_code=400, cookie_tok=cookie_tok)

    @app.post("/api/courses/sync_progress")
    async def api_courses_sync_progress(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        acc_id = str(body.get("account_id") or "").strip() or "all"
        if acc_id.lower() == "all":
            if not hasattr(mgr, "start_sync_all_students_progress"):
                return _json({"ok": False, "error": "unsupported"}, status_code=400, cookie_tok=cookie_tok)
            res = mgr.start_sync_all_students_progress("all")
            return _json(res, cookie_tok=cookie_tok)
        if not hasattr(mgr, "sync_student_course_progress"):
            return _json({"ok": False, "error": "unsupported"}, status_code=400, cookie_tok=cookie_tok)
        res = await mgr.sync_student_course_progress(acc_id)
        code = 404 if res.get("error") == "account_not_found" else (200 if res.get("ok") else 400)
        return _json(res, status_code=code, cookie_tok=cookie_tok)

    @app.get("/api/courses/progress_matrix")
    async def api_courses_progress_matrix(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if not hasattr(mgr, "get_progress_matrix"):
            return _json({"ok": True, "progress_sync": {}, "students": []}, cookie_tok=cookie_tok)
        return _json(mgr.get_progress_matrix(), cookie_tok=cookie_tok)

    @app.api_route("/api/update_app", methods=["GET", "POST"])
    async def api_update_app(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        prev = state_meta["ui_version"]
        body = await _read_json_body(request) if request.method == "POST" else {}
        pull = bool(body.get("pull", False))
        force_restart = bool(body.get("force_restart", False))
        repo_root = Path(__file__).resolve().parent.parent
        data_dir_path = Path(
            getattr(getattr(mgr, "store", None), "data_dir", resolved_dir)
        )
        is_supervised_pc = (
            os.environ.get("ECOTEK_SUPERVISED_PC", "").strip() == "1"
            or (data_dir_path / "pc_server.lock").is_file()
        )
        pull_res: dict[str, Any] = {
            "attempted": False,
            "ok": True,
            "changed": False,
        }
        if pull and is_supervised_pc and (repo_root / ".git").exists():
            pull_res = await asyncio.to_thread(_run_safe_git_pull, repo_root)
        try:
            importlib.invalidate_caches()
            importlib.reload(cloud_ui_mod)
        except Exception:
            pass
        new_ver = _compute_ui_version()
        state_meta["ui_version"] = new_ver
        ui_changed = new_ver != prev
        code_changed = bool(pull_res.get("changed")) or _has_newer_code_on_disk(
            repo_root, server_started_at
        )
        should_restart = bool(is_supervised_pc and (code_changed or force_restart))
        if should_restart:
            if hasattr(mgr, "_save_rotation_state"):
                try:
                    mgr._save_rotation_state()
                except Exception:
                    pass
            timer = threading.Timer(1.2, os._exit, args=(0,))
            timer.daemon = True
            timer.start()
        return _json(
            {
                "ok": True,
                "ui_version": new_ver,
                "restarting": should_restart,
                "updated": bool(ui_changed or code_changed),
                "supervised_pc": is_supervised_pc,
                "git_pull": pull_res,
            },
            cookie_tok=cookie_tok,
        )

    # ------------------------------------------------------------------
    # Standalone Account CRUD & Batch CCCD Endpoints
    # ------------------------------------------------------------------
    @app.post("/api/accounts")
    async def api_add_account(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        item = mgr.add_account(
            str(body.get("name") or ""), str(body.get("note") or "")
        )
        auto_queued: list[str] = []
        if (
            bool(body.get("auto_login", False))
            and len(item.effective_cccd) == 12
            and hasattr(mgr, "queue_auto_login_accounts")
        ):
            auto_queued = mgr.queue_auto_login_accounts([item.id], auto_start_learning=True)
        return _json(
            {
                "ok": True,
                "account": {"id": item.id, "name": item.name, "note": item.note, "cccd": item.effective_cccd},
                "queued_login_ids": auto_queued,
            },
            cookie_tok=cookie_tok,
        )

    @app.post("/api/accounts/batch")
    async def api_add_accounts_batch(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        raw_lines = body.get("lines")
        if isinstance(raw_lines, str):
            lines = raw_lines.splitlines()
        elif isinstance(raw_lines, list):
            lines = [str(x) for x in raw_lines]
        else:
            lines = []
        created = mgr.add_accounts_batch(lines)
        auto_queued: list[str] = []
        if (
            bool(body.get("auto_login", False))
            and created
            and hasattr(mgr, "queue_auto_login_accounts")
        ):
            auto_queued = mgr.queue_auto_login_accounts(
                [a.id for a in created if len(a.effective_cccd) == 12],
                auto_start_learning=True,
            )
        return _json(
            {"ok": True, "added_count": len(created), "queued_login_ids": auto_queued},
            cookie_tok=cookie_tok,
        )

    @app.post("/api/accounts/sleep_idle")
    async def api_sleep_idle(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        mode = str(body.get("mode") or "auto").strip().lower()
        if mode not in ("auto", "background", "deep"):
            return _json({"error": "invalid_sleep_mode"}, status_code=400, cookie_tok=cookie_tok)
        try:
            res = await mgr.sleep_idle_accounts(mode=mode)
        except TypeError:
            res = await mgr.sleep_idle_accounts()
        if isinstance(res, dict):
            slept_count = int(res.get("slept_count", 0))
            bg_count = int(res.get("background_count", 0))
            deep_count = int(res.get("deep_count", 0))
        else:
            slept_count = int(res or 0)
            bg_count = 0
            deep_count = slept_count
        return _json(
            {
                "ok": True,
                "slept_count": slept_count,
                "background_count": bg_count,
                "deep_count": deep_count,
            },
            cookie_tok=cookie_tok,
        )

    @app.put("/api/accounts/{acc_id}")
    async def api_update_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        item = mgr.update_account(
            acc_id, str(body.get("name") or ""), str(body.get("note") or "")
        )
        if item is None:
            return _json({"error": "account_not_found"}, status_code=404)
        return _json(
            {"ok": True, "account": {"id": item.id, "name": item.name, "note": item.note, "cccd": item.effective_cccd}},
            cookie_tok=cookie_tok,
        )

    @app.delete("/api/accounts/{acc_id}")
    async def api_delete_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        success = await mgr.delete_account(acc_id)
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/accounts/{acc_id}/move")
    async def api_move_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        try:
            delta = int(body.get("delta", 0))
        except (TypeError, ValueError):
            return _json({"error": "invalid_delta"}, status_code=400)
        success = bool(mgr.move_account(acc_id, delta))
        return _json({"ok": success}, cookie_tok=cookie_tok)

    @app.post("/api/accounts/{acc_id}/login")
    async def api_login_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        success, login_status = await mgr.login_account(acc_id, str(body.get("cccd") or ""))
        pane = getattr(mgr, "_panes", {}).get(acc_id)
        login_err = str(getattr(pane, "login_error", "") or "") if pane is not None else ""
        deep_slept = bool(
            pane is not None
            and login_status == "logged_in"
            and not pane.initialized
            and pane.state_file.exists()
        )
        return _json(
            {
                "ok": bool(success),
                "login_status": login_status,
                "login_error": login_err,
                "deep_slept": deep_slept,
            },
            status_code=200 if login_status != "account_not_found" else 404,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/accounts/{acc_id}/sleep")
    async def api_sleep_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        mode = str(body.get("mode") or "auto").strip().lower()
        if mode not in ("auto", "background", "deep"):
            return _json({"error": "invalid_sleep_mode"}, status_code=400, cookie_tok=cookie_tok)
        try:
            res = await mgr.sleep_account(acc_id, mode=mode)
        except TypeError:
            res = await mgr.sleep_account(acc_id)
        if isinstance(res, tuple):
            success = bool(res[0])
            sleep_mode = str(res[1] or "")
        else:
            success = bool(res)
            sleep_mode = "deep" if success else ""
        return _json(
            {"ok": success, "sleep_mode": sleep_mode},
            status_code=200 if success else 404,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/accounts/{acc_id}/wake")
    async def api_wake_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        success, err = await mgr.wake_account(acc_id)
        if not success:
            code = 404 if err == "account_not_found" else (429 if err in ("max_tabs_reached", "low_ram") else 500)
            return _json({"ok": False, "error": err}, status_code=code, cookie_tok=cookie_tok)
        return _json({"ok": True}, cookie_tok=cookie_tok)

    @app.post("/api/accounts/{acc_id}/logout")
    async def api_logout_account(request: Request, acc_id: str) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        success = await mgr.logout_account(acc_id)
        return _json({"ok": bool(success)}, status_code=200 if success else 404, cookie_tok=cookie_tok)

    @app.post("/api/sync/push")
    async def api_sync_push(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if not hasattr(mgr, "sync_remote_now"):
            return _json(
                {"ok": False, "error": "sync_not_supported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.sync_remote_now()
        if isinstance(res, dict) and res.get("ok"):
            return _json(res, status_code=200, cookie_tok=cookie_tok)
        reason = str((res or {}).get("reason") or (res or {}).get("error") or "sync_failed")
        status_code = 400 if reason == "disabled" else 503
        return _json(
            res if isinstance(res, dict) else {"ok": False, "error": reason},
            status_code=status_code,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/sync/handoff_standby")
    async def api_sync_handoff_standby(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if not hasattr(mgr, "enter_standby"):
            return _json(
                {"ok": False, "error": "standby_not_supported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.enter_standby()
        return _json(
            res if isinstance(res, dict) else {"ok": True},
            status_code=200,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/sync/takeover")
    async def api_sync_takeover(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if not hasattr(mgr, "takeover_from_remote"):
            return _json(
                {"ok": False, "error": "takeover_not_supported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.takeover_from_remote(force_pull=True, resume_work=True)
        return _json(
            res if isinstance(res, dict) else {"ok": True},
            status_code=200,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/sync/pull")
    async def api_sync_pull(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if not hasattr(mgr, "takeover_from_remote"):
            return _json(
                {"ok": False, "error": "pull_not_supported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.takeover_from_remote(force_pull=True, resume_work=False)
        return _json(
            res if isinstance(res, dict) else {"ok": True},
            status_code=200,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/rotation/prioritize")
    async def api_rotation_prioritize(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        acc_id = str(body.get("account_id") or "").strip()
        if not acc_id:
            return _json(
                {"ok": False, "error": "missing_account_id"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        if not hasattr(mgr, "prioritize_account"):
            return _json(
                {"ok": False, "error": "unsupported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.prioritize_account(
            acc_id, start_now=bool(body.get("start_now", False))
        )
        code = 200 if res.get("ok") else 404
        return _json(res, status_code=code, cookie_tok=cookie_tok)

    @app.post("/api/rotation/pinned")
    async def api_rotation_pinned(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        if not hasattr(mgr, "set_pinned_priority"):
            return _json(
                {"ok": False, "error": "unsupported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        raw_keys = body.get("keys")
        keys_list = (
            [str(x) for x in raw_keys if str(x or "").strip()]
            if isinstance(raw_keys, list)
            else []
        )
        secondary_keys_arg: Optional[list[str]] = None
        if "secondary_keys" in body:
            raw_sec = body.get("secondary_keys")
            secondary_keys_arg = (
                [str(x) for x in raw_sec if str(x or "").strip()]
                if isinstance(raw_sec, list)
                else []
            )
        exclusive = bool(body.get("exclusive", True))
        exclusive_mode = str(body.get("exclusive_mode") or "auto")
        daily_limit_hours = body.get("daily_limit_hours", 8)
        res = mgr.set_pinned_priority(
            keys=keys_list,
            exclusive=exclusive,
            daily_limit_hours=float(daily_limit_hours),
            exclusive_mode=exclusive_mode,
            secondary_keys=secondary_keys_arg,
        )
        return _json(res, status_code=200, cookie_tok=cookie_tok)

    @app.get("/api/activity")
    async def api_activity(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        try:
            limit = max(1, min(100, int(request.query_params.get("limit") or "50")))
        except ValueError:
            limit = 50
        kind = str(request.query_params.get("kind") or "").strip()
        events = (
            mgr.get_activity_log(limit=limit, kind=kind)
            if hasattr(mgr, "get_activity_log")
            else []
        )
        analytics = mgr.get_analytics() if hasattr(mgr, "get_analytics") else {}
        return _json(
            {"ok": True, "events": events, "analytics": analytics},
            cookie_tok=cookie_tok,
        )

    @app.get("/api/analytics")
    async def api_analytics(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        analytics = mgr.get_analytics() if hasattr(mgr, "get_analytics") else {}
        return _json({"ok": True, "analytics": analytics}, cookie_tok=cookie_tok)

    @app.get("/api/reports/progress.csv")
    async def api_reports_progress_csv(request: Request) -> Response:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        csv_text = (
            mgr.export_progress_csv()
            if hasattr(mgr, "export_progress_csv")
            else "\ufeffSTT,Họ tên\n"
        )
        resp = Response(
            content=csv_text.encode("utf-8"),
            media_type="text/csv; charset=utf-8",
            headers={
                **_NO_STORE_HEADERS,
                "Content-Disposition": 'attachment; filename="ecotek_progress.csv"',
            },
        )
        if cookie_tok is not None:
            _set_auth_cookie(resp, cookie_tok, is_https=_https_ctx.get())
        return resp

    @app.post("/api/maintenance/drain_ram")
    async def api_maintenance_drain_ram(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        if not hasattr(mgr, "request_manual_ram_drain"):
            return _json(
                {"ok": False, "error": "unsupported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await mgr.request_manual_ram_drain()
        return _json(res, cookie_tok=cookie_tok)

    @app.post("/api/alerts/test")
    async def api_alerts_test(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        notifier = getattr(mgr, "alerts", None)
        if notifier is None or not hasattr(notifier, "send_test"):
            return _json(
                {"ok": False, "error": "alerts_unsupported"},
                status_code=400,
                cookie_tok=cookie_tok,
            )
        res = await notifier.send_test()
        return _json(
            res,
            status_code=200 if res.get("ok") else 400,
            cookie_tok=cookie_tok,
        )

    @app.post("/api/cccd/scan")
    async def api_cccd_scan(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        try:
            max_ocr_mb = max(1, int(os.environ.get("ECOTEK_MAX_OCR_BODY_MB", "24") or "24"))
        except ValueError:
            max_ocr_mb = 24
        try:
            max_ocr_bytes = max(
                1024,
                int(
                    os.environ.get(
                        "ECOTEK_MAX_OCR_BODY_BYTES", str(max_ocr_mb * 1024 * 1024)
                    )
                ),
            )
        except ValueError:
            max_ocr_bytes = max_ocr_mb * 1024 * 1024
        body, too_large = await _read_json_body_limited(request, max_ocr_bytes)
        if too_large:
            return _json(
                {
                    "ok": False,
                    "error": "payload_too_large",
                    "message": "Tổng dung lượng ảnh gửi lên quá lớn. Hãy chia nhỏ số ảnh rồi quét lại.",
                },
                status_code=413,
                cookie_tok=cookie_tok,
            )
        raw_images = body.get("images") or []
        if not isinstance(raw_images, list) or not raw_images:
            return _json({"ok": False, "error": "missing_images"}, status_code=400)

        decoded: list[tuple[str, bytes]] = []
        for idx, item in enumerate(raw_images[:8], start=1):
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or f"cccd_{idx}.jpg")
            b64 = str(item.get("data_b64") or "").strip()
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            if not b64:
                continue
            try:
                raw_bytes = base64.b64decode(b64, validate=False)
            except Exception:
                continue
            if 0 < len(raw_bytes) <= 12 * 1024 * 1024:
                decoded.append((name, raw_bytes))

        if not decoded:
            return _json(
                {
                    "ok": False,
                    "error": "invalid_image_data",
                    "message": "Dữ liệu ảnh không hợp lệ hoặc quá dung lượng.",
                },
                status_code=400,
            )

        async with ocr_lock:
            is_low_mem = bool(getattr(mgr, "low_mem", False))
            prep: dict[str, Any] = {}
            if hasattr(mgr, "prepare_for_ocr"):
                prep = await mgr.prepare_for_ocr()
                if isinstance(prep, dict) and not prep.get("ok", True):
                    return _json(
                        {
                            "ok": False,
                            "error": str(prep.get("error") or "low_ram_for_ocr"),
                            "message": str(
                                prep.get("message")
                                or "RAM Cloud đang cao, hãy ngủ sâu bớt tab rồi thử lại."
                            ),
                            "slept_tabs_for_ram": int(prep.get("slept_tabs", 0)),
                            "entries": [],
                            "duplicates_removed": 0,
                            "warnings": [],
                            "engines_used": [],
                        },
                        status_code=503,
                        cookie_tok=cookie_tok,
                    )

            try:
                result = await scan_image_bytes_subprocess(
                    decoded, timeout=110.0, low_mem=is_low_mem
                )
            except TypeError:
                result = await scan_image_bytes_subprocess(decoded, timeout=110.0)
            if isinstance(prep, dict) and isinstance(result, dict):
                result["slept_tabs_for_ram"] = int(prep.get("slept_tabs", 0))
            return _json(
                result,
                status_code=200 if result.get("ok") else 500,
                cookie_tok=cookie_tok,
            )

    @app.post("/api/cccd/apply_login")
    async def api_cccd_apply_login(request: Request) -> JSONResponse:
        ok, cookie_tok = _check_auth(request)
        if not ok:
            return _json({"error": "unauthorized"}, status_code=401)
        body = await _read_json_body(request)
        raw_entries = body.get("entries") or []
        pairs: list[tuple[str, str]] = []
        for ent in raw_entries:
            if isinstance(ent, dict):
                pairs.append((str(ent.get("name") or ""), str(ent.get("cccd") or "")))
            elif isinstance(ent, (list, tuple)) and len(ent) >= 2:
                pairs.append((str(ent[0] or ""), str(ent[1] or "")))

        if not pairs:
            return _json({"ok": False, "error": "empty_entries"}, status_code=400)

        auto_login_flag = bool(body.get("auto_login", True))
        auto_start_learning = bool(body.get("auto_start_learning", False))
        try:
            res = await mgr.apply_cccd_batch(
                entries=pairs,
                remove_empty_placeholders=bool(body.get("remove_empty_placeholders", False)),
                move_to_front=bool(body.get("move_to_front", True)),
                auto_login=auto_login_flag,
                auto_start_learning=auto_start_learning,
            )
        except TypeError:
            res = await mgr.apply_cccd_batch(
                entries=pairs,
                remove_empty_placeholders=bool(body.get("remove_empty_placeholders", False)),
                move_to_front=bool(body.get("move_to_front", True)),
                auto_login=auto_login_flag,
            )
        checkpoint = body.get("checkpoint")
        cp_res: dict[str, Any] = {}
        if isinstance(checkpoint, dict) and checkpoint and hasattr(mgr, "restore_learning_checkpoint"):
            cp_res = mgr.restore_learning_checkpoint(
                checkpoint, resume_after_login=auto_login_flag
            )
            res["checkpoint_restored"] = cp_res
        if auto_login_flag and not res.get("queued_login_ids"):
            if cp_res.get("queued_count", 0) > 0:
                await mgr.run_auto_rotation_step()
            elif auto_start_learning and hasattr(mgr, "auto_pilot_start_if_idle"):
                res["autopilot"] = await mgr.auto_pilot_start_if_idle()
        return _json(res, cookie_tok=cookie_tok)

    return app
