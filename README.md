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
- **Wiederholung und Gültigkeit:** jede Woche oder nur alle 2 bis 52 Wochen (mit Startwoche), *gültig ab* und
  *gültig bis*, einzelne **Tage auslassen** (z. B. im Kalender der Karte antippen).

**Ausgänge**
- KNX: eine oder mehrere Gruppenadressen (DPT 1 über `knx.send`) und/oder Entitäten (`switch`, `light`, `input_boolean`, `fan`).
- **Rückmeldung je Ausgang:** nach dem Senden wird die Statusadresse geprüft, bei Abweichung erneut gesendet; bleibt sie aus,
  meldet der Ausgang eine Störung (und auf Wunsch eine Benachrichtigung). Die Gruppe zeigt, ob irgendein Ausgang gestört ist.
- **Stündliches Senden** (KNX) je Betriebsart einstellbar, Minute wählbar.
- Nach einem Neustart wird der Sollzustand nach 30 s neu gesetzt; Betriebsarten, Zeiten usw. bleiben erhalten.

**Protokoll, Fehlerstopp, Rechte**
- **Protokoll:** Schalten, Moduswechsel, geänderte Einstellungen und Fehler – mit Zeit und Benutzer. Gespeichert
  werden die letzten 1000 Einträge aller Gruppen.
- **Fehlerstopp:** nach 3 Fehlern in Folge (Senden fehlgeschlagen oder Rückmeldung fehlt) schaltet die Gruppe nicht
  mehr und meldet sich mit einer Benachrichtigung. *Fortsetzen* in der Karte oder über den Dienst `hand_auto_aus.fortsetzen`.
  Anzahl einstellbar, 0 = aus.
- **Benutzerrechte je Gruppe:** unter *Konfigurieren* die Benutzer wählen, die ändern dürfen (leer = alle). Admins und
  Automationen dürfen immer; alle anderen sehen die Gruppe nur. Home Assistant prüft das auch bei Dienstaufrufen.

### Entitäten

| Gruppe | Bedeutung |
|---|---|
| `select.<gruppe>_betriebsart` | Hand Ein / Automatik / Aus / Manuell |
| `binary_sensor.<gruppe>_ausgang_soll` bzw. `…_gruppe_soll` | Soll der Gruppe, Zeitplan-Grund, nächster Wechsel |
| `binary_sensor.<gruppe>_ruckmeldung_storung` | irgendein Ausgang gestört (Attribut: welche) |
| `time.<gruppe>_zeit_…`, `time.<gruppe>_wochenende_zeit_…` | Schaltzeiten Werktag / Wochenende |
| `switch.<gruppe>_montag` … `_sonntag`, `_januar` … `_dezember` | Wochentage, Monate |
| `binary_sensor.<gruppe>_angehalten` | Ausführung nach Fehlern angehalten |

| Je Ausgang (eigenes Gerät) | Bedeutung |
|---|---|
| `select.<ausgang>_modus` | Wie Gruppe / Hand Ein / Automatik / Aus / Manuell |
| `binary_sensor.<ausgang>_soll` | Sollzustand; Attribute: Grund, wirksame Betriebsart, Rückmeldung, zuletzt gesendet |
| `binary_sensor.<ausgang>_storung` | Rückmeldung fehlt (nur mit Rückmeldung) |

### Dienste

| Dienst | Bedeutung |
|---|---|
| `hand_auto_aus.wiederholung_setzen` | `intervall` (Wochen), `startwoche`, `gueltig_ab`, `gueltig_bis` (leer = unbegrenzt) |
| `hand_auto_aus.tag_auslassen` | `datum`, `aktion`: `hinzufuegen`, `entfernen` oder `umschalten` |
| `hand_auto_aus.fortsetzen` | nach einem Fehlerstopp wieder schalten |

Alle Dienste brauchen `eintrag_id` (die Gruppe).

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

## Dashboard-Karte

Die Integration bringt eine eigene Karte mit – sie wird automatisch geladen, eine Ressource muss nicht eingetragen werden.

![Wochen-Zeitleiste](docs/karte.png)

```yaml
type: custom:hand-auto-aus-card
```

