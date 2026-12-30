"""Standalone mobile-first Vietnamese PWA UI for EcoTek Cloud Multi-Session."""

from __future__ import annotations

import html
import json
import urllib.parse


def render_login_html(error_msg: str = "") -> str:
    """Return the mobile-friendly login page when no valid access token/cookie is present."""
    err_html = (
        f'<div class="err-box">{html.escape(error_msg)}</div>'
        if error_msg
        else ""
    )
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
  <meta name="theme-color" content="#0F172A" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="EcoTek Cloud" />
  <link rel="apple-touch-icon" sizes="192x192" href="/icon-192.png" />
  <link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
  <title>EcoTek Cloud — Đăng nhập</title>
  <style>
    * {{ box-sizing: border-box; }}
    html, body {{
      margin: 0; padding: 0; min-height: 100%;
      background: #0B1120; color: #F8FAFC;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}
    body {{
      display: flex; align-items: center; justify-content: center; padding: 20px;
    }}
    .card {{
      width: 100%; max-width: 400px; background: #0F172A;
      border: 1px solid #334155; border-radius: 18px; padding: 24px 20px;
      box-shadow: 0 20px 50px rgba(0, 0, 0, 0.5);
      display: flex; flex-direction: column; gap: 14px;
    }}
    .logo-row {{ display: flex; align-items: center; gap: 12px; }}
    .logo-row img {{ width: 48px; height: 48px; border-radius: 12px; }}
    h1 {{ margin: 0; font-size: 18px; }}
    p {{ margin: 0; font-size: 13px; color: #94A3B8; line-height: 1.45; }}
    label {{ font-size: 12.5px; font-weight: 600; color: #CBD5E1; }}
    input {{
      width: 100%; height: 44px; border-radius: 11px;
      border: 1px solid #334155; background: #020617; color: #F8FAFC;
      padding: 0 14px; font-size: 15px; outline: none;
    }}
    input:focus {{ border-color: #3B82F6; }}
    button {{
      width: 100%; height: 44px; border: none; border-radius: 11px;
      background: #2563EB; color: #fff; font-size: 15px; font-weight: 700;
      cursor: pointer;
    }}
    button:active {{ transform: scale(0.98); }}
    .err-box {{
      background: rgba(239, 68, 68, 0.16); border: 1px solid #EF4444;
      color: #FCA5A5; border-radius: 10px; padding: 10px 12px; font-size: 13px;
    }}
    .hint {{
      background: #020617; border-radius: 10px; padding: 10px 12px;
      font-size: 12px; color: #94A3B8; line-height: 1.5;
    }}
  </style>
</head>
<body>
  <form class="card" method="post" action="/api/auth/login">
    <div class="logo-row">
      <img src="/icon-192.png" alt="EcoTek Cloud" />
      <div>
        <h1>EcoTek Cloud Studio</h1>
        <p>App điện thoại độc lập 24/7</p>
      </div>
    </div>
    {err_html}
    <div style="display:flex;flex-direction:column;gap:6px;">
      <label for="tokenInput">Mã truy cập bảo mật (ECOTEK_ACCESS_TOKEN)</label>
      <input id="tokenInput" name="token" type="password" placeholder="Nhập mã truy cập..." autocomplete="current-password" required autofocus />
    </div>
    <button type="submit">Đăng nhập Cloud App</button>
    <div class="hint">
      • Mở link có sẵn <code>?token=...</code> để tự đăng nhập và lưu phiên.<br/>
      • Trên iPhone (Safari): bấm <b>Chia sẻ → Thêm vào Màn hình chính</b> sau khi đăng nhập.
    </div>
  </form>
</body>
</html>"""


_CLOUD_HTML_TEMPLATE = """<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
  <meta name="theme-color" content="#0F172A" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="EcoTek Cloud" />
  <meta name="mobile-web-app-capable" content="yes" />
  <link rel="manifest" href="/manifest.json?token=__ECOTEK_TOKEN_URL__" />
  <link rel="apple-touch-icon" sizes="192x192" href="/icon-192.png" />
  <link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
  <title>EcoTek Cloud — Học đa tài khoản</title>
  <style>
    :root {
      --bg: #0B1120;
      --surface: #0F172A;
      --surface-2: #1E293B;
      --border: #334155;
      --primary: #2563EB;
      --primary-light: #3B82F6;
      --text: #F8FAFC;
      --muted: #94A3B8;
      --ok: #22C55E;
      --warn: #F59E0B;
      --err: #EF4444;
      --safe-top: env(safe-area-inset-top, 0px);
      --safe-bot: env(safe-area-inset-bottom, 0px);
    }
    * { box-sizing: border-box; -webkit-tap-highlight-color: transparent; }
    html, body {
      margin: 0; padding: 0; height: 100%; overflow: hidden;
      background: var(--bg); color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }
    body {
      display: flex; flex-direction: column;
      padding-top: var(--safe-top);
      padding-bottom: var(--safe-bot);
    }
    button, .btn-like {
      border: none; background: var(--surface-2); color: var(--text);
      border-radius: 10px; font-size: 13.5px; font-weight: 600;
      cursor: pointer; display: inline-flex; align-items: center; justify-content: center;
      transition: transform 0.08s, background 0.12s;
    }
    button:active, .btn-like:active { transform: scale(0.95); background: #334155; }
    button.active { background: var(--primary); color: #fff; }
    button:disabled { opacity: 0.55; cursor: not-allowed; }
    input, textarea {
      background: #020617; color: var(--text); border: 1px solid var(--border);
      border-radius: 9px; padding: 8px 10px; font-size: 14px; outline: none;
      font-family: inherit;
    }
    input:focus, textarea:focus { border-color: var(--primary-light); }

    /* Header */
    .topbar {
      background: var(--surface); border-bottom: 1px solid #1E293B;
      padding: 6px 8px; display: flex; flex-direction: column; gap: 6px;
      flex-shrink: 0; z-index: 20;
    }
    .row { display: flex; align-items: center; gap: 6px; }
    .title-wrap {
      display: flex; align-items: center; gap: 6px; flex: 1; min-width: 0;
    }
    .dot {
      width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0; background: #64748B;
    }
    .dot.ready { background: var(--ok); }
    .dot.loading { background: var(--warn); }
    .dot.sleeping { background: #38BDF8; box-shadow: 0 0 6px rgba(56, 189, 248, 0.7); }
    .dot.error { background: var(--err); }
    .acc-title {
      font-size: 13px; font-weight: 700; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; flex: 1; min-width: 0;
    }
    .clock-badge {
      flex-shrink: 0; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px; font-weight: 700; padding: 2px 6px; border-radius: 6px;
      background: var(--surface-2); color: #93C5FD;
    }
    .clock-badge.attn {
      background: rgba(180, 83, 9, 0.45); color: #FDE047; border: 1px solid var(--warn);
    }
    .seg {
      display: flex; background: #020617; padding: 2px; border-radius: 10px; gap: 2px;
      flex-shrink: 0;
    }
    .seg button {
      padding: 5px 7px; font-size: 11.5px; border-radius: 8px; background: transparent; color: var(--muted);
    }
    .seg button.active { background: var(--primary); color: #fff; }
    .nav-bar { display: flex; align-items: center; gap: 4px; }
    .nav-bar button { flex: 1; height: 34px; font-size: 15px; border-radius: 9px; }
    #btnMenu { width: 30px; height: 30px; flex-shrink: 0; font-size: 16px; padding: 0; }

    #reconnectBanner {
      display: none; align-items: center; justify-content: center; gap: 8px;
      background: #92400E; color: #FEF3C7; padding: 5px 10px;
      font-size: 12px; font-weight: 600; flex-shrink: 0;
    }

    /* Main stage */
    .stage {
      position: relative; flex: 1; min-height: 0; overflow: hidden; background: #020617;
      display: flex; align-items: center; justify-content: center;
    }
    #singleView {
      position: relative; width: 100%; height: 100%;
      display: flex; align-items: center; justify-content: center;
      touch-action: none; user-select: none; overflow: hidden;
    }
    #singleView.fit-width { overflow-y: auto; align-items: flex-start; touch-action: pan-y; }
    #liveImg {
      max-width: 100%; max-height: 100%; width: 100%; height: 100%;
      object-fit: contain; display: block; background: #020617; pointer-events: auto;
    }
    #singleView.fit-width #liveImg { width: 100%; height: auto; max-height: none; object-fit: unset; }
    .placeholder {
      position: absolute; inset: 0; display: flex; flex-direction: column;
      align-items: center; justify-content: center; padding: 24px;
      text-align: center; color: var(--muted); gap: 10px; background: rgba(2, 6, 23, 0.85);
    }
    .ph-clock {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 32px; font-weight: 800; color: #38BDF8; letter-spacing: 0.04em;
    }
    .ph-actions {
      display: flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: 8px;
    }
    #btnWakeActive {
      height: 38px; padding: 0 16px; background: var(--primary); color: #fff;
      border-radius: 10px; font-size: 13.5px; display: none;
    }
    .ripple {
      position: absolute; width: 36px; height: 36px; margin-left: -18px; margin-top: -18px;
      border-radius: 50%; border: 3px solid var(--primary-light);
      background: rgba(59, 130, 246, 0.25); pointer-events: none;
      animation: rip 0.45s ease-out forwards;
    }
    @keyframes rip {
      from { transform: scale(0.4); opacity: 1; }
      to { transform: scale(1.6); opacity: 0; }
    }
    .scroll-fab {
      position: absolute; right: 10px; bottom: 14px; display: flex; flex-direction: column; gap: 8px;
      z-index: 15;
    }
    .scroll-fab button {
      width: 40px; height: 40px; border-radius: 50%;
      background: rgba(15, 23, 42, 0.85); border: 1px solid #475569;
      font-size: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.45);
    }

    /* Persistent Thumb-Zone Batch Action Dock */
    .batch-dock {
      background: #0F172A; border-top: 1px solid #1E293B;
      padding: 6px 8px; display: flex; align-items: stretch; gap: 6px;
      flex-shrink: 0; z-index: 18;
    }
    .batch-btn {
      min-height: 40px; padding: 4px 8px; border-radius: 11px;
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px;
      border: 1px solid #334155; background: #1E293B; color: var(--text);
      line-height: 1.15; text-align: center;
    }
    .batch-btn .batch-main {
      font-size: 13px; font-weight: 700; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; max-width: 100%;
    }
    .batch-btn .batch-sub {
      font-size: 10.5px; font-weight: 600; opacity: 0.88; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; max-width: 100%;
    }
    .batch-btn.batch-courses {
      flex: 1; background: linear-gradient(135deg, #1E3A8A, #312E81);
      border-color: #6366F1; color: #fff;
    }
    .batch-btn.batch-courses.is-empty {
      background: #1E293B; border-color: #334155; color: #CBD5E1;
    }
    .batch-btn.batch-next {
      flex: 1.15;
    }
    .batch-btn.is-locked {
      background: #1E293B; border-color: #334155; color: #94A3B8;
    }
    .batch-btn.ready {
      background: linear-gradient(135deg, #0284C7, #2563EB);
      border-color: #38BDF8; color: #fff;
    }
    .batch-btn.done {
      background: linear-gradient(135deg, #15803D, #16A34A);
      border-color: #4ADE80; color: #fff;
      animation: pulseReady 1.8s ease-in-out infinite;
    }
    @keyframes pulseReady {
      0%, 100% { box-shadow: 0 0 0 0 rgba(74, 222, 128, 0.35); }
      50% { box-shadow: 0 0 0 5px rgba(74, 222, 128, 0); }
    }
    @media (max-width: 360px) {
      .batch-dock { padding: 5px 6px; gap: 4px; }
      .batch-btn { padding: 4px 6px; }
      .batch-btn .batch-main { font-size: 11px; }
      .batch-btn .batch-sub { font-size: 9.5px; }
    }

    /* Grid View */
    #gridView {
      display: none; width: 100%; height: 100%; overflow-y: auto;
      padding: 8px; grid-template-columns: repeat(2, 1fr); gap: 8px; align-content: start;
    }
    .grid-card {
      position: relative; background: var(--surface); border: 2px solid #1E293B; border-radius: 12px;
      overflow: hidden; display: flex; flex-direction: column; cursor: pointer;
    }
    .grid-card.active { border-color: var(--primary-light); }
    .grid-card.sleeping { border-color: #0284C7; }
    .grid-card.attn { border-color: var(--warn); }
    .grid-thumb-wrap { position: relative; width: 100%; aspect-ratio: 16 / 10; background: #020617; }
    .grid-thumb { width: 100%; height: 100%; object-fit: cover; display: block; }
    .grid-idle-badge {
      position: absolute; inset: 0; display: flex; flex-direction: column; align-items: center; justify-content: center;
      padding: 8px; text-align: center; font-size: 11.5px; color: var(--muted);
      background: rgba(2, 6, 23, 0.72);
    }
    .grid-sleep-clock {
      margin-top: 4px; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 14px; font-weight: 800; color: #7DD3FC;
    }
    .grid-meta {
      padding: 6px 8px; display: flex; align-items: center; gap: 5px;
      font-size: 12px; font-weight: 600;
    }
    .grid-meta .name { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .grid-meta .elapsed { font-size: 11px; color: var(--muted); flex-shrink: 0; font-family: ui-monospace, monospace; }
    .grid-card.attn .grid-meta .elapsed { color: #FDE68A; }

    /* Timer View */
    #timerView, #progressView, #accountsView {
      display: none; width: 100%; height: 100%; overflow-y: auto;
      padding: 10px; flex-direction: column; gap: 10px;
    }
    .pv-student-card {
      background: var(--surface); border: 1.5px solid #1E293B; border-radius: 12px;
      padding: 10px 12px; display: flex; flex-direction: column; gap: 7px;
    }
    .pv-student-meta {
      display: flex; align-items: center; justify-content: space-between; gap: 6px;
      font-size: 11.5px; color: #94A3B8; padding: 2px 0;
    }
    .pv-daily-time {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-weight: 700; color: #7DD3FC;
    }
    .pv-daily-time.limit { color: #FDE047; }
    .pv-course-row {
      display: flex; flex-direction: column; gap: 3px; padding: 6px 8px;
      background: #020617; border: 1px solid #1E293B; border-radius: 8px;
    }
    .pv-course-top {
      display: flex; align-items: center; justify-content: space-between; gap: 8px; font-size: 12px;
    }
    .pv-course-title {
      flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; color: #E2E8F0;
    }
    .pv-course-pct {
      flex-shrink: 0; font-weight: 700; font-size: 11.5px; color: #93C5FD; font-family: ui-monospace, monospace;
    }
    .pv-course-pct.done { color: #4ADE80; }
    .pv-bar-track { width: 100%; height: 6px; border-radius: 4px; background: #1E293B; overflow: hidden; }
    .pv-bar-fill { height: 100%; background: #3B82F6; transition: width 0.25s; }
    .pv-bar-fill.done { background: #22C55E; }
    .panel-card {
      background: var(--surface); border: 1px solid #1E293B; border-radius: 12px;
      padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; flex-shrink: 0;
    }
    .timer-list { display: flex; flex-direction: column; gap: 8px; }
    .timer-card {
      background: var(--surface); border: 2px solid #1E293B; border-radius: 12px;
      padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; cursor: pointer;
    }
    .timer-card.active { border-color: var(--primary-light); background: rgba(30, 58, 138, 0.35); }
    .timer-card.attn { border-color: var(--warn); }
    .timer-card.done { border-color: var(--ok); }
    .timer-card.paused { border-color: #FB923C; }
    .timer-top { display: flex; align-items: center; gap: 8px; }
    .timer-name {
      flex: 1; font-size: 14px; font-weight: 700; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis;
    }
    .timer-mmss {
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 18px; font-weight: 800; color: #93C5FD; flex-shrink: 0;
    }
    .timer-card.attn .timer-mmss { color: #FDE047; }
    .timer-card.done .timer-mmss { color: #4ADE80; }
    .timer-card.paused .timer-mmss { color: #FB923C; }
    .timer-card.idle .timer-mmss { color: var(--muted); }
    .timer-sub { display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--muted); }
    .timer-page { flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .timer-done-btn {
      height: 28px; padding: 0 9px; font-size: 12px; border-radius: 8px; flex-shrink: 0;
      background: #064E3B; color: #6EE7B7; border: 1px solid #059669;
    }
    .timer-done-btn.undo {
      background: #1E293B; color: #CBD5E1; border-color: #475569;
    }
    .timer-del-btn, .pv-del-btn {
      height: 28px; padding: 0 8px; font-size: 11.5px; border-radius: 8px; flex-shrink: 0;
      background: #3F1D24; color: #FECACA; border: 1px solid #7F1D1D;
    }
    .pv-del-btn { height: 26px; }
    .timer-del-btn.confirming, .pv-del-btn.confirming {
      background: #DC2626; color: #FFFFFF; border-color: #EF4444; font-weight: 700;
    }
    .qp-section-title { font-size: 12px; font-weight: 700; color: #93C5FD; margin-top: 4px; }
    .qp-chips { display: flex; flex-wrap: wrap; gap: 6px; max-height: 185px; overflow-y: auto; padding: 2px 0; }
    .qp-chip {
      height: 30px; padding: 0 10px; border-radius: 16px; font-size: 12px;
      background: #1E293B; color: #CBD5E1; border: 1px solid #334155;
      display: inline-flex; align-items: center; gap: 5px;
    }
    .qp-chip.selected {
      background: #065F46; color: #ECFDF5; border-color: #10B981; font-weight: 700;
    }
    .prog-track { width: 100%; height: 5px; border-radius: 3px; background: #020617; overflow: hidden; }
    .prog-fill { height: 100%; width: 0%; background: var(--primary-light); transition: width 0.3s; }
    .timer-card.attn .prog-fill { background: var(--warn); }
    .timer-card.done .prog-fill { background: var(--ok); }
    .timer-card.paused .prog-fill { background: #FB923C; }

    /* Accounts & CCCD View */
    .badge {
      font-size: 11px; font-weight: 700; padding: 2px 7px; border-radius: 6px;
      background: var(--surface-2); color: var(--muted); flex-shrink: 0;
    }
    .badge.ok { background: rgba(21, 128, 61, 0.35); color: #86EFAC; }
    .badge.warn { background: rgba(180, 83, 9, 0.35); color: #FDE047; }
    .badge.err { background: rgba(185, 28, 28, 0.35); color: #FCA5A5; }
    .badge.info { background: rgba(37, 99, 235, 0.3); color: #93C5FD; }
    .badge.sleep { background: rgba(14, 165, 233, 0.25); color: #7DD3FC; }
    .cccd-row {
      background: #020617; border: 1px solid #1E293B; border-radius: 10px;
      padding: 8px; display: flex; flex-direction: column; gap: 6px;
    }
    .cccd-crop {
      max-width: 100%; max-height: 46px; object-fit: contain;
      background: #fff; border-radius: 6px; padding: 2px;
    }
    .acc-card {
      background: var(--surface); border: 1.5px solid #1E293B; border-radius: 12px;
      padding: 10px; display: flex; flex-direction: column; gap: 7px;
    }
    .acc-card.active { border-color: var(--primary-light); }
    .acc-actions {
      display: flex; flex-wrap: wrap; gap: 5px;
    }
    .acc-actions button {
      height: 30px; padding: 0 9px; font-size: 12px; border-radius: 8px;
    }

    /* Keyboard drawer */
    #kbdBar {
      display: none; background: var(--surface); border-top: 1px solid var(--border);
      padding: 6px 8px; gap: 6px; align-items: center; flex-shrink: 0;
    }
    #kbdInput { flex: 1; min-width: 0; height: 36px; font-size: 15px; }
    #kbdBar button { height: 36px; padding: 0 10px; font-size: 13px; flex-shrink: 0; }
    #kbdSend { background: var(--primary); color: #fff; }

    /* Bottom switcher */
    .bottombar {
      background: var(--surface); border-top: 1px solid #1E293B;
      padding: 6px 8px; display: flex; align-items: center; gap: 5px; flex-shrink: 0;
    }
    .pill-scroll {
      flex: 1; display: flex; gap: 6px; overflow-x: auto; padding-bottom: 1px; scrollbar-width: none;
    }
    .pill-scroll::-webkit-scrollbar { display: none; }
    .acc-pill {
      flex-shrink: 0; height: 36px; padding: 0 11px; border-radius: 18px;
      background: var(--surface-2); color: var(--muted); font-size: 12.5px;
      font-weight: 600; gap: 6px; border: 1px solid transparent;
    }
    .acc-pill.active { background: rgba(37, 99, 235, 0.25); color: #fff; border-color: var(--primary-light); }
    .acc-pill.attn:not(.active) { border-color: var(--warn); color: #FDE68A; background: rgba(180, 83, 9, 0.25); }
    .acc-pill.done:not(.active) { border-color: var(--ok); color: #BBF7D0; background: rgba(21, 128, 61, 0.35); }

    /* Modals */
    .modal-bg {
      display: none; position: fixed; inset: 0; background: rgba(2, 6, 23, 0.72);
      z-index: 50; align-items: flex-end; justify-content: center;
    }
    .sheet {
      width: 100%; max-width: 480px; background: var(--surface);
      border-top-left-radius: 18px; border-top-right-radius: 18px;
      border: 1px solid var(--border); padding: 14px 16px calc(18px + var(--safe-bot));
      display: flex; flex-direction: column; gap: 10px; max-height: 86vh; overflow-y: auto;
    }
    .sheet h3 { margin: 0; font-size: 15px; }
    .course-list {
      display: flex; flex-direction: column; gap: 6px; max-height: 44vh; overflow-y: auto;
    }
    .course-scope-seg {
      display: grid; grid-template-columns: 1fr 1fr; gap: 4px;
      background: #020617; padding: 3px; border-radius: 12px; border: 1px solid #1E293B;
    }
    .course-scope-seg button {
      height: 36px; font-size: 12.5px; border-radius: 9px; background: transparent; color: var(--muted);
      padding: 0 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }
    .course-scope-seg button.active {
      background: var(--primary); color: #fff;
    }
    .course-group {
      display: flex; flex-direction: column; gap: 4px;
    }
    .course-row {
      display: flex; align-items: stretch; gap: 6px;
    }
    .course-item {
      flex: 1; min-width: 0; min-height: 48px; justify-content: space-between; text-align: left; padding: 10px 12px;
      border-radius: 10px; background: #020617; border: 1px solid #1E293B;
      color: var(--text); font-size: 13px; gap: 8px;
    }
    .course-item.current {
      border-color: var(--ok); background: rgba(21, 128, 61, 0.28); color: #DCFCE7;
    }
    .course-expand-btn {
      flex-shrink: 0; min-width: 68px; min-height: 48px; padding: 0 9px;
      border-radius: 10px; background: #0F172A; border: 1px solid #1E293B;
      color: #93C5FD; font-size: 11.5px; font-weight: 600; white-space: nowrap;
    }
    .course-expand-btn.open {
      background: #1E3A8A; border-color: #3B82F6; color: #fff;
    }
    .lesson-sublist {
      margin: 2px 0 6px 12px; padding-left: 10px; border-left: 2px solid #1E293B;
      display: flex; flex-direction: column; gap: 4px;
    }
    .lesson-subitem {
      width: 100%; min-height: 38px; padding: 7px 10px; border-radius: 8px;
      background: #0B1222; border: 1px solid #1E293B; color: var(--text);
      font-size: 12px; display: flex; justify-content: space-between; align-items: center;
      text-align: left; gap: 8px;
    }
    .lesson-subitem.current {
      border-color: var(--ok); background: rgba(21, 128, 61, 0.28); color: #DCFCE7;
    }
    .lesson-sub-title {
      flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.3;
    }
    .lesson-badge {
      flex-shrink: 0; font-size: 10.5px; padding: 2px 6px; border-radius: 999px;
      background: rgba(59, 130, 246, 0.22); color: #93C5FD; font-weight: 600; white-space: nowrap;
    }
    .lesson-badge.done {
      background: rgba(22, 163, 74, 0.25); color: #86EFAC;
    }
    .lesson-overview-btn {
      width: 100%; min-height: 34px; padding: 6px 10px; border-radius: 8px;
      background: transparent; border: 1px dashed #334155; color: var(--muted);
      font-size: 11.5px; justify-content: flex-start; text-align: left;
    }
    .course-main {
      flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; text-align: left;
    }
    .course-title {
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
      overflow: hidden; line-height: 1.3; text-align: left;
    }
    .course-sub {
      font-size: 11px; color: var(--muted); font-weight: 500;
    }
    .course-pct {
      flex-shrink: 0; font-size: 11.5px; color: #93C5FD; font-family: ui-monospace, monospace;
    }
    .course-item.current .course-pct { color: #86EFAC; }
    .health-box {
      background: #020617; border: 1px solid #1E293B; border-radius: 10px;
      padding: 9px 11px; font-size: 12px; color: #CBD5E1; line-height: 1.5;
    }
    .guide {
      background: #020617; border-radius: 10px; padding: 10px 12px;
      font-size: 12.5px; line-height: 1.5; color: var(--muted);
    }
    .version-meta { font-size: 11.5px; color: var(--muted); text-align: center; }
    /* Pro Command Center additions */
    .kpi-grid {
      display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6px;
    }
    .kpi-pill {
      background: #020617; border: 1px solid #1E293B; border-radius: 9px;
      padding: 6px 7px; display: flex; flex-direction: column; gap: 2px; min-width: 0;
    }
    .kpi-label { font-size: 10px; color: var(--muted); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
    .kpi-val { font-size: 13px; font-weight: 800; color: #E2E8F0; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
    .kpi-val.ok { color: #4ADE80; }
    .kpi-val.info { color: #7DD3FC; }
    .kpi-val.warn { color: #FDE047; }
    .strat-seg {
      display: grid; grid-template-columns: repeat(3, 1fr); gap: 4px;
      background: #020617; border: 1px solid #1E293B; border-radius: 9px; padding: 3px;
    }
    .strat-seg button {
      height: 30px; font-size: 11.5px; border-radius: 7px;
      background: transparent; color: var(--muted); border: 0;
    }
    .strat-seg button.active {
      background: var(--primary); color: #fff; font-weight: 700;
    }
    .timer-prio-btn {
      height: 28px; padding: 0 8px; font-size: 11.5px; border-radius: 8px; flex-shrink: 0;
      background: #1E3A8A; color: #DBEAFE; border: 1px solid #3B82F6;
    }
    .activity-card {
      background: var(--surface); border: 1px solid #1E293B; border-radius: 12px;
      padding: 10px; display: flex; flex-direction: column; gap: 7px;
    }
    .activity-list {
      display: flex; flex-direction: column; gap: 5px; max-height: 220px; overflow-y: auto;
    }
    .activity-row {
      display: flex; align-items: flex-start; gap: 7px; font-size: 11.5px; line-height: 1.35;
      background: #020617; border: 1px solid #1E293B; border-radius: 8px; padding: 6px 8px;
    }
    .activity-msg { flex: 1; min-width: 0; color: #E2E8F0; word-break: break-word; }
    .activity-time { flex-shrink: 0; font-size: 10.5px; color: var(--muted); font-family: ui-monospace, monospace; }
    .filter-chips { display: flex; flex-wrap: wrap; gap: 5px; }
    .filter-chip {
      height: 28px; padding: 0 9px; border-radius: 14px; font-size: 11.5px;
      background: #0F172A; color: var(--muted); border: 1px solid #334155;
    }
    .filter-chip.active { background: var(--primary); color: #fff; border-color: var(--primary-light); font-weight: 700; }
    .search-input {
      width: 100%; height: 34px; font-size: 13px; border-radius: 9px;
      background: #020617; border: 1px solid #334155; color: var(--text); padding: 0 10px;
    }
    .ram-track {
      width: 100%; height: 7px; border-radius: 4px; background: #1E293B;
      overflow: hidden; margin: 5px 0 4px;
    }
    .ram-fill { height: 100%; width: 0%; background: #22C55E; transition: width 0.3s, background 0.3s; }
    .ram-fill.warn { background: #F59E0B; }
    .ram-fill.crit { background: #EF4444; }
    .health-pills { display: flex; flex-wrap: wrap; gap: 5px; margin-top: 6px; }
    .health-pill {
      font-size: 10.5px; padding: 2px 7px; border-radius: 6px;
      background: #0F172A; border: 1px solid #334155; color: #CBD5E1;
    }
    .toast {
      position: fixed; left: 50%; top: 96px; transform: translateX(-50%);
      background: rgba(15, 23, 42, 0.95); border: 1px solid var(--border);
      color: var(--text); padding: 7px 14px; border-radius: 20px;
      font-size: 12.5px; z-index: 70; display: none; pointer-events: none;
    }
  </style>
</head>
<body>
  <div class="topbar">
    <div class="row">
      <div class="title-wrap">
        <span id="activeDot" class="dot"></span>
        <span id="activeTitle" class="acc-title">Đang kết nối Cloud...</span>
        <span id="activeClock" class="clock-badge">--:--</span>
      </div>
      <div class="seg">
        <button id="modeSingle" class="active" type="button">Học</button>
        <button id="modeGrid" type="button">Lưới</button>
        <button id="modeTimer" type="button">Giờ</button>
        <button id="modeProgress" type="button">%</button>
        <button id="modeAccounts" type="button">TK</button>
      </div>
      <button id="btnMenu" type="button" title="Tùy chọn">⋯</button>
    </div>
    <div id="singleNavBar" class="nav-bar">
      <button id="btnBack" type="button" title="Quay lại">←</button>
      <button id="btnReload" type="button" title="Tải lại">↻</button>
      <button id="btnFit" type="button" title="Vừa khung / Phóng ngang">🔍</button>
      <button id="btnKbd" type="button" title="Nhập chữ">⌨️</button>
    </div>
  </div>

  <div id="reconnectBanner">⏳ Đang kết nối lại máy chủ Cloud (nếu mới thức dậy xin chờ vài giây)...</div>

  <div class="stage">
    <div id="singleView">
      <img id="liveImg" alt="Màn hình tài khoản" draggable="false" />
      <div id="placeholder" class="placeholder">
        <div id="phText">Đang kết nối phiên học trên Cloud...</div>
        <div id="phClock" class="ph-clock" style="display:none;">--:--</div>
        <div class="ph-actions">
          <button id="btnWakeActive" type="button">▶ Mở phiên học này</button>
        </div>
        <div id="phSubNote" style="font-size:12px;">Chạm trực tiếp vào màn hình để bấm. Vuốt dọc hoặc dùng nút ▲/▼ để cuộn.</div>
      </div>
      <div class="scroll-fab">
        <button id="btnScrollUp" type="button" aria-label="Cuộn lên">▲</button>
        <button id="btnScrollDown" type="button" aria-label="Cuộn xuống">▼</button>
      </div>
    </div>

    <div id="gridView"></div>

    <div id="timerView">
      <div class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">🤖 Học tự động 24/7</span>
          <span id="rotationStatusBadge" class="badge">Sẵn sàng</span>
        </div>
        <div id="rotationStatusLine" style="font-size:12px;color:#7DD3FC;line-height:1.4;">
          Tự xoay vòng, tự qua bài &amp; tự qua môn đang chạy ngầm.
        </div>
        <div class="row">
          <button id="btnStartRotateNow" type="button" style="flex:1.1;height:36px;font-size:13px;">▶ Tự học ngay</button>
          <button id="btnQuickProgress" type="button" style="flex:1;height:36px;font-size:12.5px;background:#065F46;color:#ECFDF5;border:1px solid #10B981;">⚡ Đánh dấu nhanh</button>
        </div>
        <div class="strat-seg" title="Chiến lược xếp thứ tự xoay vòng tự động">
          <button id="btnStratOrder" type="button" class="active">Thứ tự</button>
          <button id="btnStratSmart" type="button">🧠 Thông minh</button>
          <button id="btnStratFinish" type="button">🏁 Về đích</button>
        </div>
      </div>
      <div id="timerList" class="timer-list"></div>
      <div id="activityCard" class="activity-card">
        <div class="row" style="justify-content:space-between;">
          <button id="btnToggleActivity" type="button" style="background:transparent;border:0;padding:0;font-size:13px;font-weight:700;color:var(--text);">📜 Nhật ký 24/7 ▾</button>
          <button id="btnRefreshActivity" type="button" style="height:26px;padding:0 9px;font-size:11.5px;">↻ Làm mới</button>
        </div>
        <div id="activityList" class="activity-list"></div>
      </div>
    </div>

    <div id="progressView">
      <div class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">🏆 Tổng quan tiến độ lớp</span>
          <span id="kpiOverallPct" class="kpi-val ok">0%</span>
        </div>
        <div class="pv-bar-track" style="height:8px;"><div id="kpiOverallBar" class="pv-bar-fill done" style="width:0%;"></div></div>
        <div class="kpi-grid">
          <div class="kpi-pill"><span class="kpi-label">🏆 Xong 100%</span><span id="kpiStudentsDone" class="kpi-val ok">0/0</span></div>
          <div class="kpi-pill"><span class="kpi-label">⚡ Tốc độ</span><span id="kpiSpeed" class="kpi-val info">0 bài/h</span></div>
          <div class="kpi-pill"><span class="kpi-label">⏱ Dự kiến vòng</span><span id="kpiEta" class="kpi-val warn">--</span></div>
          <div class="kpi-pill"><span class="kpi-label">🕒 Học hôm nay</span><span id="kpiDailyStudy" class="kpi-val info">0p</span></div>
        </div>
        <div class="row">
          <button id="btnExportCsv" type="button" style="flex:1;height:34px;font-size:12px;background:#0F766E;color:#ECFEFF;border:1px solid #14B8A6;">📥 Xuất Excel (CSV)</button>
          <button id="btnCopyReport" type="button" style="flex:1;height:34px;font-size:12px;background:#1E3A8A;color:#DBEAFE;border:1px solid #3B82F6;">📋 Copy báo cáo</button>
        </div>
      </div>
      <div class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">📊 Tiến độ % từng môn &amp; học viên</span>
          <span id="progressSyncBadge" class="badge">Sẵn sàng</span>
        </div>
        <div id="progressSyncSummary" style="font-size:12px;color:#94A3B8;line-height:1.4;">
          Tự học lặp từng môn đến khi đạt <b>100% Complete</b> rồi từng học viên tự chuyển môn kế tiếp.
        </div>
        <button id="btnSyncAllProgress" type="button" style="height:38px;background:var(--primary);color:#fff;font-size:13px;">
          🔄 Đồng bộ % tất cả học viên
        </button>
        <div class="course-scope-seg">
          <button id="btnProgFilterStudied" type="button" class="active">📖 Chỉ môn đã học</button>
          <button id="btnProgFilterAll" type="button">📚 Tất cả môn</button>
        </div>
        <input id="progSearchInput" class="search-input" type="search" placeholder="🔍 Tìm học viên theo tên hoặc CCCD..." />
        <div class="filter-chips">
          <button id="btnProgStAll" type="button" class="filter-chip active">Tất cả</button>
          <button id="btnProgStActive" type="button" class="filter-chip">Đang học</button>
          <button id="btnProgStIncomplete" type="button" class="filter-chip">Chưa xong</button>
          <button id="btnProgStDone" type="button" class="filter-chip">100% Xong</button>
        </div>
      </div>
      <div id="progressStudentsList" style="display:flex;flex-direction:column;gap:8px;"></div>
    </div>

    <div id="accountsView">
      <!-- CCCD Scanner Card -->
      <div class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">📷 Quét ảnh CCCD &amp; Tự học</span>
          <span id="cccdCountBadge" class="badge">0 CCCD</span>
        </div>
        <div style="font-size:12px;color:var(--muted);line-height:1.45;">
          Chọn hoặc chụp ảnh danh sách học viên có CCCD 12 số. App tự lọc trùng, đăng nhập và bắt đầu học tự động.
        </div>
        <input id="cccdFileInput" type="file" accept="image/*" multiple style="display:none;" />
        <label for="cccdFileInput" class="btn-like" style="height:38px;background:var(--primary);color:#fff;width:100%;">
          📷 Chọn / Chụp ảnh danh sách CCCD
        </label>
        <div id="cccdScanStatus" style="font-size:12px;color:#93C5FD;display:none;"></div>
        <div id="cccdPreviewBox" style="display:none;flex-direction:column;gap:8px;">
          <div id="cccdPreviewList" style="display:flex;flex-direction:column;gap:6px;"></div>
          <label class="row" style="font-size:12.5px;color:#CBD5E1;cursor:pointer;">
            <input id="chkRemovePlaceholders" type="checkbox" checked style="width:16px;height:16px;padding:0;" />
            Xóa các tab trống chưa có CCCD
          </label>
          <div class="row">
            <button id="btnApplyCccdLogin" type="button" style="flex:1;height:38px;background:#059669;color:#fff;">
              🚀 Tạo tab &amp; Tự đăng nhập
            </button>
            <button id="btnClearCccdScan" type="button" style="height:38px;padding:0 12px;">Xóa</button>
          </div>
        </div>
      </div>

      <!-- Add Account Card -->
      <div class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">➕ Thêm tài khoản</span>
          <button id="btnToggleBatch" type="button" style="height:28px;padding:0 10px;font-size:12px;">Dán nhiều dòng</button>
        </div>
        <div id="singleAddForm" class="row">
          <input id="newAccName" type="text" placeholder="Tên học viên..." style="flex:1;min-width:0;" />
          <input id="newAccNote" type="text" placeholder="CCCD / Ghi chú" style="flex:1;min-width:0;" />
          <button id="btnAddAcc" type="button" style="height:36px;padding:0 12px;background:var(--primary);color:#fff;">Thêm</button>
        </div>
        <div id="batchAddForm" style="display:none;flex-direction:column;gap:6px;">
          <textarea id="batchAccLines" rows="4" placeholder="Mỗi dòng 1 người dạng:&#10;Nguyễn Văn A | 038095001234&#10;Trần Thị B | 079198004567"></textarea>
          <button id="btnAddAccBatch" type="button" style="height:36px;background:var(--primary);color:#fff;">Thêm danh sách</button>
        </div>
      </div>

      <!-- Account List -->
      <div class="row" style="justify-content:space-between;padding:0 2px;">
        <span style="font-size:13px;font-weight:700;">Danh sách tài khoản</span>
      </div>
      <input id="accSearchInput" class="search-input" type="search" placeholder="🔍 Lọc nhanh theo tên, CCCD hoặc ghi chú..." />
      <div id="accountsList" style="display:flex;flex-direction:column;gap:8px;"></div>
    </div>
  </div>

  <div id="batchActionBar" class="batch-dock">
    <button id="btnCoursesAll" class="batch-btn batch-courses is-empty" type="button" title="Mở môn học cho tất cả các tab">
      <span class="batch-main">📚 Chọn môn</span>
      <span id="coursesAllSub" class="batch-sub">Đang tải...</span>
    </button>
    <button id="btnLessonNext" class="batch-btn batch-next is-locked" type="button" title="Chuyển bài tiếp theo cho tất cả các tab">
      <span id="lessonNextMain" class="batch-main">⏭ Bài tiếp</span>
      <span id="lessonNextSub" class="batch-sub">Chưa mở tab nào</span>
    </button>
  </div>

  <div id="kbdBar">
    <input id="kbdInput" type="text" placeholder="Nhập CCCD, mật khẩu, nội dung..." autocomplete="off" />
    <button id="kbdSend" type="button">Gửi</button>
    <button id="kbdEnter" type="button">↵</button>
    <button id="kbdBksp" type="button">⌫</button>
  </div>

  <div class="bottombar">
    <div id="pillList" class="pill-scroll"></div>
  </div>

  <!-- Menu Sheet -->
  <div id="menuModal" class="modal-bg">
    <div class="sheet">
      <div class="row" style="justify-content:space-between;">
        <h3>Tùy chọn Cloud &amp; Tài nguyên</h3>
        <button id="btnCloseMenu" type="button" style="width:32px;height:32px;">✕</button>
      </div>
      <div id="serverHealthBox" class="health-box">Đang đọc thông số máy chủ Cloud...</div>
      <div style="font-size:11.5px;color:var(--muted);margin-bottom:-4px;">Chất lượng ảnh / Tiết kiệm 4G</div>
      <div class="strat-seg">
        <button id="btnQualSaver" type="button">4G Tiết kiệm</button>
        <button id="btnQualBalanced" type="button" class="active">Chuẩn</button>
        <button id="btnQualHd" type="button">Sắc nét</button>
      </div>
      <div class="row">
        <button id="btnDrainRam" type="button" style="flex:1;height:36px;background:#1E293B;color:#FDE047;border:1px solid #475569;">🧹 Xả RAM an toàn</button>
        <button id="btnPushSyncNow" type="button" style="flex:1;height:36px;display:none;background:#0C4A6E;color:#E0F2FE;border:1px solid #0284C7;">☁ Đồng bộ ngay</button>
      </div>
      <div class="row" id="alertsTestRow" style="display:none;">
        <button id="btnTestAlert" type="button" style="flex:1;height:34px;background:#312E81;color:#E0E7FF;border:1px solid #6366F1;">🔔 Test cảnh báo Telegram / Webhook</button>
      </div>
      <div class="row">
        <button id="btnZoomOut" type="button" style="flex:1;height:36px;">Zoom −</button>
        <button id="btnZoomIn" type="button" style="flex:1;height:36px;">Zoom +</button>
      </div>
      <div class="row">
        <button id="btnResetProgress" type="button" style="flex:1;height:36px;background:#334155;color:#E2E8F0;" title="Xóa tiến độ bài/môn đã nhớ để học lại từ đầu">🧹 Xóa tiến độ</button>
        <button id="btnClearLocalBackup" type="button" style="flex:1;height:36px;background:#3F1D24;color:#FECACA;">🗑 Xóa sao lưu ĐT</button>
      </div>
      <div class="row">
        <button id="btnCopyShareUrl" type="button" style="flex:1;height:36px;">📋 Copy link</button>
        <button id="btnCloudLogout" type="button" style="flex:1;height:36px;background:#7F1D1D;">🚪 Đăng xuất</button>
      </div>
      <div class="row">
        <button id="btnUpdateApp" type="button" style="flex:1;height:38px;background:#065F46;color:#ECFDF5;border:1px solid #10B981;font-weight:700;">🔄 Cập nhật bản mới nhất</button>
      </div>
      <div id="appVersionMeta" class="version-meta">Phiên bản Cloud PWA: <code>__ECOTEK_VERSION_HTML__</code></div>
      <div class="guide">
        <b>Cài thành App trên điện thoại:</b> iPhone (Safari) → <b>Chia sẻ</b> → <b>Thêm vào Màn hình chính</b> • Android (Chrome) → <b>⋮</b> → <b>Cài đặt ứng dụng</b>.
      </div>
    </div>
  </div>

  <!-- Edit Account Modal (avoids blocking window.prompt on iOS PWA) -->
  <div id="editAccModal" class="modal-bg">
    <div class="sheet">
      <div class="row" style="justify-content:space-between;">
        <h3>Sửa thông tin tài khoản</h3>
        <button id="btnCloseEdit" type="button" style="width:32px;height:32px;">✕</button>
      </div>
      <input id="editAccId" type="hidden" />
      <label style="font-size:12px;color:var(--muted);">Tên học viên</label>
      <input id="editAccName" type="text" placeholder="Tên học viên" />
      <label style="font-size:12px;color:var(--muted);">CCCD (12 số) hoặc Ghi chú</label>
      <input id="editAccNote" type="text" placeholder="CCCD / Ghi chú" />
      <div class="row" style="margin-top:4px;">
        <button id="btnSaveEdit" type="button" style="flex:1;height:40px;background:var(--primary);color:#fff;">Lưu thay đổi</button>
      </div>
      <div class="row">
        <button id="btnEditLogoutSession" type="button" style="flex:1;height:36px;background:#3F1D24;color:#FECACA;">🚪 Xóa phiên đăng nhập EcoTek</button>
      </div>
      <div class="row">
        <button id="btnEditDeleteAcc" type="button" style="flex:1;height:36px;background:#7F1D1D;color:#FECACA;">🗑 Xóa học viên</button>
      </div>
    </div>
  </div>

  <div id="coursesModal" class="modal-bg">
    <div class="sheet">
      <div class="row" style="justify-content:space-between;">
        <h3 id="coursesModalTitle">📚 Chọn môn học</h3>
        <button id="btnCloseCourses" type="button" style="width:32px;height:32px;">✕</button>
      </div>
      <div class="course-scope-seg">
        <button id="btnCourseScopeAll" type="button" class="active">🌐 Tất cả tab</button>
        <button id="btnCourseScopeSingle" type="button">👤 Chỉ tab này</button>
      </div>
      <input id="chkCoursesApplyAll" type="checkbox" style="display:none;" />
      <div id="coursesScopeHint" style="font-size:11.5px;color:var(--muted);"></div>
      <div id="courseListBox" class="course-list"></div>
      <div class="row">
        <button id="btnCoursesOpenPage" type="button" style="flex:1;height:38px;">📋 Trang danh sách môn</button>
        <button id="btnCoursesRefresh" type="button" style="flex:1;height:38px;background:var(--primary);color:#fff;">↻ Tải lại môn</button>
      </div>
    </div>
  </div>

  <div id="quickProgressModal" class="modal-bg">
    <div class="sheet">
      <div class="row" style="justify-content:space-between;">
        <h3>⚡ Cập nhật nhanh đã học xong</h3>
        <button id="btnCloseQuickProgress" type="button" style="width:32px;height:32px;">✕</button>
      </div>
      <div style="font-size:11.5px;color:var(--muted);">Chạm để chọn/bỏ chọn nhanh học viên đã xong lượt hoặc môn đã học xong rồi bấm Lưu.</div>
      <div class="row" style="justify-content:space-between;">
        <span class="qp-section-title">👤 Học viên đã xong lượt</span>
        <div class="row" style="gap:6px;">
          <button id="btnQpAllAcc" type="button" style="height:24px;padding:0 8px;font-size:11px;">Chọn hết</button>
          <button id="btnQpNoneAcc" type="button" style="height:24px;padding:0 8px;font-size:11px;">Bỏ chọn</button>
        </div>
      </div>
      <div id="qpAccountsChips" class="qp-chips"></div>
      <div class="row" style="justify-content:space-between;">
        <span class="qp-section-title">📚 Môn đã học xong</span>
      </div>
      <div id="qpCoursesChips" class="qp-chips"></div>
      <div class="row" style="margin-top:6px;">
        <button id="btnSaveQuickProgress" type="button" style="flex:1;height:40px;background:#059669;color:#fff;">💾 Lưu &amp; Áp dụng ngay</button>
      </div>
    </div>
  </div>

  <div id="toast" class="toast"></div>

  <script>
    (() => {
      const TOKEN = __ECOTEK_TOKEN_JSON__;
      const CLIENT_VERSION = __ECOTEK_VERSION_JSON__;
      const COURSES_URL = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1";
      let courseTargetAccId = "";
      let coursesApplyAll = false;
      let lessonSwitchBusy = false;
      let expandedCoursePaths = new Set();
      let loadingCourseLessons = new Set();
      let state = {
        accounts: [],
        active_account_id: "",
        layout_mode: "1x1",
        reminder_minutes: 5,
        auto_sort_by_timer: true,
        server_info: {},
        ui_version: CLIENT_VERSION
      };
      let stateFetchedAt = Date.now();
      let viewMode = "single"; // single | grid | timer | accounts
      let fitMode = "contain"; // contain | width
      let loopTimer = null;
      let fetchingFrame = false;
      let activeUntil = 0;
      let refreshPending = false;
      let scrollInFlight = false;
      let pendingScrollDy = 0;
      let pendingScrollCoord = { nx: 0.5, ny: 0.5 };
      let scrollFlushTimer = null;
      let lastScrollSentAt = 0;
      let lastBlobUrl = null;
      let gridBlobUrls = {};
      let kbdOpen = false;
      let touchInfo = null;
      let updatingApp = false;
      let scannedCccdRows = [];
      let cccdScanBusy = false;
      let autoWokeOnce = false;
      let pendingDeleteId = "";
      let pendingDeleteTimer = null;
      let loadedFrameAccId = "";
      const LOCAL_BACKUP_KEY = "ecotek_cloud_accounts_backup_v1";
      let restoreBusy = false;
      let pendingClearBackup = false;
      let pendingResetProgress = false;
      let lastBackupSignature = "";
      let lastFinishRefreshAt = 0;
      let autoRestoredAttempted = false;
      let autoUpdateScheduled = false;
      let qpSelectedAccIds = new Set();
      let qpInitialAccIds = new Set();
      let qpSelectedCoursePaths = new Set();
      let qpInitialCoursePaths = new Set();
      let qpAllCourseItems = [];
      const DEFAULT_PH_SUB = "Chạm trực tiếp vào màn hình để bấm. Vuốt dọc hoặc dùng nút ▲/▼ để cuộn.";

      const elTitle = document.getElementById("activeTitle");
      const elClock = document.getElementById("activeClock");
      const elDot = document.getElementById("activeDot");
      const elFit = document.getElementById("btnFit");
      const elSingleNavBar = document.getElementById("singleNavBar");
      const elBtnCoursesAll = document.getElementById("btnCoursesAll");
      const elCoursesAllSub = document.getElementById("coursesAllSub");
      const elBtnLessonNext = document.getElementById("btnLessonNext");
      const elLessonNextMain = document.getElementById("lessonNextMain");
      const elLessonNextSub = document.getElementById("lessonNextSub");
      const elBatchActionBar = document.getElementById("batchActionBar");
      const elSingle = document.getElementById("singleView");
      const elGrid = document.getElementById("gridView");
      const elTimerView = document.getElementById("timerView");
      const elProgressView = document.getElementById("progressView");
      const elProgressStudentsList = document.getElementById("progressStudentsList");
      const elProgressSyncBadge = document.getElementById("progressSyncBadge");
      const elProgressSyncSummary = document.getElementById("progressSyncSummary");
      const elBtnSyncAllProgress = document.getElementById("btnSyncAllProgress");
      const elBtnProgFilterStudied = document.getElementById("btnProgFilterStudied");
      const elBtnProgFilterAll = document.getElementById("btnProgFilterAll");
      let progressOnlyStudied = true;
      let progressSearchQuery = "";
      let progressStatusFilter = "all"; // all | active | incomplete | done
      let accountSearchQuery = "";
      let activityExpanded = true;
      let frameEtags = {};
      let lastOrigin = "";
      const FRAME_QUAL_KEY = "ecotek_cloud_frame_quality";
      let frameQualityMode = "balanced";
      try {
        const sq = localStorage.getItem(FRAME_QUAL_KEY);
        if (sq === "saver" || sq === "balanced" || sq === "hd") frameQualityMode = sq;
      } catch (_e) {}
      const elAccountsView = document.getElementById("accountsView");
      const elTimerList = document.getElementById("timerList");
      const elAccountsList = document.getElementById("accountsList");
      const elActivityList = document.getElementById("activityList");
      const elBtnToggleActivity = document.getElementById("btnToggleActivity");
      const elBtnRefreshActivity = document.getElementById("btnRefreshActivity");
      const elBtnStratOrder = document.getElementById("btnStratOrder");
      const elBtnStratSmart = document.getElementById("btnStratSmart");
      const elBtnStratFinish = document.getElementById("btnStratFinish");
      const elKpiOverallPct = document.getElementById("kpiOverallPct");
      const elKpiOverallBar = document.getElementById("kpiOverallBar");
      const elKpiStudentsDone = document.getElementById("kpiStudentsDone");
      const elKpiSpeed = document.getElementById("kpiSpeed");
      const elKpiEta = document.getElementById("kpiEta");
      const elKpiDailyStudy = document.getElementById("kpiDailyStudy");
      const elBtnExportCsv = document.getElementById("btnExportCsv");
      const elBtnCopyReport = document.getElementById("btnCopyReport");
      const elProgSearchInput = document.getElementById("progSearchInput");
      const elAccSearchInput = document.getElementById("accSearchInput");
      const elBtnQualSaver = document.getElementById("btnQualSaver");
      const elBtnQualBalanced = document.getElementById("btnQualBalanced");
      const elBtnQualHd = document.getElementById("btnQualHd");
      const elBtnDrainRam = document.getElementById("btnDrainRam");
      const elBtnPushSyncNow = document.getElementById("btnPushSyncNow");
      const elBtnUpdateApp = document.getElementById("btnUpdateApp");
      const elAlertsTestRow = document.getElementById("alertsTestRow");
      const elBtnTestAlert = document.getElementById("btnTestAlert");
      const elImg = document.getElementById("liveImg");
      const elPh = document.getElementById("placeholder");
      const elPhText = document.getElementById("phText");
      const elPhClock = document.getElementById("phClock");
      const elPhSubNote = document.getElementById("phSubNote");
      const elWakeActive = document.getElementById("btnWakeActive");
      const elPills = document.getElementById("pillList");
      const elKbdBar = document.getElementById("kbdBar");
      const elKbdInput = document.getElementById("kbdInput");
      const elMenu = document.getElementById("menuModal");
      const elEditModal = document.getElementById("editAccModal");
      const elCoursesModal = document.getElementById("coursesModal");
      const elCoursesModalTitle = document.getElementById("coursesModalTitle");
      const elBtnCourseScopeAll = document.getElementById("btnCourseScopeAll");
      const elBtnCourseScopeSingle = document.getElementById("btnCourseScopeSingle");
      const elCoursesScopeHint = document.getElementById("coursesScopeHint");
      const elCourseListBox = document.getElementById("courseListBox");
      const elChkCoursesAll = document.getElementById("chkCoursesApplyAll");
      const elBtnMenu = document.getElementById("btnMenu");
      const elReconnect = document.getElementById("reconnectBanner");
      const elBtnResetProgress = document.getElementById("btnResetProgress");
      const elBtnClearLocalBackup = document.getElementById("btnClearLocalBackup");
      const elAppVersionMeta = document.getElementById("appVersionMeta");
      const elServerHealth = document.getElementById("serverHealthBox");
      const elToast = document.getElementById("toast");

      function showToast(msg) {
        elToast.textContent = msg;
        elToast.style.display = "block";
        clearTimeout(showToast._t);
        showToast._t = setTimeout(() => { elToast.style.display = "none"; }, 2200);
      }

      function escapeHtml(s) {
        return String(s || "").replace(/[&<>"']/g, c => ({
          "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
        }[c]));
      }

      function authHeaders(extra = {}) {
        return Object.assign({ "X-Auth-Token": TOKEN }, extra);
      }

      function liveRemainingSec(acc) {
        if (!acc || !acc.initialized || !acc.has_lesson_timer || acc.remaining_sec == null) return null;
        if (acc.timer_finished) return 0;
        if (acc.timer_paused) return Math.max(0, Math.floor(acc.remaining_sec));
        const drift = Math.max(0, Math.floor((Date.now() - stateFetchedAt) / 1000));
        return Math.max(0, Math.floor(acc.remaining_sec - drift));
      }

      function isTimerFinished(acc) {
        const rem = liveRemainingSec(acc);
        return !!(acc && acc.initialized && acc.has_lesson_timer && (acc.timer_finished || (rem !== null && rem <= 0 && !acc.timer_paused)));
      }

      function formatMmSs(acc) {
        const sec = liveRemainingSec(acc);
        if (sec === null) return "--:--";
        const h = Math.floor(sec / 3600);
        const m = Math.floor((sec % 3600) / 60);
        const s = sec % 60;
        const pad = n => String(n).padStart(2, "0");
        const txt = h > 0 ? `${h}:${pad(m)}:${pad(s)}` : `${pad(m)}:${pad(s)}`;
        return acc && acc.timer_paused ? `⏸ ${txt}` : txt;
      }

      function isNeedsAttn(acc) {
        if (!acc || !acc.initialized || !acc.has_lesson_timer) return false;
        if (isTimerFinished(acc) || acc.timer_paused) return true;
        const remMin = Number(state.reminder_minutes || 0);
        const rem = liveRemainingSec(acc);
        return !!(remMin > 0 && rem !== null && rem <= remMin * 60);
      }

      function progressPct(acc) {
        if (!acc || !acc.initialized || !acc.has_lesson_timer) return 0;
        if (isTimerFinished(acc)) return 100;
        const tot = Number(acc.total_sec || 0);
        const rem = liveRemainingSec(acc);
        if (tot <= 0 || rem === null) return Number(acc.progress_pct || 0);
        return Math.min(100, Math.max(0, Math.round((1 - rem / tot) * 100)));
      }

      function markActive(ms = 1400) {
        activeUntil = Math.max(activeUntil, Date.now() + ms);
      }

      function requestImmediateRefresh() {
        markActive(1500);
        if (viewMode === "single" && !document.hidden) {
          if (fetchingFrame) refreshPending = true;
          else refreshSingleNow();
        }
      }

      async function apiReq(method, path, body) {
        try {
          const opts = {
            method,
            credentials: "same-origin",
            headers: authHeaders(body !== undefined ? { "Content-Type": "application/json" } : {})
          };
          if (body !== undefined) opts.body = JSON.stringify(body);
          const res = await fetch(path, opts);
          elReconnect.style.display = "none";
          const data = await res.json().catch(() => ({}));
          if (!res.ok) {
            const msg = data.error || ("HTTP " + res.status);
            let toastMsg = "Lỗi: " + msg;
            if (msg === "max_tabs_reached") {
              toastMsg = "Đạt giới hạn tab RAM — hãy ngủ bớt tab khác";
            } else if (msg === "low_ram") {
              toastMsg = "RAM Cloud đang gần đầy — hãy ngủ sâu bớt tab để tránh khởi động lại";
            }
            showToast(toastMsg);
            return null;
          }
          if (
            viewMode === "single"
            && method === "POST"
            && path !== "/api/scroll"
            && !path.startsWith("/api/accounts")
            && !path.startsWith("/api/cccd")
          ) {
            setTimeout(requestImmediateRefresh, 60);
          }
          return data;
        } catch (e) {
          elReconnect.style.display = "flex";
          showToast("Mất kết nối tạm thời tới Cloud");
          return null;
        }
      }

      const apiPost = (path, body) => apiReq("POST", path, body || {});

      async function loadState() {
        try {
          const res = await fetch("/api/state", {
            credentials: "same-origin",
            headers: authHeaders(),
            cache: "no-store"
          });
          if (res.status === 401) {
            window.location.href = "/";
            return;
          }
          if (!res.ok) {
            elReconnect.style.display = "flex";
            return;
          }
          elReconnect.style.display = "none";
          const originHdr = (res.headers.get("X-EcoTek-Origin") || "").trim().toLowerCase();
          if (originHdr) {
            if (lastOrigin && lastOrigin !== originHdr) {
              frameEtags = {};
              loadedFrameAccId = "";
              showToast(originHdr === "pc" ? "🖥️ Đã chuyển sang máy chủ PC" : "☁️ Đã chuyển sang máy chủ Render");
            }
            lastOrigin = originHdr;
          }
          state = await res.json();
          stateFetchedAt = Date.now();
          const siHandoff = state.server_info || {};
          if (!siHandoff.standby_mode && !siHandoff.takeover_in_progress) {
            saveLocalBackupFromState(state.accounts, state.learning_checkpoint);
          }
          syncUpdateNotice(state.ui_version);
          renderUI();
          if (!autoUpdateScheduled && !autoRestoredAttempted && !restoreBusy) {
            if (isDefaultPlaceholderAccounts(state.accounts)) {
              const bk = loadLocalBackup();
              if (bk && bk.entries && bk.entries.length > 0) {
                autoRestoredAttempted = true;
                showToast("🤖 Cloud vừa khởi động lại — đang tự khôi phục, đăng nhập & học tiếp...");
                restoreFromLocalBackup(true);
              }
            } else {
              const rot = state.auto_rotate || {};
              const anyLogging = (state.accounts || []).some(a => a.login_status === "queued" || a.login_status === "logging_in");
              const needsLogin = (state.accounts || []).some(a => {
                const d = String(a.cccd || "").replace(/\\D+/g, "");
                return d.length === 12 && !a.initialized && !a.has_saved_session && !a.logged_in && !a.login_status;
              });
              const cp = state.learning_checkpoint || {};
              const hasPendingCp = checkpointHasProgress(cp) && !rot.active && !rot.finished_all;
              if (!rot.active && !rot.finished_all && !anyLogging && (needsLogin || hasPendingCp)) {
                autoRestoredAttempted = true;
                apiPost("/api/auto_resume", {}).then(r => {
                  if (r && (r.action === "queued_login" || r.action === "resumed_learning")) {
                    showToast("🤖 Đang tự động đăng nhập & tiếp tục phần học còn dang dở...");
                    loadState();
                  }
                });
              }
            }
          }
          if (!autoWokeOnce) {
            autoWokeOnce = true;
            const isLowMemHost = Boolean(state.server_info && state.server_info.low_mem);
            const skipPlaceholderWake = isDefaultPlaceholderAccounts(state.accounts) && (Boolean(loadLocalBackup()) || isLowMemHost);
            const act = activeAccount();
            if (act && !act.initialized && !skipPlaceholderWake) {
              apiPost("/api/activate", { account_id: act.id, wake: true }).then(() => loadState());
            }
          }
        } catch (e) {
          elReconnect.style.display = "flex";
        }
      }

      function syncLessonNavButtons(acc) {
        const openAccs = Array.isArray(state.accounts) ? state.accounts.filter(a => a.initialized) : [];
        const openCount = openAccs.length;
        const allTargets = courseTargetAccounts();
        const targetCount = allTargets.length;
        const deepSleepingCount = allTargets.filter(a => !a.initialized).length;
        const readyNextAccs = openAccs.filter(a => a.can_next_lesson);
        const readyNext = readyNextAccs.length;
        const doneReadyNext = readyNextAccs.filter(a => isTimerFinished(a)).length;
        const hasAnyNext = openAccs.some(a => a.has_next_lesson);
        const canNext = readyNext > 0;
        const fin = doneReadyNext > 0;
        const nextClickable = canNext || deepSleepingCount > 0;

        if (elBtnCoursesAll && elCoursesAllSub) {
          elBtnCoursesAll.classList.toggle("is-empty", targetCount === 0);
          const uniqueCrs = collectUniqueCourses(acc);
          if (targetCount === 0) {
            elCoursesAllSub.textContent = "Chưa có tab ĐN";
          } else if (uniqueCrs.length > 0) {
            elCoursesAllSub.textContent = targetCount + " tab • " + uniqueCrs.length + " môn";
          } else {
            elCoursesAllSub.textContent = targetCount + " tab sẵn sàng";
          }
        }

        elBtnLessonNext.classList.toggle("done", canNext && fin);
        elBtnLessonNext.classList.toggle("ready", nextClickable && !(canNext && fin));
        elBtnLessonNext.classList.toggle("is-locked", !nextClickable);
        elBtnLessonNext.setAttribute("aria-disabled", nextClickable ? "false" : "true");
        if (elLessonNextMain) {
          elLessonNextMain.textContent = lessonSwitchBusy ? "⏳ Đang chuyển..." : "⏭ Bài tiếp";
        }
        if (elLessonNextSub) {
          if (targetCount === 0) {
            elLessonNextSub.textContent = "Chưa có tab ĐN";
          } else if (canNext && fin) {
            elLessonNextSub.textContent = readyNext + "/" + targetCount + " sẵn sàng ✓";
          } else if (canNext) {
            elLessonNextSub.textContent = readyNext + "/" + targetCount + " tab sẵn sàng";
          } else if (openCount === 0 && deepSleepingCount > 0) {
            elLessonNextSub.textContent = targetCount + " tab ngủ sâu • Chạm chuyển";
          } else if (hasAnyNext) {
            elLessonNextSub.textContent = "0/" + openCount + " đang đếm" + (deepSleepingCount > 0 ? " • " + deepSleepingCount + " ngủ sâu" : "");
          } else if (deepSleepingCount > 0) {
            elLessonNextSub.textContent = targetCount + " tab (" + deepSleepingCount + " ngủ sâu)";
          } else {
            elLessonNextSub.textContent = openCount + " tab • Chưa vào bài";
          }
        }
        elBtnLessonNext.title = canNext
          ? ("Chuyển bài tiếp cho TẤT CẢ TK (" + readyNext + "/" + targetCount + " sẵn sàng)")
          : (deepSleepingCount > 0 ? ("Chuyển bài tiếp & giữ chạy giờ cho các tab (tối đa theo giới hạn RAM)") : (hasAnyNext ? "Các tab đang đếm giờ (bấm để kiểm tra lại)" : "Chuyển bài tiếp cho tất cả các tab"));
      }

      async function triggerLessonSwitch(accId, direction, applyAll = true) {
        const sendAll = !!applyAll || !accId || accId === "all";
        if (!sendAll && !accId) return;
        const targetCount = courseTargetAccounts().length;
        if (sendAll && targetCount === 0) {
          showToast("Chưa có tab nào đã đăng nhập — hãy Tự ĐN hoặc mở tab");
          return;
        }
        if (lessonSwitchBusy) return;
        lessonSwitchBusy = true;
        syncLessonNavButtons(activeAccount());
        markActive(1500);
        if (sendAll) {
          showToast((direction === "prev" ? "⏳ Đang chuyển bài trước cho " : "⏳ Đang chuyển bài tiếp cho ") + targetCount + " tab & giữ chạy giờ...");
        }
        try {
          const res = await apiPost("/api/lesson_switch", {
            account_id: sendAll ? "all" : accId,
            direction,
            apply_all: sendAll
          });
          if (!res) return;
          if (res.clicked) {
            if (res.apply_all) {
              const cnt = Number(res.switched_count || 0);
              const tot = Number(res.total_count || res.open_count || targetCount || cnt);
              const bgSlept = Number(res.background_slept_count || 0);
              const waitSlots = Number(res.waiting_slot_count || 0);
              const maxT = Number(res.max_open_tabs || (state.server_info && state.server_info.max_open_tabs) || 0);
              const bgNote = bgSlept > 0 ? (" • " + bgSlept + " tab ngủ chạy ngầm đếm giờ") : "";
              const waitNote = waitSlots > 0
                ? (res.auto_rotate_active
                  ? (" • " + waitSlots + " tab xếp hàng tự mở học khi xong")
                  : (" • Còn " + waitSlots + " tab ngủ sâu chờ lượt (tối đa " + maxT + " tab/lượt)"))
                : "";
              showToast((direction === "prev" ? "✅ Đã chuyển bài trước cho " : "✅ Đã chuyển bài tiếp cho ") + cnt + "/" + tot + " tab" + bgNote + waitNote);
            } else {
              showToast(direction === "prev" ? "✅ Đã chuyển về bài trước" : "✅ Đã chuyển bài tiếp theo");
            }
            requestImmediateRefresh();
            await loadState();
          } else {
            const tot = Number(res.total_count || res.open_count || targetCount);
            const reasonMap = {
              no_open_accounts: "Chưa có tab nào đã đăng nhập — hãy Tự ĐN hoặc mở tab",
              disabled: res.apply_all ? ("⏳ Chưa tab nào hết giờ (0/" + tot + " tab mở khóa nút chuyển bài)") : "Nút chuyển bài đang khóa (chờ hết giờ)",
              not_found: res.apply_all ? "Chưa phát hiện nút chuyển bài trên các tab" : "Không tìm thấy nút chuyển bài trên trang",
              hidden: "Nút chuyển bài đang ẩn trên trang",
              not_initialized: "Tài khoản chưa mở trình duyệt",
              busy: "Đang xử lý thao tác chuyển bài"
            };
            showToast(reasonMap[res.reason] || ("Chưa chuyển được bài (" + (res.reason || "lỗi") + ")"));
            await loadState();
          }
        } finally {
          lessonSwitchBusy = false;
          syncLessonNavButtons(activeAccount());
        }
      }

      function accountById(accId) {
        return state.accounts.find(a => a.id === accId) || null;
      }

      function courseTargetAccounts() {
        return Array.isArray(state.accounts)
          ? state.accounts.filter(a => a.initialized || a.has_saved_session || a.login_status === "logged_in")
          : [];
      }

      function canonicalCoursePath(rawUrl) {
        try {
          return new URL(String(rawUrl || ""), window.location.origin).pathname.replace(/\\/+$/, "").toLowerCase();
        } catch (_e) {
          return String(rawUrl || "").trim().toLowerCase();
        }
      }

      function collectUniqueCourses(preferAcc) {
        const list = [];
        const byPath = new Map();
        const ordered = [];
        if (preferAcc) ordered.push(preferAcc);
        for (const a of (state.accounts || [])) {
          if (!preferAcc || a.id !== preferAcc.id) ordered.push(a);
        }
        for (const a of ordered) {
          for (const c of (Array.isArray(a.courses) ? a.courses : [])) {
            const p = canonicalCoursePath(c.url);
            if (!p) continue;
            const existing = byPath.get(p);
            if (!existing) {
              const entry = Object.assign({}, c, {
                lessons: Array.isArray(c.lessons) ? c.lessons.slice() : [],
                first_lesson_url: c.first_lesson_url || "",
                activeCount: 0
              });
              byPath.set(p, entry);
              list.push(entry);
            } else if ((!existing.lessons || !existing.lessons.length) && Array.isArray(c.lessons) && c.lessons.length) {
              existing.lessons = c.lessons.slice();
              existing.first_lesson_url = c.first_lesson_url || (c.lessons[0] ? c.lessons[0].url : "");
            }
          }
        }
        for (const a of (state.accounts || [])) {
          if (!(a.initialized || a.has_saved_session || a.login_status === "logged_in")) continue;
          const curP = canonicalCoursePath(a.current_course_url);
          if (curP && byPath.has(curP)) {
            byPath.get(curP).activeCount += 1;
          }
        }
        return list;
      }

      function setCoursesScope(applyAll) {
        coursesApplyAll = !!applyAll;
        if (elChkCoursesAll) elChkCoursesAll.checked = coursesApplyAll;
        renderCoursesModal();
      }

      function renderCoursesModal() {
        const acc = accountById(courseTargetAccId) || activeAccount();
        const targetAccs = courseTargetAccounts();
        const targetCount = targetAccs.length;

        if (elBtnCourseScopeAll && elBtnCourseScopeSingle) {
          elBtnCourseScopeAll.classList.toggle("active", coursesApplyAll);
          elBtnCourseScopeSingle.classList.toggle("active", !coursesApplyAll);
          elBtnCourseScopeAll.textContent = "🌐 Tất cả tab (" + targetCount + ")";
          elBtnCourseScopeSingle.textContent = acc ? ("👤 Chỉ #" + acc.index + " " + acc.name) : "👤 Chỉ tab này";
        }
        elCoursesModalTitle.textContent = coursesApplyAll
          ? ("📚 Mở môn cho TẤT CẢ (" + targetCount + " tab)")
          : (acc ? ("📚 Môn học — #" + acc.index + " " + acc.name) : "📚 Chọn môn học");
        if (elCoursesScopeHint) {
          const maxT = Number((state.server_info && state.server_info.max_open_tabs) || 2);
          elCoursesScopeHint.textContent = coursesApplyAll
            ? (targetCount > 0
              ? ("Chạm môn để vào bài đầu tiên & giữ chạy giờ (💤 ngủ chạy ngầm cho tab phụ; tối đa " + maxT + " tab/lượt theo RAM) • bấm «▾ Bài nhỏ» để chọn bài riêng.")
              : "Chưa có tab nào đã đăng nhập — hãy Tự ĐN trước.")
            : "Chạm môn để mặc định vào bài đầu tiên • bấm «▾ Bài nhỏ» để chọn bài cụ thể.";
        }

        const renderCourseGroup = (c, opts) => {
          const coursePath = canonicalCoursePath(c.url);
          const lessons = Array.isArray(c.lessons) ? c.lessons : [];
          const isOpen = !!(coursePath && expandedCoursePaths.has(coursePath));
          const isLoadingLs = !!(coursePath && loadingCourseLessons.has(coursePath));
          const targetId = opts.applyAll ? "all" : opts.accId;

          const group = document.createElement("div");
          group.className = "course-group";

          const row = document.createElement("div");
          row.className = "course-row";

          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "course-item" + (opts.isCur ? " current" : "");
          btn.innerHTML = `
            <div class="course-main">
              <span class="course-title">${opts.isCur ? "✓ " : ""}${escapeHtml(c.title)}</span>
              ${opts.subTxt ? `<span class="course-sub">${escapeHtml(opts.subTxt)}</span>` : ""}
            </div>
            ${opts.rightBadge ? `<span class="course-pct">${escapeHtml(opts.rightBadge)}</span>` : ""}
          `;
          btn.onclick = () => selectCourse(targetId, c.url, c.title, opts.applyAll, true);
          row.appendChild(btn);

          const expBtn = document.createElement("button");
          expBtn.type = "button";
          expBtn.className = "course-expand-btn" + (isOpen ? " open" : "");
          expBtn.textContent = (isOpen ? "▴ " : "▾ ") + (lessons.length ? (lessons.length + " bài") : "Bài nhỏ");
          expBtn.onclick = async (ev) => {
            ev.stopPropagation();
            if (!coursePath) return;
            if (expandedCoursePaths.has(coursePath)) {
              expandedCoursePaths.delete(coursePath);
              renderCoursesModal();
              return;
            }
            expandedCoursePaths.add(coursePath);
            renderCoursesModal();
            if (!lessons.length && !loadingCourseLessons.has(coursePath)) {
              await loadCourseLessons(targetId, c.url);
            }
          };
          row.appendChild(expBtn);
          group.appendChild(row);

          if (isOpen) {
            const subList = document.createElement("div");
            subList.className = "lesson-sublist";
            if (isLoadingLs) {
              const ld = document.createElement("div");
              ld.className = "guide";
              ld.textContent = "⏳ Đang tải danh sách bài nhỏ...";
              subList.appendChild(ld);
            } else if (lessons.length > 0) {
              const curLsPath = (!opts.applyAll && opts.curLessonPath) ? opts.curLessonPath : "";
              lessons.forEach((ls, idx) => {
                const lsPath = canonicalCoursePath(ls.url);
                const isCurLs = !!(curLsPath && lsPath && curLsPath === lsPath);
                const lsBtn = document.createElement("button");
                lsBtn.type = "button";
                lsBtn.className = "lesson-subitem" + (isCurLs ? " current" : "");
                let badgeHtml = "";
                if (ls.completed) {
                  badgeHtml = `<span class="lesson-badge done">✓</span>`;
                } else if (idx === 0) {
                  badgeHtml = `<span class="lesson-badge">Mặc định</span>`;
                }
                lsBtn.innerHTML = `
                  <span class="lesson-sub-title">${isCurLs ? "✓ " : ""}${idx + 1}. ${escapeHtml(ls.title || ("Bài " + (idx + 1)))}</span>
                  ${badgeHtml}
                `;
                lsBtn.onclick = () => selectCourse(targetId, ls.url, ls.title || c.title, opts.applyAll, false);
                subList.appendChild(lsBtn);
              });
            } else {
              const emptyEl = document.createElement("div");
              emptyEl.className = "guide";
              emptyEl.textContent = "Chưa thấy bài nhỏ — chạm vào môn để tự vào bài đầu tiên hoặc bấm ↻ Tải lại môn.";
              subList.appendChild(emptyEl);
            }

            const ovBtn = document.createElement("button");
            ovBtn.type = "button";
            ovBtn.className = "lesson-overview-btn";
            ovBtn.textContent = "📋 Mở trang tổng quan môn này";
            ovBtn.onclick = () => selectCourse(targetId, c.url, c.title, opts.applyAll, false);
            subList.appendChild(ovBtn);

            group.appendChild(subList);
          }

          elCourseListBox.appendChild(group);
        };

        elCourseListBox.innerHTML = "";
        if (coursesApplyAll) {
          if (targetCount === 0) {
            elCourseListBox.innerHTML = `<div class="guide">Chưa có tab nào đã đăng nhập để mở môn học. Hãy sang tab <b>TK</b> để quét CCCD hoặc bấm <b>🔑 Tự ĐN</b>.</div>`;
            return;
          }
          const courses = collectUniqueCourses(acc);
          if (!courses.length) {
            const anyLoading = targetAccs.some(a => a.courses_loading);
            const allLoggedOut = targetAccs.every(a => a.courses_logged_in === false);
            const msg = allLoggedOut
              ? "🔒 Các tab chưa đăng nhập EcoTek."
              : (anyLoading
                ? "⏳ Đang tải danh sách môn học từ các tab..."
                : "Chưa tải được danh sách môn — bấm «↻ Tải lại môn» hoặc «📋 Trang danh sách môn».");
            elCourseListBox.innerHTML = `<div class="guide">${msg}</div>`;
            return;
          }
          for (const c of courses) {
            const lessons = Array.isArray(c.lessons) ? c.lessons : [];
            const baseSub = c.activeCount > 0
              ? ("Đã mở: " + c.activeCount + "/" + targetCount + " tab")
              : ("▶ Mặc định vào bài 1 • " + targetCount + " tab");
            const subTxt = lessons.length ? (baseSub + " • " + lessons.length + " bài") : baseSub;
            renderCourseGroup(c, {
              applyAll: true,
              accId: "all",
              isCur: c.activeCount === targetCount && targetCount > 0,
              subTxt,
              rightBadge: "Bài 1 →",
              curLessonPath: ""
            });
          }
          return;
        }

        if (!acc) {
          elCourseListBox.innerHTML = `<div class="guide">Chưa có tài khoản nào.</div>`;
          return;
        }
        if (acc.courses_logged_in === false) {
          elCourseListBox.innerHTML = `<div class="guide">🔒 Hãy đăng nhập EcoTek trên tài khoản này để xem danh sách môn học.</div>`;
          return;
        }
        let courses = Array.isArray(acc.courses) ? acc.courses : [];
        if (!courses.length && (acc.has_saved_session || acc.login_status === "logged_in")) {
          courses = collectUniqueCourses(acc);
        }
        if (!courses.length) {
          const msg = acc.courses_loading
            ? "⏳ Đang tải danh sách môn học từ EcoTek..."
            : "Chưa tải được danh sách môn — bấm «↻ Tải lại môn» hoặc «📋 Trang danh sách môn».";
          elCourseListBox.innerHTML = `<div class="guide">${msg}</div>`;
          return;
        }
        const curPath = canonicalCoursePath(acc.current_course_url);
        const curLessonPath = canonicalCoursePath(acc.current_lesson_url);
        for (const c of courses) {
          const isCur = !!(curPath && canonicalCoursePath(c.url) === curPath);
          const lessons = Array.isArray(c.lessons) ? c.lessons : [];
          const pctStr = c.completed
            ? (c.progress_pct != null ? `${c.progress_pct}% ✓` : "✓")
            : (c.progress_pct != null ? `${c.progress_pct}%` : "");
          const subTxt = lessons.length
            ? `▶ Mặc định vào bài 1 • ${lessons.length} bài nhỏ`
            : "▶ Mặc định vào bài 1";
          renderCourseGroup(c, {
            applyAll: false,
            accId: acc.id,
            isCur,
            subTxt,
            rightBadge: pctStr,
            curLessonPath: curLessonPath
          });
        }
      }

      async function loadCourseLessons(accId, courseUrl) {
        const coursePath = canonicalCoursePath(courseUrl);
        if (!coursePath || loadingCourseLessons.has(coursePath)) return;
        loadingCourseLessons.add(coursePath);
        renderCoursesModal();
        try {
          const res = await apiPost("/api/courses/lessons", {
            account_id: accId || "all",
            course_url: courseUrl
          });
          if (res && res.ok && Array.isArray(res.lessons)) {
            await loadState();
          }
        } finally {
          loadingCourseLessons.delete(coursePath);
          if (elCoursesModal.style.display === "flex") renderCoursesModal();
        }
      }

      async function openCoursesModal(accId, defaultAll = false) {
        const target = accId ? accountById(accId) : activeAccount();
        courseTargetAccId = target ? target.id : "";
        coursesApplyAll = !!defaultAll;
        if (elChkCoursesAll) elChkCoursesAll.checked = coursesApplyAll;
        renderCoursesModal();
        elCoursesModal.style.display = "flex";
        if (coursesApplyAll) {
          const targetAccs = courseTargetAccounts();
          if (targetAccs.length > 0 && !collectUniqueCourses(target).length) {
            await apiPost("/api/courses/refresh", { account_id: "all" });
            await loadState();
          }
        } else if (target && (!Array.isArray(target.courses) || !target.courses.length) && !collectUniqueCourses(target).length) {
          await apiPost("/api/courses/refresh", { account_id: target.id });
          await loadState();
        }
      }

      async function selectCourse(accId, url, title, applyAll, enterFirstLesson = true) {
        const sendAll = !!applyAll || accId === "all";
        const enterFirst = enterFirstLesson !== false;
        const targetCount = courseTargetAccounts().length;
        if (sendAll && targetCount === 0) {
          showToast("Chưa có tab nào đã đăng nhập — hãy Tự ĐN hoặc mở tab");
          return;
        }
        elCoursesModal.style.display = "none";
        if (sendAll) {
          showToast("⏳ Đang mở «" + (title || "môn học") + "» & giữ chạy giờ bài học...");
        }
        const res = await apiPost("/api/courses/select", {
          account_id: sendAll ? "all" : accId,
          url,
          title: title || "",
          apply_all: sendAll,
          enter_first_lesson: enterFirst
        });
        if (res && res.ok) {
          if (sendAll) {
            const cnt = Number(res.applied_count || 0);
            const tot = Number(res.total_count || res.open_count || targetCount || cnt);
            const bgSlept = Number(res.background_slept_count || 0);
            const waitSlots = Number(res.waiting_slot_count || 0);
            const maxT = Number(res.max_open_tabs || (state.server_info && state.server_info.max_open_tabs) || 0);
            if (cnt > 0) {
              const bgNote = bgSlept > 0 ? (" • " + bgSlept + " tab ngủ chạy ngầm đếm giờ") : "";
              const waitNote = waitSlots > 0
                ? (res.auto_rotate_active
                  ? (" • " + waitSlots + " tab xếp hàng tự mở học khi xong")
                  : (" • Còn " + waitSlots + " tab ngủ sâu chờ lượt (giới hạn RAM tối đa " + maxT + " tab/lượt)"))
                : "";
              const lsNote = res.entered_lesson_title ? (" • " + res.entered_lesson_title) : "";
              showToast("✅ Đang chạy giờ «" + (title || "môn học") + "»" + lsNote + " cho " + cnt + "/" + tot + " tab" + bgNote + waitNote);
            } else {
              showToast("Chưa có tab nào mở được môn học này");
            }
          } else {
            const lsNote = res.entered_lesson_title ? (" • " + res.entered_lesson_title) : "";
            showToast("✅ Đang mở & chạy giờ: " + (title || "môn học") + lsNote);
          }
          requestImmediateRefresh();
          await loadState();
        }
      }

      function activeAccount() {
        return state.accounts.find(a => a.id === state.active_account_id) || state.accounts[0] || null;
      }

      function updateLiveClocksOnly() {
        const acc = activeAccount();
        if (acc) {
          elClock.textContent = formatMmSs(acc);
          const fin = isTimerFinished(acc);
          elClock.classList.toggle("attn", !fin && isNeedsAttn(acc));
          elClock.style.color = fin ? "#4ADE80" : (acc.timer_paused ? "#FB923C" : "");
          if (acc.sleeping && acc.has_lesson_timer) {
            elPhClock.textContent = formatMmSs(acc);
            elPhClock.style.color = fin ? "#4ADE80" : (acc.timer_paused ? "#FB923C" : "#38BDF8");
          }
        }
        syncLessonNavButtons(acc);
        let shouldImmediatePoll = false;
        for (const a of state.accounts) {
          if (a.initialized && a.has_lesson_timer && !a.timer_finished && liveRemainingSec(a) === 0) {
            shouldImmediatePoll = true;
          }
          const pill = elPills.querySelector(`[data-pid="${a.id}"]`);
          if (!pill) continue;
          const doneRound = a.rotation_state === "completed" && !a.initialized;
          const timeSuffix = (a.initialized && a.has_lesson_timer)
            ? ` (${formatMmSs(a)})`
            : (doneRound ? " (Xong lượt)" : "");
          const sleepPrefix = a.sleeping ? "💤 " : (doneRound ? "✅ " : "");
          const nextHtml = `<span class="dot ${a.status || 'idle'}"></span>${sleepPrefix}#${a.index} ${escapeHtml(a.name)}${timeSuffix}`;
          if (pill._lastHtml !== nextHtml) {
            pill.innerHTML = nextHtml;
            pill._lastHtml = nextHtml;
          }
        }
        if (viewMode === "grid") {
          for (const a of state.accounts) {
            const card = elGrid.querySelector(`[data-id="${a.id}"]`);
            if (!card) continue;
            const doneRound = a.rotation_state === "completed" && !a.initialized;
            const elEl = card.querySelector(".elapsed");
            if (elEl) {
              elEl.textContent = (a.initialized && a.has_lesson_timer)
                ? formatMmSs(a)
                : (doneRound ? "✅ Xong" : "--:--");
              elEl.style.color = doneRound ? "#4ADE80" : "";
            }
            const sleepClk = card.querySelector(".grid-sleep-clock");
            if (sleepClk) {
              sleepClk.textContent = a.has_lesson_timer ? formatMmSs(a) : "Đã đăng nhập";
              const fin = isTimerFinished(a);
              sleepClk.style.color = fin ? "#4ADE80" : (a.timer_paused ? "#FB923C" : "#7DD3FC");
            }
          }
        }
        if (viewMode === "timer") {
          for (const a of state.accounts) {
            const card = elTimerList.querySelector(`[data-tid="${a.id}"]`);
            if (!card) continue;
            const fin = isTimerFinished(a);
            const doneRound = a.rotation_state === "completed" && !a.initialized;
            const paused = !!a.timer_paused && !fin;
            const attn = !fin && !paused && isNeedsAttn(a);
            card.classList.toggle("done", fin || doneRound);
            card.classList.toggle("paused", paused);
            card.classList.toggle("attn", attn);
            card.classList.toggle("idle", !doneRound && (!a.initialized || !a.has_lesson_timer));
            const mmssEl = card.querySelector(".timer-mmss");
            if (mmssEl) {
              mmssEl.textContent = doneRound ? "✅ Xong lượt" : (fin ? "✅ 00:00" : formatMmSs(a));
              mmssEl.style.fontSize = doneRound ? "14px" : "";
            }
            card.querySelector(".prog-fill").style.width = (doneRound ? 100 : progressPct(a)) + "%";
          }
        }
        if (shouldImmediatePoll && (Date.now() - lastFinishRefreshAt > 2200)) {
          lastFinishRefreshAt = Date.now();
          loadState();
        }
      }

      function renderHealth() {
        const si = state.server_info || {};
        const an = state.analytics || {};
        const open = Number(si.open_tabs || 0);
        const sleeping = Number(si.sleeping_tabs || 0);
        const maxT = Number(si.max_open_tabs || 4);
        const rUsed = Number(si.ram_used_mb || 0);
        const rLim = Number(si.ram_limit_mb || 0);
        const rPeak = Number(an.ram_peak_mb || 0);
        const up = Number(si.uptime_sec || 0);
        const ramPct = rLim > 0 ? Math.min(100, Math.round((rUsed / rLim) * 100)) : 0;
        const ramCls = ramPct >= 82 ? "crit" : (ramPct >= 65 ? "warn" : "");
        const ramStr = rLim > 0
          ? `${rUsed} / ${rLim} MB (${ramPct}%${rPeak > 0 ? ` • Đỉnh ${rPeak} MB` : ""})`
          : (rUsed > 0 ? `${rUsed} MB` : "Cloud Linux");
        const upM = Math.floor(up / 60);
        const sleepStr = sleeping > 0 ? ` (<span style="color:#7DD3FC;">${sleeping} ngủ ngầm</span>)` : "";
        const ramBar = rLim > 0
          ? `<div class="ram-track"><div class="ram-fill ${ramCls}" style="width:${ramPct}%;"></div></div>`
          : "";
        const tip = si.low_mem
          ? `<div style="color:#FDE047;margin-top:4px;">⚡ Gói Free tiết kiệm RAM: chạy tối đa ${maxT} tab đếm giờ cùng lúc (💤 ngủ chạy ngầm vẫn đếm giờ; ⏹ ngủ sâu chỉ giữ cookie, KHÔNG chạy giờ).</div>`
          : "";
        const drainLine = si.browser_recycle_pending
          ? `<div style="color:#FDE047;margin-top:4px;">🧹 Đang chờ các tab đang học xong bài để xả sạch cache Chromium (không mất tiến độ).</div>`
          : "";
        const handoffLine = si.takeover_in_progress
          ? `<div style="color:#7DD3FC;margin-top:4px;">🔄 Đang tiếp nhận dữ liệu từ máy chủ trước &amp; tự học tiếp...</div>`
          : (si.standby_mode
            ? `<div style="color:#FDE047;margin-top:4px;">⏸ Máy chủ đang ở chế độ chờ (Standby) — máy chủ khác đang chạy chính.</div>`
            : "");
        const healPills = `<div class="health-pills">`
          + `<span class="health-pill">🛠 Watchdog: <b>${Number(an.watchdog_heals_count || 0)}</b></span>`
          + `<span class="health-pill">🔑 Tự ĐN: <b>${Number(an.auto_relogins_count || 0)}</b></span>`
          + `<span class="health-pill">🧹 Xả RAM: <b>${Number(an.ram_recycles_count || 0)}</b></span>`
          + `<span class="health-pill">⚡ Xong phiên: <b>${Number(an.lessons_completed_session || 0)} bài</b></span>`
          + `</div>`;
        let syncLine = "";
        if (si.remote_sync_enabled) {
          const stMap = { restored: "Đã khôi phục", synced: "Đã đồng bộ", idle: "Sẵn sàng", error: "Lỗi đồng bộ" };
          const stLabel = stMap[si.remote_sync_status] || String(si.remote_sync_status || "Bật");
          const syncErr = si.remote_sync_error ? ` (${escapeHtml(si.remote_sync_error)})` : "";
          syncLine = `<div style="color:#7DD3FC;margin-top:4px;">☁ Đồng bộ Cloud 24/7: <b>${escapeHtml(stLabel)}</b> (tự khôi phục &amp; học tiếp khi server restart)${syncErr}</div>`;
        } else {
          syncLine = `<div style="color:#94A3B8;margin-top:4px;">💾 Đồng bộ Cloud: <b>Tắt</b> — đang dùng sao lưu tự động trên ĐT</div>`;
        }
        if (elBtnPushSyncNow) elBtnPushSyncNow.style.display = si.remote_sync_enabled ? "inline-flex" : "none";
        if (elAlertsTestRow) elAlertsTestRow.style.display = an.alerts_enabled ? "flex" : "none";
        const bk = loadLocalBackup();
        const bkCnt = bk ? bk.entries.length : 0;
        const bkCp = bk ? formatCheckpointSummary(bk.checkpoint) : "";
        const bkLine = bkCnt > 0
          ? `<div style="color:#86EFAC;margin-top:4px;">💾 Sao lưu ĐT: <b>${bkCnt} HV</b> (${escapeHtml(formatBackupTime(bk.saved_at))})${bkCp ? " • " + escapeHtml(bkCp) : ""}</div>`
          : `<div style="color:#94A3B8;margin-top:4px;">💾 Sao lưu ĐT: Chưa có dữ liệu</div>`;
        elServerHealth.innerHTML =
          `<b>Trạng thái Cloud:</b> Đang mở <b>${open}/${maxT}</b> tab${sleepStr} • Uptime: <b>${upM} phút</b>`
          + `<div style="margin-top:3px;">RAM: <b>${ramStr}</b></div>${ramBar}${healPills}${tip}${drainLine}${handoffLine}${syncLine}${bkLine}`;
        renderMaintenanceButtons();
        syncQualityButtons();
      }

      function syncQualityButtons() {
        if (elBtnQualSaver) elBtnQualSaver.classList.toggle("active", frameQualityMode === "saver");
        if (elBtnQualBalanced) elBtnQualBalanced.classList.toggle("active", frameQualityMode === "balanced");
        if (elBtnQualHd) elBtnQualHd.classList.toggle("active", frameQualityMode === "hd");
      }

      function setFrameQuality(mode) {
        if (mode !== "saver" && mode !== "balanced" && mode !== "hd") return;
        frameQualityMode = mode;
        try { localStorage.setItem(FRAME_QUAL_KEY, mode); } catch (_e) {}
        syncQualityButtons();
        const labels = { saver: "📶 4G Tiết kiệm dữ liệu", balanced: "⚖️ Chất lượng chuẩn", hd: "✨ Sắc nét HD" };
        showToast(labels[mode]);
      }

      function formatRelTime(tsSec) {
        const diff = Math.max(0, Math.floor(Date.now() / 1000) - Number(tsSec || 0));
        if (diff < 60) return `${diff}s`;
        if (diff < 3600) return `${Math.floor(diff / 60)}p`;
        if (diff < 86400) return `${Math.floor(diff / 3600)}g`;
        return `${Math.floor(diff / 86400)}n`;
      }

      function activityIcon(kind) {
        const map = {
          lesson_done: "✅",
          course_done: "🎓",
          round_done: "🏆",
          watchdog_heal: "🛠",
          relogin: "🔑",
          ram_drain: "🧹",
          priority: "⚡",
          strategy: "🧠"
        };
        return map[kind] || "ℹ️";
      }

      function renderActivityFeed(events) {
        if (!elActivityList) return;
        elActivityList.style.display = activityExpanded ? "flex" : "none";
        if (elBtnToggleActivity) {
          elBtnToggleActivity.textContent = activityExpanded ? "📜 Nhật ký 24/7 ▾" : "📜 Nhật ký 24/7 ▸";
        }
        const list = Array.isArray(events) ? events : (Array.isArray(state.recent_activity) ? state.recent_activity : []);
        if (!list.length) {
          elActivityList.innerHTML = `<div style="font-size:11.5px;color:var(--muted);padding:4px 2px;">Chưa có sự kiện nào trong phiên này.</div>`;
          return;
        }
        elActivityList.innerHTML = list.map(ev => {
          return `<div class="activity-row"><span>${activityIcon(ev.kind)}</span><span class="activity-msg">${escapeHtml(ev.message || "")}</span><span class="activity-time">${escapeHtml(formatRelTime(ev.ts))}</span></div>`;
        }).join("");
      }

      function renderStrategyButtons() {
        const strat = String((state.auto_rotate && state.auto_rotate.strategy) || "order");
        if (elBtnStratOrder) elBtnStratOrder.classList.toggle("active", strat === "order");
        if (elBtnStratSmart) elBtnStratSmart.classList.toggle("active", strat === "smart");
        if (elBtnStratFinish) elBtnStratFinish.classList.toggle("active", strat === "finish_first");
      }

      function isDefaultPlaceholderAccounts(accounts) {
        if (!Array.isArray(accounts) || !accounts.length) return true;
        return accounts.every(a => {
          const cccd = String((a && a.cccd) || "").replace(/\\D+/g, "");
          const note = String((a && a.note) || "").trim();
          const name = String((a && a.name) || "").trim();
          const isDefName = /^học viên(\\s+\\d+)?$/i.test(name);
          return !cccd && !note && !(a && a.has_saved_session) && !(a && a.logged_in) && isDefName;
        });
      }

      function extractBackupEntries(accounts) {
        if (!Array.isArray(accounts)) return [];
        const out = [];
        const seen = new Set();
        for (const a of accounts) {
          if (!a) continue;
          const name = String(a.name || "").trim();
          const note = String(a.note || "").trim();
          const cccd = String(a.cccd || "").replace(/\\D+/g, "");
          const isDefName = /^học viên(\\s+\\d+)?$/i.test(name);
          if (!cccd && !note && isDefName) continue;
          const key = cccd.length === 12 ? ("c:" + cccd) : ("n:" + name + "|" + note);
          if (seen.has(key)) continue;
          seen.add(key);
          out.push({ name: name || "Học viên", cccd: cccd.length === 12 ? cccd : "", note });
        }
        return out;
      }

      function loadLocalBackup() {
        try {
          const raw = localStorage.getItem(LOCAL_BACKUP_KEY);
          if (!raw) return null;
          const parsed = JSON.parse(raw);
          if (!parsed || !Array.isArray(parsed.entries) || !parsed.entries.length) return null;
          return {
            saved_at: Number(parsed.saved_at || 0),
            entries: parsed.entries,
            checkpoint: parsed.checkpoint && typeof parsed.checkpoint === "object" ? parsed.checkpoint : null
          };
        } catch (_e) {
          return null;
        }
      }

      function checkpointHasProgress(cp) {
        if (!cp || typeof cp !== "object") return false;
        const sm = cp.summary || {};
        if (Number(sm.completed_lessons || 0) > 0 || Number(sm.completed_courses || 0) > 0 || Number(sm.in_progress_students || 0) > 0 || Number(sm.completed_students_in_round || 0) > 0) {
          return true;
        }
        const ar = cp.auto_rotate || {};
        return !!(ar.active || (Array.isArray(ar.queue_keys) && ar.queue_keys.length));
      }

      function formatCheckpointSummary(cp) {
        if (!cp || typeof cp !== "object") return "";
        const sm = cp.summary || {};
        const parts = [];
        if (Number(sm.completed_lessons || 0) > 0) parts.push(`${Number(sm.completed_lessons)} bài xong`);
        if (Number(sm.completed_courses || 0) > 0) parts.push(`${Number(sm.completed_courses)} môn xong`);
        if (Number(sm.in_progress_students || 0) > 0) parts.push(`${Number(sm.in_progress_students)} đang học dở`);
        return parts.length ? `Đã nhớ tiến độ: ${parts.join(" • ")}` : "";
      }

      function saveLocalBackupFromState(accounts, checkpoint) {
        if (isDefaultPlaceholderAccounts(accounts)) return;
        const entries = extractBackupEntries(accounts);
        if (!entries.length) return;
        const prev = loadLocalBackup();
        const effCp = checkpointHasProgress(checkpoint)
          ? checkpoint
          : (prev && checkpointHasProgress(prev.checkpoint) ? prev.checkpoint : (checkpoint || null));
        const sig = JSON.stringify({ entries, checkpoint: effCp });
        if (sig === lastBackupSignature) return;
        try {
          localStorage.setItem(LOCAL_BACKUP_KEY, JSON.stringify({
            saved_at: Date.now(),
            entries,
            checkpoint: effCp
          }));
          lastBackupSignature = sig;
        } catch (_e) {}
      }

      function formatBackupTime(ts) {
        if (!ts) return "vừa lưu";
        try {
          const d = new Date(ts);
          const pad = n => String(n).padStart(2, "0");
          return `${pad(d.getHours())}:${pad(d.getMinutes())} ${pad(d.getDate())}/${pad(d.getMonth() + 1)}`;
        } catch (_e) {
          return "đã lưu";
        }
      }

      function renderMaintenanceButtons() {
        const backup = loadLocalBackup();
        const cnt = backup ? backup.entries.length : 0;
        if (elBtnResetProgress) {
          const hasProg = !!(backup && checkpointHasProgress(backup.checkpoint)) || checkpointHasProgress(state.learning_checkpoint);
          elBtnResetProgress.disabled = !hasProg;
          elBtnResetProgress.textContent = pendingResetProgress ? "Xác nhận học lại?" : "🧹 Xóa tiến độ";
        }
        if (elBtnClearLocalBackup) {
          elBtnClearLocalBackup.disabled = cnt === 0;
          elBtnClearLocalBackup.textContent = pendingClearBackup ? "Xác nhận xóa?" : "🗑 Xóa sao lưu ĐT";
        }
      }

      async function restoreFromLocalBackup(autoLogin) {
        if (restoreBusy) return;
        const backup = loadLocalBackup();
        if (!backup || !backup.entries.length) {
          showToast("Chưa có danh sách sao lưu trên điện thoại");
          return;
        }
        restoreBusy = true;
        renderMaintenanceButtons();
        try {
          const cccdEntries = [];
          const extraLines = [];
          for (const ent of backup.entries) {
            const digits = String((ent && ent.cccd) || "").replace(/\\D+/g, "");
            const name = String((ent && ent.name) || "").trim() || "Học viên";
            const note = String((ent && ent.note) || "").trim();
            if (digits.length === 12) {
              cccdEntries.push({ name, cccd: digits });
            } else {
              extraLines.push(note ? `${name} | ${note}` : name);
            }
          }
          let restoredCount = 0;
          let cpRestored = null;
          if (cccdEntries.length) {
            const resp = await apiPost("/api/cccd/apply_login", {
              entries: cccdEntries,
              remove_empty_placeholders: true,
              move_to_front: true,
              auto_login: !!autoLogin,
              auto_start_learning: !!autoLogin,
              checkpoint: backup.checkpoint || null
            });
            if (resp && resp.ok) {
              restoredCount += Number(resp.applied_count || cccdEntries.length);
              if (resp.checkpoint_restored) cpRestored = resp.checkpoint_restored;
            }
          }
          if (extraLines.length) {
            const resp2 = await apiPost("/api/accounts/batch", { lines: extraLines });
            if (resp2 && resp2.ok) restoredCount += Number(resp2.added_count || extraLines.length);
            if (!cccdEntries.length && backup.checkpoint) {
              const rCp = await apiPost("/api/rotation/restore", { checkpoint: backup.checkpoint, resume_now: !!autoLogin });
              if (rCp && rCp.restored) cpRestored = rCp.restored;
            }
          }
          if (restoredCount > 0) {
            const hasCp = cpRestored && (Number(cpRestored.in_progress_count || 0) > 0 || Number(cpRestored.skipped_completed_count || 0) > 0);
            showToast(autoLogin
              ? (hasCp
                ? `🚀 Đã khôi phục ${restoredCount} HV & tự ĐN để học tiếp tiến độ`
                : `🚀 Đã khôi phục ${restoredCount} học viên & đang tự đăng nhập`)
              : `✅ Đã khôi phục danh sách ${restoredCount} học viên`);
          }
          await loadState();
        } finally {
          restoreBusy = false;
          renderMaintenanceButtons();
        }
      }

      function renderUI() {
        const acc = activeAccount();
        if (acc) {
          elTitle.textContent = "#" + acc.index + " " + acc.name + (acc.page_title ? " • " + acc.page_title : "");
          elDot.className = "dot " + (acc.status || "idle");
          elClock.textContent = formatMmSs(acc);
          const fin = isTimerFinished(acc);
          elClock.classList.toggle("attn", !fin && isNeedsAttn(acc));
          elClock.style.color = fin ? "#4ADE80" : (acc.timer_paused ? "#FB923C" : "");
          if (acc.sleeping) {
            if (loadedFrameAccId === acc.id) loadedFrameAccId = "";
            elPh.style.display = "flex";
            elPhText.textContent = "💤 Đang ngủ chạy ngầm — Phiên đã đăng nhập vẫn đếm giờ";
            elPhClock.style.display = "block";
            if (acc.has_lesson_timer) {
              elPhClock.textContent = formatMmSs(acc);
              elPhClock.style.color = fin ? "#4ADE80" : (acc.timer_paused ? "#FB923C" : "#38BDF8");
            } else {
              elPhClock.textContent = "Đã đăng nhập • Chưa vào bài";
              elPhClock.style.color = "#93C5FD";
            }
            elPhSubNote.textContent = "Không tốn lưu lượng truyền ảnh. Có thể bấm Bài tiếp ⏭ trực tiếp hoặc đánh thức 0ms.";
            elWakeActive.style.display = "inline-flex";
            elWakeActive.textContent = "▶ Đánh thức xem màn hình";
          } else if (!acc.initialized) {
            if (loadedFrameAccId === acc.id) loadedFrameAccId = "";
            elPh.style.display = "flex";
            elPhText.textContent = acc.rotation_state === "queued"
              ? `⏳ Đang chờ lượt #${acc.queue_pos || 1} — tự mở học khi có slot.`
              : (acc.rotation_state === "completed"
                ? "✅ Đã học xong lượt • Tự ngủ sâu."
                : (acc.has_saved_session
                  ? "⏹ Tài khoản đang ngủ sâu (đã lưu cookie • KHÔNG chạy giờ học). Bấm Mở để tiếp tục đếm giờ."
                  : "Tài khoản này chưa mở."));
            elPhClock.style.display = "none";
            elPhSubNote.textContent = DEFAULT_PH_SUB;
            elWakeActive.style.display = "inline-flex";
            elWakeActive.textContent = "▶ Mở phiên học này";
          } else {
            elPhClock.style.display = "none";
            elWakeActive.style.display = "none";
            elPhSubNote.textContent = DEFAULT_PH_SUB;
            if (loadedFrameAccId === acc.id) {
              elPh.style.display = "none";
            } else {
              elPh.style.display = "flex";
              elPhText.textContent = "Đang tải màn hình phiên học...";
            }
          }
        }
        syncLessonNavButtons(acc);
        const wantedPids = new Set(state.accounts.map(a => a.id));
        for (const node of [...elPills.children]) {
          if (!wantedPids.has(node.dataset.pid)) node.remove();
        }
        for (let idx = 0; idx < state.accounts.length; idx++) {
          const a = state.accounts[idx];
          let b = elPills.querySelector(`[data-pid="${a.id}"]`);
          if (!b) {
            b = document.createElement("button");
            b.type = "button";
            b.dataset.pid = a.id;
            b.onclick = () => selectAccount(b.dataset.pid);
            elPills.appendChild(b);
          }
          if (elPills.children[idx] !== b) {
            elPills.insertBefore(b, elPills.children[idx] || null);
          }
          let cls = "acc-pill";
          const doneRound = a.rotation_state === "completed" && !a.initialized;
          if (acc && a.id === acc.id) cls += " active";
          if (isTimerFinished(a) || doneRound) cls += " done";
          else if (isNeedsAttn(a)) cls += " attn";
          if (b.className !== cls) b.className = cls;
          const timeSuffix = (a.initialized && a.has_lesson_timer)
            ? ` (${formatMmSs(a)})`
            : (doneRound ? " (Xong lượt)" : "");
          const sleepPrefix = a.sleeping ? "💤 " : (doneRound ? "✅ " : "");
          const nextHtml = `<span class="dot ${a.status || 'idle'}"></span>${sleepPrefix}#${a.index} ${escapeHtml(a.name)}${timeSuffix}`;
          if (b._lastHtml !== nextHtml) {
            b.innerHTML = nextHtml;
            b._lastHtml = nextHtml;
          }
        }
        const elStartRotateNow = document.getElementById("btnStartRotateNow");
        const elRotLine = document.getElementById("rotationStatusLine");
        const elRotBadge = document.getElementById("rotationStatusBadge");
        const rot = state.auto_rotate || {};
        if (elStartRotateNow) {
          const rActive = !!rot.active;
          elStartRotateNow.classList.toggle("active", rActive);
          elStartRotateNow.textContent = rActive ? "⏹ Tạm dừng" : "▶ Tự học ngay";
        }
        const qCnt = Number(rot.queued_count || 0);
        const cCnt = Number(rot.completed_count || 0);
        const rCnt = Number(rot.running_count || 0);
        const tCnt = Number(rot.total_count || 0);
        const rnd = Number(rot.round || 1);
        const cIdx = Number(rot.course_index || 0);
        const cTitle = String(rot.current_course_title || "").trim();
        const courseLabel = cIdx > 0
          ? (`Môn #${cIdx}` + (cTitle ? ` (${cTitle})` : "") + " • ")
          : "";
        const recyclePending = !!(state.server_info && state.server_info.browser_recycle_pending);
        if (elRotBadge) {
          if (rot.active && recyclePending) {
            elRotBadge.className = "badge warn";
            elRotBadge.textContent = "🧹 Chờ xả RAM";
          } else if (rot.active) {
            elRotBadge.className = "badge info";
            elRotBadge.textContent = "Đang chạy";
          } else if (rot.finished_all || (cCnt > 0 && tCnt > 0 && qCnt === 0 && rCnt === 0)) {
            elRotBadge.className = "badge ok";
            elRotBadge.textContent = "Hoàn tất";
          } else {
            elRotBadge.className = "badge";
            elRotBadge.textContent = "Sẵn sàng";
          }
        }
        if (elRotLine) {
          if (rot.active) {
            elRotLine.style.color = recyclePending ? "#FDE047" : "#7DD3FC";
            elRotLine.textContent = `🔄 ${courseLabel}Bài #${rnd}: chạy ${rCnt} • chờ ${qCnt} • xong ${cCnt}${tCnt > 0 ? "/" + tCnt : ""}${recyclePending ? " • 🧹 Đang chờ xong bài để xả RAM" : ""}`;
          } else if (rot.finished_all) {
            elRotLine.style.color = "#4ADE80";
            elRotLine.textContent = `🏁 Đã học xong tất cả các môn & bài • Tất cả tab đã ngủ sâu`;
          } else if (cCnt > 0 && tCnt > 0 && qCnt === 0 && rCnt === 0) {
            elRotLine.style.color = "#4ADE80";
            elRotLine.textContent = `✅ Đã hoàn thành xoay vòng ${cCnt}/${tCnt} tài khoản`;
          } else {
            elRotLine.style.color = "#94A3B8";
            elRotLine.textContent = "Tự xoay vòng, tự qua bài & tự qua môn đang chạy ngầm.";
          }
        }
        renderHealth();
        if (viewMode === "grid") renderGridShell();
        if (viewMode === "timer") renderTimerList();
        if (viewMode === "progress") renderProgressView();
        if (viewMode === "accounts") renderAccountsList();
        if (elCoursesModal.style.display === "flex") renderCoursesModal();
      }

      function canonicalCoursePathJs(rawUrl) {
        const s = String(rawUrl || "").trim();
        if (!s) return "";
        try {
          const u = new URL(s, window.location.origin);
          return (u.pathname || "/").replace(/\\/+$/, "").toLowerCase() || "/";
        } catch (_e) {
          return s.split("?")[0].split("#")[0].replace(/\\/+$/, "").toLowerCase();
        }
      }

      function formatDailyStudyVi(sec) {
        const s = Math.max(0, Math.floor(Number(sec || 0)));
        if (s === 0) return "0p";
        if (s < 60) return "<1p";
        const h = Math.floor(s / 3600);
        const m = Math.floor((s % 3600) / 60);
        return h > 0 ? `${h}h ${String(m).padStart(2, "0")}p` : `${m}p`;
      }

      function renderProgressView() {
        const si = (state && state.server_info) || {};
        const an = (state && state.analytics) || {};
        const ps = si.progress_sync || {};
        const running = !!ps.running;
        const avgPct = Math.max(0, Math.min(100, Number(an.overall_avg_pct || 0)));
        const totalDailySec = (an.daily_study_total_sec !== undefined && an.daily_study_total_sec !== null)
          ? Number(an.daily_study_total_sec || 0)
          : (state.accounts || []).reduce((sum, x) => sum + Number(x.daily_study_sec || 0), 0);
        if (elKpiOverallPct) elKpiOverallPct.textContent = `${avgPct}%`;
        if (elKpiOverallBar) elKpiOverallBar.style.width = `${avgPct}%`;
        if (elKpiStudentsDone) elKpiStudentsDone.textContent = `${Number(an.students_all_done || 0)}/${Number(an.total_students || (state.accounts || []).length)}`;
        if (elKpiSpeed) elKpiSpeed.textContent = `${Number(an.lessons_per_hour || 0)} bài/h`;
        if (elKpiEta) {
          const etaM = Number(an.eta_round_minutes || 0);
          elKpiEta.textContent = etaM > 0 ? `~${etaM} phút` : "--";
        }
        if (elKpiDailyStudy) elKpiDailyStudy.textContent = formatDailyStudyVi(totalDailySec);
        if (elBtnProgFilterStudied) elBtnProgFilterStudied.classList.toggle("active", progressOnlyStudied);
        if (elBtnProgFilterAll) elBtnProgFilterAll.classList.toggle("active", !progressOnlyStudied);
        const stMapBtns = {
          all: "btnProgStAll", active: "btnProgStActive",
          incomplete: "btnProgStIncomplete", done: "btnProgStDone"
        };
        for (const [k, bid] of Object.entries(stMapBtns)) {
          const elB = document.getElementById(bid);
          if (elB) elB.classList.toggle("active", progressStatusFilter === k);
        }
        if (elProgressSyncBadge) {
          elProgressSyncBadge.className = "badge " + (running ? "info" : (ps.error ? "err" : (ps.last_at ? "ok" : "")));
          elProgressSyncBadge.textContent = running
            ? `Đang đồng bộ ${ps.done || 0}/${ps.total || 0}`
            : (ps.error ? "Có lỗi" : (ps.last_at ? "Đã đồng bộ" : "Sẵn sàng"));
        }
        if (elBtnSyncAllProgress) {
          elBtnSyncAllProgress.disabled = running;
          elBtnSyncAllProgress.textContent = running
            ? `⏳ Đang đồng bộ (${ps.done || 0}/${ps.total || 0}${ps.current_name ? " • " + ps.current_name : ""})...`
            : "🔄 Đồng bộ % tất cả học viên";
        }
        if (elProgressSyncSummary) {
          if (running) {
            elProgressSyncSummary.textContent = `Đang đọc % trực tiếp từ EcoTek cho ${ps.current_name || "..."} (${ps.updated || 0} HV đã cập nhật).`;
          } else if (ps.last_at) {
            const dt = new Date(Number(ps.last_at) * 1000);
            const hhmm = dt.toLocaleTimeString("vi-VN", { hour: "2-digit", minute: "2-digit", second: "2-digit" });
            elProgressSyncSummary.textContent = `Lần đồng bộ gần nhất: ${hhmm} • Cập nhật ${ps.updated || 0}/${ps.total || 0} học viên. Đạt 100% Complete tự chuyển môn riêng.`;
          } else {
            elProgressSyncSummary.textContent = "Bấm đồng bộ để lấy % từng môn của tất cả học viên (không tốn RAM, không ngắt tab đang học).";
          }
        }
        if (!elProgressStudentsList) return;
        elProgressStudentsList.innerHTML = "";
        const qNorm = String(progressSearchQuery || "").trim().toLowerCase();
        for (const a of (state.accounts || [])) {
          const allCourses = Array.isArray(a.courses) ? a.courses : [];
          const doneCount = allCourses.filter(c => c.completed || Number(c.progress_pct) >= 100).length;
          const totalCount = allCourses.length;
          const isAllDone = totalCount > 0 && doneCount >= totalCount;
          if (qNorm) {
            const hay = `${a.name || ""} ${a.cccd || ""} ${a.note || ""}`.toLowerCase();
            if (!hay.includes(qNorm)) continue;
          }
          if (progressStatusFilter === "active" && !a.initialized) continue;
          if (progressStatusFilter === "done" && !isAllDone) continue;
          if (progressStatusFilter === "incomplete" && isAllDone) continue;
          const card = document.createElement("div");
          card.className = "pv-student-card";
          const curCoursePath = canonicalCoursePathJs(a.current_course_url || "");
          const isCourseStudied = (c) => {
            if (c.completed) return true;
            if (c.progress_pct !== null && c.progress_pct !== undefined && Number(c.progress_pct) > 0) return true;
            const cp = canonicalCoursePathJs(c.url || "");
            if (curCoursePath && cp && cp === curCoursePath) return true;
            return false;
          };
          const courses = progressOnlyStudied ? allCourses.filter(isCourseStudied) : allCourses;
          const top = document.createElement("div");
          top.className = "row";
          top.style.justifyContent = "space-between";
          const titleSpan = document.createElement("span");
          titleSpan.style.cssText = "font-size:13.5px;font-weight:700;flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;";
          titleSpan.textContent = `#${a.index} ${a.name}`;
          const rightWrap = document.createElement("div");
          rightWrap.className = "row";
          rightWrap.style.gap = "6px";
          const badge = document.createElement("span");
          badge.className = "badge " + (totalCount > 0 && doneCount === totalCount ? "ok" : (doneCount > 0 ? "info" : ""));
          badge.textContent = totalCount > 0
            ? (progressOnlyStudied ? `${doneCount}/${courses.length || 0} đang học` : `${doneCount}/${totalCount} Complete`)
            : "Chưa sync";
          const syncBtn = document.createElement("button");
          syncBtn.type = "button";
          syncBtn.style.cssText = "height:26px;padding:0 8px;font-size:11.5px;";
          syncBtn.textContent = "↻";
          syncBtn.title = "Đồng bộ % riêng học viên này";
          syncBtn.onclick = async () => {
            syncBtn.disabled = true;
            syncBtn.textContent = "…";
            const r = await apiPost("/api/courses/sync_progress", { account_id: a.id });
            if (r && r.ok) showToast(`Đã đồng bộ % cho ${a.name}`);
            await loadState();
          };
          const delBtn = document.createElement("button");
          const isPendingDel = pendingDeleteId === a.id;
          delBtn.type = "button";
          delBtn.className = "pv-del-btn" + (isPendingDel ? " confirming" : "");
          delBtn.textContent = isPendingDel ? "Xác nhận?" : "🗑 Xóa";
          delBtn.title = "Xóa học viên này";
          delBtn.onclick = (ev) => {
            ev.stopPropagation();
            handleDeleteAccountClick(a);
          };
          rightWrap.appendChild(badge);
          rightWrap.appendChild(syncBtn);
          rightWrap.appendChild(delBtn);
          top.appendChild(titleSpan);
          top.appendChild(rightWrap);
          card.appendChild(top);
          const metaRow = document.createElement("div");
          metaRow.className = "pv-student-meta";
          const metaLeft = document.createElement("span");
          metaLeft.textContent = "🕒 Học hôm nay: ";
          const dailyVal = document.createElement("span");
          dailyVal.className = "pv-daily-time" + (a.daily_limit_reached ? " limit" : "");
          dailyVal.textContent = formatDailyStudyVi(a.daily_study_sec);
          metaLeft.appendChild(dailyVal);
          metaRow.appendChild(metaLeft);
          if (a.daily_limit_reached) {
            const limitBadge = document.createElement("span");
            limitBadge.className = "badge warn";
            limitBadge.textContent = "Đủ 8h/ngày";
            metaRow.appendChild(limitBadge);
          }
          card.appendChild(metaRow);
          if (!allCourses.length) {
            const empty = document.createElement("div");
            empty.style.cssText = "font-size:11.5px;color:#94A3B8;";
            if (a.courses_logged_in === false) {
              empty.style.color = "#FDE047";
              empty.textContent = "⚠️ Phiên EcoTek hết hạn — đang tự đăng nhập lại bằng CCCD...";
            } else if (a.has_saved_session || a.initialized) {
              empty.textContent = "⚠️ Chưa có môn nào trong «Khóa học của tôi» trên EcoTek (0 môn). Bấm ↻ để kiểm tra lại.";
            } else {
              empty.textContent = "Chưa đăng nhập EcoTek.";
            }
            card.appendChild(empty);
          } else if (!courses.length) {
            const empty = document.createElement("div");
            empty.style.cssText = "font-size:11.5px;color:#94A3B8;";
            empty.textContent = "Chưa bắt đầu môn nào (bấm «Tất cả môn» để xem danh sách).";
            card.appendChild(empty);
          } else {
            for (const c of courses) {
              const isDone = !!(c.completed || (c.progress_pct !== null && c.progress_pct !== undefined && Number(c.progress_pct) >= 100));
              const pctVal = isDone ? 100 : (c.progress_pct !== null && c.progress_pct !== undefined ? Math.max(0, Math.min(100, Number(c.progress_pct))) : 0);
              const row = document.createElement("div");
              row.className = "pv-course-row";
              const rTop = document.createElement("div");
              rTop.className = "pv-course-top";
              const rTitle = document.createElement("span");
              rTitle.className = "pv-course-title";
              rTitle.textContent = c.title || "Môn học";
              const rPct = document.createElement("span");
              rPct.className = "pv-course-pct" + (isDone ? " done" : "");
              rPct.textContent = isDone ? "✅ 100% Complete" : (c.progress_pct !== null && c.progress_pct !== undefined ? `${pctVal}%` : "--%");
              rTop.appendChild(rTitle);
              rTop.appendChild(rPct);
              const track = document.createElement("div");
              track.className = "pv-bar-track";
              const fill = document.createElement("div");
              fill.className = "pv-bar-fill" + (isDone ? " done" : "");
              fill.style.width = `${pctVal}%`;
              track.appendChild(fill);
              row.appendChild(rTop);
              row.appendChild(track);
              card.appendChild(row);
            }
          }
          elProgressStudentsList.appendChild(card);
        }
      }

      function renderGridShell() {
        const existing = new Set([...elGrid.children].map(c => c.dataset.id));
        const wanted = new Set(state.accounts.map(a => a.id));
        for (const id of existing) {
          if (!wanted.has(id)) {
            const node = elGrid.querySelector(`[data-id="${id}"]`);
            if (node) node.remove();
          }
        }
        for (let idx = 0; idx < state.accounts.length; idx++) {
          const a = state.accounts[idx];
          let card = elGrid.querySelector(`[data-id="${a.id}"]`);
          if (!card) {
            card = document.createElement("div");
            card.className = "grid-card";
            card.dataset.id = a.id;
            card.innerHTML = `<div class="grid-thumb-wrap"><img class="grid-thumb" alt="" /><div class="grid-idle-badge">Đang ngủ — chạm để mở</div></div><div class="grid-meta"><span class="dot"></span><span class="name"></span><span class="elapsed"></span></div>`;
            card.onclick = () => {
              const cur = accountById(card.dataset.id);
              selectAccount(card.dataset.id, cur && cur.sleeping ? false : true);
              setViewMode("single");
            };
            elGrid.appendChild(card);
          }
          if (elGrid.children[idx] !== card) {
            elGrid.insertBefore(card, elGrid.children[idx] || null);
          }
          const doneRound = a.rotation_state === "completed" && !a.initialized;
          card.classList.toggle("active", a.id === state.active_account_id);
          card.classList.toggle("sleeping", !!a.sleeping);
          card.classList.toggle("attn", isNeedsAttn(a));
          card.querySelector(".dot").className = "dot " + (a.status || "idle");
          card.querySelector(".name").textContent = "#" + a.index + " " + a.name;
          const elEl = card.querySelector(".elapsed");
          elEl.textContent = (a.initialized && a.has_lesson_timer)
            ? formatMmSs(a)
            : (doneRound ? "✅ Xong" : "--:--");
          elEl.style.color = doneRound ? "#4ADE80" : "";
          const badge = card.querySelector(".grid-idle-badge");
          if (a.sleeping) {
            badge.style.display = "flex";
            const clkTxt = a.has_lesson_timer ? formatMmSs(a) : "Đã đăng nhập";
            const fin = isTimerFinished(a);
            const clkColor = fin ? "#4ADE80" : (a.timer_paused ? "#FB923C" : "#7DD3FC");
            badge.innerHTML = `<div>💤 Ngủ chạy ngầm</div><div class="grid-sleep-clock" style="color:${clkColor};">${escapeHtml(clkTxt)}</div>`;
          } else if (!a.initialized) {
            badge.style.display = "flex";
            if (doneRound) {
              badge.innerHTML = `<div style="color:#4ADE80;font-weight:700;">✅ Xong lượt • Ngủ sâu</div>`;
            } else {
              badge.textContent = a.rotation_state === "queued"
                ? `⏳ Chờ lượt #${a.queue_pos || 1} — tự mở`
                : (a.has_saved_session ? "⏹ Ngủ sâu (không chạy giờ) — chạm mở" : "Chưa mở — chạm để mở");
            }
          } else {
            badge.style.display = "none";
          }
        }
      }

      function renderTimerList() {
        renderStrategyButtons();
        renderActivityFeed();
        elTimerList.innerHTML = "";
        for (const a of state.accounts) {
          const card = document.createElement("div");
          const fin = isTimerFinished(a);
          const doneRound = a.rotation_state === "completed" && !a.initialized;
          const isQueued = a.rotation_state === "queued" && !a.initialized;
          const paused = !!a.timer_paused && !fin;
          const attn = !fin && !paused && isNeedsAttn(a);
          let cls = "timer-card";
          if (a.id === state.active_account_id) cls += " active";
          if (fin || doneRound) cls += " done";
          else if (paused) cls += " paused";
          else if (attn) cls += " attn";
          if (!doneRound && (!a.initialized || !a.has_lesson_timer)) cls += " idle";
          card.className = cls;
          card.dataset.tid = a.id;
          const pct = doneRound ? 100 : progressPct(a);
          const doneLessonsNote = Number(a.completed_lessons_count || 0) > 0
            ? ` (xong ${Number(a.completed_lessons_count)} bài)`
            : "";
          const subText = a.sleeping
            ? ("💤 Ngủ chạy ngầm • " + (a.timer_note || a.page_title || "Đã đăng nhập"))
            : (!a.initialized
              ? (isQueued
                ? `⏳ Chờ lượt #${a.queue_pos || 1} (tự mở học khi có slot)`
                : (doneRound
                  ? `✅ Đã xong lượt • Tự ngủ sâu${doneLessonsNote}`
                  : (a.has_saved_session ? "⏹ Ngủ sâu (đã lưu cookie • không chạy giờ)" : "Chưa mở")))
              : (a.timer_note || a.page_title || "Chưa vào bài học"));
          const mmssDisplay = doneRound ? "✅ Xong lượt" : (fin ? "✅ 00:00" : formatMmSs(a));
          const mmssStyle = doneRound ? ' style="font-size:14px;"' : "";
          const doneBtnCls = doneRound ? "timer-done-btn undo" : "timer-done-btn";
          const doneBtnLbl = doneRound ? "↩ Học lại" : "✅ Xong";
          const prioBtnHtml = isQueued
            ? `<button class="timer-prio-btn" type="button" title="Đưa học viên này lên đầu hàng đợi">⚡ Ưu tiên</button>`
            : "";
          const isPendingDel = pendingDeleteId === a.id;
          card.innerHTML = `
            <div class="timer-top">
              <span class="dot ${a.status || 'idle'}"></span>
              <span class="timer-name">#${a.index} ${escapeHtml(a.name)}</span>
              <span class="timer-mmss"${mmssStyle}>${mmssDisplay}</span>
            </div>
            <div class="timer-sub">
              <span class="timer-page">${escapeHtml(subText)}</span>
              ${prioBtnHtml}
              <button class="${doneBtnCls}" type="button" title="${doneRound ? "Bỏ đánh dấu xong lượt" : "Đánh dấu học viên này đã xong lượt"}">${doneBtnLbl}</button>
              <button class="timer-del-btn${isPendingDel ? ' confirming' : ''}" type="button" title="Xóa học viên này">${isPendingDel ? 'Xác nhận?' : '🗑 Xóa'}</button>
            </div>
            <div class="prog-track"><div class="prog-fill" style="width:${pct}%"></div></div>
          `;
          card.onclick = () => {
            selectAccount(a.id);
            setViewMode("single");
          };
          const pBtn = card.querySelector(".timer-prio-btn");
          if (pBtn) {
            pBtn.onclick = async (ev) => {
              ev.stopPropagation();
              const r = await apiPost("/api/rotation/prioritize", { account_id: a.id, start_now: true });
              if (r && r.ok) {
                showToast("⚡ Đã ưu tiên lên đầu: " + a.name);
                await loadState();
              }
            };
          }
          card.querySelector(".timer-done-btn").onclick = async (ev) => {
            ev.stopPropagation();
            const payload = doneRound
              ? { uncompleted_account_ids: [a.id], run_rotation_now: true }
              : { completed_account_ids: [a.id], run_rotation_now: true };
            const r = await apiPost("/api/rotation/quick_update", payload);
            if (r && r.ok) {
              showToast(doneRound ? ("↩ Đã bỏ đánh dấu xong: " + a.name) : ("✅ Đã đánh dấu xong lượt: " + a.name));
              await loadState();
            }
          };
          card.querySelector(".timer-del-btn").onclick = (ev) => {
            ev.stopPropagation();
            handleDeleteAccountClick(a);
          };
          elTimerList.appendChild(card);
        }
      }

      function loginBadge(a) {
        if (a.login_status === "captcha") return `<span class="badge err">Cần CAPTCHA</span>`;
        if (a.login_status === "logging_in") return `<span class="badge warn">Đang ĐN...</span>`;
        if (a.login_status === "queued") return `<span class="badge info">⏳ Chờ ĐN</span>`;
        if (a.login_status === "error") return `<span class="badge err">Lỗi ĐN</span>`;
        if (a.sleeping) return `<span class="badge sleep">💤 Ngủ chạy ngầm</span>`;
        if (!a.initialized && a.rotation_state === "completed") return `<span class="badge ok">✅ Xong lượt • Ngủ sâu</span>`;
        if (!a.initialized && a.rotation_state === "queued") return `<span class="badge info">⏳ Chờ lượt #${a.queue_pos || 1}</span>`;
        if (a.login_status === "logged_in" && !a.initialized && a.has_saved_session) return `<span class="badge ok">✓ Đã ĐN • Ngủ sâu</span>`;
        if (a.login_status === "logged_in") return `<span class="badge ok">Đã ĐN</span>`;
        if (a.initialized) return `<span class="badge info">Đang mở</span>`;
        if (a.has_saved_session) return `<span class="badge">⏹ Ngủ sâu (đã lưu cookie)</span>`;
        return `<span class="badge">Chưa mở</span>`;
      }

      function syncEditDeleteButton() {
        const btn = document.getElementById("btnEditDeleteAcc");
        if (!btn) return;
        const editId = document.getElementById("editAccId").value;
        const isPending = !!editId && pendingDeleteId === editId;
        btn.textContent = isPending ? "⚠ Bấm lần nữa để xóa học viên" : "🗑 Xóa học viên";
        btn.style.background = isPending ? "#DC2626" : "#7F1D1D";
        btn.style.color = isPending ? "#FFFFFF" : "#FECACA";
        btn.style.fontWeight = isPending ? "700" : "";
      }

      function rerenderDeleteViews() {
        if (viewMode === "accounts") renderAccountsList();
        else if (viewMode === "progress") renderProgressView();
        else if (viewMode === "timer") renderTimerList();
        syncEditDeleteButton();
      }

      async function handleDeleteAccountClick(acc) {
        if (!acc || !acc.id) return;
        const accId = acc.id;
        const accName = acc.name || "học viên";
        if (pendingDeleteId !== accId) {
          pendingDeleteId = accId;
          if (pendingDeleteTimer) clearTimeout(pendingDeleteTimer);
          pendingDeleteTimer = setTimeout(() => {
            if (pendingDeleteId === accId) {
              pendingDeleteId = "";
              rerenderDeleteViews();
            }
          }, 3500);
          rerenderDeleteViews();
          showToast("Bấm lần nữa để xác nhận xóa " + accName);
          return;
        }
        pendingDeleteId = "";
        if (pendingDeleteTimer) {
          clearTimeout(pendingDeleteTimer);
          pendingDeleteTimer = null;
        }
        const res = await apiReq("DELETE", `/api/accounts/${encodeURIComponent(accId)}`);
        if (res && res.ok) {
          if (elEditModal.style.display === "flex" && document.getElementById("editAccId").value === accId) {
            elEditModal.style.display = "none";
          }
          showToast("🗑 Đã xóa học viên " + accName);
          await loadState();
        } else {
          rerenderDeleteViews();
          showToast("Không xóa được học viên " + accName);
        }
      }

      function renderAccountsList() {
        elAccountsList.innerHTML = "";
        const qNorm = String(accountSearchQuery || "").trim().toLowerCase();
        for (const a of state.accounts) {
          if (qNorm) {
            const hay = `${a.name || ""} ${a.cccd || ""} ${a.note || ""}`.toLowerCase();
            if (!hay.includes(qNorm)) continue;
          }
          const card = document.createElement("div");
          card.className = "acc-card" + (a.id === state.active_account_id ? " active" : "");
          const sub = a.cccd || a.note || "Chưa có CCCD/ghi chú";
          const isPendingDel = pendingDeleteId === a.id;
          const loginBtnHtml = a.login_status !== "logged_in"
            ? `<button data-act="login" type="button">🔑 Tự ĐN</button>`
            : "";
          const loginErrHtml = (a.login_status === "error" && a.login_error)
            ? `<div style="font-size:11.5px;color:#FCA5A5;margin-top:2px;">⚠ ${escapeHtml(a.login_error)}</div>`
            : "";
          const courseHtml = a.current_course_title
            ? `<div style="font-size:11.5px;color:#93C5FD;margin-top:2px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">📚 ${escapeHtml(a.current_course_title)}</div>`
            : "";
          card.innerHTML = `
            <div class="row" style="justify-content:space-between;">
              <div class="title-wrap">
                <span class="dot ${a.status || 'idle'}"></span>
                <span style="font-size:13.5px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;">#${a.index} ${escapeHtml(a.name)}</span>
              </div>
              ${loginBadge(a)}
            </div>
            <div style="font-size:12px;color:var(--muted);">CCCD / Ghi chú: <b style="color:#CBD5E1;">${escapeHtml(sub)}</b> ${a.has_lesson_timer ? " • ⏱ " + formatMmSs(a) : ""}</div>
            ${courseHtml}
            ${loginErrHtml}
            <div class="acc-actions">
              <button data-act="open" type="button" style="background:var(--primary);color:#fff;">▶ Xem</button>
              ${loginBtnHtml}
              <button data-act="edit" type="button">✏ Sửa</button>
              <button data-act="del" type="button" style="background:${isPendingDel ? '#DC2626' : '#3F1D24'};color:${isPendingDel ? '#FFFFFF' : '#FECACA'};${isPendingDel ? 'font-weight:700;' : ''}">
                ${isPendingDel ? '⚠ Xác nhận xóa?' : '🗑 Xóa'}
              </button>
            </div>
          `;
          card.querySelector('[data-act="open"]').onclick = async () => {
            await selectAccount(a.id, true);
            setViewMode("single");
          };
          const btnLogin = card.querySelector('[data-act="login"]');
          if (btnLogin) {
            btnLogin.onclick = async () => {
              if (!a.cccd) {
                openEditModal(a);
                showToast("Nhập đủ CCCD 12 số rồi bấm Lưu trước khi tự ĐN");
                return;
              }
              showToast("Đang tự đăng nhập " + a.name + "...");
              const res = await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/login`, { cccd: a.cccd });
              if (res) {
                if (res.login_status === "logged_in") {
                  showToast(res.deep_slept
                    ? ("✅ Đã ĐN " + a.name + " & ngủ sâu (nhường slot)")
                    : ("✅ Đã đăng nhập " + a.name));
                } else if (res.login_status === "captcha") {
                  showToast("🔒 Cần xác minh CAPTCHA cho " + a.name);
                } else if (res.login_status === "error") {
                  showToast("❌ " + (res.login_error || ("Lỗi ĐN " + a.name)));
                }
              }
              await loadState();
            };
          }
          card.querySelector('[data-act="edit"]').onclick = () => openEditModal(a);
          card.querySelector('[data-act="del"]').onclick = () => handleDeleteAccountClick(a);
          elAccountsList.appendChild(card);
        }
      }

      function openEditModal(a) {
        document.getElementById("editAccId").value = a.id;
        document.getElementById("editAccName").value = a.name || "";
        document.getElementById("editAccNote").value = a.note || a.cccd || "";
        syncEditDeleteButton();
        elEditModal.style.display = "flex";
      }

      async function selectAccount(accId, wake = null) {
        const target = accountById(accId);
        const shouldWake = wake === null ? !(target && target.sleeping) : !!wake;
        state.active_account_id = accId;
        renderUI();
        await apiPost("/api/activate", { account_id: accId, wake: shouldWake });
        await loadState();
        const latest = accountById(accId);
        if (viewMode === "single" && (!latest || !latest.sleeping)) refreshSingleNow();
      }

      function syncBatchBarVisibility() {
        if (!elBatchActionBar) return;
        elBatchActionBar.style.display = (kbdOpen || viewMode === "accounts") ? "none" : "flex";
      }

      function setViewMode(mode) {
        viewMode = mode;
        document.getElementById("modeSingle").classList.toggle("active", mode === "single");
        document.getElementById("modeGrid").classList.toggle("active", mode === "grid");
        document.getElementById("modeTimer").classList.toggle("active", mode === "timer");
        document.getElementById("modeProgress").classList.toggle("active", mode === "progress");
        document.getElementById("modeAccounts").classList.toggle("active", mode === "accounts");
        elSingle.style.display = mode === "single" ? "flex" : "none";
        elGrid.style.display = mode === "grid" ? "grid" : "none";
        elTimerView.style.display = mode === "timer" ? "flex" : "none";
        if (elProgressView) elProgressView.style.display = mode === "progress" ? "flex" : "none";
        elAccountsView.style.display = mode === "accounts" ? "flex" : "none";
        if (elSingleNavBar) elSingleNavBar.style.display = mode === "single" ? "flex" : "none";
        syncBatchBarVisibility();
        if (mode === "grid") renderGridShell();
        if (mode === "timer") renderTimerList();
        if (mode === "progress") renderProgressView();
        if (mode === "accounts") renderAccountsList();
        scheduleNextFrame(10);
      }

      async function fetchFrame(accId, w, q, timeoutMs = 7000) {
        const ctrl = new AbortController();
        const tid = setTimeout(() => ctrl.abort(), timeoutMs);
        const key = `${accId}:${w}:${q}`;
        try {
          const hdrs = authHeaders();
          if (frameEtags[key]) hdrs["If-None-Match"] = frameEtags[key];
          const res = await fetch(`/api/frame/${encodeURIComponent(accId)}?w=${w}&q=${q}&t=${Date.now()}`, {
            signal: ctrl.signal,
            credentials: "same-origin",
            headers: hdrs,
            cache: "no-store"
          });
          if (res.status === 304) return null;
          if (!res.ok) return null;
          const etag = res.headers.get("ETag");
          if (etag) frameEtags[key] = etag;
          return await res.blob();
        } finally {
          clearTimeout(tid);
        }
      }

      async function refreshSingleNow() {
        if (document.hidden || viewMode !== "single") return;
        if (fetchingFrame) {
          refreshPending = true;
          return;
        }
        const acc = activeAccount();
        if (!acc || !acc.initialized || acc.sleeping) return;
        const fetchedId = acc.id;
        fetchingFrame = true;
        refreshPending = false;
        try {
          const isBurst = Date.now() < activeUntil;
          let targetW = 0;
          let q = isBurst ? 48 : 65;
          if (frameQualityMode === "saver") {
            targetW = 540;
            q = isBurst ? 36 : 45;
          } else if (frameQualityMode === "hd") {
            targetW = 0;
            q = isBurst ? 65 : 85;
          }
          const blob = await fetchFrame(fetchedId, targetW, q, 7000);
          if (blob && blob.size > 0) {
            const url = URL.createObjectURL(blob);
            elImg.onload = () => {
              if (lastBlobUrl && lastBlobUrl !== url) URL.revokeObjectURL(lastBlobUrl);
              lastBlobUrl = url;
              const cur = activeAccount();
              if (cur && cur.id === fetchedId && !cur.sleeping) {
                loadedFrameAccId = fetchedId;
                elPh.style.display = "none";
              }
            };
            elImg.src = url;
          }
        } catch (e) {
        } finally {
          fetchingFrame = false;
          if (refreshPending && !document.hidden && viewMode === "single") {
            refreshPending = false;
            setTimeout(refreshSingleNow, 20);
          }
        }
      }

      async function refreshGridNow() {
        if (document.hidden || fetchingFrame || viewMode !== "grid") return;
        fetchingFrame = true;
        try {
          for (const a of state.accounts) {
            if (viewMode !== "grid" || document.hidden) break;
            if (!a.initialized || a.sleeping) continue;
            try {
              const blob = await fetchFrame(a.id, 380, 52);
              if (blob && blob.size > 0) {
                const card = elGrid.querySelector(`[data-id="${a.id}"]`);
                if (card) {
                  const img = card.querySelector("img");
                  const url = URL.createObjectURL(blob);
                  const old = gridBlobUrls[a.id];
                  img.onload = () => { if (old && old !== url) URL.revokeObjectURL(old); };
                  gridBlobUrls[a.id] = url;
                  img.src = url;
                  card.querySelector(".grid-idle-badge").style.display = "none";
                }
              }
            } catch (e) {}
          }
        } finally {
          fetchingFrame = false;
        }
      }

      function scheduleNextFrame(delayMs) {
        clearTimeout(loopTimer);
        if (document.hidden || viewMode === "timer" || viewMode === "accounts") return;
        loopTimer = setTimeout(async () => {
          if (viewMode === "single") {
            await refreshSingleNow();
            const gap = Date.now() < activeUntil ? 110 : 520;
            scheduleNextFrame(gap);
          } else if (viewMode === "grid") {
            await refreshGridNow();
            scheduleNextFrame(700);
          }
        }, delayMs);
      }

      function getImageNormCoords(clientX, clientY) {
        const rect = elImg.getBoundingClientRect();
        const nw = elImg.naturalWidth;
        const nh = elImg.naturalHeight;
        if (!nw || !nh || !rect.width || !rect.height) return null;
        const imgAspect = nw / nh;
        const boxAspect = rect.width / rect.height;
        let renderW = rect.width, renderH = rect.height, offsetX = 0, offsetY = 0;
        if (fitMode === "contain") {
          if (imgAspect > boxAspect) {
            renderH = rect.width / imgAspect;
            offsetY = (rect.height - renderH) / 2;
          } else {
            renderW = rect.height * imgAspect;
            offsetX = (rect.width - renderW) / 2;
          }
        }
        const rx = clientX - rect.left - offsetX;
        const ry = clientY - rect.top - offsetY;
        if (rx < 0 || ry < 0 || rx > renderW || ry > renderH) return null;
        const svRect = elSingle.getBoundingClientRect();
        return {
          nx: rx / renderW,
          ny: ry / renderH,
          localX: clientX - svRect.left,
          localY: clientY - svRect.top + elSingle.scrollTop
        };
      }

      function spawnRipple(x, y) {
        const r = document.createElement("div");
        r.className = "ripple";
        r.style.left = x + "px";
        r.style.top = y + "px";
        elSingle.appendChild(r);
        setTimeout(() => r.remove(), 460);
      }

      async function flushRemoteScroll() {
        clearTimeout(scrollFlushTimer);
        scrollFlushTimer = null;
        if (scrollInFlight || Math.abs(pendingScrollDy) < 1) return;
        const acc = activeAccount();
        if (!acc) {
          pendingScrollDy = 0;
          return;
        }
        const dy = Math.max(-1400, Math.min(1400, Math.round(pendingScrollDy)));
        pendingScrollDy = 0;
        const coord = pendingScrollCoord;
        scrollInFlight = true;
        lastScrollSentAt = Date.now();
        markActive(1500);
        try {
          await apiPost("/api/scroll", { account_id: acc.id, nx: coord.nx, ny: coord.ny, delta_y: dy });
          requestImmediateRefresh();
        } finally {
          scrollInFlight = false;
          if (Math.abs(pendingScrollDy) >= 1) {
            scrollFlushTimer = setTimeout(flushRemoteScroll, 15);
          }
        }
      }

      function queueRemoteScroll(nx, ny, dy) {
        pendingScrollDy += dy;
        pendingScrollCoord = { nx, ny };
        markActive(1500);
        if (scrollInFlight || scrollFlushTimer) return;
        const wait = Math.max(0, 95 - (Date.now() - lastScrollSentAt));
        scrollFlushTimer = setTimeout(flushRemoteScroll, wait);
      }

      elImg.addEventListener("pointerdown", e => {
        if (e.button !== undefined && e.button !== 0) return;
        touchInfo = {
          x: e.clientX,
          y: e.clientY,
          lastY: e.clientY,
          moved: false
        };
      });
      elImg.addEventListener("pointermove", e => {
        if (!touchInfo) return;
        if (Math.hypot(e.clientX - touchInfo.x, e.clientY - touchInfo.y) > 10) touchInfo.moved = true;
        const stepY = e.clientY - touchInfo.lastY;
        touchInfo.lastY = e.clientY;
        if (!touchInfo.moved || Math.abs(stepY) < 2) return;
        if (fitMode === "contain") {
          const c = getImageNormCoords(e.clientX, e.clientY) || { nx: 0.5, ny: 0.5 };
          queueRemoteScroll(c.nx, c.ny, -stepY * 2.4);
        } else {
          const canPan = (stepY > 0 && elSingle.scrollTop > 1)
            || (stepY < 0 && elSingle.scrollTop + elSingle.clientHeight < elSingle.scrollHeight - 1);
          if (!canPan) {
            const c = getImageNormCoords(e.clientX, e.clientY) || { nx: 0.5, ny: 0.5 };
            queueRemoteScroll(c.nx, c.ny, -stepY * 2.4);
          }
        }
      });
      elImg.addEventListener("pointerup", e => {
        if (!touchInfo) return;
        const acc = activeAccount();
        const wasMoved = touchInfo.moved;
        touchInfo = null;
        if (!acc) return;
        if (!wasMoved) {
          const c = getImageNormCoords(e.clientX, e.clientY);
          if (!c) return;
          spawnRipple(c.localX, c.localY);
          markActive(1500);
          apiPost("/api/tap", { account_id: acc.id, nx: c.nx, ny: c.ny }).then(() => requestImmediateRefresh());
        } else if (Math.abs(pendingScrollDy) >= 1) {
          flushRemoteScroll();
        }
      });
      elImg.addEventListener("pointercancel", () => { touchInfo = null; });

      // CCCD photo upload & downscale helper
      function readAndResizeImageB64(file, maxWidth = 1600, maxHeight = 2800, quality = 0.88) {
        return new Promise((resolve, reject) => {
          const reader = new FileReader();
          reader.onerror = () => reject(new Error("read_failed"));
          reader.onload = () => {
            const img = new Image();
            img.onerror = () => reject(new Error("img_decode_failed"));
            img.onload = () => {
              let w = img.naturalWidth || img.width;
              let h = img.naturalHeight || img.height;
              if (w > 0 && h > 0) {
                const scale = Math.min(1, maxWidth / w, maxHeight / h);
                if (scale < 1) {
                  w = Math.max(1, Math.round(w * scale));
                  h = Math.max(1, Math.round(h * scale));
                }
              }
              const canvas = document.createElement("canvas");
              canvas.width = w;
              canvas.height = h;
              const ctx = canvas.getContext("2d");
              ctx.drawImage(img, 0, 0, w, h);
              const dataUrl = canvas.toDataURL("image/jpeg", quality);
              const b64 = dataUrl.split(",", 2)[1] || "";
              resolve({ name: file.name || "cccd.jpg", data_b64: b64 });
            };
            img.src = reader.result;
          };
          reader.readAsDataURL(file);
        });
      }

      function renderCccdPreview() {
        const box = document.getElementById("cccdPreviewBox");
        const list = document.getElementById("cccdPreviewList");
        const badge = document.getElementById("cccdCountBadge");
        badge.textContent = `${scannedCccdRows.length} CCCD`;
        if (!scannedCccdRows.length) {
          box.style.display = "none";
          list.innerHTML = "";
          return;
        }
        box.style.display = "flex";
        list.innerHTML = "";
        scannedCccdRows.forEach((row, idx) => {
          const div = document.createElement("div");
          div.className = "cccd-row";
          const stClass = row.status === "verified" ? "ok" : (row.status === "high" ? "info" : "warn");
          const stLabel = row.status === "verified" ? "✓ Khớp chuẩn" : (row.status === "high" ? "✓ Tin cậy" : "⚠ Kiểm tra");
          const cropHtml = row.crop_b64
            ? `<img class="cccd-crop" src="data:image/png;base64,${row.crop_b64}" alt="CCCD" />`
            : "";
          div.innerHTML = `
            <div class="row" style="justify-content:space-between;">
              <label class="row" style="font-size:12.5px;font-weight:700;cursor:pointer;">
                <input type="checkbox" data-cidx="${idx}" ${row.selected !== false ? "checked" : ""} style="width:16px;height:16px;padding:0;" />
                #${idx + 1}
              </label>
              <span class="badge ${stClass}">${stLabel}</span>
            </div>
            ${cropHtml}
            <div class="row">
              <input type="text" data-nidx="${idx}" value="${escapeHtml(row.name || "")}" placeholder="Tên học viên..." style="flex:1;min-width:0;" />
              <input type="text" data-didx="${idx}" value="${escapeHtml(row.cccd || "")}" placeholder="12 số CCCD" style="flex:1;min-width:0;font-family:ui-monospace,monospace;" />
            </div>
          `;
          div.querySelector(`[data-cidx="${idx}"]`).onchange = e => { scannedCccdRows[idx].selected = e.target.checked; };
          div.querySelector(`[data-nidx="${idx}"]`).oninput = e => { scannedCccdRows[idx].name = e.target.value; };
          div.querySelector(`[data-didx="${idx}"]`).oninput = e => { scannedCccdRows[idx].cccd = e.target.value; };
          list.appendChild(div);
        });
      }

      document.getElementById("cccdFileInput").addEventListener("change", async (e) => {
        const inputEl = e.target;
        const files = Array.from(inputEl.files || []);
        if (!files.length || cccdScanBusy) return;
        cccdScanBusy = true;
        inputEl.disabled = true;
        const stEl = document.getElementById("cccdScanStatus");
        stEl.style.display = "block";
        stEl.textContent = `⏳ Đang xử lý & quét OCR ${files.length} ảnh...`;
        try {
          const isLowMem = Boolean(state.server_info && state.server_info.low_mem);
          const maxW = isLowMem ? 1280 : 1800;
          const maxH = isLowMem ? 2400 : 3000;
          const q = isLowMem ? 0.84 : 0.90;
          const images = [];
          for (const f of files.slice(0, 8)) {
            images.push(await readAndResizeImageB64(f, maxW, maxH, q));
          }
          const res = await fetch("/api/cccd/scan", {
            method: "POST",
            credentials: "same-origin",
            headers: authHeaders({ "Content-Type": "application/json" }),
            body: JSON.stringify({ images })
          });
          if (res.status === 401) {
            window.location.href = "/";
            return;
          }
          const data = await res.json().catch(() => ({}));
          if (res.ok && data && data.ok) {
            elReconnect.style.display = "none";
            scannedCccdRows = (data.entries || []).map(it => Object.assign({ selected: true }, it));
            renderCccdPreview();
            const sleptCount = Number(data.slept_tabs_for_ram || 0);
            const sleptNote = sleptCount > 0
              ? ` (đã tạm ngủ ${sleptCount} tab rảnh để tiết kiệm RAM)`
              : "";
            stEl.textContent = scannedCccdRows.length
              ? `✅ Tìm thấy ${scannedCccdRows.length} số CCCD (đã lọc trùng ${data.duplicates_removed || 0})${sleptNote}.`
              : `⚠ Không tìm thấy số CCCD 12 chữ số trong ảnh${sleptNote}.`;
            if (sleptCount > 0) await loadState();
          } else {
            const errCode = (data && data.error) ? String(data.error) : "";
            if ((res.status === 502 || res.status === 503 || res.status === 504) && errCode !== "low_ram_for_ocr") {
              elReconnect.style.display = "flex";
            }
            const reason = (data && (data.message || data.error)) || ("HTTP " + res.status);
            stEl.textContent = "❌ " + reason;
            showToast(reason);
            if (data && Number(data.slept_tabs_for_ram || 0) > 0) {
              await loadState();
            }
          }
        } catch (err) {
          const msg = String((err && err.message) || "");
          if (msg === "read_failed" || msg === "img_decode_failed") {
            stEl.textContent = "❌ Không đọc được file ảnh vừa chọn.";
          } else {
            elReconnect.style.display = "flex";
            const netMsg = "Mất kết nối tới Cloud khi đang quét ảnh (máy chủ đang khởi động lại hoặc quá tải). Chờ vài giây rồi thử lại với 1 ảnh rõ nét.";
            stEl.textContent = "❌ " + netMsg;
            showToast("Mất kết nối tới Cloud khi đang quét ảnh");
          }
        } finally {
          cccdScanBusy = false;
          inputEl.disabled = false;
          inputEl.value = "";
        }
      });

      document.getElementById("btnClearCccdScan").onclick = () => {
        scannedCccdRows = [];
        document.getElementById("cccdScanStatus").style.display = "none";
        renderCccdPreview();
      };

      document.getElementById("btnApplyCccdLogin").onclick = async () => {
        const chosen = scannedCccdRows
          .filter(r => r.selected !== false)
          .map(r => ({ name: (r.name || "").trim(), cccd: (r.cccd || "").replace(/\\D+/g, "") }))
          .filter(r => r.cccd.length === 12);
        if (!chosen.length) {
          showToast("Chưa có số CCCD 12 chữ số hợp lệ nào được chọn");
          return;
        }
        const removeEmpty = document.getElementById("chkRemovePlaceholders").checked;
        const resp = await apiPost("/api/cccd/apply_login", {
          entries: chosen,
          remove_empty_placeholders: removeEmpty,
          move_to_front: true,
          auto_login: true,
          auto_start_learning: true
        });
        if (resp && resp.ok) {
          showToast(`🚀 Đã tạo/cập nhật ${resp.applied_count} tab & đang tự đăng nhập`);
          scannedCccdRows = [];
          document.getElementById("cccdScanStatus").style.display = "none";
          renderCccdPreview();
          await loadState();
        }
      };

      // Account CRUD buttons
      document.getElementById("btnToggleBatch").onclick = () => {
        const sForm = document.getElementById("singleAddForm");
        const bForm = document.getElementById("batchAddForm");
        const showBatch = bForm.style.display === "none";
        bForm.style.display = showBatch ? "flex" : "none";
        sForm.style.display = showBatch ? "none" : "flex";
        document.getElementById("btnToggleBatch").textContent = showBatch ? "Thêm 1 dòng" : "Dán nhiều dòng";
      };

      document.getElementById("btnAddAcc").onclick = async () => {
        const nameEl = document.getElementById("newAccName");
        const noteEl = document.getElementById("newAccNote");
        const name = nameEl.value.trim();
        const note = noteEl.value.trim();
        if (!name && !note) {
          showToast("Nhập tên học viên hoặc CCCD");
          return;
        }
        const res = await apiPost("/api/accounts", { name: name || "Học viên mới", note, auto_login: true });
        if (res && res.ok) {
          nameEl.value = "";
          noteEl.value = "";
          const hasAuto = Array.isArray(res.queued_login_ids) && res.queued_login_ids.length > 0;
          showToast(hasAuto ? "🚀 Đã thêm & đang tự đăng nhập + đưa vào hàng đợi học" : "Đã thêm tài khoản");
          await loadState();
        }
      };

      document.getElementById("btnAddAccBatch").onclick = async () => {
        const ta = document.getElementById("batchAccLines");
        const lines = ta.value.split(/\\r?\\n/).map(s => s.trim()).filter(Boolean);
        if (!lines.length) {
          showToast("Chưa nhập dòng nào");
          return;
        }
        const res = await apiPost("/api/accounts/batch", { lines, auto_login: true });
        if (res && res.ok) {
          ta.value = "";
          const qCnt = Array.isArray(res.queued_login_ids) ? res.queued_login_ids.length : 0;
          showToast(qCnt > 0 ? `🚀 Đã thêm ${res.added_count} TK & đang tự đăng nhập ${qCnt} CCCD` : `Đã thêm ${res.added_count} tài khoản`);
          await loadState();
        }
      };

      // Edit Modal
      function closeEditModal() {
        elEditModal.style.display = "none";
        const editId = document.getElementById("editAccId").value;
        if (editId && pendingDeleteId === editId) {
          pendingDeleteId = "";
          if (pendingDeleteTimer) {
            clearTimeout(pendingDeleteTimer);
            pendingDeleteTimer = null;
          }
          rerenderDeleteViews();
        }
      }
      document.getElementById("btnCloseEdit").onclick = closeEditModal;
      elEditModal.addEventListener("click", e => { if (e.target === elEditModal) closeEditModal(); });
      document.getElementById("btnSaveEdit").onclick = async () => {
        const id = document.getElementById("editAccId").value;
        const name = document.getElementById("editAccName").value.trim();
        const note = document.getElementById("editAccNote").value.trim();
        const res = await apiReq("PUT", `/api/accounts/${encodeURIComponent(id)}`, { name, note });
        if (res && res.ok) {
          elEditModal.style.display = "none";
          showToast("Đã lưu thông tin");
          await loadState();
        }
      };
      const elBtnEditLogoutSession = document.getElementById("btnEditLogoutSession");
      if (elBtnEditLogoutSession) {
        elBtnEditLogoutSession.onclick = async () => {
          const id = document.getElementById("editAccId").value;
          if (!id) return;
          await apiPost(`/api/accounts/${encodeURIComponent(id)}/logout`, {});
          elEditModal.style.display = "none";
          showToast("Đã xóa phiên đăng nhập EcoTek");
          await loadState();
        };
      }
      const elBtnEditDeleteAcc = document.getElementById("btnEditDeleteAcc");
      if (elBtnEditDeleteAcc) {
        elBtnEditDeleteAcc.onclick = () => {
          const id = document.getElementById("editAccId").value;
          if (!id) return;
          const acc = accountById(id) || {
            id,
            name: document.getElementById("editAccName").value.trim() || "học viên",
          };
          handleDeleteAccountClick(acc);
        };
      }

      // Main Buttons
      document.getElementById("modeSingle").onclick = () => setViewMode("single");
      document.getElementById("modeGrid").onclick = () => setViewMode("grid");
      document.getElementById("modeTimer").onclick = () => setViewMode("timer");
      document.getElementById("modeProgress").onclick = () => setViewMode("progress");
      document.getElementById("modeAccounts").onclick = () => setViewMode("accounts");
      if (elBtnSyncAllProgress) {
        elBtnSyncAllProgress.onclick = async () => {
          const r = await apiPost("/api/courses/sync_progress", { account_id: "all" });
          if (r && r.ok) {
            showToast(r.already_running ? "Đang đồng bộ rồi — chờ vài giây..." : "🔄 Đang đồng bộ % tất cả học viên...");
            await loadState();
          }
        };
      }
      if (elBtnProgFilterStudied) {
        elBtnProgFilterStudied.onclick = () => {
          progressOnlyStudied = true;
          renderProgressView();
        };
      }
      if (elBtnProgFilterAll) {
        elBtnProgFilterAll.onclick = () => {
          progressOnlyStudied = false;
          renderProgressView();
        };
      }
      elWakeActive.onclick = async () => {
        const a = activeAccount();
        if (!a) return;
        showToast(a.sleeping ? "Đang đánh thức màn hình..." : "Đang mở phiên học...");
        const res = await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/wake`, {});
        if (res && res.ok) {
          await loadState();
          refreshSingleNow();
        }
      };
      document.getElementById("btnBack").onclick = () => { const a = activeAccount(); if (a) apiPost("/api/navigate", { account_id: a.id, action: "back" }); };
      document.getElementById("btnReload").onclick = () => { const a = activeAccount(); if (a) apiPost("/api/navigate", { account_id: a.id, action: "reload" }); };
      if (elBtnCoursesAll) elBtnCoursesAll.onclick = () => openCoursesModal("", true);
      if (elBtnCourseScopeAll) elBtnCourseScopeAll.onclick = () => setCoursesScope(true);
      if (elBtnCourseScopeSingle) elBtnCourseScopeSingle.onclick = () => setCoursesScope(false);
      document.getElementById("btnCloseCourses").onclick = () => { elCoursesModal.style.display = "none"; };
      elCoursesModal.addEventListener("click", e => { if (e.target === elCoursesModal) elCoursesModal.style.display = "none"; });
      document.getElementById("btnCoursesOpenPage").onclick = async () => {
        const acc = accountById(courseTargetAccId) || activeAccount();
        if (coursesApplyAll) {
          await selectCourse("all", COURSES_URL, "Danh sách môn học", true);
        } else if (acc) {
          await selectCourse(acc.id, COURSES_URL, "Danh sách môn học", false);
        }
      };
      document.getElementById("btnCoursesRefresh").onclick = async () => {
        const acc = accountById(courseTargetAccId) || activeAccount();
        await apiPost("/api/courses/refresh", { account_id: (coursesApplyAll || !acc) ? "all" : acc.id });
        showToast("Đang tải lại danh sách môn học...");
        await loadState();
      };
      elFit.onclick = () => {
        fitMode = fitMode === "contain" ? "width" : "contain";
        elSingle.classList.toggle("fit-width", fitMode === "width");
        elFit.classList.toggle("active", fitMode === "width");
        showToast(fitMode === "width" ? "Phóng ngang: cuộn xem rõ, dùng ▲/▼ cuộn trang" : "Vừa khung màn hình");
      };
      elBtnLessonNext.onclick = () => {
        triggerLessonSwitch("all", "next", true);
      };
      document.getElementById("btnScrollUp").onclick = () => {
        const a = activeAccount();
        if (a) {
          markActive(1400);
          apiPost("/api/scroll", { account_id: a.id, nx: 0.5, ny: 0.5, delta_y: -460 }).then(() => requestImmediateRefresh());
        }
      };
      document.getElementById("btnScrollDown").onclick = () => {
        const a = activeAccount();
        if (a) {
          markActive(1400);
          apiPost("/api/scroll", { account_id: a.id, nx: 0.5, ny: 0.5, delta_y: 460 }).then(() => requestImmediateRefresh());
        }
      };

      // Timer controls
      const elBtnStartRotateNow = document.getElementById("btnStartRotateNow");
      if (elBtnStartRotateNow) {
        elBtnStartRotateNow.onclick = async () => {
          const isAct = !!(state.auto_rotate && state.auto_rotate.active);
          const res = await apiPost("/api/auto_rotate", { action: isAct ? "stop" : "start" });
          await loadState();
          if (res && res.auto_rotate) {
            if (isAct) {
              showToast("⏹ Đã tạm dừng tự học");
            } else if (res.auto_rotate.active) {
              showToast(`🤖 Bắt đầu tự học: chạy ${res.auto_rotate.running_count} • chờ ${res.auto_rotate.queued_count}`);
            } else {
              showToast("Chưa có tài khoản đã đăng nhập để tự học");
            }
          }
        };
      }
      async function setStrategy(strat) {
        const r = await apiPost("/api/auto_rotate", { strategy: strat });
        if (r && r.ok) {
          const names = { order: "Theo thứ tự", smart: "🧠 Thông minh", finish_first: "🏁 Về đích trước" };
          showToast("Chiến lược xoay vòng: " + (names[strat] || strat));
          await loadState();
        }
      }
      if (elBtnStratOrder) elBtnStratOrder.onclick = () => setStrategy("order");
      if (elBtnStratSmart) elBtnStratSmart.onclick = () => setStrategy("smart");
      if (elBtnStratFinish) elBtnStratFinish.onclick = () => setStrategy("finish_first");
      if (elBtnToggleActivity) {
        elBtnToggleActivity.onclick = () => {
          activityExpanded = !activityExpanded;
          renderActivityFeed();
        };
      }
      if (elBtnRefreshActivity) {
        elBtnRefreshActivity.onclick = async () => {
          const res = await fetch("/api/activity?limit=30", { credentials: "same-origin", headers: authHeaders() });
          if (res.ok) {
            const data = await res.json();
            if (data && data.events) {
              state.recent_activity = data.events;
              if (data.analytics) state.analytics = data.analytics;
              renderActivityFeed(data.events);
              showToast("Đã làm mới nhật ký 24/7");
            }
          }
        };
      }
      if (elProgSearchInput) {
        elProgSearchInput.oninput = () => {
          progressSearchQuery = elProgSearchInput.value || "";
          renderProgressView();
        };
      }
      for (const [k, bid] of [["all", "btnProgStAll"], ["active", "btnProgStActive"], ["incomplete", "btnProgStIncomplete"], ["done", "btnProgStDone"]]) {
        const elB = document.getElementById(bid);
        if (elB) elB.onclick = () => { progressStatusFilter = k; renderProgressView(); };
      }
      if (elBtnExportCsv) {
        elBtnExportCsv.onclick = async () => {
          try {
            const res = await fetch("/api/reports/progress.csv", { credentials: "same-origin", headers: authHeaders() });
            if (!res.ok) { showToast("Không xuất được CSV"); return; }
            const blob = await res.blob();
            const a = document.createElement("a");
            a.href = URL.createObjectURL(blob);
            a.download = "ecotek_progress.csv";
            document.body.appendChild(a);
            a.click();
            setTimeout(() => { URL.revokeObjectURL(a.href); a.remove(); }, 800);
            showToast("📥 Đã tải báo cáo Excel (CSV)");
          } catch (_e) {
            showToast("Lỗi tải báo cáo CSV");
          }
        };
      }
      if (elBtnCopyReport) {
        elBtnCopyReport.onclick = async () => {
          const an = state.analytics || {};
          const totalDailySec = (an.daily_study_total_sec !== undefined && an.daily_study_total_sec !== null)
            ? Number(an.daily_study_total_sec || 0)
            : (state.accounts || []).reduce((sum, x) => sum + Number(x.daily_study_sec || 0), 0);
          const lines = [
            `📊 BÁO CÁO TIẾN ĐỘ ECOTEK (${new Date().toLocaleString("vi-VN")})`,
            `• Trung bình lớp: ${Number(an.overall_avg_pct || 0)}% | Xong 100%: ${Number(an.students_all_done || 0)}/${Number(an.total_students || (state.accounts || []).length)} HV`,
            `• Tốc độ: ${Number(an.lessons_per_hour || 0)} bài/giờ | Học hôm nay: ${formatDailyStudyVi(totalDailySec)}`
          ];
          for (const a of (state.accounts || [])) {
            const cs = Array.isArray(a.courses) ? a.courses : [];
            const dCnt = cs.filter(c => c.completed || Number(c.progress_pct) >= 100).length;
            const avg = cs.length ? Math.round(cs.reduce((s, c) => s + (c.completed ? 100 : Number(c.progress_pct || 0)), 0) / cs.length) : 0;
            lines.push(`- #${a.index} ${a.name}: ${cs.length ? `${avg}% (${dCnt}/${cs.length} môn)` : "Chưa sync"} | Hôm nay: ${formatDailyStudyVi(a.daily_study_sec)}`);
          }
          const txt = lines.join("\\n");
          try {
            await navigator.clipboard.writeText(txt);
            showToast("📋 Đã copy báo cáo Zalo/Messenger!");
          } catch (_e) {
            showToast("Không copy tự động được — hãy thử Xuất CSV");
          }
        };
      }
      if (elAccSearchInput) {
        elAccSearchInput.oninput = () => {
          accountSearchQuery = elAccSearchInput.value || "";
          renderAccountsList();
        };
      }
      if (elBtnQualSaver) elBtnQualSaver.onclick = () => setFrameQuality("saver");
      if (elBtnQualBalanced) elBtnQualBalanced.onclick = () => setFrameQuality("balanced");
      if (elBtnQualHd) elBtnQualHd.onclick = () => setFrameQuality("hd");
      if (elBtnDrainRam) {
        elBtnDrainRam.onclick = async () => {
          const r = await apiPost("/api/maintenance/drain_ram", {});
          if (r && r.ok) {
            showToast(r.message || "🧹 Đã kích hoạt xả RAM an toàn");
            await loadState();
          }
        };
      }
      if (elBtnPushSyncNow) {
        elBtnPushSyncNow.onclick = async () => {
          elBtnPushSyncNow.disabled = true;
          try {
            const r = await apiPost("/api/sync/push", {});
            showToast(r && r.ok ? "☁ Đã đồng bộ lên Cloud!" : "Đồng bộ chưa thực hiện được");
            await loadState();
          } finally {
            elBtnPushSyncNow.disabled = false;
          }
        };
      }
      if (elBtnTestAlert) {
        elBtnTestAlert.onclick = async () => {
          elBtnTestAlert.disabled = true;
          try {
            const r = await apiPost("/api/alerts/test", {});
            showToast(r && r.ok ? "🔔 Đã gửi cảnh báo thử nghiệm!" : ("Lỗi: " + ((r && r.error) || "chưa cấu hình")));
          } finally {
            elBtnTestAlert.disabled = false;
          }
        };
      }

      // Keyboard bar
      document.getElementById("btnKbd").onclick = () => {
        kbdOpen = !kbdOpen;
        elKbdBar.style.display = kbdOpen ? "flex" : "none";
        syncBatchBarVisibility();
        if (kbdOpen) elKbdInput.focus();
      };
      document.getElementById("kbdSend").onclick = () => {
        const a = activeAccount();
        const text = elKbdInput.value;
        if (!a || !text) return;
        apiPost("/api/text", { account_id: a.id, text });
        elKbdInput.value = "";
      };
      elKbdInput.addEventListener("keydown", e => {
        if (e.key === "Enter") {
          e.preventDefault();
          const a = activeAccount();
          if (!a) return;
          if (elKbdInput.value) {
            apiPost("/api/text", { account_id: a.id, text: elKbdInput.value }).then(() => {
              apiPost("/api/key", { account_id: a.id, key: "Enter" });
            });
            elKbdInput.value = "";
          } else {
            apiPost("/api/key", { account_id: a.id, key: "Enter" });
          }
        }
      });
      document.getElementById("kbdEnter").onclick = () => {
        const a = activeAccount();
        if (a) apiPost("/api/key", { account_id: a.id, key: "Enter" });
      };
      document.getElementById("kbdBksp").onclick = () => {
        const a = activeAccount();
        if (a) apiPost("/api/key", { account_id: a.id, key: "Backspace" });
      };

      function syncUpdateNotice(serverVer) {
        const srv = String(serverVer || "").trim();
        const hasNew = !!(srv && CLIENT_VERSION && srv !== CLIENT_VERSION);
        if (elBtnMenu) elBtnMenu.style.borderColor = hasNew ? "#10B981" : "";
        if (hasNew) {
          elAppVersionMeta.innerHTML = `Hiện tại: <code>${escapeHtml(CLIENT_VERSION)}</code> → Mới: <code>${escapeHtml(srv)}</code>`;
          try {
            if (!updatingApp && !autoUpdateScheduled && sessionStorage.getItem("ecotek_auto_upd_ver") !== srv) {
              autoUpdateScheduled = true;
              sessionStorage.setItem("ecotek_auto_upd_ver", srv);
              showToast(`✨ Đang tự cập nhật lên bản mới (${srv})...`);
              setTimeout(() => applyAppUpdate(), 1200);
            }
          } catch (_e) {}
        } else {
          elAppVersionMeta.innerHTML = `Phiên bản Cloud PWA: <code>${escapeHtml(CLIENT_VERSION)}</code> (mới nhất)`;
        }
      }

      async function applyAppUpdate(opts = {}) {
        const manual = !!(opts && opts.manual);
        if (updatingApp) return;
        updatingApp = true;
        if (elBtnUpdateApp) {
          elBtnUpdateApp.disabled = true;
          elBtnUpdateApp.textContent = "⏳ Đang kiểm tra & cập nhật...";
        }
        try {
          const data = await apiPost("/api/update_app", { pull: manual });
          const targetVer = String((data && data.ui_version) || state.ui_version || CLIENT_VERSION);
          try {
            if (window.caches && caches.keys) {
              const keys = await caches.keys();
              await Promise.all(keys.map(k => caches.delete(k)));
            }
          } catch (_e) {}
          if (data && data.restarting) {
            showToast("🔄 Máy chủ đang nạp bản mới (~8 giây)...");
            await new Promise(r => setTimeout(r, 2500));
            for (let i = 0; i < 25; i++) {
              try {
                const hr = await fetch("/healthz?_t=" + Date.now(), { cache: "no-store" });
                if (hr.ok) {
                  const hz = await hr.json();
                  if (hz && Number(hz.uptime_sec || 999) < 90) break;
                }
              } catch (_e) {}
              await new Promise(r => setTimeout(r, 1500));
            }
          }
          try {
            sessionStorage.setItem("ecotek_just_updated", "1");
            sessionStorage.setItem("ecotek_saved_view", viewMode);
          } catch (_e) {}
          window.location.replace(
            "/?token=" + encodeURIComponent(TOKEN)
            + "&v=" + encodeURIComponent(targetVer)
            + "&_t=" + Date.now()
          );
        } catch (e) {
          updatingApp = false;
          if (elBtnUpdateApp) {
            elBtnUpdateApp.disabled = false;
            elBtnUpdateApp.textContent = "🔄 Cập nhật bản mới nhất";
          }
          showToast("Không thể kiểm tra cập nhật — đang tải lại trang...");
          setTimeout(() => {
            window.location.replace(
              "/?token=" + encodeURIComponent(TOKEN)
              + "&v=" + encodeURIComponent(CLIENT_VERSION)
              + "&_t=" + Date.now()
            );
          }, 800);
        }
      }

      // Menu controls
      elBtnMenu.onclick = () => { renderHealth(); elMenu.style.display = "flex"; };
      if (elBtnUpdateApp) elBtnUpdateApp.onclick = () => applyAppUpdate({ manual: true });
      if (elBtnResetProgress) {
        elBtnResetProgress.onclick = async () => {
          if (!pendingResetProgress) {
            pendingResetProgress = true;
            renderMaintenanceButtons();
            setTimeout(() => {
              if (pendingResetProgress) {
                pendingResetProgress = false;
                renderMaintenanceButtons();
              }
            }, 3500);
            return;
          }
          pendingResetProgress = false;
          await apiPost("/api/rotation/reset_progress", {});
          try {
            const cur = loadLocalBackup();
            if (cur) {
              localStorage.setItem(LOCAL_BACKUP_KEY, JSON.stringify({
                saved_at: Date.now(),
                entries: cur.entries,
                checkpoint: null
              }));
              lastBackupSignature = "";
            }
          } catch (_e) {}
          showToast("🧹 Đã xóa tiến độ nhớ — các bài/môn sẽ học lại từ đầu");
          await loadState();
          renderHealth();
        };
      }
      if (elBtnClearLocalBackup) {
        elBtnClearLocalBackup.onclick = () => {
          if (!pendingClearBackup) {
            pendingClearBackup = true;
            renderMaintenanceButtons();
            setTimeout(() => {
              if (pendingClearBackup) {
                pendingClearBackup = false;
                renderMaintenanceButtons();
              }
            }, 3500);
            return;
          }
          pendingClearBackup = false;
          lastBackupSignature = "";
          try { localStorage.removeItem(LOCAL_BACKUP_KEY); } catch (_e) {}
          showToast("Đã xóa bản sao lưu trên điện thoại");
          renderHealth();
        };
      }
      document.getElementById("btnCloseMenu").onclick = () => { elMenu.style.display = "none"; };
      elMenu.addEventListener("click", e => { if (e.target === elMenu) elMenu.style.display = "none"; });
      document.getElementById("btnZoomOut").onclick = async () => {
        const a = activeAccount();
        if (a) await apiPost("/api/zoom", { account_id: a.id, delta: -0.1 });
        showToast("Đã thu nhỏ nội dung");
      };
      document.getElementById("btnZoomIn").onclick = async () => {
        const a = activeAccount();
        if (a) await apiPost("/api/zoom", { account_id: a.id, delta: 0.1 });
        showToast("Đã phóng to nội dung");
      };
      document.getElementById("btnCopyShareUrl").onclick = async () => {
        const url = window.location.origin + "/?token=" + encodeURIComponent(TOKEN);
        try {
          await navigator.clipboard.writeText(url);
          showToast("Đã copy link truy cập!");
        } catch (_e) {
          showToast(url);
        }
      };
      document.getElementById("btnCloudLogout").onclick = async () => {
        await fetch("/api/auth/logout", { method: "POST", credentials: "same-origin", headers: authHeaders() });
        window.location.href = "/";
      };

      document.addEventListener("visibilitychange", () => {
        if (!document.hidden) {
          loadState();
          scheduleNextFrame(40);
        } else {
          clearTimeout(loopTimer);
        }
      });

      // Boot
      try {
        const savedView = sessionStorage.getItem("ecotek_saved_view");
        if (savedView && ["single", "grid", "timer", "progress", "accounts"].includes(savedView)) {
          sessionStorage.removeItem("ecotek_saved_view");
          setViewMode(savedView);
        }
        if (sessionStorage.getItem("ecotek_just_updated")) {
          sessionStorage.removeItem("ecotek_just_updated");
          showToast("✅ Đã cập nhật Cloud App (" + CLIENT_VERSION + ")");
        }
      } catch (_e) {}
      syncUpdateNotice(CLIENT_VERSION);
      const elQuickProgressModal = document.getElementById("quickProgressModal");
      const elQpAccountsChips = document.getElementById("qpAccountsChips");
      const elQpCoursesChips = document.getElementById("qpCoursesChips");

      function renderQuickProgressChips() {
        if (elQpAccountsChips) {
          elQpAccountsChips.innerHTML = "";
          for (const a of (state.accounts || [])) {
            const chip = document.createElement("button");
            chip.type = "button";
            const sel = qpSelectedAccIds.has(a.id);
            chip.className = "qp-chip" + (sel ? " selected" : "");
            chip.textContent = (sel ? "✅ " : "") + "#" + a.index + " " + a.name;
            chip.onclick = () => {
              if (qpSelectedAccIds.has(a.id)) qpSelectedAccIds.delete(a.id);
              else qpSelectedAccIds.add(a.id);
              renderQuickProgressChips();
            };
            elQpAccountsChips.appendChild(chip);
          }
        }
        if (elQpCoursesChips) {
          elQpCoursesChips.innerHTML = "";
          if (!qpAllCourseItems.length) {
            elQpCoursesChips.innerHTML = `<span style="font-size:12px;color:var(--muted);">Chưa tải danh sách môn — hãy mở «📚 Môn tất cả» một lần trước.</span>`;
          } else {
            for (const c of qpAllCourseItems) {
              const chip = document.createElement("button");
              chip.type = "button";
              const sel = qpSelectedCoursePaths.has(c.path);
              chip.className = "qp-chip" + (sel ? " selected" : "");
              chip.textContent = (sel ? "✅ " : "") + c.title;
              chip.onclick = () => {
                if (qpSelectedCoursePaths.has(c.path)) qpSelectedCoursePaths.delete(c.path);
                else qpSelectedCoursePaths.add(c.path);
                renderQuickProgressChips();
              };
              elQpCoursesChips.appendChild(chip);
            }
          }
        }
      }

      function openQuickProgressModal() {
        qpSelectedAccIds = new Set();
        qpInitialAccIds = new Set();
        for (const a of (state.accounts || [])) {
          if (a.rotation_state === "completed") {
            qpSelectedAccIds.add(a.id);
            qpInitialAccIds.add(a.id);
          }
        }
        const cp = state.learning_checkpoint || {};
        const ar = cp.auto_rotate || {};
        const doneCourses = new Set((ar.completed_course_paths || []).map(x => String(x || "").toLowerCase()));
        qpAllCourseItems = [];
        qpSelectedCoursePaths = new Set();
        qpInitialCoursePaths = new Set();
        for (const c of collectUniqueCourses(activeAccount())) {
          const path = canonicalCoursePath(c.url);
          if (!path) continue;
          qpAllCourseItems.push({ path, url: c.url, title: c.title });
          if (doneCourses.has(path) || c.completed) {
            qpSelectedCoursePaths.add(path);
            qpInitialCoursePaths.add(path);
          }
        }
        renderQuickProgressChips();
        if (elQuickProgressModal) elQuickProgressModal.style.display = "flex";
      }

      const elBtnQuickProgress = document.getElementById("btnQuickProgress");
      if (elBtnQuickProgress) elBtnQuickProgress.onclick = openQuickProgressModal;
      const elBtnCloseQp = document.getElementById("btnCloseQuickProgress");
      if (elBtnCloseQp && elQuickProgressModal) {
        elBtnCloseQp.onclick = () => { elQuickProgressModal.style.display = "none"; };
        elQuickProgressModal.addEventListener("click", e => {
          if (e.target === elQuickProgressModal) elQuickProgressModal.style.display = "none";
        });
      }
      const elBtnQpAllAcc = document.getElementById("btnQpAllAcc");
      if (elBtnQpAllAcc) {
        elBtnQpAllAcc.onclick = () => {
          for (const a of (state.accounts || [])) qpSelectedAccIds.add(a.id);
          renderQuickProgressChips();
        };
      }
      const elBtnQpNoneAcc = document.getElementById("btnQpNoneAcc");
      if (elBtnQpNoneAcc) {
        elBtnQpNoneAcc.onclick = () => {
          qpSelectedAccIds.clear();
          renderQuickProgressChips();
        };
      }
      const elBtnSaveQp = document.getElementById("btnSaveQuickProgress");
      if (elBtnSaveQp) {
        elBtnSaveQp.onclick = async () => {
          const completedAccs = [...qpSelectedAccIds];
          const uncompletedAccs = [...qpInitialAccIds].filter(id => !qpSelectedAccIds.has(id));
          const completedCourses = [...qpSelectedCoursePaths];
          const uncompletedCourses = [...qpInitialCoursePaths].filter(p => !qpSelectedCoursePaths.has(p));
          const r = await apiPost("/api/rotation/quick_update", {
            completed_account_ids: completedAccs,
            uncompleted_account_ids: uncompletedAccs,
            completed_course_urls: completedCourses,
            uncompleted_course_urls: uncompletedCourses,
            run_rotation_now: true
          });
          if (elQuickProgressModal) elQuickProgressModal.style.display = "none";
          if (r && r.ok) {
            showToast(`⚡ Đã cập nhật nhanh: ${completedAccs.length} HV xong lượt • ${completedCourses.length} môn xong`);
            await loadState();
          }
        };
      }

      loadState().then(() => scheduleNextFrame(40));
      setInterval(() => { if (!document.hidden) updateLiveClocksOnly(); }, 1000);
      setInterval(() => { if (!document.hidden) loadState(); }, 2000);
    })();
  </script>
</body>
</html>
"""


def render_cloud_html(token: str, app_version: str = "cloud") -> str:
    """Return the self-contained standalone Cloud Mobile PWA HTML page."""
    q_token = urllib.parse.quote(str(token or ""), safe="")
    js_token = json.dumps(str(token or ""))
    ver = str(app_version or "cloud")
    js_ver = json.dumps(ver)
    html_ver = html.escape(ver, quote=True)
    return (
        _CLOUD_HTML_TEMPLATE.replace("__ECOTEK_TOKEN_URL__", q_token)
        .replace("__ECOTEK_TOKEN_JSON__", js_token)
        .replace("__ECOTEK_VERSION_JSON__", js_ver)
        .replace("__ECOTEK_VERSION_HTML__", html_ver)
    )
