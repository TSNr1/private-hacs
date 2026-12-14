# Changelog

## [0.3.1] - 2026-12-14

Dieses Release zeigt in der Updates-Ansicht von Home Assistant bei jedem
Eintrag das Icon der jeweiligen Integration an, statt für alle das Icon von
Private HACS. Am Verhalten ändert sich sonst nichts.

### Geändert

- **Icon der verwalteten Integration:** Die Update-Entität eines Repositorys
  verwendet jetzt das Bild `brand/icon.png` der installierten Integration, wenn
  es das gibt. Voraussetzungen: Home Assistant 2026.3 oder neuer (ab dann liefert
  Home Assistant die Bilder aus dem Integrationsordner selbst aus), die
  Integration ist Home Assistant seit dem letzten Start bekannt und ihr Ordner
  enthält `brand/icon.png`. Fehlt eine dieser Voraussetzungen, bleibt es beim
  bisherigen Icon von Private HACS. Eine frisch installierte Integration zeigt
  deshalb bis zum nächsten Neustart noch das Private-HACS-Icon.
- Der Gerätekopf „Private HACS“ und die Reparaturhinweise behalten das
  Private-HACS-Icon, denn sie gehören zu Private HACS selbst.

### Neu

- Tests: 6 neue Home-Assistant-Tests für die Icon-Auswahl (eigenes Icon, neuere
  Versionen, ältere Version, kein Icon, Integration noch unbekannt, Icon taucht
  nach einer Änderung auf) und ein Unit-Test für die Prüfung des Icons im
  Ordner.

### Hinweise

- Nicht getestet: die Anzeige auf einer laufenden Home-Assistant-Instanz. Die
  Testumgebung hat Home Assistant 2026.2.3, die Auswahl wurde dort mit einer
  vorgetäuschten Versionsnummer geprüft. Die Adresse `/api/brands/integration/
  <name>/icon.png` entspricht der, die Home Assistant selbst für Update-
  Entitäten verwendet.

## [0.3.0] - 2026-12-14

Dieses Release macht Updates umkehrbar und Private HACS auf Deutsch benutzbar:
Wenn eine neue Version einer Integration Probleme macht, geht man mit einem
Klick zur vorherigen zurück. Außerdem gibt es einen Diagnose-Download ohne
Token und eine vollständige deutsche Übersetzung. Bestehende Einträge und
Einstellungen funktionieren unverändert weiter, es sind keine Migrationen
nötig.

### Neu

- **Rollback auf die vorherige Version:** Bei jeder Installation oder jedem
  Update bleibt die ersetzte Version im Ordner `.private_hacs_backups/<name>/`
  neben `custom_components/` erhalten (eine Version pro Integration, Home
  Assistant lädt sie nie). Am Gerät des Repositorys gibt es den Button
  „Vorherige Version wiederherstellen“, außerdem den Service
  `private_hacs.rollback` mit `full_name`. Danach erscheint wie nach einem
  Update der Reparaturhinweis zum Neustart. Die bisher installierte Version
  wird zur neuen Sicherung, ein zweiter Klick geht also wieder vorwärts. Der
  Button ist nicht verfügbar, solange keine frühere Version vorliegt, etwa
  direkt nach der ersten Installation. Eine Neuinstallation derselben Version
  überschreibt die Sicherung nicht, und das Entfernen eines Repositorys löscht
  auch dessen Sicherung. Die Update-Entität zeigt die Version zusätzlich im
  Attribut `previous_version`. Lässt sich die Sicherung nicht schreiben,
  schlägt die Installation deshalb nicht fehl, sie wird nur ohne Rollback
  ausgeführt und es steht eine Warnung im Log.
- **Diagnose-Download:** Auf der Seite von Private HACS lässt sich eine
  Diagnosedatei herunterladen. Sie enthält die verfolgten Repositorys mit
  Versionen, Update- und Rollback-Zustand, die Manifest-Versionen im
  installierten Ordner und in der Sicherung sowie die Home-Assistant-Version.
  Das GitHub-Token ist geschwärzt.
- **Deutsche Übersetzung:** Alle Texte (Einrichtung, Optionen, Services,
  Button, Reparaturhinweis) gibt es jetzt auch auf Deutsch. Die Übersetzung
  stammt von DeepL und verwendet die Sie-Form.
- Tests: 10 neue Installer-Tests für Sicherung und Wiederherstellung, 4 für die
  Versionsanzeige, 3 für die Übersetzungsdateien (gleiche Schlüssel und
  Platzhalter) und 10 Home-Assistant-Tests für Rollback und Diagnose.

### Geändert

- Der Text im Neustart-Dialog spricht jetzt allgemein von geänderten Dateien
  statt von einer Installation, weil derselbe Hinweis auch nach einem Rollback
  erscheint.
