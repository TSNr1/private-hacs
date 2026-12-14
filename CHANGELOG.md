# Changelog

## [0.1.1] - 2026-12-14

Dieses Release macht Installation und Update robuster und sicherer. Es ändert
nichts an der Bedienung; bestehende Einträge funktionieren unverändert weiter.

### Behoben

- Ein fehlgeschlagenes Update zerstört die installierte Version nicht mehr. Die
  neue Version wird zuerst in einem Staging-Ordner neben `custom_components`
  entpackt und erst am Ende gegen den alten Ordner getauscht. Schlägt etwas
  fehl, bleibt die funktionierende Version unverändert liegen, und der
  Staging-Ordner wird aufgeräumt.
- Das Entfernen eines Repositories kann nicht mehr den gesamten Ordner
  `custom_components` löschen: Integrationsnamen werden jetzt strikt geprüft
  (nur Kleinbuchstaben, Ziffern und Unterstriche), sodass Werte wie `.`, `..`
  oder `a/b` abgelehnt werden. Die Prüfung gilt beim Hinzufügen, Installieren
  und Entfernen.
- Die Commit-Auflösung für Tags liest nicht mehr nur die erste Seite der Tags
  (rund 30), sondern fragt den Commit des Tags direkt ab. Das funktioniert auch
  bei Repositories mit sehr vielen Tags und bei annotierten Tags.
- Ein erreichtes GitHub-Rate-Limit (HTTP 429, oder 403 mit Rate-Limit-Hinweisen)
  wird nicht mehr als Authentifizierungsfehler gemeldet, sondern als eigener
  Fehler mit Hinweis auf den Reset-Zeitpunkt. Dadurch löst ein Rate-Limit keine
  Aufforderung zur erneuten Anmeldung mehr aus.
- Schlägt nach einer erfolgreichen Installation nur die Abfrage des Commits
  fehl, bleibt die Installation gültig; der Fehler wird nur protokolliert.
- Ein Ordner mit losen Dateien in `custom_components/` (zum Beispiel eine
  README) wird nicht mehr als zweite Integration gezählt.
- Beschädigte oder unlesbare Archive führen zu einer verständlichen
  Fehlermeldung statt zu einem unbehandelten Fehler.

### Neu

- Größenlimits: Der Download eines Archivs ist auf 50 MiB begrenzt und eine
  entpackte Integration auf 100 MiB. Das schützt vor versehentlich riesigen
  Repositories und vor Archiv-Bomben.
- Tests für Installer und GitHub-Client (27 Fälle) sowie ein Test-Job in der
  CI.

### Geändert

- Drei Stilhinweise von Ruff (Import-Reihenfolge in `__init__.py` und
  `config_flow.py`, Anführungszeichen in `repository.py`) sind automatisch
  korrigiert, damit der Ruff-Check in der CI grün ist. Das Verhalten ändert
  sich dadurch nicht.

### Nicht getestet

- Die Änderungen sind per Unit-Test geprüft, aber noch nicht auf einer echten
  Home-Assistant-Instanz oder gegen die echte GitHub-API ausprobiert.
