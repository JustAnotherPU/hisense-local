"""MQTT side: Home Assistant discovery, one state topic, command routing.

The MQTT client runs in its own thread; commands are handed to the asyncio
loop with run_coroutine_threadsafe. Retained messages on command topics are
dropped, so a stale message on the broker can never start the washer.
"""
import asyncio
import datetime
import json
import logging
import re
import time

from . import catalog, wire
from . import cycles as cyclelib
from . import gate as gatelib

log = logging.getLogger("bridge")
# An unanswered command shows the washer off only after this long with no frame at all: it can
# ack ~2 min late while on (seen 09/12/2026), and when it really switches off its module stops
# the heartbeat it sends every 180 s (hb in the login reply).
ASLEEP_AFTER = 200.0

BASE = "hisense_local"
DEVICE_ID = "hisense_local"
VERSION = "0.3.4"  # keep equal to addon/config.yaml (tests/test_version.py)
# property and field names end up in MQTT topics and Home Assistant templates
NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def controls(labels):
    """Group recorded labels into the controls they allow: {prop: set(values)}."""
    out = {}
    for label in labels:
        prop, _, value = label.partition("=")
        if NAME.fullmatch(prop) and value.lstrip("-").isdigit():
            out.setdefault(prop, set()).add(int(value))
    return out


