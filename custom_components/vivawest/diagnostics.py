"""Diagnosedaten (Einstellungen → Geräte & Dienste → Vivawest → ⋮ → Diagnose herunterladen)."""

from __future__ import annotations

from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .coordinator import VivawestConfigEntry

TO_REDACT = {
    CONF_EMAIL,
    CONF_PASSWORD,
    "partnerId",
    "email",
    "name",
    "vorname",
    "nachname",
    "strasse",
    "adresse",
    "unique_id",
    "title",
}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: VivawestConfigEntry
) -> dict[str, Any]:
    """Rohantworten des Portals (ohne Zugangsdaten) für die Fehlersuche."""
    coordinator = entry.runtime_data
    return {
        "entry": async_redact_data(entry.as_dict(), TO_REDACT),
        "last_update_success": coordinator.last_update_success,
        "last_exception": repr(coordinator.last_exception),
        "update_interval": str(coordinator.update_interval),
        "raw": async_redact_data(coordinator.raw, TO_REDACT),
    }
