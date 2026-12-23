"""Automatic switch-button and scroll-position pinning across EcoTek lessons."""

from __future__ import annotations

import json
import math
from typing import Optional
from urllib.parse import urlparse

_NON_LESSON_PREFIXES = ("/web/login", "/web/signup", "/web/reset_password")


def is_lesson_url(url: str) -> bool:
    """Return True when url points to an eLearning lesson/slide page."""
    raw = str(url or "").strip()
    if not raw:
        return False
    try:
        path = (urlparse(raw).path or "").lower()
    except Exception:
        return False
    if not path or path == "/":
        return False
    if any(path.startswith(prefix) for prefix in _NON_LESSON_PREFIXES):
        return False
    return ("/slides/slide/" in path) or ("/slide/" in path)


def _safe_float(val: object, default: float = 0.0) -> float:
    try:
        num = float(val)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if math.isnan(num) or math.isinf(num):
        return default
    return num


class ScrollPinState:
    """Stores the pinned switch-button viewport coordinates and scroll offsets."""

    def __init__(self) -> None:
        self.pinned: bool = False
        self.anchored: bool = False
        self.anchor_selector: str = ""
        self.anchor_vx: float = 0.0
        self.anchor_vy: float = 0.0
        self.scroll_x: float = 0.0
        self.scroll_y: float = 0.0
        self.container_hint: str = "window"
        self.ts: float = 0.0

    def clear(self) -> None:
        self.pinned = False
        self.anchored = False
        self.anchor_selector = ""
        self.anchor_vx = 0.0
        self.anchor_vy = 0.0
        self.scroll_x = 0.0
        self.scroll_y = 0.0
        self.container_hint = "window"
        self.ts = 0.0

    def update_from_capture(self, payload: dict) -> bool:
        if not isinstance(payload, dict):
            return False
        new_ts = _safe_float(payload.get("ts"), 0.0)
        if new_ts < self.ts:
            return False

        anchored = bool(payload.get("anchored", False))
        sx = _safe_float(payload.get("scroll_x"), 0.0)
        sy = _safe_float(payload.get("scroll_y"), 0.0)
        if not anchored and abs(sy) <= 15.0 and abs(sx) <= 15.0:
            return False

        self.pinned = True
        self.anchored = anchored
        self.anchor_selector = str(payload.get("anchor_selector") or "")
        self.anchor_vx = _safe_float(payload.get("anchor_vx"), 0.0)
        self.anchor_vy = _safe_float(payload.get("anchor_vy"), 0.0)
        self.scroll_x = max(0.0, sx)
        self.scroll_y = max(0.0, sy)
        self.container_hint = str(payload.get("container_hint") or "window")
        self.ts = new_ts
        return True

    def to_js_dict(self) -> dict:
        return {
            "pinned": bool(self.pinned),
            "anchored": bool(self.anchored),
            "anchor_selector": str(self.anchor_selector),
            "anchor_vx": float(self.anchor_vx),
            "anchor_vy": float(self.anchor_vy),
            "scroll_x": float(self.scroll_x),
            "scroll_y": float(self.scroll_y),
            "container_hint": str(self.container_hint),
            "ts": float(self.ts),
        }


