from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import httpx

from app.config import Paths, Settings
from app.paperless import (
    PaperlessQueue,
    check_paperless_connection,
    describe_paperless_error,
    ensure_tag,
)
from app.storage import JobStore


def make_queue(tmp_path: Path) -> tuple[PaperlessQueue, Paths]:
    paths = Paths(data=tmp_path / "data", share=tmp_path / "share")
    paths.ensure()
    store = JobStore(paths.jobs)
    return PaperlessQueue(paths, Settings(), store), paths


def test_cancel_removes_pending_upload(tmp_path: Path) -> None:
    queue, paths = make_queue(tmp_path)
    queue.enqueue("job-a", "/share/scans/a.pdf", "A")
    queue.enqueue("job-b", "/share/scans/b.pdf", "B")

    queue.cancel("job-a")

    entries = json.loads((paths.data / "paperless_queue.json").read_text("utf-8"))
    assert [entry["job_id"] for entry in entries] == ["job-b"]


def test_describe_paperless_error_explains_scheme_mismatch() -> None:
    error = httpx.ConnectError(
        "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
    )
    message = describe_paperless_error(error)
    assert "http://<host>:8000" in message
    assert "WRONG_VERSION_NUMBER" in message


def test_describe_paperless_error_falls_back_to_original() -> None:
    assert describe_paperless_error(ValueError("kaputt")) == "kaputt"


def test_ensure_tag_network_error_logs_debug_only(monkeypatch, caplog) -> None:
    def fail(*args, **kwargs):
        raise httpx.ConnectError(
            "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
        )

    monkeypatch.setattr("app.paperless.httpx.get", fail)
    caplog.set_level(logging.DEBUG, logger="app.paperless")

    assert ensure_tag("https://paperless.local:8000", {}, "DuplexScan") is None

    assert not [record for record in caplog.records if record.levelno >= logging.WARNING]
    messages = [record.getMessage() for record in caplog.records]
    assert any("Paperless-Tag konnte nicht ermittelt werden" in item for item in messages)
    assert any("http://<host>:8000" in item for item in messages)


def test_queue_uses_friendly_error_and_reschedules(
    tmp_path: Path, monkeypatch, caplog
) -> None:
    def fail(*args, **kwargs):
        raise httpx.ConnectError(
            "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
        )

    queue, _ = make_queue(tmp_path)
    queue.settings.paperless_enabled = True
    monkeypatch.setattr("app.paperless.upload_pdf", fail)
    caplog.set_level(logging.WARNING, logger="app.paperless")

    queue.enqueue("job-a", "/share/scans/a.pdf", "A")
    entry = queue._entries[0]
    started = time.time()
    queue._attempt(entry)

    assert entry["attempts"] == 1
    assert entry["next"] > started
    warnings = [record.getMessage() for record in caplog.records]
    assert len(warnings) == 1
    assert "Paperless-URL prüfen" in warnings[0]


def test_queue_notifies_once_after_eight_attempts(tmp_path: Path, monkeypatch) -> None:
    def fail(*args, **kwargs):
        raise httpx.ConnectError("Paperless nicht erreichbar")

    queue, _ = make_queue(tmp_path)
    queue.settings.paperless_enabled = True
    monkeypatch.setattr("app.paperless.upload_pdf", fail)
    calls: list[tuple] = []
    monkeypatch.setattr("app.paperless.notify", lambda *args: calls.append(args))

    queue.enqueue("job-a", "/share/scans/a.pdf", "A")
    entry = queue._entries[0]
    entry["attempts"] = 7

    queue._attempt(entry)
    queue._attempt(entry)

    assert len(calls) == 1
    assert entry["attempts"] == 9
    assert "mehrfach fehlgeschlagen" in calls[0][1]


def test_check_paperless_connection_accepts_valid_response(monkeypatch) -> None:
    calls: dict = {}

    def fake_get(url, **kwargs):
        calls["url"] = url
        calls.update(kwargs)
        return httpx.Response(200, json={"count": 0, "results": []})

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection("http://paperless.local:8000/", "geheim")

    assert ok is True
    assert message == "URL und Token sind gültig."
    assert calls["url"] == "http://paperless.local:8000/api/tags/"
    assert calls["headers"]["Authorization"] == "Token geheim"
    assert calls["params"] == {"page_size": 1}
    assert calls["follow_redirects"] is True


def test_check_paperless_connection_reports_existing_tag(monkeypatch) -> None:
    def fake_get(url, **kwargs):
        return httpx.Response(200, json={"count": 1, "results": [{"id": 7}]})

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection(
        "http://paperless.local:8000", "geheim", "DuplexScan"
    )

    assert ok is True
    assert "Tag „DuplexScan“ ist vorhanden" in message


def test_check_paperless_connection_reports_missing_tag(monkeypatch) -> None:
    def fake_get(url, **kwargs):
        assert kwargs["params"]["name__iexact"] == "DuplexScan"
        return httpx.Response(200, json={"count": 0, "results": []})

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection(
        "http://paperless.local:8000", "geheim", "DuplexScan"
    )

    assert ok is True
    assert "beim ersten Upload angelegt" in message


def test_check_paperless_connection_rejects_bad_token(monkeypatch) -> None:
    def fake_get(url, **kwargs):
        return httpx.Response(401, json={"detail": "Invalid token"})

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection("http://paperless.local:8000", "falsch")

    assert ok is False
    assert "Token" in message


def test_check_paperless_connection_rejects_missing_api(monkeypatch) -> None:
    def fake_get(url, **kwargs):
        return httpx.Response(404, json={"detail": "Not found"})

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection("http://paperless.local:8000", "geheim")

    assert ok is False
    assert "404" in message


def test_check_paperless_connection_rejects_non_json(monkeypatch) -> None:
    def fake_get(url, **kwargs):
        return httpx.Response(200, text="<html>Login</html>")

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection("http://paperless.local:8000", "geheim")

    assert ok is False
    assert "keine gültige API-Antwort" in message


def test_check_paperless_connection_maps_scheme_mismatch(monkeypatch) -> None:
    def fake_get(url, **kwargs):
        raise httpx.ConnectError(
            "[SSL: WRONG_VERSION_NUMBER] wrong version number (_ssl.c:1011)"
        )

    monkeypatch.setattr("app.paperless.httpx.get", fake_get)

    ok, message = check_paperless_connection("https://paperless.local:8000", "geheim")

    assert ok is False
    assert "http://<host>:8000" in message
