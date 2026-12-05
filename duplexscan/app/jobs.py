from __future__ import annotations

import logging
import re
import shutil
import threading
import time
from pathlib import Path
from typing import Any

import pymupdf

from .config import Paths, Settings, save_settings
from .models import Job, Page, utcnow
from .notify import dismiss, notify
from .pipeline import analyze, assemble, build_sequence, make_output_path
from .storage import JobStore

log = logging.getLogger(__name__)

PDF_SUFFIXES = {".pdf"}


def _pdfs(folder: Path) -> list[Path]:
    if not folder.is_dir():
        return []
    files = [
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in PDF_SUFFIXES
    ]
    files.sort(key=lambda path: path.stat().st_mtime)
    return files


def _unique(path: Path) -> Path:
    if not path.exists():
        return path
    stem, suffix = path.stem, path.suffix
    counter = 2
    while True:
        candidate = path.with_name(f"{stem}_{counter}{suffix}")
        if not candidate.exists():
            return candidate
        counter += 1


class JobManager:
    """Paart FTP-Uploads, hält unsichere Aufträge an und speichert Ergebnisse."""

    def __init__(
        self,
        paths: Paths,
        store: JobStore,
        settings: Settings,
        on_settings_saved=None,
    ):
        self.paths = paths
        self.store = store
        self.settings = settings
        self.on_settings_saved = on_settings_saved
        self.paperless = None  # wird von der App gesetzt
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._single_since: dict[str, float] = {}
        self._ftp_seen: dict[str, tuple[int, float]] = {}
        self._last_cleanup = 0.0
        self._last_activity: str | None = None

    # ------------------------------------------------------------------ Start

    def start(self) -> None:
        self.paths.ensure()
        self._thread = threading.Thread(target=self._watch, name="job-watcher", daemon=True)
        self._thread.start()
        self.try_pair()

    def stop(self) -> None:
        self._stop.set()

    @property
    def last_activity(self) -> str | None:
        return self._last_activity

    # ------------------------------------------------------------------- FTP

    def handle_ftp_file(self, path: Path) -> None:
        path = Path(path)
        if path.suffix.lower() not in PDF_SUFFIXES:
            log.info("Ignoriere FTP-Datei ohne PDF-Endung: %s", path)
            return
        side = path.parent.name
        if side not in ("front", "back"):
            log.warning("FTP-Datei außerhalb von front/back: %s", path)
            return
        target_dir = self.paths.inbox / side
        target_dir.mkdir(parents=True, exist_ok=True)
        target = _unique(target_dir / f"{int(time.time())}_{path.name}")
        try:
            shutil.move(str(path), target)
        except FileNotFoundError:
            return
        self._last_activity = utcnow()
        log.info("FTP-Upload übernommen: %s -> %s", path.name, target)
        if self._complete_waiting_job(side, target):
            return
        self.try_pair()

    # --------------------------------------------------------------- Paarung

    def try_pair(self) -> None:
        with self._lock:
            while True:
                fronts = _pdfs(self.paths.inbox / "front")
                backs = _pdfs(self.paths.inbox / "back")
                if not fronts or not backs:
                    return
                job = self._create_job(fronts[0], backs[0])
                self._start_processing(job.id)

    def _create_job(self, front: Path, back: Path) -> Job:
        job = self.store.create(front, back, self._job_settings())
        directory = self.store.job_dir(job.id)
        front_target = directory / "front.pdf"
        back_target = directory / "back.pdf"
        shutil.move(str(front), front_target)
        shutil.move(str(back), back_target)
        job.front_path = str(front_target)
        job.back_path = str(back_target)
        self.store.save(job)
        self._single_since.pop(str(front), None)
        self._single_since.pop(str(back), None)
        return job

    def _create_single_job(self, source: Path, side: str) -> Job:
        job = self.store.create(
            source if side == "front" else None,
            source if side == "back" else None,
            self._job_settings(),
        )
        directory = self.store.job_dir(job.id)
        target = directory / f"{side}.pdf"
        shutil.move(str(source), target)
        if side == "front":
            job.front_path = str(target)
        else:
            job.back_path = str(target)
        job.waiting_for = "back" if side == "front" else "front"
        self.store.save(job)
        return job

    def _complete_waiting_job(self, side: str, source: Path) -> bool:
        """Hängt eine nachgereichte Seite an den passenden angehaltenen Auftrag."""
        with self._lock:
            waiting = [
                job
                for job in self.store.list()
                if job.status == "review" and job.waiting_for == side
            ]
            if not waiting:
                return False
            job = waiting[0]
            target = self.store.job_dir(job.id) / f"{side}.pdf"
            if target.exists():
                target.unlink()
            shutil.move(str(source), target)
            if side == "front":
                job.front_path = str(target)
            else:
                job.back_path = str(target)
            job.waiting_for = None
            job.status = "processing"
            self.store.save(job)
            log.info("Nachgereichte Seite %s an Auftrag %s gehängt", side, job.id)
        self._start_processing(job.id)
        return True

    def _job_settings(self) -> dict[str, Any]:
        return {
            "reverse_backs": bool(self.settings.reverse_backs),
            "rotate_backs": int(self.settings.rotate_backs),
            "blank_threshold": float(self.settings.blank_threshold),
            "suspicious_threshold": float(self.settings.suspicious_threshold),
            "blank_detection_enabled": bool(self.settings.blank_detection_enabled),
        }

    def _start_processing(self, job_id: str) -> None:
        thread = threading.Thread(
            target=self._process,
            args=(job_id,),
            name=f"job-{job_id}",
            daemon=True,
        )
        thread.start()

    # ------------------------------------------------------------ Verarbeitung

    def _process(self, job_id: str) -> None:
        try:
            job = self.store.load(job_id)
            job = self._analyze_job(job)
            reasons = self._hold_reasons(job)
            with self._lock:
                if not self.store.exists(job_id):
                    log.info("Auftrag %s wurde während der Verarbeitung gelöscht", job_id)
                    return
                if reasons:
                    job.status = "review"
                    job.note = "; ".join(reasons)
                    self.store.save(job)
                else:
                    job.status = "processing"
                    self.store.save(job)
            if reasons:
                self._notify_hold(job, reasons)
            else:
                self.finalize(job.id)
        except Exception as exc:
            if not self.store.exists(job_id):
                log.info("Auftrag %s wurde während der Verarbeitung gelöscht", job_id)
                return
            log.exception("Auftrag %s konnte nicht verarbeitet werden", job_id)
            try:
                job = self.store.load(job_id)
                job.status = "error"
                job.error = str(exc)
                self.store.save(job)
            except Exception:
                pass
            notify(
                "DuplexScan: Fehler",
                f"Auftrag `{job_id}` konnte nicht verarbeitet werden: {exc}",
                f"duplexscan_job_{job_id}",
            )

    def _analyze_job(self, job: Job) -> Job:
        reverse = bool(job.settings.get("reverse_backs", True))
        rotate = int(job.settings.get("rotate_backs", 0) or 0)
        blank = float(job.settings.get("blank_threshold", 0.001))
        suspicious = float(job.settings.get("suspicious_threshold", 0.005))
        detect_blanks = bool(job.settings.get("blank_detection_enabled", True))

        front = pymupdf.open(job.front_path) if job.front_path else None
        back = pymupdf.open(job.back_path) if job.back_path else None
        try:
            front_count = front.page_count if front is not None else 0
            back_count = back.page_count if back is not None else 0
            if front_count + back_count == 0:
                raise ValueError("Die PDFs enthalten keine Seiten.")
            pages, warning = build_sequence(front_count, back_count, reverse, rotate)
            analyze(front, back, pages, blank, suspicious, detect_blanks=detect_blanks)
            if (
                warning is None
                and front_count == back_count + 1
                and pages
                and pages[-1].source == "front"
                and pages[-1].classification != "blank"
            ):
                warning = (
                    "Mehr Vorderseiten als Rückseiten – die letzte Vorderseite "
                    "hat kein Gegenstück."
                )
            job.pages = pages
            job.page_count_front = front_count
            job.page_count_back = back_count
            job.removed_pages = sum(1 for page in pages if not page.included)
            job.warning = warning
            job.error = None
            if job.front_path and job.back_path:
                job.waiting_for = None
        finally:
            if front is not None:
                front.close()
            if back is not None:
                back.close()
        return job

    def _hold_reasons(self, job: Job) -> list[str]:
        reasons: list[str] = []
        if not self.settings.calibrated:
            reasons.append("Kalibrierung steht noch aus")
        if not job.front_path or not job.back_path:
            reasons.append("Es liegt nur eine Seite des Stapels vor")
        if job.warning:
            reasons.append(job.warning)
        if job.kept_pages == 0:
            reasons.append("Keine Seite mit erkennbarem Inhalt")
        if not self.settings.auto_save:
            reasons.append("Automatisches Speichern ist ausgeschaltet")
        return reasons

    def _notify_hold(self, job: Job, reasons: list[str]) -> None:
        notify(
            "DuplexScan: Prüfung nötig",
            "Der Scan wurde angehalten:\n"
            + "\n".join(f"• {reason}" for reason in reasons)
            + "\n\nÖffne DuplexScan in der Seitenleiste von Home Assistant.",
            f"duplexscan_job_{job.id}",
        )

    # ---------------------------------------------------------------- Aktionen

    def recompute(self, job_id: str, reverse: bool, rotate: int) -> Job:
        with self._lock:
            job = self.store.load(job_id)
            job.settings["reverse_backs"] = bool(reverse)
            job.settings["rotate_backs"] = 180 if int(rotate) % 360 == 180 else 0
            job = self._analyze_job(job)
            if job.status == "error":
                job.status = "review"
            self.store.save(job)
            return job

    def toggle_page(self, job_id: str, index: int) -> Job:
        with self._lock:
            job = self.store.load(job_id)
            if index < 0 or index >= len(job.pages):
                raise KeyError(index)
            job.pages[index].included = not job.pages[index].included
            self.store.save(job)
            return job

    def attach(self, job_id: str, side: str, uploaded: Path) -> Job:
        if side not in ("front", "back"):
            raise ValueError("Unbekannte Seite.")
        with self._lock:
            job = self.store.load(job_id)
            target = self.store.job_dir(job.id) / f"{side}.pdf"
            if target.exists():
                target.unlink()
            shutil.move(str(uploaded), target)
            if side == "front":
                job.front_path = str(target)
            else:
                job.back_path = str(target)
            job.waiting_for = None
            job = self._analyze_job(job)
            reasons = self._hold_reasons(job)
            if reasons:
                job.status = "review"
                job.note = "; ".join(reasons)
                self.store.save(job)
                self._notify_hold(job, reasons)
            else:
                job.status = "processing"
                self.store.save(job)
        if job.status == "processing":
            self.finalize(job.id)
            job = self.store.load(job.id)
        return job

    def save_review(
        self,
        job_id: str,
        reverse: bool,
        rotate: int,
        calibrate: bool,
    ) -> Job:
        with self._lock:
            job = self.store.load(job_id)
            changed = (
                bool(job.settings.get("reverse_backs", True)) != bool(reverse)
                or int(job.settings.get("rotate_backs", 0) or 0)
                != (180 if int(rotate) % 360 == 180 else 0)
            )
            if changed:
                job.settings["reverse_backs"] = bool(reverse)
                job.settings["rotate_backs"] = 180 if int(rotate) % 360 == 180 else 0
                job = self._analyze_job(job)
            if calibrate and job.front_path and job.back_path:
                self._apply_calibration(job)
            self.store.save(job)
        return self.finalize(job.id)

    def _apply_calibration(self, job: Job) -> None:
        self.settings.reverse_backs = bool(job.settings.get("reverse_backs", True))
        self.settings.rotate_backs = int(job.settings.get("rotate_backs", 0) or 0)
        self.settings.calibrated = True
        self.settings.normalize()
        if self.on_settings_saved is not None:
            self.on_settings_saved()
        else:
            save_settings(self.paths, self.settings)
        log.info(
            "Kalibrierung übernommen: reverse=%s rotate=%s",
            self.settings.reverse_backs,
            self.settings.rotate_backs,
        )

    def finalize(self, job_id: str) -> Job:
        with self._lock:
            job = self.store.load(job_id)
            if not job.pages:
                raise ValueError("Der Auftrag hat keine Seiten.")
            output = make_output_path(self.settings, job)
            assemble(job.front_path, job.back_path, job.pages, output)
            job.output_path = str(output)
            job.status = "saved"
            job.note = None
            job.error = None
            job.removed_pages = sum(1 for page in job.pages if not page.included)
            self.store.save(job)
        log.info("Auftrag %s gespeichert: %s", job.id, output)
        dismiss(f"duplexscan_job_{job.id}")
        if self.paperless is not None and self.settings.paperless_enabled:
            self.paperless.enqueue(
                job.id,
                str(output),
                f"{self.settings.filename_prefix} {job.created_at[:10]}",
            )
        return job

    def discard(self, job_id: str) -> Job:
        with self._lock:
            job = self.store.load(job_id)
            job.status = "discarded"
            self.store.save(job)
        dismiss(f"duplexscan_job_{job_id}")
        return job

    def delete(self, job_id: str) -> None:
        """Löscht einen Auftrag samt Originalen und fertigem PDF endgültig."""
        if not re.fullmatch(r"[0-9A-Za-z_-]+", job_id):
            raise KeyError(job_id)
        with self._lock:
            job = self.store.load(job_id)
            if self.paperless is not None:
                self.paperless.cancel(job_id)
            if job.output_path:
                try:
                    Path(job.output_path).unlink(missing_ok=True)
                except OSError:
                    log.warning(
                        "Ergebnis-PDF konnte nicht gelöscht werden: %s",
                        job.output_path,
                        exc_info=True,
                    )
            self.store.delete(job_id)
        dismiss(f"duplexscan_job_{job_id}")
        log.info("Auftrag %s gelöscht", job_id)

    # ------------------------------------------------------------------ Watch

    def _watch(self) -> None:
        while not self._stop.wait(20):
            try:
                self._sweep_ftp()
                self._check_single_sided()
                self._maybe_cleanup()
            except Exception:
                log.exception("Hintergrundprüfung fehlgeschlagen")

    def _sweep_ftp(self) -> None:
        """Sicherheitsnetz für Clients, die nach dem Upload umbenennen."""
        now = time.time()
        for side in ("front", "back"):
            for path in _pdfs(self.paths.ftp / side):
                try:
                    stat = path.stat()
                except FileNotFoundError:
                    continue
                key = str(path)
                previous = self._ftp_seen.get(key)
                if previous and previous[0] == stat.st_size and now - stat.st_mtime > 60:
                    self._ftp_seen.pop(key, None)
                    log.info("FTP-Datei ohne Callback gefunden: %s", path)
                    self.handle_ftp_file(path)
                else:
                    self._ftp_seen[key] = (stat.st_size, now)

    def _check_single_sided(self) -> None:
        timeout = self.settings.single_sided_timeout * 60
        if timeout <= 0:
            return
        now = time.time()
        with self._lock:
            for side, other in (("front", "back"), ("back", "front")):
                files = _pdfs(self.paths.inbox / side)
                counterparts = _pdfs(self.paths.inbox / other)
                for path in files:
                    self._single_since.setdefault(str(path), now)
                if not files or counterparts:
                    continue
                oldest = files[0]
                key = str(oldest)
                if now - self._single_since.get(key, now) < timeout:
                    continue
                job = self._create_single_job(oldest, side)
                self._single_since.pop(key, None)
                log.info("Einseitiger Auftrag nach Timeout angehalten: %s", job.id)
                self._start_processing(job.id)

    def _maybe_cleanup(self) -> None:
        days = self.settings.retention_days
        if days <= 0 or time.time() - self._last_cleanup < 3600:
            return
        self._last_cleanup = time.time()
        cutoff = time.time() - days * 86400
        for job in self.store.list():
            if job.status not in ("saved", "discarded", "error"):
                continue
            directory = self.store.job_dir(job.id)
            try:
                if directory.stat().st_mtime < cutoff:
                    shutil.rmtree(directory, ignore_errors=True)
                    log.info("Alten Auftrag aufgeräumt: %s", job.id)
            except FileNotFoundError:
                continue

    # ------------------------------------------------------------------- Infos

    def pending(self) -> dict[str, int]:
        return {
            "front": len(_pdfs(self.paths.inbox / "front")),
            "back": len(_pdfs(self.paths.inbox / "back")),
        }

    def preview_pages(self, job_id: str) -> list[Page]:
        return self.store.load(job_id).pages
