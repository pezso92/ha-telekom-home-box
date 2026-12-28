"""Periodic updates for the gateway."""

import asyncio
import logging
from datetime import timedelta

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PASSWORD, CONF_SSL, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.storage import Store
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from sagemcom_api.exceptions import (
    AuthenticationException,
    BaseSagemcomException,
    LoginRetryErrorException,
    MaximumSessionCountException,
    UnauthorizedException,
)

from .api import GatewaySessionInterrupted, fetch_readings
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
        self._poll_interval = interval
        self._access_lock = asyncio.Lock()
        self._pause_lock = asyncio.Lock()
        self._pause_store = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}.access")
        self.paused = False

    async def async_load_pause(self) -> None:
        """Restore the pause before making any gateway requests."""
        stored = await self._pause_store.async_load()
        if isinstance(stored, dict) and stored.get("paused") is True:
            self.paused = True
            self.update_interval = None
            self.data = self._empty_data()

    def _empty_data(self) -> GatewayData:
        """Allow the pause switch to load without contacting the gateway."""
        return GatewayData({}, self.entry.title, "Sagemcom", None)

    async def async_set_paused(self, paused: bool) -> None:
        """Pause access and wait for any active session to finish, or resume."""
        async with self._pause_lock:
            if self.paused == paused:
                return
            self.paused = paused
            self.update_interval = None if paused else self._poll_interval
            if paused:
                # Do not let the switch report completion before logout finishes.
                async with self._access_lock:
                    pass
            await self._pause_store.async_save({"paused": paused})
            self.async_update_listeners()
        if not paused:
            await self.async_refresh()

    async def _async_update_data(self) -> GatewayData:
        """Fetch current readings."""
        data = self.entry.data
        try:
            async with self._access_lock:
                if self.paused:
                    return self.data or self._empty_data()
                return await fetch_readings(
                    data[CONF_HOST], data[CONF_USERNAME], data[CONF_PASSWORD], data[CONF_SSL]
                )
        except (GatewaySessionInterrupted, MaximumSessionCountException, LoginRetryErrorException):
            # A web login may have displaced us. Avoid repeated logins while it is in use.
            await self.async_set_paused(True)
            _LOGGER.warning("Gateway session unavailable; router access paused until resumed")
            return self.data or self._empty_data()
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
