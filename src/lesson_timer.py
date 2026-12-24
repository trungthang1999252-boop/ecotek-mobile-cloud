"""Read-only EcoTek lesson countdown probe and countdown state tracker."""

from __future__ import annotations

import json
import math
import time
from typing import Optional

# Strictly read-only probe inspecting the active EcoTek lesson countdown widget,
# DOM fallback, HTML5 <video>/<audio>, or text-voice player without mutating DOM.
LESSON_TIMER_PROBE_JS = r"""(() => {
  const parseClock = (raw) => {
    if (!raw) return null;
    const text = String(raw).trim().toLowerCase();
    if (!text) return null;
    const colon = text.match(/(\d{1,3})\s*:\s*(\d{1,2})(?:\s*:\s*(\d{1,2}))?/);
    if (colon) {
      const a = parseInt(colon[1], 10);
      const b = parseInt(colon[2], 10);
      if (colon[3] !== undefined) {
        const c = parseInt(colon[3], 10);
        return a * 3600 + b * 60 + c;
      }
      return a * 60 + b;
    }
    let total = 0;
    let matched = false;
    const dM = text.match(/(\d+)\s*(?:ngày|days?|d)\b/);
    const hM = text.match(/(\d+)\s*(?:giờ|hours?|hrs?|h)\b/);
    const mM = text.match(/(\d+)\s*(?:phút|minutes?|mins?|m)\b/);
    const sM = text.match(/(\d+)\s*(?:giây|seconds?|secs?|s)\b/);
    if (dM) { total += parseInt(dM[1], 10) * 86400; matched = true; }
    if (hM) { total += parseInt(hM[1], 10) * 3600; matched = true; }
    if (mM) { total += parseInt(mM[1], 10) * 60; matched = true; }
    if (sM) { total += parseInt(sM[1], 10); matched = true; }
    return matched ? total : null;
  };

  const slideKey = String(location.pathname || "");

  // Tier 1: Live Odoo ECTCountdownWidget instance (exact active timer).
  try {
    const rwSvc = window.odoo && window.odoo.__DEBUG__ && window.odoo.__DEBUG__.services
      ? window.odoo.__DEBUG__.services["root.widget"]
      : null;
    if (rwSvc && typeof rwSvc.then === "function" && !window.__ecotek_rw_hooked) {
      window.__ecotek_rw_hooked = true;
      rwSvc.then((inst) => { window.__ecotek_rw_inst = inst; }).catch(() => {});
    }
    const rw = (rwSvc && Array.isArray(rwSvc.publicWidgets)) ? rwSvc : window.__ecotek_rw_inst;
    if (rw && Array.isArray(rw.publicWidgets)) {
      for (const w of rw.publicWidgets) {
        if (!w || !w.el) continue;
        const isEct = (w.el.classList && w.el.classList.contains("ect_countdown"))
          || (w.el.matches && w.el.matches(".ect_countdown"));
        if (!isEct) continue;
        const hasDiff = Array.isArray(w.diff) && w.diff.length > 0;
        const endCalled = Boolean(w.endCountdownCalled);
        // Guard against reading stale HTML data-end-time before /slide/countdown-start/ completes.
        if (!hasDiff && !endCalled) continue;

        if (w.isFinished || endCalled) {
          return {
            found: true,
            source: "ect_countdown",
            remaining_sec: 0,
            total_sec: 0,
            paused: false,
            finished: true,
            slide_key: slideKey
          };
        }

        let diffSec = null;
        if (hasDiff) {
          diffSec = 0;
          for (const u of w.diff) {
            const nb = Number(u && u.nb);
            const nbSec = Number(u && u.nbSeconds);
            if (Number.isFinite(nb) && Number.isFinite(nbSec)) {
              diffSec += Math.max(0, nb) * Math.max(0, nbSec);
            }
          }
        }

        const endTime = Number(w.endTime);
        const nowSec = Date.now() / 1000;
        const deltaEnd = (Number.isFinite(endTime) && endTime > 1e9) ? (endTime - nowSec) : null;
        const hasInactivityPopup = Boolean(document.getElementById("inactivity-popup"));

        if (hasInactivityPopup) {
          const rem = diffSec !== null ? diffSec : (deltaEnd !== null ? Math.max(0, deltaEnd) : 0);
          return {
            found: true,
            source: "ect_countdown",
            remaining_sec: Math.max(0, Math.round(rem)),
            total_sec: 0,
            paused: true,
            finished: false,
            slide_key: slideKey
          };
        }

        if (deltaEnd !== null && deltaEnd <= 86400 * 7) {
          if (document.visibilityState === "hidden" && diffSec !== null && Math.abs(deltaEnd - diffSec) > 3) {
            return {
              found: true,
              source: "ect_countdown",
              remaining_sec: Math.max(0, Math.round(diffSec)),
              total_sec: 0,
              paused: true,
              finished: false,
              slide_key: slideKey
            };
          }
          const rem = Math.max(0, deltaEnd);
          return {
            found: true,
            source: "ect_countdown",
            remaining_sec: Math.round(rem),
            total_sec: 0,
            paused: false,
            finished: deltaEnd <= 0,
            slide_key: slideKey
          };
        }

        if (diffSec !== null) {
          return {
            found: true,
            source: "ect_countdown",
            remaining_sec: Math.max(0, Math.round(diffSec)),
            total_sec: 0,
            paused: false,
            finished: diffSec <= 0,
            slide_key: slideKey
          };
        }
      }
    }
  } catch (e) {}

  // Tier 2: .ect_countdown DOM fallback.
  try {
    const ectEl = document.querySelector(".ect_countdown");
    if (ectEl) {
      const hasInactivityPopup = Boolean(document.getElementById("inactivity-popup"));
      const endMsg = ectEl.querySelector(".ect_countdown_end_message");
      if (endMsg && !endMsg.classList.contains("d-none") && getComputedStyle(endMsg).display !== "none") {
        return {
          found: true,
          source: "ect_dom",
          remaining_sec: 0,
          total_sec: 0,
          paused: false,
          finished: true,
          slide_key: slideKey
        };
      }
      const textWrap = ectEl.querySelector(".ect_countdown_text_wrapper");
      const textEl = ectEl.querySelector(".ect_countdown_text");
      if (textEl && (!textWrap || !textWrap.classList.contains("d-none"))) {
        const sec = parseClock(textEl.textContent);
        if (sec !== null) {
          return {
            found: true,
            source: "ect_dom",
            remaining_sec: Math.max(0, Math.round(sec)),
            total_sec: 0,
            paused: hasInactivityPopup,
            finished: sec <= 0,
            slide_key: slideKey
          };
        }
      }
      const rawEnd = ectEl.dataset ? Number(ectEl.dataset.endTime) : NaN;
      if (Number.isFinite(rawEnd) && rawEnd > 1e9) {
        const delta = rawEnd - (Date.now() / 1000);
        if (delta > 0 && delta <= 86400 * 7) {
          return {
            found: true,
            source: "ect_dom",
            remaining_sec: Math.round(delta),
            total_sec: 0,
            paused: hasInactivityPopup,
            finished: false,
            slide_key: slideKey
          };
        }
        if (delta <= 0 && delta >= -86400 * 30) {
          return {
            found: true,
            source: "ect_dom",
            remaining_sec: 0,
            total_sec: 0,
            paused: false,
            finished: true,
            slide_key: slideKey
          };
        }
      }
    }
  } catch (e) {}

  // Tier 2.5: EcoTek / Odoo already-completed slide detector.
  try {
    const skLow = slideKey.toLowerCase();
    if (skLow.includes("/slides/slide/") || skLow.startsWith("/slide/")) {
      const activeSlide = document.querySelector(
        ".o_wslides_fs_sidebar_list_item.active, .o_wslides_slides_list_slide.active"
      );
      const sidebarDone = Boolean(
        activeSlide && (
          activeSlide.querySelector(".fa-check-circle, .fa-check, .text-success")
          || ["true", "1"].includes(String(activeSlide.getAttribute("data-completed") || "").toLowerCase())
        )
      );
      const badgeDone = Boolean(
        document.querySelector(
          ".o_wslides_js_slide_toggle_is_done .fa-check-circle, .o_wslides_done_button.active, .o_wslides_slide_completed"
        )
      );
      if (sidebarDone || badgeDone) {
        return {
          found: true,
          source: "ect_completed",
          remaining_sec: 0,
          total_sec: 0,
          paused: false,
          finished: true,
          slide_key: slideKey
        };
      }
    }
  } catch (e) {}

  // Tier 3: HTML5 <video>/<audio> elements in top document and same-origin iframes.
  try {
    const mediaList = [];
    const collectMedia = (doc) => {
      if (!doc) return;
      doc.querySelectorAll("video, audio").forEach((m) => mediaList.push(m));
    };
    collectMedia(document);
    document.querySelectorAll("iframe").forEach((f) => {
      try {
        if (f.contentDocument) collectMedia(f.contentDocument);
      } catch (e) {}
    });

    let best = null;
    for (const m of mediaList) {
      const dur = Number(m.duration);
      if (!Number.isFinite(dur) || dur <= 0 || dur > 86400) continue;
      const cur = Number(m.currentTime) || 0;
      const rem = Math.max(0, dur - cur);
      const paused = Boolean(m.paused && !m.ended);
      const finished = Boolean(m.ended || rem <= 0.5);
      const cand = {
        found: true,
        source: "media",
        remaining_sec: finished ? 0 : Math.round(rem),
        total_sec: Math.round(dur),
        paused,
        finished,
        slide_key: slideKey
      };
      if (!paused && !finished) {
        best = cand;
        break;
      }
      if (!best) best = cand;
    }
    if (best) return best;
  } catch (e) {}

  // Tier 4: EcoTek text-voice audio player widget.
  try {
    const tv = document.querySelector(".o_wslides_js_slide_text_voice_start_wrap");
    if (tv) {
      const curEl = tv.querySelector(".current-time");
      const durEl = tv.querySelector(".duration");
      const dur = durEl ? parseClock(durEl.textContent) : null;
      if (dur !== null && dur > 0) {
        const cur = curEl ? (parseClock(curEl.textContent) || 0) : 0;
        const rem = Math.max(0, dur - cur);
        const pauseIcon = tv.querySelector(".pause-icon") || document.querySelector(".pause-icon");
        const isPlaying = Boolean(pauseIcon && getComputedStyle(pauseIcon).display !== "none");
        const finished = rem <= 0.5 && cur >= dur - 0.5;
        return {
          found: true,
          source: "text_voice",
          remaining_sec: finished ? 0 : Math.round(rem),
          total_sec: Math.round(dur),
          paused: !isPlaying && !finished,
          finished,
          slide_key: slideKey
        };
      }
    }
  } catch (e) {}

  return { found: false };
})();"""


