"""Unit tests for AutoLoginState and multi-batch CCCD sync scenarios."""

from __future__ import annotations

import shutil
import tempfile
import unittest
from pathlib import Path

from src.auto_login import (
    AutoLoginState,
    is_canceled_web_error,
    normalize_cccd_digits,
)
from src.config_store import ConfigStore


class TestAutoLoginState(unittest.TestCase):
    def test_is_canceled_web_error_variants(self) -> None:
        self.assertTrue(is_canceled_web_error("OperationCanceled"))
        self.assertTrue(is_canceled_web_error("CoreWebView2WebErrorStatus.OperationCanceled"))
        self.assertTrue(is_canceled_web_error(" operationcanceled "))
        self.assertFalse(is_canceled_web_error("Disconnected"))
        self.assertFalse(is_canceled_web_error(""))
        self.assertFalse(is_canceled_web_error(None))

    def test_normalize_and_begin_validation(self) -> None:
        self.assertEqual(normalize_cccd_digits("0010-9000-0001"), "001090000001")
        self.assertEqual(normalize_cccd_digits("12345"), "")

        state = AutoLoginState()
        self.assertFalse(state.mark_queued("12345"))
        self.assertFalse(state.begin("abc"))
        self.assertEqual(state.login_status, "")

        self.assertTrue(state.mark_queued("0010 9000 0001"))
        self.assertEqual(state.login_status, "queued")
        self.assertEqual(state.pending_cccd, "001090000001")

    def test_fresh_tab_login_flow(self) -> None:
        state = AutoLoginState()
        self.assertTrue(state.begin("001090000002"))
        self.assertEqual(state.login_status, "logging_in")

        state.on_navigation_starting(10)
        act = state.on_navigation_completed(
            nav_id=10,
            is_success=True,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
        )
        self.assertEqual(act, "submit")
        self.assertEqual(state.login_attempts, 1)
        self.assertEqual(
            state.on_submit_js_result("submitted"),
            "submitted",
        )

        # Redirect to courses after form POST completes
        state.on_navigation_starting(11)
        act2 = state.on_navigation_completed(
            nav_id=11,
            is_success=True,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
        )
        self.assertEqual(act2, "logged_in")
        self.assertEqual(state.login_status, "logged_in")
        self.assertEqual(state.pending_cccd, "")

    def test_canceled_default_nav_before_login_starting_is_ignored(self) -> None:
        """NavigationCompleted(OperationCanceled) arrives BEFORE NavigationStarting(LOGIN_URL)."""
        state = AutoLoginState()
        # Pane initially started loading DEFAULT_URL as nav_id=1
        state.on_navigation_starting(1)

        # Batch tick triggers Navigate(LOGIN_URL)
        self.assertTrue(state.begin("001090000003"))

        # Old DEFAULT_URL navigation fails with OperationCanceled (or any failure while awaiting_login_nav)
        act_cancel = state.on_navigation_completed(
            nav_id=1,
            is_success=False,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/",
            web_error_status="OperationCanceled",
        )
        self.assertEqual(act_cancel, "ignore")
        self.assertEqual(state.login_status, "logging_in")
        self.assertEqual(state.pending_cccd, "001090000003")

        # Now LOGIN_URL starts & finishes
        state.on_navigation_starting(2)
        act_login = state.on_navigation_completed(
            nav_id=2,
            is_success=True,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
        )
        self.assertEqual(act_login, "submit")

        state.on_navigation_starting(3)
        act_done = state.on_navigation_completed(
            nav_id=3,
            is_success=True,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1",
        )
        self.assertEqual(act_done, "logged_in")

    def test_canceled_default_nav_after_login_starting_is_ignored(self) -> None:
        """NavigationStarting(LOGIN_URL) fires first, then old nav_id fails late."""
        state = AutoLoginState()
        state.on_navigation_starting(1)
        self.assertTrue(state.begin("001090000004"))

        # New LOGIN_URL starts first with nav_id=2
        state.on_navigation_starting(2)

        # Old nav_id=1 reports failure late (even without OperationCanceled string)
        act_stale = state.on_navigation_completed(
            nav_id=1,
            is_success=False,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/",
            web_error_status="ConnectionAborted",
        )
        self.assertEqual(act_stale, "ignore")
        self.assertEqual(state.login_status, "logging_in")
        self.assertEqual(state.pending_cccd, "001090000004")

        # LOGIN_URL completes -> submit
        act_login = state.on_navigation_completed(
            nav_id=2,
            is_success=True,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
        )
        self.assertEqual(act_login, "submit")

    def test_transient_network_error_retries_once_then_fails(self) -> None:
        state = AutoLoginState()
        self.assertTrue(state.begin("001090000005"))

        # First attempt fails due to Disconnected -> single retry_nav
        state.on_navigation_starting(20)
        act1 = state.on_navigation_completed(
            nav_id=20,
            is_success=False,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            web_error_status="Disconnected",
        )
        self.assertEqual(act1, "retry_nav")
        self.assertEqual(state.nav_retries, 1)
        self.assertEqual(state.login_status, "logging_in")
        self.assertEqual(state.pending_cccd, "001090000005")

        # Second attempt also fails -> terminal error
        state.on_navigation_starting(21)
        act2 = state.on_navigation_completed(
            nav_id=21,
            is_success=False,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            web_error_status="Timeout",
        )
        self.assertEqual(act2, "error")
        self.assertEqual(state.login_status, "error")
        self.assertEqual(state.pending_cccd, "")

    def test_never_submits_twice_when_returned_to_login(self) -> None:
        state = AutoLoginState()
        self.assertTrue(state.begin("001090000006"))

        state.on_navigation_starting(30)
        self.assertEqual(
            state.on_navigation_completed(
                nav_id=30,
                is_success=True,
                current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
            ),
            "submit",
        )
        self.assertEqual(state.login_attempts, 1)

        # Returned to /web/login (e.g. wrong password) -> must stop with error, never resubmit
        state.on_navigation_starting(31)
        act2 = state.on_navigation_completed(
            nav_id=31,
            is_success=True,
            current_url="https://hoclythuyetlaixe.eco-tek.com.vn/web/login",
        )
        self.assertEqual(act2, "error")
        self.assertEqual(state.login_status, "error")
        self.assertEqual(state.pending_cccd, "")
        self.assertEqual(state.login_attempts, 1)

    def test_submit_js_results_and_clear(self) -> None:
        state = AutoLoginState()
        state.begin("001090000007")
        self.assertEqual(state.on_submit_js_result("captcha"), "captcha")
        self.assertEqual(state.login_status, "captcha")
        self.assertEqual(state.pending_cccd, "")

        state.begin("001090000007")
        self.assertEqual(state.on_submit_js_result("no_form"), "logged_in")
        self.assertEqual(state.login_status, "logged_in")
        self.assertEqual(state.pending_cccd, "")

        state.begin("001090000007")
        state.clear()
        self.assertEqual(state.login_status, "")
        self.assertEqual(state.pending_cccd, "")
        self.assertEqual(state.login_attempts, 0)


