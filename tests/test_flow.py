"""Check the real Home Assistant config flow and entity setup."""

from dataclasses import replace
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from homeassistant import config_entries, loader
from homeassistant.core import HomeAssistant
from homeassistant.helpers import (
    area_registry,
    device_registry,
    entity_registry,
    frame,
    issue_registry,
)
from sagemcom_api.exceptions import (
    AuthenticationException,
    LoginRetryErrorException,
    MaximumSessionCountException,
)

from custom_components.telekom_home_box.const import DOMAIN
from custom_components.telekom_home_box.diagnostics import async_get_config_entry_diagnostics
from custom_components.telekom_home_box.metrics import GatewayData, build_readings


@pytest.fixture
async def hass(tmp_path, caplog):
    """Load the custom integration into an isolated Home Assistant instance."""
    component_dir = tmp_path / "custom_components"
    component_dir.mkdir()
    source = Path(__file__).resolve().parents[1] / "custom_components" / DOMAIN
    (component_dir / DOMAIN).symlink_to(source, target_is_directory=True)
    instance = HomeAssistant(str(tmp_path))
    frame.async_setup(instance)
    loader.async_setup(instance)
    instance.config_entries = config_entries.ConfigEntries(instance, {})
    # Newer Home Assistant versions create the device registry in a separate step.
    if setup_device_registry := getattr(device_registry, "async_setup", None):
        setup_device_registry(instance)
    # The registries read the config entries while loading.
    await instance.config_entries.async_initialize()
    await area_registry.async_load(instance)
    await device_registry.async_load(instance)
    await entity_registry.async_load(instance)
    await issue_registry.async_load(instance)
    yield instance
    await instance.async_stop(force=True)
    # Home Assistant logs each deprecated call once, in whichever test makes it first.
    reports = [record.getMessage() for record in caplog.get_records("call")]
    assert not [report for report in reports if "Detected that custom integration" in report]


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
        assert entry.runtime_data.update_interval.total_seconds() == 300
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


@pytest.fixture
async def gateway(hass):
    """Set up an entry and expose the mocked poll."""
    identity = {"id": "021122334455", "model": "F@ST 5670"}
    data = GatewayData(build_readings(500, None, [True], {}), "F@ST 5670", "Sagemcom", "test")
    with (
        patch(
            "custom_components.telekom_home_box.config_flow.validate_gateway",
            new=AsyncMock(return_value=identity),
        ),
        patch(
            "custom_components.telekom_home_box.coordinator.fetch_readings",
            new=AsyncMock(return_value=data),
        ) as fetch,
    ):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"host": "192.168.1.1", "username": "admin", "password": "test", "ssl": False},
        )
        await hass.async_block_till_done()
        yield result["result"], fetch
        await hass.config_entries.async_unload(result["result"].entry_id)


async def test_login_lock_cools_down_without_reauth(hass, gateway):
    """Retry after the cooldown rather than stopping indefinitely."""
    entry, fetch = gateway
    fetch.side_effect = LoginRetryErrorException()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert not entry.runtime_data.paused
    assert entry.runtime_data.cooldown_until is not None
    assert not entry.runtime_data.readings_available
    issues = issue_registry.async_get(hass)
    issue_id = f"{entry.entry_id}_access_cooldown"
    assert issues.async_get_issue(DOMAIN, issue_id) is not None
    assert not hass.config_entries.flow.async_progress()

    fetch.side_effect = None
    fetch.reset_mock()
    await entry.runtime_data.async_refresh()
    fetch.assert_not_awaited()
    entry.runtime_data.cooldown_until = hass.loop.time() - 1
    await entry.runtime_data.async_refresh()
    assert not entry.runtime_data.paused
    assert entry.runtime_data.cooldown_until is None
    assert entry.runtime_data.last_update_success
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    fetch.assert_awaited_once()


