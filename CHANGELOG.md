# Changelog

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