- Der Commit einer Version wird vor dem Herunterladen nachgeschlagen statt
  danach. Das ist dieselbe Anfrage an GitHub, nur früher, damit erkannt wird,
  ob wirklich eine andere Version installiert wird.

### Hinweise

- Nicht getestet: der Ablauf auf einer laufenden Home-Assistant-Instanz (Button,
  Service, Diagnose-Download und deutsche Texte sind nur in der Testumgebung
  geprüft).
- Der Rollback stellt die Dateien wieder her. Einstellungen, die die
  Integration selbst in ihrem Speicher abgelegt hat, bleiben unverändert.
- In den Optionen („Repository verwalten“) gibt es noch keine
  Rollback-Aktion, nur Button und Service.

## [0.2.1] - 2026-12-14

Dieses Release gibt Private HACS ein eigenes Erscheinungsbild: Statt des
Platzhalters „icon not available“ zeigt Home Assistant jetzt ein Symbol an,
ein weißes Haus mit Schlüsselloch auf blauem Grund. Am Verhalten der
Integration ändert sich nichts, bestehende Einträge und Einstellungen
bleiben unverändert.

### Neu

- **Eigenes Icon und Logo:** Im Ordner `custom_components/private_hacs/brand/`
  liegen `icon.png` (256 px), `icon@2x.png` (512 px), `logo.png` und
  `logo@2x.png`. Home Assistant ab Version 2026.3 liest diese Bilder
  direkt aus dem Integrationsordner und zeigt sie bei den Integrationen, im
  Updates-Dashboard, bei den Geräten und bei den Reparaturhinweisen an. Ältere
  Versionen zeigen weiterhin den Platzhalter. Das Motiv ist eigenständig
  gezeichnet und lehnt sich weder an das Home-Assistant- noch an das
  HACS-Logo an.
- Nicht getestet: Die Anzeige in einer laufenden Home-Assistant-Instanz. Nach
  dem Update und einem Neustart kann es nötig sein, die Browserseite einmal
  hart neu zu laden, weil Bilder zwischengespeichert werden.

## [0.2.0] - 2026-12-14

Dieses Release macht Updates sichtbar: Jedes installierte Repository erscheint
jetzt als Update-Entität im Updates-Dashboard von Home Assistant, und der
Neustart-Hinweis ist ein Repair-Issue mit Neustart-Knopf. Private HACS fragt
weiterhin nicht von selbst bei GitHub nach, bestehende Einträge funktionieren
unverändert weiter.

### Neu

- **Update-Entitäten:** Pro verfolgtem Repository gibt es eine `update`-Entität
  mit installierter und verfügbarer Version, Release-Link und Installation per
  Klick. Bei Release-Tracking wird der Release-Tag verglichen, bei Branch- und
  Tag-Tracking der Commit-SHA (Anzeige zum Beispiel `main@1a2b3c4`), ein fest
  eingestellter Commit hat nie ein Update. Bis zur ersten Prüfung ist der Zustand
  `unknown`. Neu hinzugefügte oder entfernte Repositories legen Entität und Gerät
  automatisch an beziehungsweise entfernen sie.
- **Manuelles Prüfen:** Der Button „Check for updates“ am Gerät „Private HACS“
  und der Service `private_hacs.check_updates` (optional mit `full_name`) fragen
  GitHub einmalig ab. Das Ergebnis wird gespeichert und überlebt Neustarts.
  Rate-Limit und abgelehnte Tokens werden verständlich gemeldet.
- **Repair-Issue „Restart required“:** Nach einer Installation oder einem Update
  erscheint ein Hinweis unter Einstellungen → Reparaturen mit Knopf zum
  sofortigen Neustart. Er verschwindet von selbst, sobald Home Assistant
  neu gestartet wurde, und wird beim Entfernen des Repositories zurückgenommen.
- Tests in einer echten Home-Assistant-Testumgebung (14 Fälle, eigener CI-Job)
  und 10 weitere Unit-Tests für die Versionslogik.

### Geändert

- Die Benachrichtigung „… ready“ nach einer Installation ist durch das
  Repair-Issue ersetzt. Der Dialog nach der Installation in den Optionen bleibt
  unverändert.
- `manifest.json`: Abhängigkeit `repairs` ergänzt.
- Der Speicher wird um die Felder `latest_version`, `latest_sha` und
  `last_checked` erweitert. Bestehende Daten werden ohne Migration weiter
  gelesen.

### Nicht auf einer echten Instanz getestet

- Die Änderungen sind in der Home-Assistant-Testumgebung geprüft, aber noch
  nicht auf einem echten Home Assistant mit echter GitHub-Verbindung. Insbesondere
  Aussehen und Beschriftung des Repair-Dialogs sind ungesehen.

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
