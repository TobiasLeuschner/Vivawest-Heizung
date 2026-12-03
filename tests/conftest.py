import pytest
import pytest_socket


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
