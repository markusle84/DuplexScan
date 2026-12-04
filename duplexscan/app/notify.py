from __future__ import annotations

import logging
import os

import httpx

log = logging.getLogger(__name__)


def notify(title: str, message: str, notification_id: str | None = None) -> None:
    """Erzeugt eine persistente Benachrichtigung in Home Assistant."""
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        log.info("Benachrichtigung: %s | %s", title, message.replace("\n", " "))
        return
    payload = {"title": title, "message": message}
    if notification_id:
        payload["notification_id"] = notification_id
    try:
        response = httpx.post(
            "http://supervisor/core/api/services/persistent_notification/create",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
            timeout=15,
        )
        response.raise_for_status()
    except Exception:
        log.warning("Benachrichtigung konnte nicht gesendet werden", exc_info=True)
