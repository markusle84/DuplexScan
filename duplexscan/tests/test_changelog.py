from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_addon_changelog_matches_root() -> None:
    """Der Supervisor liest den Changelog aus dem Add-on-Ordner."""
    root = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    addon = (ROOT / "duplexscan" / "CHANGELOG.md").read_text(encoding="utf-8")
    assert addon == root