_SHARED_HELPERS_JS = r"""
  if (!window.__ecotekPinHelpers) {
    const NEXT_TEXT_RE = /(?:bài\s*tiếp|tiếp\s*theo|chuyển\s*bài|kế\s*tiếp|next\s*(?:lesson|slide)?)/i;
    const isVisible = (el) => {
      if (!el || !el.getBoundingClientRect) return false;
      const r = el.getBoundingClientRect();
      if (r.width <= 0 || r.height <= 0) return false;
      try {
        if (getComputedStyle(el).visibility === "hidden") return false;
      } catch (e) {}
      return true;
    };
    const isScrollable = (el) => {
      if (!el) return false;
      if (el.scrollHeight <= el.clientHeight + 5 && el.scrollWidth <= el.clientWidth + 5) {
        return false;
      }
      try {
        const st = getComputedStyle(el);
        const oy = st.overflowY || "";
        const ox = st.overflowX || "";
        return (
          oy === "auto" || oy === "scroll" || oy === "overlay"
          || ox === "auto" || ox === "scroll" || ox === "overlay"
          || el.id === "wrapwrap"
        );
      } catch (e) {
        return false;
      }
    };
    const findSwitchButton = (preferredKey) => {
      if (preferredKey && (preferredKey.startsWith("#") || preferredKey.startsWith("."))) {
        try {
          const pref = document.querySelector(preferredKey);
          if (isVisible(pref)) return { el: pref, key: preferredKey };
        } catch (e) {}
      }
      const selectors = [
        "#next-slide-button",
        "#prev-slide-button",
        ".o_wslides_fs_slide_next",
        ".o_wslides_button_complete"
      ];
      for (const sel of selectors) {
        try {
          const el = document.querySelector(sel);
          if (isVisible(el)) return { el, key: sel };
        } catch (e) {}
      }
      try {
        const cands = document.querySelectorAll('button, a.btn, a[href*="/slides/slide/"]');
        for (const el of cands) {
          if (!isVisible(el)) continue;
          const txt = (el.textContent || "").trim();
          if (txt && NEXT_TEXT_RE.test(txt)) {
            return { el, key: "text-next" };
          }
        }
      } catch (e) {}
      try {
        const ect = document.querySelector(".ect_countdown");
        if (isVisible(ect)) return { el: ect, key: ".ect_countdown" };
      } catch (e) {}
      return null;
    };
    const findScrollContainer = (anchorEl, hint) => {
      let cur = anchorEl ? anchorEl.parentElement : null;
      while (cur && cur !== document.body && cur !== document.documentElement) {
        if (isScrollable(cur)) return cur;
        cur = cur.parentElement;
      }
      if (hint && hint !== "window") {
        try {
          const hEl = document.querySelector(hint);
          if (isScrollable(hEl)) return hEl;
        } catch (e) {}
      }
      const wrap = document.getElementById("wrapwrap");
      if (isScrollable(wrap)) return wrap;
      const fsContent = document.querySelector(".o_wslides_fs_content");
      if (isScrollable(fsContent)) return fsContent;
      return document.scrollingElement || document.documentElement;
    };
    const getScrollPos = (container) => {
      const root = document.scrollingElement || document.documentElement;
      if (!container || container === root || container === document.body || container === document.documentElement) {
        return {
          x: window.scrollX || (root ? root.scrollLeft : 0) || 0,
          y: window.scrollY || (root ? root.scrollTop : 0) || 0,
          isRoot: true
        };
      }
      return {
        x: container.scrollLeft || 0,
        y: container.scrollTop || 0,
        isRoot: false
      };
    };
    const containerHint = (container) => {
      if (!container) return "window";
      if (container.id === "wrapwrap") return "#wrapwrap";
      if (container.classList && container.classList.contains("o_wslides_fs_content")) {
        return ".o_wslides_fs_content";
      }
      return "window";
    };
    const captureNow = () => {
      const btn = findSwitchButton(null);
      const container = findScrollContainer(btn ? btn.el : null, null);
      const pos = getScrollPos(container);
      let anchored = false;
      let anchor_selector = "";
      let anchor_vx = 0;
      let anchor_vy = 0;
      if (btn && btn.el) {
        const r = btn.el.getBoundingClientRect();
        if (r.bottom > 0 && r.top < window.innerHeight && r.right > 0 && r.left < window.innerWidth) {
          anchored = true;
          anchor_selector = btn.key;
          anchor_vx = Math.round(r.left);
          anchor_vy = Math.round(r.top);
        }
      }
      const pinned = Boolean(anchored || pos.y > 15 || pos.x > 15);
      return {
        pinned,
        anchored,
        anchor_selector,
        anchor_vx,
        anchor_vy,
        scroll_x: Math.round(pos.x),
        scroll_y: Math.round(pos.y),
        container_hint: containerHint(container),
        ts: Date.now()
      };
    };
    window.__ecotekPinHelpers = {
      findSwitchButton,
      findScrollContainer,
      getScrollPos,
      captureNow
    };
  }
"""

SCROLL_PIN_OBSERVER_JS = (
    "(() => {"
    + _SHARED_HELPERS_JS
    + r"""
  if (window.__ecotekPinObserverInstalled) return;
  window.__ecotekPinObserverInstalled = true;
  let scrollTimer = null;
  const saveSnapshot = () => {
    if (window.__ecotekRestoringPin) return;
    try {
      const snap = window.__ecotekPinHelpers.captureNow();
      if (!snap || !snap.pinned) return;
      window.__ecotek_last_pin = snap;
      try {
        sessionStorage.setItem("__ecotek_pin_v1__", JSON.stringify(snap));
      } catch (e) {}
    } catch (e) {}
  };
  const onScroll = () => {
    if (window.__ecotekRestoringPin) return;
    if (scrollTimer) clearTimeout(scrollTimer);
    scrollTimer = setTimeout(saveSnapshot, 140);
  };
  const onPointerDown = (ev) => {
    if (window.__ecotekRestoringPin) return;
    try {
      const t = ev && ev.target;
      if (t && t.closest && t.closest('a, button, [role="button"], #next-slide-button, #prev-slide-button')) {
        saveSnapshot();
      }
    } catch (e) {}
  };
  window.addEventListener("scroll", onScroll, { passive: true, capture: true });
  document.addEventListener("scroll", onScroll, { passive: true, capture: true });
  document.addEventListener("pointerdown", onPointerDown, { passive: true, capture: true });
})();"""
)

SCROLL_PIN_CAPTURE_JS = r"""(() => {
  try {
    if (window.__ecotek_last_pin && window.__ecotek_last_pin.pinned) {
      return window.__ecotek_last_pin;
    }
    if (window.__ecotekPinHelpers && window.__ecotekPinHelpers.captureNow) {
      return window.__ecotekPinHelpers.captureNow();
    }
  } catch (e) {}
  return { pinned: false };
})();"""


