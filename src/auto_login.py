"""Pure-Python state machine for reliable EcoTek WebView2 auto-login."""

from __future__ import annotations

import re

_NON_DIGITS_RE = re.compile(r"\D+")


def normalize_cccd_digits(cccd: object) -> str:
    """Return 12-digit CCCD string if valid, otherwise empty string."""
    digits = _NON_DIGITS_RE.sub("", str(cccd or ""))
    return digits if len(digits) == 12 else ""


def is_canceled_web_error(web_error_status: object) -> bool:
    """Return True if a WebView2 WebErrorStatus represents OperationCanceled."""
    text = str(web_error_status or "").strip().lower()
    if not text:
        return False
    return text == "operationcanceled" or text.endswith(".operationcanceled")


class AutoLoginState:
    """Tracks one account pane's auto-login lifecycle across WebView2 navigations.

    Guarantees:
    - Canceled/superseded navigations (e.g. ``Navigate(LOGIN_URL)`` interrupting
      an initial load of ``DEFAULT_URL``) never abort a pending auto-login.
    - At most one form submission (``login_attempts <= 1``) is ever performed
      per ``begin()`` call so credentials are never submitted repeatedly.
    - At most one transient navigation retry (``nav_retries <= 1``) is
      allowed if loading ``/web/login`` itself fails before any form submission.
    """

    def __init__(self) -> None:
        self.pending_cccd: str = ""
        self.login_status: str = ""  # "" | queued | logging_in | logged_in | error | captcha
        self.login_attempts: int = 0
        self.nav_retries: int = 0
        self.latest_nav_id: int = 0
        self.awaiting_login_nav: bool = False
        self.last_error_reason: str = ""

    def mark_queued(self, cccd: object) -> bool:
        """Mark account as queued for staggered batch login."""
        digits = normalize_cccd_digits(cccd)
        if not digits:
            return False
        self.pending_cccd = digits
        self.login_status = "queued"
        self.login_attempts = 0
        self.nav_retries = 0
        self.awaiting_login_nav = False
        self.last_error_reason = ""
        return True

    def begin(self, cccd: object) -> bool:
        """Start an active auto-login flow targeting the EcoTek login page."""
        digits = normalize_cccd_digits(cccd)
        if not digits:
            return False
        self.pending_cccd = digits
        self.login_status = "logging_in"
        self.login_attempts = 0
        self.nav_retries = 0
        self.awaiting_login_nav = True
        self.last_error_reason = ""
        return True

    def clear(self) -> None:
        """Reset all pending auto-login state."""
        self.pending_cccd = ""
        self.login_status = ""
        self.login_attempts = 0
        self.nav_retries = 0
        self.awaiting_login_nav = False
        self.last_error_reason = ""

    def on_navigation_starting(
        self, nav_id: int, is_redirected: bool = False
    ) -> None:
        """Record the newest top-level navigation ID started by WebView2."""
        try:
            parsed_id = int(nav_id or 0)
        except (TypeError, ValueError):
            parsed_id = 0
        if parsed_id > 0:
            self.latest_nav_id = parsed_id
        if self.awaiting_login_nav and not is_redirected:
            self.awaiting_login_nav = False

    def is_ignored_navigation_failure(
        self, nav_id: int, web_error_status: object = ""
    ) -> bool:
        """Return True if a failed NavigationCompleted event is canceled or stale."""
        if is_canceled_web_error(web_error_status):
            return True
        try:
            parsed_id = int(nav_id or 0)
        except (TypeError, ValueError):
            parsed_id = 0
        if parsed_id > 0 and self.latest_nav_id > 0 and parsed_id != self.latest_nav_id:
            return True
        if self.awaiting_login_nav:
            return True
        return False

    def on_navigation_completed(
        self,
        nav_id: int,
        is_success: bool,
        current_url: str,
        web_error_status: object = "",
        http_status: int = 0,
    ) -> str:
        """Advance auto-login state on NavigationCompleted.

        Returns one of: ``"ignore"``, ``"logged_in"``, ``"retry_nav"``,
        ``"error"``, or ``"submit"``.
        """
        if not self.pending_cccd:
            return "ignore"

        try:
            parsed_id = int(nav_id or 0)
        except (TypeError, ValueError):
            parsed_id = 0

        if not is_success:
            if self.is_ignored_navigation_failure(parsed_id, web_error_status):
                return "ignore"
            err_detail = str(web_error_status or "").strip() or str(http_status or "unknown")
            if self.login_attempts == 0 and self.nav_retries < 1:
                self.nav_retries += 1
                self.awaiting_login_nav = True
                self.login_status = "logging_in"
                self.last_error_reason = f"nav_error:{err_detail}"
                return "retry_nav"
            self.pending_cccd = ""
            self.awaiting_login_nav = False
            self.login_status = "error"
            self.last_error_reason = f"nav_error:{err_detail}"
            return "error"

        if parsed_id > 0 and self.latest_nav_id > 0 and parsed_id != self.latest_nav_id:
            return "ignore"

        url_low = (current_url or "").lower()
        if "/web/login" not in url_low:
            self.pending_cccd = ""
            self.awaiting_login_nav = False
            self.login_status = "logged_in"
            self.last_error_reason = ""
            return "logged_in"

        if self.login_attempts >= 1:
            self.pending_cccd = ""
            self.awaiting_login_nav = False
            self.login_status = "error"
            self.last_error_reason = "returned_to_login_after_submit"
            return "error"

        self.login_attempts = 1
        self.awaiting_login_nav = False
        return "submit"

    def on_submit_js_result(self, status: str, error_text: str = "") -> str:
        """Update state after executing the login form fill/submit script."""
        norm = str(status or "submitted").strip().lower()
        if norm == "captcha":
            self.pending_cccd = ""
            self.awaiting_login_nav = False
            self.login_status = "captcha"
            self.last_error_reason = "captcha"
            return "captcha"
        if norm == "no_form":
            self.pending_cccd = ""
            self.awaiting_login_nav = False
            self.login_status = "logged_in"
            self.last_error_reason = ""
            return "logged_in"
        if norm == "error":
            self.pending_cccd = ""
            self.awaiting_login_nav = False
            self.login_status = "error"
            self.last_error_reason = error_text or "js_error"
            return "error"
        return "submitted"