async def test_pause_survives_reload_without_login(hass, gateway):
    """A paused entry loads its switch without contacting the router."""
    entry, fetch = gateway
    await entry.runtime_data.async_set_paused(True)
    assert any(state.state == "unavailable" for state in hass.states.async_all("sensor"))
    fetch.reset_mock()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.paused
    fetch.assert_not_awaited()
    assert any(state.state == "on" for state in hass.states.async_all("switch"))
    await entry.runtime_data.async_set_paused(False)
    await hass.async_block_till_done()
    fetch.assert_awaited_once()
    assert entry.runtime_data.last_update_success


async def test_busy_gateway_loads_pause_switch(hass):
    """A busy gateway must not cause repeated setup logins."""
    with (
        patch(
            "custom_components.telekom_home_box.config_flow.validate_gateway",
            new=AsyncMock(return_value={"id": "021122334455", "model": "F@ST 5670"}),
        ),
        patch(
            "custom_components.telekom_home_box.coordinator.fetch_readings",
            new=AsyncMock(side_effect=MaximumSessionCountException()),
        ) as fetch,
    ):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"host": "192.168.1.1", "username": "admin", "password": "test", "ssl": False},
        )
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state is config_entries.ConfigEntryState.LOADED
        assert not entry.runtime_data.paused
        assert entry.runtime_data.cooldown_until is not None
        (switch,) = hass.states.async_all("switch")
        assert switch.state == "off"
        await entry.runtime_data.async_refresh()
        fetch.assert_awaited_once()
        await hass.config_entries.async_unload(entry.entry_id)


async def test_pause_switch_controls_access(hass, gateway):
    """The switch can pause and resume access through Home Assistant."""
    entry, fetch = gateway
    (switch,) = hass.states.async_all("switch")
    fetch.reset_mock()
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": switch.entity_id}, blocking=True
    )
    assert entry.runtime_data.paused
    await entry.runtime_data.async_refresh()
    fetch.assert_not_awaited()
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": switch.entity_id}, blocking=True
    )
    assert not entry.runtime_data.paused
    fetch.assert_awaited_once()


async def test_interrupted_session_pauses_polling(hass, gateway):
    """Stop polling when another client displaced the session."""
    from custom_components.telekom_home_box.api import GatewaySessionInterrupted

    entry, fetch = gateway
    fetch.side_effect = GatewaySessionInterrupted()
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.paused
    assert entry.runtime_data._pause_reason == "interrupted"
    issues = issue_registry.async_get(hass)
    issue_id = f"{entry.entry_id}_access_paused"
    assert issues.async_get_issue(DOMAIN, issue_id) is not None
    fetch.reset_mock()
    await entry.runtime_data.async_refresh()
    fetch.assert_not_awaited()
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.runtime_data.paused
    assert issues.async_get_issue(DOMAIN, issue_id) is not None
    fetch.assert_not_awaited()
    fetch.side_effect = None
    await entry.runtime_data.async_set_paused(False)
    assert issues.async_get_issue(DOMAIN, issue_id) is None


async def test_unconfirmed_logout_keeps_fresh_data_then_retries(hass, gateway):
    """Keep the successful reading and delay the next login."""
    entry, fetch = gateway
    fresh = replace(fetch.return_value, firmware="new", logout_confirmed=False)
    fetch.return_value = fresh
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.data == fresh
    assert entry.runtime_data.readings_available
    assert entry.runtime_data.cooldown_until is not None
    fetch.reset_mock()
    await entry.runtime_data.async_refresh()
    fetch.assert_not_awaited()
    fetch.return_value = replace(fresh, logout_confirmed=True)
    entry.runtime_data.cooldown_until = hass.loop.time() - 1
    await entry.runtime_data.async_refresh()
    fetch.assert_awaited_once()
    assert entry.runtime_data.cooldown_until is None
    assert entry.runtime_data.data.logout_confirmed


