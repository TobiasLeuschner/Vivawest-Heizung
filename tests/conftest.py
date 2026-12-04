from unittest.mock import patch

from aiohttp.resolver import ThreadedResolver
import pytest
import pytest_socket

from homeassistant.helpers import aiohttp_client


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    yield


@pytest.fixture(autouse=True)
def allow_local_sockets():
    """Lokales Fake-Portal erlauben, alles andere bleibt gesperrt.

    Fixtures laufen nach allen pytest_runtest_setup-Hooks; die Reihenfolge
    von pytest-socket und der HA-Testumgebung ist dort plattformabhängig.
    """
    pytest_socket.enable_socket()
    pytest_socket.socket_allow_hosts(["127.0.0.1", "::1"], allow_unix_socket=True)
    yield


def _make_resolver(hass):
    resolver = ThreadedResolver()
    resolver.real_close = resolver.close
    return resolver


@pytest.fixture(autouse=True)
def threaded_resolver():
    """DNS-Resolver erst in der Event-Loop des Tests anlegen.

    Das Test-Plugin erzeugt seinen Resolver einmal pro Sitzung in einer
    eigenen Loop; Anfragen aus der Loop des Tests scheitern daran.
    Ältere HA-Versionen haben den Hook noch nicht.
    """
    if not hasattr(aiohttp_client, "_async_make_resolver"):
        yield
        return
    with patch(
        "homeassistant.helpers.aiohttp_client._async_make_resolver",
        side_effect=_make_resolver,
    ):
        yield
