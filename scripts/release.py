#!/usr/bin/env python3
"""Set the version, update the changelog, and create a release tag.

Examples:

    .venv/bin/python scripts/release.py patch
    .venv/bin/python scripts/release.py minor --notes "New feature X"
    .venv/bin/python scripts/release.py 1.0.0
    .venv/bin/python scripts/release.py patch --no-push
"""

from __future__ import annotations

import argparse
import datetime as dt
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CONFIG = ROOT / "duplexscan" / "config.yaml"
APP_INIT = ROOT / "duplexscan" / "app" / "__init__.py"
APP_CONFIG = ROOT / "duplexscan" / "app" / "config.py"
CHANGELOG = ROOT / "CHANGELOG.md"
ADDON_CHANGELOG = ROOT / "duplexscan" / "CHANGELOG.md"

GIT_NAME = "markusle84"
GIT_EMAIL = "64356478+markusle84@users.noreply.github.com"


def read_version() -> str:
    text = CONFIG.read_text(encoding="utf-8")
    match = re.search(r'^version:\s*"?([^"\n]+)"?\s*$', text, re.MULTILINE)
    if not match:
        raise SystemExit("No version found in duplexscan/config.yaml")
    return match.group(1).strip()


def bump(current: str, part: str) -> str:
    if re.fullmatch(r"\d+\.\d+\.\d+", part):
        return part
    major, minor, patch = (int(value) for value in current.split("."))
    if part == "major":
        return f"{major + 1}.0.0"
    if part == "minor":
        return f"{major}.{minor + 1}.0"
    if part == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise SystemExit(f"Unknown version part: {part}")


def replace_once(path: Path, pattern: str, replacement: str) -> None:
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(pattern, replacement, text, count=1, flags=re.MULTILINE)
    if count != 1:
        raise SystemExit(f"Pattern not found in {path}: {pattern}")
    path.write_text(updated, encoding="utf-8")


def write_version(version: str) -> None:
    replace_once(CONFIG, r'^version:\s*"[^"]*"', f'version: "{version}"')
    replace_once(APP_INIT, r'__version__ = "[^"]*"', f'__version__ = "{version}"')
    replace_once(APP_CONFIG, r'APP_VERSION = "[^"]*"', f'APP_VERSION = "{version}"')


def render_changelog(text: str, version: str, notes: str | None, today: str) -> str:
    """Fügt eine Versionssektion ein oder benennt [Unreleased] um."""
    if re.search(rf"^## \[{re.escape(version)}\]", text, re.MULTILINE):
        return text

    unreleased = re.search(r"^## \[Unreleased\][^\n]*(?:\n|$)", text, re.MULTILINE)
    if unreleased:
        # Einzelpunkte aus [Unreleased] bleiben beim Release erhalten.
        heading = f"## [{version}] - {today}\n"
        return text[: unreleased.start()] + heading + text[unreleased.end() :]

    section = (
        f"## [{version}] - {today}\n\n"
        "### Changed\n\n"
        f"- {notes.strip() if notes else 'Bug fixes and improvements.'}\n\n"
    )
    marker = re.search(r"^## \[", text, re.MULTILINE)
    if marker:
        return text[: marker.start()] + section + text[marker.start() :]
    return text.rstrip() + "\n\n" + section


def update_changelog(version: str, notes: str | None) -> None:
    text = CHANGELOG.read_text(encoding="utf-8")
    updated = render_changelog(text, version, notes, dt.date.today().isoformat())
    if updated != text:
        CHANGELOG.write_text(updated, encoding="utf-8")

    # The Supervisor reads the changelog from the add-on folder, not the repo root.
    ADDON_CHANGELOG.write_text(updated, encoding="utf-8")


def git(*args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    command = [
        "git",
        "-c",
        f"user.name={GIT_NAME}",
        "-c",
        f"user.email={GIT_EMAIL}",
        *args,
    ]
    return subprocess.run(command, cwd=ROOT, text=True, capture_output=True, check=check)


def tag_exists(tag: str) -> bool:
    result = git("tag", "--list", tag)
    return bool(result.stdout.strip())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("part", help="major, minor, patch, or an explicit version")
    parser.add_argument("--notes", help="Short text for the changelog")
    parser.add_argument("--no-push", action="store_true", help="Commit and tag locally only")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    current = read_version()
    version = bump(current, args.part)
    tag = f"v{version}"

    if tag_exists(tag):
        raise SystemExit(f"Tag {tag} already exists.")
    if version != current:
        print(f"Version {current} -> {version}")
    else:
        print(f"Version stays {version}")

    if args.dry_run:
        print("Dry run: no files changed.")
        return 0

    write_version(version)
    update_changelog(version, args.notes)

    git("add", "-A")
    staged = git("diff", "--cached", "--quiet", check=False)
    if staged.returncode != 0:
        git("commit", "-m", f"Release {tag}")
    else:
        print("Nothing to commit.")

    git("tag", "-a", tag, "-m", f"DuplexScan {tag}")

    if not args.no_push:
        git("push", "origin", "HEAD")
        git("push", "origin", tag)

    print(f"Release {tag} created.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
