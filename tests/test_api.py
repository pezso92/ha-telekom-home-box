"""Exercise the actual Sagemcom client against a local simulated XMO gateway."""

import asyncio
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from sagemcom_api.exceptions import (
    AccessRestrictionException,
    AuthenticationException,
    UnknownException,
    UnknownPathException,
)
from sagemcom_api.models import DeviceInfo

from custom_components.telekom_home_box import api


@pytest.mark.parametrize("host", ["192.168.1.1", "router.local:8080", "[::1]:8080"])
def test_host_valid(host):
    assert api.normalize_host(host) == host


@pytest.mark.parametrize(
    "host", ["", "http://router", "a@b", "router/path", "a:99999", "a?password", "a b", "a:0"]
)
def test_host_invalid(host):
    with pytest.raises(ValueError):
        api.normalize_host(host)


def test_mac():
    assert api.normalize_mac("02:11:22:33:44:55") == "021122334455"
    with pytest.raises(ValueError):
        api.normalize_mac(None)


@pytest.mark.parametrize(
    ("hosts", "connected"),
    [([{"PhysAddress": "02:11:22:33:44:66", "Active": True,
        "UserFriendlyName": "Laptop", "InterfaceType": "Ethernet"}], 1), (None, None)],
)
async def test_real_client_read_only_session(hosts, connected):
    """Use real serialization, authentication selection and response decoding."""
    methods = []
    values = {
        "Device/DeviceInfo": {
            "DeviceInfo": {
                "MACAddress": "02:11:22:33:44:55",
                "ModelName": "F@ST 5670",
                "SoftwareVersion": "test",
                "UpTime": 500,
            }
        },
        "Device/Hosts/Hosts": hosts,
        "Device/IP/Interfaces": [
            {
                "Alias": "IP_DATA",
                "Status": "UP",
                "IPv4Addresses": [{"IPAddress": "192.0.2.10"}],
                "Stats": {"BytesReceived": "9000", "CurrentDay": {"BytesReceived": "50"}},
            },
            {"Alias": "IP_BACKUP", "Status": "LOWERLAYERDOWN"},
        ],
        "Device/Optical/Interfaces": [
            {
                "Alias": "OPTICAL0",
                "Status": "UP",
                "Temperature": 33000,
                "OpticalSignalLevel": -21000,
                "LowerOpticalThreshold": -28000,
                "UpperOpticalThreshold": -8000,
                "Stats": {"BytesReceived": "12345"},
            }
        ],
        "Device/Ethernet/Interfaces": [{"Alias": "PHY1", "Status": "UP"}],
        "Device/WiFi/Radios": [{"Alias": "RADIO2G4", "Status": "UP", "Channel": 6}],
        "Device/DeviceInfo/MemoryStatus/Total": "262144",
        "Device/DeviceInfo/MemoryStatus/Free": "65536",
        "Device/DeviceInfo/ProcessStatus/LoadAverage/Load1": "0.42",
        "Device/DeviceInfo/ProcessStatus/LoadAverage/Load5": "0.31",
        "Device/DeviceInfo/ProcessStatus/LoadAverage/Load15": "0.25",
        "Device/DeviceInfo/ProcessStatus/CPUUsage": 37,
        "Device/DeviceInfo/TemperatureStatus/TemperatureSensors": [
            {"Alias": "CPU", "Enable": True, "Status": "Enabled", "Value": 55,
             "LastUpdate": "2026-12-29T10:00:00Z", "SerialNumber": "private"}
        ],
        "Device/DeviceInfo/TemperatureStatus/TemperatureSensor": None,
    }

    async def handle(request):
        import json
        import urllib.parse

        payload = json.loads((await request.post())["req"])["request"]
        actions = []
        for action in payload["actions"]:
            method = action["method"]
            methods.append(method)
            if method == "logIn":
                parameters = {"id": 1, "nonce": "test-nonce"}
            elif method == "logOut":
                parameters = {}
            else:
                path = urllib.parse.unquote(action["xpath"])
                parameters = {"value": values[path]}
            actions.append(
                {
                    "id": action["id"],
                    "error": {"description": "XMO_NO_ERR"},
                    "callbacks": [{"parameters": parameters}],
                }
            )
        return web.json_response(
            {
                "reply": {
                    "error": {"description": "XMO_REQUEST_NO_ERR"},
                    "actions": actions,
                }
            }
        )

    app = web.Application()
    app.router.add_post("/cgi/json-req", handle)
    async with TestServer(app) as server:
        host = f"{server.host}:{server.port}"
        data = await api.fetch_readings(host, "admin", "test-password", False)
    assert data.model == "F@ST 5670"
    if connected is None:
        assert "connected_devices" not in data.readings
    else:
        assert data.readings["connected_devices"].value == connected
        assert data.hosts[0].name == "Laptop"
        assert data.hosts[0].connection == "Ethernet"
        assert not data.readings["connected_devices_details"].enabled
        assert "02:11:22:33:44:66" not in repr(data.hosts)
    assert data.readings["optical_optical0_signal"].value == -21
    assert data.readings["internet_connection"].value == "primary"
    assert data.readings["internet_received"].value == 9000
    assert data.readings["internet_received_today"].value == 50
    assert "192.0.2.10" not in repr(data)
    assert data.readings["radios_radio2g4_channel"].value == 6
    assert data.readings["memory_used"].value == 196608
    assert data.readings["load_1"].value == 0.42
    assert not data.readings["cpu_usage"].enabled
    assert data.system_probe["temperature_sensors"]["sensors"][0]["value"]["number"] == 55
    assert data.system_probe["temperature_sensors"]["sensors"][0]["name"] == "cpu"
    assert "private" not in repr(data.system_probe)
    assert methods[0] == "logIn"
    assert methods[-1] == "logOut"
    assert methods.count("logIn") == 1
    assert set(methods) == {"logIn", "getValue", "logOut"}


