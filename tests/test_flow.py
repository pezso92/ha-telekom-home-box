"""Check the real Home Assistant config flow and entity setup."""

from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry, device_registry, entity_registry, issue_registry

from custom_components.telekom_home_box.const import DOMAIN
from custom_components.telekom_home_box.diagnostics import async_get_config_entry_diagnostics
from custom_components.telekom_home_box.metrics import GatewayData, build_readings


@pytest.fixture
async def hass(tmp_path):
    """Load the custom integration into an isolated Home Assistant instance."""
    component_dir = tmp_path / "custom_components"
    component_dir.mkdir()
    source = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN
    (component_dir / DOMAIN).symlink_to(source, target_is_directory=True)
    instance = HomeAssistant(str(tmp_path))
    loader.async_setup(instance)
    await area_registry.async_load(instance)
    await device_registry.async_load(instance)
    await entity_registry.async_load(instance)
    await issue_registry.async_load(instance)
    instance.config_entries = config_entries.ConfigEntries(instance, {})
    await instance.config_entries.async_initialize()
    yield instance
    await instance.async_stop(force=True)


async def test_user_flow_and_setup(hass):
    """Set up a gateway through the UI and create its entities."""
    identity = {"id": "021122334455", "model": "F@ST 5670"}
    readings = build_readings(
        500,
        None,
        [True],
        {
            "optical": [{"alias": "OPTICAL0", "status": "UP", "temperature": 33000}],
        },
    )
    data = GatewayData(readings, "F@ST 5670", "Sagemcom", "test")
    with (
        patch(
            "custom_components.telekom_home_box.config_flow.validate_gateway",
            new=AsyncMock(return_value=identity),
        ),
        patch(
            "custom_components.telekom_home_box.coordinator.fetch_readings",
            new=AsyncMock(return_value=data),
        ),
    ):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        assert flow["type"] == "form"
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {
                "host": "192.168.1.1",
                "username": "admin",
                "password": "test",
                "ssl": False,
            },
        )
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.unique_id == identity["id"]
        assert entry.state is config_entries.ConfigEntryState.LOADED
        assert hass.states.get("sensor.f_at_5670_connected_devices") or any(
            state.attributes.get("friendly_name", "").endswith("Connected devices")
            for state in hass.states.async_all("sensor")
        )
        diagnostics = await async_get_config_entry_diagnostics(hass, entry)
        assert "test" not in str(diagnostics["available_reading_types"])
        assert "password" not in str(diagnostics)
        options = await hass.config_entries.options.async_init(entry.entry_id)
        assert options["type"] == "form"
        result = await hass.config_entries.options.async_configure(
            options["flow_id"], {"scan_interval": 300}
        )
        assert result["type"] == "create_entry"
        await hass.async_block_till_done()
        assert entry.options["scan_interval"] == 300
        await hass.config_entries.async_unload(entry.entry_id)


async def test_invalid_host_does_not_log_in(hass):
    """Reject malformed addresses before attempting authentication."""
    with patch(
        "custom_components.telekom_home_box.config_flow.validate_gateway", new=AsyncMock()
    ) as validate:
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {
                "host": "http://router",
                "username": "admin",
                "password": "test",
                "ssl": False,
            },
        )
        assert result["errors"] == {"host": "invalid_host"}
        validate.assert_not_awaited()
