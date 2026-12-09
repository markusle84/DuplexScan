from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from dataclasses import fields, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .config import (
    APP_NAME,
    APP_VERSION,
    Paths,
    Settings,
    default_paths,
    load_settings,
    save_settings,
    validate_paperless_url,
)
from .ftp_server import FtpServer
from .jobs import JobManager
from .models import Job, Page
from .network import detect_host_ip
from .notify import notify
from .paperless import PaperlessQueue, check_paperless_connection
from .pipeline import render_page_png
from .storage import JobStore

log = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(BASE_DIR / "templates"))

STATUS_LABELS = {
    "processing": "Wird verarbeitet",
    "review": "Prüfung nötig",
    "saved": "Gespeichert",
    "discarded": "Verworfen",
    "error": "Fehler",
}


def _format_datetime(value: str | None) -> str:
    if not value:
        return "–"
    try:
        return datetime.fromisoformat(value).astimezone().strftime("%d.%m.%Y %H:%M")
    except ValueError:
        return value


def _status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status)


def _page_label(page: Page) -> str:
    return "Vorderseite" if page.source == "front" else "Rückseite"


def _page_badge(page: Page) -> str:
    return {"blank": "Leer", "suspicious": "Auffällig"}.get(page.classification, "Inhalt")


templates.env.filters["dt"] = _format_datetime
templates.env.filters["status_label"] = _status_label
templates.env.filters["page_label"] = _page_label
templates.env.filters["page_badge"] = _page_badge


def _context(request: Request, **extra: Any) -> dict[str, Any]:
    ingress = getattr(request.state, "ingress_path", "")
    base = {
        "request": request,
        "ingress": ingress,
        "app_name": APP_NAME,
        "app_version": APP_VERSION,
        "calibrated": request.app.state.settings.calibrated,
        "ftp_running": request.app.state.ftp.running,
    }
    base.update(extra)
    return base


def _job_entries(job: Job) -> list[dict[str, Any]]:
    entries = []
    for position, page in enumerate(job.pages, start=1):
        entries.append(
            {
                "index": position - 1,
                "position": position,
                "page": page,
                "label": _page_label(page),
                "source_number": page.index + 1,
                "badge": _page_badge(page),
            }
        )
    return entries


def _redirect(request: Request, path: str) -> RedirectResponse:
    ingress = getattr(request.state, "ingress_path", "")
    return RedirectResponse(f"{ingress}{path}", status_code=303)


@asynccontextmanager
async def lifespan(app: FastAPI):
    paths: Paths = default_paths()
    paths.ensure()
    settings = load_settings(paths)
    store = JobStore(paths.jobs)

    def persist_settings() -> None:
        save_settings(paths, settings)

    manager = JobManager(paths, store, settings, persist_settings)
    queue = PaperlessQueue(paths, settings, store)
    manager.paperless = queue
    ftp = FtpServer(paths, settings, manager.handle_ftp_file)

    app.state.paths = paths
    app.state.settings = settings
    app.state.store = store
    app.state.manager = manager
    app.state.paperless = queue
    app.state.ftp = ftp

    def restart_ftp() -> None:
        app.state.ftp.stop()
        server = FtpServer(paths, settings, manager.handle_ftp_file)
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                server.start()
                app.state.ftp = server
                return
            except Exception as exc:
                last_error = exc
                log.warning("FTP-Neustart fehlgeschlagen (Versuch %s)", attempt + 1)
                time.sleep(0.5)
        log.error("FTP-Server konnte nicht neu gestartet werden: %s", last_error)
        notify(
            "DuplexScan: FTP-Fehler",
            f"Der FTP-Server konnte nicht starten: {last_error}",
            "duplexscan_ftp",
        )

    app.state.restart_ftp = restart_ftp

    try:
        ftp.start()
    except Exception as exc:
        log.exception("FTP-Server konnte nicht starten")
        notify(
            "DuplexScan: FTP-Fehler",
            f"Der FTP-Server konnte nicht starten: {exc}",
            "duplexscan_ftp",
        )

    queue.start()
    manager.start()
    log.info("%s %s gestartet", APP_NAME, APP_VERSION)
    try:
        yield
    finally:
        manager.stop()
        app.state.ftp.stop()
        queue.stop()


app = FastAPI(title=APP_NAME, version=APP_VERSION, lifespan=lifespan, docs_url=None, redoc_url=None)
app.mount("/static", StaticFiles(directory=str(BASE_DIR / "static")), name="static")


@app.middleware("http")
async def ingress_middleware(request: Request, call_next):
    request.state.ingress_path = (request.headers.get("X-Ingress-Path") or "").rstrip("/")
    return await call_next(request)


@app.get("/healthz")
def healthz():
    return {"status": "ok", "version": APP_VERSION}


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    manager: JobManager = request.app.state.manager
    settings: Settings = request.app.state.settings
    jobs = request.app.state.store.list()[:50]
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context=_context(
            request,
            jobs=jobs,
            pending=manager.pending(),
            last_activity=manager.last_activity,
            settings=settings,
            host_ip=detect_host_ip(),
            deleted=request.query_params.get("deleted"),
        ),
    )