async def test_unconfirmed_login_cools_down(hass, gateway):
    """A lost login reply must not cause another immediate login."""
    from custom_components.telekom_home_box.api import GatewayLoginUnconfirmed

    entry, fetch = gateway
    fetch.side_effect = GatewayLoginUnconfirmed()
    await entry.runtime_data.async_refresh()
    assert entry.runtime_data.cooldown_until is not None
    assert not entry.runtime_data.paused
    fetch.reset_mock()
    await entry.runtime_data.async_refresh()
    fetch.assert_not_awaited()


async def test_memory_sensors_suggest_mib(hass, gateway):
    """Keep KiB native values while presenting memory in MiB."""
    entry, fetch = gateway
    readings = build_readings(None, None, None, {"memory_total": 262144, "memory_free": 65536})
    fetch.return_value = replace(
        fetch.return_value, readings={**fetch.return_value.readings, **readings}
    )
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    entity_id = entity_registry.async_get(hass).async_get_entity_id(
        "sensor", DOMAIN, f"{entry.unique_id}_memory_used"
    )
    state = hass.states.get(entity_id)
    assert state.attributes["unit_of_measurement"] == "MiB"
    assert float(state.state) == 192


async def test_connected_details_are_opt_in_and_not_recorded(hass, gateway):
    """Keep host names off the default entity and out of recorder attributes."""
    from custom_components.telekom_home_box.metrics import ConnectedHost, Reading
    from custom_components.telekom_home_box.sensor import HomeBoxSensor

    entry, fetch = gateway
    reading = Reading(
        "connected_devices_details", "connected_devices_details", 1, enabled=False
    )
    fetch.return_value = replace(
        fetch.return_value,
        readings={**fetch.return_value.readings, reading.key: reading},
        hosts=(ConnectedHost("Laptop", "Ethernet"),),
    )
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    registry = entity_registry.async_get(hass)
    entity_id = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.unique_id}_connected_devices_details"
    )
    assert entity_id is not None
    assert registry.async_get(entity_id).disabled_by is not None
    assert hass.states.get(entity_id) is None
    sensor = HomeBoxSensor(entry, entry.runtime_data, reading)
    assert sensor.extra_state_attributes == {
        "devices": [{"name": "Laptop", "connection": "Ethernet"}],
        "devices_truncated": False,
    }
    assert "devices" in sensor._unrecorded_attributes
    import yaml
    from homeassistant.helpers.template import Template

    registry.async_update_entity(entity_id, disabled_by=None)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes["devices"][0]["name"] == "Laptop"
    card = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "docs" / "dashboard.yaml").read_text()
    )
    details = next(c for c in card["cards"] if c.get("title") == "Csatlakozott eszközök")
    rendered = Template(details["content"], hass).async_render(parse_result=False)
    assert "Laptop" in rendered and "Ethernet" in rendered


async def test_dashboard_templates_render(hass, gateway):
    """Render the bundled card templates with Home Assistant's template engine."""
    import yaml
    from homeassistant.helpers.template import Template

    card = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "docs" / "dashboard.yaml").read_text()
    )

    def render(item):
        if "content" in item:
            Template(item["content"], hass).async_render(parse_result=False)
        for child in item.get("cards", []):
            render(child)

    render(card)


