from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path

import pymupdf
from PIL import Image

from .models import Job, Page

log = logging.getLogger(__name__)


def build_sequence(
    front_count: int,
    back_count: int,
    reverse_backs: bool,
    rotate_backs: int,
) -> tuple[list[Page], str | None]:
    """Verschränkt Vorder- und Rückseiten zu einer Seitenfolge.

    Die Vorderseiten liegen in Lesereihenfolge vor (1, 3, 5, …). Die Rückseiten
    werden je nach körperlichem Wenden des Stapels umgekehrt (2, 4, 6, … oder
    6, 4, 2, …). Ein letztes einzelnes Vorderseitenblatt ist erlaubt.
    """
    backs = list(range(back_count))
    if reverse_backs:
        backs.reverse()

    warning: str | None = None
    if back_count > front_count:
        warning = f"Mehr Rückseiten ({back_count}) als Vorderseiten ({front_count})."
    elif front_count > back_count + 1:
        warning = (
            f"Mehr Vorderseiten ({front_count}) als erwartet "
            f"({back_count} Rückseiten + 1)."
        )

    pages: list[Page] = []
    for index in range(front_count):
        pages.append(Page(source="front", index=index))
        if index < back_count:
            pages.append(Page(source="back", index=backs[index], rotation=rotate_backs))
    for index in range(front_count, back_count):
        pages.append(Page(source="back", index=backs[index], rotation=rotate_backs))
    return pages, warning


def ink_ratio(
    doc: pymupdf.Document,
    index: int,
    dpi: int = 100,
    margin: float = 0.01,
    dark: int = 200,
) -> float:
    """Anteil dunkler Pixel einer Seite (0.0 bis 1.0)."""
    page = doc[index]
    pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csGRAY, alpha=False)
    image = Image.frombytes("L", (pixmap.width, pixmap.height), pixmap.samples)
    width, height = image.size
    mx, my = int(width * margin), int(height * margin)
    image = image.crop((mx, my, max(mx + 1, width - mx), max(my + 1, height - my)))
    histogram = image.histogram()
    total = sum(histogram)
    if total <= 0:
        return 0.0
    return sum(histogram[:dark]) / total


def analyze(
    front_doc: pymupdf.Document | None,
    back_doc: pymupdf.Document | None,
    pages: list[Page],
    blank_threshold: float,
    suspicious_threshold: float,
    detect_blanks: bool = True,
) -> None:
    for page in pages:
        doc = front_doc if page.source == "front" else back_doc
        if doc is None or page.index >= doc.page_count:
            page.classification = "blank"
            page.included = False
            continue
        if not detect_blanks:
            page.ink_ratio = 0.0
            page.classification = "content"
            page.included = True
            continue
        page.ink_ratio = round(ink_ratio(doc, page.index), 6)
        if page.ink_ratio <= blank_threshold:
            page.classification = "blank"
        elif page.ink_ratio <= suspicious_threshold:
            page.classification = "suspicious"
        else:
            page.classification = "content"
        page.included = page.classification != "blank"


def assemble(
    front_path: str | Path | None,
    back_path: str | Path | None,
    pages: list[Page],
    output_path: str | Path,
    include_all: bool = False,
) -> None:
    front = pymupdf.open(front_path) if front_path else None
    back = pymupdf.open(back_path) if back_path else None
    output = pymupdf.open()
    try:
        for page in pages:
            if not include_all and not page.included:
                continue
            source = front if page.source == "front" else back
            if source is None or page.index < 0 or page.index >= source.page_count:
                continue
            output.insert_pdf(
                source,
                from_page=page.index,
                to_page=page.index,
                rotate=page.rotation,
            )
        target = Path(output_path)
        target.parent.mkdir(parents=True, exist_ok=True)
        output.save(str(target), garbage=3, deflate=True)
    finally:
        output.close()
        if front is not None:
            front.close()
        if back is not None:
            back.close()


def render_thumbnail(
    pdf_path: str | Path,
    index: int,
    output_path: str | Path,
    dpi: int = 110,
) -> None:
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[index]
        pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
        pixmap.save(str(output_path))
    finally:
        doc.close()


def render_page_png(
    pdf_path: str | Path,
    index: int,
    rotation: int = 0,
    dpi: int = 110,
) -> bytes:
    doc = pymupdf.open(pdf_path)
    try:
        page = doc[index]
        if rotation % 360:
            page.set_rotation((page.rotation + rotation) % 360)
        pixmap = page.get_pixmap(dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
        return pixmap.tobytes("png")
    finally:
        doc.close()



def make_output_path(settings, job: Job) -> Path:
    created = datetime.fromisoformat(job.created_at).astimezone()
    folder = Path(settings.output_dir) / f"{created:%Y}" / f"{created:%m}"
    folder.mkdir(parents=True, exist_ok=True)
    base = f"{created:%Y-%m-%d_%H-%M}_{settings.filename_prefix}"
    path = folder / f"{base}.pdf"
    counter = 2
    while path.exists():
        path = folder / f"{base}_{counter}.pdf"
        counter += 1
    return path
