# Changelog

Alle nennenswerten Änderungen an diesem Projekt.

## [0.1.4] - 2026-12-05

### Geändert

- Leerseiten-Erkennung in den Einstellungen abschaltbar; ausgeschaltet bleiben alle Seiten erhalten.

## [0.1.3] - 2026-12-04

### Geändert

- Sicherheitsnetz für FTP-Uploads, die erst nach dem Transfer umbenannt werden. Dateinamen-Präfix wird bereinigt.

## [0.1.2] - 2026-12-04

### Geändert

- Zeitzone im Container (tzdata) für lokale Dateinamen ergänzt. Hinweise zu veröffentlichten Ports in den Einstellungen. Aufträge mit fehlender letzter Rückseite werden angehalten.

## [0.1.1] - 2026-12-04

### Geändert

- Persistente Benachrichtigungen werden nach dem Speichern oder Verwerfen automatisch entfernt. Auftragsseite aktualisiert sich während der Verarbeitung selbst.

## [0.1.0] - 2026-12-04

### Hinzugefügt

- Grundgerüst des Home-Assistant-Add-ons `duplexscan`
- FTP-Server mit getrennten Ordnern `front` und `back`
- Zusammenführen zweier PDFs zu einem Dokument
- Verschränken der Vorder- und Rückseiten
- Optionale Umkehrung und 180°-Drehung der Rückseiten
- Leerseiten-Erkennung über Tintenanteil
- Vorschau mit Seitenbildern und Behalten-Schalter
- Automatisches Speichern nach `/share/scans`
- Paperless-ngx-Upload mit Wiederholungsqueue
- Persistente Benachrichtigungen in Home Assistant
- Einrichtungsseite mit Scanner-Profilen und FTP-Zugangsdaten
