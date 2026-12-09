# DuplexScan

[![Tests](https://github.com/markusle84/DuplexScan/actions/workflows/test.yaml/badge.svg?branch=main)](https://github.com/markusle84/DuplexScan/actions/workflows/test.yaml)
[![Letztes Release](https://img.shields.io/github/v/release/markusle84/DuplexScan)](https://github.com/markusle84/DuplexScan/releases/latest)
[![Lizenz](https://img.shields.io/github/license/markusle84/DuplexScan)](LICENSE)

[English](README.md) | **Deutsch**

Doppelseitig scannen mit einem einseitigen ADF – als Home-Assistant-Add-on.

Du scannst die Vorderseiten und die Rückseiten in zwei Durchgängen. DuplexScan
führt beide PDFs zusammen, sortiert die Seiten abwechselnd, entfernt Leerseiten
und legt das Ergebnis in `/share/scans` ab. Optional wird das PDF direkt an
Paperless-ngx hochgeladen.

## Funktionsweise

```
Scanner (Profil "Vorne")  ──FTP──▶  /data/ftp/front  ─┐
                                                      ├─▶ Paarung ─▶ Sortieren ─▶ Leerseiten ─▶ PDF
Scanner (Profil "Hinten") ──FTP──▶  /data/ftp/back   ─┘                                        │
                                                                                                ▼
                                                                    /share/scans/JJJJ/MM/*.pdf
                                                                                + Paperless-ngx
```

1. Der Scanner lädt die Vorderseiten als `V…….pdf` nach `/front`.
2. Der Scanner lädt die Rückseiten als `H…….pdf` nach `/back`.
3. Die App paart die älteste Vorderseite mit der ältesten Rückseite.
4. Die Seiten werden verschränkt (1, 2, 3, 4 …), Rückseiten optional umgekehrt
   oder um 180° gedreht.
5. Falls in den Einstellungen aktiviert, werden eindeutig leere Seiten entfernt.
   Grenzwertige Seiten bleiben erhalten und werden nur markiert – es geht kein
   Inhalt verloren.
6. Das Ergebnis wird gespeichert und – falls aktiviert – an Paperless-ngx
   geschickt.

## Funktionen

- Zwei FTP-Profile am Scanner, keine Zusatzsoftware auf dem PC
- Automatischer Modus mit Sicherheitsnetz
- Vorschau mit Seitenbildern, Behalten-Schalter und Kalibrierung
- Leerseiten-Erkennung über den Tintenanteil (ohne OCR), in den Einstellungen abschaltbar
- Paperless-ngx-Upload mit Wiederholungsqueue
- Persistente Benachrichtigungen in Home Assistant
- Aufbewahrung der Originale für spätere Korrekturen
- Aufträge inklusive PDFs über die Übersicht löschen, mit Bestätigungsdialog
- Einstellungen überstehen Neustarts und Add-on-Updates
- Deutsche Oberfläche über Home-Assistant-Ingress

## Installation

### Voraussetzungen

- Home Assistant OS oder Supervised
- Ein Brother-Drucker mit Scan-to-FTP (z. B. MFC-L3750CDW)
- Scanner und Home-Assistant-VM im selben Netz (gebridged)
- Optional: Paperless-ngx im selben Netz

### Add-on-Repository hinzufügen

1. In Home Assistant: **Einstellungen → Apps → App Store → Drei-Punkte-Menü →
   Repositories**.
2. Repository-URL hinzufügen:

   ```
   https://github.com/markusle84/DuplexScan
   ```

3. Das Add-on **DuplexScan** installieren.

## Scanner einrichten

Im Browser die IP des Druckers öffnen und unter **Scannen** zwei
FTP-Profile anlegen.

| Einstellung | „Duplex vorne“ | „Duplex hinten“ |
|---|---|---|
| Ziel | FTP | FTP |
| Host | IP der Home-Assistant-VM | IP der Home-Assistant-VM |
| Port | 2121 | 2121 |
| Benutzer | `duplex` | `duplex` |
| Passwort | siehe Einrichtungsseite | dito |
| Verzeichnis | `front` | `back` |
| Dateiname | `V` | `H` |
| Dateityp | PDF | PDF |
| Format | A4 | A4 |
| Auflösung | 300 dpi | 300 dpi |
| Beidseitig | Aus | Aus |
| Leerseiten überspringen | **Aus** | **Aus** |
| Auto-Entzerrung | Ein | Ein |

> **Wichtig:** „Leerseiten überspringen“ muss aus bleiben. Sonst kann die
> Zuordnung von Vorder- und Rückseiten kippen. Die Leerseiten-Erkennung
> übernimmt DuplexScan.

Die genauen Zugangsdaten (IP, Port, Benutzer, Passwort) zeigt die
Einrichtungsseite des Add-ons.

## Benutzung

1. Stapel einlegen und am Drucker **Duplex vorne** starten.
2. Stapel wenden und **Duplex hinten** starten.
3. Beim ersten Mal hält DuplexScan den Auftrag an. In der Oberfläche
   „Rückseiten umkehren“ und „Rückseiten 180° drehen“ prüfen, dann
   **Als Kalibrierung übernehmen** und **Speichern**.
4. Danach läuft jeder Scan automatisch.

### Sicherheitsnetz

Automatisch gespeichert wird nur, wenn der Auftrag eindeutig ist:

- genau eine Vorderseiten- und eine Rückseitendatei
- Seitenzahlen passen (Vorderseiten = Rückseiten oder Rückseiten + 1)
- PDFs sind lesbar

Bei Auffälligkeiten hält die App den Auftrag an und schickt eine persistente
Meldung. Nichts Unsicheres landet in Paperless.

## Konfiguration

Die wichtigsten Optionen lassen sich in der Oberfläche ändern:

| Option | Standard | Bedeutung |
|---|---|---|
| `ftp_port` | `2121` | FTP-Port für den Scanner |
| `pasv_min_port` / `pasv_max_port` | `30000` / `30009` | Passiv-Ports |
| `pasv_address` | automatisch | IP, die der Scanner im Passivmodus bekommt |
| `output_dir` | `/share/scans` | Zielordner |
| `filename_prefix` | `scan` | Präfix der Dateinamen |
| `reverse_backs` | `true` | Rückseiten in umgekehrter Reihenfolge |
| `rotate_backs` | `0` | Rückseiten um 180° drehen |
| `blank_threshold` | `0.001` | Ab hier gilt eine Seite als leer |
| `suspicious_threshold` | `0.005` | Ab hier wird eine Seite nur markiert |
| `blank_detection_enabled` | `true` | Leerseiten erkennen und automatisch entfernen |
| `auto_save` | `true` | Automatisch speichern |
| `single_sided_timeout` | `15` | Minuten ohne Rückseiten bis zur Meldung |
| `paperless_enabled` | `false` | Upload nach Paperless-ngx |
| `paperless_url` | leer | Paperless-Basis-URL, meist `http://<host>:8000` |
| `paperless_tag` | leer | Optionaler Tag für hochgeladene Dokumente |
| `retention_days` | `30` | Aufbewahrung der Originale |

### Paperless-ngx

Aktiviere in den Einstellungen **Upload** und trage die vollständige URL inklusive
Schema ein:

- Lokale Paperless-ngx-Instanz, meist `http://paperless.local:8000` oder
  `http://192.168.1.20:8000`. Port 8000 spricht normales HTTP.
- `https://…` nur verwenden, wenn Paperless hinter einem Reverse Proxy läuft,
  der TLS beendet. Dann den Hostnamen des Proxys eintragen.

Den API-Token erzeugst du in Paperless unter **Einstellungen → API-Tokens**. Der
optionale Tag wird automatisch angelegt, falls er fehlt. Fehlgeschlagene Uploads
bleiben in einer persistenten Wiederholungsqueue; nach acht Versuchen erhältst du
eine einmalige persistente Meldung in Home Assistant. Mit **Verbindung testen**
in den Einstellungen prüfst du URL und API-Token, ohne zu speichern; der Test
legt keinen Tag an.

Steht im Log `SSL: WRONG_VERSION_NUMBER`, spricht die URL sehr wahrscheinlich
`https://` mit einem HTTP-Port an. Korrigiere sie auf `http://<host>:8000` oder
verwende die HTTPS-Adresse des Reverse-Proxys.

Die Oberfläche ist die maßgebliche Quelle. Einstellungen liegen in
`/data/settings.json` und überstehen Neustarts und Add-on-Updates. Änderst du
eine Add-on-Option in Home Assistant, wird nur dieser geänderte Wert beim
nächsten Start einmalig übernommen; unveränderte Optionen überschreiben die
Werte aus der Oberfläche nicht. Das Passwort wird beim ersten Start automatisch
erzeugt und auf der Seite **Scanner einrichten** angezeigt.

## Entwicklung

```bash
python3 -m venv .venv
.venv/bin/pip install -r duplexscan/requirements.txt -r requirements-dev.txt
.venv/bin/pytest -q
.venv/bin/ruff check duplexscan
```

Lokal starten (ohne Home Assistant):

```bash
DUPLEXSCAN_DATA=./dev-data DUPLEXSCAN_SHARE=./dev-share \
  .venv/bin/uvicorn app.main:app --app-dir duplexscan --port 8099
```

Der FTP-Server lauscht dann auf Port 2121. Für lokale Tests kann die
Passiv-Adresse über `pasv_address` gesetzt werden.

Rauchtest gegen die laufende Instanz (FTP-Upload, Paarung, Speichern, UI):

```bash
.venv/bin/python scripts/smoke_test.py
```

### Tests

Die Tests erzeugen synthetische PDFs und prüfen Sortierung, Leerseiten,
Drehung und die Speicherung. Der echte Scanner wird nicht benötigt.

## Releases

- Version in `duplexscan/config.yaml` ist die Quelle der Wahrheit.
- Tags haben die Form `v0.1.0`.
- GitHub Actions baut bei jedem Tag `amd64` und `aarch64` und pusht nach GHCR.
- Changelog-Einträge werden auf Englisch geschrieben.
- Release erstellen:

  ```bash
  .venv/bin/python scripts/release.py minor
  ```

## Datenschutz

- Der FTP-Zugang ist auf `front` und `back` beschränkt, aber unverschlüsselt.
  Das ist im lokalen Netz üblich; für öffentliche Netze ist das Add-on nicht
  gedacht.
- Das Paperless-Token wird nur in `/data/settings.json` auf der HA-VM
  gespeichert, nie im Repository.
- Die Originale bleiben höchstens `retention_days` Tage erhalten.

## Mitwirken

Fehlerberichte und Funktionswünsche sind willkommen in den
[GitHub Issues](https://github.com/markusle84/DuplexScan/issues). Pull Requests
ebenfalls.

## Lizenz

MIT – siehe [LICENSE](LICENSE).
