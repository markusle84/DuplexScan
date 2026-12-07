from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location("release", ROOT / "scripts" / "release.py")
assert SPEC is not None and SPEC.loader is not None
release = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release)


def test_unreleased_entries_keep_individual_bullets() -> None:
    text = (
        "# Changelog\n\n"
        "## [Unreleased]\n\n"
        "### Added\n\n"
        "- First change\n"
        "- Second change\n\n"
        "## [0.2.0] - 2026-12-05\n"
    )

    updated = release.render_changelog(text, "0.3.0", None, "2026-12-07")

    assert "## [Unreleased]" not in updated
    assert "## [0.3.0] - 2026-12-07" in updated
    assert "- First change" in updated
    assert "- Second change" in updated
    assert updated.index("## [0.3.0]") < updated.index("## [0.2.0]")


def test_existing_version_section_is_kept() -> None:
    text = "## [0.3.0] - 2026-12-07\n\n### Changed\n\n- Existing\n"

    assert release.render_changelog(text, "0.3.0", "New", "2026-12-08") == text


def test_release_without_unreleased_uses_notes() -> None:
    text = "# Changelog\n\n## [0.2.0] - 2026-12-05\n\n### Changed\n\n- Old\n"

    updated = release.render_changelog(text, "0.2.1", "Bug fixes", "2026-12-07")

    assert "## [0.2.1] - 2026-12-07" in updated
    assert "### Changed" in updated
    assert "- Bug fixes" in updated
    assert updated.index("## [0.2.1]") < updated.index("## [0.2.0]")