Ohne weitere Angaben zeigt die Karte oben ein **Dropdown mit allen Gruppen**. Die Auswahl merkt sich der Browser.

- **Gruppe wählen** im Dropdown, daneben *Neue Gruppe* (öffnet die Integrationsseite).
- **Kopf:** Betriebsart der Gruppe zum Antippen, Störungen, Zeitplan-Status, nächster Wechsel.
- **Wochen-Zeitleiste:** Mo–So (blau Werktag, grün Wochenende, roter Strich = jetzt, freie Tage blass).
- **Je Steckdose eine Zeile:** Modus zum Antippen und Status ein / aus / Störung mit Soll und Ist.
- **Reiter Kalender / Übersicht / Protokoll:**
  - *Kalender:* Monatsansicht der Gruppe mit Einschaltzeiten; einen Tag antippen = auslassen oder wieder freigeben.
  - *Übersicht:* alle Gruppen und Steckdosen mit Betriebsart, Status und nächstem Wechsel.
  - *Protokoll:* Einträge der Gruppe oder aller Gruppen, nach Art filterbar.
- Bei einem Fehlerstopp erscheint ein roter Hinweis mit *Fortsetzen*. Wer nicht ändern darf, sieht „Nur Ansicht“.
- **Einstellungen dieser Gruppe** (aufklappbar): Zeiten Werktag und Wochenende, Wochentage, Monate, Wiederholung und Gültigkeit –
  direkt änderbar. Eine Zeit wird übernommen, sobald du das Feld verlässt oder Enter drückst.
  Dazu Knöpfe *Steckdose hinzufügen* und *Kalender, Rückmeldung, stündliches Senden*.

Optionen:

| Option | Bedeutung |
|---|---|
| `entity` | feste Gruppe (Soll-Sensor der Gruppe), dann ohne Dropdown |
| `title` | eigener Titel |
| `einstellungen: true` | Einstellungen aufgeklappt starten |
| `ansicht` | Reiter beim Öffnen: `kalender` (Standard), `uebersicht`, `protokoll` oder `""` (keiner) |

Kalender, Übersicht und Protokoll gibt es auch als eigene Karten: `custom:hand-auto-aus-kalender-card`,
`custom:hand-auto-aus-uebersicht-card`, `custom:hand-auto-aus-protokoll-card`.

## Mehrere Gruppen

Jede Gruppe ist ein eigener Eintrag der Integration mit eigenem Zeitplan, eigener Betriebsart und eigenen Steckdosen:
*Einstellungen → Geräte & Dienste → Hand Automatik Aus → Eintrag hinzufügen*. In der Karte erscheint sie sofort im Dropdown.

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

- **1.6.0** – Wiederholung alle N Wochen, Gültigkeitszeitraum, ausgelassene Tage; Protokoll der letzten 1000 Einträge;
  Fehlerstopp nach Fehlern in Folge; Benutzerrechte je Gruppe; Karte mit Reitern Kalender, Übersicht und Protokoll.
  Beim Start wird erst nach der Startverzögerung geschaltet.
- **1.5.1** – Karte: Gruppenwechsel im Dropdown wird sofort angezeigt.
- **1.5.0** – Karte mit Gruppen-Dropdown und aufklappbaren Einstellungen (Zeiten, Wochentage, Monate).
- **1.4.1** – Fehlermeldung beim Neuladen der Gruppe behoben; veraltete Geräteverknüpfung entfernt.
- **1.4.0** – Eigene Dashboard-Karte `custom:hand-auto-aus-card` (Wochen-Zeitleiste mit allen Steckdosen).
- **1.3.0** – Gruppe mit mehreren Ausgängen („Ausgang hinzufügen“), je Ausgang eigenes Gerät mit Modus, Soll, Rückmeldung
  und Störung. Bestehende Einträge werden automatisch umgestellt: der bisherige Ausgang wird der erste Ausgang der Gruppe.
- **1.2.0** – Schaltzeiten getrennt für Werktag und Wochenende. Beim Update übernimmt das Wochenende die bisherigen Zeiten.
- **1.1.0** – Schaltzeiten, Wochentage und Monate als eigene Entitäten. Zeitplan-Helfer nur noch optional.
- **1.0.0** – Erste Version.
