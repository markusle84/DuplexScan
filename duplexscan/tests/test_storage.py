from __future__ import annotations

from pathlib import Path

from app.models import Page
from app.storage import JobStore


def test_job_store_roundtrip(tmp_path: Path) -> None:
    store = JobStore(tmp_path / "jobs")
    job = store.create("/in/front.pdf", "/in/back.pdf", {"reverse_backs": True})
    assert job.status == "processing"
    job.pages = [Page(source="front", index=0), Page(source="back", index=0, included=False)]
    job.status = "review"
    store.save(job)

    loaded = store.load(job.id)
    assert loaded.status == "review"
    assert loaded.front_path == "/in/front.pdf"
    assert loaded.kept_pages == 1
    assert loaded.total_pages == 2
    assert loaded.settings["reverse_backs"] is True

    jobs = store.list()
    assert [item.id for item in jobs] == [job.id]


def test_job_store_delete(tmp_path: Path) -> None:
    store = JobStore(tmp_path / "jobs")
    job = store.create(None, None, {})
    store.delete(job.id)
    assert store.list() == []
