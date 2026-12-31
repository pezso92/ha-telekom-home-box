"""Read-only gateway access. Release the session after every poll."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from dataclasses import replace
from typing import Any
from urllib.parse import urlsplit
from weakref import WeakValueDictionary

from aiohttp import ClientConnectionError, ClientConnectorError
from sagemcom_api.client import SagemcomClient
from sagemcom_api.enums import ApiMode, EncryptionMethod
from sagemcom_api.exceptions import (
    AccessRestrictionException,
    BadRequestException,
    InvalidSessionException,
    LoginConnectionException,
    LoginTimeoutException,
    UnauthorizedException,
    UnknownException,
    UnknownPathException,
    UnsupportedHostException,
)

from .metrics import GatewayData, Reading, build_readings, connected_hosts, system_capabilities

_LOGGER = logging.getLogger(__name__)
TIMEOUT = 60
LOGOUT_TIMEOUT = 5
SYSTEM_TIMEOUT = 15
_QUIET_BACKOFF: ContextVar[bool] = ContextVar("telekom_quiet_backoff", default=False)
_SESSION_DEADLINE: ContextVar[float | None] = ContextVar("telekom_session_deadline", default=None)
_GATEWAY_LOCKS: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()
OPTIONAL_PATHS = {
    "internet": "Device/IP/Interfaces",
    "optical": "Device/Optical/Interfaces",
    "ethernet": "Device/Ethernet/Interfaces",
    "radios": "Device/WiFi/Radios",
}
SYSTEM_PATHS = {
    "memory_total": "Device/DeviceInfo/MemoryStatus/Total",
    "memory_free": "Device/DeviceInfo/MemoryStatus/Free",
    "load_1": "Device/DeviceInfo/ProcessStatus/LoadAverage/Load1",
    "load_5": "Device/DeviceInfo/ProcessStatus/LoadAverage/Load5",
    "load_15": "Device/DeviceInfo/ProcessStatus/LoadAverage/Load15",
    "cpu_usage": "Device/DeviceInfo/ProcessStatus/CPUUsage",
    "temperature_sensors": "Device/DeviceInfo/TemperatureStatus/TemperatureSensors",
    "temperature_sensor": "Device/DeviceInfo/TemperatureStatus/TemperatureSensor",
}
# Failures of one optional read, which must not discard the other readings.
UNAVAILABLE_PATH = (
    UnknownPathException,
    UnknownException,
    BadRequestException,
    UnsupportedHostException,
    AccessRestrictionException,
    TypeError,  # The client does not check for null or missing response values.
)


class GatewaySessionInterrupted(Exception):
    """The gateway rejected an existing session. Do not log in again."""


class GatewayLogoutUnconfirmed(Exception):
    """The gateway may still hold the session after logout."""


class GatewayLoginUnconfirmed(Exception):
    """The gateway may have accepted a login whose reply was lost."""


class GatewayClient(SagemcomClient):
    """Prevent the library's read retries from opening a second login."""

    async def login(self):
        """Allow only the initial login for this client."""
        if getattr(self, "_login_attempted", False):
            raise GatewaySessionInterrupted
        self._login_attempted = True
        self._session_command = True
        try:
            return await super().login()
        finally:
            self._session_command = False

    async def logout(self):
        """Do not resend a logout whose reply was lost."""
        self._session_command = True
        try:
            return await super().logout()
        finally:
            self._session_command = False

    async def _SagemcomClient__post(self, url, actions, priority):
        """Use the pinned client's no-resend transport for session commands.

        sagemcom_api 1.7.0 otherwise retries a disconnected POST, including login.
        The no-resend transport only retries connections that could not be opened.
        """
        if getattr(self, "_session_command", False):
            return await self._SagemcomClient__post_once(url, actions, priority)
        return await super()._SagemcomClient__post(url, actions, priority)


def normalize_host(value: str) -> str:
    """Validate a host or host:port without accepting credentials or URL paths."""
    host = value.strip()
    if not host or any(char.isspace() or char in "/\\@?#" for char in host):
        raise ValueError("Invalid host")
    parsed = urlsplit("//" + host)
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Invalid host")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid port") from exc
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("Invalid port")
    return host.lower()


def normalize_mac(value: Any) -> str:
    """Return a stable gateway identifier."""
    if not isinstance(value, str):
        raise ValueError("Missing gateway MAC")
    compact = re.sub(r"[:-]", "", value).lower()
    if not re.fullmatch(r"[0-9a-f]{12}", compact) or compact == "000000000000":
        raise ValueError("Invalid gateway MAC")
    return compact


class _GatewayBackoffFilter(logging.Filter):
    """Hide upstream exception messages only in this gateway's context."""

    def filter(self, record: logging.LogRecord) -> bool:
        return not _QUIET_BACKOFF.get()


@contextmanager
def _quiet_gateway_backoff():
    """Keep addresses in upstream backoff messages out of the HA log."""
    logger = logging.getLogger("backoff")
    log_filter = _GatewayBackoffFilter()
    token = _QUIET_BACKOFF.set(True)
    logger.addFilter(log_filter)
    try:
        yield
    finally:
        logger.removeFilter(log_filter)
        _QUIET_BACKOFF.reset(token)


@asynccontextmanager
async def gateway_session(
    host: str, username: str, password: str, ssl: bool
) -> AsyncIterator[SagemcomClient]:
    """Serialize polling and configuration validation for the same host."""
    lock = _GATEWAY_LOCKS.setdefault(host.casefold(), asyncio.Lock())
    async with lock, _gateway_session(host, username, password, ssl) as client:
        yield client


