# Changelog

## 0.1.12

- Add primary WAN download and upload rate sensors. Rates are averages between successful counter samples and cover the primary WAN only. Daily counters are used when totals are unavailable.
- Add WAN transition events for router-reported primary, mobile backup and offline states. Brief transitions between polls may be missed.
- Add advisory optical signal degradation monitoring with a rolling median baseline, hysteresis and tolerance for short polling failures. Slow degradation can escape the trend check; the absolute quality sensor remains available when thresholds are reported.
- Add Hungarian and English documentation and regression tests.

These features have not yet been verified on a physical 5670 V2. Router-reported WAN state does not establish internet reachability.

## 0.1.11

- Redact recognizable IP and MAC addresses from interface names and entity identifiers.
- Prefer safe interface names and prevent fallback names from taking another port's identifier. Use numbered names when no unambiguous safe name is available.
- Preserve successful individual system readings when a later fallback request times out or loses its connection. Report partial reads in diagnostics.

Numbered interface identifiers can depend on gateway order. Existing registry entries containing addresses may remain. Physical 5670 V2 behavior remains unverified.

## 0.1.10

- Add experimental memory total, free, used and usage percentage sensors and unitless 1/5/15-minute load averages.
- Keep CPU usage and 5/15-minute load averages disabled by default. Include filtered temperature information in diagnostics only.
- Isolate system reads with a bounded timeout to preserve core readings when optional paths fail.
- Improve temperature diagnostics, suggest MiB for memory display, and fix MAC redaction order.

System readings have not yet been verified on a physical 5670 V2. CPU and temperature support remain unconfirmed.

## 0.1.9

- Mask recognizable IP and MAC addresses embedded in connected-device labels, including address-shaped runs with adjacent numbers.
- Add regression tests for hostname formats and document the limits of best-effort redaction.

## 0.1.8

- Add an opt-in connected device details sensor with active host names and connection types when reported.
- Redact recognizable MAC addresses in display names and exclude the device list from Recorder.
- Add a compact Hungarian dashboard with optical quality and link state, Wi-Fi, Ethernet and traffic.
- Show paused and unavailable states in the dashboard and recognize English and Hungarian channel labels.

The device details sensor is disabled by default. Host names and connection types still need verification on a real 5670. The dashboard is an optional manual card.

## 0.1.7

- Add a persistent switch to pause router access before opening the web interface.
- Avoid automatic re-login or logout after a session is rejected. Show a Home Assistant repair notice when access needs to be resumed.
- Retry temporary session limits and uncertain login or logout after a cooldown. Keep successful readings after an unconfirmed logout.
- Distinguish unreachable routers from uncertain logins and clear expired cooldown notices.
- Add a Reconfigure flow for connection settings, with gateway identity verification and optional password retention.
- Update device registry access for current Home Assistant versions and improve Hungarian and English guidance.

Automated tests, HACS and hassfest validation cover Home Assistant 2025.12.5 and 2026.12.3. Single-session behavior and pause/resume still need real-router verification. Firmware may evict a web session on login, so pause access before opening the router UI.

## 0.1.6

- Add a WAN interface status sensor based on IP_DATA and IP_BACKUP. Unknown states remain unavailable.
- Add total and daily received and sent Internet traffic counters when reported by the gateway.
- Add an optional laser bias current diagnostic sensor, disabled by default.
- Document the single-session limit and polling considerations. WAN interface status does not verify Internet reachability.

Real-device testing of mobile backup transitions and laser current units is still welcome.

## 0.1.5

- Attempt to release the gateway session after interrupted or timed-out polls.
- Give logout its own five-second deadline so a late successful read can finish cleanup.
- Skip logout when login fails.

Real-device testing on the F@ST 5670 and 5670 V2 is still welcome.

## 0.1.4

- Keep available sensor data when optional router reads fail.
- Update the host and credentials when the same router is configured at a new address.
- Fix diagnostics before the first successful refresh and keep firmware information up to date.
- Prevent gateway connection errors from logging router addresses through the dependency's retry logger.
- Bound logout time and respect the refresh timeout when a router stops responding.

Real-device testing on the F@ST 5670 and 5670 V2 is still welcome.
