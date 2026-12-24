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
    #btnMenu { position: relative; }
    #btnMenu.has-update::after {
      content: ""; position: absolute; top: 4px; right: 6px;
      width: 8px; height: 8px; border-radius: 50%;
      background: var(--ok); box-shadow: 0 0 0 2px var(--surface);
    }

    #reconnectBanner {
      display: none; align-items: center; justify-content: center; gap: 8px;
      background: #92400E; color: #FEF3C7; padding: 5px 10px;
      font-size: 12px; font-weight: 600; flex-shrink: 0;
    }
    #updateBanner {
      display: none; align-items: center; justify-content: space-between; gap: 8px;
      background: linear-gradient(90deg, #1D4ED8, #2563EB);
      padding: 7px 10px; border-bottom: 1px solid #3B82F6; flex-shrink: 0; z-index: 19;
    }
    #updateBannerText { font-size: 12.5px; font-weight: 700; color: #fff; flex: 1; min-width: 0; }
    #btnBannerUpdate {
      height: 28px; padding: 0 10px; font-size: 12px; background: #10B981;
      color: #fff; border-radius: 8px; flex-shrink: 0;
    }
    #btnBannerDismiss {
      width: 26px; height: 26px; font-size: 12px;
      background: rgba(255, 255, 255, 0.18); color: #fff; border-radius: 8px; flex-shrink: 0;
    }
    #restoreBanner {
      display: none; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap;
      background: linear-gradient(90deg, #92400E, #B45309);
      padding: 7px 10px; border-bottom: 1px solid #F59E0B; flex-shrink: 0; z-index: 19;
    }
    #restoreBannerText { font-size: 12px; font-weight: 700; color: #FEF3C7; flex: 1; min-width: 170px; }
    #btnBannerRestoreLogin {
      height: 30px; padding: 0 10px; font-size: 12px; background: #059669;
      color: #fff; border-radius: 8px; flex-shrink: 0;
    }
    #btnBannerRestoreDismiss {
      width: 26px; height: 26px; font-size: 12px;
      background: rgba(255, 255, 255, 0.18); color: #fff; border-radius: 8px; flex-shrink: 0;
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
    #btnDeepSleepActive {
      height: 38px; padding: 0 14px; background: var(--surface-2); color: #CBD5E1;
      border: 1px solid var(--border); border-radius: 10px; font-size: 13px; display: none;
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
      min-height: 46px; padding: 5px 8px; border-radius: 12px;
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
    .batch-btn.batch-prev {
      flex: 0 0 48px; min-width: 44px; padding: 5px 4px;
    }
    .batch-btn.batch-next {
      flex: 1.25;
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
      .batch-btn.batch-prev { flex: 0 0 40px; min-width: 40px; }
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
    #timerView, #accountsView {
      display: none; width: 100%; height: 100%; overflow-y: auto;
      padding: 10px; flex-direction: column; gap: 10px;
    }
    .panel-card {
      background: var(--surface); border: 1px solid #1E293B; border-radius: 12px;
      padding: 10px 12px; display: flex; flex-direction: column; gap: 8px; flex-shrink: 0;
    }
    .rem-row { display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px; }
    .rem-row button { height: 32px; font-size: 12.5px; }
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
    .timer-reset-btn { height: 28px; padding: 0 10px; font-size: 12.5px; border-radius: 8px; flex-shrink: 0; }
    .timer-done-btn {
      height: 28px; padding: 0 9px; font-size: 12px; border-radius: 8px; flex-shrink: 0;
      background: #064E3B; color: #6EE7B7; border: 1px solid #059669;
    }
    .timer-done-btn.undo {
      background: #1E293B; color: #CBD5E1; border-color: #475569;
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
    .timer-next-btn {
      height: 28px; padding: 0 10px; font-size: 12.5px; border-radius: 8px; flex-shrink: 0;
      background: #1E293B; color: var(--muted); border: 1px solid #334155;
    }
    .timer-next-btn.ready {
      background: var(--primary); color: #fff; border-color: var(--primary-light);
    }
    .timer-next-btn.done {
      background: #16A34A; color: #fff; border-color: #4ADE80;
    }
    .timer-next-btn.is-locked {
      background: #1E293B; color: #94A3B8; border-color: #334155;
    }
    .timer-next-btn:disabled { opacity: 0.45; cursor: not-allowed; }
    .timer-courses-btn {
      height: 28px; padding: 0 8px; font-size: 13px; border-radius: 8px; flex-shrink: 0;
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
    .cycle-btn { width: 34px; height: 36px; flex-shrink: 0; font-size: 15px; }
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
        <button id="modeTimer" type="button">⏱ Giờ</button>
        <button id="modeAccounts" type="button">👥 TK</button>
      </div>
    </div>
    <div class="nav-bar">
      <button id="btnBack" type="button" title="Quay lại">←</button>
      <button id="btnFwd" type="button" title="Tiến tới">→</button>
      <button id="btnReload" type="button" title="Tải lại">↻</button>
      <button id="btnHome" type="button" title="Trang chủ">🏠</button>
      <button id="btnCourses" type="button" title="Chọn môn học">📚</button>
      <button id="btnMute" type="button" title="Tắt/Bật tiếng">🔊</button>
      <button id="btnFit" type="button" title="Vừa khung / Phóng ngang">🔍</button>
      <button id="btnKbd" type="button" title="Nhập chữ">⌨️</button>
      <button id="btnMenu" type="button" title="Tùy chọn">⋯</button>
    </div>
  </div>

  <div id="reconnectBanner">⏳ Đang kết nối lại máy chủ Cloud (nếu mới thức dậy xin chờ vài giây)...</div>

  <div id="updateBanner">
    <span id="updateBannerText">✨ Có bản cập nhật mới cho Cloud App</span>
    <button id="btnBannerUpdate" type="button">Cập nhật ngay</button>
    <button id="btnBannerDismiss" type="button" aria-label="Đóng thông báo">✕</button>
  </div>

  <div id="restoreBanner">
    <span id="restoreBannerText">💾 Phát hiện Cloud vừa khởi động lại. Khôi phục danh sách học viên đã lưu trên ĐT?</span>
    <button id="btnBannerRestoreLogin" type="button">🚀 Khôi phục &amp; Tự ĐN</button>
    <button id="btnBannerRestoreDismiss" type="button" aria-label="Đóng thông báo khôi phục">✕</button>
  </div>

  <div class="stage">
    <div id="singleView">
      <img id="liveImg" alt="Màn hình tài khoản" draggable="false" />
      <div id="placeholder" class="placeholder">
        <div id="phText">Đang kết nối phiên học trên Cloud...</div>
        <div id="phClock" class="ph-clock" style="display:none;">--:--</div>
        <div class="ph-actions">
          <button id="btnWakeActive" type="button">▶ Mở phiên học này</button>
          <button id="btnDeepSleepActive" type="button" style="display:none;">⏹ Ngủ sâu (đóng tab)</button>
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
          <span style="font-size:13px;font-weight:700;">⏱ Giờ bài học (đếm ngược)</span>
          <span style="font-size:11.5px;color:var(--muted);">Chạy 24/7 trên Cloud về 00:00</span>
        </div>
        <div class="rem-row">
          <button data-rem="0" type="button">Tắt</button>
          <button data-rem="1" type="button">1p</button>
          <button data-rem="2" type="button">2p</button>
          <button data-rem="3" type="button">3p</button>
          <button data-rem="5" type="button">5p</button>
        </div>
        <div class="row">
          <button id="btnResetAllTimers" type="button" style="flex:1;height:34px;font-size:13px;">↻ Đồng bộ hết</button>
          <button id="btnTimerPreload" type="button" style="flex:1;height:34px;font-size:13px;">⚡ Mở tất cả</button>
        </div>
        <div class="row">
          <button id="btnAutoSort" type="button" style="flex:1;height:34px;font-size:12.5px;">↕ Đang xếp: 00:00 lên đầu • Ít → Nhiều</button>
        </div>
        <div class="row">
          <button id="btnAutoRotate" type="button" style="flex:1.25;height:34px;font-size:12.5px;">🔄 Tự xoay vòng: BẬT</button>
          <button id="btnStartRotateNow" type="button" style="flex:1;height:34px;font-size:12.5px;">▶ Xoay vòng ngay</button>
        </div>
        <div class="row">
          <button id="btnAutoNextRound" type="button" style="flex:1;height:34px;font-size:12px;">⏭ Tự qua bài: BẬT</button>
          <button id="btnAutoNextCourse" type="button" style="flex:1;height:34px;font-size:12px;">📚 Tự qua môn: BẬT</button>
        </div>
        <div id="rotationStatusLine" style="display:none;font-size:11.5px;color:#7DD3FC;line-height:1.4;"></div>
        <div class="row">
          <button id="btnQuickProgress" type="button" style="flex:1;height:34px;font-size:12.5px;background:#065F46;color:#ECFDF5;border:1px solid #10B981;">⚡ Đánh dấu nhanh đã học</button>
        </div>
        <div class="row">
          <button id="btnTimerCoursesAll" type="button" style="flex:1;height:38px;font-size:13px;background:linear-gradient(135deg,#1E3A8A,#312E81);border:1px solid #6366F1;color:#fff;">📚 Môn tất cả</button>
          <button id="btnTimerSwitchAll" type="button" class="timer-next-btn is-locked" style="flex:1.25;height:38px;font-size:13px;">⏭ Chuyển bài tất cả</button>
        </div>
      </div>
      <div id="timerList" class="timer-list"></div>
    </div>

    <div id="accountsView">
      <!-- Local Backup & Cloud Sync Card -->
      <div id="backupPanelCard" class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">💾 Sao lưu trên ĐT &amp; Chống mất dữ liệu</span>
          <span id="localBackupBadge" class="badge">0 HV</span>
        </div>
        <div id="localBackupInfo" style="font-size:12px;color:var(--muted);line-height:1.45;">
          Tự động lưu danh sách học viên &amp; CCCD ngay trên trình duyệt điện thoại.
        </div>
        <div id="remoteSyncInfo" style="display:none;font-size:11.5px;color:#7DD3FC;line-height:1.4;"></div>
        <div class="row" style="flex-wrap:wrap;">
          <button id="btnRestoreAndLogin" type="button" style="flex:1.4;min-width:140px;height:36px;background:#059669;color:#fff;font-size:12.5px;">🚀 Khôi phục &amp; Tự ĐN</button>
          <button id="btnRestoreOnly" type="button" style="flex:1;min-width:96px;height:36px;font-size:12.5px;">📋 Chỉ nạp DS</button>
          <button id="btnAccQuickProgress" type="button" style="height:36px;padding:0 10px;font-size:12px;background:#065F46;color:#ECFDF5;border:1px solid #10B981;">⚡ Đánh dấu xong</button>
          <button id="btnResetProgress" type="button" style="height:36px;padding:0 10px;font-size:12px;background:#334155;color:#E2E8F0;" title="Xóa tiến độ bài/môn đã nhớ để học lại từ đầu">🧹 Xóa tiến độ</button>
          <button id="btnClearLocalBackup" type="button" style="height:36px;padding:0 10px;font-size:12px;background:#3F1D24;color:#FECACA;">🗑 Xóa</button>
          <button id="btnRemoteSyncNow" type="button" style="display:none;flex-basis:100%;height:34px;font-size:12.5px;background:#1E3A8A;border:1px solid #3B82F6;color:#fff;">☁ Lưu Cloud ngay</button>
        </div>
      </div>

      <!-- CCCD Scanner Card -->
      <div class="panel-card">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13.5px;font-weight:700;">📷 Quét ảnh CCCD &amp; Đăng nhập hàng loạt</span>
          <span id="cccdCountBadge" class="badge">0 CCCD</span>
        </div>
        <div style="font-size:12px;color:var(--muted);line-height:1.45;">
          Chọn hoặc chụp ảnh danh sách học viên có CCCD 12 số. App tự lọc trùng (1 CCCD = 1 tab) và tự điền đăng nhập.
        </div>
        <input id="cccdFileInput" type="file" accept="image/*" multiple style="display:none;" />
        <label for="cccdFileInput" class="btn-like" style="height:38px;background:var(--primary);color:#fff;width:100%;">
          📷 Chọn / Chụp ảnh danh sách CCCD
        </label>
        <div id="cccdScanStatus" style="font-size:12px;color:#93C5FD;display:none;"></div>
        <div id="cccdPreviewBox" style="display:none;flex-direction:column;gap:8px;">
          <div id="cccdPreviewList" style="display:flex;flex-direction:column;gap:6px;"></div>
          <label class="row" style="font-size:12.5px;color:#CBD5E1;cursor:pointer;">
            <input id="chkRemovePlaceholders" type="checkbox" style="width:16px;height:16px;padding:0;" />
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
        <button id="btnAccSleepIdle" type="button" style="height:28px;padding:0 10px;font-size:12px;">💤 Ngủ tab khác</button>
      </div>
      <div id="accountsList" style="display:flex;flex-direction:column;gap:8px;"></div>
    </div>
  </div>

  <div id="batchActionBar" class="batch-dock">
    <button id="btnCoursesAll" class="batch-btn batch-courses is-empty" type="button" title="Mở môn học cho tất cả các tab">
      <span class="batch-main">📚 Mở môn tất cả</span>
      <span id="coursesAllSub" class="batch-sub">Đang tải...</span>
    </button>
    <button id="btnLessonPrev" class="batch-btn batch-prev is-locked" type="button" title="Chuyển bài trước cho tất cả các tab">
      <span class="batch-main">⏮</span>
      <span id="lessonPrevSub" class="batch-sub">Trước</span>
    </button>
    <button id="btnLessonNext" class="batch-btn batch-next is-locked" type="button" title="Chuyển bài tiếp theo cho tất cả các tab">
      <span id="lessonNextMain" class="batch-main">⏭ Chuyển bài tất cả</span>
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
    <button id="btnPrev" class="cycle-btn" type="button" aria-label="Tài khoản trước">◀</button>
    <button id="btnLongest" class="cycle-btn" type="button" title="Nhảy tới bài sắp xong nhất">⏱</button>
    <div id="pillList" class="pill-scroll"></div>
    <button id="btnNext" class="cycle-btn" type="button" aria-label="Tài khoản sau">▶</button>
  </div>

  <!-- Menu Sheet -->
  <div id="menuModal" class="modal-bg">
    <div class="sheet">
      <div class="row" style="justify-content:space-between;">
        <h3>Tùy chọn Cloud &amp; Tài nguyên</h3>
        <button id="btnCloseMenu" type="button" style="width:32px;height:32px;">✕</button>
      </div>
      <div id="serverHealthBox" class="health-box">Đang đọc thông số máy chủ Cloud...</div>
      <div class="row">
        <button id="btnZoomOut" type="button" style="flex:1;height:36px;">Zoom −</button>
        <button id="btnZoomIn" type="button" style="flex:1;height:36px;">Zoom +</button>
        <button id="btnResetTimer" type="button" style="flex:1.2;height:36px;">↻ Đồng bộ giờ</button>
      </div>
      <div class="row">
        <button id="btnPreloadAll" type="button" style="flex:1;height:36px;">⚡ Mở tất cả</button>
        <button id="btnSleepIdle" type="button" style="flex:1;height:36px;">💤 Ngủ tab khác</button>
      </div>
      <div class="row">
        <button id="btnMuteAll" type="button" style="flex:1;height:36px;">🔇 Tắt hết</button>
        <button id="btnSolo" type="button" style="flex:1;height:36px;">🔊 Chỉ TK này</button>
      </div>
      <div class="row">
        <button id="btnCopyShareUrl" type="button" style="flex:1;height:36px;">📋 Copy link truy cập</button>
        <button id="btnCloudLogout" type="button" style="flex:1;height:36px;background:#7F1D1D;">🚪 Đăng xuất</button>
      </div>
      <div class="row">
        <button id="btnUpdateApp" type="button" style="flex:1;height:38px;background:var(--primary);color:#fff;">🔄 Cập nhật Cloud App</button>
      </div>
      <div id="appVersionMeta" class="version-meta">Phiên bản Cloud PWA: <code>__ECOTEK_VERSION_HTML__</code></div>
      <div class="guide">
        <b>Dùng như app độc lập trên điện thoại:</b><br/>
        • <b>iPhone (Safari):</b> Bấm <b>Chia sẻ</b> → <b>Thêm vào Màn hình chính</b>.<br/>
        • <b>Android (Chrome):</b> Bấm <b>⋮</b> → <b>Thêm vào màn hình chính</b> / <b>Cài đặt ứng dụng</b>.<br/>
        • Các phiên học chạy trên Cloud nên <b>tắt máy tính hoặc khóa màn hình ĐT vẫn đếm giờ bình thường</b>. Bấm <b>💤 Ngủ</b> với tab đã đăng nhập để <b>ngủ chạy ngầm (vẫn đếm ngược, không tốn truyền ảnh)</b>; dùng <b>⏹ Ngủ sâu</b> để đóng hẳn tab giữ cookie tiết kiệm RAM tối đa.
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
      <div id="coursesQuickOpenWrap" style="display:none;">
        <button id="btnCoursesPreloadAll" type="button" style="width:100%;height:40px;background:#059669;color:#fff;">⚡ Mở sẵn tất cả tài khoản ngay</button>
      </div>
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
      let bannerDismissedFor = "";
      let updatingApp = false;
      let scannedCccdRows = [];
      let cccdScanBusy = false;
      let autoWokeOnce = false;
      let pendingDeleteId = "";
      let loadedFrameAccId = "";
      const LOCAL_BACKUP_KEY = "ecotek_cloud_accounts_backup_v1";
      let restoreBannerDismissed = false;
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
      const elMute = document.getElementById("btnMute");
      const elFit = document.getElementById("btnFit");
      const elBtnCoursesAll = document.getElementById("btnCoursesAll");
      const elCoursesAllSub = document.getElementById("coursesAllSub");
      const elBtnLessonPrev = document.getElementById("btnLessonPrev");
      const elLessonPrevSub = document.getElementById("lessonPrevSub");
      const elBtnLessonNext = document.getElementById("btnLessonNext");
      const elLessonNextMain = document.getElementById("lessonNextMain");
      const elLessonNextSub = document.getElementById("lessonNextSub");
      const elBtnTimerCoursesAll = document.getElementById("btnTimerCoursesAll");
      const elBtnTimerSwitchAll = document.getElementById("btnTimerSwitchAll");
      const elBatchActionBar = document.getElementById("batchActionBar");
      const elSingle = document.getElementById("singleView");
      const elGrid = document.getElementById("gridView");
      const elTimerView = document.getElementById("timerView");
      const elAccountsView = document.getElementById("accountsView");
      const elTimerList = document.getElementById("timerList");
      const elAccountsList = document.getElementById("accountsList");
      const elImg = document.getElementById("liveImg");
      const elPh = document.getElementById("placeholder");
      const elPhText = document.getElementById("phText");
      const elPhClock = document.getElementById("phClock");
      const elPhSubNote = document.getElementById("phSubNote");
      const elWakeActive = document.getElementById("btnWakeActive");
      const elDeepSleepActive = document.getElementById("btnDeepSleepActive");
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
      const elCoursesQuickOpenWrap = document.getElementById("coursesQuickOpenWrap");
      const elCourseListBox = document.getElementById("courseListBox");
      const elChkCoursesAll = document.getElementById("chkCoursesApplyAll");
      const elBtnMenu = document.getElementById("btnMenu");
      const elReconnect = document.getElementById("reconnectBanner");
      const elUpdateBanner = document.getElementById("updateBanner");
      const elBtnBannerUpdate = document.getElementById("btnBannerUpdate");
      const elBtnBannerDismiss = document.getElementById("btnBannerDismiss");
      const elRestoreBanner = document.getElementById("restoreBanner");
      const elRestoreBannerText = document.getElementById("restoreBannerText");
      const elBtnBannerRestoreLogin = document.getElementById("btnBannerRestoreLogin");
      const elBtnBannerRestoreDismiss = document.getElementById("btnBannerRestoreDismiss");
      const elLocalBackupBadge = document.getElementById("localBackupBadge");
      const elLocalBackupInfo = document.getElementById("localBackupInfo");
      const elRemoteSyncInfo = document.getElementById("remoteSyncInfo");
      const elBtnRestoreAndLogin = document.getElementById("btnRestoreAndLogin");
      const elBtnRestoreOnly = document.getElementById("btnRestoreOnly");
      const elBtnResetProgress = document.getElementById("btnResetProgress");
      const elBtnClearLocalBackup = document.getElementById("btnClearLocalBackup");
      const elBtnRemoteSyncNow = document.getElementById("btnRemoteSyncNow");
      const elBtnUpdateApp = document.getElementById("btnUpdateApp");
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
          state = await res.json();
          stateFetchedAt = Date.now();
          saveLocalBackupFromState(state.accounts, state.learning_checkpoint);
          syncUpdateNotice(state.ui_version);
          renderUI();
          if (!autoRestoredAttempted && !restoreBusy && isDefaultPlaceholderAccounts(state.accounts)) {
            const bk = loadLocalBackup();
            if (bk && bk.entries && bk.entries.length > 0) {
              autoRestoredAttempted = true;
              showToast("🤖 Cloud vừa khởi động lại — đang tự khôi phục, đăng nhập & học tiếp...");
              restoreFromLocalBackup(true);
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
        const readyPrev = openAccs.filter(a => a.can_prev_lesson).length;
        const readyNextAccs = openAccs.filter(a => a.can_next_lesson);
        const readyNext = readyNextAccs.length;
        const doneReadyNext = readyNextAccs.filter(a => isTimerFinished(a)).length;
        const hasAnyNext = openAccs.some(a => a.has_next_lesson);
        const canPrev = readyPrev > 0;
        const canNext = readyNext > 0;
        const fin = doneReadyNext > 0;
        const prevClickable = canPrev || deepSleepingCount > 0;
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

        elBtnLessonPrev.classList.toggle("ready", prevClickable);
        elBtnLessonPrev.classList.toggle("is-locked", !prevClickable);
        elBtnLessonPrev.setAttribute("aria-disabled", prevClickable ? "false" : "true");
        if (elLessonPrevSub) {
          elLessonPrevSub.textContent = canPrev ? (readyPrev + "/" + targetCount) : "Trước";
        }
        elBtnLessonPrev.title = canPrev
          ? ("Chuyển bài trước cho TẤT CẢ TK (" + readyPrev + "/" + targetCount + " sẵn sàng)")
          : (deepSleepingCount > 0 ? ("Chuyển bài trước lần lượt cho " + targetCount + " tab (gồm " + deepSleepingCount + " ngủ sâu)") : "Chuyển bài trước cho tất cả các tab");

        elBtnLessonNext.classList.toggle("done", canNext && fin);
        elBtnLessonNext.classList.toggle("ready", nextClickable && !(canNext && fin));
        elBtnLessonNext.classList.toggle("is-locked", !nextClickable);
        elBtnLessonNext.setAttribute("aria-disabled", nextClickable ? "false" : "true");
        if (elLessonNextMain) {
          elLessonNextMain.textContent = lessonSwitchBusy ? "⏳ Đang chuyển..." : "⏭ Chuyển bài tất cả";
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

        if (elBtnTimerSwitchAll) {
          elBtnTimerSwitchAll.classList.toggle("done", canNext && fin);
          elBtnTimerSwitchAll.classList.toggle("ready", nextClickable && !(canNext && fin));
          elBtnTimerSwitchAll.classList.toggle("is-locked", !nextClickable);
          elBtnTimerSwitchAll.setAttribute("aria-disabled", nextClickable ? "false" : "true");
          if (canNext) {
            elBtnTimerSwitchAll.textContent = "⏭ Chuyển bài tất cả (" + readyNext + "/" + targetCount + ")";
          } else if (openCount === 0 && deepSleepingCount > 0) {
            elBtnTimerSwitchAll.textContent = "⏭ Chuyển bài tất cả (" + deepSleepingCount + " ngủ sâu)";
          } else {
            elBtnTimerSwitchAll.textContent = "⏭ Chuyển bài tất cả" + (targetCount > 0 ? " (0/" + targetCount + ")" : "");
          }
        }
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
              : "Chưa có tab nào đã đăng nhập — hãy Tự ĐN hoặc mở tất cả tab trước.")
            : "Chạm môn để mặc định vào bài đầu tiên • bấm «▾ Bài nhỏ» để chọn bài cụ thể.";
        }
        if (elCoursesQuickOpenWrap) {
          elCoursesQuickOpenWrap.style.display = (coursesApplyAll && targetCount === 0) ? "block" : "none";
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
            elCourseListBox.innerHTML = `<div class="guide">Chưa có tab nào đã đăng nhập để mở môn học. Hãy bấm <b>🔑 Tự ĐN</b> hoặc <b>⚡ Mở sẵn tất cả tài khoản ngay</b> ở trên.</div>`;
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
            const nextBtn = card.querySelector(".timer-next-btn");
            if (nextBtn) {
              const canNext = !!(a.initialized && a.can_next_lesson);
              nextBtn.disabled = !canNext;
              nextBtn.classList.toggle("done", canNext && fin);
              nextBtn.classList.toggle("ready", canNext && !fin);
            }
          }
        }
        if (shouldImmediatePoll && (Date.now() - lastFinishRefreshAt > 2200)) {
          lastFinishRefreshAt = Date.now();
          loadState();
        }
      }

      function renderHealth() {
        const si = state.server_info || {};
        const open = Number(si.open_tabs || 0);
        const sleeping = Number(si.sleeping_tabs || 0);
        const maxT = Number(si.max_open_tabs || 4);
        const rUsed = Number(si.ram_used_mb || 0);
        const rLim = Number(si.ram_limit_mb || 0);
        const up = Number(si.uptime_sec || 0);
        const ramStr = rLim > 0 ? `${rUsed} / ${rLim} MB` : (rUsed > 0 ? `${rUsed} MB` : "Cloud Linux");
        const upM = Math.floor(up / 60);
        const sleepStr = sleeping > 0 ? ` (<span style="color:#7DD3FC;">${sleeping} ngủ ngầm</span>)` : "";
        const tip = si.low_mem
          ? `<div style="color:#FDE047;margin-top:4px;">⚡ Gói Free tiết kiệm RAM: chạy tối đa ${maxT} tab đếm giờ cùng lúc (💤 ngủ chạy ngầm vẫn đếm giờ; ⏹ ngủ sâu chỉ giữ cookie, KHÔNG chạy giờ).</div>`
          : "";
        let syncLine = "";
        if (si.remote_sync_enabled) {
          const stMap = { restored: "Đã khôi phục", synced: "Đã đồng bộ", idle: "Sẵn sàng", error: "Lỗi đồng bộ" };
          const stLabel = stMap[si.remote_sync_status] || String(si.remote_sync_status || "Bật");
          const syncErr = si.remote_sync_error ? ` (${escapeHtml(si.remote_sync_error)})` : "";
          syncLine = `<div style="color:#7DD3FC;margin-top:4px;">☁ Đồng bộ Cloud: <b>${escapeHtml(stLabel)}</b>${syncErr}</div>`;
        } else {
          syncLine = `<div style="color:#94A3B8;margin-top:4px;">💾 Đồng bộ Cloud: <b>Tắt</b> — đang dùng sao lưu tự động trên ĐT</div>`;
        }
        elServerHealth.innerHTML =
          `<b>Trạng thái Cloud:</b> Đang mở <b>${open}/${maxT}</b> tab${sleepStr} • RAM: <b>${ramStr}</b> • Uptime: <b>${upM} phút</b>${tip}${syncLine}`;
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
          restoreBannerDismissed = false;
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

      function renderBackupUI() {
        const backup = loadLocalBackup();
        const cnt = backup ? backup.entries.length : 0;
        if (elLocalBackupBadge) {
          elLocalBackupBadge.textContent = `${cnt} HV`;
          elLocalBackupBadge.className = cnt > 0 ? "badge ok" : "badge";
        }
        if (elLocalBackupInfo) {
          const cpNote = backup ? formatCheckpointSummary(backup.checkpoint) : "";
          elLocalBackupInfo.textContent = cnt > 0
            ? `Đã sao lưu ${cnt} học viên trên ĐT (${formatBackupTime(backup.saved_at)}). ${cpNote ? cpNote + ". " : ""}Nếu Cloud khởi động lại, bấm 1 chạm để khôi phục & học tiếp.`
            : "Chưa có bản sao lưu. Khi thêm/quét CCCD, app tự động lưu bản dự phòng & tiến độ vào điện thoại.";
        }
        if (elBtnRestoreAndLogin) elBtnRestoreAndLogin.disabled = cnt === 0 || restoreBusy;
        if (elBtnRestoreOnly) elBtnRestoreOnly.disabled = cnt === 0 || restoreBusy;
        if (elBtnResetProgress) {
          const hasProg = !!(backup && checkpointHasProgress(backup.checkpoint)) || checkpointHasProgress(state.learning_checkpoint);
          elBtnResetProgress.disabled = !hasProg;
          elBtnResetProgress.textContent = pendingResetProgress ? "Xác nhận học lại?" : "🧹 Xóa tiến độ";
        }
        if (elBtnClearLocalBackup) {
          elBtnClearLocalBackup.disabled = cnt === 0;
          elBtnClearLocalBackup.textContent = pendingClearBackup ? "Xác nhận xóa?" : "🗑 Xóa";
        }
        const si = state.server_info || {};
        if (elRemoteSyncInfo && elBtnRemoteSyncNow) {
          if (si.remote_sync_enabled) {
            elRemoteSyncInfo.style.display = "block";
            elBtnRemoteSyncNow.style.display = "inline-flex";
            const stText = si.remote_sync_status === "synced"
              ? "Đã đồng bộ Cloud (giữ cả cookie ĐN)"
              : (si.remote_sync_status === "restored"
                ? "Đã tự khôi phục từ Cloud"
                : (si.remote_sync_status === "error"
                  ? ("Lỗi đồng bộ: " + (si.remote_sync_error || "không rõ"))
                  : "Đồng bộ Cloud đang bật"));
            elRemoteSyncInfo.textContent = "☁ " + stText;
          } else {
            elRemoteSyncInfo.style.display = "none";
            elBtnRemoteSyncNow.style.display = "none";
          }
        }
        const needRestore = cnt > 0 && isDefaultPlaceholderAccounts(state.accounts) && !restoreBannerDismissed;
        if (elRestoreBanner) {
          elRestoreBanner.style.display = needRestore ? "flex" : "none";
          if (needRestore && elRestoreBannerText) {
            const cpNote = backup ? formatCheckpointSummary(backup.checkpoint) : "";
            elRestoreBannerText.textContent = `💾 Cloud vừa khởi động lại. Có ${cnt} HV đã lưu trên ĐT${cpNote ? " (" + cpNote + ")" : ""} — bấm để khôi phục & học tiếp!`;
          }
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
        renderBackupUI();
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
          restoreBannerDismissed = false;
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
          renderBackupUI();
        }
      }

      function renderUI() {
        const acc = activeAccount();
        if (acc) {
          elTitle.textContent = "#" + acc.index + " " + acc.name + (acc.page_title ? " • " + acc.page_title : "");
          elDot.className = "dot " + (acc.status || "idle");
          elMute.textContent = acc.muted ? "🔇" : "🔊";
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
            elDeepSleepActive.style.display = "inline-flex";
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
            elDeepSleepActive.style.display = "none";
          } else {
            elPhClock.style.display = "none";
            elWakeActive.style.display = "none";
            elDeepSleepActive.style.display = "none";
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
        document.querySelectorAll("[data-rem]").forEach(btn => {
          btn.classList.toggle("active", Number(btn.getAttribute("data-rem")) === Number(state.reminder_minutes));
        });
        const elAutoSort = document.getElementById("btnAutoSort");
        if (elAutoSort) {
          const on = state.auto_sort_by_timer !== false;
          elAutoSort.classList.toggle("active", on);
          elAutoSort.textContent = on
            ? "↕ Đang xếp: 00:00 lên đầu • Ít → Nhiều"
            : "↕ Tự xếp theo giờ: Đang tắt (bấm để bật)";
        }
        const elAutoRotate = document.getElementById("btnAutoRotate");
        const elStartRotateNow = document.getElementById("btnStartRotateNow");
        const elAutoNextRound = document.getElementById("btnAutoNextRound");
        const elAutoNextCourse = document.getElementById("btnAutoNextCourse");
        const elRotLine = document.getElementById("rotationStatusLine");
        const rot = state.auto_rotate || {};
        if (elAutoRotate) {
          const rOn = rot.enabled !== false;
          elAutoRotate.classList.toggle("active", rOn);
          elAutoRotate.textContent = rOn ? "🔄 Tự xoay vòng: BẬT" : "🔄 Tự xoay vòng: TẮT";
        }
        if (elAutoNextRound) {
          const nOn = rot.auto_next_lesson !== false;
          elAutoNextRound.classList.toggle("active", nOn);
          elAutoNextRound.textContent = nOn ? "⏭ Tự qua bài: BẬT" : "⏭ Tự qua bài: TẮT";
        }
        if (elAutoNextCourse) {
          const cOn = rot.auto_next_course !== false;
          elAutoNextCourse.classList.toggle("active", cOn);
          elAutoNextCourse.textContent = cOn ? "📚 Tự qua môn: BẬT" : "📚 Tự qua môn: TẮT";
        }
        if (elStartRotateNow) {
          const rActive = !!rot.active;
          elStartRotateNow.classList.toggle("active", rActive);
          elStartRotateNow.textContent = rActive ? "⏹ Dừng vòng" : "▶ Xoay vòng ngay";
        }
        if (elRotLine) {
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
          if (rot.active) {
            elRotLine.style.display = "block";
            elRotLine.style.color = "#7DD3FC";
            elRotLine.textContent = `🔄 ${courseLabel}Bài #${rnd}: chạy ${rCnt} • chờ ${qCnt} • xong ${cCnt}${tCnt > 0 ? "/" + tCnt : ""}`;
          } else if (rot.finished_all) {
            elRotLine.style.display = "block";
            elRotLine.style.color = "#4ADE80";
            elRotLine.textContent = `🏁 Đã học xong tất cả các môn & bài • Tất cả tab đã ngủ sâu`;
          } else if (cCnt > 0 && tCnt > 0 && qCnt === 0 && rCnt === 0) {
            elRotLine.style.display = "block";
            elRotLine.style.color = "#4ADE80";
            elRotLine.textContent = `✅ Đã hoàn thành xoay vòng ${cCnt}/${tCnt} tài khoản`;
          } else {
            elRotLine.style.display = "none";
          }
        }
        renderHealth();
        renderBackupUI();
        if (viewMode === "grid") renderGridShell();
        if (viewMode === "timer") renderTimerList();
        if (viewMode === "accounts") renderAccountsList();
        if (elCoursesModal.style.display === "flex") renderCoursesModal();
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
        elTimerList.innerHTML = "";
        for (const a of state.accounts) {
          const card = document.createElement("div");
          const fin = isTimerFinished(a);
          const doneRound = a.rotation_state === "completed" && !a.initialized;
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
          const canNext = !!(a.initialized && a.can_next_lesson);
          const nextCls = canNext ? (fin ? "timer-next-btn done" : "timer-next-btn ready") : "timer-next-btn";
          const doneLessonsNote = Number(a.completed_lessons_count || 0) > 0
            ? ` (xong ${Number(a.completed_lessons_count)} bài)`
            : "";
          const subText = a.sleeping
            ? ("💤 Ngủ chạy ngầm • " + (a.timer_note || a.page_title || "Đã đăng nhập"))
            : (!a.initialized
              ? (a.rotation_state === "queued"
                ? `⏳ Chờ lượt #${a.queue_pos || 1} (tự mở học khi có slot)`
                : (doneRound
                  ? `✅ Đã xong lượt • Tự ngủ sâu${doneLessonsNote}`
                  : (a.has_saved_session ? "⏹ Ngủ sâu (đã lưu cookie • không chạy giờ)" : "Chưa mở")))
              : (a.timer_note || a.page_title || "Chưa vào bài học"));
          const mmssDisplay = doneRound ? "✅ Xong lượt" : (fin ? "✅ 00:00" : formatMmSs(a));
          const mmssStyle = doneRound ? ' style="font-size:14px;"' : "";
          const doneBtnCls = doneRound ? "timer-done-btn undo" : "timer-done-btn";
          const doneBtnLbl = doneRound ? "↩ Học lại" : "✅ Xong";
          card.innerHTML = `
            <div class="timer-top">
              <span class="dot ${a.status || 'idle'}"></span>
              <span class="timer-name">#${a.index} ${escapeHtml(a.name)}</span>
              <span class="timer-mmss"${mmssStyle}>${mmssDisplay}</span>
            </div>
            <div class="timer-sub">
              <span class="timer-page">${escapeHtml(subText)}</span>
              <button class="timer-courses-btn" type="button" title="Chọn môn học">📚</button>
              <button class="${nextCls}" type="button" ${canNext ? "" : "disabled"}>Bài tiếp ⏭</button>
              <button class="${doneBtnCls}" type="button" title="${doneRound ? "Bỏ đánh dấu xong lượt" : "Đánh dấu học viên này đã xong lượt"}">${doneBtnLbl}</button>
              <button class="timer-reset-btn" type="button">↻ Đồng bộ</button>
            </div>
            <div class="prog-track"><div class="prog-fill" style="width:${pct}%"></div></div>
          `;
          card.onclick = () => {
            selectAccount(a.id);
            setViewMode("single");
          };
          card.querySelector(".timer-courses-btn").onclick = (ev) => {
            ev.stopPropagation();
            openCoursesModal(a.id, false);
          };
          card.querySelector(".timer-next-btn").onclick = async (ev) => {
            ev.stopPropagation();
            await triggerLessonSwitch(a.id, "next", false);
          };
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
          card.querySelector(".timer-reset-btn").onclick = async (ev) => {
            ev.stopPropagation();
            await apiPost("/api/reset_timer", { account_id: a.id });
            await loadState();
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

      function renderAccountsList() {
        elAccountsList.innerHTML = "";
        for (const a of state.accounts) {
          const card = document.createElement("div");
          card.className = "acc-card" + (a.id === state.active_account_id ? " active" : "");
          const sub = a.cccd || a.note || "Chưa có CCCD/ghi chú";
          const isPendingDel = pendingDeleteId === a.id;
          const sleepBtnHtml = a.sleeping
            ? `<button data-act="deep_sleep" type="button">⏹ Ngủ sâu</button>`
            : `<button data-act="sleep" type="button">💤 Ngủ</button>`;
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
              <button data-act="open" type="button" style="background:var(--primary);color:#fff;">▶ Mở học</button>
              <button data-act="login" type="button">🔑 Tự ĐN</button>
              ${sleepBtnHtml}
              <button data-act="edit" type="button">✏ Sửa</button>
              <button data-act="up" type="button">↑</button>
              <button data-act="down" type="button">↓</button>
              <button data-act="logout" type="button">🚪 ĐX</button>
              <button data-act="del" type="button" style="background:${isPendingDel ? '#DC2626' : '#3F1D24'};color:#FECACA;">
                ${isPendingDel ? 'Xác nhận xóa?' : '🗑 Xóa'}
              </button>
            </div>
          `;
          card.querySelector('[data-act="open"]').onclick = async () => {
            await selectAccount(a.id, true);
            setViewMode("single");
          };
          card.querySelector('[data-act="login"]').onclick = async () => {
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
          const btnSleep = card.querySelector('[data-act="sleep"]');
          if (btnSleep) {
            btnSleep.onclick = async () => {
              const res = await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/sleep`, { mode: "auto" });
              if (res && res.sleep_mode === "background") {
                showToast("💤 Đã ngủ chạy ngầm — thời gian vẫn đếm ngược");
              } else {
                showToast("⏹ Đã ngủ sâu (đã lưu cookie)");
              }
              await loadState();
            };
          }
          const btnDeepSleep = card.querySelector('[data-act="deep_sleep"]');
          if (btnDeepSleep) {
            btnDeepSleep.onclick = async () => {
              await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/sleep`, { mode: "deep" });
              showToast("⏹ Đã đóng hẳn tab & lưu cookie");
              await loadState();
            };
          }
          card.querySelector('[data-act="edit"]').onclick = () => openEditModal(a);
          card.querySelector('[data-act="up"]').onclick = async () => {
            await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/move`, { delta: -1 });
            await loadState();
          };
          card.querySelector('[data-act="down"]').onclick = async () => {
            await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/move`, { delta: 1 });
            await loadState();
          };
          card.querySelector('[data-act="logout"]').onclick = async () => {
            await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/logout`, {});
            showToast("Đã xóa phiên đăng nhập của " + a.name);
            await loadState();
          };
          card.querySelector('[data-act="del"]').onclick = async () => {
            if (pendingDeleteId !== a.id) {
              pendingDeleteId = a.id;
              renderAccountsList();
              setTimeout(() => {
                if (pendingDeleteId === a.id) {
                  pendingDeleteId = "";
                  if (viewMode === "accounts") renderAccountsList();
                }
              }, 3500);
              return;
            }
            pendingDeleteId = "";
            await apiReq("DELETE", `/api/accounts/${encodeURIComponent(a.id)}`);
            showToast("Đã xóa tài khoản " + a.name);
            await loadState();
          };
          elAccountsList.appendChild(card);
        }
      }

      function openEditModal(a) {
        document.getElementById("editAccId").value = a.id;
        document.getElementById("editAccName").value = a.name || "";
        document.getElementById("editAccNote").value = a.note || a.cccd || "";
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

      function cycleAccount(delta) {
        if (!state.accounts.length) return;
        const idx = Math.max(0, state.accounts.findIndex(a => a.id === state.active_account_id));
        const next = (idx + delta + state.accounts.length) % state.accounts.length;
        selectAccount(state.accounts[next].id);
      }

      function jumpToLongest() {
        const withTimer = state.accounts.filter(a => a.initialized && a.has_lesson_timer);
        if (!withTimer.length) {
          cycleAccount(1);
          return;
        }
        const others = withTimer.filter(a => a.id !== state.active_account_id);
        const pool = others.length ? others : withTimer;
        const prio = (a) => {
          if (isTimerFinished(a)) return [0, 0];
          const r = liveRemainingSec(a);
          return [a.timer_paused ? 1 : 2, r === null ? 999999 : r];
        };
        pool.sort((a, b) => {
          const pa = prio(a), pb = prio(b);
          return pa[0] !== pb[0] ? pa[0] - pb[0] : pa[1] - pb[1];
        });
        selectAccount(pool[0].id);
        showToast("Đã chuyển tới " + pool[0].name);
      }

      function setViewMode(mode) {
        viewMode = mode;
        document.getElementById("modeSingle").classList.toggle("active", mode === "single");
        document.getElementById("modeGrid").classList.toggle("active", mode === "grid");
        document.getElementById("modeTimer").classList.toggle("active", mode === "timer");
        document.getElementById("modeAccounts").classList.toggle("active", mode === "accounts");
        elSingle.style.display = mode === "single" ? "flex" : "none";
        elGrid.style.display = mode === "grid" ? "grid" : "none";
        elTimerView.style.display = mode === "timer" ? "flex" : "none";
        elAccountsView.style.display = mode === "accounts" ? "flex" : "none";
        if (mode === "grid") renderGridShell();
        if (mode === "timer") renderTimerList();
        if (mode === "accounts") renderAccountsList();
        scheduleNextFrame(10);
      }

      async function fetchFrame(accId, w, q, timeoutMs = 7000) {
        const ctrl = new AbortController();
        const tid = setTimeout(() => ctrl.abort(), timeoutMs);
        try {
          const res = await fetch(`/api/frame/${encodeURIComponent(accId)}?w=${w}&q=${q}&t=${Date.now()}`, {
            signal: ctrl.signal,
            credentials: "same-origin",
            headers: authHeaders(),
            cache: "no-store"
          });
          if (!res.ok) return null;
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
          const q = isBurst ? 48 : 65;
          const blob = await fetchFrame(fetchedId, 0, q, 7000);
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
          auto_login: true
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
        const res = await apiPost("/api/accounts", { name: name || "Học viên mới", note });
        if (res && res.ok) {
          nameEl.value = "";
          noteEl.value = "";
          showToast("Đã thêm tài khoản");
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
        const res = await apiPost("/api/accounts/batch", { lines });
        if (res && res.ok) {
          ta.value = "";
          showToast(`Đã thêm ${res.added_count} tài khoản`);
          await loadState();
        }
      };

      async function sleepIdleWithToast() {
        const r = await apiPost("/api/accounts/sleep_idle", { mode: "auto" });
        if (!r) return;
        const bg = Number(r.background_count || 0);
        const dp = Number(r.deep_count || 0);
        if (bg > 0 && dp > 0) {
          showToast(`💤 Đã ngủ chạy ngầm ${bg} tab (vẫn đếm giờ) • ${dp} tab ngủ sâu`);
        } else if (bg > 0) {
          showToast(`💤 Đã cho ${bg} tab ngủ chạy ngầm (vẫn đếm giờ)`);
        } else if (dp > 0) {
          showToast(`⏹ Đã ngủ sâu ${dp} tab chưa đăng nhập`);
        } else {
          showToast("Không có tab khác cần cho ngủ");
        }
      }

      document.getElementById("btnAccSleepIdle").onclick = async () => {
        await sleepIdleWithToast();
        await loadState();
      };

      // Edit Modal
      document.getElementById("btnCloseEdit").onclick = () => { elEditModal.style.display = "none"; };
      elEditModal.addEventListener("click", e => { if (e.target === elEditModal) elEditModal.style.display = "none"; });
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

      // Main Buttons
      document.getElementById("modeSingle").onclick = () => setViewMode("single");
      document.getElementById("modeGrid").onclick = () => setViewMode("grid");
      document.getElementById("modeTimer").onclick = () => setViewMode("timer");
      document.getElementById("modeAccounts").onclick = () => setViewMode("accounts");
      document.getElementById("btnPrev").onclick = () => cycleAccount(-1);
      document.getElementById("btnNext").onclick = () => cycleAccount(1);
      document.getElementById("btnLongest").onclick = () => jumpToLongest();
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
      elDeepSleepActive.onclick = async () => {
        const a = activeAccount();
        if (!a) return;
        const res = await apiPost(`/api/accounts/${encodeURIComponent(a.id)}/sleep`, { mode: "deep" });
        if (res && res.ok) {
          showToast("⏹ Đã đóng hẳn tab & lưu cookie");
          await loadState();
        }
      };
      document.getElementById("btnBack").onclick = () => { const a = activeAccount(); if (a) apiPost("/api/navigate", { account_id: a.id, action: "back" }); };
      document.getElementById("btnFwd").onclick = () => { const a = activeAccount(); if (a) apiPost("/api/navigate", { account_id: a.id, action: "forward" }); };
      document.getElementById("btnReload").onclick = () => { const a = activeAccount(); if (a) apiPost("/api/navigate", { account_id: a.id, action: "reload" }); };
      document.getElementById("btnHome").onclick = () => { const a = activeAccount(); if (a) apiPost("/api/navigate", { account_id: a.id, action: "home" }); };
      document.getElementById("btnCourses").onclick = () => openCoursesModal("", false);
      if (elBtnCoursesAll) elBtnCoursesAll.onclick = () => openCoursesModal("", true);
      if (elBtnTimerCoursesAll) elBtnTimerCoursesAll.onclick = () => openCoursesModal("", true);
      if (elBtnCourseScopeAll) elBtnCourseScopeAll.onclick = () => setCoursesScope(true);
      if (elBtnCourseScopeSingle) elBtnCourseScopeSingle.onclick = () => setCoursesScope(false);
      const elBtnCoursesPreloadAll = document.getElementById("btnCoursesPreloadAll");
      if (elBtnCoursesPreloadAll) {
        elBtnCoursesPreloadAll.onclick = async () => {
          const r = await apiPost("/api/preload_all", {});
          if (r) {
            showToast(r.stopped_at_limit ? `Đã mở tối đa ${r.max_open_tabs} tab theo giới hạn RAM` : "Đã mở sẵn tất cả tài khoản");
          }
          await apiPost("/api/courses/refresh", { account_id: "all" });
          await loadState();
        };
      }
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
      document.getElementById("btnMute").onclick = async () => {
        const a = activeAccount();
        if (!a) return;
        await apiPost("/api/mute", { account_id: a.id, mode: "toggle" });
        loadState();
      };
      elFit.onclick = () => {
        fitMode = fitMode === "contain" ? "width" : "contain";
        elSingle.classList.toggle("fit-width", fitMode === "width");
        elFit.classList.toggle("active", fitMode === "width");
        showToast(fitMode === "width" ? "Phóng ngang: cuộn xem rõ, dùng ▲/▼ cuộn trang" : "Vừa khung màn hình");
      };
      elBtnLessonPrev.onclick = () => {
        triggerLessonSwitch("all", "prev", true);
      };
      elBtnLessonNext.onclick = () => {
        triggerLessonSwitch("all", "next", true);
      };
      if (elBtnTimerSwitchAll) {
        elBtnTimerSwitchAll.onclick = () => {
          triggerLessonSwitch("all", "next", true);
        };
      }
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
      document.querySelectorAll("[data-rem]").forEach(btn => {
        btn.onclick = async () => {
          const m = Number(btn.getAttribute("data-rem"));
          await apiPost("/api/reminder", { minutes: m });
          await loadState();
          showToast(m === 0 ? "Đã tắt nhắc giờ" : `Đặt mốc nhắc: ${m} phút`);
        };
      });
      document.getElementById("btnResetAllTimers").onclick = async () => {
        await apiPost("/api/reset_all_timers", {});
        await loadState();
        showToast("Đã đồng bộ lại giờ tất cả bài học");
      };
      document.getElementById("btnTimerPreload").onclick = async () => {
        const r = await apiPost("/api/preload_all", {});
        if (r) {
          showToast(r.stopped_at_limit ? `Đã mở tối đa ${r.max_open_tabs} tab theo giới hạn RAM` : "Đã mở sẵn tất cả tài khoản");
          await loadState();
        }
      };
      document.getElementById("btnAutoSort").onclick = async () => {
        const nextVal = state.auto_sort_by_timer === false;
        await apiPost("/api/auto_sort", { enabled: nextVal });
        await loadState();
        showToast(nextVal ? "Đã bật: 00:00 lên đầu • Ít → Nhiều" : "Đã tắt tự xếp theo giờ");
      };
      const elBtnAutoRotate = document.getElementById("btnAutoRotate");
      if (elBtnAutoRotate) {
        elBtnAutoRotate.onclick = async () => {
          const curOn = !state.auto_rotate || state.auto_rotate.enabled !== false;
          const nextOn = !curOn;
          await apiPost("/api/auto_rotate", { enabled: nextOn });
          await loadState();
          showToast(nextOn ? "🔄 Đã bật tự xoay vòng hàng đợi học" : "Đã tắt tự xoay vòng hàng đợi");
        };
      }
      const elBtnAutoNextRound = document.getElementById("btnAutoNextRound");
      if (elBtnAutoNextRound) {
        elBtnAutoNextRound.onclick = async () => {
          const curNext = !state.auto_rotate || state.auto_rotate.auto_next_lesson !== false;
          const nextVal = !curNext;
          await apiPost("/api/auto_rotate", { auto_next_lesson: nextVal });
          await loadState();
          showToast(nextVal ? "⏭ Đã bật: Xong tất cả tab tự qua bài tiếp" : "Đã tắt tự qua bài tiếp theo");
        };
      }
      const elBtnAutoNextCourse = document.getElementById("btnAutoNextCourse");
      if (elBtnAutoNextCourse) {
        elBtnAutoNextCourse.onclick = async () => {
          const curC = !state.auto_rotate || state.auto_rotate.auto_next_course !== false;
          const nextVal = !curC;
          await apiPost("/api/auto_rotate", { auto_next_course: nextVal });
          await loadState();
          showToast(nextVal ? "📚 Đã bật: Xong môn tự qua môn tiếp theo" : "Đã tắt tự qua môn tiếp theo");
        };
      }
      const elBtnStartRotateNow = document.getElementById("btnStartRotateNow");
      if (elBtnStartRotateNow) {
        elBtnStartRotateNow.onclick = async () => {
          const isAct = !!(state.auto_rotate && state.auto_rotate.active);
          const res = await apiPost("/api/auto_rotate", { action: isAct ? "stop" : "start" });
          await loadState();
          if (res && res.auto_rotate) {
            if (isAct) {
              showToast("⏹ Đã dừng xoay vòng hàng đợi");
            } else if (res.auto_rotate.active) {
              showToast(`🔄 Bắt đầu xoay vòng: chạy ${res.auto_rotate.running_count} • chờ ${res.auto_rotate.queued_count}`);
            } else {
              showToast("Chưa có tài khoản đã đăng nhập để xoay vòng");
            }
          }
        };
      }

      // Keyboard bar
      document.getElementById("btnKbd").onclick = () => {
        kbdOpen = !kbdOpen;
        elKbdBar.style.display = kbdOpen ? "flex" : "none";
        if (elBatchActionBar) elBatchActionBar.style.display = kbdOpen ? "none" : "flex";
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
        elBtnMenu.classList.toggle("has-update", hasNew);
        if (hasNew) {
          if (!updatingApp) {
            elBtnUpdateApp.textContent = `✨ Cập nhật bản mới (${srv})`;
            elBtnUpdateApp.style.background = "#059669";
          }
          elAppVersionMeta.innerHTML = `Hiện tại: <code>${escapeHtml(CLIENT_VERSION)}</code> → Mới: <code>${escapeHtml(srv)}</code>`;
          if (bannerDismissedFor !== srv) elUpdateBanner.style.display = "flex";
          try {
            if (!updatingApp && !autoUpdateScheduled && sessionStorage.getItem("ecotek_auto_upd_ver") !== srv) {
              autoUpdateScheduled = true;
              sessionStorage.setItem("ecotek_auto_upd_ver", srv);
              showToast(`✨ Đang tự cập nhật lên bản mới (${srv})...`);
              setTimeout(() => applyAppUpdate(), 1200);
            }
          } catch (_e) {}
        } else {
          elUpdateBanner.style.display = "none";
          if (!updatingApp) {
            elBtnUpdateApp.textContent = "🔄 Cập nhật Cloud App";
            elBtnUpdateApp.style.background = "";
          }
          elAppVersionMeta.innerHTML = `Phiên bản Cloud PWA: <code>${escapeHtml(CLIENT_VERSION)}</code> (mới nhất)`;
        }
      }

      async function applyAppUpdate() {
        if (updatingApp) return;
        updatingApp = true;
        elBtnUpdateApp.disabled = true;
        elBtnBannerUpdate.disabled = true;
        try {
          const data = await apiPost("/api/update_app", {});
          const targetVer = String((data && data.ui_version) || state.ui_version || CLIENT_VERSION);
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
          elBtnUpdateApp.disabled = false;
          elBtnBannerUpdate.disabled = false;
        }
      }

      // Menu controls
      elBtnMenu.onclick = () => { renderHealth(); elMenu.style.display = "flex"; };
      elBtnUpdateApp.onclick = () => applyAppUpdate();
      elBtnBannerUpdate.onclick = () => applyAppUpdate();
      elBtnBannerDismiss.onclick = () => {
        bannerDismissedFor = String(state.ui_version || "");
        elUpdateBanner.style.display = "none";
      };
      if (elBtnBannerRestoreLogin) {
        elBtnBannerRestoreLogin.onclick = () => restoreFromLocalBackup(true);
      }
      if (elBtnBannerRestoreDismiss) {
        elBtnBannerRestoreDismiss.onclick = () => {
          restoreBannerDismissed = true;
          elRestoreBanner.style.display = "none";
        };
      }
      if (elBtnRestoreAndLogin) {
        elBtnRestoreAndLogin.onclick = () => restoreFromLocalBackup(true);
      }
      if (elBtnRestoreOnly) {
        elBtnRestoreOnly.onclick = () => restoreFromLocalBackup(false);
      }
      if (elBtnResetProgress) {
        elBtnResetProgress.onclick = async () => {
          if (!pendingResetProgress) {
            pendingResetProgress = true;
            renderBackupUI();
            setTimeout(() => {
              if (pendingResetProgress) {
                pendingResetProgress = false;
                renderBackupUI();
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
        };
      }
      if (elBtnClearLocalBackup) {
        elBtnClearLocalBackup.onclick = () => {
          if (!pendingClearBackup) {
            pendingClearBackup = true;
            renderBackupUI();
            setTimeout(() => {
              if (pendingClearBackup) {
                pendingClearBackup = false;
                renderBackupUI();
              }
            }, 3500);
            return;
          }
          pendingClearBackup = false;
          lastBackupSignature = "";
          try { localStorage.removeItem(LOCAL_BACKUP_KEY); } catch (_e) {}
          showToast("Đã xóa bản sao lưu trên điện thoại");
          renderBackupUI();
        };
      }
      if (elBtnRemoteSyncNow) {
        elBtnRemoteSyncNow.onclick = async () => {
          showToast("Đang đồng bộ lên Cloud...");
          const r = await apiPost("/api/sync/push", {});
          if (r && r.ok) {
            showToast(r.pushed ? "☁ Đã lưu trạng thái & cookie lên Cloud" : "☁ Trạng thái Cloud đã là mới nhất");
            await loadState();
          }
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
      document.getElementById("btnResetTimer").onclick = async () => {
        const a = activeAccount();
        if (a) await apiPost("/api/reset_timer", { account_id: a.id });
        loadState();
        elMenu.style.display = "none";
      };
      document.getElementById("btnPreloadAll").onclick = async () => {
        const r = await apiPost("/api/preload_all", {});
        if (r) showToast(r.stopped_at_limit ? `Mở tối đa ${r.max_open_tabs} tab theo giới hạn RAM` : "Đã mở tất cả tài khoản");
        await loadState();
        elMenu.style.display = "none";
      };
      document.getElementById("btnSleepIdle").onclick = async () => {
        await sleepIdleWithToast();
        await loadState();
        elMenu.style.display = "none";
      };
      document.getElementById("btnMuteAll").onclick = async () => {
        await apiPost("/api/mute", { mode: "mute_all" });
        loadState();
        elMenu.style.display = "none";
      };
      document.getElementById("btnSolo").onclick = async () => {
        const a = activeAccount();
        if (a) await apiPost("/api/mute", { account_id: a.id, mode: "solo" });
        loadState();
        elMenu.style.display = "none";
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
        if (savedView && ["single", "grid", "timer", "accounts"].includes(savedView)) {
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
        for (const c of collectAllCourses()) {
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
      const elBtnAccQuickProgress = document.getElementById("btnAccQuickProgress");
      if (elBtnQuickProgress) elBtnQuickProgress.onclick = openQuickProgressModal;
      if (elBtnAccQuickProgress) elBtnAccQuickProgress.onclick = openQuickProgressModal;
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