@asynccontextmanager
async def _gateway_session(
    host: str, username: str, password: str, ssl: bool
) -> AsyncIterator[SagemcomClient]:
    """Open a bounded SHA-512 session and attempt a bounded logout."""
    with _quiet_gateway_backoff():
        async with GatewayClient(
            host,
            username,
            password,
            EncryptionMethod.SHA512,
            ssl=ssl,
            verify_ssl=True,
            api_mode=ApiMode.LEGACY,
        ) as client:
            logged_in = False
            interrupted = False
            completed = False
            try:
                async with asyncio.timeout(TIMEOUT) as session_timeout:
                    try:
                        await client.login()
                    except (
                        ConnectionError,
                        TimeoutError,
                        LoginConnectionException,
                        LoginTimeoutException,
                    ) as exc:
                        # The client wraps connection failures. If no connection
                        # opened, the router could not have received the login.
                        cause = exc
                        while cause is not None:
                            if isinstance(cause, ClientConnectorError):
                                raise
                            cause = cause.__cause__
                        raise GatewayLoginUnconfirmed from exc
                    logged_in = True
                    token = _SESSION_DEADLINE.set(session_timeout.when())
                    try:
                        yield client
                    finally:
                        _SESSION_DEADLINE.reset(token)
                    completed = True
            except GatewaySessionInterrupted:
                # The session is no longer ours. Do not send a logout either.
                interrupted = True
                raise
            except TimeoutError as exc:
                if not logged_in:
                    raise GatewayLoginUnconfirmed from exc
                raise
            except (InvalidSessionException, UnauthorizedException) as exc:
                if not logged_in:
                    raise
                interrupted = True
                raise GatewaySessionInterrupted from exc
            finally:
                # Release the session even after a timeout or cancellation, because the
                # gateway allows few of them. Logout has its own deadline, outside the one above.
                if logged_in and not interrupted:
                    try:
                        async with asyncio.timeout(LOGOUT_TIMEOUT):
                            await client.logout()
                    except Exception as exc:  # Cleanup must not hide the original error.
                        # Router responses can contain private information. Never log them.
                        _LOGGER.debug("Gateway logout failed (%s)", type(exc).__name__)
                        if completed:
                            # A new login could collide with the session left behind.
                            raise GatewayLogoutUnconfirmed from exc


async def validate_gateway(host: str, username: str, password: str, ssl: bool) -> dict[str, Any]:
    """Validate credentials and return only gateway identity metadata."""
    async with gateway_session(host, username, password, ssl) as client:
        info = await client.get_device_info()
        return {
            "id": normalize_mac(info.mac_address),
            "model": info.model_name or info.model_number or "Sagemcom F@ST",
            "manufacturer": info.manufacturer or "Sagemcom",
            "firmware": info.software_version,
        }


async def _read_optional(
    client: SagemcomClient, paths: dict[str, str], *, results: dict[str, Any] | None = None
) -> dict[str, Any]:
    """Read a batch, falling back to individual paths for unsupported firmware."""
    groups = {} if results is None else results
    try:
        groups.update(await client.get_values_by_xpaths(paths, ignore_unknown_paths=True))
    except UNAVAILABLE_PATH:
        for key, path in paths.items():
            try:
                groups[key] = await client.get_value_by_xpath(path)
            except UNAVAILABLE_PATH:
                _LOGGER.debug("Gateway does not expose the %s path", key)
    return groups


async def fetch_readings(host: str, username: str, password: str, ssl: bool) -> GatewayData:
    """Read basic data and supported optional interface paths."""
    result = None
    try:
        async with gateway_session(host, username, password, ssl) as client:
            info = await client.get_device_info()
            hosts = None
            host_details = None
            try:
                devices = await client.get_hosts()
                hosts = [device.active for device in devices]
                host_details = connected_hosts(devices)
            except UNAVAILABLE_PATH:
                _LOGGER.debug("Gateway does not expose the host list")
            groups = await _read_optional(client, OPTIONAL_PATHS)
            traffic_sample_time = asyncio.get_running_loop().time()
            # Experimental paths must never consume the core poll's remaining deadline.
            deadline = _SESSION_DEADLINE.get()
            remaining = (
                deadline - asyncio.get_running_loop().time() - 0.1
                if deadline is not None
                else SYSTEM_TIMEOUT
            )
            system_status = "skipped"
            system_groups = {}
            if remaining > 0:
                try:
                    async with asyncio.timeout(min(SYSTEM_TIMEOUT, remaining)):
                        await _read_optional(client, SYSTEM_PATHS, results=system_groups)
                    system_status = "ok"
                except (TimeoutError, ConnectionError, ClientConnectionError):
                    system_status = (
                        "partial" if any(v is not None for v in system_groups.values())
                        else "unavailable"
                    )
                    _LOGGER.debug("Gateway did not answer the system paths")
            groups.update(system_groups)
            probe = system_capabilities(groups)
            probe["read_status"] = system_status
            readings = build_readings(info.up_time, info.reboot_count, hosts, groups)
            if host_details is not None:
                readings["connected_devices_details"] = Reading(
                    "connected_devices_details", "connected_devices_details", len(host_details),
                    enabled=False,
                )
            result = GatewayData(
                readings,
                info.model_name or info.model_number or "Sagemcom F@ST",
                info.manufacturer or "Sagemcom",
                info.software_version,
                hosts=host_details,
                system_probe=probe,
                traffic_sample_time=traffic_sample_time,
            )
    except GatewayLogoutUnconfirmed:
        if result is None:
            raise
        return replace(result, logout_confirmed=False)
    return result
