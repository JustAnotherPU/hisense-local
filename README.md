<div align="center">

<img src="docs/media/dashboard.gif" alt="A washer dashboard in a tiled laundry room. It goes from Ready to Running with 37 minutes left, then to Done with 0.84 kWh and 62 L, then opens the Care tab" width="720">

<sub>The author's own washer dashboard, a separate card that is not part of this repository. Sample data in a test page; nothing on the real machine moved.</sub>

# hisense-local

**A Hisense washing machine in Home Assistant, without the vendor cloud.**<br>
The washer's Wi-Fi module logs in to an add-on on your network instead of the internet.

[![Home Assistant add-on](https://img.shields.io/badge/Home%20Assistant-add--on-41BDF5)](#install)
[![amd64 and aarch64](https://img.shields.io/badge/arch-amd64%20%7C%20aarch64-555555)](#install)
[![MQTT](https://img.shields.io/badge/bridge-MQTT-660066)](#requirements)
[![Tested on WF5I1045BWQ](https://img.shields.io/badge/tested%20on-WF5I1045BWQ-0B7A75)](#tested-on)
[![MIT licence](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

[Quick start](#quick-start-for-the-wf5i1045bwq) · [Install](#install) · [Known limits](#known-limits) · [Guide](docs/GUIDE.md) · [Capture guide](docs/capture-guide.md) · [Changelog](CHANGELOG.md) · [Write-up](https://everythingpatched.com/posts/hisense-local/)

</div>

> [!IMPORTANT]
> hisense-local is free and not for commercial use. Please don't sell it, charge for installing it, or bundle it in a paid product.

hisense-local runs a Hisense washing machine without the vendor cloud. The add-on replays a login recorded once from the real cloud, reads the machine's status and exposes it over MQTT. It needs no cloud account at run time and does not touch the washer's firmware. From the first capture to replayed commands: [the full write-up on Everything Patched](https://everythingpatched.com/posts/hisense-local/).

Supported models: WF5I1045BWQ only, so far. Does my model work? If you try another one, report
the result with the [model report form](.github/ISSUE_TEMPLATE/model-report.yml).

## Features

| Area | What you get |
| --- | --- |
| Settings | Program, temperature, spin, delay, options, child lock, drum light |
| Buttons | Start, pause, resume and stop |
| Status | Time left and State (`ready`, `running`, `stopped`, `done`, `off`), cycle energy and water |
| History | Each finished cycle saved with its kWh and water, a `cycle_done` event, a drum clean reminder |
| Start gate | Quiet hours and an inhibit topic hold back remote starts |
| Learn mode | Records each command you send from the phone app, so local control builds up as you use the machine |
| Panel | A page inside Home Assistant (Ingress): washer link, known commands, a learn / local switch, checks, cycle history |
| Offline | No cloud account at run time; the washer stays cut off from the internet |

The add-on cannot build new commands: it replays, byte for byte, frames the real cloud sent. Details: [how it works](docs/GUIDE.md#how-it-works), [entities](docs/GUIDE.md#entities).

## Dashboard

These pictures come from the author's Home Assistant dashboard. It is a custom card that runs on the entities this add-on creates, and it is not in this repository. The screenshots were taken in a test page with sample data, so the cycles and numbers are made up.

<p align="center"><img src="docs/media/dashboard-programs.jpg" alt="Ready screen: the washer in the middle, a dial of program photos above it, a grid of 18 programs and the options on the right, temperature and spin at the bottom" width="720"><br>
<sub>Ready: pick a program, options, temperature and spin, then Start.</sub></p>

<p align="center"><img src="docs/media/dashboard-history.jpg" alt="Done screen: 3 h 31, 0.84 kWh and 62 L on the left, weekly kWh bars and a list of past cycles on the right" width="720"><br>
<sub>Done: the cycle's time, energy and water, weekly totals and past cycles.</sub></p>

<p align="center"><img src="docs/media/dashboard-phone.jpg" alt="Three phone screens: a running cycle with 37 minutes left, a finished cycle, and the history list" width="720"><br>
<sub>On a phone: running, done and history.</sub></p>

## Requirements

Everything runs inside Home Assistant: this add-on and an MQTT broker. No other server, VM or
container is needed.

- Home Assistant OS or Supervised.
- An MQTT broker. With the Mosquitto add-on, leave the MQTT options as they are: the add-on gets
  its login from Home Assistant.
- One rule on your router, set once: it sends the washer's outgoing TLS connection to the add-on
  and blocks the washer from the internet. Home Assistant cannot do this part. See
  [step 1 of the capture guide](docs/capture-guide.md#1-redirect-the-washers-tls-connection-to-the-add-on).
- For the one-time capture: your vendor account and the vendor phone app. A computer with Python
  makes the capture faster but is optional ([capture guide](docs/capture-guide.md#3-set-each-setting-once)).

## Install

[![Add the repository to Home Assistant](https://my.home-assistant.io/badges/supervisor_add_addon_repository.svg)](https://my.home-assistant.io/redirect/supervisor_add_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FJustAnotherPU%2Fhisense-local-ha)

1. Click the button above, or in Home Assistant open Settings > Add-ons > Add-on store, open the
   menu, choose Repositories and add `https://github.com/JustAnotherPU/hisense-local-ha`.
2. Install "Hisense Local". The image is prebuilt for amd64 and aarch64, so this takes seconds.
3. Set the options, put a session in place ([Sessions](docs/GUIDE.md#sessions)), then start it.

To install by hand instead: [guide](docs/GUIDE.md#install-by-hand).

## Quick start for the WF5I1045BWQ

This model has been tested, and the add-on ships its status readings, so you can skip the
calibration and the learning wash. You need Home Assistant with an MQTT broker, a router that can
redirect one connection, and your vendor account for a single capture.

1. Install the add-on (see [Install](#install)). Set `model` to `WF5I1045BWQ`. With the Mosquitto
   add-on, leave the MQTT options empty; with another broker, fill them in.
2. On the router, send the washer's TLS connection to the add-on and set `peer_ip`
   ([capture guide, step 1](docs/capture-guide.md#1-redirect-the-washers-tls-connection-to-the-add-on)).
3. Record a session once, drum empty: with the driver script and `--with-cycle`, or with the
   vendor app and Home Assistant alone
   ([capture guide, steps 2 to 4](docs/capture-guide.md#2-arm-the-capture)).
4. Block the washer from the internet and keep the redirect.
5. Restart the add-on. Program, time left and state show up as soon as the washer connects.

Step 3 has seen the least real use. The capture code has only run against a stand-in cloud, and
the test washer's session was recorded with an earlier tool (see [limits](docs/limits.md#other)).
If a step fails, open an issue with the add-on log. Logs never contain keys or the washer id.

On another model, run a [calibration](docs/GUIDE.md#calibration) first; [learn mode](docs/GUIDE.md#learn-mode) needs it too.

## Settings

| Option | Default | Meaning |
|---|---|---|
| `mqtt_url` | `mqtt://core-mosquitto:1883` | Broker URL; `mqtts://` for TLS |
| `mqtt_user`, `mqtt_password` | empty | Broker login. Leave empty with the Mosquitto add-on: the add-on asks Home Assistant for it |
| `peer_ip` | empty | Accept the washer link only from this address (the router's, when it masquerades) |
| `model` | `other` | `WF5I1045BWQ` uses the built-in status readings when no calibration has run |
| `discovery` | `device` | `device` (Home Assistant 2024.11+) or `per_entity` |
| `active_session` | empty | Session to replay, by id or its first characters; empty uses the active one |
| `capture_date` | empty | `YYYY-MM-DD`: arms a capture for that day only |
| `cloud_addr` | empty | IP address of the vendor cloud, used only by a capture |
| `calibrate` | `false` | Run a calibration instead of serving, then stop |
| `calibrate_cycle` | `false` | Include a short start/pause/resume/stop in the calibration |
| `learn_mode` | `false` | Relay each login to the cloud and record the commands sent from the phone app |
| `drum_clean_every` | `30` | Finished cycles before Drum clean due turns on; `0` turns the reminder off |
| `quiet_hours` | empty | `HH:MM-HH:MM`, e.g. `22:00-07:00`: start and resume are refused inside it; empty turns it off |

## Cycles, reminder and start gate

All of this is new in 0.3.0 and has only run in the tests so far ([TESTED.md](docs/TESTED.md)).

- **Cycle history.** When the State goes from `running` to `done` while the add-on watches, the
  cycle is saved in `/data/cycles.json` (newest 500): start, end, duration, program, temperature,
  spin, and the kWh and water the washer reports at the end. The Last cycle sensor shows the end
  time with the rest as attributes (topic `hisense_local/last_cycle`), and the panel lists the last
  50. If the add-on started or the washer logged in again mid-cycle, start and duration stay empty.
  A cycle whose end screen is first seen after a new login is neither saved nor announced.
- **Done event.** An event entity, Cycle done, with the event type `cycle_done`, on the
  non-retained topic `hisense_local/event/cycle_done`. The payload carries `program`,
  `duration_min`, `kwh`, `water_l` and `end`. It never fires on the first status after a restart or
  a new login. The history entities depend on the add-on only, so they stay available while the
  washer sleeps; an add-on restart still makes them unavailable for a moment, so automations should
  ignore changes coming from `unavailable`.
- **Drum clean reminder.** Cycles since drum clean counts the finished cycles after the last one
  on the Drum clean program; Drum clean due turns on at `drum_clean_every`. Counting starts with
  the first cycle the add-on records.
- **Start gate.** Start and resume sent through the add-on are refused inside `quiet_hours`, or
  while `hisense_local/inhibit` holds `on` (retained is fine; `off` or an empty payload clears it).
  Stop and pause always go through. A refusal shows on `hisense_local/result` as
  `refused quiet hours` or `refused inhibit`. Quiet hours use the `TZ` the Supervisor gives the
  add-on; without a usable zone they are off and the log says so. A delayed start is judged at the
  moment it would begin, using the delay last acknowledged through the add-on since the washer's
  last login. That value is not read back from the washer (its effect is unconfirmed, see
  [limits](docs/limits.md#accepted-effect-not-confirmed)), and a delay set on the washer itself is
  unknown, so the start is then judged as immediate. Starts pressed on
  the washer itself, or sent from the phone app in learn mode, never pass through the add-on and
  cannot be held back.
- **Checks.** The panel, and `api/checks` behind it, show the MQTT link, the washer login and its
  time, the age of the last status, the session, the recorded commands, the model readings and
  the start gate. The add-on cannot see the router redirect; a recent login and a fresh status are
  the sign that it still works. In learn mode the login goes to the cloud, so Washer reads not
  logged in; only the status age means something there.

The add-on publishes only port 4444/tcp, for the washer link. Its panel opens inside Home Assistant through Ingress.

> [!WARNING]
> Whoever holds a session file can drive your washer from your network, so keep any copy private
> and outside this repository. More in the [security notes](docs/GUIDE.md#security-notes).

## Tested on

| | |
| --- | --- |
| Washer | One Hisense WF5I1045BWQ |
| Router | A UDM Pro Max, with `tools/unifi-redirect.sh` |
| Session | Recorded with an earlier tool and imported |

## Known limits

- One model checked. Other models may use the same module, but none has been tried.
- Only recorded values can be sent.
- With the cloud cut off, the washer gets no firmware updates. An update could end local control, so keep it off the internet.
- The washer's clock shows the capture date. Relative delay start is not affected.
- The washer switches itself off when idle, and only its power button brings it back.
- After a finished cycle, open the door or switch it off and on before the next remote start.
- Learn mode cannot name pause and resume. Record them with a capture and `--with-cycle`.

Every limit, and what was verified on the machine: [docs/limits.md](docs/limits.md). Tests and tools: [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Licence

MIT, see [LICENSE](LICENSE).

The code stays under the MIT licence. Keeping it free and non-commercial is the author's wish, separate from the licence.

This project is not affiliated with or endorsed by Hisense; names are trademarks of their owners.
