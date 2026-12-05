from __future__ import annotations

import json
import logging
import shutil
import threading
import uuid
from pathlib import Path
from typing import Any

from .models import Job, job_to_dict, utcnow

log = logging.getLogger(__name__)


class JobStore:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def job_dir(self, job_id: str) -> Path:
        return self.root / job_id

    def create(
        self,
        front_path: str | Path | None,
        back_path: str | Path | None,
        settings: dict[str, Any],
    ) -> Job:
        now = utcnow()
        job = Job(
            id=uuid.uuid4().hex[:12],
            created_at=now,
            updated_at=now,
            status="processing",
            front_path=str(front_path) if front_path else None,
            back_path=str(back_path) if back_path else None,
            settings=dict(settings),
        )
        self.job_dir(job.id).mkdir(parents=True, exist_ok=True)
        self.save(job)
        return job

    def save(self, job: Job) -> None:
        with self._lock:
            job.updated_at = utcnow()
            directory = self.job_dir(job.id)
            directory.mkdir(parents=True, exist_ok=True)
            tmp = directory / "job.json.tmp"
            tmp.write_text(
                json.dumps(job_to_dict(job), indent=2, ensure_ascii=False),
                "utf-8",
            )
            tmp.replace(directory / "job.json")

    def exists(self, job_id: str) -> bool:
        return (self.job_dir(job_id) / "job.json").exists()

    def load(self, job_id: str) -> Job:
        path = self.job_dir(job_id) / "job.json"
        if not path.exists():
            raise KeyError(job_id)
        return Job.from_dict(json.loads(path.read_text("utf-8")))

    def list(self) -> list[Job]:
        jobs: list[Job] = []
        if not self.root.exists():
            return jobs
        for directory in self.root.iterdir():
            if not directory.is_dir():
                continue
            path = directory / "job.json"
            if not path.exists():
                continue
            try:
                jobs.append(Job.from_dict(json.loads(path.read_text("utf-8"))))
            except Exception:
                log.warning("Job %s konnte nicht gelesen werden", directory.name, exc_info=True)
        jobs.sort(key=lambda job: job.created_at, reverse=True)
        return jobs

    def delete(self, job_id: str) -> None:
        shutil.rmtree(self.job_dir(job_id), ignore_errors=True)
