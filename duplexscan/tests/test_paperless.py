from __future__ import annotations

import json
from pathlib import Path

from app.config import Paths, Settings
from app.paperless import PaperlessQueue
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
