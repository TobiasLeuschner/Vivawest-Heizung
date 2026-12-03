# Vivawest Kundenportal für Home Assistant

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/TobiasLeuschner/Vivawest-Heizung/actions/workflows/validate.yml/badge.svg)](https://github.com/TobiasLeuschner/Vivawest-Heizung/actions/workflows/validate.yml)

Inoffizielle Integration, die die monatlichen Verbrauchswerte (Heizkostenverteiler,
unterjährige Verbrauchsinformation) aus dem
[Vivawest-Kundenportal](https://kundenportal.vivawest.de) in Home Assistant holt.

> Kein offizielles Produkt der Vivawest. Die Integration nutzt die interne API
> des Kundenportals und kann bei Änderungen am Portal ausfallen.

## Installation über HACS

1. HACS → ⋮ → **Benutzerdefinierte Repositories**
2. Repository `https://github.com/TobiasLeuschner/Vivawest-Heizung`, Typ **Integration**
3. „Vivawest Kundenportal“ herunterladen und Home Assistant neu starten
4. **Einstellungen → Geräte & Dienste → Integration hinzufügen → Vivawest**
5. E-Mail und Passwort des Kundenportals eingeben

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

```bash
python3.12 -m venv .venv && .venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```
