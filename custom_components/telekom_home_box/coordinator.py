"""Periodic updates for the gateway."""

import logging
from datetime import timedelta

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SSL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from sagemcom_api.exceptions import (
    AuthenticationException,
    BaseSagemcomException,
    UnauthorizedException,
)

from .api import fetch_readings
from .const import DOMAIN
from .metrics import GatewayData

_LOGGER = logging.getLogger(__name__)


class HomeBoxCoordinator(DataUpdateCoordinator[GatewayData]):
    """Share one polling session across all entities."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, interval: timedelta) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            config_entry=entry,
            update_interval=interval,
            always_update=False,
        )
        self.entry = entry

    async def _async_update_data(self) -> GatewayData:
        """Fetch current readings."""
        data = self.entry.data
        try:
            return await fetch_readings(
                data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_SSL]
            )
        except (AuthenticationException, UnauthorizedException) as exc:
            raise ConfigEntryAuthFailed("Gateway rejected login") from exc
        # A login lock is temporary, so it must not stop polling like rejected credentials do.
        except (
            BaseSagemcomException,
            ClientError,
            TimeoutError,
            ConnectionError,
            OSError,
            ValueError,
        ) as exc:
            raise UpdateFailed(f"Gateway update failed ({type(exc).__name__})") from None
        except Exception as exc:
            raise UpdateFailed(f"Unexpected gateway response ({type(exc).__name__})") from None