@app.post("/pair")
def pair_now(request: Request):
    request.app.state.manager.try_pair()
    return _redirect(request, "/")


@app.get("/jobs/{job_id}", response_class=HTMLResponse)
def job_detail(request: Request, job_id: str):
    try:
        job = request.app.state.store.load(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    return templates.TemplateResponse(
        request=request,
        name="job.html",
        context=_context(
            request,
            job=job,
            entries=_job_entries(job),
            job_reverse=bool(job.settings.get("reverse_backs", True)),
            job_rotate=int(job.settings.get("rotate_backs", 0) or 0),
        ),
    )


@app.get("/jobs/{job_id}/pages/{index}.png")
def job_page_image(request: Request, job_id: str, index: int):
    try:
        job = request.app.state.store.load(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    if index < 0 or index >= len(job.pages):
        raise HTTPException(status_code=404, detail="Seite nicht gefunden")
    page = job.pages[index]
    source = job.front_path if page.source == "front" else job.back_path
    if not source or not Path(source).exists():
        raise HTTPException(status_code=404, detail="Quelle nicht gefunden")
    try:
        data = render_page_png(source, page.index, page.rotation)
    except Exception:
        log.warning("Vorschau für %s/%s fehlgeschlagen", job_id, index, exc_info=True)
        raise HTTPException(status_code=500, detail="Vorschau fehlgeschlagen") from None
    return Response(content=data, media_type="image/png", headers={"Cache-Control": "no-store"})


@app.post("/jobs/{job_id}/pages/{index}/toggle")
def job_page_toggle(request: Request, job_id: str, index: int):
    try:
        job = request.app.state.manager.toggle_page(job_id, index)
    except KeyError:
        raise HTTPException(status_code=404, detail="Seite nicht gefunden") from None
    return JSONResponse(
        {
            "included": job.pages[index].included,
            "kept_pages": job.kept_pages,
            "removed_pages": sum(1 for page in job.pages if not page.included),
        }
    )


@app.post("/jobs/{job_id}/recompute")
def job_recompute(
    request: Request,
    job_id: str,
    reverse_backs: str | None = Form(None),
    rotate_backs: int = Form(0),
):
    try:
        request.app.state.manager.recompute(job_id, reverse_backs == "on", rotate_backs)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    return _redirect(request, f"/jobs/{job_id}")


@app.post("/jobs/{job_id}/save")
def job_save(
    request: Request,
    job_id: str,
    reverse_backs: str | None = Form(None),
    rotate_backs: int = Form(0),
    calibrate: str | None = Form(None),
):
    try:
        request.app.state.manager.save_review(
            job_id,
            reverse_backs == "on",
            rotate_backs,
            calibrate == "on",
        )
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    return _redirect(request, f"/jobs/{job_id}")


@app.post("/jobs/{job_id}/discard")
def job_discard(request: Request, job_id: str):
    try:
        request.app.state.manager.discard(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    return _redirect(request, "/")


@app.post("/jobs/{job_id}/delete")
def job_delete(request: Request, job_id: str):
    try:
        request.app.state.manager.delete(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    return _redirect(request, "/?deleted=1")


@app.post("/jobs/{job_id}/attach")
async def job_attach(
    request: Request,
    job_id: str,
    side: str = Form(...),
    file: UploadFile = File(...),
):
    if side not in ("front", "back"):
        raise HTTPException(status_code=400, detail="Unbekannte Seite")
    if not (file.filename or "").lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Bitte eine PDF-Datei hochladen")
    paths: Paths = request.app.state.paths
    temp = paths.data / f"upload_{job_id}.pdf"
    with open(temp, "wb") as handle:
        while chunk := await file.read(1024 * 1024):
            handle.write(chunk)
    try:
        request.app.state.manager.attach(job_id, side, temp)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    finally:
        temp.unlink(missing_ok=True)
    return _redirect(request, f"/jobs/{job_id}")


@app.get("/jobs/{job_id}/download")
def job_download(request: Request, job_id: str):
    try:
        job = request.app.state.store.load(job_id)
    except KeyError:
        raise HTTPException(status_code=404, detail="Auftrag nicht gefunden") from None
    if not job.output_path or not Path(job.output_path).exists():
        raise HTTPException(status_code=404, detail="Noch keine Datei vorhanden")
    return FileResponse(job.output_path, media_type="application/pdf", filename=Path(job.output_path).name)


@app.get("/settings", response_class=HTMLResponse)
def settings_page(request: Request):
    settings: Settings = request.app.state.settings
    return templates.TemplateResponse(
        request=request,
        name="settings.html",
        context=_context(
            request,
            settings=settings,
            saved=request.query_params.get("saved"),
            error=None,
        ),
    )


def _form_int(form, key: str, default: int) -> int:
    try:
        return int(str(form.get(key, default)))
    except (TypeError, ValueError):
        return default


def _form_float(form, key: str, default: float) -> float:
    try:
        return float(str(form.get(key, default)))
    except (TypeError, ValueError):
        return default


@app.post("/settings")
async def settings_save(request: Request):
    settings: Settings = request.app.state.settings
    form = await request.form()
    old_ftp = (
        settings.ftp_user,
        settings.ftp_password,
        settings.ftp_port,
        settings.pasv_min_port,
        settings.pasv_max_port,
        settings.pasv_address,
    )

    candidate = replace(settings)
    candidate.ftp_user = str(form.get("ftp_user", candidate.ftp_user))
    password = str(form.get("ftp_password", "") or "")
    if password:
        candidate.ftp_password = password
    candidate.ftp_port = _form_int(form, "ftp_port", candidate.ftp_port)
    candidate.pasv_min_port = _form_int(form, "pasv_min_port", candidate.pasv_min_port)
    candidate.pasv_max_port = _form_int(form, "pasv_max_port", candidate.pasv_max_port)
    candidate.pasv_address = str(form.get("pasv_address", "") or "")
    candidate.output_dir = str(form.get("output_dir", candidate.output_dir))
    candidate.filename_prefix = str(form.get("filename_prefix", candidate.filename_prefix))
    candidate.reverse_backs = form.get("reverse_backs") == "on"
    candidate.rotate_backs = _form_int(form, "rotate_backs", candidate.rotate_backs)
    candidate.blank_threshold = _form_float(
        form, "blank_threshold", candidate.blank_threshold
    )
    candidate.suspicious_threshold = _form_float(
        form, "suspicious_threshold", candidate.suspicious_threshold
    )
    candidate.blank_detection_enabled = form.get("blank_detection_enabled") == "on"
    candidate.auto_save = form.get("auto_save") == "on"
    candidate.single_sided_timeout = _form_int(
        form, "single_sided_timeout", candidate.single_sided_timeout
    )
    candidate.paperless_enabled = form.get("paperless_enabled") == "on"
    candidate.paperless_url = str(form.get("paperless_url", candidate.paperless_url) or "")
    candidate.paperless_tag = str(form.get("paperless_tag", candidate.paperless_tag) or "")
    token = str(form.get("paperless_token", "") or "")
    if token:
        candidate.paperless_token = token
    if form.get("paperless_token_clear") == "on":
        candidate.paperless_token = ""
    candidate.retention_days = _form_int(form, "retention_days", candidate.retention_days)
    candidate.normalize()

    error = validate_paperless_url(
        candidate.paperless_url, enabled=candidate.paperless_enabled
    )
    if error:
        return templates.TemplateResponse(
            request=request,
            name="settings.html",
            status_code=400,
            context=_context(request, settings=candidate, saved=None, error=error),
        )

    for setting_field in fields(Settings):
        setattr(settings, setting_field.name, getattr(candidate, setting_field.name))
    save_settings(request.app.state.paths, settings)

    new_ftp = (
        settings.ftp_user,
        settings.ftp_password,
        settings.ftp_port,
        settings.pasv_min_port,
        settings.pasv_max_port,
        settings.pasv_address,
    )
    if new_ftp != old_ftp:
        request.app.state.restart_ftp()
    return _redirect(request, "/settings?saved=1")


@app.post("/settings/paperless/test")
async def paperless_test(request: Request):
    settings: Settings = request.app.state.settings
    form = await request.form()
    url = str(form.get("paperless_url", settings.paperless_url) or "")
    error = validate_paperless_url(url, enabled=True)
    if error:
        return JSONResponse({"ok": False, "message": error}, status_code=400)
    url = url.strip().rstrip("/")

    token = str(form.get("paperless_token", "") or "").strip()
    if form.get("paperless_token_clear") == "on":
        token = ""
    elif not token:
        token = settings.paperless_token
    if not token:
        return JSONResponse(
            {"ok": False, "message": "Kein API-Token hinterlegt."}, status_code=400
        )

    tag = str(form.get("paperless_tag", settings.paperless_tag) or "").strip()
    ok, message = check_paperless_connection(url, token, tag)
    return JSONResponse({"ok": ok, "message": message})


@app.post("/calibration/reset")
def calibration_reset(request: Request):
    settings: Settings = request.app.state.settings
    settings.calibrated = False
    save_settings(request.app.state.paths, settings)
    return _redirect(request, "/settings")


@app.get("/setup", response_class=HTMLResponse)
def setup_page(request: Request):
    settings: Settings = request.app.state.settings
    return templates.TemplateResponse(
        request=request,
        name="setup.html",
        context=_context(
            request,
            settings=settings,
            host_ip=detect_host_ip() or os.environ.get("DUPLEXSCAN_HOST_IP", ""),
        ),
    )
