from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path
from typing import Any

import httpx

from .config import Paths, Settings
from .notify import notify
from .storage import JobStore

log = logging.getLogger(__name__)


def describe_paperless_error(exc: BaseException) -> str:
    """Übersetzt typische Paperless-Verbindungsfehler in einen Hinweis."""
    message = str(exc).strip() or exc.__class__.__name__
    lowered = message.lower()
    if "wrong_version_number" in lowered or "wrong version number" in lowered:
        return (
            "Paperless-URL prüfen: Der Server antwortet auf HTTPS mit HTTP. "
            "Im lokalen Netz meist http://<host>:8000 oder den HTTPS-Reverse-Proxy "
            f"verwenden. ({message})"
        )
    if "certificate_verify_failed" in lowered or "certificate verify failed" in lowered:
        return (
            "Paperless-TLS-Zertifikat nicht vertrauenswürdig. Bitte den Hostnamen "
            f"des Reverse-Proxys verwenden. ({message})"
        )
    if isinstance(exc, httpx.TimeoutException):
        return (
            "Zeitüberschreitung bei der Verbindung zu Paperless. "
            f"URL und Netzwerk prüfen. ({message})"
        )
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        if status in (401, 403):
            return f"Paperless lehnt den Zugriff ab (HTTP {status}). API-Token prüfen. ({message})"
        if status == 404:
            return f"Paperless-URL oder API-Pfad nicht gefunden (HTTP 404). URL prüfen. ({message})"
    return message


def check_paperless_connection(
    base: str, token: str, tag: str = "", *, timeout: float = 10
) -> tuple[bool, str]:
    """Prüft URL und API-Token, ohne Einstellungen oder Tags zu verändern."""
    headers = {"Authorization": f"Token {token}"}
    params: dict[str, Any] = {"page_size": 1}
    if tag:
        params["name__iexact"] = tag
    try:
        response = httpx.get(
            f"{base.rstrip('/')}/api/tags/",
            headers=headers,
            params=params,
            timeout=timeout,
            follow_redirects=True,
        )
    except Exception as exc:
        return False, describe_paperless_error(exc)

    if response.status_code in (401, 403):
        return (
            False,
            f"Paperless lehnt den Token ab (HTTP {response.status_code}). API-Token prüfen.",
        )
    if response.status_code == 404:
        return False, "Paperless-API nicht gefunden (HTTP 404). Basis-URL prüfen."
    if response.status_code != 200:
        return False, f"Paperless meldet HTTP {response.status_code}. URL und Token prüfen."

    try:
        payload = response.json()
    except ValueError:
        return False, "Paperless liefert keine gültige API-Antwort. Basis-URL prüfen."
    results = payload.get("results", payload) if isinstance(payload, dict) else payload
    if not isinstance(results, list):
        return False, "Paperless liefert keine gültige API-Antwort. Basis-URL prüfen."
    if tag:
        if results:
            return True, f"URL und Token sind gültig. Tag „{tag}“ ist vorhanden."
        return True, f"URL und Token sind gültig. Tag „{tag}“ wird beim ersten Upload angelegt."
    return True, "URL und Token sind gültig."


def upload_pdf(settings: Settings, path: str | Path, title: str) -> Any:
    base = settings.paperless_url.rstrip("/")
    if not base or not settings.paperless_token:
        raise RuntimeError("Paperless ist nicht konfiguriert.")
    headers = {"Authorization": f"Token {settings.paperless_token}"}
    data: dict[str, Any] = {"title": title}
    if settings.paperless_tag:
        tag_id = ensure_tag(base, headers, settings.paperless_tag)
        if tag_id is not None:
            data["tags"] = [tag_id]
    with open(path, "rb") as handle:
        files = {"document": (Path(path).name, handle, "application/pdf")}
        response = httpx.post(
            f"{base}/api/documents/post_document/",
            headers=headers,
            files=files,
            data=data,
            timeout=180,
        )
    response.raise_for_status()
    try:
        return response.json()
    except ValueError:
        return response.text.strip()