async def test_dashboard_status_messages_and_localized_names(hass, gateway):
    """Render representative states through the Home Assistant template engine."""
    import yaml
    from homeassistant.helpers.template import Template

    card = yaml.safe_load(
        (Path(__file__).resolve().parents[1] / "docs" / "dashboard.yaml").read_text()
    )
    cards = {}

    def collect(item):
        if "content" in item:
            cards[item.get("title")] = item["content"]
        for child in item.get("cards", []):
            collect(child)

    collect(card)
    ids = [
        "switch.pause", "sensor.details", "binary_sensor.optical_link",
        "sensor.quality", "sensor.radio5g_channel", "sensor.radio2g4_channel",
        "sensor.traffic",
    ]

    def render(title):
        content = cards[title].replace("integration_entities('telekom_home_box')", "test_entities")
        return Template(content, hass).async_render({"test_entities": ids}, parse_result=False)

    hass.states.async_set("switch.pause", "on")
    hass.states.async_set(
        "sensor.details", "unavailable", {"friendly_name": "Connected device details"}
    )
    assert "szüneteltetve" in render("Telekom Home Box")
    assert "szüneteltetve" in render("Csatlakozott eszközök")
    hass.states.async_set("switch.pause", "off")
    assert "jelenleg nem elérhető" in render("Csatlakozott eszközök")
    ids.remove("sensor.details")
    assert "engedélyezd" in render("Csatlakozott eszközök")
    ids.append("sensor.details")
    hass.states.async_set(
        "sensor.details", "1",
        {"devices": [{"name": "Árvíz <script>", "connection": "Wi-Fi"}]},
    )
    details = render("Csatlakozott eszközök")
    assert "Árvíz script" in details and "<script>" not in details and "Wi-Fi" in details
    hass.states.async_set(
        "binary_sensor.optical_link", "on", {"friendly_name": "OPTICAL0 optical link"}
    )
    hass.states.async_set(
        "sensor.quality", "warning",
        {"device_class": "enum", "options": ["normal", "warning", "critical"]},
    )
    assert "🟢 Kapcsolódva" in render("Optika")
    assert "🟡 Figyelmeztetés" in render("Optika")
    hass.states.async_set("sensor.radio5g_channel", "52", {"friendly_name": "RADIO5G channel"})
    hass.states.async_set("sensor.radio2g4_channel", "6", {"friendly_name": "RADIO2G4 csatorna"})
    wifi = render("Wi-Fi")
    assert "5 GHz csatorna" in wifi and "2,4 GHz csatorna" in wifi
    hass.states.async_set(
        "sensor.traffic", "1230000000", {"device_class": "data_size", "unit_of_measurement": "B"}
    )
    assert "1,23 GB" in render("Adatforgalom")


async def test_connection_failure_after_cooldown_clears_issue(hass, gateway):
    """A different retry failure must not leave the busy warning behind."""
    from homeassistant.helpers.update_coordinator import UpdateFailed

    from custom_components.telekom_home_box.api import GatewayLoginUnconfirmed

    entry, fetch = gateway
    coordinator = entry.runtime_data
    fetch.side_effect = GatewayLoginUnconfirmed()
    await coordinator.async_refresh()
    issues = issue_registry.async_get(hass)
    issue_id = f"{entry.entry_id}_access_cooldown"
    assert issues.async_get_issue(DOMAIN, issue_id) is not None
    coordinator.cooldown_until = hass.loop.time() - 1
    fetch.side_effect = ConnectionError()
    await coordinator.async_refresh()
    assert coordinator.cooldown_until is None
    assert issues.async_get_issue(DOMAIN, issue_id) is None
    assert not coordinator.last_update_success
    assert isinstance(coordinator.last_exception, UpdateFailed)
    assert coordinator.update_interval == coordinator._poll_interval


async def test_unreachable_gateway_at_startup_retries_setup(hass):
    """An unreachable gateway should use HA's setup retry mechanism."""
    with (
        patch(
            "custom_components.telekom_home_box.config_flow.validate_gateway",
            new=AsyncMock(return_value={"id": "021122334455", "model": "F@ST 5670"}),
        ),
        patch(
            "custom_components.telekom_home_box.coordinator.fetch_readings",
            new=AsyncMock(side_effect=ConnectionError()),
        ),
    ):
        flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"host": "192.168.1.1", "username": "admin", "password": "test", "ssl": False},
        )
        await hass.async_block_till_done()
        entry = result["result"]
        assert entry.state is config_entries.ConfigEntryState.SETUP_RETRY


