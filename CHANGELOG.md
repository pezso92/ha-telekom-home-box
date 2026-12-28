# Changelog

## 0.1.4

- Keep available sensor data when optional router reads fail.
- Update the host and credentials when the same router is configured at a new address.
- Fix diagnostics before the first successful refresh and keep firmware information up to date.
- Prevent gateway connection errors from logging router addresses through the dependency's retry logger.
- Bound logout time and respect the refresh timeout when a router stops responding.

Real-device testing on the F@ST 5670 and 5670 V2 is still welcome.
