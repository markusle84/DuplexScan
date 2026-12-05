from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import secrets
from dataclasses import asdict, dataclass, fields
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

APP_SLUG = "duplexscan"
APP_NAME = "DuplexScan"
APP_VERSION = "0.1.4"


@dataclass(frozen=True)
class Paths:
    data: Path
    share: Path

    @property
    def options(self) -> Path:
        return self.data / "options.json"

    @property
    def settings(self) -> Path:
        return self.data / "settings.json"

    @property
    def ftp(self) -> Path:
        return self.data / "ftp"

    @property
    def inbox(self) -> Path:
        return self.data / "inbox"

    @property
    def jobs(self) -> Path:
        return self.data / "jobs"

    @property
    def trash(self) -> Path:
        return self.data / "trash"

    @property
    def logs(self) -> Path:
        return self.data / "logs"

    def ensure(self) -> None:
        for path in (
            self.data,
            self.share,
            self.ftp / "front",
            self.ftp / "back",
            self.inbox / "front",
            self.inbox / "back",
            self.jobs,
            self.trash,
            self.logs,
        ):
            path.mkdir(parents=True, exist_ok=True)


def default_paths() -> Paths:
    return Paths(
        data=Path(os.environ.get("DUPLEXSCAN_DATA", "/data")),
        share=Path(os.environ.get("DUPLEXSCAN_SHARE", "/share")),
    )


@dataclass
class Settings:
    ftp_user: str = "duplex"
    ftp_password: str = ""
    ftp_port: int = 2121
    pasv_min_port: int = 30000
    pasv_max_port: int = 30009
    pasv_address: str = ""
    output_dir: str = "/share/scans"
    filename_prefix: str = "scan"
    reverse_backs: bool = True
    rotate_backs: int = 0
    blank_threshold: float = 0.001
    suspicious_threshold: float = 0.005
    blank_detection_enabled: bool = True
    auto_save: bool = True
    single_sided_timeout: int = 15
    paperless_enabled: bool = False
    paperless_url: str = ""
    paperless_token: str = ""
    paperless_tag: str = ""
    retention_days: int = 30
    calibrated: bool = False

    def normalize(self) -> None:
        self.ftp_user = (self.ftp_user or "duplex").strip() or "duplex"
        self.ftp_port = _as_int(self.ftp_port, 2121)
        self.pasv_min_port = _as_int(self.pasv_min_port, 30000)
        self.pasv_max_port = _as_int(self.pasv_max_port, 30009)
        if self.pasv_max_port < self.pasv_min_port:
            self.pasv_min_port, self.pasv_max_port = self.pasv_max_port, self.pasv_min_port
        self.pasv_address = (self.pasv_address or "").strip()
        self.output_dir = str(self.output_dir or "/share/scans")
        prefix = (self.filename_prefix or "scan").strip()
        prefix = re.sub(r"[^A-Za-z0-9_.-]+", "-", prefix).strip("-._")
        self.filename_prefix = prefix or "scan"
        self.reverse_backs = bool(self.reverse_backs)
        self.rotate_backs = 180 if _as_int(self.rotate_backs, 0) % 360 == 180 else 0
        self.blank_threshold = _as_float(self.blank_threshold, 0.001, 0.0, 0.2)
        self.suspicious_threshold = _as_float(
            self.suspicious_threshold, 0.005, self.blank_threshold, 0.5
        )
        self.blank_detection_enabled = bool(self.blank_detection_enabled)
        self.auto_save = bool(self.auto_save)
        self.single_sided_timeout = max(0, _as_int(self.single_sided_timeout, 15))
        self.paperless_enabled = bool(self.paperless_enabled)
        self.paperless_url = (self.paperless_url or "").strip().rstrip("/")
        self.paperless_token = (self.paperless_token or "").strip()
        self.paperless_tag = (self.paperless_tag or "").strip()
        self.retention_days = max(0, _as_int(self.retention_days, 30))
        self.calibrated = bool(self.calibrated)


def _as_int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _as_float(value: Any, default: float, low: float, high: float) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return default
    return max(low, min(high, result))


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text("utf-8"))
    except FileNotFoundError:
        return {}
    except Exception:
        log.warning("Konnte %s nicht lesen", path, exc_info=True)
        return {}
    return data if isinstance(data, dict) else {}


def _options_fingerprint(paths: Paths) -> str | None:
    try:
        return hashlib.sha256(paths.options.read_bytes()).hexdigest()
    except FileNotFoundError:
        return None


def load_settings(paths: Paths) -> Settings:
    paths.ensure()
    options = _read_json(paths.options)
    stored = _read_json(paths.settings)
    fingerprint = _options_fingerprint(paths)
    stored_fingerprint = stored.pop("_options_hash", None)
    options_changed = stored_fingerprint != fingerprint

    values: dict[str, Any] = {}
    for field in fields(Settings):
        if options_changed and field.name in options:
            values[field.name] = options[field.name]
        elif field.name in stored:
            values[field.name] = stored[field.name]
        elif field.name in options:
            values[field.name] = options[field.name]

    if options_changed:
        # Leere Passwörter in den Add-on-Optionen dürfen gespeicherte Geheimnisse
        # nicht überschreiben (die Optionen sind nur Startwerte).
        for secret in ("ftp_password", "paperless_token"):
            if not values.get(secret) and stored.get(secret):
                values[secret] = stored[secret]

    settings = Settings(**values)
    if "output_dir" not in values:
        settings.output_dir = str(paths.share / "scans")
    settings.normalize()
    if options_changed or not settings.ftp_password:
        if not settings.ftp_password:
            settings.ftp_password = secrets.token_urlsafe(12)
        save_settings(paths, settings)
    return settings


def save_settings(paths: Paths, settings: Settings) -> None:
    paths.ensure()
    data = asdict(settings)
    fingerprint = _options_fingerprint(paths)
    if fingerprint is not None:
        data["_options_hash"] = fingerprint
    tmp = paths.settings.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), "utf-8")
    tmp.replace(paths.settings)


def public_settings(settings: Settings) -> dict[str, Any]:
    data = asdict(settings)
    data["paperless_token_set"] = bool(settings.paperless_token)
    data["paperless_token"] = ""
    return data
