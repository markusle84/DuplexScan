from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pymupdf
import pytest

from app.config import Paths, Settings
from app.jobs import JobManager
from app.storage import JobStore

from .conftest import make_pdf


def wait_for(predicate, timeout: float = 8.0):
    deadline = time.time() + timeout
    while time.time() < deadline:
        result = predicate()
        if result:
            return result
        time.sleep(0.05)
    raise AssertionError("Zeitüberschreitung beim Warten auf den Auftrag")


def make_manager(tmp_path: Path, **settings_kwargs) -> tuple[JobManager, JobStore, Settings, Paths]:
    paths = Paths(data=tmp_path / "data", share=tmp_path / "share")
    paths.ensure()
    values = {
        "output_dir": str(paths.share / "scans"),
        "calibrated": True,
        "auto_save": True,
    }
    values.update(settings_kwargs)
    settings = Settings(**values)
    settings.normalize()
    store = JobStore(paths.jobs)
    manager = JobManager(paths, store, settings)
    return manager, store, settings, paths


def test_pairing_saves_interleaved_pdf(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1", "B2"])

    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "saved"), None))

    assert job.output_path is not None
    assert Path(job.output_path).exists()
    assert job.page_count_front == 2
    assert job.page_count_back == 2
    assert job.total_pages == 4
    doc = pymupdf.open(job.output_path)
    try:
        assert doc.page_count == 4
        assert [doc[index].get_text().strip() for index in range(4)] == [
            "F1",
            "B2",
            "F2",
            "B1",
        ]
    finally:
        doc.close()
    assert not list((paths.inbox / "front").glob("*.pdf"))
    assert not list((paths.inbox / "back").glob("*.pdf"))


def test_blank_detection_disabled_keeps_blank_pages(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path, blank_detection_enabled=False)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", None])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1", "B2"])

    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "saved"), None))

    assert job.settings["blank_detection_enabled"] is False
    assert job.removed_pages == 0
    doc = pymupdf.open(job.output_path)
    try:
        assert doc.page_count == 4
        assert [doc[index].get_text().strip() for index in range(4)] == [
            "F1",
            "B2",
            "",
            "B1",
        ]
    finally:
        doc.close()


def test_first_job_is_held_for_calibration(tmp_path: Path) -> None:
    manager, store, settings, paths = make_manager(tmp_path, calibrated=False)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1"])

    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "review"), None))
    assert "Kalibrierung" in (job.note or "")
    assert job.output_path is None
    assert settings.calibrated is False


def test_mismatch_is_held(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2", "F3", "F4"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1", "B2"])

    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "review"), None))
    assert job.warning
    assert job.status == "review"


def test_missing_last_back_is_held(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2", "F3"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1", "B2"])

    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "review"), None))
    assert job.warning
    assert "kein Gegenstück" in (job.warning or "")
    assert job.status == "review"


def test_single_sided_timeout_creates_review_job(tmp_path: Path) -> None:
    manager, store, settings, paths = make_manager(tmp_path)
    front = make_pdf(paths.inbox / "front" / "V1.pdf", ["F1"])
    settings.single_sided_timeout = 1
    manager._single_since[str(front)] = time.time() - 120

    manager._check_single_sided()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "review"), None))
    assert job.front_path is not None
    assert job.back_path is None
    assert "nur eine Seite" in (job.note or "")


def test_attach_back_completes_job(tmp_path: Path) -> None:
    manager, store, settings, paths = make_manager(tmp_path)
    front = make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2"])
    settings.single_sided_timeout = 1
    manager._single_since[str(front)] = time.time() - 120
    manager._check_single_sided()
    held = wait_for(
        lambda: next((item for item in store.list() if item.status == "review"), None)
    )

    back = make_pdf(tmp_path / "upload" / "H1.pdf", ["B1", "B2"])
    job = manager.attach(held.id, "back", back)
    assert job.status == "saved"
    doc = pymupdf.open(job.output_path)
    try:
        assert doc.page_count == 4
    finally:
        doc.close()


