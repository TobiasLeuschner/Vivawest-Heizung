# Vivawest Kundenportal für Home Assistant

[![Home Assistant Marketplace](https://img.shields.io/badge/Home_Assistant-Marketplace-41BDF5.svg?logo=homeassistant&logoColor=white)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=TobiasLeuschner&repository=Vivawest-Heizung&category=integration)
[![Validate](https://github.com/TobiasLeuschner/Vivawest-Heizung/actions/workflows/validate.yml/badge.svg)](https://github.com/TobiasLeuschner/Vivawest-Heizung/actions/workflows/validate.yml)

Inoffizielle Integration, die die monatlichen Verbrauchswerte (Heizkostenverteiler,
unterjährige Verbrauchsinformation) aus dem
[Vivawest-Kundenportal](https://kundenportal.vivawest.de) in Home Assistant holt.

> Kein offizielles Produkt der Vivawest. Die Integration nutzt die interne API
> des Kundenportals und kann bei Änderungen am Portal ausfallen.

## Installation über den Marketplace

[![Im Home Assistant Marketplace öffnen](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=TobiasLeuschner&repository=Vivawest-Heizung&category=integration)

1. Auf den Button klicken. Er öffnet das Repository direkt im Marketplace deiner
   Home-Assistant-Instanz. Ohne Button: Marketplace → **Benutzerdefinierte Repositories**,
   `https://github.com/TobiasLeuschner/Vivawest-Heizung` mit Typ **Integration** eintragen.
2. „Vivawest Kundenportal“ herunterladen und Home Assistant neu starten.
3. Integration einrichten:

   [![Integration hinzufügen](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=vivawest)

   oder **Einstellungen → Geräte & Dienste → Integration hinzufügen → Vivawest**.
4. E-Mail und Passwort des Kundenportals eingeben.

> **Ältere Home-Assistant-Version mit HACS?** Landest du mit dem Button oben nicht
> in HACS, nimm diesen:
>
> [![In HACS öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=TobiasLeuschner&repository=Vivawest-Heizung&category=integration)
>
> Oder von Hand: HACS → ⋮ → **Benutzerdefinierte Repositories**,
> `https://github.com/TobiasLeuschner/Vivawest-Heizung` mit Typ **Integration**
> eintragen. Danach geht es mit Schritt 2 weiter.

Voraussetzung: Home Assistant 2024.11 oder neuer.

### Manuell

Den Ordner `custom_components/vivawest` nach `/config/custom_components/vivawest`
kopieren und Home Assistant neu starten.

## Geräte und Sensoren

**Pro Verbrauchsart** (z. B. Heizenergie) ein Gerät mit:

| Sensor | Einheit | Hinweis |
|---|---|---|
| Monatsverbrauch | VE | `state_class: total`, `last_reset` = Monatserster |
| Monatsverbrauch kWh | kWh | Energie-Sensor, nutzbar im Energie-Dashboard |
| Abweichung zum Durchschnitt | % | Vergleich zur Liegenschaft je m² |
| Letzte Ablesung | Zeitstempel | |

**Pro Messgerät** (Heizkostenverteiler) ein Untergerät mit Ablesewert,
Monatsverbrauch und Monatsverbrauch kWh. Raum, Zählernummer und
Bewertungsfaktor stehen als Attribute zur Verfügung.

Das Portal führt den laufenden Monat oft schon ohne Wert (ⓘ-Symbol). Jeder
Sensor zeigt deshalb den **jüngsten Monat, für den ein Wert vorliegt**. Welcher
Monat das ist, steht in den Attributen `jahr` und `monat`.

## Abruf und Anmeldung

- Abruf alle 6 Stunden (das Portal liefert nur Monatswerte).
- Jeder Abruf meldet sich frisch an; läuft die Sitzung zwischendurch ab
  (401/403, Weiterleitung oder HTML statt JSON), wird automatisch neu angemeldet.
- Bei Störungen wird nach 15 Minuten erneut versucht.
- Erst wenn das Portal den Login dreimal hintereinander ablehnt, fragt Home
  Assistant nach einem neuen Passwort.

## Fehlersuche

- **Diagnose:** Einstellungen → Geräte & Dienste → Vivawest → ⋮ →
  *Diagnose herunterladen*. Enthält die Rohantworten des Portals ohne Zugangsdaten.
- **Debug-Log:**

  ```yaml
  logger:
    logs:
      custom_components.vivawest: debug
  ```

## Entwicklung

Die Tests brauchen Python 3.14, wie Home Assistant selbst. Python 3.15 wird
noch nicht unterstützt.

```bash
python3.14 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

Ohne lokales Python 3.14 geht es auch mit Docker:

```bash
docker run --rm -v "$PWD":/src:ro python:3.14 bash -c \
  "cp -r /src /w && cd /w && pip install -q -r requirements_test.txt && pytest -q"
```
