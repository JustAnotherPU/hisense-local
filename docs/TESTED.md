# What was tested, and where

Back to the [README](../README.md). "Offline" means the unit tests (`python3 -m unittest`), with
status frames built byte for byte in the WF5I1045BWQ layout and passed through the real frame
decoder. "Live" means on the test washer.

## 0.3.4

| Feature | Offline | Live |
| --- | --- | --- |
| Every program's ready value is named | `tests/test_app.py`: the WF5I1045BWQ profile names 71, 111, 119 and 127 ready | All 18 programs selected in turn from Home Assistant, nothing started: State read ready for 17 with 0.3.4's first build, the 18th (Baby care) logged 119, now named |
| Unnamed State value logged once per program | `tests/test_bridge.py` | Logged `State byte 119 has no name yet (program Baby care)` |

## 0.3.3

| Feature | Offline | Live |
| --- | --- | --- |
| MQTT login from Home Assistant when none is set | `tests/test_app.py`: default broker with no login asks Home Assistant, a set login is kept, another broker never gets it, no answer stays without a login, no token sends no request | Not tested: the test install uses its own broker, so the Mosquitto add-on path never runs there. The add-on started and connected with its own login |

## 0.3.2

| Feature | Offline | Live |
| --- | --- | --- |
| Off only after 200 s of silence following an unanswered command | `tests/test_bridge.py`: a heartbeat after the unanswered command keeps the washer on, silence turns it off, a new login clears it; `tests/test_gateway.py`: a heartbeat reaches the bridge | After the update the washer logged in and settings changes were acked. A late ack was not reproduced on purpose. The 180 s heartbeat period comes from the login reply, it was not timed |

## 0.3.1

| Feature | Offline | Live |
| --- | --- | --- |
| State byte 71 (Refresh selected) reads ready | `tests/test_app.py`: a calibrated State byte gets the profile's extra names, the calibration wins on its own values, a State byte at another offset is left alone | With Refresh selected the washer sent 71 (from the new log line); after the update State read ready |
| Unnamed State value logged once | `tests/test_bridge.py` | Logged `State byte 71 has no name yet (program Refresh)` |

## 0.3.0

Everything new in 0.3.0 is offline only. The live check is pending on the next real wash.

| Feature | Offline | Live |
| --- | --- | --- |
| Version: code, `config.yaml` and changelog agree | `tests/test_version.py` | Not needed |
| Cycle history in `/data/cycles.json` | `tests/test_cycles.py`: record on the running to done edge, washer's end values, fallback to the last values seen running, start unknown when joined mid-cycle, stopped cycle not saved, cap of 500, unreadable file never overwritten, a failing store never breaks the status path | Pending |
| Cycle done event | `tests/test_cycles.py`: fired once, not retained, never on the first status after a restart or a new login, a start seen before a new login is dropped, an unreadable frame between running and done keeps the edge | Pending |
| Relayed login resets the edge (learn mode) | `tests/test_capture.py` | Pending |
| Drum clean reminder | `tests/test_cycles.py`: count from the saved history, reset by a Drum clean cycle, entities only when on | Pending |
| Start gate | `tests/test_gate.py`: quiet hours across midnight and in a local zone, delayed start judged when it would begin, inhibit (retained accepted, unknown payload ignored), stop and pause never gated, no or unknown `TZ` leaves starts open | Pending |
| Checks and panel history | `tests/test_checks.py`: fields, `api/checks` and `api/cycles` over HTTP, a failing read answers 500; panel rendered once in a headless browser with made-up data | Pending |

Assumptions the live check should confirm:

- The end screen reads as `done` (State running with no time left) right after the last running
  status, with nothing else in between that reads as a State.
- The kWh and water bytes hold the cycle's totals on the end screen.
- The Supervisor passes `TZ`, and the image has the zone data for it. If not, the log says
  quiet hours are off.
- Home Assistant accepts the event entity through device discovery.
- A delay start sent through the add-on really delays the cycle (listed as unconfirmed in
  [limits](limits.md#accepted-effect-not-confirmed)); the gate assumes it does.

## Earlier releases

What was checked on the machine for earlier releases is in [limits](limits.md#verified-on-the-machine).
The cycle energy and water sensors (0.1.8.1) were read on a real wash.
