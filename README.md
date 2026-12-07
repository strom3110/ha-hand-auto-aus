# Hand / Automatik / Aus – Zeitschaltung für Home Assistant

Integration (über HACS bzw. den Marketplace installierbar): eine **Gruppe** mit gemeinsamem Zeitplan und
Betriebsartenschalter **Hand Ein / Automatik / Aus / Manuell** schaltet **mehrere Ausgänge**. Jeder Ausgang ist eine Steckdose,
ein Licht oder eine KNX-Gruppenadresse und hat **eigene Rückmeldung und eigenen Status**.

[![Im Marketplace / HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=strom3110&repository=ha-hand-auto-aus&category=integration)

## Aufbau

```
Gruppe „Steckdosen Zeitplan“             ← Betriebsart, Zeiten, Wochentage, Monate, Kalender
 ├─ Ausgang „Steckdose Fenster“  0/3/1   ← eigener Modus, Rückmeldung 0/3/3, eigener Status
 ├─ Ausgang „Steckdose TV“       0/3/0   ← eigener Modus, Rückmeldung 0/3/2, eigener Status
 └─ …
```

## Funktionen

**Betriebsart der Gruppe**

| Betriebsart | Ausgänge im Modus „Wie Gruppe“ |
|---|---|
| **Hand Ein** | dauerhaft EIN |
| **Automatik** | EIN/AUS nach Zeitplan |
| **Aus** | dauerhaft AUS |
| **Manuell** | HA schaltet nicht – Bedienung nur am Gerät bzw. KNX-Taster, kein stündliches Senden |

**Modus je Ausgang:** *Wie Gruppe* (Standard) oder fest *Hand Ein / Automatik / Aus / Manuell*. So kann z. B. eine
Steckdose dauerhaft aus bleiben, während die anderen dem Zeitplan folgen.

**Zeitplan der Gruppe**
- je zwei Zeitfenster für **Werktag (Mo–Fr)** und **Wochenende (Sa, So)**, auch über Mitternacht (ein Fenster gehört
  zu dem Tag, an dem es beginnt). Ist Ein gleich Aus, ist das Fenster abgeschaltet.
- **Wochentage** Montag bis Sonntag und **Monate** Januar bis Dezember als Schalter.
- **Kalender (optional):** z. B. ein lokaler Kalender „Urlaub“ sperrt die Automatik oder gibt sie frei.
- Wahlweise statt der eigenen Zeiten ein vorhandener **Zeitplan-Helfer**.

**Ausgänge**
- KNX: eine oder mehrere Gruppenadressen (DPT 1 über `knx.send`) und/oder Entitäten (`switch`, `light`, `input_boolean`, `fan`).
- **Rückmeldung je Ausgang:** nach dem Senden wird die Statusadresse geprüft, bei Abweichung erneut gesendet; bleibt sie aus,
  meldet der Ausgang eine Störung (und auf Wunsch eine Benachrichtigung). Die Gruppe zeigt, ob irgendein Ausgang gestört ist.
- **Stündliches Senden** (KNX) je Betriebsart einstellbar, Minute wählbar.
- Nach einem Neustart wird der Sollzustand nach 30 s neu gesetzt; Betriebsarten, Zeiten usw. bleiben erhalten.

### Entitäten

| Gruppe | Bedeutung |
|---|---|
| `select.<gruppe>_betriebsart` | Hand Ein / Automatik / Aus / Manuell |
| `binary_sensor.<gruppe>_ausgang_soll` bzw. `…_gruppe_soll` | Soll der Gruppe, Zeitplan-Grund, nächster Wechsel |
| `binary_sensor.<gruppe>_ruckmeldung_storung` | irgendein Ausgang gestört (Attribut: welche) |
| `time.<gruppe>_zeit_…`, `time.<gruppe>_wochenende_zeit_…` | Schaltzeiten Werktag / Wochenende |
| `switch.<gruppe>_montag` … `_sonntag`, `_januar` … `_dezember` | Wochentage, Monate |

| Je Ausgang (eigenes Gerät) | Bedeutung |
|---|---|
| `select.<ausgang>_modus` | Wie Gruppe / Hand Ein / Automatik / Aus / Manuell |
| `binary_sensor.<ausgang>_soll` | Sollzustand; Attribute: Grund, wirksame Betriebsart, Rückmeldung, zuletzt gesendet |
| `binary_sensor.<ausgang>_storung` | Rückmeldung fehlt (nur mit Rückmeldung) |

## Voraussetzungen

- Home Assistant 2025.6 oder neuer
- Für KNX: die KNX-Integration ist eingerichtet

## Installation

**Über HACS / Marketplace**
1. *Einstellungen → Marketplace* (bis HA 2026.10: HACS) → ⋮ → *Benutzerdefiniertes Repository* →
   `https://github.com/strom3110/ha-hand-auto-aus`, Kategorie **Integration**.
2. „Hand Automatik Aus“ herunterladen und Home Assistant neu starten.

**Manuell**
- Den Ordner `custom_components/hand_auto_aus` nach `/config/custom_components/` kopieren und HA neu starten.

## Einrichtung

1. *Einstellungen → Geräte & Dienste → Integration hinzufügen → „Hand Automatik Aus“*: Name der Gruppe eingeben
   (Zeitplan-Helfer leer lassen).
2. An der Integration **„Ausgang hinzufügen“**: Name, KNX-Adresse, Rückmeldung (und/oder Entitäten). Für jede Steckdose wiederholen.
3. Zeiten, Wochentage und Monate an den Entitäten der Gruppe einstellen.
4. Unter **Konfigurieren** (Gruppe): Kalender, Rückmeldeprüfung, stündliches Senden.

Einen Ausgang ändern oder löschen: an der Integration beim Ausgang ⋮ → *Neu konfigurieren* bzw. *Löschen*.

## Dashboard-Beispiel

Je Ausgang eine Kachel-Gruppe:

```yaml
type: grid
cards:
  - type: heading
    heading: Steckdose TV
    heading_style: subtitle
  - type: tile
    entity: select.steckdose_tv_modus
    name: Modus
    features: [{ type: select-options }]
    grid_options: { columns: full }
  - type: tile
    entity: switch.wohnzimmer_steckdose_tv      # Rückmeldung
    name: Ist
    grid_options: { columns: 4 }
  - type: tile
    entity: binary_sensor.steckdose_tv_soll
    name: Soll
    grid_options: { columns: 4 }
  - type: tile
    entity: binary_sensor.steckdose_tv_storung
    name: Störung
    grid_options: { columns: 4 }
```

Übersicht aller Ausgänge (passt sich automatisch an):

```yaml
type: markdown
content: >
  | Ausgang | Modus | Soll | Ist | |
  |---|---|---|---|---|
  {% for e in integration_entities('hand_auto_aus') | select('match', 'binary_sensor\\..*_soll$')
     | reject('in', integration_entities('hand_auto_aus') | select('match', '.*gruppe_soll$') | list) %}
  {%- set a = states[e].attributes %}{% if a.ausgang %}
  | {{ a.ausgang }} | {{ a.wirksame_betriebsart }} | {{ 'EIN' if is_state(e,'on') else 'AUS' }} | {{ a.rueckmeldung or '–' }} | {{ '⚠️' if a.stoerung else '' }} |
  {%- endif %}{% endfor %}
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

- **1.3.0** – Gruppe mit mehreren Ausgängen („Ausgang hinzufügen“), je Ausgang eigenes Gerät mit Modus, Soll, Rückmeldung
  und Störung. Bestehende Einträge werden automatisch umgestellt: der bisherige Ausgang wird der erste Ausgang der Gruppe.
- **1.2.0** – Schaltzeiten getrennt für Werktag und Wochenende. Beim Update übernimmt das Wochenende die bisherigen Zeiten.
- **1.1.0** – Schaltzeiten, Wochentage und Monate als eigene Entitäten. Zeitplan-Helfer nur noch optional.
- **1.0.0** – Erste Version.
