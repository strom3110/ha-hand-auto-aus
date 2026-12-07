# Hand / Automatik / Aus – Zeitschaltung für Home Assistant

Integration (über HACS bzw. den Marketplace installierbar): ein Betriebsartenschalter **Hand Ein / Automatik / Aus / Manuell**
für einen Ausgang, also eine beliebige Entität (Steckdose, Licht, Schalter …) und/oder eine **KNX-Gruppenadresse mit Rückmeldung**.

[![Im Marketplace / HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=strom3110&repository=ha-hand-auto-aus&category=integration)

## Funktionen

| Betriebsart | Ausgang |
|---|---|
| **Hand Ein** | dauerhaft EIN |
| **Automatik** | EIN/AUS nach Wochenplan, z. B. 05:00–08:00 und 16:00–23:00 |
| **Aus** | dauerhaft AUS |
| **Manuell** | HA schaltet nicht. Bedienung nur am Gerät bzw. KNX-Taster, kein stündliches Senden |

- **Schaltzeiten direkt in der Integration:** je zwei Zeitfenster für **Werktag (Mo–Fr)** und **Wochenende (Sa, So)**,
  auch über Mitternacht (ein Fenster gehört zu dem Tag, an dem es beginnt). Ist Ein gleich Aus, ist das Fenster abgeschaltet.
  Alles direkt im Dashboard änderbar, kein Helfer nötig.
- **Wochenkalender:** je ein Schalter Montag bis Sonntag.
- **Monatskalender:** je ein Schalter Januar bis Dezember.
- Wahlweise statt der eigenen Zeiten ein vorhandener **Zeitplan-Helfer** (grafischer Wocheneditor mit Zeiten je Tag).
- **Kalender (optional):** Ein HA-Kalender (z. B. lokaler Kalender „Urlaub“) sperrt die Automatik oder gibt sie frei.
- **Ausgang Entität:** `switch`, `light`, `input_boolean`, `fan`.
- **Ausgang KNX:** eine oder mehrere Gruppenadressen (DPT 1 über `knx.send`), optional mit Rückmeldung:
  - prüft nach dem Senden die Rückmeldung und sendet bei Abweichung erneut (Anzahl einstellbar)
  - meldet eine fehlende Rückmeldung als Benachrichtigung und über die Entität „Rückmeldung Störung“
  - **stündliches Senden**, für Hand Ein, Automatik und Aus getrennt einstellbar (Minute wählbar)
- Die Betriebsart bleibt über Neustarts erhalten. 30 s nach dem Start wird der Sollzustand neu gesetzt.

### Entitäten je Ausgang

| Entität | Bedeutung |
|---|---|
| `select.<name>_betriebsart` | Hand Ein / Automatik / Aus / Manuell |
| `binary_sensor.<name>_ausgang_soll` | Sollzustand. Attribute: Grund, nächster Wechsel, zuletzt gesendet, Rückmeldung |
| `binary_sensor.<name>_ruckmeldung_storung` | nur mit KNX-Rückmeldung: Störung, wenn die Rückmeldung nicht kommt |
| `time.<name>_zeit_1_ein` … `time.<name>_zeit_2_aus` | Schaltzeiten Werktag (ohne Zeitplan-Helfer) |
| `time.<name>_wochenende_zeit_1_ein` … `_wochenende_zeit_2_aus` | Schaltzeiten Wochenende (ohne Zeitplan-Helfer) |
| `switch.<name>_montag` … `switch.<name>_sonntag` | Wochentage (ohne Zeitplan-Helfer) |
| `switch.<name>_januar` … `switch.<name>_dezember` | Monate |

## Voraussetzungen

- Home Assistant 2025.1 oder neuer
- Für KNX: die KNX-Integration ist eingerichtet

## Installation

**Über HACS / Marketplace**
1. *Einstellungen → Marketplace* (bis HA 2026.10: HACS) → ⋮ → *Benutzerdefiniertes Repository* →
   `https://github.com/strom3110/ha-hand-auto-aus`, Kategorie **Integration**.
2. „Hand Automatik Aus“ herunterladen und Home Assistant neu starten.

**Manuell**
- Den Ordner `custom_components/hand_auto_aus` nach `/config/custom_components/` kopieren und HA neu starten.

## Einrichtung

1. *Einstellungen → Geräte & Dienste → Integration hinzufügen → „Hand Automatik Aus“*:
   Name und Ausgang wählen (Entität und/oder KNX-Adresse und Rückmeldung). Den Zeitplan-Helfer leer lassen.
2. Zeiten, Wochentage und Monate an den neuen Entitäten einstellen (Standard: 05:30–09:00 und 16:00–22:30 an Werktagen und am Wochenende, alle Monate).
3. Unter **Konfigurieren** stellst du Kalender, Rückmeldeprüfung und das stündliche Senden ein.

Für jeden weiteren Ausgang fügst du die Integration erneut hinzu.

## Dashboard-Beispiel

```yaml
type: grid
cards:
  - type: tile
    entity: select.steckdose_fenster_betriebsart
    name: Betriebsart
    grid_options:
      columns: full
    features:
      - type: select-options
  - type: tile
    entity: switch.wohnzimmer_steckdose_fenster
    name: Ausgang
    grid_options:
      columns: 6
  - type: tile
    entity: time.steckdose_fenster_zeit_1_ein
    name: Zeit 1 Ein
    grid_options:
      columns: 6
  - type: tile
    entity: time.steckdose_fenster_zeit_1_aus
    name: Zeit 1 Aus
    grid_options:
      columns: 6
```

## Blueprint (ohne Installation)

Wer keine Integration installieren will, findet unter `blueprints/automation/hand_auto_aus/` dieselbe Funktion als Blueprint
(mit eigenem Dropdown-Helfer statt der Select-Entität).

## Entwicklung

```bash
pip install pytest-homeassistant-custom-component
pytest tests
```

## Lizenz

MIT

## Änderungen

- **1.2.0** – Schaltzeiten getrennt für Werktag und Wochenende. Beim Update übernimmt das Wochenende die bisherigen Zeiten.
- **1.1.0** – Schaltzeiten, Wochentage und Monate als eigene Entitäten. Zeitplan-Helfer nur noch optional.
- **1.0.0** – Erste Version.
