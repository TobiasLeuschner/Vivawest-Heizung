"""DataUpdateCoordinator und Datenaufbereitung für Vivawest."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import (
    VivawestApiClient,
    VivawestApiError,
    VivawestAuthError,
    VivawestConnectionError,
)
from .const import (
    AUTH_FAILURE_THRESHOLD,
    DEFAULT_UNIT,
    DOMAIN,
    RETRY_INTERVAL,
    UPDATE_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)

type VivawestConfigEntry = ConfigEntry[VivawestCoordinator]


# --------------------------------------------------------------------------- #
# Hilfsfunktionen
# --------------------------------------------------------------------------- #


def to_float(value: Any) -> float | None:
    """Zahl tolerant parsen (int/float/"1,5"/"1.5")."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().replace(" ", "")
        if not text:
            return None
        if "," in text:
            text = text.replace(".", "").replace(",", ".")
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _to_int(value: Any) -> int | None:
    number = to_float(value)
    return int(number) if number is not None else None


def parse_reading_date(value: Any) -> datetime | None:
    """Ablesedatum in ein zeitzonenbehaftetes datetime umwandeln."""
    if value is None or value == "":
        return None
    tz = dt_util.get_default_time_zone()

    if isinstance(value, (int, float)) and not isinstance(value, bool):
        seconds = value / 1000 if value > 1e11 else value
        return dt_util.utc_from_timestamp(seconds)

    if not isinstance(value, str):
        return None
    text = value.strip()

    parsed = dt_util.parse_datetime(text)
    if parsed is not None:
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=tz)

    parsed_date = dt_util.parse_date(text[:10])
    if parsed_date is None:
        try:
            parsed_date = datetime.strptime(text[:10], "%d.%m.%Y").date()
        except ValueError:
            return None
    return datetime(parsed_date.year, parsed_date.month, parsed_date.day, tzinfo=tz)


def period_key(record: dict[str, Any]) -> tuple[int, int]:
    """(jahr, monat) eines Messwerts; Fallback über das Ablesedatum."""
    year = _to_int(record.get("jahr"))
    month = _to_int(record.get("monat"))
    if year and month and 1 <= month <= 12:
        return (year, month)
    reading = parse_reading_date(record.get("ablesedatum"))
    if reading is not None:
        return (reading.year, reading.month)
    return (0, 0)


def latest_record(records: Any, key: str | None = None) -> dict[str, Any] | None:
    """Jüngsten Messwert über (jahr, monat) bestimmen.

    Mit ``key`` wird der jüngste Monat gewählt, in dem dieses Feld einen Wert
    hat. Das Portal führt den laufenden Monat oft schon ohne Wert (ⓘ-Symbol).
    """
    if not isinstance(records, list):
        return None
    candidates = [
        r
        for r in records
        if isinstance(r, dict)
        and period_key(r) != (0, 0)
        and (key is None or r.get(key) not in (None, ""))
    ]
    if not candidates:
        return None
    return max(candidates, key=period_key)


def month_start(record: dict[str, Any] | None) -> datetime | None:
    """Monatserster 00:00 (lokale Zeit) des Messwerts – für last_reset."""
    if not record:
        return None
    year, month = period_key(record)
    if not year:
        return None
    return datetime(year, month, 1, tzinfo=dt_util.get_default_time_zone())


def _record_list(records: Any) -> list[dict[str, Any]]:
    if not isinstance(records, list):
        return []
    return [r for r in records if isinstance(r, dict)]


def _has_value(records: Any, key: str) -> bool:
    return isinstance(records, list) and any(
        isinstance(r, dict) and to_float(r.get(key)) is not None for r in records
    )


# --------------------------------------------------------------------------- #
# Datenmodell
# --------------------------------------------------------------------------- #


@dataclass(slots=True)
class VivawestMeter:
    """Ein Messgerät (z. B. Heizkostenverteiler)."""

    meter_id: str
    number: str | None
    device_type: str | None
    room: str | None
    rating_factor: float | None
    records: list[dict[str, Any]]
    has_kwh: bool


@dataclass(slots=True)
class VivawestConsumption:
    """Eine Verbrauchsart (z. B. Heizenergie) mit Monatssumme und Geräten."""

    consumption_type: str
    unit: str
    records: list[dict[str, Any]]
    has_kwh: bool
    meters: dict[str, VivawestMeter] = field(default_factory=dict)