def test_late_ftp_back_completes_waiting_job(tmp_path: Path) -> None:
    manager, store, settings, paths = make_manager(tmp_path)
    front = make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2"])
    settings.single_sided_timeout = 1
    manager._single_since[str(front)] = time.time() - 120
    manager._check_single_sided()
    held = wait_for(
        lambda: next((item for item in store.list() if item.status == "review"), None)
    )

    back = make_pdf(paths.ftp / "back" / "H1.pdf", ["B1", "B2"])
    manager.handle_ftp_file(back)
    job = wait_for(lambda: store.load(held.id).status == "saved" and store.load(held.id))

    assert job.waiting_for is None
    assert job.page_count_back == 2
    doc = pymupdf.open(job.output_path)
    try:
        assert doc.page_count == 4
    finally:
        doc.close()


def test_toggle_and_save_review(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path, calibrated=False)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1", "B2"])
    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "review"), None))

    manager.toggle_page(job.id, 1)
    job = store.load(job.id)
    assert job.pages[1].included is False

    saved = manager.save_review(job.id, reverse=True, rotate=0, calibrate=True)
    assert saved.status == "saved"
    assert saved.kept_pages == 3
    assert saved.output_path and Path(saved.output_path).exists()


def test_single_sided_save_does_not_calibrate(tmp_path: Path) -> None:
    manager, store, settings, paths = make_manager(tmp_path, calibrated=False)
    front = make_pdf(paths.inbox / "front" / "V1.pdf", ["F1", "F2"])
    settings.single_sided_timeout = 1
    manager._single_since[str(front)] = time.time() - 120
    manager._check_single_sided()
    held = wait_for(
        lambda: next((item for item in store.list() if item.status == "review"), None)
    )

    saved = manager.save_review(held.id, reverse=True, rotate=0, calibrate=True)
    assert saved.status == "saved"
    assert settings.calibrated is False


def test_sweep_picks_up_orphan_ftp_file(tmp_path: Path) -> None:
    manager, _, _, paths = make_manager(tmp_path)
    path = make_pdf(paths.ftp / "front" / "V1.pdf", ["F1"])
    old = time.time() - 120
    os.utime(path, (old, old))

    manager._sweep_ftp()
    assert path.exists()
    manager._sweep_ftp()
    assert not path.exists()
    assert len(list((paths.inbox / "front").glob("*.pdf"))) == 1


def test_discard(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1"])
    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "saved"), None))
    discarded = manager.discard(job.id)
    assert discarded.status == "discarded"


def test_delete_removes_job_files_and_output(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1"])
    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "saved"), None))
    output = Path(job.output_path)
    assert output.exists()

    manager.delete(job.id)

    assert store.list() == []
    assert not store.job_dir(job.id).exists()
    assert not output.exists()


def test_delete_review_job(tmp_path: Path) -> None:
    manager, store, _, paths = make_manager(tmp_path, calibrated=False)
    make_pdf(paths.inbox / "front" / "V1.pdf", ["F1"])
    make_pdf(paths.inbox / "back" / "H1.pdf", ["B1"])
    manager.try_pair()
    job = wait_for(lambda: next((item for item in store.list() if item.status == "review"), None))

    manager.delete(job.id)

    assert store.list() == []
    assert not store.job_dir(job.id).exists()


def test_delete_unknown_job_raises(tmp_path: Path) -> None:
    manager, _, _, _ = make_manager(tmp_path)
    with pytest.raises(KeyError):
        manager.delete("000000000000")
    with pytest.raises(KeyError):
        manager.delete("../outside")


def test_delete_processing_job_does_not_resurrect(tmp_path: Path, monkeypatch) -> None:
    manager, store, _, _ = make_manager(tmp_path)
    started = threading.Event()
    release = threading.Event()

    def slow_analyze(job):
        started.set()
        release.wait(5)
        return job

    monkeypatch.setattr(manager, "_analyze_job", slow_analyze)
    job = store.create(None, None, {})
    thread = threading.Thread(target=manager._process, args=(job.id,), daemon=True)
    thread.start()
    assert started.wait(5)

    manager.delete(job.id)
    release.set()
    thread.join(5)

    assert not thread.is_alive()
    assert store.list() == []
    assert not store.job_dir(job.id).exists()