async def test_pause_waits_for_active_poll(hass, gateway):
    """Do not finish pausing while a session is still in use."""
    import asyncio

    entry, fetch = gateway
    started = asyncio.Event()
    finish = asyncio.Event()
    data = fetch.return_value

    async def slow_fetch(*args):
        started.set()
        await finish.wait()
        return data

    fetch.side_effect = slow_fetch
    poll = asyncio.create_task(entry.runtime_data.async_refresh())
    await started.wait()
    pause = asyncio.create_task(entry.runtime_data.async_set_paused(True))
    await asyncio.sleep(0)
    assert not pause.done()
    finish.set()
    await asyncio.gather(poll, pause)
    assert entry.runtime_data.paused


async def test_reauth_reloads_once(hass, gateway):
    """Ask for new credentials and log in only once after they change."""
    entry, fetch = gateway
    fetch.side_effect = AuthenticationException()
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    (flow,) = hass.config_entries.flow.async_progress()
    assert flow["step_id"] == "reauth_confirm"

    fetch.side_effect = None
    fetch.reset_mock()
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"username": "admin", "password": "new"}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reauth_successful"
    assert entry.data["password"] == "new"
    assert entry.state is config_entries.ConfigEntryState.LOADED
    assert fetch.await_count == 1


async def test_reconfigure_updates_existing_gateway(hass, gateway):
    """Change the address while retaining the stored password and entry."""
    entry, fetch = gateway
    entry_id = entry.entry_id
    fetch.reset_mock()
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry_id}
    )
    assert flow["step_id"] == "reconfigure"
    assert "test" not in str(flow["data_schema"])
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], {"host": "192.168.1.9", "username": "admin", "ssl": True}
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert entry.entry_id == entry_id
    assert entry.unique_id == "021122334455"
    assert entry.data["host"] == "192.168.1.9"
    assert entry.data["password"] == "test"
    assert entry.data["ssl"] is True
    fetch.assert_awaited_once_with("192.168.1.9", "admin", "test", True)


async def test_reconfigure_rejects_different_gateway(hass, gateway):
    """Never replace an existing device with a different gateway."""
    entry, _ = gateway
    original = dict(entry.data)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    with patch(
        "custom_components.telekom_home_box.config_flow.validate_gateway",
        new=AsyncMock(return_value={"id": "different", "model": "F@ST 5670"}),
    ):
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"host": "192.168.1.9", "username": "admin", "password": "new", "ssl": False},
        )
    assert result["reason"] == "unique_id_mismatch"
    assert entry.data == original


async def test_reconfigure_invalid_input_preserves_entry(hass, gateway):
    """Show validation errors without changing the saved configuration."""
    entry, _ = gateway
    original = dict(entry.data)
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    with patch(
        "custom_components.telekom_home_box.config_flow.validate_gateway",
        new=AsyncMock(side_effect=AuthenticationException()),
    ) as validate:
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"host": "http://router", "username": "admin", "ssl": False},
        )
        assert result["errors"] == {"host": "invalid_host"}
        validate.assert_not_awaited()
        result = await hass.config_entries.flow.async_configure(
            flow["flow_id"],
            {"host": "192.168.1.9", "username": "admin", "password": "new", "ssl": False},
        )
        assert result["errors"] == {"base": "invalid_auth"}
        validate.assert_awaited_once_with("192.168.1.9", "admin", "new", False)
    assert entry.data == original


async def test_reconfigure_replaces_password(hass, gateway):
    """Save a new password after validation."""
    entry, fetch = gateway
    flow = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"host": "192.168.1.1", "username": "admin", "password": "new", "ssl": False},
    )
    await hass.async_block_till_done()
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["password"] == "new"
    assert entry.state is config_entries.ConfigEntryState.LOADED


async def test_adding_moved_gateway_updates_address(hass, gateway):
    """Follow a known gateway to its new address instead of only aborting."""
    entry, fetch = gateway
    fetch.reset_mock()
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"],
        {"host": "192.168.1.9", "username": "admin", "password": "test", "ssl": False},
    )
    await hass.async_block_till_done()
    assert result["reason"] == "already_configured"
    assert len(hass.config_entries.async_entries(DOMAIN)) == 1
    assert entry.data["host"] == "192.168.1.9"
    fetch.assert_awaited_once_with("192.168.1.9", "admin", "test", False)


