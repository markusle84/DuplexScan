from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import httpx

from app.config import Paths, Settings
from app.paperless import PaperlessQueue, describe_paperless_error, ensure_tag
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
