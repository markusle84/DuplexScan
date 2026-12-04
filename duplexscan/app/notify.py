from __future__ import annotations

import logging
import os

import httpx

log = logging.getLogger(__name__)


def notify(title: str, message: str, notification_id: str | None = None) -> None:
    """Erzeugt eine persistente Benachrichtigung in Home Assistant."""
    _call("create", {"title": title, "message": message, "notification_id": notification_id})


def dismiss(notification_id: str) -> None:
    """Entfernt eine persistente Benachrichtigung wieder."""
    _call("dismiss", {"notification_id": notification_id})


def _call(service: str, payload: dict) -> None:
    token = os.environ.get("SUPERVISOR_TOKEN")
    if not token:
        log.info("Benachrichtigung %s: %s", service, payload.get("title") or payload)
        return
    body = {key: value for key, value in payload.items() if value is not None}
    try:
        response = httpx.post(
            f"http://supervisor/core/api/services/persistent_notification/{service}",
            headers={"Authorization": f"Bearer {token}"},
            json=body,
            timeout=15,
        )
        response.raise_for_status()
    except Exception:
        log.warning("Benachrichtigung konnte nicht gesendet werden", exc_info=True)