def _parse_meters(detail: dict[str, Any]) -> dict[str, VivawestMeter]:
    meters: dict[str, VivawestMeter] = {}
    for index, entry in enumerate(detail.get("geraete") or []):
        if not isinstance(entry, dict):
            continue
        geraet = entry.get("geraet") or {}
        if not isinstance(geraet, dict):
            geraet = {}
        raw_id = geraet.get("id")
        if raw_id in (None, ""):
            raw_id = geraet.get("nr")
        if raw_id in (None, ""):
            raw_id = f"idx{index}"
        meter_id = str(raw_id)
        records = entry.get("messwerte")
        number = geraet.get("nr")
        meters[meter_id] = VivawestMeter(
            meter_id=meter_id,
            number=str(number) if number not in (None, "") else None,
            device_type=geraet.get("typ") or None,
            room=(geraet.get("raum") or "").strip() or None,
            rating_factor=to_float(geraet.get("umrech_faktor")),
            records=_record_list(records),
            has_kwh=_has_value(records, "verbrauchswert_kwh"),
        )
    return meters


def parse_consumption(
    consumption_type: str, current: dict[str, Any], detail: dict[str, Any]
) -> VivawestConsumption:
    """Rohdaten einer Verbrauchsart in das Datenmodell überführen."""
    unit_raw = current.get(f"{consumption_type}Einheit")
    if not unit_raw:
        units = detail.get("availableUnits") or []
        unit_raw = units[0] if units else None
    unit = str(unit_raw).upper() if unit_raw else DEFAULT_UNIT

    records = detail.get("messwerte")
    return VivawestConsumption(
        consumption_type=consumption_type,
        unit=unit,
        records=_record_list(records),
        has_kwh=_has_value(records, "kwh"),
        meters=_parse_meters(detail),
    )


# --------------------------------------------------------------------------- #
# Coordinator
# --------------------------------------------------------------------------- #


class VivawestCoordinator(DataUpdateCoordinator[dict[str, VivawestConsumption]]):
    """Holt regelmäßig die Verbrauchsdaten aus dem Portal.

    - Jeder Abruf beginnt mit einer frischen Anmeldung, damit keine
      abgelaufene Sitzung hängen bleibt.
    - Nach Fehlern wird nach RETRY_INTERVAL erneut versucht statt erst
      nach 6 Stunden.
    - Eine Login-Ablehnung führt erst nach AUTH_FAILURE_THRESHOLD Versuchen
      in Folge zur Reauth – ein kurzer Portal-Schluckauf legt die
      Integration also nicht lahm.
    """

    config_entry: VivawestConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        entry: VivawestConfigEntry,
        client: VivawestApiClient,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self.raw: dict[str, Any] = {}

    @property
    def _auth_failures(self) -> int:
        # In hass.data, damit der Zähler Setup-Wiederholungen überlebt.
        return self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id, 0)

    @_auth_failures.setter
    def _auth_failures(self, value: int) -> None:
        self.hass.data.setdefault(DOMAIN, {})[self.config_entry.entry_id] = value

    async def _async_update_data(self) -> dict[str, VivawestConsumption]:
        try:
            result = await self._fetch()
        except VivawestAuthError as err:
            self._auth_failures += 1
            self.update_interval = RETRY_INTERVAL
            if self._auth_failures >= AUTH_FAILURE_THRESHOLD:
                self._auth_failures = 0
                raise ConfigEntryAuthFailed(str(err)) from err
            raise UpdateFailed(
                f"{err} (Versuch {self._auth_failures}/{AUTH_FAILURE_THRESHOLD},"
                f" neuer Versuch in {RETRY_INTERVAL})"
            ) from err
        except VivawestApiError as err:
            self.update_interval = RETRY_INTERVAL
            raise UpdateFailed(f"{err} – neuer Versuch in {RETRY_INTERVAL}") from err

        self._auth_failures = 0
        self.update_interval = UPDATE_INTERVAL
        return result

    async def _fetch(self) -> dict[str, VivawestConsumption]:
        await self.client.login()
        current = await self.client.get_current()
        types = current.get("types") or []
        raw: dict[str, Any] = {"current": current, "details": {}}
        result: dict[str, VivawestConsumption] = {}

        for consumption_type in types:
            if not isinstance(consumption_type, str) or not consumption_type:
                continue
            try:
                detail = await self.client.get_consumption(consumption_type)
            except (VivawestAuthError, VivawestConnectionError):
                raise
            except VivawestApiError as err:
                _LOGGER.warning(
                    "Verbrauchsart %s konnte nicht geladen werden: %s",
                    consumption_type,
                    err,
                )
                continue
            raw["details"][consumption_type] = detail
            result[consumption_type] = parse_consumption(
                consumption_type, current, detail
            )

        self.raw = raw
        if types and not result:
            raise VivawestApiError("Keine Verbrauchsdaten vom Portal erhalten")
        return result