async def test_firmware_update_refreshes_device(hass, gateway):
    """Show the new firmware version without reloading the entry."""
    entry, fetch = gateway
    fetch.return_value = replace(fetch.return_value, firmware="new")
    await entry.runtime_data.async_refresh()
    (device,) = device_registry.async_entries_for_config_entry(
        device_registry.async_get(hass), entry.entry_id
    )
    assert device.sw_version == "new"


async def test_diagnostics_without_successful_setup(hass, gateway):
    """Offer diagnostics even when the gateway has never answered."""
    entry, _ = gateway
    coordinator = entry.runtime_data
    del entry.runtime_data
    assert await async_get_config_entry_diagnostics(hass, entry) == {"last_update_success": False}
    entry.runtime_data = coordinator


async def test_internet_entities(hass, gateway):
    """Create valid Home Assistant states from the WAN readings."""
    entry, fetch = gateway
    interface = {
        "alias": "IP_DATA",
        "status": "UP",
        "stats": {"bytes_received": "5000", "current_day": {"bytes_received": "1000"}},
    }
    for status, expected in (("UP", "primary"), ("DOWN", "offline")):
        internet = [
            {**interface, "status": status},
            {"alias": "IP_BACKUP", "status": "LOWERLAYERDOWN"},
        ]
        fetch.return_value = replace(
            fetch.return_value, readings=build_readings(500, None, [True], {"internet": internet})
        )
        await entry.runtime_data.async_refresh()
        await hass.async_block_till_done()
        registry = entity_registry.async_get(hass)
        entity_id = registry.async_get_entity_id(
            "sensor", DOMAIN, f"{entry.unique_id}_internet_connection"
        )
        state = hass.states.get(entity_id)
        assert state.state == expected
        assert state.attributes["options"] == ["primary", "backup", "offline"]
    today = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{entry.unique_id}_internet_received_today"
    )
    state = hass.states.get(today)
    assert float(state.state) == 1000
    assert state.attributes["state_class"] == "total_increasing"


async def test_primary_wan_rate_entities_and_pause(hass, gateway):
    """Discover rate sensors after two polls and reset them across a pause."""
    entry, fetch = gateway
    coordinator = entry.runtime_data
    registry = entity_registry.async_get(hass)

    sample_time = 0

    def set_counters(received, sent):
        nonlocal sample_time
        sample_time += 60
        readings = build_readings(
            500,
            None,
            [True],
            {
                "internet": [
                    {
                        "alias": "IP_DATA",
                        "status": "UP",
                        "stats": {"bytes_received": received, "bytes_sent": sent},
                    }
                ]
            },
        )
        fetch.return_value = replace(
            fetch.return_value, readings=readings, traffic_sample_time=sample_time
        )

    set_counters(1_000_000, 500_000)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    unique_id = f"{entry.unique_id}_internet_received_rate"
    assert registry.async_get_entity_id("sensor", DOMAIN, unique_id) is None

    set_counters(2_000_000, 750_000)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    entity_id = registry.async_get_entity_id("sensor", DOMAIN, unique_id)
    state = hass.states.get(entity_id)
    assert float(state.state) > 0
    assert state.attributes["state_class"] == "measurement"

    await coordinator.async_set_paused(True)
    await coordinator.async_set_paused(False)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "unavailable"
    set_counters(3_000_000, 1_000_000)
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert float(hass.states.get(entity_id).state) > 0


