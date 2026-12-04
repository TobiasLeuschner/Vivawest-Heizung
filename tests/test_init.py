"""Integrationstests gegen ein lokales Fake-Portal."""

from datetime import timedelta
from unittest.mock import patch

from aiohttp import web
from aiohttp.test_utils import TestServer
import pytest

from homeassistant import config_entries
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import device_registry as dr
from pytest_homeassistant_custom_component.common import MockConfigEntry

import custom_components.vivawest.api  # noqa: F401
from custom_components.vivawest.diagnostics import async_get_config_entry_diagnostics

pytestmark = pytest.mark.enable_socket

DOMAIN = "vivawest"


def _month(jahr, monat, **values):
    return {"jahr": jahr, "monat": monat, "ablesedatum": f"{jahr}-{monat:02d}-28", **values}


# Abbild des Portals: Nov 26 ohne Werte (ⓘ), Sep/Okt 26 = 0, davor Werte
DETAIL = {
    "messwerte": [
        _month(2026, 8, kwh=10.0, verbrauchswert=1, differenz_liegenschaft_qm_prozent=5),
        _month(2026, 9, kwh=0, verbrauchswert=0, differenz_liegenschaft_qm_prozent=-1.5),
        _month(2026, 10, kwh=0, verbrauchswert=0, differenz_liegenschaft_qm_prozent=2.25),
        _month(2026, 11, kwh=None, verbrauchswert=None, differenz_liegenschaft_qm_prozent=None),
    ],
    "geraete": [
        {
            "geraet": {"id": 1, "nr": "39231552", "typ": "ELT", "raum": "Schlafzimmer", "umrech_faktor": 0.85},
            "messwerte": [
                _month(2026, 8, ablesewert=120, verbrauchswert=3, verbrauchswert_kwh=30),
                _month(2026, 10, ablesewert=125, verbrauchswert=0, verbrauchswert_kwh=0),
                _month(2026, 11, ablesewert=None, verbrauchswert=None, verbrauchswert_kwh=None),
            ],
        },
        {
            "geraet": {"id": 2, "nr": "39231551", "typ": "ELT", "raum": "Wohnzimmer", "umrech_faktor": 1.1},
            "messwerte": [_month(2026, 11, ablesewert=7, verbrauchswert=1, verbrauchswert_kwh=10)],
        },
    ],
    "availableUnits": ["ve"],
}


class FakePortal:
    def __init__(self):
        self.password = "secret"
        self.sessions = set()
        self.logins = 0
        self.expire_mode = None  # None | "401" | "redirect" | "html"
        self.login_status = None
        app = web.Application()
        app.router.add_post("/rest/login", self.login)
        app.router.add_get("/rest/uvi/current", self.current)
        app.router.add_get("/rest/uvi/current/{typ}", self.detail)
        self.server = TestServer(app, host="127.0.0.1")

    async def login(self, request):
        assert request.headers["Origin"] == "https://kundenportal.vivawest.de"
        if self.login_status:
            return web.Response(status=self.login_status)
        body = await request.json()
        if body["password"] != self.password:
            return web.json_response({"error": "bad"}, status=401)
        self.logins += 1
        sid = f"s{self.logins}"
        self.sessions.add(sid)
        resp = web.json_response({"partnerId": 4711})
        resp.set_cookie("SESSION", sid)
        return resp

    def _deny(self, request):
        if self.expire_mode:
            mode, self.expire_mode = self.expire_mode, None
            self.sessions.clear()
            if mode == "redirect":
                return web.Response(status=302, headers={"Location": "/login"})
            if mode == "html":
                return web.Response(text="<html>Login</html>", content_type="text/html")
            return web.Response(status=401)
        if request.cookies.get("SESSION") not in self.sessions:
            return web.Response(status=401)
        return None

    async def current(self, request):
        if (denied := self._deny(request)) is not None:
            return denied
        return web.json_response({"types": ["heizenergie"], "heizenergieEinheit": "ve", "messwerte": {}})

    async def detail(self, request):
        if (denied := self._deny(request)) is not None:
            return denied
        return web.json_response(DETAIL)


@pytest.fixture
async def portal():
    p = FakePortal()
    await p.server.start_server()
    with patch(
        "custom_components.vivawest.api.API_BASE_URL",
        f"http://localhost:{p.server.port}/rest",
    ):
        yield p
    await p.server.close()


