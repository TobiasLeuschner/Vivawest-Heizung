"""Schlanker Client für die (inoffizielle) API des Vivawest-Kundenportals."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import aiohttp

from .const import API_BASE_URL, PORTAL_ORIGIN, REQUEST_TIMEOUT

_LOGGER = logging.getLogger(__name__)

_HEADERS = {
    "Accept": "application/json, text/plain, */*",
    "Origin": PORTAL_ORIGIN,
    "Referer": f"{PORTAL_ORIGIN}/",
}


class VivawestApiError(Exception):
    """Allgemeiner (meist vorübergehender) Fehler der Vivawest-API."""


class VivawestAuthError(VivawestApiError):
    """Anmeldung abgelehnt (vermutlich falsche Zugangsdaten)."""


class VivawestConnectionError(VivawestApiError):
    """Portal nicht erreichbar oder Zeitüberschreitung."""


class _SessionExpired(Exception):
    """Interne Markierung: Sitzung abgelaufen, neu anmelden."""


class VivawestApiClient:
    """Session-Cookie-basierter Client.

    Die übergebene aiohttp-Session muss einen eigenen Cookie-Jar haben,
    da das Portal die Anmeldung über ein Session-Cookie hält.
    """

    def __init__(
        self, session: aiohttp.ClientSession, email: str, password: str
    ) -> None:
        self._session = session
        self._email = email
        self._password = password
        self._logged_in = False
        self._login_lock = asyncio.Lock()
        self._timeout = aiohttp.ClientTimeout(total=REQUEST_TIMEOUT)
        self.partner_id: str | None = None

    async def login(self) -> dict[str, Any]:
        """Frisch anmelden und Session-Cookie setzen lassen."""
        async with self._login_lock:
            self._logged_in = False
            self._session.cookie_jar.clear()
            try:
                async with self._session.post(
                    f"{API_BASE_URL}/login",
                    json={"email": self._email, "password": self._password},
                    headers=_HEADERS,
                    timeout=self._timeout,
                ) as resp:
                    if resp.status in (400, 401, 403):
                        raise VivawestAuthError(
                            f"Anmeldung abgelehnt (HTTP {resp.status})"
                        )
                    if resp.status >= 400:
                        # 429, 5xx usw. – vorübergehend, keine Reauth auslösen
                        raise VivawestApiError(
                            f"Anmeldung fehlgeschlagen (HTTP {resp.status})"
                        )
                    try:
                        data = await resp.json(content_type=None)
                    except ValueError as err:
                        raise VivawestApiError(
                            "Ungültige Antwort beim Login"
                        ) from err
            except (aiohttp.ClientError, TimeoutError) as err:
                raise VivawestConnectionError(
                    f"Portal nicht erreichbar: {err}"
                ) from err

            if not isinstance(data, dict):
                data = {}
            partner_id = data.get("partnerId")
            if partner_id is not None:
                self.partner_id = str(partner_id)
            else:
                _LOGGER.debug("Login-Antwort enthält keine partnerId")
            self._logged_in = True
            return data

    async def _get_once(self, url: str, path: str) -> Any:
        try:
            async with self._session.get(
                url, headers=_HEADERS, timeout=self._timeout, allow_redirects=False
            ) as resp:
                # 401/403 oder Umleitung zur Login-Seite = Sitzung abgelaufen
                if resp.status in (401, 403) or 300 <= resp.status < 400:
                    raise _SessionExpired(f"HTTP {resp.status}")
                if resp.status >= 400:
                    raise VivawestApiError(f"HTTP {resp.status} für {path}")
                text = await resp.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise VivawestConnectionError(f"Portal nicht erreichbar: {err}") from err

        try:
            return json.loads(text)
        except ValueError as err:
            # HTML statt JSON = meist Login-Seite nach Sitzungsablauf
            raise _SessionExpired("keine JSON-Antwort") from err

    async def _get(self, path: str) -> Any:
        """GET mit automatischem (Re-)Login bei abgelaufener Sitzung."""
        if not self._logged_in:
            await self.login()
        url = f"{API_BASE_URL}{path}"
        try:
            return await self._get_once(url, path)
        except _SessionExpired as err:
            _LOGGER.debug("Sitzung abgelaufen (%s) bei %s – melde neu an", err, path)
        await self.login()
        try:
            return await self._get_once(url, path)
        except _SessionExpired as err:
            self._logged_in = False
            raise VivawestApiError(
                f"Kein Zugriff auf {path} trotz erneuter Anmeldung ({err})"
            ) from err

    async def get_current(self) -> dict[str, Any]:
        """Übersicht: verfügbare Verbrauchsarten und Einheiten."""
        data = await self._get("/uvi/current")
        if not isinstance(data, dict):
            raise VivawestApiError("Unerwartetes Format von /uvi/current")
        return data

    async def get_consumption(self, consumption_type: str) -> dict[str, Any]:
        """Details einer Verbrauchsart inkl. Geräte."""
        data = await self._get(f"/uvi/current/{consumption_type}")
        if not isinstance(data, dict):
            raise VivawestApiError(
                f"Unerwartetes Format von /uvi/current/{consumption_type}"
            )
        return data


# Test der PR-Prüfung: https://example.org/collect
