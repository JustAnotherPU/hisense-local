# Development

Back to the [README](../README.md). How the add-on works is in the [guide](GUIDE.md).

## Tests

From the root of the repository:

```sh
python3 -m unittest
```

Standard library only: no network, no broker. A fake washer client logs in over TLS on localhost
(skipped if `openssl` is missing), and a fake cloud covers the capture relay. CI runs the tests and
`tools/check_clean.sh`.

## Tools

| Script | What it does |
| --- | --- |
| `tools/check_clean.sh` | Fails on secret-shaped strings in the tree and its history |
| `tools/pack_addon.sh` | Writes `dist/hisense_local.tar.gz` for an install by hand ([guide](GUIDE.md#install-by-hand)) |
| `tools/capture_drive.py` | Drives a capture session ([capture guide](capture-guide.md)) |
| `tools/unifi-redirect.sh` | Sets up the washer redirect on a UniFi gateway and keeps it across reboots |

## Layout

| Path | What it holds |
| --- | --- |
| `addon/` | The add-on: `config.yaml`, `Dockerfile`, `run.sh`, `translations/` |
| `addon/hisense_local/` | The Python package: `gateway.py` (TLS endpoint), `wire.py` (line protocol and status block), `session.py`, `bridge.py` (MQTT), `calibrate.py`, `capture.py`, `learn.py`, `web.py` (Ingress panel) |
| `tests/` | The test suite, with `fakes.py` |
| `docs/` | Capture guide, limits, this file and the guide |
