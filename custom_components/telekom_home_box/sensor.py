"""Sensor platform for the gateway."""

from homeassistant.components.sensor import SensorEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import HomeBoxCoordinator
from .entity import HomeBoxEntity, add_readings
from .metrics import Reading


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry[HomeBoxCoordinator],
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up gateway sensors."""
    add_readings(entry, entry.runtime_data, False, HomeBoxSensor, async_add_entities)


class HomeBoxSensor(HomeBoxEntity, SensorEntity):
    """A numeric or enumerated gateway sensor."""

    def __init__(self, entry: ConfigEntry, coordinator: HomeBoxCoordinator, reading: Reading):
        """Initialize the sensor."""
        super().__init__(entry, coordinator, reading)
        self._attr_native_unit_of_measurement = reading.unit
        if reading.unit == "KiB" and reading.device_class == "data_size":
            self._attr_suggested_unit_of_measurement = "MiB"
        self._attr_device_class = reading.device_class
        self._attr_state_class = reading.state_class
        if reading.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if reading.options is not None:
            self._attr_options = list(reading.options)

    @property
    def native_value(self):
        """Return the current sensor value."""
        return self.reading.value if self.reading is not None else None

    _unrecorded_attributes = frozenset({"devices"})

    @property
    def extra_state_attributes(self):
        """Expose names only on the opt-in device-details sensor."""
        if self._key != "connected_devices_details" or not self.available:
            return None
        hosts = self.coordinator.data.hosts
        if hosts is None:
            return None
        return {
            "devices": [{"name": host.name, "connection": host.connection} for host in hosts[:256]],
            "devices_truncated": len(hosts) > 256,
        }
