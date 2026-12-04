#!/usr/bin/env python3
"""Lokaler Rauchtest: FTP-Upload, Paarung, Halten, Speichern.

Startet keinen Server. Erwartet eine laufende Instanz, zum Beispiel:

    DUPLEXSCAN_DATA=./dev-data DUPLEXSCAN_SHARE=./dev-share \\
      .venv/bin/uvicorn app.main:app --app-dir duplexscan --port 18099

Danach:

    .venv/bin/python scripts/smoke_test.py
"""

from __future__ import annotations

import argparse
import ftplib
import json
import sys
import tempfile
import time
from pathlib import Path

import httpx
import pymupdf


def make_pdf(path: Path, labels: list[str]) -> Path:
    doc = pymupdf.open()
    try:
        for label in labels:
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 100), label, fontsize=28)
            page.draw_rect(
                pymupdf.Rect(100, 200, 480, 700),
                color=(0, 0, 0),
                fill=(0.2, 0.2, 0.2),
            )
        doc.save(str(path))
    finally:
        doc.close()
    return path


def wait_for_server(base: str) -> None:
    for _ in range(100):
        try:
            response = httpx.get(f"{base}/healthz", timeout=1)
            if response.status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise SystemExit("Server ist nicht erreichbar.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:18099")
    parser.add_argument("--data", default="dev-data")
    args = parser.parse_args()

    base = args.base.rstrip("/")
    data = Path(args.data)
    wait_for_server(base)
    settings = json.loads((data / "settings.json").read_text("utf-8"))

    with tempfile.TemporaryDirectory() as temp:
        temp_path = Path(temp)
        front = make_pdf(temp_path / "front.pdf", ["F1", "F2", "F3"])
        back = make_pdf(temp_path / "back.pdf", ["B1", "B2", "B3"])

        ftp = ftplib.FTP()
        ftp.connect("127.0.0.1", int(settings["ftp_port"]), timeout=10)
        ftp.login(settings["ftp_user"], settings["ftp_password"])
        with open(front, "rb") as handle:
            ftp.storbinary("STOR front/V1.pdf", handle)
        with open(back, "rb") as handle:
            ftp.storbinary("STOR back/H1.pdf", handle)
        ftp.quit()

        deadline = time.time() + 10
        job = None
        while time.time() < deadline:
            jobs = sorted((data / "jobs").glob("*/job.json"))
            if jobs:
                candidate = json.loads(jobs[-1].read_text("utf-8"))
                if candidate["status"] in ("review", "saved"):
                    job = candidate
                    break
            time.sleep(0.1)
        if job is None:
            raise SystemExit("Kein Auftrag angelegt.")
        print("Auftrag:", job["id"], job["status"], "|", job["note"])

        if job["status"] == "review":
            response = httpx.post(
                f"{base}/jobs/{job['id']}/save",
                data={"reverse_backs": "on", "rotate_backs": "0", "calibrate": "on"},
                follow_redirects=False,
            )
            if response.status_code not in (200, 303):
                raise SystemExit(f"Speichern fehlgeschlagen: {response.status_code}")
            job = json.loads((data / "jobs" / job["id"] / "job.json").read_text("utf-8"))
            print("Nach Speichern:", job["status"], job["output_path"])

        if job["status"] != "saved" or not job["output_path"]:
            raise SystemExit("Auftrag wurde nicht gespeichert.")
        output = Path(job["output_path"])
        if not output.exists():
            raise SystemExit("Ausgabedatei fehlt.")
        doc = pymupdf.open(output)
        try:
            labels = [doc[index].get_text().strip() for index in range(doc.page_count)]
        finally:
            doc.close()
        print("Seiten:", labels)

        for path in ("/", "/settings", "/setup", f"/jobs/{job['id']}"):
            response = httpx.get(f"{base}{path}")
            print(f"GET {path}: {response.status_code} ({len(response.text)} Bytes)")
            if response.status_code != 200:
                return 1
        response = httpx.get(f"{base}/jobs/{job['id']}/pages/0.png")
        print(f"Vorschau: {response.status_code} {response.headers.get('content-type')}")
        response = httpx.get(f"{base}/jobs/{job['id']}/download")
        print(f"Download: {response.status_code} {len(response.content)} Bytes")

    return 0


if __name__ == "__main__":
    sys.exit(main())