def ensure_tag(base: str, headers: dict[str, str], name: str) -> int | None:
    try:
        response = httpx.get(
            f"{base}/api/tags/",
            headers=headers,
            params={"name__iexact": name},
            timeout=30,
        )
        if response.status_code == 200:
            payload = response.json()
            results = payload.get("results", payload) if isinstance(payload, dict) else payload
            if results:
                return results[0].get("id")
        response = httpx.post(
            f"{base}/api/tags/",
            headers=headers,
            json={"name": name, "matching_algorithm": 0},
            timeout=30,
        )
        if response.status_code in (200, 201):
            return response.json().get("id")
    except httpx.HTTPError as exc:
        # Der Upload meldet den Fehler ohnehin; Details bleiben auf DEBUG.
        log.debug(
            "Paperless-Tag konnte nicht ermittelt werden: %s",
            describe_paperless_error(exc),
            exc_info=True,
        )
    except Exception:
        log.warning("Paperless-Tag konnte nicht ermittelt werden", exc_info=True)
    return None


class PaperlessQueue:
    """Kleine persistente Warteschlange für Paperless-Uploads."""

    def __init__(self, paths: Paths, settings: Settings, store: JobStore):
        self.paths = paths
        self.settings = settings
        self.store = store
        self._entries: list[dict[str, Any]] = []
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._running = False
        self._thread: threading.Thread | None = None
        self._load()

    @property
    def _file(self) -> Path:
        return self.paths.data / "paperless_queue.json"

    def _load(self) -> None:
        try:
            data = json.loads(self._file.read_text("utf-8"))
            self._entries = data if isinstance(data, list) else []
        except Exception:
            self._entries = []

    def _save(self) -> None:
        tmp = self._file.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._entries, indent=2, ensure_ascii=False), "utf-8")
        tmp.replace(self._file)

    def start(self) -> None:
        self._running = True
        self._thread = threading.Thread(target=self._loop, name="paperless-queue", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._running = False
        self._wake.set()

    def enqueue(self, job_id: str, path: str, title: str) -> None:
        with self._lock:
            self._entries.append(
                {
                    "job_id": job_id,
                    "path": path,
                    "title": title,
                    "attempts": 0,
                    "next": time.time(),
                }
            )
            self._save()
        self._wake.set()

    def cancel(self, job_id: str) -> None:
        """Entfernt noch ausstehende Uploads eines gelöschten Auftrags."""
        with self._lock:
            remaining = [entry for entry in self._entries if entry.get("job_id") != job_id]
            if len(remaining) != len(self._entries):
                self._entries = remaining
                self._save()

    def _loop(self) -> None:
        while self._running:
            self._wake.wait(timeout=30)
            self._wake.clear()
            self._process_due()

    def _process_due(self) -> None:
        now = time.time()
        with self._lock:
            due = [entry for entry in self._entries if entry.get("next", 0) <= now]
        for entry in due:
            self._attempt(entry)

    def _attempt(self, entry: dict[str, Any]) -> None:
        if not self.settings.paperless_enabled:
            return
        try:
            task = upload_pdf(self.settings, entry["path"], entry["title"])
            try:
                job = self.store.load(entry["job_id"])
                job.paperless_task = str(task)
                self.store.save(job)
            except KeyError:
                pass
            with self._lock:
                if entry in self._entries:
                    self._entries.remove(entry)
                    self._save()
            log.info("Paperless-Upload erfolgreich: %s", task)
        except Exception as exc:
            message = describe_paperless_error(exc)
            log.warning("Paperless-Upload fehlgeschlagen: %s", message)
            log.debug("Details zum Paperless-Upload-Fehler", exc_info=True)
            entry["attempts"] = int(entry.get("attempts", 0)) + 1
            delay = min(900, 15 * (2 ** min(entry["attempts"], 6)))
            entry["next"] = time.time() + delay
            with self._lock:
                self._save()
            if entry["attempts"] == 8:
                notify(
                    "DuplexScan: Paperless-Fehler",
                    f"Upload für `{entry['path']}` ist mehrfach fehlgeschlagen: {message}",
                    f"duplexscan_paperless_{entry['job_id']}",
                )
