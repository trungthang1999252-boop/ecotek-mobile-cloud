"""Zero-dependency async alert notifier for EcoTek Cloud Studio (Telegram & Webhook)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
import urllib.error
import urllib.request
from typing import Any, Optional

logger = logging.getLogger(__name__)


class AlertNotifier:
    """Sends optional non-blocking Telegram / JSON webhook notifications with deduplication."""

    def __init__(
        self,
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        webhook_url: str = "",
        cooldown_sec: float = 120.0,
        timeout_sec: float = 8.0,
    ) -> None:
        self.telegram_bot_token = str(telegram_bot_token or "").strip()
        self.telegram_chat_id = str(telegram_chat_id or "").strip()
        self.webhook_url = str(webhook_url or "").strip()
        self.cooldown_sec = max(0.0, float(cooldown_sec))
        self.timeout_sec = max(1.0, float(timeout_sec))
        self._last_sent_mono: dict[str, float] = {}

    @classmethod
    def from_env(cls) -> "AlertNotifier":
        raw_cd = os.environ.get("ECOTEK_ALERT_COOLDOWN_SEC", "120").strip()
        try:
            cooldown = float(raw_cd) if raw_cd else 120.0
        except ValueError:
            cooldown = 120.0
        return cls(
            telegram_bot_token=os.environ.get("ECOTEK_TELEGRAM_BOT_TOKEN", ""),
            telegram_chat_id=os.environ.get("ECOTEK_TELEGRAM_CHAT_ID", ""),
            webhook_url=os.environ.get("ECOTEK_WEBHOOK_URL", ""),
            cooldown_sec=cooldown,
        )

    @property
    def _telegram_ready(self) -> bool:
        return bool(self.telegram_bot_token and self.telegram_chat_id)

    @property
    def channels(self) -> list[str]:
        out: list[str] = []
        if self._telegram_ready:
            out.append("telegram")
        if self.webhook_url:
            out.append("webhook")
        return out

    @property
    def enabled(self) -> bool:
        return bool(self._telegram_ready or self.webhook_url)

    def _send_sync(
        self, text: str, title: str = "", level: str = "info"
    ) -> dict[str, Any]:
        if not self.enabled:
            return {"ok": False, "channels": [], "error": "alerts_disabled"}

        formatted = f"{title}\n{text}".strip() if title else str(text or "").strip()
        sent_channels: list[str] = []
        errors: list[str] = []

        if self._telegram_ready:
            tg_url = f"https://api.telegram.org/bot{self.telegram_bot_token}/sendMessage"
            payload = json.dumps(
                {
                    "chat_id": self.telegram_chat_id,
                    "text": formatted,
                    "disable_web_page_preview": True,
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                tg_url,
                data=payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    status = int(getattr(resp, "status", 200) or 200)
                    if 200 <= status < 300:
                        sent_channels.append("telegram")
                    else:
                        errors.append(f"telegram_http_{status}")
            except Exception as exc:
                errors.append(f"telegram:{exc.__class__.__name__}")
                logger.debug("Telegram alert failed: %s", exc)

        if self.webhook_url:
            payload = json.dumps(
                {
                    "title": str(title or "EcoTek Cloud Studio"),
                    "text": str(text or ""),
                    "content": formatted,
                    "level": str(level or "info"),
                    "source": "ecotek-cloud",
                    "ts": int(time.time()),
                }
            ).encode("utf-8")
            req = urllib.request.Request(
                self.webhook_url,
                data=payload,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "EcoTekCloudStudio/1.0",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    status = int(getattr(resp, "status", 200) or 200)
                    if 200 <= status < 300:
                        sent_channels.append("webhook")
                    else:
                        errors.append(f"webhook_http_{status}")
            except Exception as exc:
                errors.append(f"webhook:{exc.__class__.__name__}")
                logger.debug("Webhook alert failed: %s", exc)

        return {
            "ok": bool(sent_channels),
            "channels": sent_channels,
            "error": "; ".join(errors) if errors else "",
        }

    def notify(
        self,
        event_key: str,
        text: str,
        title: str = "",
        level: str = "info",
        force: bool = False,
    ) -> bool:
        if not self.enabled:
            return False
        now = time.monotonic()
        key = str(event_key or "default")
        if not force and self.cooldown_sec > 0:
            last = self._last_sent_mono.get(key)
            if last is not None and (now - last) < self.cooldown_sec:
                return False
        self._last_sent_mono[key] = now
        # Prune stale keys to bound memory usage
        if len(self._last_sent_mono) > 256:
            cutoff = now - max(self.cooldown_sec, 60.0)
            self._last_sent_mono = {
                k: v for k, v in self._last_sent_mono.items() if v >= cutoff
            }
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return False
        try:
            loop.run_in_executor(None, self._send_sync, text, title, level)
            return True
        except Exception as exc:
            logger.debug("Failed scheduling alert %s: %s", key, exc)
            return False

    async def send_test(self) -> dict[str, Any]:
        if not self.enabled:
            return {
                "ok": False,
                "channels": [],
                "error": "Chưa cấu hình ECOTEK_TELEGRAM_BOT_TOKEN/CHAT_ID hoặc ECOTEK_WEBHOOK_URL",
            }
        return await asyncio.to_thread(
            self._send_sync,
            "Thông báo thử nghiệm từ EcoTek Cloud Studio — hệ thống cảnh báo hoạt động tốt ✅",
            "🔔 EcoTek Cloud Test",
            "info",
        )
