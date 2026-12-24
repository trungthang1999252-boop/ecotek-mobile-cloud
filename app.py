"""Entry point for EcoTek LTX Multi-Session Studio."""

from __future__ import annotations

import argparse
import ctypes
import json
import logging
import shutil
import signal
import sys
import tempfile
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
_sigint_received = False


def _setup_logging(log_dir: Path, console: bool = True) -> None:
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "app.log"
    handlers: list[logging.Handler] = [
        logging.FileHandler(log_file, encoding="utf-8"),
    ]
    if console and sys.stdout is not None:
        handlers.append(logging.StreamHandler(sys.stdout))
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=handlers,
        force=True,
    )


def _enable_dpi_awareness() -> None:
    """Enable crisp Per-Monitor V2 DPI scaling with safe fallback."""
    try:
        # DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = -4
        ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        return
    except Exception:
        pass
    try:
        ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass


def _on_sigint(signum, frame) -> None:
    global _sigint_received
    _sigint_received = True


def _run_smoke_test() -> int:
    """Automated end-to-end WebView2 + Mobile Companion Server smoke test."""
    import threading
    import urllib.error
    import urllib.parse
    import urllib.request

    tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_smoke_"))
    _setup_logging(tmp_dir, console=True)
    logger = logging.getLogger("smoke_test")
    result: dict = {
        "ok": False,
        "init_success": [],
        "profile_paths": [],
        "distinct_profiles": False,
        "layouts_tested": [],
        "urls": [],
        "mobile_auth_401_ok": False,
        "mobile_state_ok": False,
        "mobile_manifest_ok": False,
        "mobile_frame_jpeg_ok": False,
        "frame_bytes": 0,
        "mobile_resized_jpeg_ok": False,
        "resized_frame_bytes": 0,
        "mobile_tap_ok": False,
        "mobile_scroll_ok": False,
        "mobile_preload_ok": False,
        "mobile_reminder_ok": False,
        "mobile_reset_all_ok": False,
        "mobile_update_app_ok": False,
        "mobile_auto_sort_ok": False,
        "mobile_state_nav_keys_ok": False,
        "mobile_lesson_switch_ok": False,
        "lesson_nav_controls_ok": False,
        "mobile_state_courses_keys_ok": False,
        "mobile_courses_refresh_ok": False,
        "mobile_courses_select_ok": False,
        "course_controls_ok": False,
        "quick_expand_ok": False,
        "no_quick_tab_bar_ok": False,
        "web_boost_toggle_ok": False,
        "pin_scroll_toggle_ok": False,
        "auto_sort_toggle_ok": False,
        "errors": [],
    }
    exit_code = 1

    from src.config_store import ConfigStore
    from src.main_window import MainForm
    from src.webview_env import ApartmentState, Thread, ThreadStart, WinForms

    store = ConfigStore(tmp_dir)
    # Keep 2 accounts, start in 2x1 so both panes initialize concurrently, ephemeral port.
    store.accounts = store.accounts[:2]
    store.active_account_id = store.accounts[0].id
    store.layout_mode = "2x1"
    store.mobile_enabled = True
    store.mobile_port = 0
    store.save()

    acc_ids = [a.id for a in store.accounts]
    state = {
        "ticks": 0,
        "stage": "wait_init",
        "layout_step": 0,
        "mobile_thread_started": False,
        "mobile_done": False,
    }

    def _verify_mobile_http(port: int, token: str, first_acc_id: str) -> None:
        base = f"http://127.0.0.1:{port}"
        q_tok = urllib.parse.quote(token, safe="")
        try:
            # 1. Missing token -> 401
            try:
                with urllib.request.urlopen(f"{base}/api/state", timeout=3):
                    result["errors"].append("Expected 401 without token")
            except urllib.error.HTTPError as exc:
                result["mobile_auth_401_ok"] = exc.code == 401
                exc.close()
            logger.info("smoke mobile 401=%s", result["mobile_auth_401_ok"])

            # 2. /api/state with token -> 200 (must include elapsed_mmss and lesson nav keys)
            with urllib.request.urlopen(f"{base}/api/state?token={q_tok}", timeout=5) as r:
                body = json.loads(r.read().decode("utf-8"))
                accs = body.get("accounts") or []
                result["mobile_state_ok"] = (
                    r.status == 200
                    and len(accs) == 2
                    and all("elapsed_mmss" in a for a in accs)
                )
                result["mobile_state_nav_keys_ok"] = bool(
                    accs
                    and all(
                        "can_next_lesson" in a and "can_prev_lesson" in a for a in accs
                    )
                )
                result["mobile_state_courses_keys_ok"] = bool(
                    accs
                    and all(
                        "courses" in a and "current_course_url" in a for a in accs
                    )
                )
            logger.info("smoke mobile state=%s", result["mobile_state_ok"])

            # 3. /manifest.json with token -> 200
            with urllib.request.urlopen(f"{base}/manifest.json?token={q_tok}", timeout=5) as r:
                mf = json.loads(r.read().decode("utf-8"))
                result["mobile_manifest_ok"] = (
                    r.status == 200 and mf.get("display") == "standalone"
                )
            logger.info("smoke mobile manifest=%s", result["mobile_manifest_ok"])

            # 4. /api/frame/<acc_id> -> valid JPEG (>1000 bytes)
            with urllib.request.urlopen(
                f"{base}/api/frame/{first_acc_id}?token={q_tok}", timeout=8
            ) as r:
                jpg = r.read()
                result["frame_bytes"] = len(jpg)
                result["mobile_frame_jpeg_ok"] = (
                    r.status == 200 and jpg[:3] == b"\xff\xd8\xff" and len(jpg) > 1000
                )
            logger.info("smoke mobile frame=%s bytes=%d", result["mobile_frame_jpeg_ok"], result["frame_bytes"])

            # 5. /api/tap -> 200 ok
            tap_req = urllib.request.Request(
                f"{base}/api/tap?token={q_tok}",
                data=json.dumps({"account_id": first_acc_id, "nx": 0.5, "ny": 0.5}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(tap_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_tap_ok"] = r.status == 200 and bool(resp.get("ok"))
            logger.info("smoke mobile tap=%s", result["mobile_tap_ok"])

            # 6. /api/scroll -> 200 ok
            scr_req = urllib.request.Request(
                f"{base}/api/scroll?token={q_tok}",
                data=json.dumps(
                    {"account_id": first_acc_id, "nx": 0.5, "ny": 0.5, "delta_y": 240}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(scr_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_scroll_ok"] = r.status == 200 and bool(resp.get("ok"))
            logger.info("smoke mobile scroll=%s", result["mobile_scroll_ok"])

            # 7. Resized JPEG frame (?w=480&q=60)
            with urllib.request.urlopen(
                f"{base}/api/frame/{first_acc_id}?w=480&q=60&token={q_tok}", timeout=8
            ) as r:
                rjpg = r.read()
                result["resized_frame_bytes"] = len(rjpg)
                result["mobile_resized_jpeg_ok"] = (
                    r.status == 200 and rjpg[:3] == b"\xff\xd8\xff" and len(rjpg) > 500
                )
            logger.info(
                "smoke mobile resized=%s bytes=%d",
                result["mobile_resized_jpeg_ok"],
                result["resized_frame_bytes"],
            )

            # 8. /api/preload_all -> 200 ok
            pre_req = urllib.request.Request(
                f"{base}/api/preload_all?token={q_tok}",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(pre_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_preload_ok"] = r.status == 200 and bool(resp.get("ok"))
            logger.info("smoke mobile preload=%s", result["mobile_preload_ok"])

            # 9. /api/reminder -> 200 ok
            rem_req = urllib.request.Request(
                f"{base}/api/reminder?token={q_tok}",
                data=json.dumps({"minutes": 3}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(rem_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_reminder_ok"] = r.status == 200 and bool(resp.get("ok"))
            logger.info("smoke mobile reminder=%s", result["mobile_reminder_ok"])

            # 10. /api/reset_all_timers -> 200 ok
            rst_req = urllib.request.Request(
                f"{base}/api/reset_all_timers?token={q_tok}",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(rst_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_reset_all_ok"] = r.status == 200 and bool(resp.get("ok"))
            logger.info("smoke mobile reset_all=%s", result["mobile_reset_all_ok"])

            # 11. /api/update_app -> 200 ok + non-empty ui_version
            upd_req = urllib.request.Request(
                f"{base}/api/update_app?token={q_tok}",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(upd_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_update_app_ok"] = (
                    r.status == 200
                    and bool(resp.get("ok"))
                    and bool(resp.get("ui_version"))
                )
            logger.info("smoke mobile update_app=%s", result["mobile_update_app_ok"])

            # 12. /api/auto_sort -> 200 ok
            sort_req = urllib.request.Request(
                f"{base}/api/auto_sort?token={q_tok}",
                data=json.dumps({"enabled": False}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(sort_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_auto_sort_ok"] = (
                    r.status == 200
                    and bool(resp.get("ok"))
                    and resp.get("auto_sort_by_timer") is False
                )
            logger.info("smoke mobile auto_sort=%s", result["mobile_auto_sort_ok"])

            # 13. /api/lesson_switch (single + batch apply_all) -> 200 + valid clicked/reason/apply_all fields
            lsw_req = urllib.request.Request(
                f"{base}/api/lesson_switch?token={q_tok}",
                data=json.dumps({"account_id": first_acc_id, "direction": "next"}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            single_lsw_ok = False
            with urllib.request.urlopen(lsw_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                single_lsw_ok = (
                    r.status == 200
                    and "clicked" in resp
                    and "reason" in resp
                )
            batch_lsw_req = urllib.request.Request(
                f"{base}/api/lesson_switch?token={q_tok}",
                data=json.dumps(
                    {"account_id": "all", "direction": "next", "apply_all": True}
                ).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            batch_lsw_ok = False
            with urllib.request.urlopen(batch_lsw_req, timeout=6) as r:
                resp = json.loads(r.read().decode("utf-8"))
                batch_lsw_ok = (
                    r.status == 200
                    and resp.get("apply_all") is True
                    and resp.get("open_count") == 2
                    and "switched_count" in resp
                )
            result["mobile_lesson_switch_ok"] = bool(single_lsw_ok and batch_lsw_ok)
            logger.info("smoke mobile lesson_switch=%s", result["mobile_lesson_switch_ok"])

            # 14. /api/courses/refresh + /api/courses/select
            cref_req = urllib.request.Request(
                f"{base}/api/courses/refresh?token={q_tok}",
                data=json.dumps({"account_id": first_acc_id}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(cref_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_courses_refresh_ok"] = r.status == 200 and bool(resp.get("ok"))

            bad_sel_ok = False
            try:
                bad_req = urllib.request.Request(
                    f"{base}/api/courses/select?token={q_tok}",
                    data=json.dumps({"account_id": first_acc_id, "url": "https://evil.example/phish"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                urllib.request.urlopen(bad_req, timeout=5)
            except urllib.error.HTTPError as exc:
                bad_sel_ok = exc.code == 400
                exc.close()

            from src.course_links import COURSES_URL

            good_req = urllib.request.Request(
                f"{base}/api/courses/select?token={q_tok}",
                data=json.dumps({"account_id": first_acc_id, "url": COURSES_URL}).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urllib.request.urlopen(good_req, timeout=5) as r:
                resp = json.loads(r.read().decode("utf-8"))
                result["mobile_courses_select_ok"] = (
                    bad_sel_ok and r.status == 200 and bool(resp.get("ok"))
                )
            logger.info(
                "smoke mobile courses refresh=%s select=%s",
                result["mobile_courses_refresh_ok"],
                result["mobile_courses_select_ok"],
            )
        except Exception as exc:
            result["errors"].append(f"Mobile HTTP verify error: {exc}")
        finally:
            state["mobile_done"] = True

    def run_gui() -> None:
        nonlocal exit_code
        WinForms.Application.EnableVisualStyles()
        WinForms.Application.SetCompatibleTextRenderingDefault(False)

        timer = WinForms.Timer()
        timer.Interval = 300
        form_holder: dict[str, MainForm] = {}

        def on_shown(form: MainForm) -> None:
            form_holder["form"] = form
            timer.Start()

        def on_tick(sender, args) -> None:
            nonlocal exit_code
            form = form_holder.get("form")
            if form is None or form.IsDisposed:
                timer.Stop()
                return

            state["ticks"] += 1
            if state["stage"] == "wait_init":
                panes = [form.get_pane(aid) for aid in acc_ids]
                for p in panes:
                    if p is not None and p.init_error:
                        result["errors"].append(f"{p.profile_name}: {p.init_error}")
                if result["errors"]:
                    timer.Stop()
                    form.Close()
                    return
                if all(p is not None and p.is_initialized for p in panes):
                    result["init_success"] = [p.is_initialized for p in panes]
                    result["profile_paths"] = [p.profile_path for p in panes]
                    result["distinct_profiles"] = (
                        len(set(result["profile_paths"])) == 2
                        and all(bool(x) for x in result["profile_paths"])
                    )
                    state["stage"] = "wait_nav"
                    state["nav_start_tick"] = state["ticks"]
                elif state["ticks"] > 60:  # ~18s timeout
                    result["errors"].append("Timeout waiting for WebView2 initialization.")
                    timer.Stop()
                    form.Close()

            elif state["stage"] == "wait_nav":
                panes = [form.get_pane(aid) for aid in acc_ids]
                elapsed = state["ticks"] - state.get("nav_start_tick", 0)
                if all(p.status in ("ready", "error") for p in panes) or elapsed >= 15:
                    result["urls"] = [p.current_url for p in panes]
                    result["statuses"] = [p.status for p in panes]
                    logger.info("smoke moving to verify_mobile statuses=%s", result["statuses"])
                    state["stage"] = "verify_mobile"

            elif state["stage"] == "verify_mobile":
                if not state["mobile_thread_started"]:
                    state["mobile_thread_started"] = True
                    if not form.mobile_server.is_running:
                        result["errors"].append("MobileCompanionServer is not running.")
                        state["mobile_done"] = True
                    else:
                        t = threading.Thread(
                            target=_verify_mobile_http,
                            args=(
                                form.mobile_server.port,
                                form.mobile_server.token,
                                acc_ids[0],
                            ),
                            daemon=True,
                        )
                        t.start()
                elif state["mobile_done"]:
                    state["stage"] = "switch_layouts"

            elif state["stage"] == "switch_layouts":
                seq = ["2x2", "focus", "4x2", "1x1", "2x1"]
                step = state["layout_step"]
                if step < len(seq):
                    mode = seq[step]
                    try:
                        form.set_layout_mode(mode)
                        result["layouts_tested"].append(mode)
                    except Exception as exc:
                        result["errors"].append(f"Layout {mode} error: {exc}")
                        timer.Stop()
                        form.Close()
                        return
                    state["layout_step"] += 1
                else:
                    try:
                        result["no_quick_tab_bar_ok"] = not hasattr(form, "quick_tab_panel")
                        form.set_layout_mode("focus")
                        form.expand_pane_temporarily(acc_ids[1])
                        expanded_ok = (
                            form.store.layout_mode == "1x1"
                            and form.btn_return_grid.Visible
                        )
                        returned = form.return_from_quick_expand()
                        restored_ok = (
                            returned
                            and form.store.layout_mode == "focus"
                            and not form.btn_return_grid.Visible
                        )
                        result["quick_expand_ok"] = bool(expanded_ok and restored_ok)

                        b1 = form.toggle_web_button_boost()
                        b2 = form.toggle_web_button_boost()
                        result["web_boost_toggle_ok"] = (b1 is False) and (b2 is True)

                        p1 = form.toggle_pin_scroll()
                        p2 = form.toggle_pin_scroll()
                        result["pin_scroll_toggle_ok"] = (p1 is False) and (p2 is True)

                        before_sort = bool(form.store.auto_sort_by_timer)
                        a1 = form.toggle_auto_sort_by_timer()
                        a2 = form.toggle_auto_sort_by_timer()
                        result["auto_sort_toggle_ok"] = (
                            a1 != before_sort
                        ) and (a2 == before_sort)
                        result["lesson_nav_controls_ok"] = bool(
                            hasattr(form, "btn_lesson_next")
                            and hasattr(form, "btn_lesson_prev")
                            and hasattr(form, "btn_timer_switch_all")
                            and all(
                                form.get_pane(aid) is not None
                                and hasattr(form.get_pane(aid), "btn_next_lesson")
                                and hasattr(form.get_pane(aid), "btn_prev_lesson")
                                for aid in acc_ids
                            )
                        )
                        result["course_controls_ok"] = bool(
                            hasattr(form, "btn_courses")
                            and all(
                                form.get_pane(aid) is not None
                                and hasattr(form.get_pane(aid), "btn_courses")
                                for aid in acc_ids
                            )
                        )
                    except Exception as exc:
                        result["errors"].append(f"Quick expand / boost error: {exc}")

                    timer.Stop()
                    result["ok"] = (
                        all(result["init_success"])
                        and result["distinct_profiles"]
                        and result["mobile_auth_401_ok"]
                        and result["mobile_state_ok"]
                        and result["mobile_manifest_ok"]
                        and result["mobile_frame_jpeg_ok"]
                        and result["mobile_resized_jpeg_ok"]
                        and result["mobile_tap_ok"]
                        and result["mobile_scroll_ok"]
                        and result["mobile_preload_ok"]
                        and result["mobile_reminder_ok"]
                        and result["mobile_reset_all_ok"]
                        and result["mobile_update_app_ok"]
                        and result["mobile_auto_sort_ok"]
                        and result["mobile_state_nav_keys_ok"]
                        and result["mobile_lesson_switch_ok"]
                        and result["lesson_nav_controls_ok"]
                        and result["mobile_state_courses_keys_ok"]
                        and result["mobile_courses_refresh_ok"]
                        and result["mobile_courses_select_ok"]
                        and result["course_controls_ok"]
                        and result["quick_expand_ok"]
                        and result["no_quick_tab_bar_ok"]
                        and result["web_boost_toggle_ok"]
                        and result["pin_scroll_toggle_ok"]
                        and result["auto_sort_toggle_ok"]
                        and not result["errors"]
                        and result["layouts_tested"] == ["2x2", "focus", "4x2", "1x1", "2x1"]
                    )
                    exit_code = 0 if result["ok"] else 1
                    form.Close()

        timer.Tick += on_tick
        form = MainForm(store, on_shown_callback=on_shown)
        WinForms.Application.Run(form)
        timer.Dispose()

    gui_thread = Thread(ThreadStart(run_gui))
    gui_thread.SetApartmentState(ApartmentState.STA)
    gui_thread.Start()
    while gui_thread.IsAlive:
        time.sleep(0.1)

    # Give child WebView2 processes a brief moment to release file locks before cleanup.
    time.sleep(0.6)
    try:
        shutil.rmtree(tmp_dir, ignore_errors=True)
    except Exception:
        pass

    print(json.dumps(result, ensure_ascii=False, indent=2))
    logger.info("Smoke test finished ok=%s", result["ok"])
    return exit_code


def _run_app() -> int:
    _setup_logging(DATA_DIR, console=True)
    logger = logging.getLogger("app")
    logger.info("Starting EcoTek LTX Multi-Session Studio")

    signal.signal(signal.SIGINT, _on_sigint)

    from src.config_store import ConfigStore
    from src.main_window import MainForm
    from src.webview_env import ApartmentState, Thread, ThreadStart, WinForms

    store = ConfigStore(DATA_DIR)

    def run_gui() -> None:
        WinForms.Application.EnableVisualStyles()
        WinForms.Application.SetCompatibleTextRenderingDefault(False)

        form = MainForm(store)

        sig_timer = WinForms.Timer()
        sig_timer.Interval = 300

        def check_sigint(sender, args) -> None:
            if _sigint_received and not form.IsDisposed:
                sig_timer.Stop()
                form.Close()

        sig_timer.Tick += check_sigint
        sig_timer.Start()

        WinForms.Application.Run(form)
        sig_timer.Dispose()

    gui_thread = Thread(ThreadStart(run_gui))
    gui_thread.SetApartmentState(ApartmentState.STA)
    gui_thread.Start()

    try:
        while gui_thread.IsAlive:
            time.sleep(0.2)
    except KeyboardInterrupt:
        global _sigint_received
        _sigint_received = True
        while gui_thread.IsAlive:
            time.sleep(0.1)

    logger.info("Application exited cleanly.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(
        description="EcoTek LTX Multi-Session Studio"
    )
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="Run automated WebView2 multi-profile verification and exit.",
    )
    args = parser.parse_args()

    _enable_dpi_awareness()
    if args.smoke_test:
        return _run_smoke_test()
    return _run_app()


if __name__ == "__main__":
    raise SystemExit(main())
