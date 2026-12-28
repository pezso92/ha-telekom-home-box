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
        self._attr_device_class = reading.device_class
        self._attr_state_class = reading.state_class
        if reading.diagnostic:
            self._attr_entity_category = EntityCategory.DIAGNOSTIC
        if reading.device_class == "enum":
            self._attr_options = ["normal", "warning", "critical"]

    @property
    def native_value(self):
        """Return the current sensor value."""
        return self.reading.value if self.reading is not None else None
