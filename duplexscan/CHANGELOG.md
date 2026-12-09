# Changelog

All notable changes to this project.

## [0.3.0] - 2026-12-09

### Added

- Paperless URL validation in the settings, with clear messages for missing schemes, invalid hosts, credentials in the URL, and invalid ports.
- A **Test connection** button validates the Paperless URL and API token without saving or creating tags.

### Changed

- Paperless connection errors now name the likely cause, such as HTTPS against a plain HTTP port, and include a concrete URL hint.
- Paperless tag lookup failures no longer log a full warning traceback on every retry.

### Fixed

- The Paperless failure notification is sent once after eight attempts instead of on every subsequent retry.

## [0.2.0] - 2026-12-05

### Changed

- Settings persist across restarts and add-on updates.
- Jobs can be deleted manually from the overview, with a confirmation dialog.

## [0.1.5] - 2026-12-05

### Changed

- Public repository, MIT license, and documentation updates.

## [0.1.4] - 2026-12-05

### Changed

- Blank page detection can be disabled in the settings; when disabled, all pages are kept.

## [0.1.3] - 2026-12-04

### Changed

- Safety net for FTP uploads that are renamed only after the transfer. Filename prefix is sanitized.

## [0.1.2] - 2026-12-04

### Changed

- Added the timezone in the container (tzdata) for local filenames. Hints about published ports in the settings. Jobs with a missing last back side are paused.

## [0.1.1] - 2026-12-04

### Changed

- Persistent notifications are removed automatically after saving or discarding. The job page refreshes itself during processing.

## [0.1.0] - 2026-12-04

### Added

- Scaffold of the `duplexscan` Home Assistant add-on
- FTP server with separate `front` and `back` folders
- Merging two PDFs into one document
- Interleaving front and back sides
- Optional reversal and 180° rotation of back sides
- Blank page detection based on ink coverage
- Preview with page images and keep toggle
- Automatic saving to `/share/scans`
- Paperless-ngx upload with retry queue
- Persistent notifications in Home Assistant
- Setup page with scanner profiles and FTP credentials
