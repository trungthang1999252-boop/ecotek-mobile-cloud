"""Configuration and account persistence for EcoTek LTX Multi-Session Studio."""

from __future__ import annotations

import json
import math
import os
import re
import secrets
import tempfile
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Optional

DEFAULT_URL = "https://hoclythuyetlaixe.eco-tek.com.vn/"
LOGIN_URL = "https://hoclythuyetlaixe.eco-tek.com.vn/web/login"

LAYOUT_GRID: dict[str, tuple[int, int]] = {
    "1x1": (1, 1),
    "focus": (7, 1),
    "2x1": (2, 1),
    "2x2": (2, 2),
    "3x2": (3, 2),
    "4x2": (4, 2),
    "3x3": (3, 3),
}

FOCUS_SIDE_CAPACITY = 6

LAYOUT_LABELS: dict[str, str] = {
    "1x1": "1×1",
    "focus": "1+N",
    "2x1": "2×1",
    "2x2": "2×2",
    "3x2": "3×2",
    "4x2": "4×2",
    "3x3": "3×3",
}

MIN_ZOOM = 0.4
MAX_ZOOM = 2.0
DEFAULT_GRID_ZOOM = 0.8
_ID_SAFE_RE = re.compile(r"[^a-z0-9]")
_CCCD_12_RE = re.compile(r"(?<!\d)\d{12}(?!\d)")


def clamp_zoom(value: float) -> float:
    """Clamp zoom factor into [MIN_ZOOM, MAX_ZOOM] rounded to 2 decimals."""
    try:
        num = float(value)
    except (TypeError, ValueError):
        return 1.0
    if math.isnan(num) or math.isinf(num):
        return 1.0
    return round(max(MIN_ZOOM, min(MAX_ZOOM, num)), 2)


def _generate_id() -> str:
    return uuid.uuid4().hex[:8]


def _sanitize_id(raw_id: object) -> str:
    text = _ID_SAFE_RE.sub("", str(raw_id or "").lower())
    return text[:16] if len(text) >= 4 else _generate_id()


def normalize_layout_mode(mode: object) -> str:
    text = str(mode or "1x1").strip().lower()
    return text if text in LAYOUT_GRID else "1x1"


def layout_capacity(layout_mode: str) -> int:
    cols, rows = LAYOUT_GRID[normalize_layout_mode(layout_mode)]
    return cols * rows


@dataclass
class AccountItem:
    id: str
    name: str
    note: str = ""
    zoom: float = 1.0
    muted: bool = False
    cccd: str = ""

    def __post_init__(self) -> None:
        self.id = _sanitize_id(self.id)
        self.name = (self.name or "").strip() or "Học viên"
        self.note = (self.note or "").strip()
        self.zoom = clamp_zoom(self.zoom)
        self.muted = bool(self.muted)
        digits = re.sub(r"\D+", "", str(self.cccd or ""))
        self.cccd = digits if len(digits) == 12 else ""

    @property
    def profile_name(self) -> str:
        """Pure ASCII profile name safe for WebView2 CreationProperties.ProfileName."""
        return f"acc_{self.id}"

    @property
    def effective_cccd(self) -> str:
        """Return 12-digit CCCD from explicit field or note."""
        if len(self.cccd) == 12 and self.cccd.isdigit():
            return self.cccd
        m = _CCCD_12_RE.search(self.note or "")
        return m.group(0) if m else ""

    @classmethod
    def from_dict(cls, raw: dict) -> AccountItem:
        return cls(
            id=raw.get("id") or _generate_id(),
            name=str(raw.get("name") or "Học viên"),
            note=str(raw.get("note") or ""),
            zoom=raw.get("zoom", 1.0),
            muted=bool(raw.get("muted", False)),
            cccd=str(raw.get("cccd") or ""),
        )