def format_duration_mmss(seconds: Optional[int]) -> str:
    """Format seconds into MM:SS or H:MM:SS (returns '--:--' if None)."""
    if seconds is None:
        return "--:--"
    sec = max(0, int(seconds))
    if sec >= 3600:
        return f"{sec // 3600}:{(sec % 3600) // 60:02d}:{sec % 60:02d}"
    return f"{sec // 60:02d}:{sec % 60:02d}"


def parse_probe_result(raw_result: object) -> dict:
    """Decode WebView2 ExecuteScriptAsync JSON string into a probe dict."""
    if raw_result is None:
        return {"found": False}
    data: object = raw_result
    for _ in range(2):
        if not isinstance(data, str):
            break
        text = data.strip()
        if not text or text == "null":
            return {"found": False}
        try:
            data = json.loads(text)
        except (ValueError, TypeError):
            return {"found": False}
    if isinstance(data, dict):
        return data
    return {"found": False}


class LessonTimerState:
    """Tracks live remaining countdown for the currently running lesson."""

    def __init__(self) -> None:
        self.has_lesson: bool = False
        self.source: str = ""
        self.paused: bool = False
        self.finished: bool = False
        self.slide_key: str = ""
        self.total_sec: int = 0
        self._sync_mono: float = 0.0
        self._sync_rem: float = 0.0
        self.finished_at_mono: Optional[float] = None

    def clear(self) -> None:
        self.has_lesson = False
        self.source = ""
        self.paused = False
        self.finished = False
        self.slide_key = ""
        self.total_sec = 0
        self._sync_mono = 0.0
        self._sync_rem = 0.0
        self.finished_at_mono = None

    def update_from_probe(
        self, payload: dict, now_mono: Optional[float] = None
    ) -> None:
        if not isinstance(payload, dict) or not payload.get("found"):
            self.clear()
            return

        now = time.monotonic() if now_mono is None else float(now_mono)
        new_key = str(payload.get("slide_key") or "")
        new_source = str(payload.get("source") or "")

        same_slide = self.has_lesson and new_key == self.slide_key
        was_paused = self.paused
        prev_finish_est = (
            self._sync_mono + max(0.0, self._sync_rem) if same_slide and not was_paused else now
        )

        if not same_slide:
            self.total_sec = 0
            self.finished_at_mono = None

        self.has_lesson = True
        self.source = new_source
        self.slide_key = new_key
        self.paused = bool(payload.get("paused", False))
        self.finished = bool(payload.get("finished", False))

        try:
            raw_rem = float(payload.get("remaining_sec") or 0.0)
        except (TypeError, ValueError):
            raw_rem = 0.0
        if math.isnan(raw_rem) or math.isinf(raw_rem):
            raw_rem = 0.0

        rem = 0.0 if self.finished else max(0.0, raw_rem)
        if rem <= 0.0 and not self.paused:
            self.finished = True

        try:
            raw_tot = float(payload.get("total_sec") or 0.0)
        except (TypeError, ValueError):
            raw_tot = 0.0
        if math.isnan(raw_tot) or math.isinf(raw_tot):
            raw_tot = 0.0

        cand_total = int(math.ceil(max(0.0, raw_tot, rem)))
        self.total_sec = max(self.total_sec, cand_total)
        self._sync_mono = now
        self._sync_rem = rem
        if self.finished:
            if self.finished_at_mono is None:
                self.finished_at_mono = min(now, prev_finish_est)
        else:
            self.finished_at_mono = None

    def remaining_seconds(self, now_mono: Optional[float] = None) -> Optional[int]:
        if not self.has_lesson:
            return None
        if self.finished:
            return 0
        if self.paused:
            return max(0, int(math.floor(self._sync_rem)))
        now = time.monotonic() if now_mono is None else float(now_mono)
        elapsed = max(0.0, now - self._sync_mono)
        return max(0, int(math.floor(self._sync_rem - elapsed)))

    def is_finished(self, now_mono: Optional[float] = None) -> bool:
        if not self.has_lesson:
            return False
        if self.finished:
            return True
        if self.paused:
            return False
        rem = self.remaining_seconds(now_mono=now_mono)
        return rem is not None and rem <= 0

    def progress_ratio(self, now_mono: Optional[float] = None) -> float:
        if not self.has_lesson:
            return 0.0
        if self.is_finished(now_mono=now_mono):
            return 1.0
        if self.total_sec <= 0:
            return 0.0
        rem = self.remaining_seconds(now_mono=now_mono)
        if rem is None:
            return 0.0
        return min(1.0, max(0.0, 1.0 - (rem / float(self.total_sec))))

    def needs_attention(
        self, reminder_minutes: int, now_mono: Optional[float] = None
    ) -> bool:
        if not self.has_lesson:
            return False
        if self.is_finished(now_mono=now_mono) or self.paused:
            return True
        if reminder_minutes <= 0:
            return False
        rem = self.remaining_seconds(now_mono=now_mono)
        return rem is not None and rem <= int(reminder_minutes) * 60

    def format_mmss(self, now_mono: Optional[float] = None) -> str:
        return format_duration_mmss(self.remaining_seconds(now_mono=now_mono))

    def format_short(self, now_mono: Optional[float] = None) -> str:
        if not self.has_lesson:
            return ""
        if self.is_finished(now_mono=now_mono):
            return "00:00✓"
        mmss = self.format_mmss(now_mono=now_mono)
        if self.paused:
            return f"⏸{mmss}"
        return mmss

    def status_note(self, now_mono: Optional[float] = None) -> str:
        if not self.has_lesson:
            return ""
        if self.is_finished(now_mono=now_mono):
            return "✓ Đã hết giờ — chuyển bài!"
        if self.paused:
            return "⏸ Tạm dừng — cần tương tác!"
        return ""

    def priority_sort_key(self, now_mono: Optional[float] = None) -> tuple[int, int]:
        if not self.has_lesson:
            return (3, 999999)
        if self.is_finished(now_mono=now_mono):
            return (0, 0)
        rem = self.remaining_seconds(now_mono=now_mono)
        rem_val = 0 if rem is None else int(rem)
        if self.paused:
            return (1, rem_val)
        return (2, rem_val)

    def finished_timestamp(self, now_mono: Optional[float] = None) -> float:
        """Return monotonic timestamp when the lesson reached 00:00 (FIFO stability)."""
        if self.finished_at_mono is not None:
            return self.finished_at_mono
        return self._sync_mono + max(0.0, self._sync_rem)

    def countdown_sort_key(
        self,
        orig_index: int = 0,
        is_initialized: bool = True,
        now_mono: Optional[float] = None,
    ) -> tuple[int, float, int]:
        """Sort key: finished (00:00 FIFO) -> active/paused ascending remaining -> idle -> uninitialized."""
        idx = int(orig_index)
        if not is_initialized:
            return (3, 0.0, idx)
        if not self.has_lesson:
            return (2, 0.0, idx)
        if self.is_finished(now_mono=now_mono):
            return (0, self.finished_timestamp(now_mono=now_mono), idx)
        rem = self.remaining_seconds(now_mono=now_mono)
        rem_val = 0 if rem is None else int(rem)
        return (1, float(rem_val), idx)


def sort_accounts_by_countdown(accounts, timer_lookup, now_mono: Optional[float] = None) -> list:
    """Return a new account list sorted so 00:00 comes first, then shortest remaining ascending."""
    indexed = []
    for idx, acc in enumerate(accounts):
        is_init, timer = timer_lookup(acc)
        if timer is not None:
            key = timer.countdown_sort_key(
                orig_index=idx,
                is_initialized=bool(is_init),
                now_mono=now_mono,
            )
        elif not is_init:
            key = (3, 0.0, idx)
        else:
            key = (2, 0.0, idx)
        indexed.append((key, acc))
    indexed.sort(key=lambda pair: pair[0])
    return [pair[1] for pair in indexed]
