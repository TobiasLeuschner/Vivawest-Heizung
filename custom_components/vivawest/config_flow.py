"""Config-Flow (inkl. Reauth) für Vivawest."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from . import create_session
from .api import VivawestApiClient, VivawestAuthError, VivawestConnectionError
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

_EMAIL_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username")
)
_PASSWORD_SELECTOR = TextSelector(
    TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password")
)


class VivawestConfigFlow(ConfigFlow, domain=DOMAIN):
    """Einrichtung über E-Mail und Passwort."""

    VERSION = 1

    async def _async_validate(
        self, email: str, password: str, errors: dict[str, str]
    ) -> str | None:
        """Login testen; liefert die Unique-ID (partnerId bzw. E-Mail)."""
        session = create_session(self.hass, auto_cleanup=False)
        try:
            client = VivawestApiClient(session, email, password)
            await client.login()
            await client.get_current()
        except VivawestAuthError:
            errors["base"] = "invalid_auth"
        except VivawestConnectionError:
            errors["base"] = "cannot_connect"
        except Exception:
            _LOGGER.exception("Unerwarteter Fehler beim Vivawest-Login")
            errors["base"] = "unknown"
        else:
            return client.partner_id or email.strip().lower()
        finally:
            session.detach()
        return None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Erster Schritt: Zugangsdaten abfragen."""
        errors: dict[str, str] = {}
        if user_input is not None:
            email = user_input[CONF_EMAIL].strip()
            password = user_input[CONF_PASSWORD]
            unique_id = await self._async_validate(email, password, errors)
            if unique_id is not None:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=email,
                    data={CONF_EMAIL: email, CONF_PASSWORD: password},
                )

        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(
                vol.Schema(
                    {
                        vol.Required(CONF_EMAIL): _EMAIL_SELECTOR,
                        vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR,
                    }
                ),
                {CONF_EMAIL: (user_input or {}).get(CONF_EMAIL)},
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Reauth wird ausgelöst, wenn die Anmeldung fehlschlägt."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Neues Passwort abfragen."""
        reauth_entry = self._get_reauth_entry()
        email = reauth_entry.data[CONF_EMAIL]
        errors: dict[str, str] = {}

        if user_input is not None:
            password = user_input[CONF_PASSWORD]
            unique_id = await self._async_validate(email, password, errors)
            if unique_id is not None:
                await self.async_set_unique_id(unique_id)
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    reauth_entry, data_updates={CONF_PASSWORD: password}
                )

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_PASSWORD): _PASSWORD_SELECTOR}),
            description_placeholders={"email": email},
            errors=errors,
        )
