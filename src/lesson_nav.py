"""Read-only probe and safe click bridge for EcoTek lesson switch buttons."""

from __future__ import annotations

import json
from typing import Optional

_VALID_DIRECTIONS = {"next", "prev"}


def normalize_nav_direction(direction: object) -> Optional[str]:
    """Normalize a lesson switch direction ('next' or 'prev'), or None if invalid."""
    val = str(direction or "").strip().lower()
    return val if val in _VALID_DIRECTIONS else None


def _decode_json_payload(raw_result: object) -> object:
    if raw_result is None:
        return None
    data: object = raw_result
    for _ in range(2):
        if not isinstance(data, str):
            break
        text = data.strip()
        if not text or text == "null":
            return None
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return None
    return data


def parse_nav_probe_result(raw_result: object) -> dict:
    """Decode LESSON_NAV_PROBE_JS output from dict or 1-2x JSON string."""
    data = _decode_json_payload(raw_result)
    if isinstance(data, dict):
        return data
    return {"found": False}


def parse_nav_click_result(raw_result: object) -> dict:
    """Decode build_lesson_nav_click_js output from dict or 1-2x JSON string."""
    data = _decode_json_payload(raw_result)
    if isinstance(data, dict):
        return {
            "clicked": bool(data.get("clicked", False)),
            "reason": str(data.get("reason") or ("ok" if data.get("clicked") else "unknown")),
            "direction": str(data.get("direction") or ""),
            "selector": str(data.get("selector") or ""),
            "label": str(data.get("label") or ""),
        }
    return {
        "clicked": False,
        "reason": "invalid_response",
        "direction": "",
        "selector": "",
        "label": "",
    }


def summarize_batch_lesson_switch(
    results: list[dict],
    direction: str,
    open_count: Optional[int] = None,
) -> dict:
    """Summarize batch lesson-switch click results across all initialized panes."""
    norm = normalize_nav_direction(direction) or ""
    valid = [r for r in results if isinstance(r, dict)]
    total_open = len(results) if open_count is None else max(0, int(open_count))

    if total_open == 0:
        return {
            "ok": False,
            "clicked": False,
            "apply_all": True,
            "switched_count": 0,
            "open_count": 0,
            "skipped_count": 0,
            "reason": "no_open_accounts",
            "label": "",
            "direction": norm,
        }

    switched_count = sum(1 for r in valid if r.get("clicked"))
    skipped_count = max(0, total_open - switched_count)
    clicked = switched_count > 0

    if clicked:
        reason = "ok"
    else:
        reasons = [
            str(r.get("reason") or "").strip()
            for r in valid
            if str(r.get("reason") or "").strip()
        ]
        reason = ""
        for prio in ("disabled", "busy", "hidden", "not_found"):
            if prio in reasons:
                reason = prio
                break
        if not reason:
            reason = reasons[0] if reasons else ("timeout" if len(valid) < total_open else "unknown")

    label = ""
    for r in valid:
        if r.get("clicked"):
            cand = str(r.get("label") or "").strip()
            if cand:
                label = cand
                break
    if not label:
        for r in valid:
            cand = str(r.get("label") or "").strip()
            if cand:
                label = cand
                break

    return {
        "ok": clicked,
        "clicked": clicked,
        "apply_all": True,
        "switched_count": switched_count,
        "open_count": total_open,
        "skipped_count": skipped_count,
        "reason": reason,
        "label": label,
        "direction": norm,
    }


