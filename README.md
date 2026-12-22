Ein Produkt von der Schülerfirma dispektrum  (https://www.dispektrum.rbgl.de)  am Robert-Bosch-Gymnasium Langenau.
<img width="200" height="200" alt="logodispektrum" class="rechts" src="https://github.com/user-attachments/assets/dd5bf181-4881-4ee9-b78e-73ff8ef0039a" />

# Konferenz-Manager für Home Assistant

Verwaltet mehrere **parallel stattfindende Konferenzen** (je Raum ein Timer), gleicht sie mit der **echten Uhrzeit** ab und zeigt **Verzug** rot an.

- Konferenzdauer und Plan kommen aus der CSV, der **Start erfolgt von Hand** (auch früher als geplant).
- Das Dashboard zeigt Countdown, Ist-Start, Prognose-Ende, Verzug und einen Zeitverlauf (Plan gegen Ist/Prognose) aller Konferenzen des Raums.
- Verzug wird **rot**, früher als geplant **grün** dargestellt.

<img width="1476" height="1683" alt="Bildschirmfoto vom 2026-12-12 14-40-35" src="https://github.com/user-attachments/assets/d9521cd4-baa7-4e62-86b5-d4d0f98b959c" />

## Installation

### Schnellinstallation (ein Befehl)

```sh
curl -fsSL https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | sh
```

(ohne `curl`: `wget -qO- https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | sh`)

Wo ausführen?

| Installation | Wo |
|---|---|
| Home Assistant OS / Supervised | im Add-on „Terminal & SSH“ bzw. „Advanced SSH & Web Terminal“ |
| Home Assistant Container (Docker/Podman) | auf dem Docker-Host (mit `sudo` bzw. als root) |
| Home Assistant Core (venv) | auf dem Server, auf dem `hass` läuft (mit `sudo` bzw. als root) |
| YunoHost (`homeassistant_ynh`) | auf dem YunoHost-Server als root (`sudo -i`) |

Das Script findet den Konfigurationsordner automatisch (laufender `hass`-Prozess, Docker-Mount von `/config`, bekannte Pfade wie `/config`, `/homeassistant`, `/home/yunohost.app/homeassistant`, `~/.homeassistant`), kopiert die Integration nach `custom_components/konferenz_manager`, setzt den Dateibesitzer passend und startet Home Assistant neu (`ha core restart`, `docker restart` bzw. `systemctl restart`). Erneutes Ausführen aktualisiert die Integration.

Optionen (Umgebungsvariablen hinter dem `|`):

```sh
curl -fsSL https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | KM_CONFIG_DIR=/pfad/zur/config sh   # Ordner fest vorgeben
curl -fsSL https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | KM_NO_RESTART=1 sh                  # nicht neu starten
curl -fsSL https://raw.githubusercontent.com/SFZUlm/konferenz-manager/main/install.sh | KM_REF=v1.3.2 sh                    # bestimmter Branch/Tag
```

Danach weiter mit Schritt 3 unten.

### Manuelle Installation

1. Ordner `custom_components/konferenz_manager` in dein Home-Assistant-Verzeichnis `/config/custom_components/` kopieren.
2. Home Assistant neu starten.
3. *Einstellungen → Geräte & Dienste → Integration hinzufügen → Konferenz-
Manager* (keine weiteren Eingaben).
4. Dashboard bearbeiten → *Karte hinzufügen* → **Manuell**:

```yaml
type: custom:konferenz-manager-card
```

Die Karte wird von der Integration automatisch geladen (keine Lovelace-Ressource nötig). Nach einem Update einmal den Browser-Cache leeren (Strg+F5).

Optionale Karten-Einstellungen:

```yaml
type: custom:konferenz-manager-card
title: Konferenz-Manager
show_timeline: true     # Zeitverlauf anzeigen
show_upload: true       # Upload-Button anzeigen (erst nach Entsperren sichtbar)
timeline_items: 3       # Zeitverlauf: laufende Konferenz + so viele kommende (0 = alle)
show_logo: true         # dispektrum-Logo oben rechts (false blendet es aus)
# logo_url: /local/mein-logo.png   # optional: anderes Logo
columns: 2              # Spaltenzahl in der PC-Darstellung (Standard 2, Mobil ist immer 1 Spalte)
# entities: nicht angeben! Standardmäßig werden die Räume aus der CSV automatisch gefunden.
# (Nur nötig, wenn Sie bewusst nur bestimmte Räume zeigen wollen, z. B.
#  entities: [sensor.konferenz_raum_012_status])
```

## Darstellung PC / Mobil

Oben in der Karte wählst du mit dem Umschalter **PC** oder **Mobil**:

- **PC:** Die Räume stehen nebeneinander.
- **Mobil:** Die Räume stehen untereinander, Ring und Buttons sind für Touch angepasst und die Uhr ist kürzer.

Die Auswahl wird im jeweiligen Browser bzw. in der Handy-App gemerkt. Beim ersten Öffnen wird nach der Bildschirmbreite vorbelegt (bis 700 px = Mobil). Für die PC-Darstellung braucht die Karte genug Breite: am besten die Dashboard-Ansicht „Panel (1 Karte)“ oder eine volle Breite im Bereiche-Layout verwenden.

## CSV-Format

Trennzeichen `;`, `,` oder Tab, UTF-8 oder Excel-Kodierung. Pflichtspalten (Namen werden flexibel erkannt):

| Spalte | erkannte Namen |
|---|---|
| Start | Start, Startzeit, Startzeitpunkt, Beginn, Von |
| Stopp | Stopp, Stop, Ende, Endzeit, Bis |
| Name | Konferenzname, Name, Titel, Thema, Veranstaltung |
| Raum | Raum, Raumname, Saal, Ort (fehlt die Spalte: „Raum 1“) |
| Datum | Datum, Tag (optional; sonst heute, oder das Datum aus dem Upload/Service) |
| Klassenlehrer | Klassenlehrer, Klassenlehrerin, Klassenlehrer/in, Klassenleitung (optional; wird bei der aktuellen und der nächsten Konferenz angezeigt) |

**Räume:** Der Raumname wird genau so angezeigt, wie er in der CSV steht (Schreibweise der ersten Zeile). Es werden nur die **ersten zwei Räume** der Datei verwendet, in der Reihenfolge ihres ersten Auftretens (der erste steht links bzw. oben). Als Raumname ist jeder Text möglich, auch mit Sonderzeichen, Ziffern oder Umlauten. Räume werden am exakten Namen unterschieden („Raum 1“ und „Raum-1“ sind zwei Räume). Alle Zeilen mit identischem Raumnamen gehören zusammen, Groß-/Kleinschreibung und mehrfache Leerzeichen spielen dabei keine Rolle. Zeilen weiterer Räume werden ignoriert, die Karte meldet das nach dem Upload als Hinweis.

Weitere Spalten (z. B. Klasse/Referent) bleiben als Zusatzinfo erhalten. Zeiten können `09:30`, `2026-12-11 09:30` oder `11.12.2026 09:30` lauten. Zeilen mit Fehlern werden übersprungen und gemeldet, der Rest wird importiert. Ein Beispiel liegt bei: `beispiel-konferenzplan.csv`.

**Upload:** Button „CSV hochladen“ auf der Karte (ersetzt den bestehenden Plan), oder per Service `konferenz_manager.import_csv` mit `path` (Datei muss in `/config` liegen oder in `allowlist_external_dirs` stehen) oder `content`.

## So wird der Verzug berechnet

- **Laufende Konferenz:** Ende = jetzt + Restdauer (Plandauer minus tatsächlich gelaufene Zeit ohne Pausen). Verzug = Prognose-Ende minus Plan-Ende. Früher Start ergibt negative Werte (grün).
- **Überzug:** Läuft die Konferenz länger als ihre Plandauer, wird der Ring rot, die Zeit zählt mit „+“ weiter, der Verzug wächst.
- **Pause:** verschiebt das Ende, der Verzug wächst während der Pause.
- **Noch nicht gestartete Konferenz:** Nach der geplanten Startzeit gilt der Start als überfällig, der Verzug wächst bis zum Start.
- **Folgekonferenzen:** Prognose-Start = spätestens Plan-Start, aber nie vor jetzt und nie vor dem Prognose-Ende der vorherigen Konferenz. Ein Überzug verschiebt also die folgenden Konferenzen, ein früher Start schiebt sie nicht vor ihren Plan-Start.
- Toleranz: Abweichungen unter 30 Sekunden gelten als „im Plan“.
- Die Kreisringe: außen der Ist-Fortschritt, innen dünn der Soll-Fortschritt laut Plan.

## Bedienung

Nach dem Entsperren je Raum: vorherige Konferenz · zurücksetzen · **Start/Pause** · neu starten · beenden · nächste Konferenz. „Beenden“ speichert das Ist-Ende und springt zur nächsten Konferenz. Alles bleibt über Neustarts von Home Assistant erhalten (Timer laufen in Echtzeit weiter).

## Kennwortschutz

Buttons und CSV-Upload erscheinen auf der Karte erst nach Klick auf **„Entsperren“** und Eingabe des Kennworts. Die reine Anzeige (Countdown, Verzug, Zeitverlauf) bleibt für alle sichtbar.

- **Startkennwort:** `kmdispektrum`
- **Ändern:** *Einstellungen → Geräte & Dienste → Konferenz-Manager → Konfigurieren*. Gespeichert wird nur ein Hash, nicht das Kennwort selbst.
- **Freischaltung:** gilt nur für den aktuellen Browser-Tab. „Sperren“ oder Tab schließen hebt sie auf.
- **Serverseitig geprüft:** Die Karte sendet Aktionen mit dem Kennwort über die angemeldete WebSocket-Verbindung, den Upload mit einem Header. Auch Service-Aufrufe von angemeldeten Personen (z. B. in den Entwicklerwerkzeugen) brauchen das Feld `password`. Automationen ohne Benutzerkontext brauchen es nicht. Skripte, die eine Person startet, tragen deren Benutzerkontext und brauchen das Feld ebenfalls.
- **Fehlversuche:** Nach 5 falschen Eingaben ist der jeweilige Benutzer 5 Minuten gesperrt.
- **Grenzen:** Das Kennwort geht im Klartext über die Verbindung zu Home Assistant, nutze also HTTPS oder ein vertrauenswürdiges Netz. Wer Dateizugriff auf die Home-Assistant-Installation hat, kann den Schutz umgehen.

## Entitäten und Services

Je Raum entstehen drei Sensoren (Beispiel Raum A):

- `sensor.konferenz_raum_a_status` (idle / running / paused / finished, mit allen Detaildaten als Attribute)
- `sensor.konferenz_raum_a_verzug` (Minuten, positiv = Verzug)
- `sensor.konferenz_raum_a_voraussichtliches_ende` (Zeitstempel)

Services (`konferenz_manager.*`, jeweils mit optionalen Feldern `room` und `password`): `start`, `pause`, `resume`, `toggle`, `finish`, `reset`, `restart`, `next`, `previous`, sowie `import_csv` und `clear_plan`. Gibt es nur einen Raum, kann `room` entfallen.

Beispiel-Automation (Hinweis bei mehr als 5 Minuten Verzug):

```yaml
triggers:
  - trigger: numeric_state
    entity_id: sensor.konferenz_raum_a_verzug
    above: 5
actions:
  - action: notify.notify
    data:
      message: "Raum A liegt {{ states('sensor.konferenz_raum_a_verzug') }} Minuten hinter dem Plan."
```

## Tests

- `tests/` – Logik (Verzug, früher Start, Pause, Überzug, CSV, lange Pläne), `python -m pytest tests`; `card_ui_check.py` prüft die Karte im Browser (Entsperren, Upload, Zeitverlauf) mit Playwright
- `tests_ha/` – Integration gegen echtes Home-Assistant-Core (Config Flow, Sensoren, Services, Upload, Persistenz), benötigt `pytest-homeassistant-custom-component`; getrennt von `tests/` ausführen.
