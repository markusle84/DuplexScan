# DuplexScan

**English** | [Deutsch](README.de.md)

Two-sided scanning with a single-sided ADF.

The scanner uploads the front sides to `front` and the back sides to `back`.
DuplexScan merges both PDFs, interleaves the pages, removes blank pages, and
saves the result under `/share/scans/YYYY/MM/`. Optionally, the PDF is sent
directly to Paperless-ngx.

## Getting started

1. Start the add-on and open **Set up scanner**.
2. Create two FTP profiles on the Brother device (see the table in the
   interface).
3. Perform one complete scan.
4. The job is paused. Check the back side alignment, use it as calibration, and
   save.
5. After that, every scan runs automatically.

## Important

- Keep "Skip blank pages" **off** on the scanner.
- The passive ports `30000`–`30009` must be published.
- FTP access is unencrypted and intended for the local network.
- For Paperless-ngx use the full URL with scheme, usually
  `http://<host>:8000`. `https://` is only needed behind a reverse proxy.

The full documentation is available in the
[repository](https://github.com/markusle84/DuplexScan).