class ConfigStore:
    """Stores accounts and UI preferences atomically in data/config.json."""

    def __init__(self, data_dir: Path | str) -> None:
        self.data_dir = Path(data_dir)
        self.config_path = self.data_dir / "config.json"
        self.profiles_dir = self.data_dir / "webview_profiles"

        self.accounts: list[AccountItem] = []
        self.active_account_id: str = ""
        self.layout_mode: str = "1x1"
        self.grid_zoom: float = DEFAULT_GRID_ZOOM
        self.sidebar_collapsed: bool = False
        self.window_width: int = 1360
        self.window_height: int = 840
        self.window_maximized: bool = False
        self.mobile_enabled: bool = True
        self.mobile_port: int = 8765
        self.mobile_token: str = ""
        self.reminder_minutes: int = 5
        self.timer_panel_open: bool = True
        self.web_button_boost: bool = True
        self.pin_scroll_enabled: bool = True
        self.auto_sort_by_timer: bool = True

        self.load()

    def _init_defaults(self) -> None:
        self.accounts = [
            AccountItem(id=_generate_id(), name=f"Học viên {idx}", note="")
            for idx in range(1, 5)
        ]
        self.active_account_id = self.accounts[0].id
        self.layout_mode = "1x1"
        self.grid_zoom = DEFAULT_GRID_ZOOM
        self.sidebar_collapsed = False
        self.window_width = 1360
        self.window_height = 840
        self.window_maximized = False
        self.mobile_enabled = True
        self.mobile_port = 8765
        self.mobile_token = secrets.token_urlsafe(12)
        self.reminder_minutes = 5
        self.timer_panel_open = True
        self.web_button_boost = True
        self.pin_scroll_enabled = True
        self.auto_sort_by_timer = True

    def load(self) -> None:
        if not self.config_path.exists():
            self._init_defaults()
            self.save()
            return

        try:
            raw = json.loads(self.config_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            self._init_defaults()
            self.save()
            return

        loaded_accounts: list[AccountItem] = []
        seen_ids: set[str] = set()
        for entry in raw.get("accounts") or []:
            if not isinstance(entry, dict):
                continue
            item = AccountItem.from_dict(entry)
            while item.id in seen_ids:
                item.id = _generate_id()
            seen_ids.add(item.id)
            loaded_accounts.append(item)

        if not loaded_accounts:
            self._init_defaults()
            self.save()
            return

        self.accounts = loaded_accounts
        self.layout_mode = normalize_layout_mode(raw.get("layout_mode", "1x1"))
        self.grid_zoom = clamp_zoom(raw.get("grid_zoom", DEFAULT_GRID_ZOOM))
        self.sidebar_collapsed = bool(raw.get("sidebar_collapsed", False))
        self.window_width = max(900, int(raw.get("window_width", 1360) or 1360))
        self.window_height = max(600, int(raw.get("window_height", 840) or 840))
        self.window_maximized = bool(raw.get("window_maximized", False))
        self.mobile_enabled = bool(raw.get("mobile_enabled", True))
        try:
            raw_port = int(raw.get("mobile_port", 8765) or 8765)
        except (TypeError, ValueError):
            raw_port = 8765
        self.mobile_port = raw_port if 1024 <= raw_port <= 65535 else 8765
        token_val = str(raw.get("mobile_token") or "").strip()
        needs_save = False
        if not token_val:
            token_val = secrets.token_urlsafe(12)
            needs_save = True
        self.mobile_token = token_val
        try:
            rem = int(raw.get("reminder_minutes", 5))
        except (TypeError, ValueError):
            rem = 5
        self.reminder_minutes = rem if (rem == 0 or 1 <= rem <= 60) else 5
        self.timer_panel_open = bool(raw.get("timer_panel_open", True))
        self.web_button_boost = bool(raw.get("web_button_boost", True))
        self.pin_scroll_enabled = bool(raw.get("pin_scroll_enabled", True))
        self.auto_sort_by_timer = bool(raw.get("auto_sort_by_timer", True))

        saved_active = str(raw.get("active_account_id") or "")
        if self.get_account(saved_active) is not None:
            self.active_account_id = saved_active
        else:
            self.active_account_id = self.accounts[0].id
        if needs_save:
            self.save()

    def save(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        payload = {
            "accounts": [asdict(acc) for acc in self.accounts],
            "active_account_id": self.active_account_id,
            "layout_mode": normalize_layout_mode(self.layout_mode),
            "grid_zoom": clamp_zoom(self.grid_zoom),
            "sidebar_collapsed": bool(self.sidebar_collapsed),
            "window_width": max(900, int(self.window_width)),
            "window_height": max(600, int(self.window_height)),
            "window_maximized": bool(self.window_maximized),
            "mobile_enabled": bool(self.mobile_enabled),
            "mobile_port": int(self.mobile_port),
            "mobile_token": str(self.mobile_token),
            "reminder_minutes": int(self.reminder_minutes),
            "timer_panel_open": bool(self.timer_panel_open),
            "web_button_boost": bool(self.web_button_boost),
            "pin_scroll_enabled": bool(self.pin_scroll_enabled),
            "auto_sort_by_timer": bool(self.auto_sort_by_timer),
        }
        encoded = json.dumps(payload, ensure_ascii=False, indent=2)
        fd, tmp_path = tempfile.mkstemp(
            dir=str(self.data_dir), prefix=".config_", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(encoded)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, self.config_path)
        except Exception:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass
            raise

    def get_account(self, acc_id: str) -> Optional[AccountItem]:
        for acc in self.accounts:
            if acc.id == acc_id:
                return acc
        return None

    def get_index(self, acc_id: str) -> int:
        for idx, acc in enumerate(self.accounts):
            if acc.id == acc_id:
                return idx
        return -1

    def add_account(self, name: str, note: str = "") -> AccountItem:
        existing_ids = {acc.id for acc in self.accounts}
        new_id = _generate_id()
        while new_id in existing_ids:
            new_id = _generate_id()
        clean_name = (name or "").strip() or f"Học viên {len(self.accounts) + 1}"
        item = AccountItem(id=new_id, name=clean_name, note=(note or "").strip())
        self.accounts.append(item)
        if not self.active_account_id:
            self.active_account_id = item.id
        self.save()
        return item

    def add_accounts_batch(self, lines: list[str]) -> list[AccountItem]:
        created: list[AccountItem] = []
        existing_ids = {acc.id for acc in self.accounts}
        for raw_line in lines:
            line = (raw_line or "").strip()
            if not line:
                continue
            if "|" in line:
                name_part, note_part = line.split("|", 1)
            else:
                name_part, note_part = line, ""
            name = name_part.strip()
            note = note_part.strip()
            if not name:
                continue
            new_id = _generate_id()
            while new_id in existing_ids:
                new_id = _generate_id()
            existing_ids.add(new_id)
            item = AccountItem(id=new_id, name=name, note=note)
            self.accounts.append(item)
            created.append(item)
        if created:
            if not self.active_account_id:
                self.active_account_id = created[0].id
            self.save()
        return created

    def update_account(self, acc_id: str, name: str, note: str) -> Optional[AccountItem]:
        item = self.get_account(acc_id)
        if item is None:
            return None
        clean_name = (name or "").strip()
        if clean_name:
            item.name = clean_name
        item.note = (note or "").strip()
        self.save()
        return item

    def delete_account(self, acc_id: str) -> bool:
        idx = self.get_index(acc_id)
        if idx < 0:
            return False
        self.accounts.pop(idx)
        if not self.accounts:
            fallback = AccountItem(id=_generate_id(), name="Học viên 1", note="")
            self.accounts.append(fallback)
            self.active_account_id = fallback.id
        elif self.active_account_id == acc_id:
            next_idx = min(idx, len(self.accounts) - 1)
            self.active_account_id = self.accounts[next_idx].id
        self.save()
        return True

    def move_account(self, acc_id: str, delta: int) -> bool:
        idx = self.get_index(acc_id)
        if idx < 0 or delta == 0:
            return False
        new_idx = max(0, min(len(self.accounts) - 1, idx + delta))
        if new_idx == idx:
            return False
        item = self.accounts.pop(idx)
        self.accounts.insert(new_idx, item)
        self.save()
        return True

    def set_active_account(self, acc_id: str, save: bool = False) -> bool:
        if self.get_account(acc_id) is None:
            return False
        self.active_account_id = acc_id
        if save:
            self.save()
        return True

    def set_layout_mode(self, mode: str, save: bool = True) -> str:
        self.layout_mode = normalize_layout_mode(mode)
        if save:
            self.save()
        return self.layout_mode

    def set_grid_zoom(self, zoom: float, save: bool = True) -> float:
        self.grid_zoom = clamp_zoom(zoom)
        if save:
            self.save()
        return self.grid_zoom

    def set_web_button_boost(self, enabled: bool, save: bool = True) -> bool:
        self.web_button_boost = bool(enabled)
        if save:
            self.save()
        return self.web_button_boost

    def set_pin_scroll_enabled(self, enabled: bool, save: bool = True) -> bool:
        self.pin_scroll_enabled = bool(enabled)
        if save:
            self.save()
        return self.pin_scroll_enabled

    def set_auto_sort_by_timer(self, enabled: bool, save: bool = True) -> bool:
        self.auto_sort_by_timer = bool(enabled)
        if save:
            self.save()
        return self.auto_sort_by_timer

    def sync_batch_cccd_accounts(
        self,
        entries: list[tuple[str, str]],
        remove_empty_placeholders: bool = False,
        move_to_front: bool = True,
    ) -> tuple[list[AccountItem], list[str]]:
        """Map unique 12-digit CCCDs strictly 1-to-1 onto accounts without duplicates."""
        clean_entries: list[tuple[str, str]] = []
        seen_cccds: set[str] = set()
        for raw_name, raw_cccd in entries:
            digits = re.sub(r"\D+", "", str(raw_cccd or ""))
            if len(digits) != 12 or digits in seen_cccds:
                continue
            seen_cccds.add(digits)
            name = (raw_name or "").strip()
            clean_entries.append((name, digits))

        if not clean_entries:
            return ([], [])

        existing_by_cccd: dict[str, AccountItem] = {}
        empty_placeholders: list[AccountItem] = []
        for acc in self.accounts:
            eff = acc.effective_cccd
            if eff:
                if eff not in existing_by_cccd:
                    existing_by_cccd[eff] = acc
            elif not acc.note:
                empty_placeholders.append(acc)

        existing_ids = {acc.id for acc in self.accounts}
        batch_accounts: list[AccountItem] = []
        used_ids: set[str] = set()

        for idx, (scanned_name, cccd) in enumerate(clean_entries, start=1):
            acc = existing_by_cccd.get(cccd)
            if acc is not None and acc.id not in used_ids:
                acc.cccd = cccd
                if not acc.note:
                    acc.note = cccd
                if scanned_name and (
                    acc.name.lower().startswith("học viên ") or acc.name == "Học viên"
                ):
                    acc.name = scanned_name
            elif empty_placeholders:
                acc = empty_placeholders.pop(0)
                acc.name = scanned_name or f"Học viên {idx}"
                acc.note = cccd
                acc.cccd = cccd
            else:
                new_id = _generate_id()
                while new_id in existing_ids:
                    new_id = _generate_id()
                existing_ids.add(new_id)
                acc = AccountItem(
                    id=new_id,
                    name=scanned_name or f"Học viên {idx}",
                    note=cccd,
                    cccd=cccd,
                )
            used_ids.add(acc.id)
            batch_accounts.append(acc)

        removed_ids: list[str] = []
        remaining: list[AccountItem] = []
        for acc in self.accounts:
            if acc.id in used_ids:
                continue
            is_empty_ph = (not acc.effective_cccd) and (not acc.note)
            if remove_empty_placeholders and is_empty_ph:
                removed_ids.append(acc.id)
            else:
                remaining.append(acc)

        if move_to_front:
            self.accounts = batch_accounts + remaining
        else:
            kept_map = {acc.id: acc for acc in batch_accounts}
            ordered: list[AccountItem] = []
            seen_ordered: set[str] = set()
            for acc in self.accounts:
                if acc.id in removed_ids:
                    continue
                if acc.id in kept_map:
                    ordered.append(kept_map[acc.id])
                    seen_ordered.add(acc.id)
                else:
                    ordered.append(acc)
                    seen_ordered.add(acc.id)
            for acc in batch_accounts:
                if acc.id not in seen_ordered:
                    ordered.append(acc)
            self.accounts = ordered

        if batch_accounts:
            self.active_account_id = batch_accounts[0].id
        self.save()
        return (batch_accounts, removed_ids)

    def get_visible_slice(
        self,
        layout_mode: str,
        page_index: int,
        accounts_override: Optional[list[AccountItem]] = None,
    ) -> tuple[list[AccountItem], int, int]:
        """Return (visible_accounts, clamped_page_index, total_pages)."""
        source_accounts = (
            list(accounts_override) if accounts_override is not None else self.accounts
        )
        if not source_accounts:
            return ([], 0, 1)
        cap = layout_capacity(layout_mode)
        total_pages = max(1, math.ceil(len(source_accounts) / cap))
        clamped_page = max(0, min(total_pages - 1, int(page_index)))
        start = clamped_page * cap
        end = start + cap
        return (source_accounts[start:end], clamped_page, total_pages)

    def get_focus_slice(
        self,
        active_id: str,
        page_index: int,
        accounts_override: Optional[list[AccountItem]] = None,
    ) -> tuple[Optional[AccountItem], list[AccountItem], int, int]:
        """Return (main_account, side_accounts, clamped_page, total_pages) for focus mode."""
        source_accounts = (
            list(accounts_override) if accounts_override is not None else self.accounts
        )
        if not source_accounts:
            return (None, [], 0, 1)
        main_acc = next((acc for acc in source_accounts if acc.id == active_id), None)
        if main_acc is None:
            main_acc = source_accounts[0]
        others = [acc for acc in source_accounts if acc.id != main_acc.id]
        if not others:
            return (main_acc, [], 0, 1)
        total_pages = max(1, math.ceil(len(others) / FOCUS_SIDE_CAPACITY))
        clamped_page = max(0, min(total_pages - 1, int(page_index)))
        start = clamped_page * FOCUS_SIDE_CAPACITY
        end = start + FOCUS_SIDE_CAPACITY
        return (main_acc, others[start:end], clamped_page, total_pages)

    def set_reminder_minutes(self, minutes: int, save: bool = True) -> int:
        try:
            val = int(minutes)
        except (TypeError, ValueError):
            val = 5
        self.reminder_minutes = val if (val == 0 or 1 <= val <= 60) else 5
        if save:
            self.save()
        return self.reminder_minutes

    def regenerate_mobile_token(self, save: bool = True) -> str:
        """Generate and persist a new URL-safe auth token for the mobile web app."""
        self.mobile_token = secrets.token_urlsafe(12)
        if save:
            self.save()
        return self.mobile_token

    def page_for_account(
        self,
        acc_id: str,
        layout_mode: str,
        accounts_override: Optional[list[AccountItem]] = None,
    ) -> int:
        """Return 0-based grid page index that contains acc_id."""
        norm_mode = normalize_layout_mode(layout_mode)
        if norm_mode == "focus":
            return 0
        if accounts_override is not None:
            idx = next(
                (i for i, acc in enumerate(accounts_override) if acc.id == acc_id),
                -1,
            )
        else:
            idx = self.get_index(acc_id)
        if idx < 0:
            return 0
        cap = layout_capacity(norm_mode)
        return idx // cap
