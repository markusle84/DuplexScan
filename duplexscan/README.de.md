# DuplexScan

[English](README.md) | **Deutsch**

Zweiseitig scannen mit einem einseitigen ADF.

Der Scanner lädt die Vorderseiten nach `front` und die Rückseiten nach `back`.
DuplexScan führt beide PDFs zusammen, sortiert die Seiten abwechselnd, entfernt
Leerseiten und speichert das Ergebnis unter `/share/scans/JJJJ/MM/`. Optional
geht das PDF direkt an Paperless-ngx.

## Erste Schritte

1. Add-on starten und **Scanner einrichten** öffnen.
2. Am Brother-Gerät zwei FTP-Profile anlegen (siehe Tabelle in der Oberfläche).
3. Ersten vollständigen Scan durchführen.
4. Der Auftrag wird angehalten. Rückseiten-Ausrichtung prüfen, als Kalibrierung
   übernehmen und speichern.
5. Danach läuft jeder Scan automatisch.

## Wichtig

- „Leerseiten überspringen“ am Scanner **aus** lassen.
- Die Passiv-Ports `30000`–`30009` müssen veröffentlicht sein.
- Der FTP-Zugang ist unverschlüsselt und für das lokale Netz gedacht.
- Für Paperless-ngx die vollständige URL mit Schema verwenden, meist
  `http://<host>:8000`. `https://` ist nur hinter einem Reverse Proxy nötig.

Die vollständige Dokumentation steht im
[Repository](https://github.com/markusle84/DuplexScan).