async def test_logout_on_read_failure():
    """Release the session even when reading fails."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.side_effect = ValueError("private response")
    with patch.object(api, "GatewayClient", return_value=client):
        with pytest.raises(ValueError):
            await api.fetch_readings("router", "admin", "password", False)
    client.logout.assert_awaited_once()
    client.__aexit__.assert_awaited_once()


@pytest.mark.parametrize("error", [UnknownPathException, UnknownException, TypeError])
async def test_optional_path_fallback(error):
    """Keep available metrics when one optional path fails."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = SimpleNamespace(
        up_time=10,
        reboot_count=None,
        model_name="5670",
        model_number=None,
        manufacturer="Sagemcom",
        software_version=None,
    )
    client.get_hosts.return_value = []
    client.get_values_by_xpaths.side_effect = error()

    async def get_path(path):
        if "Optical" in path:
            return [{"alias": "OPTICAL0", "status": "UP"}]
        raise error()

    client.get_value_by_xpath.side_effect = get_path
    with patch.object(api, "GatewayClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert data.readings["optical_optical0_link"].value is True
    assert data.readings["connected_devices"].value == 0
    client.logout.assert_awaited_once()


async def test_system_timeout_keeps_core_readings(monkeypatch):
    """A slow experimental path must not discard the core poll or its logout."""
    monkeypatch.setattr(api, "SYSTEM_TIMEOUT", 0.02)
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=10)
    client.get_hosts.return_value = []

    async def read_paths(paths, **kwargs):
        if paths is api.SYSTEM_PATHS:
            await asyncio.sleep(10)
        return {"radios": [{"alias": "RADIO2G4", "status": "UP"}]}

    client.get_values_by_xpaths.side_effect = read_paths
    with patch.object(api, "GatewayClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert data.readings["uptime"].value == 10
    assert data.readings["radios_radio2g4_link"].value is True
    assert data.system_probe["read_status"] == "unavailable"
    client.logout.assert_awaited_once()


async def test_restricted_system_path_keeps_core_and_other_resources():
    """A restricted system path must not affect the core batch."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=10)
    client.get_hosts.return_value = []

    async def read_paths(paths, **kwargs):
        if paths is api.SYSTEM_PATHS:
            raise AccessRestrictionException()
        return {"radios": [{"alias": "RADIO2G4", "status": "UP"}]}

    async def read_path(path):
        if path.endswith("CPUUsage"):
            raise AccessRestrictionException()
        if path.endswith("MemoryStatus/Total"):
            return 1024
        if path.endswith("MemoryStatus/Free"):
            return 256
        return None

    client.get_values_by_xpaths.side_effect = read_paths
    client.get_value_by_xpath.side_effect = read_path
    with patch.object(api, "GatewayClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert data.readings["radios_radio2g4_link"].value is True
    assert data.readings["memory_used"].value == 768
    assert "cpu_usage" not in data.readings
    assert client.get_value_by_xpath.await_count == len(api.SYSTEM_PATHS)
    client.logout.assert_awaited_once()


@pytest.mark.parametrize("failure", ["timeout", "connection"])
async def test_partial_system_reads_survive_failure(monkeypatch, failure):
    """Keep earlier values if an individual fallback read fails."""
    monkeypatch.setattr(api, "SYSTEM_TIMEOUT", 0.02)
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=10)
    client.get_hosts.return_value = []

    async def read_paths(paths, **kwargs):
        if paths is api.SYSTEM_PATHS:
            raise AccessRestrictionException()
        return {"radios": [{"alias": "RADIO2G4", "status": "UP"}]}

    async def read_path(path):
        if path.endswith("MemoryStatus/Total"):
            return 1024
        if path.endswith("MemoryStatus/Free"):
            return 256
        if path.endswith("CPUUsage"):
            if failure == "connection":
                raise ConnectionError()
            await asyncio.sleep(10)
        return None

    client.get_values_by_xpaths.side_effect = read_paths
    client.get_value_by_xpath.side_effect = read_path
    with patch.object(api, "GatewayClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert data.readings["memory_used"].value == 768
    assert data.readings["radios_radio2g4_link"].value is True
    assert data.system_probe["read_status"] == "partial"
    client.logout.assert_awaited_once()


async def test_system_read_respects_session_deadline(monkeypatch):
    """Reserve time to finish the session even when core reads are slow."""
    monkeypatch.setattr(api, "TIMEOUT", 0.6)
    monkeypatch.setattr(api, "SYSTEM_TIMEOUT", 10)
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=10)
    client.get_hosts.return_value = []

    async def read_paths(paths, **kwargs):
        if paths is api.SYSTEM_PATHS:
            await asyncio.sleep(10)
        await asyncio.sleep(0.2)
        return {}

    client.get_values_by_xpaths.side_effect = read_paths
    with patch.object(api, "GatewayClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert data.readings["uptime"].value == 10
    assert data.system_probe["read_status"] == "unavailable"
    client.logout.assert_awaited_once()


async def test_host_list_error_keeps_other_readings():
    """Keep the other readings when the host list fails with an unlisted error."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=10)
    client.get_hosts.side_effect = UnknownException()
    client.get_values_by_xpaths.return_value = {}
    with patch.object(api, "GatewayClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert set(data.readings) == {"uptime"}


async def test_backoff_logs_are_private_to_gateway(caplog):
    """Suppress upstream messages in this task without hiding other tasks' logs."""
    logger = logging.getLogger("backoff")
    started = asyncio.Event()
    finished = asyncio.Event()

    async def other_integration():
        await started.wait()
        logger.error("Other integration failure")
        finished.set()

    async def login():
        logger.error("Gateway failed at 192.0.2.1")
        started.set()
        await finished.wait()

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.login.side_effect = login
    other = asyncio.create_task(other_integration())
    with patch.object(api, "GatewayClient", return_value=client):
        async with api.gateway_session("router", "admin", "password", False):
            pass
    await other
    logger.error("Logging restored")
    assert "192.0.2.1" not in caplog.text
    assert "Other integration failure" in caplog.text
    assert "Logging restored" in caplog.text


@pytest.mark.parametrize("logout_stalls", [False, True])
@pytest.mark.parametrize("cancelled", [False, True])
async def test_interrupted_read_releases_session(monkeypatch, cancelled, logout_stalls):
    """Log out within a deadline when a read times out or is cancelled."""
    monkeypatch.setattr(api, "TIMEOUT", 60 if cancelled else 0.05)
    monkeypatch.setattr(api, "LOGOUT_TIMEOUT", 0.05)
    client = AsyncMock()
    client.__aenter__.return_value = client
    reading = asyncio.Event()
    logged_out = False

    async def slow_read():
        reading.set()
        await asyncio.sleep(10)

    async def logout():
        nonlocal logged_out
        await asyncio.sleep(10 if logout_stalls else 0)
        logged_out = True

    client.get_device_info.side_effect = slow_read
    client.logout.side_effect = logout
    with patch.object(api, "GatewayClient", return_value=client):
        task = asyncio.create_task(api.fetch_readings("router", "admin", "password", False))
        await reading.wait()
        if cancelled:
            task.cancel()
        done, _ = await asyncio.wait({task}, timeout=1)
    assert done
    if cancelled:
        assert task.cancelled()
    else:
        assert isinstance(task.exception(), TimeoutError)
    client.logout.assert_awaited_once()
    assert logged_out is not logout_stalls
    client.__aexit__.assert_awaited_once()


async def test_late_read_leaves_time_for_logout(monkeypatch):
    """Finish logout even when the read ends just before the poll deadline."""
    monkeypatch.setattr(api, "TIMEOUT", 0.2)
    client = AsyncMock()
    client.__aenter__.return_value = client
    logged_out = False

    async def logout():
        nonlocal logged_out
        await asyncio.sleep(0.2)
        logged_out = True

    client.logout.side_effect = logout
    with patch.object(api, "GatewayClient", return_value=client):
        async with api.gateway_session("router", "admin", "password", False):
            await asyncio.sleep(0.1)
    assert logged_out


async def test_failed_login_does_not_log_out():
    """There is no session to release when login fails."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.login.side_effect = AuthenticationException()
    with patch.object(api, "GatewayClient", return_value=client):
        with pytest.raises(AuthenticationException):
            await api.fetch_readings("router", "admin", "password", False)
    client.logout.assert_not_awaited()
    client.__aexit__.assert_awaited_once()


async def test_logout_has_its_own_deadline(monkeypatch):
    """A stalled logout is reported without waiting indefinitely."""
    monkeypatch.setattr(api, "LOGOUT_TIMEOUT", 0.02)
    client = AsyncMock()
    client.__aenter__.return_value = client

    async def slow_logout():
        await asyncio.sleep(10)

    client.logout.side_effect = slow_logout
    with patch.object(api, "GatewayClient", return_value=client):
        with pytest.raises(api.GatewayLogoutUnconfirmed):
            async with (
                asyncio.timeout(1),
                api.gateway_session("router", "admin", "password", False),
            ):
                pass
    client.logout.assert_awaited_once()
    client.__aexit__.assert_awaited_once()


async def test_unauthorized_after_login_does_not_log_out():
    """A rejected existing session must not be used for logout."""
    from sagemcom_api.exceptions import UnauthorizedException

    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.side_effect = UnauthorizedException()
    with patch.object(api, "GatewayClient", return_value=client):
        with pytest.raises(api.GatewaySessionInterrupted):
            await api.fetch_readings("router", "admin", "password", False)
    client.logout.assert_not_awaited()


async def test_invalid_session_never_relogs_or_logs_out():
    """A displaced session must not steal or terminate the web login."""
    methods = []

    async def handle(request):
        import json

        payload = json.loads((await request.post())["req"])["request"]
        method = payload["actions"][0]["method"]
        methods.append(method)
        if method == "logIn":
            return web.json_response(
                {
                    "reply": {
                        "error": {"description": "XMO_REQUEST_NO_ERR"},
                        "actions": [
                            {
                                "id": 0,
                                "error": {"description": "XMO_NO_ERR"},
                                "callbacks": [{"parameters": {"id": 1, "nonce": "test"}}],
                            }
                        ],
                    }
                }
            )
        return web.json_response({"reply": {"error": {"description": "XMO_INVALID_SESSION_ERR"}}})

    app = web.Application()
    app.router.add_post("/cgi/json-req", handle)
    async with TestServer(app) as server:
        with pytest.raises(api.GatewaySessionInterrupted):
            await api.fetch_readings(f"{server.host}:{server.port}", "admin", "test", False)
    assert methods == ["logIn", "getValue"]


async def test_lost_login_reply_is_not_resent():
    """A login processed before a dropped reply must not be repeated."""
    import json

    methods = []

    async def handle(request):
        payload = json.loads((await request.post())["req"])["request"]
        methods.append(payload["actions"][0]["method"])
        request.transport.close()
        return web.Response()

    app = web.Application()
    app.router.add_post("/cgi/json-req", handle)
    async with TestServer(app) as server:
        with pytest.raises(api.GatewayLoginUnconfirmed):
            await api.fetch_readings(f"{server.host}:{server.port}", "admin", "test", False)
    assert methods == ["logIn"]


async def test_refused_connection_is_not_an_unconfirmed_login():
    """A refused TCP connection cannot have created a router session."""
    import socket

    from sagemcom_api.client import SagemcomClient

    from custom_components.telekom_home_box.config_flow import _validate

    # Skip upstream connection retries while exercising its exception wrapping.
    post_once = SagemcomClient._SagemcomClient__post_once.__wrapped__
    with (
        socket.socket() as sock,
        patch.object(SagemcomClient, "_SagemcomClient__post_once", post_once),
    ):
        sock.bind(("127.0.0.1", 0))
        host = f"127.0.0.1:{sock.getsockname()[1]}"
        with pytest.raises(ConnectionError):
            await api.fetch_readings(host, "admin", "test", False)
        identity, error = await _validate(
            {"host": host, "username": "admin", "password": "test", "ssl": False}
        )
    assert identity is None
    assert error == "cannot_connect"


async def test_unconfirmed_logout_keeps_readings():
    """A failed logout must not discard the data already read."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=123)
    client.get_hosts.return_value = []
    client.get_values_by_xpaths.return_value = {}
    client.logout.side_effect = TimeoutError()
    with patch.object(api, "GatewayClient", return_value=client):
        result = await api.fetch_readings("router", "admin", "password", False)
    assert result.readings["uptime"].value == 123
    assert not result.logout_confirmed


async def test_validation_and_poll_share_session_lock():
    """A config-flow login waits until a poll has logged out."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    started = asyncio.Event()
    finish = asyncio.Event()

    async def hold_session():
        async with api.gateway_session("router", "admin", "password", False):
            started.set()
            await finish.wait()

    with patch.object(api, "GatewayClient", return_value=client):
        first = asyncio.create_task(hold_session())
        await started.wait()
        second = asyncio.create_task(hold_session())
        await asyncio.sleep(0)
        assert client.login.await_count == 1
        finish.set()
        await asyncio.gather(first, second)
    assert client.login.await_count == 2
    assert client.logout.await_count == 2
