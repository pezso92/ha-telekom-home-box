# Telekom Home Box Monitor

[Magyar dokumentáció](README.md)

An unofficial, local, read-only Home Assistant custom integration for the Magyar Telekom Sagemcom F@ST 5670 and 5670 V2 optical gateway.

## Features

Depending on the firmware and permissions, the integration exposes uptime, reboot count, connected-device count, optical link state, optical signal and transmit power, temperature, voltage, Ethernet link states and counters, and Wi-Fi radio state and channels. Missing fields are omitted. Some diagnostic entities are disabled by default.

When valid optical thresholds are reported, signal quality is classified as critical at or beyond either threshold, warning within 1 dB of a threshold, and normal otherwise. This is an informational classification. Link state does not establish internet reachability.

## Installation

In HACS, open Custom repositories, add https://github.com/pezso92/ha-telekom-home-box with category Integration, download the integration and restart Home Assistant. Under Settings → Devices & services → Add integration, select Telekom Home Box Monitor and enter the local host, username and password. Enable HTTPS only if the gateway supports it with a verifiable certificate.

For manual installation, copy `custom_components/telekom_home_box` into the Home Assistant configuration directory's `custom_components` folder, restart Home Assistant and add the integration.

The repository has not been submitted to the default HACS catalog.

## Operation

The integration uses SHA-512 authentication and read-only requests to the local gateway. It attempts to log out after each poll. Some firmware limits concurrent sessions, so close the gateway web interface and wait if a session limit is reached. Avoid repeated login attempts after a failed login.

The default interval is 180 seconds and can be changed to 60–3600 seconds in the integration options. Home Assistant stores the credentials in its configuration storage. HTTP is unencrypted, so use a trusted network. No router settings are changed and the integration does not send data to external services.

The integration has been tested with simulated XMO responses. Real-device end-to-end testing on the 5670 and 5670 V2 remains necessary. The upstream Python client lists the Magyar Telekom 5670 with SHA-512 authentication. Optical measurements are firmware dependent.

For issue reports, include the model, firmware version and an error description. Never post passwords, serial numbers, MAC or IP addresses, or complete router responses.

## Development

Use Python 3.13, `homeassistant==2025.12.5`, `sagemcom_api==1.7.0`, `pytest`, `pytest-asyncio` and `ruff`. Run `python -m pytest -q` and `ruff check custom_components tests`.

The integration uses [python-sagemcom-api](https://github.com/iMicknl/python-sagemcom-api). Optical field interpretation was informed by the public [sagemcom_fast_exporter](https://github.com/hairyhenderson/sagemcom_fast_exporter) source. Licensed under MIT.
