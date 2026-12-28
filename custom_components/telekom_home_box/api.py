"""Read-only gateway access. Release the session after every poll."""

import asyncio
import logging
import re
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlsplit

from sagemcom_api.client import SagemcomClient
from sagemcom_api.enums import ApiMode, EncryptionMethod
from sagemcom_api.exceptions import (
    AccessRestrictionException,
    BadRequestException,
    UnknownException,
    UnknownPathException,
    UnsupportedHostException,
)

from .metrics import GatewayData, build_readings

_LOGGER = logging.getLogger(__name__)
TIMEOUT = 60
OPTIONAL_PATHS = {
    "optical": "Device/Optical/Interfaces",
    "ethernet": "Device/Ethernet/Interfaces",
    "radios": "Device/WiFi/Radios",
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


@asynccontextmanager
async def gateway_session(
    host: str, username: str, password: str, ssl: bool
) -> AsyncIterator[SagemcomClient]:
    """Open one SHA-512 session and always attempt logout after login."""
    async with SagemcomClient(
        host,
        username,
        password,
        EncryptionMethod.SHA512,
        ssl=ssl,
        verify_ssl=True,
        api_mode=ApiMode.LEGACY,
    ) as client:
        await client.login()
        try:
            yield client
        finally:
            try:
                await client.logout()
            except Exception as exc:  # Cleanup must not hide the original error.
                # Router responses can contain private information. Never log them.
                _LOGGER.debug("Gateway logout failed (%s)", type(exc).__name__)


async def validate_gateway(host: str, username: str, password: str, ssl: bool) -> dict[str, Any]:
    """Validate credentials and return only gateway identity metadata."""
    async with asyncio.timeout(TIMEOUT), gateway_session(host, username, password, ssl) as client:
        info = await client.get_device_info()
        return {
            "id": normalize_mac(info.mac_address),
            "model": info.model_name or info.model_number or "Sagemcom F@ST",
            "manufacturer": info.manufacturer or "Sagemcom",
            "firmware": info.software_version,
        }


async def fetch_readings(host: str, username: str, password: str, ssl: bool) -> GatewayData:
    """Read basic data and supported optional interface paths."""
    async with asyncio.timeout(TIMEOUT), gateway_session(host, username, password, ssl) as client:
        info = await client.get_device_info()
        hosts = None
        try:
            devices = await client.get_hosts()
            hosts = [device.active for device in devices]
        except UNAVAILABLE_PATH:
            _LOGGER.debug("Gateway does not expose the host list")
        try:
            groups = await client.get_values_by_xpaths(
                OPTIONAL_PATHS,
                ignore_unknown_paths=True,
            )
        except UNAVAILABLE_PATH:
            # Some firmware rejects a whole batch when one path is restricted.
            groups = {}
            for key, path in OPTIONAL_PATHS.items():
                try:
                    groups[key] = await client.get_value_by_xpath(path)
                except UNAVAILABLE_PATH:
                    _LOGGER.debug("Gateway does not expose the %s interface path", key)
        return GatewayData(
            build_readings(info.up_time, info.reboot_count, hosts, groups),
            info.model_name or info.model_number or "Sagemcom F@ST",
            info.manufacturer or "Sagemcom",
            info.software_version,
        )
