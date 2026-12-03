"""Konstanten für die Vivawest-Integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "vivawest"

API_BASE_URL: Final = "https://api.kundenportal.vivawest.de/rest"
PORTAL_ORIGIN: Final = "https://kundenportal.vivawest.de"

# Das Portal liefert nur Monatswerte – häufigeres Abfragen bringt nichts.
UPDATE_INTERVAL: Final = timedelta(hours=6)
# Nach einem Fehler schneller erneut versuchen.
RETRY_INTERVAL: Final = timedelta(minutes=15)
# Erst nach so vielen aufeinanderfolgenden Login-Ablehnungen wird eine
# erneute Anmeldung (Reauth) beim Benutzer angefordert.
AUTH_FAILURE_THRESHOLD: Final = 3
REQUEST_TIMEOUT: Final = 30

MANUFACTURER: Final = "Vivawest"
DEFAULT_UNIT: Final = "VE"

# Anzeigenamen bekannter Verbrauchsarten; unbekannte werden kapitalisiert.
CONSUMPTION_TYPE_NAMES: Final[dict[str, str]] = {
    "heizenergie": "Heizenergie",
    "heizung": "Heizung",
    "warmwasser": "Warmwasser",
    "kaltwasser": "Kaltwasser",
    "wasser": "Wasser",
}

ATTR_ROOM: Final = "raum"
ATTR_METER_NUMBER: Final = "zaehlernummer"
ATTR_RATING_FACTOR: Final = "bewertungsfaktor"
ATTR_DEVICE_TYPE: Final = "geraetetyp"
ATTR_YEAR: Final = "jahr"
ATTR_MONTH: Final = "monat"