def build_scroll_restore_js(
    pin_dict: Optional[dict], clear_storage: bool = False
) -> str:
    """Build JS to restore the pinned switch-button/scroll position or clear it."""
    if clear_storage:
        return r"""(() => {
  try {
    if (Array.isArray(window.__ecotekPinTimers)) {
      for (const tid of window.__ecotekPinTimers) clearTimeout(tid);
    }
    window.__ecotekPinTimers = [];
    if (typeof window.__ecotekPinCancelCleanup === "function") {
      window.__ecotekPinCancelCleanup();
    }
    window.__ecotekRestoringPin = false;
    window.__ecotek_last_pin = null;
    sessionStorage.removeItem("__ecotek_pin_v1__");
  } catch (e) {}
})();"""

    py_pin_json = json.dumps(pin_dict if pin_dict else None)
    return (
        "(() => {"
        + _SHARED_HELPERS_JS
        + f"const pyPin = {py_pin_json};"
        + r"""
  const cancelActive = () => {
    if (Array.isArray(window.__ecotekPinTimers)) {
      for (const tid of window.__ecotekPinTimers) clearTimeout(tid);
    }
    window.__ecotekPinTimers = [];
    if (typeof window.__ecotekPinCancelCleanup === "function") {
      window.__ecotekPinCancelCleanup();
      window.__ecotekPinCancelCleanup = null;
    }
    window.__ecotekRestoringPin = false;
  };
  cancelActive();

  let ssPin = null;
  try {
    const raw = sessionStorage.getItem("__ecotek_pin_v1__");
    if (raw) ssPin = JSON.parse(raw);
  } catch (e) {}

  let pin = null;
  const pyOk = Boolean(pyPin && pyPin.pinned);
  const ssOk = Boolean(ssPin && ssPin.pinned);
  if (pyOk && ssOk) {
    pin = (Number(ssPin.ts) || 0) >= (Number(pyPin.ts) || 0) ? ssPin : pyPin;
  } else if (ssOk) {
    pin = ssPin;
  } else if (pyOk) {
    pin = pyPin;
  }
  if (!pin || !pin.pinned) return;

  window.__ecotekRestoringPin = true;
  const cancelKeys = new Set(["ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight", "PageUp", "PageDown", "Home", "End", " "]);
  const onUserInput = (ev) => {
    if (ev && ev.type === "keydown" && !cancelKeys.has(ev.key)) return;
    cancelActive();
  };
  const evNames = ["wheel", "touchstart", "mousedown", "keydown"];
  for (const name of evNames) {
    window.addEventListener(name, onUserInput, { passive: true, capture: true });
  }
  window.__ecotekPinCancelCleanup = () => {
    for (const name of evNames) {
      window.removeEventListener(name, onUserInput, { passive: true, capture: true });
    }
  };

  const helpers = window.__ecotekPinHelpers;
  const applyOnce = (isFinal) => {
    if (!window.__ecotekRestoringPin) return;
    try {
      let appliedAnchor = false;
      if (pin.anchored) {
        const btn = helpers.findSwitchButton(pin.anchor_selector);
        if (btn && btn.el) {
          const r = btn.el.getBoundingClientRect();
          const maxW = Math.min(r.width || 40, 60);
          const maxH = Math.min(r.height || 36, 44);
          const tx = Math.max(8, Math.min(window.innerWidth - maxW - 8, Number(pin.anchor_vx) || 0));
          const ty = Math.max(8, Math.min(window.innerHeight - maxH - 8, Number(pin.anchor_vy) || 0));
          const dx = r.left - tx;
          const dy = r.top - ty;
          if (Math.abs(dx) > 1 || Math.abs(dy) > 1) {
            const container = helpers.findScrollContainer(btn.el, pin.container_hint);
            const pos = helpers.getScrollPos(container);
            if (pos.isRoot) {
              window.scrollBy(dx, dy);
            } else {
              container.scrollLeft += dx;
              container.scrollTop += dy;
            }
          }
          appliedAnchor = true;
        }
      }
      if (!appliedAnchor) {
        const container = helpers.findScrollContainer(null, pin.container_hint);
        const pos = helpers.getScrollPos(container);
        const sx = Math.max(0, Number(pin.scroll_x) || 0);
        const sy = Math.max(0, Number(pin.scroll_y) || 0);
        if (pos.isRoot) {
          window.scrollTo(sx, sy);
        } else {
          container.scrollLeft = sx;
          container.scrollTop = sy;
        }
      }
    } catch (e) {}
    if (isFinal) {
      cancelActive();
    }
  };

  const delays = [0, 220, 650, 1300];
  window.__ecotekPinTimers = delays.map((ms, idx) =>
    setTimeout(() => applyOnce(idx === delays.length - 1), ms)
  );
})();"""
    )