class Bridge:
    def __init__(self, client, loop, gateway, *, offsets=None, per_entity=False,
                 mode="local", capture=None, learner=None, save_offsets=None,
                 cycles=None, drum_clean_every=0, clock=time.time, gate=None, model=""):
        self.client = client
        self.loop = loop
        self.gateway = gateway
        self.offsets = dict(catalog.STATUS_OFFSETS, **(offsets or {}))
        self.per_entity = per_entity
        self.mode = mode
        self.capture = capture
        self.learner, self.save_offsets = learner, save_offsets
        self.values = None  # last decoded status
        self.acked = {}  # prop -> value, from acknowledged commands
        self.last_result = None
        self.no_ack_at = None  # clock of an unanswered command not yet followed by any washer frame
        self.cycles = cycles if cycles is not None else cyclelib.Store()
        self.drum_clean_every, self.clock = drum_clean_every, clock
        self.gate = gate if gate is not None else gatelib.Gate(zone=None)
        self.model, self.last_login, self.last_frame = model, None, None
        self.unnamed_status = set()  # (State byte, program) pairs already logged as unnamed
        self.prev_status = None  # State of the last readable frame on this link; None after a (re)login
        self.cycle = None  # the cycle seen running: start, settings, last energy and water
        self.available = controls(gateway.session.labels if gateway.session else ())
        self.selects, self.switches, self.buttons = self._plan()
        self.offered = {f"{p}={v}" for p, (_, names) in self.selects.items() for v in names}
        self.offered |= {f"{p}={v}" for p in self.switches for v in (0, 1)}
        self.offered |= {f"{p}={v}" for p, v in self.buttons.values()}

    # -- what to expose ------------------------------------------------------------
    def _plan(self):
        selects = {}
        for prop, (key, names) in catalog.SELECTS.items():
            values = sorted(v for v in self.available.get(prop, ()) if v in names)
            if values:
                selects[prop] = (key, {v: names[v] for v in values})
        button_props = {p for p, _ in catalog.BUTTONS.values()}
        switches = sorted(p for p, vals in self.available.items()
                          if vals >= {0, 1} and len(vals) == 2 and p not in button_props
                          and p not in catalog.SELECTS and p not in catalog.NOT_EXPOSED)
        buttons = {k: pv for k, pv in catalog.BUTTONS.items() if pv[1] in self.available.get(pv[0], ())}
        return selects, switches, buttons

    def components(self):
        both = {"avty": [{"t": f"{BASE}/alive"}, {"t": f"{BASE}/washer"}], "avty_mode": "all"}
        cmps = {}
        for prop, (key, names) in self.selects.items():
            cmps[key] = dict(both, p="select", name=catalog.ENTITY_NAMES[key], cmd_t=f"{BASE}/set/{prop}",
                             options=list(names.values()), val_tpl=f"{{{{ value_json.{prop} }}}}")
        for prop in self.switches:
            cmps[prop.lower()] = dict(both, p="switch", name=catalog.SWITCH_NAMES.get(prop, prop), cmd_t=f"{BASE}/set/{prop}",
                                      pl_on="1", pl_off="0", stat_on="ON", stat_off="OFF",
                                      val_tpl=f"{{{{ value_json.{prop} }}}}")
        for key, (prop, value) in self.buttons.items():
            cmps[key] = dict(both, p="button", name=catalog.ENTITY_NAMES[key], cmd_t=f"{BASE}/set/{prop}",
                             pl_prs=str(value))
        for field in self.offsets:
            if field in self.available:
                continue  # already shown by its control
            label, unit = catalog.SENSOR_NAMES.get(field, (field, None))
            cmps[field] = dict(both, p="sensor", name=label,
                               val_tpl=f"{{{{ value_json.{field} }}}}",
                               **({"unit_of_meas": unit} if unit else {}))
        if self.drum_clean_every:
            # history entities stay available while the washer sleeps: they need the add-on only
            cmps["cycles_since_drum_clean"] = dict(p="sensor", name=catalog.ENTITY_NAMES["cycles_since_drum_clean"],
                                                   val_tpl="{{ value_json.cycles_since_drum_clean }}")
            cmps["drum_clean_due"] = dict(p="binary_sensor", name=catalog.ENTITY_NAMES["drum_clean_due"],
                                          val_tpl="{{ value_json.drum_clean_due }}")
        cmps["cycle_done"] = dict(p="event", name=catalog.ENTITY_NAMES["cycle_done"],
                                  stat_t=f"{BASE}/event/cycle_done", event_types=["cycle_done"])
        cmps["last_cycle"] = {"p": "sensor", "name": catalog.ENTITY_NAMES["last_cycle"], "dev_cla": "timestamp",
                              "stat_t": f"{BASE}/last_cycle", "val_tpl": "{{ value_json.end }}",
                              "json_attr_t": f"{BASE}/last_cycle"}
        for key in ("last_result", "frames", "session", "mode"):
            cmps[key] = {"p": "sensor", "name": catalog.ENTITY_NAMES[key], "ent_cat": "diagnostic",
                         "val_tpl": f"{{{{ value_json.{key} }}}}"}
        for key, cmp in cmps.items():
            cmp["uniq_id"] = f"{DEVICE_ID}_{key}"
        return cmps

    def discovery(self):
        """[(topic, payload)] for the retained discovery messages."""
        device = {"ids": [DEVICE_ID], "name": "Washer",
                  "mf": "Hisense", "mdl": "WF5I1045BWQ"}
        origin = {"name": "hisense-local", "sw": VERSION}
        top = {"avty": [{"t": f"{BASE}/alive"}], "stat_t": f"{BASE}/state"}
        cmps = self.components()
        if not self.per_entity:
            return [(f"homeassistant/device/{DEVICE_ID}/config",
                     dict(top, dev=device, o=origin, cmps=cmps))]
        out = []
        for key, cmp in cmps.items():
            cmp = dict(cmp)
            platform = cmp.pop("p")
            payload = dict(top, dev=device, o=origin, **cmp)
            out.append((f"homeassistant/{platform}/{DEVICE_ID}/{key}/config", payload))
        return out

    # -- MQTT callbacks (client thread) --------------------------------------------
    def on_connect(self, client, userdata, flags, rc, properties=None):
        if rc != 0:
            log.error("MQTT connection refused (%s)", rc)
            return
        log.info("MQTT connected")
        client.subscribe(f"{BASE}/set/+", qos=0)
        client.subscribe(f"{BASE}/capture/next", qos=0)
        client.subscribe(f"{BASE}/inhibit", qos=0)
        self.publish_discovery()
        client.publish(f"{BASE}/alive", "online", qos=1, retain=True)
        self.loop.call_soon_threadsafe(self.publish_link)
        self.loop.call_soon_threadsafe(self.publish_last_cycle)

    def publish_discovery(self):
        for topic, payload in self.discovery():
            self.client.publish(topic, json.dumps(payload), qos=1, retain=True)

    def on_message(self, client, userdata, msg):
        if msg.topic == f"{BASE}/inhibit":  # retained is fine here: it can only hold starts back
            payload = msg.payload[:16].decode("utf-8", "replace")
            self.loop.call_soon_threadsafe(self.gate.set_inhibit, payload)
            return
        if msg.retain:
            log.warning("ignored a retained message on %s", msg.topic)
            return
        payload = msg.payload[:128].decode("utf-8", "replace").strip()  # it is echoed in the state
        if msg.topic == f"{BASE}/capture/next":
            if self.capture is not None:
                self.loop.call_soon_threadsafe(setattr, self.capture, "next_label", payload)
            return
        prop = msg.topic.rsplit("/", 1)[-1]
        asyncio.run_coroutine_threadsafe(self.command(prop, payload), self.loop)

    # -- loop side -----------------------------------------------------------------
    def label_for(self, prop, payload):
        if prop in self.selects:
            for value, text in self.selects[prop][1].items():
                if text == payload:
                    return f"{prop}={value}"
        if payload in ("ON", "OFF"):
            payload = "1" if payload == "ON" else "0"
        return f"{prop}={payload}"

    async def command(self, prop, payload):
        label = self.label_for(prop, payload)
        # only what discovery offers can be sent (temperature=1, dose levels... stay out)
        if label not in self.offered:
            result = "not offered"
        else:
            delay = self.current("DelayStartTime") if label == "Actions=2" else 0  # known only once acked
            result = self.gate.refusal(label, delay if type(delay) is int else 0) or await self.gateway.send(label)
        log.info("command %s -> %s", label, result)
        if result == "no ack":
            if self.no_ack_at is None:
                self.no_ack_at = self.clock()
            self.loop.call_later(ASLEEP_AFTER + 1, self.publish_state)  # shows off then, unless a frame came
        elif result == "ok":
            self.no_ack_at = None
        if result == "ok":
            prop, _, value = label.partition("=")
            self.acked[prop] = int(value) if value.lstrip("-").isdigit() else value
        self.last_result = f"{label}: {result}"
        self.client.publish(f"{BASE}/result", json.dumps({"label": label, "result": result}), qos=0)
        self.publish_state()  # a refused change snaps back in the UI
        return result

    def on_status(self, values):
        self.values, self.no_ack_at, self.last_frame = values, None, self.clock()
        got = self.learner.feed(values) if self.learner else {}
        if got:
            log.info("learned from this cycle: %s", got)
            self.offsets.update(got)
            if self.save_offsets:
                self.save_offsets(self.offsets, self.learner.remaining())
            self.publish_discovery()  # a new sensor may appear
        try:
            self.track_cycle(values)
        except Exception as exc:  # the status path must never drop the washer link
            log.error("cycle tracking failed (%s)", type(exc).__name__)
        self.publish_state()

    @property
    def asleep(self):
        """A command went unanswered and nothing came from the washer for ASLEEP_AFTER seconds."""
        return self.no_ack_at is not None and self.clock() - self.no_ack_at >= ASLEEP_AFTER

    def on_heartbeat(self):
        if self.no_ack_at is not None:  # the washer is on: a late ack is still coming
            self.no_ack_at = None
            self.publish_state()

    def on_link(self, ready):
        self.no_ack_at = None
        if not ready:
            self.acked.clear()  # ack-based state is unknown after a reconnect
            # the first frame of a new login is never an edge, and a start seen before it may be stale
            self.prev_status, self.cycle = None, None
        else:
            self.last_login = self.clock()
        self.publish_link()

    def checks(self):
        """What the panel's Checks section shows. The router redirect itself cannot be seen from here."""
        session = self.gateway.session
        return {
            "mqtt_connected": bool(self.client.is_connected()),
            "washer_logged_in": bool(self.gateway.ready),
            "last_login": iso(self.last_login),
            "last_status_age_s": None if self.last_frame is None else round(self.clock() - self.last_frame),
            "session": session is not None,
            "recorded_commands": len(session.labels) if session else 0,
            "model": self.model or None,
            "profile_loaded": self.model in catalog.PROFILES,
            "status_fields": sorted(self.offsets),
            "gate": self.gate.state(),
        }

    # -- cycles ----------------------------------------------------------------------
    def read(self, values, field):
        spec = self.offsets.get(field)
        return None if spec is None else wire.field_value(values, spec)

    def track_cycle(self, values):
        status = self.state().get("machine_status")
        if status not in ("ready", "running", "stopped", "done"):
            return  # unknown or short frame: keep the last known State
        prev, self.prev_status = self.prev_status, status
        if status != "ready":
            self.acked.pop("DelayStartTime", None)  # a delay is set and used from ready; never let it outlive that
        if status == "running":
            if self.cycle is None:  # a start is only known when it was seen on this link
                self.cycle = {"start": self.clock() if prev in ("ready", "stopped", "done") else None}
            self.note(values)
        elif status == "done" and prev == "running" and self.cycle is not None:
            self.note(values)  # the end screen holds the washer's own totals
            self.finish()
        elif status in ("ready", "stopped"):
            self.cycle = None

    def note(self, values):
        for key, field in (("program_id", "Selected_program_ID"), ("temperature", "temperature"),
                           ("spin", "Spin_speed_rpm"), ("kwh", "cycle_energy"), ("water_l", "cycle_water")):
            value = self.read(values, field)
            if value is not None:
                self.cycle[key] = value

    def finish(self):
        cycle, self.cycle, end = self.cycle, None, self.clock()
        start = cycle["start"]
        record = {"start": iso(start), "end": iso(end),
                  "duration_min": None if start is None else round((end - start) / 60),
                  "program_id": cycle.get("program_id"), "program": catalog.PROGRAMS.get(cycle.get("program_id")),
                  "temperature": catalog.TEMPERATURES.get(cycle.get("temperature")),
                  "spin": catalog.SPINS.get(cycle.get("spin")),
                  "kwh": cycle.get("kwh"), "water_l": cycle.get("water_l")}
        log.info("cycle done: %s, %s min", record["program"], record["duration_min"])
        event = {k: record[k] for k in ("program", "duration_min", "kwh", "water_l", "end")}
        self.client.publish(f"{BASE}/event/cycle_done", json.dumps(dict(event_type="cycle_done", **event)),
                            qos=0, retain=False)  # an event replayed by the broker would fire twice
        self.cycles.add(record)
        self.publish_last_cycle()

    def publish_last_cycle(self):
        last = self.cycles.last()
        if last is not None:
            self.client.publish(f"{BASE}/last_cycle", json.dumps(last), qos=1, retain=True)

    def publish_link(self):
        self.client.publish(f"{BASE}/washer", "online" if self.gateway.ready else "offline",
                            qos=1, retain=True)
        self.publish_state()

    def current(self, prop):
        spec = self.offsets.get(prop)
        if spec is not None and self.values is not None:
            value = wire.field_value(self.values, spec)
            if value is not None:
                return value
        return self.acked.get(prop)

    def state(self):
        out = {}
        for prop, (_, names) in self.selects.items():
            out[prop] = names.get(self.current(prop))
        for prop in self.switches:
            value = self.current(prop)
            out[prop] = None if value is None else ("ON" if value else "OFF")
        for field, spec in self.offsets.items():
            if field not in out and self.values is not None:
                out[field] = wire.field_value(self.values, spec)
        if "machine_status" in out and not isinstance(out["machine_status"], str):
            raw = out["machine_status"]
            key = (raw, out.get("Selected_program_ID"))
            if raw is not None and key not in self.unnamed_status:  # once per value and program: the byte to name it from
                self.unnamed_status.add(key)
                log.info("State byte %s has no name yet (program %s)", raw, out.get("Selected_program_ID"))
            out["machine_status"] = None  # a value no cycle has named yet
        if out.get("machine_status") == "running" and out.get("minutes_left") == 0:
            out["machine_status"] = "done"  # the end screen keeps the running value
        if self.asleep and "machine_status" in out:
            out["machine_status"] = "off"
        session = self.gateway.session
        mode = self.mode
        if self.capture is not None:
            mode = "capture running" if self.capture.running else (
                "capture armed" if self.capture.armed() else mode)
        if self.drum_clean_every:
            since = self.cycles.since_drum_clean()
            out.update(cycles_since_drum_clean=since,
                       drum_clean_due="ON" if since >= self.drum_clean_every else "OFF")
        out.update(last_result=self.last_result, frames=len(session.labels) if session else 0,
                   session=session.id[:4] if session else None, mode=mode)
        return out

    def publish_state(self):
        self.client.publish(f"{BASE}/state", json.dumps(self.state()), qos=0, retain=True)

    def capture_got(self, label, seq, sid):
        self.client.publish(f"{BASE}/capture/got",
                            json.dumps({"label": label, "seq": seq, "session": sid[:4] if sid else None}),
                            qos=0)


def iso(ts):
    """Local ISO 8601 time with its offset, or None."""
    return None if ts is None else datetime.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")