@pytest.fixture
async def entry(hass, portal):
    entry = MockConfigEntry(
        domain=DOMAIN, unique_id="4711", data={CONF_EMAIL: "a@b.de", CONF_PASSWORD: "secret"}
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _state(hass, entity_id):
    state = hass.states.get(entity_id)
    assert state is not None, entity_id
    return state


async def test_config_flow(hass, portal):
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_EMAIL: "a@b.de", CONF_PASSWORD: "wrong"}
    )
    assert result["errors"] == {"base": "invalid_auth"}
    with patch("custom_components.vivawest.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], {CONF_EMAIL: "a@b.de", CONF_PASSWORD: "secret"}
        )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["result"].unique_id == "4711"


async def test_cannot_connect(hass):
    with patch("custom_components.vivawest.api.API_BASE_URL", "http://localhost:1/rest"):
        result = await hass.config_entries.flow.async_init(
            DOMAIN,
            context={"source": config_entries.SOURCE_USER},
            data={CONF_EMAIL: "a@b.de", CONF_PASSWORD: "x"},
        )
    assert result["errors"] == {"base": "cannot_connect"}


async def test_values_skip_empty_month(hass, entry):
    kwh = _state(hass, "sensor.heizenergie_monthly_consumption_kwh")
    # Nov 26 hat keinen Wert -> Okt 26 (0 kWh) wird angezeigt
    assert kwh.state == "0.0"
    assert kwh.attributes["monat"] == 10
    assert kwh.attributes["device_class"] == "energy"
    assert kwh.attributes["state_class"] == "total"
    assert kwh.attributes["last_reset"].startswith("2026-10-01T00:00:00")

    assert _state(hass, "sensor.heizenergie_monthly_consumption").attributes["unit_of_measurement"] == "VE"
    assert _state(hass, "sensor.heizenergie_deviation_from_average").state == "2.25"
    # Ablesedatum gibt es auch für Nov 26
    assert _state(hass, "sensor.heizenergie_last_reading").state.startswith("2026-11-28")

    reading = _state(hass, "sensor.schlafzimmer_meter_reading")
    assert reading.state == "125.0"
    assert reading.attributes["raum"] == "Schlafzimmer"
    assert reading.attributes["zaehlernummer"] == "39231552"
    assert reading.attributes["bewertungsfaktor"] == 0.85
    assert _state(hass, "sensor.wohnzimmer_meter_reading").state == "7.0"

    devreg = dr.async_get(hass)

    def _device(identifier):
        if hasattr(devreg, "async_get_device_by_identifier"):  # ab HA 2026.10
            return devreg.async_get_device_by_identifier((DOMAIN, identifier), entry.entry_id)
        return devreg.async_get_device(identifiers={(DOMAIN, identifier)})

    child = _device("4711_heizenergie_1")
    parent = _device("4711_heizenergie")
    assert child.via_device_id == parent.id

    diag = await async_get_config_entry_diagnostics(hass, entry)
    assert diag["raw"]["details"]["heizenergie"]["geraete"][0]["geraet"]["nr"] == "39231552"
    assert "secret" not in str(diag) and "a@b.de" not in str(diag)


@pytest.mark.parametrize("mode", ["401", "redirect", "html"])
async def test_session_expiry_relogin(hass, entry, portal, mode):
    coordinator = entry.runtime_data
    portal.expire_mode = mode
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.update_interval == timedelta(hours=6)


async def test_portal_hiccup_does_not_lose_login(hass, entry, portal):
    coordinator = entry.runtime_data
    # Portal-Störung (5xx) -> schneller Retry, keine Reauth
    portal.login_status = 503
    await coordinator.async_refresh()
    assert not coordinator.last_update_success
    assert coordinator.update_interval == timedelta(minutes=15)

    # Zwei kurze Login-Ablehnungen -> noch keine Reauth
    portal.login_status = 401
    await coordinator.async_refresh()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert not hass.config_entries.flow.async_progress()

    # Portal wieder ok -> erholt sich selbst
    portal.login_status = None
    await coordinator.async_refresh()
    assert coordinator.last_update_success
    assert coordinator.update_interval == timedelta(hours=6)


async def test_reauth_after_repeated_rejections(hass, entry, portal):
    coordinator = entry.runtime_data
    portal.password = "new"
    for _ in range(3):
        await coordinator.async_refresh()
    await hass.async_block_till_done()
    flows = hass.config_entries.flow.async_progress()
    assert flows and flows[0]["context"]["source"] == "reauth"

    result = await hass.config_entries.flow.async_configure(
        flows[0]["flow_id"], {CONF_PASSWORD: "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data[CONF_PASSWORD] == "new"
    assert entry.state is ConfigEntryState.LOADED
