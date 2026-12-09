# Changelog

## 0.3.4

- The washer reports a different ready value depending on the program selected, so State showed
  unknown with Rinse + spin (111) or Baby care (119) selected. All 18 programs were selected in
  turn on the test washer: 71 (Refresh), 111, 119 and 127 (the other 15) are now all ready.
- An unnamed State value is logged once per program instead of once overall, so each program's
  value can be read from the log.

## 0.3.3

- With the Mosquitto add-on, the MQTT options can stay empty: when no login is set and the broker
  is the default `core-mosquitto`, the add-on asks Home Assistant for the broker's login, like other
  add-ons do. A login you set, or another broker, is used as before and never gets this login.
- README: the install button pointed at the repository's old name. The requirements now say what
  runs in Home Assistant (everything but one router rule), and the capture guide shows how to
  label each change from Home Assistant's Developer tools, without a computer.

## 0.3.2

- An unanswered command no longer shows the washer off right away. The washer sometimes acks
  about two minutes late while it is on, so State said off for that long. Now State goes to off
  only when nothing at all (heartbeat, late ack, status) came from the washer for 200 s after the
  unanswered command. Its module sends a heartbeat every 180 s while the washer is on, and stops
  when the washer switches itself off.

## 0.3.1

- The WF5I1045BWQ washer reports State byte 71 when Refresh is selected and idle. It is now named
  ready. Before, State showed unknown on Refresh and a dashboard could not offer Start.
- Calibrated installs get it too: the built-in profile now names State values a calibration never
  met (it never selects Refresh), and the calibration still wins for every value it did see.
- A State value with no name is logged once (`State byte N has no name yet (program P)`), so the
  next unnamed one can be read from the log.

## 0.3.0 (unreleased)

- Cycle history. Each finished cycle (State going from running to done while the add-on watches)
  is saved in `/data/cycles.json`, newest 500 kept: start, end, duration, program, temperature,
  spin, and the washer's own kWh and water. A file that cannot be read is never overwritten. The
  last cycle is a sensor with the rest as attributes, and the panel shows a history table.
- A `cycle_done` event entity, fired once per finished cycle on a non-retained topic. Never on the
  first status after a restart or a new login, so a washer already on the end screen does not
  fire it again.
- Drum clean reminder: `drum_clean_every` (default 30, 0 turns it off) adds Cycles since drum
  clean and Drum clean due.
- Start gate: `quiet_hours` and the `hisense_local/inhibit` topic hold back start and resume sent
  through the add-on. Stop and pause always go through. Refusals show on `hisense_local/result`.
- Checks on the panel and at `api/checks`: MQTT, washer login, age of the last status, session,
  recorded commands, model readings and the start gate.
- Fix: in learn mode a relayed login now counts as a new link for the cycle tracking.
- The version the add-on reports (log line, MQTT discovery origin) matches the add-on version
  again; a test keeps the two equal.

## 0.2.1 (unreleased)

- Learn mode names program changes, even though temperature, spin and options move with them.
- Learn mode names Start and Stop when the State goes from ready to running or from running to
  stopped. Pause and resume change nothing in the status, so they stay unnamed.

## 0.2.0 (unreleased)

- Learn mode. With `learn_mode` on, the add-on relays each login to the cloud and records the
  commands you send from the phone app, naming each one by the setting it changes: the program,
  temperature, spin or an option. Local control builds up as you use the machine, with no capture
  run needed. The session with the most commands becomes the active one; a smaller one does not
  replace it.
- A panel inside Home Assistant, through Ingress. It shows whether the washer is connected, how
  many commands are known, and a button to switch between learning and local control.

## 0.1.8.1 (unreleased)

- Two new sensors on the WF5I1045BWQ, Cycle energy (kWh) and Cycle water (L), read from the
  washer's status block. They count the current cycle and read unknown while the washer reports
  no value.
- A status offset can add up several bytes with `{"sum": [[offset, factor], ...]}`, for a value
  split over litres and centilitres.

## 0.1.8 (unreleased)

- Prebuilt images for amd64 and aarch64 on GitHub's container registry, so installing no longer
  builds on the Home Assistant machine.
- README: a button that adds the repository to Home Assistant in one click.

## 0.1.7 (unreleased)

- New `model` option. With `WF5I1045BWQ` and no calibration, the add-on uses the readings settled
  on the tested machine, so the status sensors appear right after the first capture.
- `tools/unifi-redirect.sh` sets up the redirect on a UniFi gateway and keeps it across reboots.
  Every iptables call waits for the lock, since UniFi rewrites its own rules at the same time.
  `ensure` reinstalls the redirect only when a firmware update has removed it, for use from a
  scheduler on another machine.
- README: a quick start for the WF5I1045BWQ.
- A State value that no cycle has named reads as unknown instead of a raw number.

## 0.1.6 (unreleased)

- The State sensor reads "done" on the end screen, where the washer keeps reporting its running
  value with no time left, and "off" once a command goes unanswered. The next status frame clears
  "off".

## 0.1.5 (unreleased)

- The time-left byte now settles when its copies count down together, which is how this washer
  reports it. A drop only counts while a state candidate reads "running".
- When more than one state byte reads "running" for the whole cycle, the add-on keeps the one that
  names the most states once a minute is left.

## 0.1.4 (unreleased)

- Calibration keeps the readings it could not settle as candidates. During the next wash the add-on
  picks the time-left copy that counts down and the state byte that reads "running", saves them,
  and adds the State sensor.

## 0.1.3 (unreleased)

- A first capture becomes the active session by itself, but only when its login is complete.
- `active_session` accepts the first characters of an id, as shown in the log.
- A first capture needs `peer_ip`, and a login with no washer id is refused before it can use the
  day's capture.

## 0.1.2 (unreleased)

- First capture works with no session in place, so a new user can record one from scratch.
- Calibration runs once per switch-on. Leaving `calibrate` on no longer steps the washer again
  after a reboot.
- The gateway closes the link on any bad frame instead of failing, and session files are checked
  before use.
- Capture refuses cloud frames with repeated keys and accepts only an IP as `cloud_addr`.
- Only plain property names become entities; a damaged offsets file no longer stops start-up.
- A cycle during calibration starts only when all its frames are recorded, and an unanswered stop
  is sent again.

## 0.1.1 (unreleased)

- Calibration reads program ids above 20, which the washer stores as a dial position.
- Calibration still finds a setting's position when the washer keeps or clamps a value
  (temperature 1, 90 °C on a 60 °C program).
- Calibration keeps a provisional time-left reading when no cycle was run; `calibrate_cycle`
  settles it.

## 0.1.0 (unreleased)

- Local gateway: login replay, heartbeat, status decoding, command replay with acknowledgement.
- MQTT bridge with Home Assistant discovery built from the recorded frames.
- Session import from capture files, guarded capture mode, calibration tool.
- Home Assistant add-on packaging.
