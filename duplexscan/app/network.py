from __future__ import annotations

import logging
import os

import httpx

log = logging.getLogger(__name__)


def supervisor_token() -> str | None:
    return os.environ.get("SUPERVISOR_TOKEN")


def supervisor_json(path: str, timeout: float = 10.0) -> dict:
    token = supervisor_token()
    if not token:
        return {}
    try:
        response = httpx.get(
            f"http://supervisor{path}",
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    except Exception:
        log.debug("Supervisor-Abfrage %s fehlgeschlagen", path, exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def detect_host_ip() -> str | None:
    """Ermittelt die LAN-Adresse der Home-Assistant-Instanz."""
    data = supervisor_json("/network/info").get("data", {})
    interfaces = data.get("interfaces", []) if isinstance(data, dict) else []
    candidates: list[str] = []
    for interface in interfaces:
        if not isinstance(interface, dict):
            continue
        addresses = interface.get("ipv4", {}).get("address") or []
        if not isinstance(addresses, list):
            continue
        for address in addresses:
            if not isinstance(address, str):
                continue
            candidates.append(address.split("/")[0])
            if interface.get("primary"):
                return address.split("/")[0]
    return candidates[0] if candidates else None