async def test_wan_transition_events_ignore_unknown_and_pause(hass, gateway):
    """Emit events only for transitions between consecutive known WAN states."""
    entry, fetch = gateway
    coordinator = entry.runtime_data
    registry = entity_registry.async_get(hass)

    async def set_wan(primary, backup):
        readings = build_readings(
            500,
            None,
            [True],
            {
                "internet": [
                    {"alias": "IP_DATA", "status": primary},
                    {"alias": "IP_BACKUP", "status": backup},
                ]
            },
        )
        fetch.return_value = replace(fetch.return_value, readings=readings)
        await coordinator.async_refresh()
        await hass.async_block_till_done()

    await set_wan("UP", "DOWN")
    entity_id = registry.async_get_entity_id("event", DOMAIN, f"{entry.unique_id}_wan_transition")
    state = hass.states.get(entity_id)
    assert state.attributes.get("event_type") is None

    await set_wan("DOWN", "UP")
    state = hass.states.get(entity_id)
    assert state.attributes["event_type"] == "backup"
    assert state.attributes["previous_state"] == "primary"

    await set_wan("DOWN", "DOWN")
    state = hass.states.get(entity_id)
    assert state.attributes["event_type"] == "offline"
    assert state.attributes["previous_state"] == "backup"
    last_event = state.state

    await set_wan("UNKNOWN", "DOWN")
    assert hass.states.get(entity_id).state == "unavailable"
    await set_wan("UP", "DOWN")
    assert hass.states.get(entity_id).state == last_event

    await coordinator.async_set_paused(True)
    await coordinator.async_set_paused(False)
    await hass.async_block_till_done()
    await set_wan("DOWN", "UP")
    state = hass.states.get(entity_id)
    assert state.attributes["event_type"] == "backup"
    assert state.attributes["previous_state"] == "primary"


@pytest.mark.parametrize("cooldown", [False, True])
async def test_wan_transition_after_short_poll_failure(hass, gateway, cooldown):
    """Keep the last known WAN state through a short failed poll."""
    entry, fetch = gateway
    coordinator = entry.runtime_data
    registry = entity_registry.async_get(hass)

    def wan(primary, backup):
        return build_readings(
            500, None, [True],
            {"internet": [
                {"alias": "IP_DATA", "status": primary},
                {"alias": "IP_BACKUP", "status": backup},
            ]},
        )

    fetch.return_value = replace(fetch.return_value, readings=wan("UP", "DOWN"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    entity_id = registry.async_get_entity_id("event", DOMAIN, f"{entry.unique_id}_wan_transition")
    from datetime import timedelta

    # Include login timeout, cooldown and the next poll at a short interval.
    coordinator._poll_interval = timedelta(seconds=60)
    coordinator.last_wan_seen = hass.loop.time() - 750
    if cooldown:
        from custom_components.telekom_home_box.api import GatewayLoginUnconfirmed

        fetch.side_effect = GatewayLoginUnconfirmed()
    else:
        fetch.side_effect = TimeoutError()
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "unavailable"
    fetch.side_effect = None
    if coordinator.cooldown_until is not None:
        coordinator.cooldown_until = hass.loop.time() - 1
    fetch.return_value = replace(fetch.return_value, readings=wan("DOWN", "UP"))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).attributes["event_type"] == "backup"


async def test_optical_trend_problem_entity(hass, gateway):
    """Expose a sustained optical drop and reset after pausing."""
    entry, fetch = gateway
    coordinator = entry.runtime_data
    registry = entity_registry.async_get(hass)

    def optical(level):
        return build_readings(
            500,
            None,
            [True],
            {"optical": [{"alias": "PHY1", "status": "UP", "optical_signal_level": level}]},
        )

    now = hass.loop.time()
    for i, level in enumerate((-20000, -20000, -20000, -22500, -22500)):
        coordinator._optical_trend.update(
            replace(fetch.return_value, readings=optical(level)), now - (5 - i) * 320
        )
    fetch.return_value = replace(fetch.return_value, readings=optical(-22500))
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    entity_id = registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{entry.unique_id}_optical_phy1_signal_degrading"
    )
    state = hass.states.get(entity_id)
    assert state.state == "on"
    assert state.attributes["device_class"] == "problem"

    await coordinator.async_set_paused(True)
    await coordinator.async_set_paused(False)
    await hass.async_block_till_done()
    assert hass.states.get(entity_id).state == "unavailable"
