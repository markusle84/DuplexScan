from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields
from datetime import UTC, datetime
from typing import Any


def utcnow() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@dataclass
class Page:
    source: str
    index: int
    rotation: int = 0
    ink_ratio: float = 0.0
    classification: str = "content"
    included: bool = True

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Page:
        known = {item.name for item in fields(cls)}
        return cls(**{key: value for key, value in data.items() if key in known})


@dataclass
class Job:
    id: str
    created_at: str
    updated_at: str
    status: str
    front_path: str | None = None
    back_path: str | None = None
    pages: list[Page] = field(default_factory=list)
    settings: dict[str, Any] = field(default_factory=dict)
    output_path: str | None = None
    paperless_task: str | None = None
    paperless_document_id: int | None = None
    error: str | None = None
    note: str | None = None
    warning: str | None = None
    waiting_for: str | None = None
    page_count_front: int = 0
    page_count_back: int = 0
    removed_pages: int = 0

    @property
    def total_pages(self) -> int:
        return len(self.pages)

    @property
    def kept_pages(self) -> int:
        return sum(1 for page in self.pages if page.included)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> Job:
        pages = [Page.from_dict(page) for page in data.get("pages", [])]
        known = {item.name for item in fields(cls)}
        values = {key: value for key, value in data.items() if key in known and key != "pages"}
        values["pages"] = pages
        return cls(**values)


def job_to_dict(job: Job) -> dict[str, Any]:
    data = asdict(job)
    data["total_pages"] = job.total_pages
    data["kept_pages"] = job.kept_pages
    return data
