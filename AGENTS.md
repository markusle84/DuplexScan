# Repository conventions

## Documentation

- English is the primary documentation language.
- Every document has a German counterpart:
  `README.md` ↔ `README.de.md` and
  `duplexscan/README.md` ↔ `duplexscan/README.de.md`.
- Update both language versions in the same change and keep them in sync.
- The web interface and the add-on metadata in `duplexscan/config.yaml`
  (`description`, `ports_description`) intentionally stay German.
- Home Assistant's add-on store displays `duplexscan/README.md` (English);
  the German version is `duplexscan/README.de.md`.

## Repository visibility

- The repository is public. Documentation must not reference credentials,
  tokens, or private-repository setup steps.
- The project is licensed under MIT (see `LICENSE`).

## Changelog

- `CHANGELOG.md` is written in English.
- `duplexscan/CHANGELOG.md` is a copy of the root changelog because the
  Supervisor reads the app changelog from the app folder. `scripts/release.py`
  keeps both in sync; a test verifies they match.
- Use Keep a Changelog headings: `Added`, `Changed`, `Deprecated`, `Removed`,
  `Fixed`, `Security`.
- During feature work, add individual English bullets under `## [Unreleased]`.
- `scripts/release.py` turns `[Unreleased]` into the version section and keeps
  the bullets; without that section it falls back to English `--notes`.
- The version in `duplexscan/config.yaml` is the source of truth.

## Development

- Tests: `.venv/bin/pytest -q`
- Lint: `.venv/bin/ruff check duplexscan`
