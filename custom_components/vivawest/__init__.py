"""Vivawest Kundenportal – Verbrauchsdaten (UVI) für Home Assistant."""

from __future__ import annotations

import aiohttp

from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .api import VivawestApiClient
from .const import DOMAIN
from .coordinator import VivawestConfigEntry, VivawestCoordinator

PLATFORMS: list[Platform] = [Platform.SENSOR]


def create_session(
    hass: HomeAssistant, auto_cleanup: bool = True
) -> aiohttp.ClientSession:
    """Eigene Session mit eigenem Cookie-Jar (Portal nutzt Session-Cookies).

    Mit auto_cleanup=True wird die Session beim Entladen des Eintrags bzw.
    beim Beenden von Home Assistant automatisch abgebaut. Ohne auto_cleanup
    muss der Aufrufer session.detach() aufrufen.
    """
    return async_create_clientsession(
        hass, auto_cleanup=auto_cleanup, cookie_jar=aiohttp.CookieJar()
    )


async def async_setup_entry(hass: HomeAssistant, entry: VivawestConfigEntry) -> bool:
    """Eintrag einrichten."""
    session = create_session(hass)
    client = VivawestApiClient(
        session, entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD]
    )
    coordinator = VivawestCoordinator(hass, entry, client)

    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: VivawestConfigEntry) -> bool:
    """Eintrag entladen."""
    if unloaded := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data.get(DOMAIN, {}).pop(entry.entry_id, None)
    return unloaded
