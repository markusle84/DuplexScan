from __future__ import annotations

from pathlib import Path

import pymupdf

from app.config import Settings
from app.models import Job
from app.pipeline import analyze, assemble, build_sequence, ink_ratio, make_output_path


def test_build_sequence_reversed() -> None:
    pages, warning = build_sequence(3, 3, reverse_backs=True, rotate_backs=180)
    assert warning is None
    assert [page.source for page in pages] == [
        "front",
        "back",
        "front",
        "back",
        "front",
        "back",
    ]
    assert [page.index for page in pages] == [0, 2, 1, 1, 2, 0]
    assert [page.rotation for page in pages if page.source == "back"] == [180, 180, 180]


def test_build_sequence_straight() -> None:
    pages, warning = build_sequence(2, 2, reverse_backs=False, rotate_backs=0)
    assert warning is None
    assert [page.index for page in pages] == [0, 0, 1, 1]


def test_build_sequence_last_front_only() -> None:
    pages, warning = build_sequence(3, 2, reverse_backs=False, rotate_backs=0)
    assert warning is None
    assert len(pages) == 5
    assert pages[-1].source == "front"


def test_build_sequence_warns_on_mismatch() -> None:
    _, warning = build_sequence(4, 2, reverse_backs=False, rotate_backs=0)
    assert warning is not None
    _, warning = build_sequence(1, 3, reverse_backs=False, rotate_backs=0)
    assert warning is not None


def test_ink_ratio_and_blank_detection(pdf_factory) -> None:
    path = pdf_factory("mixed.pdf", ["Inhalt", None])
    doc = pymupdf.open(path)
    try:
        assert ink_ratio(doc, 0) > 0.1
        assert ink_ratio(doc, 1) < 0.001
    finally:
        doc.close()

    front = pymupdf.open(path)
    try:
        pages, _ = build_sequence(2, 0, reverse_backs=False, rotate_backs=0)
        analyze(front, None, pages, blank_threshold=0.001, suspicious_threshold=0.005)
        assert pages[0].classification == "content"
        assert pages[0].included is True
        assert pages[1].classification == "blank"
        assert pages[1].included is False
    finally:
        front.close()


def test_analyze_without_blank_detection_keeps_pages(pdf_factory) -> None:
    path = pdf_factory("mixed-no-blank.pdf", ["Inhalt", None])
    front = pymupdf.open(path)
    try:
        pages, _ = build_sequence(2, 0, reverse_backs=False, rotate_backs=0)
        analyze(
            front,
            None,
            pages,
            blank_threshold=0.001,
            suspicious_threshold=0.005,
            detect_blanks=False,
        )
        assert all(page.classification == "content" for page in pages)
        assert all(page.included for page in pages)
        assert all(page.ink_ratio == 0.0 for page in pages)
    finally:
        front.close()


def test_assemble_interleaves_and_rotates(pdf_factory, tmp_path: Path) -> None:
    front_path = pdf_factory("front.pdf", ["F1", "F2", "F3"])
    back_path = pdf_factory("back.pdf", ["B1", "B2", "B3"])
    pages, _ = build_sequence(3, 3, reverse_backs=True, rotate_backs=180)

    front = pymupdf.open(front_path)
    back = pymupdf.open(back_path)
    try:
        analyze(front, back, pages, blank_threshold=0.001, suspicious_threshold=0.005)
    finally:
        front.close()
        back.close()

    output = tmp_path / "out.pdf"
    assemble(front_path, back_path, pages, output)

    doc = pymupdf.open(output)
    try:
        assert doc.page_count == 6
        labels = [doc[index].get_text().strip() for index in range(doc.page_count)]
        assert labels == ["F1", "B3", "F2", "B2", "F3", "B1"]
        assert doc[1].rotation == 180
        assert doc[0].rotation == 0
    finally:
        doc.close()


def test_assemble_removes_blank_pages(pdf_factory, tmp_path: Path) -> None:
    front_path = pdf_factory("front.pdf", ["F1", None, "F3"])
    back_path = pdf_factory("back.pdf", ["B1", "B2", "B3"])
    pages, _ = build_sequence(3, 3, reverse_backs=False, rotate_backs=0)

    front = pymupdf.open(front_path)
    back = pymupdf.open(back_path)
    try:
        analyze(front, back, pages, blank_threshold=0.001, suspicious_threshold=0.005)
    finally:
        front.close()
        back.close()

    output = tmp_path / "out.pdf"
    assemble(front_path, back_path, pages, output)
    doc = pymupdf.open(output)
    try:
        assert doc.page_count == 5
        labels = [doc[index].get_text().strip() for index in range(doc.page_count)]
        assert labels == ["F1", "B1", "B2", "F3", "B3"]
    finally:
        doc.close()


def test_make_output_path(tmp_path: Path) -> None:
    settings = Settings(output_dir=str(tmp_path), filename_prefix="scan")
    job = Job(
        id="abc",
        created_at="2026-12-04T10:15:00+00:00",
        updated_at="2026-12-04T10:15:00+00:00",
        status="review",
    )
    first = make_output_path(settings, job)
    assert first.parent.name == "12"
    assert first.parent.parent.name == "2026"
    assert first.name.startswith("2026-12-04_")
    assert first.name.endswith("_scan.pdf")
    first.write_bytes(b"%PDF-1.4")
    second = make_output_path(settings, job)
    assert second.name.endswith("_scan_2.pdf")
