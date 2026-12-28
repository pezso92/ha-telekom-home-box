"""Exercise the actual Sagemcom client against a local simulated XMO gateway."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from sagemcom_api.exceptions import UnknownException, UnknownPathException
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
    [([{"PhysAddress": "02:11:22:33:44:66", "Active": True}], 1), (None, None)],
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
    assert data.readings["optical_optical0_signal"].value == -21
    assert data.readings["radios_radio2g4_channel"].value == 6
    assert methods[0] == "logIn"
    assert methods[-1] == "logOut"
    assert methods.count("logIn") == 1
    assert set(methods) == {"logIn", "getValue", "logOut"}


async def test_logout_on_read_failure():
    """Release the session even when reading fails."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.side_effect = ValueError("private response")
    with patch.object(api, "SagemcomClient", return_value=client):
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
    with patch.object(api, "SagemcomClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert data.readings["optical_optical0_link"].value is True
    assert data.readings["connected_devices"].value == 0
    client.logout.assert_awaited_once()


async def test_host_list_error_keeps_other_readings():
    """Keep the other readings when the host list fails with an unlisted error."""
    client = AsyncMock()
    client.__aenter__.return_value = client
    client.get_device_info.return_value = DeviceInfo(up_time=10)
    client.get_hosts.side_effect = UnknownException()
    client.get_values_by_xpaths.return_value = {}
    with patch.object(api, "SagemcomClient", return_value=client):
        data = await api.fetch_readings("router", "admin", "password", False)
    assert set(data.readings) == {"uptime"}
