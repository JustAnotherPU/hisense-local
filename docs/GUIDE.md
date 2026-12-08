# hisense-local guide

The full reference for the add-on. The short version is in the [README](../README.md). Router setup and recording a session: [capture guide](capture-guide.md). What was verified: [limits](limits.md).

- [How it works](#how-it-works)
- [Install by hand](#install-by-hand)
- [Sessions](#sessions)
- [Calibration](#calibration)
- [Entities](#entities)
- [Security notes](#security-notes)

## How it works

The Wi-Fi module keeps one TLS connection open to the vendor's server and talks in short JSON
lines. A router rule sends that connection to the add-on. The module accepts a self-signed
certificate and does not check that the login replies are fresh, so the add-on answers with replies
recorded during a capture. Status messages carry the machine's serial frame, which the add-on
decodes.

Commands are signed with a secret this project does not know, so the add-on cannot build new
ones. For each setting it replays, byte for byte, a frame the real cloud sent during the capture.
The same value always gives the same frame, so one recording per value is enough.

## Install by hand

To install by hand instead, run `tools/pack_addon.sh`, which writes `dist/hisense_local.tar.gz`,
and unpack it into the `/addons` folder of Home Assistant (`/addons/hisense_local/`). Then use
Check for updates in the add-on store menu and install "Hisense Local". Do not keep two copies with
the same slug.

## Sessions

A session is the washer id, three recorded login replies and the labelled command frames. Session
files live in the add-on's `/data/sessions/` with mode 0600. Whoever holds one can drive your washer
from your network, so keep any copy private and outside this repository.

### Import

If you already hold capture files (`login.json`, `commands.json`, `library.json`), build a session
file on your computer, from the root of this repository:

```sh
PYTHONPATH=addon python3 -m hisense_local import-session --login login.json \
    --commands commands.json --library library.json --out session.json
```

Copy `session.json` to `/share/hisense_local/import/`. At start the add-on moves it into `/data`,
makes it active if none is, and deletes the shared copy, since other add-ons can read `/share`.

### Capture

A capture lets one washer login through to the real cloud and records it, with one frame per
setting. The steps are in the [capture guide](capture-guide.md). A first capture, with no
session yet, needs `peer_ip`.

### Learn mode

Turn on `learn_mode` and set up the same redirect as for a capture. The add-on passes every login
through to the cloud, so the phone app keeps working, and records each command you send, naming it
by the setting it changes. Use the machine as usual for a wash or two; the panel shows how many
commands it has learned. When enough are known, turn `learn_mode` off and the add-on serves them
locally.

A command that changes several settings at once is left unnamed instead of guessed. A program
change is the exception: it is named as the program, because temperature, spin and options then
move to that program's defaults. A command that changes no setting is named Start when the State
goes from ready to running, and Stop when it goes from running to stopped.

Pause and resume change nothing in the status, so learn mode cannot name them. Record them with a
capture and `--with-cycle`. A Stop that switches the washer off can also stay unnamed, because no
status follows it. Learn mode needs the model profile or a calibration to read which setting moved,
and a settled State reading to name Start and Stop.

## Calibration

Skip this section on a WF5I1045BWQ with `model` set: its readings are built in. A calibration
still runs on that model if you turn it on, and its result then replaces the built-in one.

Turn `calibrate` on and start the add-on with the washer on, panel on, drum empty, door closed. It
steps through programs, temperatures, spin speeds, delay values and options, compares the status
returned with each acknowledgement, and writes `/data/status_offsets.json` and a full report in
`/share/hisense_local/calibration.json`. At the end it puts program, child lock and drum light back
to the values it read at the start. If it could not find a value's position, it sets Eco 40-60 and
child lock off instead. Turn `calibrate` off and restart.

With `calibrate_cycle` it also runs start, pause, resume and stop on the quick program and records
every status, which narrows down the state reading. The short test cycle is too brief for the
minute counter to move, so the time-left and state readings are settled during the first real wash
afterwards: the add-on watches which copy counts down, saves the result and adds the State sensor.
See [limits](limits.md#status-readings).

To decode every status frame found as hex in a capture log, offline:

```sh
PYTHONPATH=addon python3 -m hisense_local selfcheck --decode FILE --expect 239
```

## Entities

All entities belong to one device. Controls are offered only for values that have a recorded frame,
and are available only while both the add-on and the washer link are up.

- Selects: program (18 dial positions), temperature, spin, delay start (0 to 24 h).
- Switches: any option recorded both on and off, plus child lock and drum light. Which options
  the test machine accepts is in [limits](limits.md).
- Buttons: start, pause, resume, stop (recorded with `--with-cycle`).
- Sensors: time left in minutes and State, which reads `ready`, `running`, `stopped`, `done` (end
  screen) or `off` (the washer stopped answering). They come from the built-in readings or a
  calibration. Cycle energy and Cycle water (WF5I1045BWQ readings). Last cycle (a timestamp with
  the cycle's details as attributes, on `hisense_local/last_cycle`). Cycles since drum clean and
  the binary sensor Drum clean due, when `drum_clean_every` is above 0. Diagnostics: last command
  result, recorded frames, session, mode.
- Event: Cycle done, type `cycle_done`, on the non-retained topic `hisense_local/event/cycle_done`.

Commands go to `hisense_local/set/<property>`. Each result is published on `hisense_local/result`:
`ok`, `refused err=N`, `no ack`, `not captured`, `not offered`, `washer offline`, `logging in` or
`capture running`, `refused quiet hours` or `refused inhibit`. Retained messages on command
topics are ignored, so a stale message on the broker can never start the machine. The one topic
that accepts a retained message is `hisense_local/inhibit` (`on` / `off`): it can only hold starts
back. See [the README](../README.md#cycles-reminder-and-start-gate).

## Security notes

- Nothing is answered before a login with the recorded washer id. Wrong id, no login within 15 s,
  a line over 4 KB, or more than four connections waiting for login: the connection is closed.
- Local mode never opens an outbound connection. The capture code is loaded only when a capture is
  configured.
- Logs hold frame ids, lengths, sequence numbers, error codes and a short session id. They never
  hold tokens, keys, the washer id or command blobs.
- `tools/check_clean.sh` fails on secret-shaped strings in the tree and its history.
