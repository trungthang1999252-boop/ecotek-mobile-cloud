"""Mobile-first Vietnamese PWA interface for EcoTek LTX Multi-Session Studio."""

from __future__ import annotations

import html
import urllib.parse


def render_mobile_html(token: str, app_version: str = "dev") -> str:
    """Return the self-contained HTML/CSS/JS PWA page for mobile devices."""
    q_token = urllib.parse.quote(token, safe="")
    js_token = html.escape(token, quote=True)
    js_version = html.escape(str(app_version or "dev"), quote=True)
    return f"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1, maximum-scale=1, user-scalable=no, viewport-fit=cover" />
  <meta name="theme-color" content="#0F172A" />
  <meta name="apple-mobile-web-app-capable" content="yes" />
  <meta name="apple-mobile-web-app-status-bar-style" content="black-translucent" />
  <meta name="apple-mobile-web-app-title" content="EcoTek Multi" />
  <meta name="mobile-web-app-capable" content="yes" />
  <link rel="manifest" href="/manifest.json?token={q_token}" />
  <link rel="apple-touch-icon" sizes="192x192" href="/icon-192.png" />
  <link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png" />
  <title>EcoTek Multi — Điều khiển điện thoại</title>
  <style>
    :root {{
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
    }}
    * {{ box-sizing: border-box; -webkit-tap-highlight-color: transparent; }}
    html, body {{
      margin: 0; padding: 0; height: 100%; overflow: hidden;
      background: var(--bg); color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
    }}
    body {{
      display: flex; flex-direction: column;
      padding-top: var(--safe-top);
      padding-bottom: var(--safe-bot);
    }}
    button {{
      border: none; background: var(--surface-2); color: var(--text);
      border-radius: 10px; font-size: 14px; font-weight: 600;
      cursor: pointer; display: inline-flex; align-items: center; justify-content: center;
      transition: transform 0.08s, background 0.12s;
    }}
    button:active {{ transform: scale(0.95); background: #334155; }}
    button.active {{ background: var(--primary); color: #fff; }}

    /* Header */
    .topbar {{
      background: var(--surface); border-bottom: 1px solid #1E293B;
      padding: 6px 8px; display: flex; flex-direction: column; gap: 6px;
      flex-shrink: 0; z-index: 20;
    }}
    .row {{
      display: flex; align-items: center; gap: 6px;
    }}
    .title-wrap {{
      display: flex; align-items: center; gap: 6px; flex: 1; min-width: 0;
    }}
    .dot {{
      width: 9px; height: 9px; border-radius: 50%; flex-shrink: 0;
      background: #64748B;
    }}
    .dot.ready {{ background: var(--ok); }}
    .dot.loading {{ background: var(--warn); }}
    .dot.error {{ background: var(--err); }}
    .acc-title {{
      font-size: 13px; font-weight: 700; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; flex: 1; min-width: 0;
    }}
    .clock-badge {{
      flex-shrink: 0; font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 12px; font-weight: 700; padding: 2px 6px; border-radius: 6px;
      background: var(--surface-2); color: #93C5FD;
    }}
    .clock-badge.attn {{
      background: rgba(180, 83, 9, 0.45); color: #FDE047; border: 1px solid var(--warn);
    }}
    .seg {{
      display: flex; background: #020617; padding: 2px; border-radius: 10px; gap: 2px;
      flex-shrink: 0;
    }}
    .seg button {{
      padding: 5px 8px; font-size: 12px; border-radius: 8px; background: transparent; color: var(--muted);
    }}
    .seg button.active {{ background: var(--primary); color: #fff; }}
    .nav-bar {{
      display: flex; align-items: center; gap: 4px;
    }}
    .nav-bar button {{
      flex: 1; height: 34px; font-size: 15px; border-radius: 9px;
    }}
    #btnMenu {{ position: relative; }}
    #btnMenu.has-update::after {{
      content: ""; position: absolute; top: 4px; right: 6px;
      width: 8px; height: 8px; border-radius: 50%;
      background: var(--ok); box-shadow: 0 0 0 2px var(--surface);
    }}
    #updateBanner {{
      display: none; align-items: center; justify-content: space-between; gap: 8px;
      background: linear-gradient(90deg, #1D4ED8, #2563EB);
      padding: 7px 10px; border-bottom: 1px solid #3B82F6; flex-shrink: 0; z-index: 19;
    }}
    #updateBannerText {{
      font-size: 12.5px; font-weight: 700; color: #fff; flex: 1; min-width: 0;
    }}
    #btnBannerUpdate {{
      height: 28px; padding: 0 10px; font-size: 12px; background: #10B981;
      color: #fff; border-radius: 8px; flex-shrink: 0;
    }}
    #btnBannerDismiss {{
      width: 26px; height: 26px; font-size: 12px;
      background: rgba(255, 255, 255, 0.18); color: #fff; border-radius: 8px; flex-shrink: 0;
    }}

    /* Main area */
    .stage {{
      position: relative; flex: 1; min-height: 0; overflow: hidden; background: #020617;
      display: flex; align-items: center; justify-content: center;
    }}
    #singleView {{
      position: relative; width: 100%; height: 100%;
      display: flex; align-items: center; justify-content: center;
      touch-action: none; user-select: none; overflow: hidden;
    }}
    #singleView.fit-width {{
      overflow-y: auto; align-items: flex-start; touch-action: pan-y;
    }}
    #liveImg {{
      max-width: 100%; max-height: 100%; width: 100%; height: 100%;
      object-fit: contain; display: block; background: #020617;
      pointer-events: auto;
    }}
    #singleView.fit-width #liveImg {{
      width: 100%; height: auto; max-height: none; object-fit: unset;
    }}
    .placeholder {{
      position: absolute; inset: 0; display: flex; flex-direction: column;
      align-items: center; justify-content: center; padding: 24px;
      text-align: center; color: var(--muted); gap: 8px; pointer-events: none;
    }}
    .ripple {{
      position: absolute; width: 36px; height: 36px; margin-left: -18px; margin-top: -18px;
      border-radius: 50%; border: 3px solid var(--primary-light);
      background: rgba(59, 130, 246, 0.25); pointer-events: none;
      animation: rip 0.45s ease-out forwards;
    }}
    @keyframes rip {{
      from {{ transform: scale(0.4); opacity: 1; }}
      to {{ transform: scale(1.6); opacity: 0; }}
    }}
    .scroll-fab {{
      position: absolute; right: 10px; bottom: 14px; display: flex; flex-direction: column; gap: 8px;
      z-index: 15;
    }}
    .scroll-fab button {{
      width: 40px; height: 40px; border-radius: 50%;
      background: rgba(15, 23, 42, 0.85); border: 1px solid #475569;
      font-size: 16px; box-shadow: 0 2px 8px rgba(0,0,0,0.45);
    }}

    /* Persistent Thumb-Zone Batch Action Dock */
    .batch-dock {{
      background: #0F172A; border-top: 1px solid #1E293B;
      padding: 6px 8px; display: flex; align-items: stretch; gap: 6px;
      flex-shrink: 0; z-index: 18;
    }}
    .batch-btn {{
      min-height: 46px; padding: 5px 8px; border-radius: 12px;
      display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 1px;
      border: 1px solid #334155; background: #1E293B; color: var(--text);
      line-height: 1.15; text-align: center;
    }}
    .batch-btn .batch-main {{
      font-size: 13px; font-weight: 700; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; max-width: 100%;
    }}
    .batch-btn .batch-sub {{
      font-size: 10.5px; font-weight: 600; opacity: 0.88; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis; max-width: 100%;
    }}
    .batch-btn.batch-courses {{
      flex: 1; background: linear-gradient(135deg, #1E3A8A, #312E81);
      border-color: #6366F1; color: #fff;
    }}
    .batch-btn.batch-courses.is-empty {{
      background: #1E293B; border-color: #334155; color: #CBD5E1;
    }}
    .batch-btn.batch-prev {{
      flex: 0 0 48px; min-width: 44px; padding: 5px 4px;
    }}
    .batch-btn.batch-next {{
      flex: 1.25;
    }}
    .batch-btn.is-locked {{
      background: #1E293B; border-color: #334155; color: #94A3B8;
    }}
    .batch-btn.ready {{
      background: linear-gradient(135deg, #0284C7, #2563EB);
      border-color: #38BDF8; color: #fff;
    }}
    .batch-btn.done {{
      background: linear-gradient(135deg, #15803D, #16A34A);
      border-color: #4ADE80; color: #fff;
      animation: pulseReady 1.8s ease-in-out infinite;
    }}
    @keyframes pulseReady {{
      0%, 100% {{ box-shadow: 0 0 0 0 rgba(74, 222, 128, 0.35); }}
      50% {{ box-shadow: 0 0 0 5px rgba(74, 222, 128, 0); }}
    }}
    @media (max-width: 360px) {{
      .batch-dock {{ padding: 5px 6px; gap: 4px; }}
      .batch-btn {{ padding: 4px 6px; }}
      .batch-btn .batch-main {{ font-size: 11px; }}
      .batch-btn .batch-sub {{ font-size: 9.5px; }}
      .batch-btn.batch-prev {{ flex: 0 0 40px; min-width: 40px; }}
    }}

    /* Grid View */
    #gridView {{
      display: none; width: 100%; height: 100%; overflow-y: auto;
      padding: 8px; grid-template-columns: repeat(2, 1fr); gap: 8px; align-content: start;
    }}
    .grid-card {{
      position: relative; background: var(--surface); border: 2px solid #1E293B; border-radius: 12px;
      overflow: hidden; display: flex; flex-direction: column; cursor: pointer;
    }}
    .grid-card.active {{ border-color: var(--primary-light); }}
    .grid-card.attn {{ border-color: var(--warn); }}
    .grid-thumb-wrap {{
      position: relative; width: 100%; aspect-ratio: 16 / 10; background: #020617;
    }}
    .grid-thumb {{
      width: 100%; height: 100%; object-fit: cover; display: block;
    }}
    .grid-idle-badge {{
      position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
      padding: 8px; text-align: center; font-size: 11.5px; color: var(--muted);
      background: rgba(2, 6, 23, 0.72);
    }}
    .grid-meta {{
      padding: 6px 8px; display: flex; align-items: center; gap: 5px;
      font-size: 12px; font-weight: 600;
    }}
    .grid-meta .name {{ flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .grid-meta .elapsed {{ font-size: 11px; color: var(--muted); flex-shrink: 0; font-family: ui-monospace, monospace; }}
    .grid-card.attn .grid-meta .elapsed {{ color: #FDE68A; }}

    /* Timer View */
    #timerView {{
      display: none; width: 100%; height: 100%; overflow-y: auto;
      padding: 10px; flex-direction: column; gap: 10px;
    }}
    .timer-toolbar {{
      background: var(--surface); border: 1px solid #1E293B; border-radius: 12px;
      padding: 10px; display: flex; flex-direction: column; gap: 8px; flex-shrink: 0;
    }}
    .rem-row {{
      display: grid; grid-template-columns: repeat(5, 1fr); gap: 6px;
    }}
    .rem-row button {{ height: 32px; font-size: 12.5px; }}
    .timer-list {{ display: flex; flex-direction: column; gap: 8px; }}
    .timer-card {{
      background: var(--surface); border: 2px solid #1E293B; border-radius: 12px;
      padding: 10px 12px; display: flex; flex-direction: column; gap: 6px; cursor: pointer;
    }}
    .timer-card.active {{ border-color: var(--primary-light); background: rgba(30, 58, 138, 0.35); }}
    .timer-card.attn {{ border-color: var(--warn); }}
    .timer-card.done {{ border-color: var(--ok); }}
    .timer-card.paused {{ border-color: #FB923C; }}
    .timer-top {{
      display: flex; align-items: center; gap: 8px;
    }}
    .timer-name {{
      flex: 1; font-size: 14px; font-weight: 700; white-space: nowrap;
      overflow: hidden; text-overflow: ellipsis;
    }}
    .timer-mmss {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
      font-size: 18px; font-weight: 800; color: #93C5FD; flex-shrink: 0;
    }}
    .timer-card.attn .timer-mmss {{ color: #FDE047; }}
    .timer-card.done .timer-mmss {{ color: #4ADE80; }}
    .timer-card.paused .timer-mmss {{ color: #FB923C; }}
    .timer-card.idle .timer-mmss {{ color: var(--muted); }}
    .timer-sub {{
      display: flex; align-items: center; gap: 8px; font-size: 12px; color: var(--muted);
    }}
    .timer-page {{ flex: 1; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }}
    .timer-reset-btn {{
      height: 28px; padding: 0 10px; font-size: 12.5px; border-radius: 8px; flex-shrink: 0;
    }}
    .timer-next-btn {{
      height: 28px; padding: 0 10px; font-size: 12.5px; border-radius: 8px; flex-shrink: 0;
      background: #1E293B; color: var(--muted); border: 1px solid #334155;
    }}
    .timer-next-btn.ready {{
      background: var(--primary); color: #fff; border-color: var(--primary-light);
    }}
    .timer-next-btn.done {{
      background: #16A34A; color: #fff; border-color: #4ADE80;
    }}
    .timer-next-btn.is-locked {{
      background: #1E293B; color: #94A3B8; border-color: #334155;
    }}
    .timer-next-btn:disabled {{
      opacity: 0.45; cursor: not-allowed;
    }}
    .timer-courses-btn {{
      height: 28px; padding: 0 8px; font-size: 13px; border-radius: 8px; flex-shrink: 0;
    }}
    .prog-track {{
      width: 100%; height: 5px; border-radius: 3px; background: #020617; overflow: hidden;
    }}
    .prog-fill {{
      height: 100%; width: 0%; background: var(--primary-light); transition: width 0.3s;
    }}
    .timer-card.attn .prog-fill {{ background: var(--warn); }}
    .timer-card.done .prog-fill {{ background: var(--ok); }}
    .timer-card.paused .prog-fill {{ background: #FB923C; }}

    /* Keyboard drawer */
    #kbdBar {{
      display: none; background: var(--surface); border-top: 1px solid var(--border);
      padding: 6px 8px; gap: 6px; align-items: center; flex-shrink: 0;
    }}
    #kbdInput {{
      flex: 1; min-width: 0; height: 36px; border-radius: 9px;
      border: 1px solid var(--border); background: #020617; color: var(--text);
      padding: 0 10px; font-size: 15px;
    }}
    #kbdBar button {{ height: 36px; padding: 0 10px; font-size: 13px; flex-shrink: 0; }}
    #kbdSend {{ background: var(--primary); color: #fff; }}

    /* Bottom switcher */
    .bottombar {{
      background: var(--surface); border-top: 1px solid #1E293B;
      padding: 6px 8px; display: flex; align-items: center; gap: 5px;
      flex-shrink: 0;
    }}
    .cycle-btn {{
      width: 34px; height: 36px; flex-shrink: 0; font-size: 15px;
    }}
    .pill-scroll {{
      flex: 1; display: flex; gap: 6px; overflow-x: auto; padding-bottom: 1px;
      scrollbar-width: none;
    }}
    .pill-scroll::-webkit-scrollbar {{ display: none; }}
    .acc-pill {{
      flex-shrink: 0; height: 36px; padding: 0 11px; border-radius: 18px;
      background: var(--surface-2); color: var(--muted); font-size: 12.5px;
      font-weight: 600; gap: 6px; border: 1px solid transparent;
    }}
    .acc-pill.active {{
      background: rgba(37, 99, 235, 0.25); color: #fff; border-color: var(--primary-light);
    }}
    .acc-pill.attn:not(.active) {{
      border-color: var(--warn); color: #FDE68A; background: rgba(180, 83, 9, 0.25);
    }}
    .acc-pill.done:not(.active) {{
      border-color: var(--ok); color: #BBF7D0; background: rgba(21, 128, 61, 0.35);
    }}

    /* Menu & Courses sheets */
    #menuModal, #coursesModal {{
      display: none; position: fixed; inset: 0; background: rgba(2, 6, 23, 0.7);
      z-index: 50; align-items: flex-end; justify-content: center;
    }}
    .course-list {{
      display: flex; flex-direction: column; gap: 6px; max-height: 44vh; overflow-y: auto;
    }}
    .course-scope-seg {{
      display: grid; grid-template-columns: 1fr 1fr; gap: 4px;
      background: #020617; padding: 3px; border-radius: 12px; border: 1px solid #1E293B;
    }}
    .course-scope-seg button {{
      height: 36px; font-size: 12.5px; border-radius: 9px; background: transparent; color: var(--muted);
      padding: 0 8px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis;
    }}
    .course-scope-seg button.active {{
      background: var(--primary); color: #fff;
    }}
    .course-group {{
      display: flex; flex-direction: column; gap: 4px;
    }}
    .course-row {{
      display: flex; align-items: stretch; gap: 6px;
    }}
    .course-item {{
      flex: 1; min-width: 0; min-height: 48px; justify-content: space-between; text-align: left; padding: 10px 12px;
      border-radius: 10px; background: #020617; border: 1px solid #1E293B;
      color: var(--text); font-size: 13px; gap: 8px;
    }}
    .course-item.current {{
      border-color: var(--ok); background: rgba(21, 128, 61, 0.28); color: #DCFCE7;
    }}
    .course-expand-btn {{
      flex-shrink: 0; min-width: 68px; min-height: 48px; padding: 0 9px;
      border-radius: 10px; background: #0F172A; border: 1px solid #1E293B;
      color: #93C5FD; font-size: 11.5px; font-weight: 600; white-space: nowrap;
    }}
    .course-expand-btn.open {{
      background: #1E3A8A; border-color: #3B82F6; color: #fff;
    }}
    .lesson-sublist {{
      margin: 2px 0 6px 12px; padding-left: 10px; border-left: 2px solid #1E293B;
      display: flex; flex-direction: column; gap: 4px;
    }}
    .lesson-subitem {{
      width: 100%; min-height: 38px; padding: 7px 10px; border-radius: 8px;
      background: #0B1222; border: 1px solid #1E293B; color: var(--text);
      font-size: 12px; display: flex; justify-content: space-between; align-items: center;
      text-align: left; gap: 8px;
    }}
    .lesson-subitem.current {{
      border-color: var(--ok); background: rgba(21, 128, 61, 0.28); color: #DCFCE7;
    }}
    .lesson-sub-title {{
      flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis;
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; line-height: 1.3;
    }}
    .lesson-badge {{
      flex-shrink: 0; font-size: 10.5px; padding: 2px 6px; border-radius: 999px;
      background: rgba(59, 130, 246, 0.22); color: #93C5FD; font-weight: 600; white-space: nowrap;
    }}
    .lesson-badge.done {{
      background: rgba(22, 163, 74, 0.25); color: #86EFAC;
    }}
    .lesson-overview-btn {{
      width: 100%; min-height: 34px; padding: 6px 10px; border-radius: 8px;
      background: transparent; border: 1px dashed #334155; color: var(--muted);
      font-size: 11.5px; justify-content: flex-start; text-align: left;
    }}
    .course-main {{
      flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; text-align: left;
    }}
    .course-title {{
      display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical;
      overflow: hidden; line-height: 1.3; text-align: left;
    }}
    .course-sub {{
      font-size: 11px; color: var(--muted); font-weight: 500;
    }}
    .course-pct {{
      flex-shrink: 0; font-size: 11.5px; color: #93C5FD; font-family: ui-monospace, monospace;
    }}
    .course-item.current .course-pct {{ color: #86EFAC; }}
    .sheet {{
      width: 100%; max-width: 480px; background: var(--surface);
      border-top-left-radius: 18px; border-top-right-radius: 18px;
      border: 1px solid var(--border); padding: 14px 16px calc(18px + var(--safe-bot));
      display: flex; flex-direction: column; gap: 10px; max-height: 85vh; overflow-y: auto;
    }}
    .sheet h3 {{ margin: 0; font-size: 15px; }}
    .layout-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 8px; }}
    .layout-grid button {{ height: 36px; }}
    .guide {{
      background: #020617; border-radius: 10px; padding: 10px 12px;
      font-size: 12.5px; line-height: 1.5; color: var(--muted);
    }}
    #btnUpdateApp {{
      flex: 1; height: 38px; background: var(--primary); color: #fff;
    }}
    .version-meta {{
      font-size: 11.5px; color: var(--muted); text-align: center;
    }}
    .toast {{
      position: fixed; left: 50%; top: 96px; transform: translateX(-50%);
      background: rgba(15, 23, 42, 0.94); border: 1px solid var(--border);
      color: var(--text); padding: 7px 14px; border-radius: 20px;
      font-size: 12.5px; z-index: 60; display: none; pointer-events: none;
    }}
  </style>
</head>
<body>
  <div class="topbar">
    <div class="row">
      <div class="title-wrap">
        <span id="activeDot" class="dot"></span>
        <span id="activeTitle" class="acc-title">Đang kết nối...</span>
        <span id="activeClock" class="clock-badge">--:--</span>
      </div>
      <div class="seg">
        <button id="modeSingle" class="active" type="button">Học</button>
        <button id="modeGrid" type="button">Lưới</button>
        <button id="modeTimer" type="button">⏱ Giờ</button>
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

  <div id="updateBanner">
    <span id="updateBannerText">✨ Có bản cập nhật mới cho app điện thoại</span>
    <button id="btnBannerUpdate" type="button">Cập nhật ngay</button>
    <button id="btnBannerDismiss" type="button" aria-label="Đóng thông báo">✕</button>
  </div>

  <div class="stage">
    <div id="singleView">
      <img id="liveImg" alt="Màn hình tài khoản" draggable="false" />
      <div id="placeholder" class="placeholder">
        <div id="phText">Đang tải màn hình từ máy tính...</div>
        <div style="font-size:12px;">Chạm trực tiếp vào màn hình để bấm. Vuốt dọc hoặc dùng nút ▲/▼ để cuộn.</div>
      </div>
      <div class="scroll-fab">
        <button id="btnScrollUp" type="button" aria-label="Cuộn lên">▲</button>
        <button id="btnScrollDown" type="button" aria-label="Cuộn xuống">▼</button>
      </div>
    </div>
    <div id="gridView"></div>
    <div id="timerView">
      <div class="timer-toolbar">
        <div class="row" style="justify-content:space-between;">
          <span style="font-size:13px;font-weight:700;">⏱ Giờ bài học (đếm ngược)</span>
          <span style="font-size:11.5px;color:var(--muted);">Đồng bộ trực tiếp từ bài đang chạy về 00:00</span>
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
          <button id="btnTimerCoursesAll" type="button" style="flex:1;height:38px;font-size:13px;background:linear-gradient(135deg,#1E3A8A,#312E81);border:1px solid #6366F1;color:#fff;">📚 Môn tất cả</button>
          <button id="btnTimerSwitchAll" type="button" class="timer-next-btn is-locked" style="flex:1.25;height:38px;font-size:13px;">⏭ Chuyển bài tất cả</button>
        </div>
      </div>
      <div id="timerList" class="timer-list"></div>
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
    <button id="btnLongest" class="cycle-btn" type="button" title="Nhảy tới bài đã hết giờ, tạm dừng, hoặc sắp xong nhất">⏱</button>
    <div id="pillList" class="pill-scroll"></div>
    <button id="btnNext" class="cycle-btn" type="button" aria-label="Tài khoản sau">▶</button>
  </div>

  <div id="menuModal">
    <div class="sheet">
      <div class="row" style="justify-content:space-between;">
        <h3>Tùy chọn nhanh &amp; Bố cục PC</h3>
        <button id="btnCloseMenu" type="button" style="width:32px;height:32px;">✕</button>
      </div>
      <div>
        <div style="font-size:12px;color:var(--muted);margin-bottom:6px;">Bố cục chia lưới trên máy tính:</div>
        <div class="layout-grid">
          <button data-layout="1x1" type="button">1×1</button>
          <button data-layout="focus" type="button">1+N</button>
          <button data-layout="2x1" type="button">2×1</button>
          <button data-layout="2x2" type="button">2×2</button>
          <button data-layout="3x2" type="button">3×2</button>
          <button data-layout="4x2" type="button">4×2</button>
          <button data-layout="3x3" type="button">3×3</button>
        </div>
      </div>
      <div class="row">
        <button id="btnZoomOut" type="button" style="flex:1;height:36px;">Zoom −</button>
        <button id="btnZoomIn" type="button" style="flex:1;height:36px;">Zoom +</button>
        <button id="btnResetTimer" type="button" style="flex:1.2;height:36px;">↻ Đồng bộ giờ</button>
      </div>
      <div class="row">
        <button id="btnPreloadAll" type="button" style="flex:1;height:36px;">⚡ Mở tất cả</button>
        <button id="btnMuteAll" type="button" style="flex:1;height:36px;">🔇 Tắt hết</button>
        <button id="btnSolo" type="button" style="flex:1;height:36px;">🔊 Chỉ TK này</button>
      </div>
      <div class="row">
        <button id="btnUpdateApp" type="button">🔄 Cập nhật app điện thoại</button>
      </div>
      <div id="appVersionMeta" class="version-meta">Phiên bản app ĐT: <code>{js_version}</code></div>
      <div class="guide">
        <b>Thêm biểu tượng ra Màn hình chính điện thoại:</b><br/>
        • <b>iPhone (Safari):</b> Bấm nút <b>Chia sẻ</b> → chọn <b>Thêm vào Màn hình chính</b>.<br/>
        • <b>Android (Chrome):</b> Bấm <b>⋮</b> góc phải → chọn <b>Thêm vào màn hình chính</b> / <b>Cài đặt ứng dụng</b>.<br/>
        <span style="display:block;margin-top:4px;font-size:11.5px;">Mã bảo mật lưu cố định trong <code>data/config.json</code>. Bấm <b>🔍</b> để chuyển giữa vừa khung và phóng ngang.</span>
      </div>
    </div>
  </div>

  <div id="coursesModal">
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

  <div id="toast" class="toast"></div>

  <script>
    (() => {{
      const TOKEN = "{js_token}";
      const CLIENT_VERSION = "{js_version}";
      const COURSES_URL = "https://hoclythuyetlaixe.eco-tek.com.vn/slides/all?my=1";
      let courseTargetAccId = "";
      let coursesApplyAll = false;
      let lessonSwitchBusy = false;
      let expandedCoursePaths = new Set();
      let loadingCourseLessons = new Set();
      let state = {{ accounts: [], active_account_id: "", layout_mode: "1x1", reminder_minutes: 5, auto_sort_by_timer: true, ui_version: CLIENT_VERSION }};
      let stateFetchedAt = Date.now();
      let viewMode = "single"; // single | grid | timer
      let fitMode = "contain"; // contain | width
      let loopTimer = null;
      let fetchingFrame = false;
      let activeUntil = 0;
      let refreshPending = false;
      let scrollInFlight = false;
      let pendingScrollDy = 0;
      let pendingScrollCoord = {{ nx: 0.5, ny: 0.5 }};
      let scrollFlushTimer = null;
      let lastScrollSentAt = 0;
      let lastBlobUrl = null;
      let gridBlobUrls = {{}};
      let kbdOpen = false;
      let touchInfo = null;
      let bannerDismissedFor = "";
      let updatingApp = false;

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
      const elTimerList = document.getElementById("timerList");
      const elImg = document.getElementById("liveImg");
      const elPh = document.getElementById("placeholder");
      const elPhText = document.getElementById("phText");
      const elPills = document.getElementById("pillList");
      const elKbdBar = document.getElementById("kbdBar");
      const elKbdInput = document.getElementById("kbdInput");
      const elMenu = document.getElementById("menuModal");
      const elCoursesModal = document.getElementById("coursesModal");
      const elCoursesModalTitle = document.getElementById("coursesModalTitle");
      const elBtnCourseScopeAll = document.getElementById("btnCourseScopeAll");
      const elBtnCourseScopeSingle = document.getElementById("btnCourseScopeSingle");
      const elCoursesScopeHint = document.getElementById("coursesScopeHint");
      const elCoursesQuickOpenWrap = document.getElementById("coursesQuickOpenWrap");
      const elCourseListBox = document.getElementById("courseListBox");
      const elChkCoursesAll = document.getElementById("chkCoursesApplyAll");
      const elBtnMenu = document.getElementById("btnMenu");
      const elUpdateBanner = document.getElementById("updateBanner");
      const elBtnBannerUpdate = document.getElementById("btnBannerUpdate");
      const elBtnBannerDismiss = document.getElementById("btnBannerDismiss");
      const elBtnUpdateApp = document.getElementById("btnUpdateApp");
      const elAppVersionMeta = document.getElementById("appVersionMeta");
      const elToast = document.getElementById("toast");

      function showToast(msg) {{
        elToast.textContent = msg;
        elToast.style.display = "block";
        clearTimeout(showToast._t);
        showToast._t = setTimeout(() => {{ elToast.style.display = "none"; }}, 2000);
      }}

      function authHeaders(extra = {{}}) {{
        return Object.assign({{ "X-Auth-Token": TOKEN }}, extra);
      }}

      function liveRemainingSec(acc) {{
        if (!acc || !acc.initialized || !acc.has_lesson_timer || acc.remaining_sec == null) return null;
        if (acc.timer_finished) return 0;
        if (acc.timer_paused) return Math.max(0, Math.floor(acc.remaining_sec));
        const drift = Math.max(0, Math.floor((Date.now() - stateFetchedAt) / 1000));
        return Math.max(0, Math.floor(acc.remaining_sec - drift));
      }}

      function isTimerFinished(acc) {{
        const rem = liveRemainingSec(acc);
        return !!(acc && acc.initialized && acc.has_lesson_timer && (acc.timer_finished || (rem !== null && rem <= 0 && !acc.timer_paused)));
      }}

      function formatMmSs(acc) {{
        const sec = liveRemainingSec(acc);
        if (sec === null) return "--:--";
        const h = Math.floor(sec / 3600);
        const m = Math.floor((sec % 3600) / 60);
        const s = sec % 60;
        const pad = n => String(n).padStart(2, "0");
        const txt = h > 0 ? `${{h}}:${{pad(m)}}:${{pad(s)}}` : `${{pad(m)}}:${{pad(s)}}`;
        return acc && acc.timer_paused ? `⏸ ${{txt}}` : txt;
      }}

      function isNeedsAttn(acc) {{
        if (!acc || !acc.initialized || !acc.has_lesson_timer) return false;
        if (isTimerFinished(acc) || acc.timer_paused) return true;
        const remMin = Number(state.reminder_minutes || 0);
        const rem = liveRemainingSec(acc);
        return !!(remMin > 0 && rem !== null && rem <= remMin * 60);
      }}

      function progressPct(acc) {{
        if (!acc || !acc.initialized || !acc.has_lesson_timer) return 0;
        if (isTimerFinished(acc)) return 100;
        const tot = Number(acc.total_sec || 0);
        const rem = liveRemainingSec(acc);
        if (tot <= 0 || rem === null) return Number(acc.progress_pct || 0);
        return Math.min(100, Math.max(0, Math.round((1 - rem / tot) * 100)));
      }}

      function markActive(ms = 1400) {{
        activeUntil = Math.max(activeUntil, Date.now() + ms);
      }}

      function requestImmediateRefresh() {{
        markActive(1500);
        if (viewMode === "single" && !document.hidden) {{
          if (fetchingFrame) refreshPending = true;
          else refreshSingleNow();
        }}
      }}

      async function apiPost(path, body) {{
        try {{
          const res = await fetch(path, {{
            method: "POST",
            credentials: "same-origin",
            headers: authHeaders({{ "Content-Type": "application/json" }}),
            body: JSON.stringify(body || {{}})
          }});
          if (!res.ok) {{
            showToast("Lỗi thao tác (" + res.status + ")");
            return null;
          }}
          const data = await res.json();
          if (viewMode === "single" && path !== "/api/scroll") {{
            setTimeout(requestImmediateRefresh, 55);
          }}
          return data;
        }} catch (e) {{
          showToast("Mất kết nối tới máy tính");
          return null;
        }}
      }}

      async function loadState() {{
        try {{
          const res = await fetch("/api/state", {{
            credentials: "same-origin",
            headers: authHeaders(),
            cache: "no-store"
          }});
          if (res.status === 401) {{
            elTitle.textContent = "Sai mã bảo mật";
            elPh.style.display = "flex";
            elPhText.textContent = "Link truy cập hết hạn hoặc sai mã. Hãy quét lại mã QR trên máy tính.";
            return;
          }}
          if (!res.ok) return;
          state = await res.json();
          stateFetchedAt = Date.now();
          syncUpdateNotice(state.ui_version);
          renderUI();
        }} catch (e) {{
          elTitle.textContent = "Chưa kết nối PC";
        }}
      }}

      function syncLessonNavButtons(acc) {{
        const openAccs = Array.isArray(state.accounts) ? state.accounts.filter(a => a.initialized) : [];
        const openCount = openAccs.length;
        const readyPrev = openAccs.filter(a => a.can_prev_lesson).length;
        const readyNextAccs = openAccs.filter(a => a.can_next_lesson);
        const readyNext = readyNextAccs.length;
        const doneReadyNext = readyNextAccs.filter(a => isTimerFinished(a)).length;
        const hasAnyNext = openAccs.some(a => a.has_next_lesson);
        const canPrev = readyPrev > 0;
        const canNext = readyNext > 0;
        const fin = doneReadyNext > 0;

        if (elBtnCoursesAll && elCoursesAllSub) {{
          elBtnCoursesAll.classList.toggle("is-empty", openCount === 0);
          const uniqueCrs = collectUniqueCourses(acc);
          if (openCount === 0) {{
            elCoursesAllSub.textContent = "Chưa mở tab nào";
          }} else if (uniqueCrs.length > 0) {{
            elCoursesAllSub.textContent = openCount + " tab • " + uniqueCrs.length + " môn";
          }} else {{
            elCoursesAllSub.textContent = openCount + " tab đang mở";
          }}
        }}

        elBtnLessonPrev.classList.toggle("ready", canPrev);
        elBtnLessonPrev.classList.toggle("is-locked", !canPrev);
        elBtnLessonPrev.setAttribute("aria-disabled", canPrev ? "false" : "true");
        if (elLessonPrevSub) {{
          elLessonPrevSub.textContent = canPrev ? (readyPrev + "/" + openCount) : "Trước";
        }}
        elBtnLessonPrev.title = canPrev
          ? ("Chuyển bài trước cho TẤT CẢ TK đang mở (" + readyPrev + "/" + openCount + " sẵn sàng)")
          : "Chuyển bài trước cho tất cả các tab";

        elBtnLessonNext.classList.toggle("done", canNext && fin);
        elBtnLessonNext.classList.toggle("ready", canNext && !fin);
        elBtnLessonNext.classList.toggle("is-locked", !canNext);
        elBtnLessonNext.setAttribute("aria-disabled", canNext ? "false" : "true");
        if (elLessonNextMain) {{
          elLessonNextMain.textContent = lessonSwitchBusy ? "⏳ Đang chuyển..." : "⏭ Chuyển bài tất cả";
        }}
        if (elLessonNextSub) {{
          if (openCount === 0) {{
            elLessonNextSub.textContent = "Chưa mở tab nào";
          }} else if (canNext && fin) {{
            elLessonNextSub.textContent = readyNext + "/" + openCount + " sẵn sàng ✓";
          }} else if (canNext) {{
            elLessonNextSub.textContent = readyNext + "/" + openCount + " tab sẵn sàng";
          }} else if (hasAnyNext) {{
            elLessonNextSub.textContent = "0/" + openCount + " • Đang đếm giờ";
          }} else {{
            elLessonNextSub.textContent = openCount + " tab • Chưa vào bài";
          }}
        }}
        elBtnLessonNext.title = canNext
          ? ("Chuyển bài tiếp cho TẤT CẢ TK đang mở (" + readyNext + "/" + openCount + " sẵn sàng)")
          : (hasAnyNext ? "Các tab đang đếm giờ (bấm để kiểm tra lại)" : "Chuyển bài tiếp cho tất cả các tab");

        if (elBtnTimerSwitchAll) {{
          elBtnTimerSwitchAll.classList.toggle("done", canNext && fin);
          elBtnTimerSwitchAll.classList.toggle("ready", canNext && !fin);
          elBtnTimerSwitchAll.classList.toggle("is-locked", !canNext);
          elBtnTimerSwitchAll.setAttribute("aria-disabled", canNext ? "false" : "true");
          elBtnTimerSwitchAll.textContent = canNext
            ? ("⏭ Chuyển bài tất cả (" + readyNext + "/" + openCount + ")")
            : ("⏭ Chuyển bài tất cả" + (openCount > 0 ? " (0/" + openCount + ")" : ""));
        }}
      }}

      async function triggerLessonSwitch(accId, direction, applyAll = true) {{
        const sendAll = !!applyAll || !accId || accId === "all";
        if (!sendAll && !accId) return;
        const openCount = Array.isArray(state.accounts) ? state.accounts.filter(a => a.initialized).length : 0;
        if (sendAll && openCount === 0) {{
          showToast("Chưa có tab nào đang mở — bấm ⚡ Mở tất cả");
          return;
        }}
        if (lessonSwitchBusy) return;
        lessonSwitchBusy = true;
        syncLessonNavButtons(activeAccount());
        markActive(1500);
        try {{
          const res = await apiPost("/api/lesson_switch", {{
            account_id: sendAll ? "all" : accId,
            direction,
            apply_all: sendAll
          }});
          if (!res) return;
          if (res.clicked) {{
            if (res.apply_all) {{
              const cnt = Number(res.switched_count || 0);
              const tot = Number(res.open_count || cnt);
              showToast((direction === "prev" ? "✅ Đã chuyển bài trước cho " : "✅ Đã chuyển bài tiếp cho ") + cnt + "/" + tot + " tab đang mở");
            }} else {{
              showToast(direction === "prev" ? "✅ Đã chuyển về bài trước" : "✅ Đã chuyển bài tiếp theo");
            }}
            requestImmediateRefresh();
            setTimeout(loadState, 350);
          }} else {{
            const tot = Number(res.open_count || openCount);
            const reasonMap = {{
              no_open_accounts: "Chưa có tab nào đang mở — bấm ⚡ Mở tất cả",
              disabled: res.apply_all ? ("⏳ Chưa tab nào hết giờ (0/" + tot + " tab mở khóa nút chuyển bài)") : "Nút chuyển bài đang khóa (chờ hết giờ)",
              not_found: res.apply_all ? "Chưa phát hiện nút chuyển bài trên các tab đang mở" : "Không tìm thấy nút chuyển bài trên trang",
              hidden: "Nút chuyển bài đang ẩn trên trang",
              not_initialized: "Tài khoản chưa mở trình duyệt",
              busy: "Đang xử lý thao tác chuyển bài"
            }};
            showToast(reasonMap[res.reason] || ("Chưa chuyển được bài (" + (res.reason || "lỗi") + ")"));
            setTimeout(loadState, 250);
          }}
        }} finally {{
          lessonSwitchBusy = false;
          syncLessonNavButtons(activeAccount());
        }}
      }}

      function accountById(accId) {{
        return state.accounts.find(a => a.id === accId) || null;
      }}

      function canonicalCoursePath(rawUrl) {{
        try {{
          return new URL(String(rawUrl || ""), window.location.origin).pathname.replace(/\\/+$/, "").toLowerCase();
        }} catch (_e) {{
          return String(rawUrl || "").trim().toLowerCase();
        }}
      }}

      function collectUniqueCourses(preferAcc) {{
        const list = [];
        const byPath = new Map();
        const ordered = [];
        if (preferAcc) ordered.push(preferAcc);
        for (const a of (state.accounts || [])) {{
          if (!preferAcc || a.id !== preferAcc.id) ordered.push(a);
        }}
        for (const a of ordered) {{
          for (const c of (Array.isArray(a.courses) ? a.courses : [])) {{
            const p = canonicalCoursePath(c.url);
            if (!p) continue;
            const existing = byPath.get(p);
            if (!existing) {{
              const entry = Object.assign({{}}, c, {{
                lessons: Array.isArray(c.lessons) ? c.lessons.slice() : [],
                first_lesson_url: c.first_lesson_url || "",
                activeCount: 0
              }});
              byPath.set(p, entry);
              list.push(entry);
            }} else if ((!existing.lessons || !existing.lessons.length) && Array.isArray(c.lessons) && c.lessons.length) {{
              existing.lessons = c.lessons.slice();
              existing.first_lesson_url = c.first_lesson_url || (c.lessons[0] ? c.lessons[0].url : "");
            }}
          }}
        }}
        for (const a of (state.accounts || [])) {{
          if (!a.initialized) continue;
          const curP = canonicalCoursePath(a.current_course_url);
          if (curP && byPath.has(curP)) {{
            byPath.get(curP).activeCount += 1;
          }}
        }}
        return list;
      }}

      function setCoursesScope(applyAll) {{
        coursesApplyAll = !!applyAll;
        if (elChkCoursesAll) elChkCoursesAll.checked = coursesApplyAll;
        renderCoursesModal();
      }}

      function renderCoursesModal() {{
        const acc = accountById(courseTargetAccId) || activeAccount();
        const openAccs = Array.isArray(state.accounts) ? state.accounts.filter(a => a.initialized) : [];
        const openCount = openAccs.length;

        if (elBtnCourseScopeAll && elBtnCourseScopeSingle) {{
          elBtnCourseScopeAll.classList.toggle("active", coursesApplyAll);
          elBtnCourseScopeSingle.classList.toggle("active", !coursesApplyAll);
          elBtnCourseScopeAll.textContent = "🌐 Tất cả tab (" + openCount + ")";
          elBtnCourseScopeSingle.textContent = acc ? ("👤 Chỉ #" + acc.index + " " + acc.name) : "👤 Chỉ tab này";
        }}
        elCoursesModalTitle.textContent = coursesApplyAll
          ? ("📚 Mở môn cho TẤT CẢ (" + openCount + " tab)")
          : (acc ? ("📚 Môn học — #" + acc.index + " " + acc.name) : "📚 Chọn môn học");
        if (elCoursesScopeHint) {{
          elCoursesScopeHint.textContent = coursesApplyAll
            ? (openCount > 0
              ? ("Chạm 1 môn để vào bài đầu tiên cho " + openCount + " tab đang mở • bấm «▾ Bài nhỏ» để chọn bài riêng.")
              : "Chưa có tab nào đang mở — bấm nút xanh bên dưới để mở tất cả tab trước.")
            : "Chạm môn để mặc định vào bài đầu tiên • bấm «▾ Bài nhỏ» để chọn bài cụ thể.";
        }}
        if (elCoursesQuickOpenWrap) {{
          elCoursesQuickOpenWrap.style.display = (coursesApplyAll && openCount === 0) ? "block" : "none";
        }}

        const renderCourseGroup = (c, opts) => {{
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
              <span class="course-title">${{opts.isCur ? "✓ " : ""}}${{escapeHtml(c.title)}}</span>
              ${{opts.subTxt ? `<span class="course-sub">${{escapeHtml(opts.subTxt)}}</span>` : ""}}
            </div>
            ${{opts.rightBadge ? `<span class="course-pct">${{escapeHtml(opts.rightBadge)}}</span>` : ""}}
          `;
          btn.onclick = () => selectCourse(targetId, c.url, c.title, opts.applyAll, true);
          row.appendChild(btn);

          const expBtn = document.createElement("button");
          expBtn.type = "button";
          expBtn.className = "course-expand-btn" + (isOpen ? " open" : "");
          expBtn.textContent = (isOpen ? "▴ " : "▾ ") + (lessons.length ? (lessons.length + " bài") : "Bài nhỏ");
          expBtn.onclick = async (ev) => {{
            ev.stopPropagation();
            if (!coursePath) return;
            if (expandedCoursePaths.has(coursePath)) {{
              expandedCoursePaths.delete(coursePath);
              renderCoursesModal();
              return;
            }}
            expandedCoursePaths.add(coursePath);
            renderCoursesModal();
            if (!lessons.length && !loadingCourseLessons.has(coursePath)) {{
              await loadCourseLessons(targetId, c.url);
            }}
          }};
          row.appendChild(expBtn);
          group.appendChild(row);

          if (isOpen) {{
            const subList = document.createElement("div");
            subList.className = "lesson-sublist";
            if (isLoadingLs) {{
              const ld = document.createElement("div");
              ld.className = "guide";
              ld.textContent = "⏳ Đang tải danh sách bài nhỏ...";
              subList.appendChild(ld);
            }} else if (lessons.length > 0) {{
              const curLsPath = (!opts.applyAll && opts.curLessonPath) ? opts.curLessonPath : "";
              lessons.forEach((ls, idx) => {{
                const lsPath = canonicalCoursePath(ls.url);
                const isCurLs = !!(curLsPath && lsPath && curLsPath === lsPath);
                const lsBtn = document.createElement("button");
                lsBtn.type = "button";
                lsBtn.className = "lesson-subitem" + (isCurLs ? " current" : "");
                let badgeHtml = "";
                if (ls.completed) {{
                  badgeHtml = `<span class="lesson-badge done">✓</span>`;
                }} else if (idx === 0) {{
                  badgeHtml = `<span class="lesson-badge">Mặc định</span>`;
                }}
                lsBtn.innerHTML = `
                  <span class="lesson-sub-title">${{isCurLs ? "✓ " : ""}}${{idx + 1}}. ${{escapeHtml(ls.title || ("Bài " + (idx + 1)))}}</span>
                  ${{badgeHtml}}
                `;
                lsBtn.onclick = () => selectCourse(targetId, ls.url, ls.title || c.title, opts.applyAll, false);
                subList.appendChild(lsBtn);
              }});
            }} else {{
              const emptyEl = document.createElement("div");
              emptyEl.className = "guide";
              emptyEl.textContent = "Chưa thấy bài nhỏ — chạm vào môn để tự vào bài đầu tiên hoặc bấm ↻ Tải lại môn.";
              subList.appendChild(emptyEl);
            }}

            const ovBtn = document.createElement("button");
            ovBtn.type = "button";
            ovBtn.className = "lesson-overview-btn";
            ovBtn.textContent = "📋 Mở trang tổng quan môn này";
            ovBtn.onclick = () => selectCourse(targetId, c.url, c.title, opts.applyAll, false);
            subList.appendChild(ovBtn);

            group.appendChild(subList);
          }}

          elCourseListBox.appendChild(group);
        }};

        elCourseListBox.innerHTML = "";
        if (coursesApplyAll) {{
          if (openCount === 0) {{
            elCourseListBox.innerHTML = `<div class="guide">Chưa có tab nào đang mở để nhận môn học. Hãy bấm <b>⚡ Mở sẵn tất cả tài khoản ngay</b> ở trên.</div>`;
            return;
          }}
          const courses = collectUniqueCourses(acc);
          if (!courses.length) {{
            const anyLoading = openAccs.some(a => a.courses_loading);
            const allLoggedOut = openAccs.every(a => a.courses_logged_in === false);
            const msg = allLoggedOut
              ? "🔒 Các tab đang mở chưa đăng nhập EcoTek."
              : (anyLoading
                ? "⏳ Đang tải danh sách môn học từ các tab..."
                : "Chưa tải được danh sách môn — bấm «↻ Tải lại môn» hoặc «📋 Trang danh sách môn».");
            elCourseListBox.innerHTML = `<div class="guide">${{msg}}</div>`;
            return;
          }}
          for (const c of courses) {{
            const lessons = Array.isArray(c.lessons) ? c.lessons : [];
            const baseSub = c.activeCount > 0
              ? ("Đang mở: " + c.activeCount + "/" + openCount + " tab")
              : ("▶ Mặc định vào bài 1 • " + openCount + " tab");
            const subTxt = lessons.length ? (baseSub + " • " + lessons.length + " bài") : baseSub;
            renderCourseGroup(c, {{
              applyAll: true,
              accId: "all",
              isCur: c.activeCount === openCount && openCount > 0,
              subTxt,
              rightBadge: "Bài 1 →",
              curLessonPath: ""
            }});
          }}
          return;
        }}

        if (!acc) {{
          elCourseListBox.innerHTML = `<div class="guide">Chưa có tài khoản nào.</div>`;
          return;
        }}
        if (acc.courses_logged_in === false) {{
          elCourseListBox.innerHTML = `<div class="guide">🔒 Hãy đăng nhập EcoTek trên tài khoản này để xem danh sách môn học.</div>`;
          return;
        }}
        const courses = Array.isArray(acc.courses) ? acc.courses : [];
        if (!courses.length) {{
          const msg = acc.courses_loading
            ? "⏳ Đang tải danh sách môn học từ EcoTek..."
            : "Chưa tải được danh sách môn — bấm «↻ Tải lại môn» hoặc «📋 Trang danh sách môn».";
          elCourseListBox.innerHTML = `<div class="guide">${{msg}}</div>`;
          return;
        }}
        const curPath = canonicalCoursePath(acc.current_course_url);
        const curLessonPath = canonicalCoursePath(acc.current_lesson_url);
        for (const c of courses) {{
          const isCur = !!(curPath && canonicalCoursePath(c.url) === curPath);
          const lessons = Array.isArray(c.lessons) ? c.lessons : [];
          const pctStr = c.completed
            ? (c.progress_pct != null ? `${{c.progress_pct}}% ✓` : "✓")
            : (c.progress_pct != null ? `${{c.progress_pct}}%` : "");
          const subTxt = lessons.length
            ? `▶ Mặc định vào bài 1 • ${{lessons.length}} bài nhỏ`
            : "▶ Mặc định vào bài 1";
          renderCourseGroup(c, {{
            applyAll: false,
            accId: acc.id,
            isCur,
            subTxt,
            rightBadge: pctStr,
            curLessonPath: curLessonPath
          }});
        }}
      }}

      async function loadCourseLessons(accId, courseUrl) {{
        const coursePath = canonicalCoursePath(courseUrl);
        if (!coursePath || loadingCourseLessons.has(coursePath)) return;
        loadingCourseLessons.add(coursePath);
        renderCoursesModal();
        try {{
          const res = await apiPost("/api/courses/lessons", {{
            account_id: accId || "all",
            course_url: courseUrl
          }});
          if (res && res.ok) {{
            setTimeout(loadState, 350);
          }}
        }} finally {{
          loadingCourseLessons.delete(coursePath);
          if (elCoursesModal.style.display === "flex") renderCoursesModal();
        }}
      }}

      async function openCoursesModal(accId, defaultAll = false) {{
        const target = accId ? accountById(accId) : activeAccount();
        courseTargetAccId = target ? target.id : "";
        coursesApplyAll = !!defaultAll;
        if (elChkCoursesAll) elChkCoursesAll.checked = coursesApplyAll;
        renderCoursesModal();
        elCoursesModal.style.display = "flex";
        if (coursesApplyAll) {{
          const openAccs = Array.isArray(state.accounts) ? state.accounts.filter(a => a.initialized) : [];
          if (openAccs.length > 0 && !collectUniqueCourses(target).length) {{
            await apiPost("/api/courses/refresh", {{ account_id: "all" }});
            setTimeout(loadState, 600);
          }}
        }} else if (target && target.initialized && (!Array.isArray(target.courses) || !target.courses.length)) {{
          await apiPost("/api/courses/refresh", {{ account_id: target.id }});
          setTimeout(loadState, 600);
        }}
      }}

      async function selectCourse(accId, url, title, applyAll, enterFirstLesson = true) {{
        const sendAll = !!applyAll || accId === "all";
        const enterFirst = enterFirstLesson !== false;
        const openCount = Array.isArray(state.accounts) ? state.accounts.filter(a => a.initialized).length : 0;
        if (sendAll && openCount === 0) {{
          showToast("Chưa có tab nào đang mở — hãy bấm ⚡ Mở tất cả");
          return;
        }}
        elCoursesModal.style.display = "none";
        if (sendAll) {{
          showToast("⏳ Đang mở «" + (title || "môn học") + "» cho " + openCount + " tab...");
        }}
        const res = await apiPost("/api/courses/select", {{
          account_id: sendAll ? "all" : accId,
          url,
          title: title || "",
          apply_all: sendAll,
          enter_first_lesson: enterFirst
        }});
        if (res && res.ok) {{
          if (sendAll) {{
            const cnt = Number(res.applied_count || 0);
            const tot = Number(res.open_count || openCount || cnt);
            showToast(cnt > 0
              ? ("✅ Đã mở «" + (title || "môn học") + "» cho " + cnt + "/" + tot + " tab")
              : "Chưa có tab nào mở được môn học này");
          }} else {{
            showToast("✅ Đang mở: " + (title || "môn học"));
          }}
          requestImmediateRefresh();
          setTimeout(loadState, 350);
        }}
      }}

      function activeAccount() {{
        return state.accounts.find(a => a.id === state.active_account_id) || state.accounts[0] || null;
      }}

      function updateLiveClocksOnly() {{
        const acc = activeAccount();
        if (acc) {{
          elClock.textContent = formatMmSs(acc);
          const fin = isTimerFinished(acc);
          elClock.classList.toggle("attn", !fin && isNeedsAttn(acc));
          elClock.style.color = fin ? "#4ADE80" : (acc.timer_paused ? "#FB923C" : "");
        }}
        syncLessonNavButtons(acc);
        if (viewMode === "timer") {{
          for (const a of state.accounts) {{
            const card = elTimerList.querySelector(`[data-tid="${{a.id}}"]`);
            if (!card) continue;
            const fin = isTimerFinished(a);
            const paused = !!a.timer_paused && !fin;
            const attn = !fin && !paused && isNeedsAttn(a);
            card.classList.toggle("done", fin);
            card.classList.toggle("paused", paused);
            card.classList.toggle("attn", attn);
            card.classList.toggle("idle", !a.initialized || !a.has_lesson_timer);
            card.querySelector(".timer-mmss").textContent = formatMmSs(a);
            card.querySelector(".prog-fill").style.width = progressPct(a) + "%";
            const nextBtn = card.querySelector(".timer-next-btn");
            if (nextBtn) {{
              const canNext = !!(a.initialized && a.can_next_lesson);
              nextBtn.disabled = !canNext;
              nextBtn.classList.toggle("done", canNext && fin);
              nextBtn.classList.toggle("ready", canNext && !fin);
            }}
          }}
        }}
      }}

      function renderUI() {{
        const acc = activeAccount();
        if (acc) {{
          elTitle.textContent = "#" + acc.index + " " + acc.name + (acc.page_title ? " • " + acc.page_title : "");
          elDot.className = "dot " + (acc.status || "idle");
          elMute.textContent = acc.muted ? "🔇" : "🔊";
          elClock.textContent = formatMmSs(acc);
          const fin = isTimerFinished(acc);
          elClock.classList.toggle("attn", !fin && isNeedsAttn(acc));
          elClock.style.color = fin ? "#4ADE80" : (acc.timer_paused ? "#FB923C" : "");
        }}
        syncLessonNavButtons(acc);
        // Pills (in-place DOM update to avoid scroll/click glitches)
        const wantedPids = new Set(state.accounts.map(a => a.id));
        for (const node of [...elPills.children]) {{
          if (!wantedPids.has(node.dataset.pid)) node.remove();
        }}
        for (let idx = 0; idx < state.accounts.length; idx++) {{
          const a = state.accounts[idx];
          let b = elPills.querySelector(`[data-pid="${{a.id}}"]`);
          if (!b) {{
            b = document.createElement("button");
            b.type = "button";
            b.dataset.pid = a.id;
            b.onclick = () => selectAccount(b.dataset.pid);
            elPills.appendChild(b);
          }}
          if (elPills.children[idx] !== b) {{
            elPills.insertBefore(b, elPills.children[idx] || null);
          }}
          let cls = "acc-pill";
          if (acc && a.id === acc.id) cls += " active";
          if (isTimerFinished(a)) cls += " done";
          else if (isNeedsAttn(a)) cls += " attn";
          if (b.className !== cls) b.className = cls;
          const timeSuffix = (a.initialized && a.has_lesson_timer) ? ` (${{formatMmSs(a)}})` : "";
          const nextHtml = `<span class="dot ${{a.status || 'idle'}}"></span>#${{a.index}} ${{escapeHtml(a.name)}}${{timeSuffix}}`;
          if (b._lastHtml !== nextHtml) {{
            b.innerHTML = nextHtml;
            b._lastHtml = nextHtml;
          }}
        }}
        // Layout & reminder buttons highlight
        document.querySelectorAll("[data-layout]").forEach(btn => {{
          btn.classList.toggle("active", btn.getAttribute("data-layout") === state.layout_mode);
        }});
        document.querySelectorAll("[data-rem]").forEach(btn => {{
          btn.classList.toggle("active", Number(btn.getAttribute("data-rem")) === Number(state.reminder_minutes));
        }});
        const elAutoSort = document.getElementById("btnAutoSort");
        if (elAutoSort) {{
          const on = state.auto_sort_by_timer !== false;
          elAutoSort.classList.toggle("active", on);
          elAutoSort.textContent = on
            ? "↕ Đang xếp: 00:00 lên đầu • Ít → Nhiều"
            : "↕ Tự xếp theo giờ: Đang tắt (bấm để bật)";
        }}
        if (viewMode === "grid") renderGridShell();
        if (viewMode === "timer") renderTimerList();
        if (elCoursesModal.style.display === "flex") renderCoursesModal();
      }}

      function escapeHtml(s) {{
        return String(s || "").replace(/[&<>"']/g, c => ({{"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}}[c]));
      }}

      function renderGridShell() {{
        const existing = new Set([...elGrid.children].map(c => c.dataset.id));
        const wanted = new Set(state.accounts.map(a => a.id));
        for (const id of existing) {{
          if (!wanted.has(id)) {{
            const node = elGrid.querySelector(`[data-id="${{id}}"]`);
            if (node) node.remove();
          }}
        }}
        for (let idx = 0; idx < state.accounts.length; idx++) {{
          const a = state.accounts[idx];
          let card = elGrid.querySelector(`[data-id="${{a.id}}"]`);
          if (!card) {{
            card = document.createElement("div");
            card.className = "grid-card";
            card.dataset.id = a.id;
            card.innerHTML = `<div class="grid-thumb-wrap"><img class="grid-thumb" alt="" /><div class="grid-idle-badge">Chưa mở — chạm để mở</div></div><div class="grid-meta"><span class="dot"></span><span class="name"></span><span class="elapsed"></span></div>`;
            card.onclick = () => {{
              selectAccount(a.id);
              setViewMode("single");
            }};
            elGrid.appendChild(card);
          }}
          if (elGrid.children[idx] !== card) {{
            elGrid.insertBefore(card, elGrid.children[idx] || null);
          }}
          card.classList.toggle("active", a.id === state.active_account_id);
          card.classList.toggle("attn", isNeedsAttn(a));
          card.querySelector(".dot").className = "dot " + (a.status || "idle");
          card.querySelector(".name").textContent = "#" + a.index + " " + a.name;
          card.querySelector(".elapsed").textContent = (a.initialized && a.has_lesson_timer) ? formatMmSs(a) : "--:--";
          card.querySelector(".grid-idle-badge").style.display = a.initialized ? "none" : "flex";
        }}
      }}

      function renderTimerList() {{
        elTimerList.innerHTML = "";
        for (const a of state.accounts) {{
          const card = document.createElement("div");
          const fin = isTimerFinished(a);
          const paused = !!a.timer_paused && !fin;
          const attn = !fin && !paused && isNeedsAttn(a);
          let cls = "timer-card";
          if (a.id === state.active_account_id) cls += " active";
          if (fin) cls += " done";
          else if (paused) cls += " paused";
          else if (attn) cls += " attn";
          if (!a.initialized || !a.has_lesson_timer) cls += " idle";
          card.className = cls;
          card.dataset.tid = a.id;
          const pct = progressPct(a);
          const canNext = !!(a.initialized && a.can_next_lesson);
          const nextCls = canNext ? (fin ? "timer-next-btn done" : "timer-next-btn ready") : "timer-next-btn";
          const subText = !a.initialized ? "Chưa mở" : (a.timer_note || a.page_title || "Chưa vào bài học");
          card.innerHTML = `
            <div class="timer-top">
              <span class="dot ${{a.status || 'idle'}}"></span>
              <span class="timer-name">#${{a.index}} ${{escapeHtml(a.name)}}</span>
              <span class="timer-mmss">${{formatMmSs(a)}}</span>
            </div>
            <div class="timer-sub">
              <span class="timer-page">${{escapeHtml(subText)}}</span>
              <button class="timer-courses-btn" type="button" title="Chọn môn học">📚</button>
              <button class="${{nextCls}}" type="button" ${{canNext ? "" : "disabled"}}>Bài tiếp ⏭</button>
              <button class="timer-reset-btn" type="button">↻ Đồng bộ</button>
            </div>
            <div class="prog-track"><div class="prog-fill" style="width:${{pct}}%"></div></div>
          `;
          card.onclick = () => {{
            selectAccount(a.id);
            setViewMode("single");
          }};
          card.querySelector(".timer-courses-btn").onclick = (ev) => {{
            ev.stopPropagation();
            openCoursesModal(a.id, false);
          }};
          card.querySelector(".timer-next-btn").onclick = async (ev) => {{
            ev.stopPropagation();
            await triggerLessonSwitch(a.id, "next", false);
          }};
          card.querySelector(".timer-reset-btn").onclick = async (ev) => {{
            ev.stopPropagation();
            await apiPost("/api/reset_timer", {{ account_id: a.id }});
            await loadState();
          }};
          elTimerList.appendChild(card);
        }}
      }}

      async function selectAccount(accId) {{
        state.active_account_id = accId;
        renderUI();
        await apiPost("/api/activate", {{ account_id: accId }});
        await loadState();
        if (viewMode === "single") refreshSingleNow();
      }}

      function cycleAccount(delta) {{
        if (!state.accounts.length) return;
        const idx = Math.max(0, state.accounts.findIndex(a => a.id === state.active_account_id));
        const next = (idx + delta + state.accounts.length) % state.accounts.length;
        selectAccount(state.accounts[next].id);
      }}

      function jumpToLongest() {{
        const withTimer = state.accounts.filter(a => a.initialized && a.has_lesson_timer);
        if (!withTimer.length) {{
          cycleAccount(1);
          return;
        }}
        const others = withTimer.filter(a => a.id !== state.active_account_id);
        const pool = others.length ? others : withTimer;
        const prio = (a) => {{
          if (isTimerFinished(a)) return [0, 0];
          const r = liveRemainingSec(a);
          const rv = r === null ? 999999 : r;
          return [a.timer_paused ? 1 : 2, rv];
        }};
        pool.sort((a, b) => {{
          const pa = prio(a);
          const pb = prio(b);
          return pa[0] !== pb[0] ? pa[0] - pb[0] : pa[1] - pb[1];
        }});
        selectAccount(pool[0].id);
        showToast("Đã chuyển tới " + pool[0].name);
      }}

      function setViewMode(mode) {{
        viewMode = mode;
        document.getElementById("modeSingle").classList.toggle("active", mode === "single");
        document.getElementById("modeGrid").classList.toggle("active", mode === "grid");
        document.getElementById("modeTimer").classList.toggle("active", mode === "timer");
        elSingle.style.display = mode === "single" ? "flex" : "none";
        elGrid.style.display = mode === "grid" ? "grid" : "none";
        elTimerView.style.display = mode === "timer" ? "flex" : "none";
        if (mode === "grid") renderGridShell();
        if (mode === "timer") renderTimerList();
        scheduleNextFrame(10);
      }}

      async function fetchFrame(accId, w, q, timeoutMs = 4500) {{
        const ctrl = new AbortController();
        const tid = setTimeout(() => ctrl.abort(), timeoutMs);
        try {{
          const res = await fetch(`/api/frame/${{encodeURIComponent(accId)}}?w=${{w}}&q=${{q}}&t=${{Date.now()}}`, {{
            signal: ctrl.signal,
            credentials: "same-origin",
            headers: authHeaders(),
            cache: "no-store"
          }});
          if (!res.ok) return null;
          return await res.blob();
        }} finally {{
          clearTimeout(tid);
        }}
      }}

      async function refreshSingleNow() {{
        if (document.hidden || viewMode !== "single") return;
        if (fetchingFrame) {{
          refreshPending = true;
          return;
        }}
        const acc = activeAccount();
        if (!acc) return;
        fetchingFrame = true;
        refreshPending = false;
        try {{
          const isBurst = Date.now() < activeUntil;
          const w = isBurst ? 800 : 960;
          const q = isBurst ? 55 : 70;
          const blob = await fetchFrame(acc.id, w, q, 4500);
          if (blob && blob.size > 0) {{
            const url = URL.createObjectURL(blob);
            elImg.onload = () => {{
              if (lastBlobUrl && lastBlobUrl !== url) URL.revokeObjectURL(lastBlobUrl);
              lastBlobUrl = url;
              elPh.style.display = "none";
            }};
            elImg.src = url;
          }} else {{
            elPh.style.display = "flex";
            elPhText.textContent = acc.initialized
              ? "Đang chờ khung hình từ máy tính..."
              : "Tài khoản này chưa khởi tạo (đang mở...).";
          }}
        }} catch (e) {{
        }} finally {{
          fetchingFrame = false;
          if (refreshPending && !document.hidden && viewMode === "single") {{
            refreshPending = false;
            setTimeout(refreshSingleNow, 15);
          }}
        }}
      }}

      async function refreshGridNow() {{
        if (document.hidden || fetchingFrame || viewMode !== "grid") return;
        fetchingFrame = true;
        try {{
          for (const a of state.accounts) {{
            if (viewMode !== "grid" || document.hidden) break;
            if (!a.initialized) continue;
            try {{
              const blob = await fetchFrame(a.id, 380, 52);
              if (blob && blob.size > 0) {{
                const card = elGrid.querySelector(`[data-id="${{a.id}}"]`);
                if (card) {{
                  const img = card.querySelector("img");
                  const url = URL.createObjectURL(blob);
                  const old = gridBlobUrls[a.id];
                  img.onload = () => {{
                    if (old && old !== url) URL.revokeObjectURL(old);
                  }};
                  gridBlobUrls[a.id] = url;
                  img.src = url;
                  card.querySelector(".grid-idle-badge").style.display = "none";
                }}
              }}
            }} catch (e) {{}}
          }}
        }} finally {{
          fetchingFrame = false;
        }}
      }}

      function scheduleNextFrame(delayMs) {{
        clearTimeout(loopTimer);
        if (document.hidden || viewMode === "timer") return;
        loopTimer = setTimeout(async () => {{
          if (viewMode === "single") {{
            await refreshSingleNow();
            const gap = Date.now() < activeUntil ? 55 : 320;
            scheduleNextFrame(gap);
          }} else if (viewMode === "grid") {{
            await refreshGridNow();
            scheduleNextFrame(550);
          }}
        }}, delayMs);
      }}

      function getImageNormCoords(clientX, clientY) {{
        const rect = elImg.getBoundingClientRect();
        const nw = elImg.naturalWidth;
        const nh = elImg.naturalHeight;
        if (!nw || !nh || !rect.width || !rect.height) return null;
        const imgAspect = nw / nh;
        const boxAspect = rect.width / rect.height;
        let renderW = rect.width, renderH = rect.height, offsetX = 0, offsetY = 0;
        if (fitMode === "contain") {{
          if (imgAspect > boxAspect) {{
            renderH = rect.width / imgAspect;
            offsetY = (rect.height - renderH) / 2;
          }} else {{
            renderW = rect.height * imgAspect;
            offsetX = (rect.width - renderW) / 2;
          }}
        }}
        const rx = clientX - rect.left - offsetX;
        const ry = clientY - rect.top - offsetY;
        if (rx < 0 || ry < 0 || rx > renderW || ry > renderH) return null;
        const svRect = elSingle.getBoundingClientRect();
        return {{
          nx: rx / renderW,
          ny: ry / renderH,
          localX: clientX - svRect.left,
          localY: clientY - svRect.top + elSingle.scrollTop,
        }};
      }}

      function spawnRipple(x, y) {{
        const r = document.createElement("div");
        r.className = "ripple";
        r.style.left = x + "px";
        r.style.top = y + "px";
        elSingle.appendChild(r);
        setTimeout(() => r.remove(), 460);
      }}

      async function flushRemoteScroll() {{
        clearTimeout(scrollFlushTimer);
        scrollFlushTimer = null;
        if (scrollInFlight || Math.abs(pendingScrollDy) < 1) return;
        const acc = activeAccount();
        if (!acc) {{
          pendingScrollDy = 0;
          return;
        }}
        const dy = Math.max(-1400, Math.min(1400, Math.round(pendingScrollDy)));
        pendingScrollDy = 0;
        const coord = pendingScrollCoord;
        scrollInFlight = true;
        lastScrollSentAt = Date.now();
        markActive(1500);
        try {{
          await apiPost("/api/scroll", {{ account_id: acc.id, nx: coord.nx, ny: coord.ny, delta_y: dy }});
          requestImmediateRefresh();
        }} finally {{
          scrollInFlight = false;
          if (Math.abs(pendingScrollDy) >= 1) {{
            scrollFlushTimer = setTimeout(flushRemoteScroll, 12);
          }}
        }}
      }}

      function queueRemoteScroll(nx, ny, dy) {{
        pendingScrollDy += dy;
        pendingScrollCoord = {{ nx, ny }};
        markActive(1500);
        if (scrollInFlight || scrollFlushTimer) return;
        const wait = Math.max(0, 55 - (Date.now() - lastScrollSentAt));
        scrollFlushTimer = setTimeout(flushRemoteScroll, wait);
      }}

      elImg.addEventListener("pointerdown", e => {{
        if (e.button !== undefined && e.button !== 0) return;
        touchInfo = {{ x: e.clientX, y: e.clientY, lastY: e.clientY, moved: false }};
      }});
      elImg.addEventListener("pointermove", e => {{
        if (!touchInfo) return;
        if (Math.hypot(e.clientX - touchInfo.x, e.clientY - touchInfo.y) > 10) {{
          touchInfo.moved = true;
        }}
        const stepY = e.clientY - touchInfo.lastY;
        touchInfo.lastY = e.clientY;
        if (!touchInfo.moved || Math.abs(stepY) < 2) return;
        if (fitMode === "contain") {{
          const c = getImageNormCoords(e.clientX, e.clientY) || {{ nx: 0.5, ny: 0.5 }};
          queueRemoteScroll(c.nx, c.ny, -stepY * 2.4);
        }} else {{
          const canPan = (stepY > 0 && elSingle.scrollTop > 1)
            || (stepY < 0 && elSingle.scrollTop + elSingle.clientHeight < elSingle.scrollHeight - 1);
          if (!canPan) {{
            const c = getImageNormCoords(e.clientX, e.clientY) || {{ nx: 0.5, ny: 0.5 }};
            queueRemoteScroll(c.nx, c.ny, -stepY * 2.4);
          }}
        }}
      }});
      elImg.addEventListener("pointerup", e => {{
        if (!touchInfo) return;
        const acc = activeAccount();
        const wasMoved = touchInfo.moved;
        touchInfo = null;
        if (!acc) return;

        if (!wasMoved) {{
          const c = getImageNormCoords(e.clientX, e.clientY);
          if (!c) return;
          spawnRipple(c.localX, c.localY);
          markActive(1500);
          apiPost("/api/tap", {{ account_id: acc.id, nx: c.nx, ny: c.ny }}).then(() => requestImmediateRefresh());
        }} else if (Math.abs(pendingScrollDy) >= 1) {{
          flushRemoteScroll();
        }}
      }});
      elImg.addEventListener("pointercancel", () => {{ touchInfo = null; }});

      // Buttons
      document.getElementById("modeSingle").onclick = () => setViewMode("single");
      document.getElementById("modeGrid").onclick = () => setViewMode("grid");
      document.getElementById("modeTimer").onclick = () => setViewMode("timer");
      document.getElementById("btnPrev").onclick = () => cycleAccount(-1);
      document.getElementById("btnNext").onclick = () => cycleAccount(1);
      document.getElementById("btnLongest").onclick = () => jumpToLongest();
      document.getElementById("btnBack").onclick = () => {{ const a = activeAccount(); if (a) apiPost("/api/navigate", {{ account_id: a.id, action: "back" }}); }};
      document.getElementById("btnFwd").onclick = () => {{ const a = activeAccount(); if (a) apiPost("/api/navigate", {{ account_id: a.id, action: "forward" }}); }};
      document.getElementById("btnReload").onclick = () => {{ const a = activeAccount(); if (a) apiPost("/api/navigate", {{ account_id: a.id, action: "reload" }}); }};
      document.getElementById("btnHome").onclick = () => {{ const a = activeAccount(); if (a) apiPost("/api/navigate", {{ account_id: a.id, action: "home" }}); }};
      document.getElementById("btnCourses").onclick = () => openCoursesModal("", false);
      if (elBtnCoursesAll) elBtnCoursesAll.onclick = () => openCoursesModal("", true);
      if (elBtnTimerCoursesAll) elBtnTimerCoursesAll.onclick = () => openCoursesModal("", true);
      if (elBtnCourseScopeAll) elBtnCourseScopeAll.onclick = () => setCoursesScope(true);
      if (elBtnCourseScopeSingle) elBtnCourseScopeSingle.onclick = () => setCoursesScope(false);
      const elBtnCoursesPreloadAll = document.getElementById("btnCoursesPreloadAll");
      if (elBtnCoursesPreloadAll) {{
        elBtnCoursesPreloadAll.onclick = async () => {{
          await apiPost("/api/preload_all", {{}});
          showToast("⏳ Đang mở tất cả tài khoản trên PC...");
          setTimeout(async () => {{
            await apiPost("/api/courses/refresh", {{ account_id: "all" }});
            await loadState();
          }}, 1200);
        }};
      }}
      document.getElementById("btnCloseCourses").onclick = () => {{ elCoursesModal.style.display = "none"; }};
      elCoursesModal.addEventListener("click", e => {{ if (e.target === elCoursesModal) elCoursesModal.style.display = "none"; }});
      document.getElementById("btnCoursesOpenPage").onclick = async () => {{
        const acc = accountById(courseTargetAccId) || activeAccount();
        if (coursesApplyAll) {{
          await selectCourse("all", COURSES_URL, "Danh sách môn học", true);
        }} else if (acc) {{
          await selectCourse(acc.id, COURSES_URL, "Danh sách môn học", false);
        }}
      }};
      document.getElementById("btnCoursesRefresh").onclick = async () => {{
        const acc = accountById(courseTargetAccId) || activeAccount();
        await apiPost("/api/courses/refresh", {{ account_id: (coursesApplyAll || !acc) ? "all" : acc.id }});
        showToast("Đang tải lại danh sách môn học...");
        setTimeout(loadState, 600);
      }};
      document.getElementById("btnMute").onclick = async () => {{
        const a = activeAccount();
        if (!a) return;
        await apiPost("/api/mute", {{ account_id: a.id, mode: "toggle" }});
        loadState();
      }};
      elFit.onclick = () => {{
        fitMode = fitMode === "contain" ? "width" : "contain";
        elSingle.classList.toggle("fit-width", fitMode === "width");
        elFit.classList.toggle("active", fitMode === "width");
        showToast(fitMode === "width" ? "Phóng ngang: cuộn xem rõ, dùng ▲/▼ cuộn trang PC" : "Vừa khung màn hình");
      }};
      elBtnLessonPrev.onclick = () => {{
        triggerLessonSwitch("all", "prev", true);
      }};
      elBtnLessonNext.onclick = () => {{
        triggerLessonSwitch("all", "next", true);
      }};
      if (elBtnTimerSwitchAll) {{
        elBtnTimerSwitchAll.onclick = () => {{
          triggerLessonSwitch("all", "next", true);
        }};
      }}
      document.getElementById("btnScrollUp").onclick = () => {{
        const a = activeAccount();
        if (a) {{
          markActive(1400);
          apiPost("/api/scroll", {{ account_id: a.id, nx: 0.5, ny: 0.5, delta_y: -460 }}).then(() => requestImmediateRefresh());
        }}
      }};
      document.getElementById("btnScrollDown").onclick = () => {{
        const a = activeAccount();
        if (a) {{
          markActive(1400);
          apiPost("/api/scroll", {{ account_id: a.id, nx: 0.5, ny: 0.5, delta_y: 460 }}).then(() => requestImmediateRefresh());
        }}
      }};

      // Timer view controls
      document.querySelectorAll("[data-rem]").forEach(btn => {{
        btn.onclick = async () => {{
          const m = Number(btn.getAttribute("data-rem"));
          await apiPost("/api/reminder", {{ minutes: m }});
          await loadState();
          showToast(m === 0 ? "Đã tắt nhắc giờ" : `Đặt mốc nhắc: ${{m}} phút`);
        }};
      }});
      document.getElementById("btnResetAllTimers").onclick = async () => {{
        await apiPost("/api/reset_all_timers", {{}});
        await loadState();
        showToast("Đã đồng bộ lại giờ tất cả bài học");
      }};
      document.getElementById("btnTimerPreload").onclick = async () => {{
        await apiPost("/api/preload_all", {{}});
        showToast("Đang mở sẵn tất cả tài khoản trên PC...");
      }};
      document.getElementById("btnAutoSort").onclick = async () => {{
        const nextVal = state.auto_sort_by_timer === false;
        await apiPost("/api/auto_sort", {{ enabled: nextVal }});
        await loadState();
        showToast(nextVal ? "Đã bật: 00:00 lên đầu • Ít → Nhiều" : "Đã tắt tự xếp theo giờ");
      }};

      // Keyboard bar
      document.getElementById("btnKbd").onclick = () => {{
        kbdOpen = !kbdOpen;
        elKbdBar.style.display = kbdOpen ? "flex" : "none";
        if (elBatchActionBar) elBatchActionBar.style.display = kbdOpen ? "none" : "flex";
        if (kbdOpen) elKbdInput.focus();
      }};
      document.getElementById("kbdSend").onclick = () => {{
        const a = activeAccount();
        const text = elKbdInput.value;
        if (!a || !text) return;
        apiPost("/api/text", {{ account_id: a.id, text }});
        elKbdInput.value = "";
      }};
      elKbdInput.addEventListener("keydown", e => {{
        if (e.key === "Enter") {{
          e.preventDefault();
          const a = activeAccount();
          if (!a) return;
          if (elKbdInput.value) {{
            apiPost("/api/text", {{ account_id: a.id, text: elKbdInput.value }}).then(() => {{
              apiPost("/api/key", {{ account_id: a.id, key: "Enter" }});
            }});
            elKbdInput.value = "";
          }} else {{
            apiPost("/api/key", {{ account_id: a.id, key: "Enter" }});
          }}
        }}
      }});
      document.getElementById("kbdEnter").onclick = () => {{
        const a = activeAccount();
        if (a) apiPost("/api/key", {{ account_id: a.id, key: "Enter" }});
      }};
      document.getElementById("kbdBksp").onclick = () => {{
        const a = activeAccount();
        if (a) apiPost("/api/key", {{ account_id: a.id, key: "Backspace" }});
      }};

      function syncUpdateNotice(serverVer) {{
        const srv = String(serverVer || "").trim();
        const hasNew = !!(srv && CLIENT_VERSION && srv !== CLIENT_VERSION);
        elBtnMenu.classList.toggle("has-update", hasNew);
        if (hasNew) {{
          if (!updatingApp) {{
            elBtnUpdateApp.textContent = `✨ Cập nhật bản mới ngay (${{srv}})`;
            elBtnUpdateApp.style.background = "#059669";
          }}
          elAppVersionMeta.innerHTML = `Hiện tại: <code>${{escapeHtml(CLIENT_VERSION)}}</code> → Bản mới: <code>${{escapeHtml(srv)}}</code>`;
          if (bannerDismissedFor !== srv) {{
            elUpdateBanner.style.display = "flex";
          }}
        }} else {{
          elUpdateBanner.style.display = "none";
          if (!updatingApp) {{
            elBtnUpdateApp.textContent = "🔄 Cập nhật app điện thoại";
            elBtnUpdateApp.style.background = "";
          }}
          elAppVersionMeta.innerHTML = `Phiên bản app ĐT: <code>${{escapeHtml(CLIENT_VERSION)}}</code> (mới nhất)`;
        }}
      }}

      async function applyAppUpdate() {{
        if (updatingApp) return;
        updatingApp = true;
        elBtnUpdateApp.disabled = true;
        elBtnBannerUpdate.disabled = true;
        elBtnUpdateApp.textContent = "⏳ Đang tải bản cập nhật...";
        elBtnBannerUpdate.textContent = "Đang cập nhật...";
        try {{
          const res = await fetch("/api/update_app", {{
            method: "POST",
            credentials: "same-origin",
            headers: authHeaders({{ "Content-Type": "application/json" }}),
            body: "{{}}"
          }});
          if (!res.ok) {{
            throw new Error("HTTP " + res.status);
          }}
          const data = await res.json();
          const targetVer = String((data && data.ui_version) || state.ui_version || CLIENT_VERSION);
          try {{
            if (window.caches && caches.keys) {{
              const keys = await caches.keys();
              await Promise.all(keys.map(k => caches.delete(k)));
            }}
            if (navigator.serviceWorker && navigator.serviceWorker.getRegistrations) {{
              const regs = await navigator.serviceWorker.getRegistrations();
              await Promise.all(regs.map(r => r.unregister()));
            }}
          }} catch (_e) {{}}
          try {{
            sessionStorage.setItem("ecotek_just_updated", "1");
            sessionStorage.setItem("ecotek_saved_view", viewMode);
          }} catch (_e) {{}}
          window.location.replace(
            "/?token=" + encodeURIComponent(TOKEN)
            + "&v=" + encodeURIComponent(targetVer)
            + "&_t=" + Date.now()
          );
        }} catch (e) {{
          updatingApp = false;
          elBtnUpdateApp.disabled = false;
          elBtnBannerUpdate.disabled = false;
          elBtnBannerUpdate.textContent = "Cập nhật ngay";
          syncUpdateNotice(state.ui_version);
          showToast("Không kết nối được tới máy tính để cập nhật");
        }}
      }}

      // Menu sheet
      document.getElementById("btnMenu").onclick = () => {{ elMenu.style.display = "flex"; }};
      elBtnUpdateApp.onclick = () => applyAppUpdate();
      elBtnBannerUpdate.onclick = () => applyAppUpdate();
      elBtnBannerDismiss.onclick = () => {{
        bannerDismissedFor = String(state.ui_version || "");
        elUpdateBanner.style.display = "none";
      }};
      document.getElementById("btnCloseMenu").onclick = () => {{ elMenu.style.display = "none"; }};
      elMenu.addEventListener("click", e => {{ if (e.target === elMenu) elMenu.style.display = "none"; }});
      document.querySelectorAll("[data-layout]").forEach(btn => {{
        btn.onclick = async () => {{
          await apiPost("/api/layout", {{ mode: btn.getAttribute("data-layout") }});
          await loadState();
          elMenu.style.display = "none";
        }};
      }});
      document.getElementById("btnZoomOut").onclick = async () => {{
        const a = activeAccount();
        if (a) await apiPost("/api/zoom", {{ account_id: a.id, delta: -0.1 }});
        showToast("Đã thu nhỏ nội dung");
      }};
      document.getElementById("btnZoomIn").onclick = async () => {{
        const a = activeAccount();
        if (a) await apiPost("/api/zoom", {{ account_id: a.id, delta: 0.1 }});
        showToast("Đã phóng to nội dung");
      }};
      document.getElementById("btnResetTimer").onclick = async () => {{
        const a = activeAccount();
        if (a) await apiPost("/api/reset_timer", {{ account_id: a.id }});
        loadState();
        elMenu.style.display = "none";
      }};
      document.getElementById("btnPreloadAll").onclick = async () => {{
        await apiPost("/api/preload_all", {{}});
        showToast("Đang mở sẵn tất cả tài khoản trên PC...");
        elMenu.style.display = "none";
      }};
      document.getElementById("btnMuteAll").onclick = async () => {{
        await apiPost("/api/mute", {{ mode: "mute_all" }});
        loadState();
        elMenu.style.display = "none";
      }};
      document.getElementById("btnSolo").onclick = async () => {{
        const a = activeAccount();
        if (a) await apiPost("/api/mute", {{ account_id: a.id, mode: "solo" }});
        loadState();
        elMenu.style.display = "none";
      }};

      document.addEventListener("visibilitychange", () => {{
        if (!document.hidden) {{
          loadState();
          scheduleNextFrame(40);
        }} else {{
          clearTimeout(loopTimer);
        }}
      }});

      // Boot
      try {{
        const savedView = sessionStorage.getItem("ecotek_saved_view");
        if (savedView) {{
          sessionStorage.removeItem("ecotek_saved_view");
          if (savedView === "single" || savedView === "grid" || savedView === "timer") {{
            setViewMode(savedView);
          }}
        }}
        if (sessionStorage.getItem("ecotek_just_updated")) {{
          sessionStorage.removeItem("ecotek_just_updated");
          showToast("✅ Đã cập nhật app điện thoại (" + CLIENT_VERSION + ")");
        }}
      }} catch (_e) {{}}
      syncUpdateNotice(CLIENT_VERSION);
      loadState().then(() => scheduleNextFrame(40));
      setInterval(() => {{ if (!document.hidden) updateLiveClocksOnly(); }}, 1000);
      setInterval(() => {{ if (!document.hidden) loadState(); }}, 2500);
    }})();
  </script>
</body>
</html>
"""
