from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest


def make_pdf(path: Path, labels: list[str | None]) -> Path:
    """Erzeugt ein PDF; None steht für eine leere Seite."""
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    try:
        for label in labels:
            page = doc.new_page(width=595, height=842)
            if label is None:
                continue
            page.insert_text((72, 100), label, fontsize=28)
            page.draw_rect(
                pymupdf.Rect(100, 200, 480, 700),
                color=(0, 0, 0),
                fill=(0.2, 0.2, 0.2),
            )
        doc.save(str(path))
    finally:
        doc.close()
    return path


@pytest.fixture
def pdf_factory(tmp_path: Path):
    def factory(name: str, labels: list[str | None]) -> Path:
        return make_pdf(tmp_path / name, labels)

    return factory
