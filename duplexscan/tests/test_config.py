from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.config import (
    Paths,
    Settings,
    load_settings,
    public_settings,
    save_settings,
    validate_paperless_url,
)


def make_paths(tmp_path: Path) -> Paths:
    return Paths(data=tmp_path / "data", share=tmp_path / "share")


def test_load_settings_from_options(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(
        json.dumps(
            {
                "ftp_user": "scanner",
                "ftp_password": "geheim",
                "pasv_max_port": 30005,
                "pasv_min_port": 30010,
                "rotate_backs": 90,
                "blank_threshold": 0.5,
            }
        ),
        "utf-8",
    )
    settings = load_settings(paths)
    assert settings.ftp_user == "scanner"
    assert settings.ftp_password == "geheim"
    assert settings.pasv_min_port == 30005
    assert settings.pasv_max_port == 30010
    assert settings.rotate_backs == 0
    assert settings.blank_threshold == 0.2
    assert settings.calibrated is False


def test_load_settings_generates_password(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    settings = load_settings(paths)
    assert settings.ftp_password
    stored = json.loads(paths.settings.read_text("utf-8"))
    assert stored["ftp_password"] == settings.ftp_password
    assert public_settings(settings)["paperless_token"] == ""


def test_settings_roundtrip(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    settings = load_settings(paths)
    settings.calibrated = True
    settings.reverse_backs = False
    settings.paperless_token = "token"
    save_settings(paths, settings)
    loaded = load_settings(paths)
    assert loaded.calibrated is True
    assert loaded.reverse_backs is False
    assert loaded.paperless_token == "token"


def test_blank_detection_default_and_roundtrip(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    settings = load_settings(paths)
    assert settings.blank_detection_enabled is True

    settings.blank_detection_enabled = False
    save_settings(paths, settings)
    assert load_settings(paths).blank_detection_enabled is False


def test_stored_settings_override_options(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(json.dumps({"ftp_user": "option"}), "utf-8")
    settings = load_settings(paths)
    settings.ftp_user = "stored"
    save_settings(paths, settings)
    assert load_settings(paths).ftp_user == "stored"


def test_changed_options_override_stored_settings(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(json.dumps({"ftp_user": "option"}), "utf-8")
    settings = load_settings(paths)
    assert settings.ftp_user == "option"

    settings.ftp_user = "ui"
    settings.calibrated = True
    save_settings(paths, settings)

    assert load_settings(paths).ftp_user == "ui"
    assert load_settings(paths).calibrated is True

    paths.options.write_text(json.dumps({"ftp_user": "neu"}), "utf-8")
    reloaded = load_settings(paths)
    assert reloaded.ftp_user == "neu"
    assert reloaded.calibrated is True


def test_changed_options_keep_secrets(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(
        json.dumps(
            {
                "ftp_user": "scanner",
                "ftp_password": "geheim",
                "paperless_token": "token",
            }
        ),
        "utf-8",
    )
    assert load_settings(paths).ftp_password == "geheim"

    paths.options.write_text(
        json.dumps(
            {
                "ftp_user": "neu",
                "ftp_password": "",
                "paperless_token": "",
            }
        ),
        "utf-8",
    )
    settings = load_settings(paths)
    assert settings.ftp_user == "neu"
    assert settings.ftp_password == "geheim"
    assert settings.paperless_token == "token"


def test_settings_survive_restart(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(json.dumps({"paperless_token": ""}), "utf-8")

    settings = load_settings(paths)
    settings.paperless_enabled = True
    settings.paperless_url = "http://paperless.local"
    settings.paperless_token = "geheim"
    save_settings(paths, settings)

    restarted = load_settings(paths)
    assert restarted.paperless_enabled is True
    assert restarted.paperless_url == "http://paperless.local"
    assert restarted.paperless_token == "geheim"
    assert restarted.ftp_password == settings.ftp_password


def test_unchanged_options_do_not_override_settings(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(
        json.dumps({"ftp_user": "duplex", "paperless_url": "http://option"}),
        "utf-8",
    )

    settings = load_settings(paths)
    settings.ftp_user = "ui"
    settings.paperless_url = "http://ui"
    save_settings(paths, settings)

    # Ein Update schreibt options.json neu (andere Formatierung, andere
    # Reihenfolge), ohne dass sich ein Wert ändert.
    paths.options.write_text(
        json.dumps(
            {"paperless_url": "http://option", "ftp_user": "duplex"},
            indent=4,
        ),
        "utf-8",
    )

    reloaded = load_settings(paths)
    assert reloaded.ftp_user == "ui"
    assert reloaded.paperless_url == "http://ui"


def test_new_option_is_applied_once(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(json.dumps({"ftp_user": "duplex"}), "utf-8")

    settings = load_settings(paths)
    settings.ftp_user = "ui"
    settings.blank_detection_enabled = False
    save_settings(paths, settings)

    # Ein Update ergänzt eine neue Option; nur diese wird übernommen.
    paths.options.write_text(
        json.dumps({"ftp_user": "duplex", "blank_detection_enabled": True}),
        "utf-8",
    )
    updated = load_settings(paths)
    assert updated.ftp_user == "ui"
    assert updated.blank_detection_enabled is True

    updated.blank_detection_enabled = False
    save_settings(paths, updated)
    assert load_settings(paths).blank_detection_enabled is False


def test_legacy_hash_settings_are_preserved(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(
        json.dumps({"ftp_user": "option", "paperless_token": ""}),
        "utf-8",
    )
    paths.settings.write_text(
        json.dumps(
            {
                "ftp_user": "ui",
                "paperless_token": "geheim",
                "calibrated": True,
                "_options_hash": "alter-hash",
            }
        ),
        "utf-8",
    )

    settings = load_settings(paths)
    assert settings.ftp_user == "ui"
    assert settings.paperless_token == "geheim"
    assert settings.calibrated is True

    stored = json.loads(paths.settings.read_text("utf-8"))
    assert "_options_hash" not in stored
    assert stored["_options_snapshot"] == {"ftp_user": "option", "paperless_token": ""}
    assert stored["ftp_user"] == "ui"


def test_unreadable_options_keep_snapshot(tmp_path: Path) -> None:
    paths = make_paths(tmp_path)
    paths.ensure()
    paths.options.write_text(json.dumps({"ftp_user": "option"}), "utf-8")

    settings = load_settings(paths)
    settings.ftp_user = "ui"
    save_settings(paths, settings)

    paths.options.write_text("{kaputt", "utf-8")
    settings = load_settings(paths)
    assert settings.ftp_user == "ui"
    settings.ftp_user = "ui2"
    save_settings(paths, settings)

    stored = json.loads(paths.settings.read_text("utf-8"))
    assert stored["_options_snapshot"] == {"ftp_user": "option"}

    paths.options.write_text(json.dumps({"ftp_user": "option"}), "utf-8")
    assert load_settings(paths).ftp_user == "ui2"


def test_version_matches_config_yaml() -> None:
    from app.config import APP_VERSION

    config = Path(__file__).resolve().parents[1] / "config.yaml"
    text = config.read_text(encoding="utf-8")
    assert f'version: "{APP_VERSION}"' in text


def test_normalize_keeps_values_sane() -> None:
    settings = Settings(
        pasv_min_port=40000,
        pasv_max_port=30000,
        rotate_backs=90,
        blank_threshold=2,
        suspicious_threshold=0.0001,
        blank_detection_enabled=0,
        single_sided_timeout=-5,
        retention_days=-1,
        filename_prefix="../evil name",
    )
    settings.normalize()
    assert settings.pasv_min_port == 30000
    assert settings.pasv_max_port == 40000
    assert settings.rotate_backs == 0
    assert settings.blank_threshold == 0.2
    assert settings.suspicious_threshold == settings.blank_threshold
    assert settings.blank_detection_enabled is False
    assert settings.single_sided_timeout == 0
    assert settings.retention_days == 0
    assert settings.filename_prefix == "evil-name"


@pytest.mark.parametrize(
    "url",
    [
        "http://paperless.local:8000",
        "https://paperless.example.com",
        "http://192.168.1.20:8000/paperless",
        "HTTP://PAPERLESS.LOCAL:8000",
    ],
)
def test_validate_paperless_url_accepts_valid_urls(url: str) -> None:
    assert validate_paperless_url(url, enabled=True) is None


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("paperless.local:8000", "http:// oder https://"),
        ("ftp://paperless.local", "http:// oder https://"),
        ("http://", "Hostnamen"),
        ("http:///api", "Hostnamen"),
        ("http://user:secret@paperless.local", "Token-Feld"),
        ("http://paperless.local:8000?token=x", "Parameter"),
        ("http://paperless.local:8000#frag", "Parameter"),
        ("http://paperless.local:abc", "Port"),
        ("http://paperless local", "Leerzeichen"),
    ],
)
def test_validate_paperless_url_rejects_invalid_urls(url: str, message: str) -> None:
    error = validate_paperless_url(url, enabled=True)
    assert error is not None
    assert message in error


def test_validate_paperless_url_requires_url_when_enabled() -> None:
    assert validate_paperless_url("", enabled=False) is None
    error = validate_paperless_url("  ", enabled=True)
    assert error is not None
    assert "keine URL" in error
