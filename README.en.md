# Telekom Home Box Monitor

<img src="custom_components/telekom_home_box/brand/icon.png" width="96" alt="Telekom Home Box Monitor icon">

[Magyar útmutató](README.md) · [Latest release](https://github.com/pezso92/ha-telekom-home-box/releases/latest)

Monitor the Magyar Telekom Sagemcom F@ST 5670 and 5670 V2 optical gateway in Home Assistant. The integration reads data over your local network and does not change gateway settings.

This is an unofficial community project. Full end-to-end testing on real devices is still needed.

## What you can see

Available sensors depend on the gateway firmware and account permissions.

- Primary WAN average download and upload rates in Mbit/s.
- Active WAN interface: primary, mobile backup or both down. The gateway reports this state, which does not establish internet reachability. If both are up, the sensor shows primary.
- Internet traffic in total and for the current day
- Uptime, restart count and connected-device count
- Optional active-device list with names and connection types reported by the gateway
- Optical link state, received signal, transmit power, temperature, voltage and laser current
- Ethernet port state, traffic and error counters
- Wi-Fi radio state and channels
- Optical signal quality when the gateway reports valid thresholds

No sensor is created for missing data. Some diagnostic sensors are disabled by default and can be enabled in the Home Assistant entity list.

<!-- ha-marketplace:exclude-start -->
## Install from the Marketplace

Home Assistant 2026.11 and newer use the **Marketplace** for community integrations. Existing HACS installations and custom repositories migrate automatically.

1. Open **Settings → Marketplace**.
2. If **Telekom Home Box Monitor** is in the catalog, open it. Until the repository is listed, use **Add from link** in the top-right menu and enter the [GitHub repository](https://github.com/pezso92/ha-telekom-home-box). Select **Add**, and choose **Integration** if asked for a type. Adding from a link requires connecting a GitHub account.
3. Open the repository page and select **Install**. If Home Assistant requests a restart, use the repair notification to restart it.
4. The setup flow normally opens after installation. If you closed it, go to **Settings → Devices & services → Add integration** and search for **Telekom Home Box Monitor**.
5. Enter the gateway's local address and web-interface credentials. The defaults are `192.168.1.1` and `admin`. Change them if your setup differs.

On Home Assistant versions before 2026.11, add the same GitHub repository under HACS **Custom repositories** as an **Integration**. Download it, restart Home Assistant, then follow steps 4–5.

<!-- ha-marketplace:exclude-end -->

Enable HTTPS only if the gateway supports it with a verifiable certificate.

## Manual installation

Copy `custom_components/telekom_home_box` into the `custom_components` folder of your Home Assistant configuration directory. Restart Home Assistant and follow steps 4–5 above to add the integration.

## Change connection settings

In **Devices & services**, open the Telekom Home Box Monitor menu and select **Reconfigure**. You can change the address, username, password and HTTPS setting. Leave the password blank to keep the current one. The integration checks that the connection still points to the same gateway.

## Signal quality and dashboards

Signal quality uses the thresholds reported by the gateway. A value at or beyond either threshold is critical, a value within 1 dB of a threshold is a warning, and other values are normal. This is an informational classification. No quality sensor is created without valid thresholds.

Add the [compact example card](docs/dashboard.yaml) as a manual card using the complete YAML. Its labels are Hungarian and it discovers enabled entities automatically. The gateway reports link state, which alone does not establish internet reachability.

To see device names, enable **Connected device details** on the integration's device page. It is disabled by default. The list includes active devices when activity is reported. Names and connection types depend on the firmware. The sensor does not expose separate IP or MAC address fields. Recognizable IP and MAC addresses in names are redacted, including common hyphenated and underscored IP forms. Detection is best effort and may also mask parts of names. Names are visible in current HA state, and the `devices` attribute is excluded from Recorder. Other HA users and integrations listening to state changes may access the current list.

The **WAN connection change** event entity can trigger automations. Event types `primary`, `backup` and `offline` identify the new state. Attributes contain the previous and new state. The first known reading after startup, a pause or an unknown state establishes a baseline without emitting an event. Router-reported state does not establish internet reachability.

## Using the router web interface

Some 5670 firmware versions allow only one session. A web login can interrupt a Home Assistant poll.

1. On the integration's device page, turn on **Pause router access**. Wait until the switch shows on.
2. Log in to the router web interface.
3. Log out of the router, then turn the pause switch off.

A manual pause survives a restart. If the gateway invalidates the HA session, access stays paused and a Repairs issue is raised. A busy gateway, login lock, or unconfirmed login or logout delays the next attempt for 10 minutes. Readings are retained if only logout was unconfirmed. The delay is cleared on restart. Pause manually before logging in, since the router may not expose an active session in advance.

## Troubleshooting

- If the integration is missing after installation, check the Marketplace **Installed** list and search under **Add integration**. If it is still missing, check **Settings → System → Logs** for `telekom_home_box` errors and check your Home Assistant version.
- Check the local gateway address and login details. Home Assistant must be able to reach the gateway.
- The 5670 allows only one login at a time. While you are logged in to its web interface, the sensors can be unavailable. Log out when you are done. Without a logout, the gateway ends the session after about 5 minutes.
- If the web interface reports that it is busy, wait a few seconds or temporarily disable the integration.
- After a failed login or temporary lock, avoid repeated quick attempts.
- If the problem persists, [open an issue](https://github.com/pezso92/ha-telekom-home-box/issues) with the model, firmware version and error message. Do not share passwords, serial numbers, MAC or IP addresses, or complete gateway responses.

## Privacy and operation

If an interface name contains a recognizable IP or MAC address, the integration first looks for another safe interface name. If none is available, or the fallback conflicts with another interface, it uses a numbered display name and identifier. The number may depend on the interface order returned by the gateway. Older registry entries containing addresses may remain in the Home Assistant entity registry.

The integration uses SHA-512 authentication and read-only requests, and attempts to log out after each poll. Home Assistant stores the credentials in its configuration storage. HTTP is unencrypted on the local network, so use a trusted network. The integration does not send data to external services and does not store the gateway's public IP address.

Primary WAN download and upload rates are averages calculated from total byte counters over two successful polls. At the default interval they cover about three minutes. A new baseline is required after a counter reset, reboot, pause, or WAN switch. These sensors do not measure mobile backup traffic.

The default update interval is 180 seconds. You can set it to 60–3600 seconds in the integration options. Every poll logs in once, so do not make it shorter than you need.

The integration includes its own icon. Local brand images are supported by Home Assistant 2026.3 and newer. See the [Home Assistant guide](https://contributors.home-assistant.io/blog/2026/02/24/brands-proxy-api/) for details.

### Optical signal trend

When enough readings are available, each optical interface gets a **signal degradation** problem sensor and a **signal drop** diagnostic sensor. The diagnostic sensor is disabled by default. The calculation compares the medians of the first and last three samples within the past 60 minutes. The median timestamps must be at least 15 minutes apart, and at least six samples are required. The problem sensor turns on at a 2 dB drop and turns off at a drop of 1 dB or less.

A pause, failed poll, reboot, down optical link or long sampling gap resets the calculation. Long update intervals may leave too few samples. The trend is advisory and can clear over time even if the lower signal level persists. A separate quality sensor uses the gateway's absolute thresholds.

### Optical signal trend

After enough readings, each optical interface gets a signal degradation problem sensor and a disabled-by-default diagnostic drop sensor. The calculation compares the medians of the first half and the last three samples in a 60-minute window, with at least 15 minutes between median timestamps. A 2 dB drop activates the warning and a drop of 1 dB or less clears it. The baseline is held during an alarm. After 24 hours it is reset to allow adaptation to a new level.

Updates within 30 seconds replace the previous sample. Short polling failures retain samples. A pause, reboot, down optical link or a gap longer than three update intervals plus 120 seconds resets the calculation. Intervals longer than 11 minutes may leave too few samples. Slow degradation can escape this trend check. The separate quality sensor uses absolute thresholds.

## Experimental system readings

When supported by the firmware, memory total, free and used are reported in KiB, with usage as a percentage. Used memory is total minus free. Depending on how the firmware accounts for cache, this estimate can be high. The 1-, 5- and 15-minute load averages are unitless. The 5- and 15-minute readings and CPU usage are disabled by default.

System readings depend on the 5670 V2 firmware. Temperature data, when available, is currently included only in the downloadable integration diagnostics. Names and status are filtered, and raw router responses are excluded. CPU and temperature readings still need verification on a physical device.

System readings are requested separately with a maximum 15-second timeout. If they do not respond, other sensor readings are preserved. Memory is native KiB, with MiB suggested for Home Assistant display.

When individual fallback reads are needed, values received before a timeout are retained. Diagnostics reports this as `partial`.

## Testing and development

The client has been tested with simulated XMO responses. The underlying Python client lists the Magyar Telekom 5670 with SHA-512 authentication. Optical field interpretation was also compared with [publicly shared sample data](https://github.com/hagyopatrik/ha-sagemcom-wan) from a real 5670 V2. Real-device testing on the 5670 and 5670 V2 is still needed, especially for the switch to mobile backup.

Use Python 3.13 with `homeassistant==2025.12.5` or Python 3.14 with `homeassistant==2026.12.3`, plus `sagemcom_api==1.7.0`, `pytest`, `pytest-asyncio` and `ruff`. Run `python -m pytest -q` and `ruff check custom_components tests`.

The integration uses [python-sagemcom-api](https://github.com/iMicknl/python-sagemcom-api). Optical field interpretation was informed by [sagemcom_fast_exporter](https://github.com/hairyhenderson/sagemcom_fast_exporter). Licensed under the [MIT License](LICENSE).