class LessonNavState:
    """Tracks availability, enabled status, and label of EcoTek prev/next lesson buttons."""

    def __init__(self) -> None:
        self.slide_key: str = ""
        self.has_prev: bool = False
        self.can_prev: bool = False
        self.prev_label: str = ""
        self.has_next: bool = False
        self.can_next: bool = False
        self.next_label: str = ""

    def clear(self) -> None:
        self.slide_key = ""
        self.has_prev = False
        self.can_prev = False
        self.prev_label = ""
        self.has_next = False
        self.can_next = False
        self.next_label = ""

    def update_from_probe(self, payload: dict) -> bool:
        """Update state from probe payload. Return True if any tracked field changed."""
        prev_snapshot = (
            self.slide_key,
            self.has_prev,
            self.can_prev,
            self.prev_label,
            self.has_next,
            self.can_next,
            self.next_label,
        )

        if not isinstance(payload, dict) or not payload.get("found"):
            self.clear()
        else:
            self.slide_key = str(payload.get("slide_key") or "")
            prev_info = payload.get("prev") if isinstance(payload.get("prev"), dict) else {}
            next_info = payload.get("next") if isinstance(payload.get("next"), dict) else {}

            p_exists = bool(prev_info.get("exists", False))
            p_visible = bool(prev_info.get("visible", False))
            p_enabled = bool(prev_info.get("enabled", False))
            self.has_prev = p_exists and p_visible
            self.can_prev = self.has_prev and p_enabled
            self.prev_label = str(prev_info.get("label") or "").strip() if self.has_prev else ""

            n_exists = bool(next_info.get("exists", False))
            n_visible = bool(next_info.get("visible", False))
            n_enabled = bool(next_info.get("enabled", False))
            self.has_next = n_exists and n_visible
            self.can_next = self.has_next and n_enabled
            self.next_label = str(next_info.get("label") or "").strip() if self.has_next else ""

        new_snapshot = (
            self.slide_key,
            self.has_prev,
            self.can_prev,
            self.prev_label,
            self.has_next,
            self.can_next,
            self.next_label,
        )
        return new_snapshot != prev_snapshot

    def to_dict(self) -> dict:
        return {
            "has_prev_lesson": bool(self.has_prev),
            "can_prev_lesson": bool(self.can_prev),
            "prev_lesson_label": str(self.prev_label),
            "has_next_lesson": bool(self.has_next),
            "can_next_lesson": bool(self.can_next),
            "next_lesson_label": str(self.next_label),
        }


