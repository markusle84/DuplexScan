# DuplexScan

[![Tests](https://github.com/markusle84/DuplexScan/actions/workflows/test.yaml/badge.svg?branch=main)](https://github.com/markusle84/DuplexScan/actions/workflows/test.yaml)
[![Latest release](https://img.shields.io/github/v/release/markusle84/DuplexScan)](https://github.com/markusle84/DuplexScan/releases/latest)
[![License](https://img.shields.io/github/license/markusle84/DuplexScan)](LICENSE)

**English** | [Deutsch](README.de.md)

Duplex scanning with a single-sided ADF – as a Home Assistant add-on.

You scan the front sides and the back sides in two passes. DuplexScan merges
both PDFs, interleaves the pages, removes blank pages, and saves the result to
`/share/scans`. Optionally, the PDF is uploaded directly to Paperless-ngx.

> The web interface of the add-on is in German.

## How it works

```
Scanner (profile "Front") ──FTP──▶  /data/ftp/front  ─┐
                                                      ├─▶ Pairing ─▶ Sort ─▶ Blank pages ─▶ PDF
Scanner (profile "Back")  ──FTP──▶  /data/ftp/back   ─┘                                      │
                                                                                             ▼
                                                                   /share/scans/YYYY/MM/*.pdf
                                                                               + Paperless-ngx
```

1. The scanner uploads the front sides as `V…….pdf` to `/front`.
2. The scanner uploads the back sides as `H…….pdf` to `/back`.
3. The app pairs the oldest front side with the oldest back side.
4. The pages are interleaved (1, 2, 3, 4 …); back sides are optionally reversed
   or rotated by 180°.
5. If enabled in the settings, clearly blank pages are removed. Borderline
   pages are kept and only marked – no content is lost.
6. The result is saved and – if enabled – sent to Paperless-ngx.

## Features

- Two FTP profiles on the scanner, no additional software on the PC
- Automatic mode with a safety net
- Preview with page images, keep toggle, and calibration
- Blank page detection based on ink coverage (no OCR), can be disabled in the settings
- Paperless-ngx upload with retry queue
- Persistent notifications in Home Assistant
- Originals retained for later corrections
- Delete jobs including their PDFs from the overview, with a confirmation dialog
- Settings persist across restarts and add-on updates
- German interface via Home Assistant ingress

## Installation

### Prerequisites

- Home Assistant OS or Supervised
- A Brother printer with scan-to-FTP (e.g., MFC-L3750CDW)
- Scanner and Home Assistant VM on the same network (bridged)
- Optional: Paperless-ngx on the same network

### Add the add-on repository

1. In Home Assistant: **Settings → Add-ons → Add-on Store → three-dot menu →
   Repositories**.
2. Add the repository URL:

   ```
   https://github.com/markusle84/DuplexScan
   ```

3. Install the **DuplexScan** add-on.

## Set up the scanner

Open the printer's IP address in a browser and create two FTP profiles under
**Scan**.

| Setting | "Duplex front" | "Duplex back" |
|---|---|---|
| Target | FTP | FTP |
| Host | IP of the Home Assistant VM | IP of the Home Assistant VM |
| Port | 2121 | 2121 |
| User | `duplex` | `duplex` |
| Password | see setup page | same |
| Directory | `front` | `back` |
| Filename | `V` | `H` |
| File type | PDF | PDF |
| Format | A4 | A4 |
| Resolution | 300 dpi | 300 dpi |
| Duplex | Off | Off |
| Skip blank pages | **Off** | **Off** |
| Auto deskew | On | On |

> **Important:** "Skip blank pages" must stay off. Otherwise, the mapping of
> front and back sides can shift. Blank page detection is handled by
> DuplexScan.

The exact credentials (IP, port, user, password) are shown on the add-on's
setup page.

## Usage

1. Load the stack and start **Duplex front** on the printer.
2. Flip the stack and start **Duplex back**.
3. The first time, DuplexScan pauses the job. Check "Reverse backs" and
   "Rotate backs 180°" in the interface, then click **Use as calibration** and
   **Save**.
4. After that, every scan runs automatically.

### Safety net

A job is saved automatically only if it is unambiguous:

- exactly one front side and one back side file
- page counts match (front sides = back sides or back sides + 1)
- PDFs are readable

If anything looks unusual, the app pauses the job and sends a persistent
notification. Nothing uncertain ends up in Paperless.

## Configuration

The most important options can be changed in the interface:

| Option | Default | Meaning |
|---|---|---|
| `ftp_port` | `2121` | FTP port for the scanner |
| `pasv_min_port` / `pasv_max_port` | `30000` / `30009` | Passive ports |
| `pasv_address` | automatic | IP the scanner receives in passive mode |
| `output_dir` | `/share/scans` | Target folder |
| `filename_prefix` | `scan` | Prefix of the filenames |
| `reverse_backs` | `true` | Back sides in reverse order |
| `rotate_backs` | `0` | Rotate back sides by 180° |
| `blank_threshold` | `0.001` | A page counts as blank from here |
| `suspicious_threshold` | `0.005` | A page is only marked from here |
| `blank_detection_enabled` | `true` | Detect and remove blank pages automatically |
| `auto_save` | `true` | Save automatically |
| `single_sided_timeout` | `15` | Minutes without back sides before a notification |
| `paperless_enabled` | `false` | Upload to Paperless-ngx |
| `paperless_url` | empty | Paperless base URL, usually `http://<host>:8000` |
| `paperless_tag` | empty | Optional tag for uploaded documents |
| `retention_days` | `30` | Retention of the originals |

### Paperless-ngx

Enable **Upload** in the settings and enter the full URL including the scheme:

- Local Paperless-ngx, usually `http://paperless.local:8000` or
  `http://192.168.1.20:8000`. Port 8000 is plain HTTP.
- Only use `https://…` when Paperless is behind a reverse proxy that terminates
  TLS, and enter the proxy hostname.

The API token is created in Paperless under **Settings → API tokens**. The
optional tag is created automatically if it does not exist. Failed uploads stay
in a persistent retry queue; after eight attempts you receive one persistent
notification in Home Assistant. Use **Test connection** in the settings to check
the URL and API token without saving; the test does not create the tag.

If the log shows `SSL: WRONG_VERSION_NUMBER`, the URL very likely uses `https://`
against an HTTP port. Correct the URL to `http://<host>:8000` or use the HTTPS
address of the reverse proxy.

The interface is the authoritative source. Settings are stored in
`/data/settings.json` and survive restarts and add-on updates. If you change an
add-on option in Home Assistant, only that changed value is applied once at the
next start; unchanged options never overwrite the values from the interface.
The password is generated automatically on first start and shown on the **Set up
scanner** page.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r duplexscan/requirements.txt -r requirements-dev.txt
.venv/bin/pytest -q
.venv/bin/ruff check duplexscan
```

Start locally (without Home Assistant):

```bash
DUPLEXSCAN_DATA=./dev-data DUPLEXSCAN_SHARE=./dev-share \
  .venv/bin/uvicorn app.main:app --app-dir duplexscan --port 8099
```

The FTP server then listens on port 2121. For local tests, the passive address
can be set via `pasv_address`.

Smoke test against the running instance (FTP upload, pairing, saving, UI):

```bash
.venv/bin/python scripts/smoke_test.py
```

### Tests

The tests generate synthetic PDFs and check sorting, blank pages, rotation, and
saving. The real scanner is not required.

## Releases

- The version in `duplexscan/config.yaml` is the source of truth.
- Tags have the form `v0.1.0`.
- GitHub Actions builds `amd64` and `aarch64` for every tag and pushes to GHCR.
- Create a release:

  ```bash
  .venv/bin/python scripts/release.py minor
  ```

## Privacy

- FTP access is limited to `front` and `back`, but is unencrypted. This is
  common on a local network; the add-on is not intended for public networks.
- The Paperless token is only stored in `/data/settings.json` on the Home
  Assistant VM, never in the repository.
- The originals are kept for at most `retention_days` days.

## Contributing

Bug reports and feature requests are welcome in
[GitHub Issues](https://github.com/markusle84/DuplexScan/issues). Pull requests
are welcome as well.

## License

MIT – see [LICENSE](LICENSE).
