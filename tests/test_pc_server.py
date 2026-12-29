"""Unit tests for pc_server.run_pc_server."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest import mock

from pc_server.run_pc_server import (
    _TunnelReader,
    _normalize_public_tunnel_url,
    _start_cloudflared_named,
    acquire_lockfile,
    build_subprocess_env,
    check_local_healthz_detail,
    check_public_tunnel_healthz,
    extract_trycloudflare_url,
    flush_sync_push,
    is_pid_alive,
    is_tunnel_fatal_log_line,
    parse_env_file,
    register_router_url,
    release_lockfile,
    request_local_handoff_standby,
    request_local_takeover,
    request_remote_handoff_standby,
    request_remote_takeover,
    unregister_router_url,
)


class ParseEnvFileTests(unittest.TestCase):
    def test_parses_comments_quotes_spaces_and_blank_lines(self) -> None:
        content = "\n".join(
            [
                "# Full line comment",
                "   ",
                "  # Indented comment",
                "ECOTEK_ACCESS_TOKEN = my-secret-token  ",
                'QUOTED_DOUBLE="hello world # keep hash"',
                "QUOTED_SINGLE='single value'",
                'ESCAPED_DOUBLE="line1\\nline2\\"quote\\""',
                "INLINE_COMMENT = abc123   # trailing comment",
                "HASH_NO_SPACE=pass#word123",
                "EMPTY_VAL=",
                "export EXPORTED_KEY = exported_val",
                "MALFORMED_LINE_WITHOUT_EQUALS",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            env_path = Path(tmp) / ".env.pc"
            env_path.write_text(content, encoding="utf-8")
            parsed = parse_env_file(env_path)

        self.assertEqual(parsed["ECOTEK_ACCESS_TOKEN"], "my-secret-token")
        self.assertEqual(parsed["QUOTED_DOUBLE"], "hello world # keep hash")
        self.assertEqual(parsed["QUOTED_SINGLE"], "single value")
        self.assertEqual(parsed["ESCAPED_DOUBLE"], 'line1\nline2"quote"')
        self.assertEqual(parsed["INLINE_COMMENT"], "abc123")
        self.assertEqual(parsed["HASH_NO_SPACE"], "pass#word123")
        self.assertEqual(parsed["EMPTY_VAL"], "")
        self.assertEqual(parsed["EXPORTED_KEY"], "exported_val")
        self.assertNotIn("MALFORMED_LINE_WITHOUT_EQUALS", parsed)

    def test_missing_env_file_returns_empty_dict(self) -> None:
        self.assertEqual(parse_env_file(Path("nonexistent_dir_12345/.env.pc")), {})

    def test_build_subprocess_env_respects_existing_and_defaults(self) -> None:
        base = {"ECOTEK_ACCESS_TOKEN": "os-token", "EXISTING": "keep"}
        file_vars = {
            "ECOTEK_ACCESS_TOKEN": "file-token",
            "ECOTEK_ROUTER_URL": "https://router.example.workers.dev",
            "ECOTEK_MAX_OPEN_TABS": "12",
        }
        merged = build_subprocess_env(file_vars, base_env=base)
        self.assertEqual(merged["ECOTEK_ACCESS_TOKEN"], "os-token")
        self.assertEqual(merged["EXISTING"], "keep")
        self.assertEqual(merged["ECOTEK_ROUTER_URL"], "https://router.example.workers.dev")
        self.assertEqual(merged["ECOTEK_LOW_MEM"], "0")
        self.assertEqual(merged["ECOTEK_MAX_OPEN_TABS"], "12")


class ExtractTrycloudflareUrlTests(unittest.TestCase):
    def test_extracts_url_from_cloudflared_log_lines(self) -> None:
        lines = [
            "2026-12-26T23:00:00Z INF +--------------------------------------------------------------------------------------------+",
            "2026-12-26T23:00:00Z INF |  Your quick Tunnel has been created! Visit it at (it may take some time to be reachable):  |",
            "2026-12-26T23:00:00Z INF |  https://gentle-river-42ab.trycloudflare.com                                               |",
            "2026-12-26T23:00:00Z INF +--------------------------------------------------------------------------------------------+",
        ]
        extracted = [extract_trycloudflare_url(line) for line in lines]
        self.assertEqual(
            extracted,
            [
                None,
                None,
                "https://gentle-river-42ab.trycloudflare.com",
                None,
            ],
        )

    def test_extracts_multi_label_trycloudflare_subdomain(self) -> None:
        self.assertEqual(
            extract_trycloudflare_url(
                "2026-12-28T13:56:28Z INF |  https://handling-favors-stuck-atom.z1.trycloudflare.com  |"
            ),
            "https://handling-favors-stuck-atom.z1.trycloudflare.com",
        )

    def test_rejects_unrelated_urls(self) -> None:
        self.assertIsNone(extract_trycloudflare_url("https://example.com"))
        self.assertIsNone(extract_trycloudflare_url("http://127.0.0.1:7860"))
        self.assertIsNone(
            extract_trycloudflare_url(
                'failed to request quick Tunnel: Post "https://api.trycloudflare.com/tunnel": dial tcp: lookup api.trycloudflare.com: no such host'
            )
        )
        self.assertIsNone(extract_trycloudflare_url(""))

    def test_is_tunnel_fatal_log_line_matches_and_ignores_normal_lines(self) -> None:
        self.assertTrue(
            is_tunnel_fatal_log_line(
                '2026-12-27T10:00:00Z ERR Failed to serve tunnel connection error="Unauthorized: Tunnel not found"'
            )
        )
        self.assertTrue(is_tunnel_fatal_log_line("ERR edge connection failed: tunnel not found"))
        self.assertFalse(
            is_tunnel_fatal_log_line(
                "2026-12-26T23:00:00Z INF |  https://gentle-river-42ab.trycloudflare.com  |"
            )
        )
        self.assertFalse(is_tunnel_fatal_log_line("2026-12-26T23:00:00Z INF Registered tunnel connection"))
        self.assertFalse(is_tunnel_fatal_log_line(""))

    def test_tunnel_reader_sets_fatal_error_event(self) -> None:
        reader = _TunnelReader(None)
        reader.process_line("2026-12-27T10:00:00Z INF | https://wake-test-123.trycloudflare.com |")
        self.assertEqual(reader.found_url, "https://wake-test-123.trycloudflare.com")
        self.assertTrue(reader.ready_event.is_set())
        self.assertFalse(reader.fatal_error_event.is_set())

        reader.process_line('2026-12-27T10:30:00Z ERR error="Unauthorized: Tunnel not found"')
        self.assertTrue(reader.fatal_error_event.is_set())


class RouterHttpTests(unittest.TestCase):
    def _start_mock_server(self, handler_cls: type[BaseHTTPRequestHandler]):
        server = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        return server, thread

    def test_register_and_unregister_router_url(self) -> None:
        recorded: list[dict[str, object]] = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length).decode("utf-8") if length else ""
                recorded.append(
                    {
                        "method": self.command,
                        "path": self.path,
                        "secret": self.headers.get("X-Router-Secret"),
                        "auth_token": self.headers.get("X-Auth-Token"),
                        "body": json.loads(raw) if raw else None,
                    }
                )
                resp = json.dumps({"ok": True}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp)))
                self.end_headers()
                self.wfile.write(resp)

        server, thread = self._start_mock_server(Handler)
        try:
            base_url = f"http://127.0.0.1:{server.server_port}/"
            reg_ok = register_router_url(
                base_url,
                "secret-xyz",
                "https://alpha-beta-99.trycloudflare.com",
                retries=1,
                retry_delay=0.0,
            )
            unreg_ok = unregister_router_url(base_url, "secret-xyz")
            sync_ok = flush_sync_push(server.server_port, "access-tok-123")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

        self.assertTrue(reg_ok)
        self.assertTrue(unreg_ok)
        self.assertTrue(sync_ok)
        self.assertEqual(len(recorded), 3)

        self.assertEqual(recorded[0]["method"], "POST")
        self.assertEqual(recorded[0]["path"], "/_router/register")
        self.assertEqual(recorded[0]["secret"], "secret-xyz")
        self.assertEqual(recorded[0]["body"], {"pc_url": "https://alpha-beta-99.trycloudflare.com"})

        self.assertEqual(recorded[1]["method"], "POST")
        self.assertEqual(recorded[1]["path"], "/_router/unregister")
        self.assertEqual(recorded[1]["secret"], "secret-xyz")

        self.assertEqual(recorded[2]["method"], "POST")
        self.assertEqual(recorded[2]["path"], "/api/sync/push")
        self.assertEqual(recorded[2]["auth_token"], "access-tok-123")

    def test_register_retries_transient_503_then_succeeds(self) -> None:
        attempts = {"count": 0}

        class RetryHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                attempts["count"] += 1
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                if attempts["count"] < 3:
                    self.send_response(503)
                    self.end_headers()
                    return
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server, thread = self._start_mock_server(RetryHandler)
        try:
            with mock.patch("pc_server.run_pc_server.time.sleep"):
                ok = register_router_url(
                    f"http://127.0.0.1:{server.server_port}",
                    "sec",
                    "https://retry-ok.trycloudflare.com",
                    retries=3,
                    retry_delay=0.1,
                )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

        self.assertTrue(ok)
        self.assertEqual(attempts["count"], 3)

    def test_register_does_not_retry_on_401(self) -> None:
        attempts = {"count": 0}

        class AuthFailHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                attempts["count"] += 1
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                self.send_response(401)
                self.end_headers()

        server, thread = self._start_mock_server(AuthFailHandler)
        try:
            ok = register_router_url(
                f"http://127.0.0.1:{server.server_port}",
                "wrong-sec",
                "https://bad-auth.trycloudflare.com",
                retries=3,
                retry_delay=0.1,
            )
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

        self.assertFalse(ok)
        self.assertEqual(attempts["count"], 1)

    def test_remote_handoff_standby_and_takeover_helpers(self) -> None:
        recorded: list[dict[str, object]] = []

        class HandoffHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                recorded.append(
                    {
                        "path": self.path,
                        "auth_token": self.headers.get("X-Auth-Token"),
                        "user_agent": self.headers.get("User-Agent"),
                    }
                )
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server, thread = self._start_mock_server(HandoffHandler)
        try:
            base_url = f"http://127.0.0.1:{server.server_port}/"
            sb_ok = request_remote_handoff_standby(base_url, "tok-handoff-1")
            tk_ok = request_remote_takeover(base_url, "tok-handoff-1")
            local_ok = request_local_handoff_standby(server.server_port, "tok-handoff-1")
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

        self.assertTrue(sb_ok)
        self.assertTrue(tk_ok)
        self.assertTrue(local_ok)
        self.assertEqual(len(recorded), 3)
        self.assertEqual(recorded[0]["path"], "/api/sync/handoff_standby")
        self.assertEqual(recorded[0]["auth_token"], "tok-handoff-1")
        self.assertEqual(recorded[0]["user_agent"], "EcoTek-PC-Router/1.0")
        self.assertEqual(recorded[1]["path"], "/api/sync/takeover")
        self.assertEqual(recorded[1]["auth_token"], "tok-handoff-1")
        self.assertEqual(recorded[1]["user_agent"], "EcoTek-PC-Router/1.0")
        self.assertEqual(recorded[2]["path"], "/api/sync/handoff_standby")
        self.assertEqual(recorded[2]["auth_token"], "tok-handoff-1")

    def test_remote_handoff_helpers_non_fatal_on_error(self) -> None:
        class FailHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                self.send_response(503)
                self.end_headers()

        server, thread = self._start_mock_server(FailHandler)
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            self.assertFalse(request_remote_handoff_standby(base_url, "tok"))
            self.assertFalse(request_remote_takeover(base_url, "tok"))
            self.assertFalse(request_remote_handoff_standby("", "tok"))
            self.assertFalse(request_remote_takeover(base_url, ""))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_check_local_healthz_detail_healthy_vs_frozen_and_error(self) -> None:
        state = {"status": 200, "body": {"ok": True, "bg_heartbeat_age_sec": 5.2}}

        class HealthHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_GET(self) -> None:
                body = json.dumps(state["body"]).encode("utf-8")
                self.send_response(int(state["status"]))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server, thread = self._start_mock_server(HealthHandler)
        try:
            ok, data = check_local_healthz_detail(server.server_port)
            self.assertTrue(ok)
            self.assertEqual(data.get("bg_heartbeat_age_sec"), 5.2)

            # Frozen event loop: HTTP 200 but bg_heartbeat_age_sec > 90
            state["body"] = {"ok": True, "bg_heartbeat_age_sec": 95.5}
            ok_frozen, data_frozen = check_local_healthz_detail(server.server_port)
            self.assertFalse(ok_frozen)
            self.assertEqual(data_frozen.get("bg_heartbeat_age_sec"), 95.5)

            # Non-200 HTTP response
            state["status"] = 503
            state["body"] = {"ok": False, "bg_heartbeat_age_sec": 120.0}
            ok_503, data_503 = check_local_healthz_detail(server.server_port)
            self.assertFalse(ok_503)
            self.assertFalse(data_503.get("ok"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

    def test_check_public_tunnel_healthz(self) -> None:
        state = {"status": 200}
        seen: list[dict[str, object]] = []

        class PublicHealthHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_GET(self) -> None:
                seen.append(
                    {
                        "path": self.path,
                        "user_agent": self.headers.get("User-Agent"),
                    }
                )
                body = b'{"ok": true}'
                self.send_response(int(state["status"]))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server, thread = self._start_mock_server(PublicHealthHandler)
        try:
            base_url = f"http://127.0.0.1:{server.server_port}/"
            self.assertTrue(check_public_tunnel_healthz(base_url, timeout=3.0))
            state["status"] = 503
            self.assertFalse(check_public_tunnel_healthz(base_url, timeout=3.0))
            self.assertFalse(check_public_tunnel_healthz("", timeout=1.0))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

        self.assertEqual(len(seen), 2)
        self.assertEqual(seen[0]["path"], "/healthz")
        self.assertEqual(seen[0]["user_agent"], "EcoTek-PC-Router/1.0")

    def test_request_local_takeover(self) -> None:
        recorded: list[dict[str, object]] = []
        state = {"status": 200}

        class LocalTakeoverHandler(BaseHTTPRequestHandler):
            def log_message(self, format, *args) -> None:
                return

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                if length:
                    self.rfile.read(length)
                recorded.append(
                    {
                        "path": self.path,
                        "auth_token": self.headers.get("X-Auth-Token"),
                        "user_agent": self.headers.get("User-Agent"),
                    }
                )
                body = b'{"ok": true}'
                self.send_response(int(state["status"]))
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server, thread = self._start_mock_server(LocalTakeoverHandler)
        try:
            self.assertTrue(request_local_takeover(server.server_port, "local-tok-99", timeout=3.0))
            state["status"] = 500
            self.assertFalse(request_local_takeover(server.server_port, "local-tok-99", timeout=3.0))
            self.assertFalse(request_local_takeover(server.server_port, "", timeout=3.0))
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2.0)

        self.assertEqual(len(recorded), 2)
        self.assertEqual(recorded[0]["path"], "/api/sync/takeover")
        self.assertEqual(recorded[0]["auth_token"], "local-tok-99")
        self.assertEqual(recorded[0]["user_agent"], "EcoTek-PC-Router/1.0")


class LockfileTests(unittest.TestCase):
    def test_acquire_and_release_lockfile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            lock_path = Path(tmp) / "pc_server.lock"
            # Alive external PID blocks duplicate launch
            lock_path.write_text("999999\n", encoding="utf-8")
            with mock.patch("pc_server.run_pc_server.is_pid_alive", return_value=True):
                self.assertFalse(acquire_lockfile(lock_path))
                self.assertEqual(lock_path.read_text(encoding="utf-8").strip(), "999999")

            # Stale PID is replaced by current PID and cleaned up on release
            with mock.patch("pc_server.run_pc_server.is_pid_alive", return_value=False):
                self.assertTrue(acquire_lockfile(lock_path))
                self.assertTrue(lock_path.is_file())

            import os

            self.assertEqual(lock_path.read_text(encoding="utf-8").strip(), str(os.getpid()))
            self.assertTrue(is_pid_alive(os.getpid()))
            release_lockfile(lock_path)
            self.assertFalse(lock_path.exists())

    def test_is_pid_alive_detects_python_and_pid_reuse_on_windows(self) -> None:
        import os

        if os.name != "nt":
            self.skipTest("Windows-specific PID verification test")
        self.assertTrue(is_pid_alive(os.getpid(), expected_python=True))
        self.assertFalse(is_pid_alive(os.getpid(), expected_python=True, max_creation_time=1000.0))
        self.assertFalse(is_pid_alive(os.getpid(), expected_python=True, max_creation_time=1015.0))


class PublicTunnelHealthzTests(unittest.TestCase):
    def test_falls_back_to_doh_on_isp_dns_gaierror(self) -> None:
        import socket
        import urllib.error

        dns_err = urllib.error.URLError(socket.gaierror(11001, "getaddrinfo failed"))
        with mock.patch("pc_server.run_pc_server.urllib.request.urlopen", side_effect=dns_err), \
             mock.patch("pc_server.run_pc_server._resolve_via_doh", return_value="104.16.132.229") as m_doh, \
             mock.patch("pc_server.run_pc_server._check_https_healthz_direct", return_value=True) as m_dir:
            ok = check_public_tunnel_healthz("https://example-quick.trycloudflare.com", timeout=5.0)
        self.assertTrue(ok)
        m_doh.assert_called_once_with("example-quick.trycloudflare.com", timeout=4.0)
        m_dir.assert_called_once_with(
            "104.16.132.229", "example-quick.trycloudflare.com", port=443, timeout=5.0
        )


class NamedTunnelTests(unittest.TestCase):
    def test_normalize_public_tunnel_url(self) -> None:
        self.assertEqual(
            _normalize_public_tunnel_url("  ecotek.example.com/  "),
            "https://ecotek.example.com",
        )
        self.assertEqual(
            _normalize_public_tunnel_url("https://ecotek.example.com///"),
            "https://ecotek.example.com",
        )
        self.assertEqual(
            _normalize_public_tunnel_url("http://localhost:7860/"),
            "http://localhost:7860",
        )
        self.assertEqual(_normalize_public_tunnel_url("   "), "")

    def test_tunnel_reader_sets_registered_event(self) -> None:
        reader = _TunnelReader(None)
        self.assertFalse(reader.registered_event.is_set())
        reader.process_line(
            "2026-12-29T14:43:59Z INF Registered tunnel connection connIndex=0 protocol=http2"
        )
        self.assertTrue(reader.registered_event.is_set())
        self.assertFalse(reader.fatal_error_event.is_set())

    def test_start_cloudflared_named_passes_token_via_env_only(self) -> None:
        import io

        fake_proc = mock.MagicMock()
        fake_proc.poll.return_value = None
        fake_proc.stdout = io.StringIO(
            "2026-12-29T15:00:00Z INF Registered tunnel connection connIndex=0 protocol=http2\n"
        )
        stop_ev = threading.Event()
        with mock.patch("pc_server.run_pc_server.subprocess.Popen", return_value=fake_proc) as m_popen:
            proc, url, fatal_ev = _start_cloudflared_named(
                "cloudflared.exe",
                "secret-tunnel-token-xyz",
                "ecotek.example.com/",
                stop_ev,
                timeout_sec=5.0,
            )

        self.assertIs(proc, fake_proc)
        self.assertEqual(url, "https://ecotek.example.com")
        self.assertIsNotNone(fatal_ev)
        called_args = m_popen.call_args[0][0]
        called_env = m_popen.call_args[1]["env"]
        self.assertNotIn("secret-tunnel-token-xyz", " ".join(called_args))
        self.assertEqual(called_args[-1], "run")
        self.assertEqual(called_env["TUNNEL_TOKEN"], "secret-tunnel-token-xyz")

    def test_static_public_url_normalization(self) -> None:
        self.assertEqual(
            _normalize_public_tunnel_url("my-pc.tail1234.ts.net/"),
            "https://my-pc.tail1234.ts.net",
        )
        self.assertEqual(
            _normalize_public_tunnel_url("https://my-pc.tail1234.ts.net"),
            "https://my-pc.tail1234.ts.net",
        )

    def test_static_public_url_skips_cloudflared_lookup_and_registers_router(self) -> None:
        import argparse
        from unittest.mock import MagicMock

        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            env_file = data_dir / ".env.pc"
            env_file.write_text(
                "\n".join(
                    [
                        "ECOTEK_ACCESS_TOKEN=test-tok-123",
                        "ECOTEK_STATIC_PUBLIC_URL=my-pc.tail1234.ts.net/",
                        "ECOTEK_ROUTER_URL=https://router.example.workers.dev",
                        "ECOTEK_ROUTER_SECRET=sec-abc",
                    ]
                ),
                encoding="utf-8",
            )
            fake_proc = MagicMock()
            fake_proc.poll.return_value = None
            args = argparse.Namespace(
                port=7860,
                env_file=str(env_file),
                data_dir=str(data_dir),
                log_file=str(data_dir / "pc_server.log"),
                no_tunnel=False,
            )

            from pc_server import run_pc_server

            class _StopNow(BaseException):
                pass

            with mock.patch.object(run_pc_server, "_configure_logging"), \
                 mock.patch.object(run_pc_server, "acquire_lockfile", return_value=True), \
                 mock.patch.object(run_pc_server, "release_lockfile"), \
                 mock.patch.object(run_pc_server, "find_cloudflared_binary") as m_cf, \
                 mock.patch.object(run_pc_server, "_start_cloud_app", return_value=(fake_proc, None)), \
                 mock.patch.object(run_pc_server, "_wait_for_healthz", return_value=True), \
                 mock.patch.object(run_pc_server, "check_public_tunnel_healthz", return_value=True), \
                 mock.patch.object(run_pc_server, "register_router_url", return_value=True) as m_reg, \
                 mock.patch.object(run_pc_server, "request_remote_handoff_standby", return_value=True), \
                 mock.patch.object(run_pc_server, "request_remote_takeover", return_value=True), \
                 mock.patch.object(run_pc_server, "request_local_handoff_standby", return_value=True), \
                 mock.patch.object(run_pc_server, "unregister_router_url", return_value=True), \
                 mock.patch.object(run_pc_server, "_terminate_process"), \
                 mock.patch.object(run_pc_server.threading.Event, "wait", side_effect=_StopNow):
                try:
                    run_pc_server.run_server(args)
                except _StopNow:
                    pass

            m_cf.assert_not_called()
            m_reg.assert_called_once_with(
                "https://router.example.workers.dev",
                "sec-abc",
                "https://my-pc.tail1234.ts.net",
            )
            self.assertEqual(
                (data_dir / "pc_tunnel_url.txt").read_text(encoding="utf-8").strip(),
                "https://my-pc.tail1234.ts.net",
            )


if __name__ == "__main__":
    unittest.main()