_SHARED_NAV_HELPERS_JS = r"""
  const NEXT_SELECTORS = [
    "#next-slide-button",
    ".o_wslides_fs_slide_next",
    ".o_wslides_button_complete",
    'a[rel="next"]'
  ];
  const PREV_SELECTORS = [
    "#prev-slide-button",
    ".o_wslides_fs_slide_prev",
    'a[rel="prev"]'
  ];
  const SIDEBAR_EXCLUDE_SELECTOR =
    ".o_wslides_fs_sidebar_list, .o_wslides_fs_sidebar_list_item, .o_wslides_slides_list_slide, .o_wslides_slides_list";
  const NEXT_TEXT_RE = /(?:bài\s*tiếp|tiếp\s*theo|chuyển\s*bài|kế\s*tiếp|bài\s*sau|hoàn\s*thành\s*(?:và|&)\s*tiếp|next\s*(?:lesson|slide)?)/i;
  const PREV_TEXT_RE = /(?:bài\s*trước|trước\s*đó|quay\s*lại\s*bài|prev(?:ious)?\s*(?:lesson|slide)?)/i;

  const cleanLabel = (el) => {
    if (!el) return "";
    const raw = (el.innerText || el.textContent || el.getAttribute("aria-label") || el.getAttribute("title") || "")
      .replace(/\s+/g, " ")
      .trim();
    return raw.slice(0, 60);
  };

  const getDocs = () => {
    const docs = [document];
    try {
      document.querySelectorAll("iframe").forEach((f) => {
        try {
          if (f.contentDocument) docs.push(f.contentDocument);
        } catch (e) {}
      });
    } catch (e) {}
    return docs;
  };

  const unwrapTarget = (el) => {
    if (!el) return null;
    const tag = (el.tagName || "").toUpperCase();
    if (tag === "A" || tag === "BUTTON" || el.getAttribute("role") === "button") {
      return el;
    }
    try {
      const inner = el.querySelectorAll('a, button, [role="button"]');
      if (inner.length === 1) return inner[0];
    } catch (e) {}
    return el;
  };

  const isRendered = (el) => {
    if (!el) return false;
    const doc = el.ownerDocument || document;
    const win = doc.defaultView || window;
    let cur = el;
    while (cur && cur.nodeType === 1) {
      if (cur.hidden) return false;
      try {
        const st = win.getComputedStyle(cur);
        if (st.display === "none" || st.visibility === "hidden") return false;
      } catch (e) {}
      cur = cur.parentElement;
    }
    try {
      const r = el.getBoundingClientRect();
      if (r.width > 0 && r.height > 0) return true;
      // Allow background-hidden WinForms panes where viewport is 0x0 as long as no ancestor hides it.
      if (win.innerWidth === 0 && win.innerHeight === 0) return true;
    } catch (e) {}
    return false;
  };

  const isDisabled = (el) => {
    if (!el) return true;
    if (el.disabled) return true;
    const ariaDis = String(el.getAttribute("aria-disabled") || "").toLowerCase();
    if (ariaDis === "true") return true;
    if (el.classList && (el.classList.contains("disabled") || el.classList.contains("o_disabled"))) {
      return true;
    }
    try {
      if (el.closest && el.closest("fieldset:disabled")) return true;
    } catch (e) {}
    try {
      const doc = el.ownerDocument || document;
      const win = doc.defaultView || window;
      const st = win.getComputedStyle(el);
      if (st.pointerEvents === "none") return true;
    } catch (e) {}
    return false;
  };

  const findButton = (direction) => {
    const selectors = direction === "next" ? NEXT_SELECTORS : PREV_SELECTORS;
    const textRe = direction === "next" ? NEXT_TEXT_RE : PREV_TEXT_RE;
    const docs = getDocs();
    let hiddenMatch = null;

    for (const doc of docs) {
      for (const sel of selectors) {
        try {
          const matches = doc.querySelectorAll(sel);
          for (const rawEl of matches) {
            const el = unwrapTarget(rawEl);
            if (!el) continue;
            if (isRendered(el)) {
              return { el, selector: sel, label: cleanLabel(el), visible: true };
            }
            if (!hiddenMatch) {
              hiddenMatch = { el, selector: sel, label: cleanLabel(el), visible: false };
            }
          }
        } catch (e) {}
      }
    }

    for (const doc of docs) {
      try {
        const cands = doc.querySelectorAll('button, a.btn, [role="button"], a[href*="/slides/slide/"]');
        for (const el of cands) {
          if (el.closest && el.closest(SIDEBAR_EXCLUDE_SELECTOR)) continue;
          const label = cleanLabel(el);
          if (!label || label.length > 48) continue;
          if (!textRe.test(label)) continue;
          if (isRendered(el)) {
            return { el, selector: "text-" + direction, label, visible: true };
          }
          if (!hiddenMatch) {
            hiddenMatch = { el, selector: "text-" + direction, label, visible: false };
          }
        }
      } catch (e) {}
    }

    return hiddenMatch;
  };

  const inspectDirection = (direction) => {
    const match = findButton(direction);
    if (!match || !match.el) {
      return { exists: false, visible: false, enabled: false, label: "", selector: "" };
    }
    const vis = Boolean(match.visible);
    const dis = isDisabled(match.el);
    return {
      exists: true,
      visible: vis,
      enabled: vis && !dis,
      label: match.label || "",
      selector: match.selector || ""
    };
  };
"""


LESSON_NAV_PROBE_JS = (
    "(() => {\n"
    + _SHARED_NAV_HELPERS_JS
    + r"""
  const prev = inspectDirection("prev");
  const next = inspectDirection("next");
  return {
    found: Boolean(prev.exists || next.exists),
    slide_key: String(location.pathname || ""),
    prev,
    next
  };
})();"""
)


def build_lesson_nav_click_js(direction: str) -> str:
    """Build safe click JS that triggers target.click() only if rendered and enabled."""
    norm = normalize_nav_direction(direction)
    if norm is None:
        raise ValueError(f"Invalid lesson navigation direction: {direction!r}")
    dir_js = json.dumps(norm)
    return (
        "(() => {\n"
        + _SHARED_NAV_HELPERS_JS
        + f"\n  const direction = {dir_js};\n"
        + r"""
  const match = findButton(direction);
  if (!match || !match.el) {
    return { clicked: false, reason: "not_found", direction, selector: "", label: "" };
  }
  const target = match.el;
  const selector = match.selector || "";
  const label = match.label || "";
  if (!match.visible || !isRendered(target)) {
    return { clicked: false, reason: "hidden", direction, selector, label };
  }
  if (isDisabled(target)) {
    return { clicked: false, reason: "disabled", direction, selector, label };
  }
  try {
    target.click();
    return { clicked: true, reason: "ok", direction, selector, label };
  } catch (e) {
    return { clicked: false, reason: "click_error", direction, selector, label };
  }
})();"""
    )