class TestTwoTurnBatchSync(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = Path(tempfile.mkdtemp(prefix="ecotek_batch2_test_"))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp_dir, ignore_errors=True)

    def test_turn1_4_students_then_turn2_5_more_students(self) -> None:
        store = ConfigStore(self.tmp_dir)

        turn1 = [
            ("Học viên A", "001090000001"),
            ("Học viên B", "001090000002"),
            ("Học viên C", "001090000003"),
            ("Học viên D", "001090000004"),
        ]
        batch1, removed1 = store.sync_batch_cccd_accounts(
            turn1, remove_empty_placeholders=True, move_to_front=True
        )
        self.assertEqual(len(batch1), 4)
        self.assertEqual(removed1, [])
        self.assertEqual(len(store.accounts), 4)
        turn1_ids = {a.id for a in batch1}

        turn2 = [
            ("Học viên E", "001090000005"),
            ("Học viên F", "001090000006"),
            ("Học viên G", "001090000007"),
            ("Học viên H", "001090000008"),
            ("Học viên I", "001090000009"),
        ]
        batch2, removed2 = store.sync_batch_cccd_accounts(
            turn2, remove_empty_placeholders=True, move_to_front=True
        )
        self.assertEqual(len(batch2), 5)
        self.assertEqual(removed2, [])
        self.assertEqual(len(store.accounts), 9)
        self.assertEqual(len({a.id for a in store.accounts}), 9)
        self.assertEqual(len({a.cccd for a in store.accounts}), 9)
        # Turn 2 accounts placed at the front, turn 1 accounts preserved right after
        self.assertEqual([a.id for a in store.accounts[:5]], [a.id for a in batch2])
        self.assertEqual({a.id for a in store.accounts[5:]}, turn1_ids)


if __name__ == "__main__":
    unittest.main()
