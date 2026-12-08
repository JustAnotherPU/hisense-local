import asyncio
import json
import os
import tempfile
import unittest

from hisense_local import bridge as bridgelib
from hisense_local import catalog, cycles, wire
from tests import fakes
from tests.test_bridge import StubClient, StubGateway

READY, RUNNING, STOPPED = 127, 64, 74
EVENT = "hisense_local/event/cycle_done"
T0 = 1_800_000_000.0


def frame(fake, status, left, program=9, temp=4, spin=14, kwh=255, water=(255, 255)):
    """Decoded values of a real-shaped 901 status frame, bytes placed as on the WF5I1045BWQ."""
    v = [0] * 100
    v[18], v[19], v[20], v[29], v[92] = program, temp, spin, left, status
    v[64], v[65], v[66] = kwh, water[0], water[1]
    return wire.status_values(wire.parse(fake.status(v)).body)


class CycleCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "cycles.json")
        self.fake = fakes.FakeSession()
        self.client = StubClient()
        self.now = T0
        self.bridge = self.make()

    def make(self, **kw):
        kw.setdefault("cycles", cycles.Store(self.path))
        return bridgelib.Bridge(self.client, asyncio.get_running_loop(), StubGateway(self.fake.session()),
                                offsets=dict(catalog.PROFILES["WF5I1045BWQ"]), clock=lambda: self.now, **kw)

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def feed(self, *frames, step=60):
        for values in frames:
            self.bridge.on_status(values)
            self.now += step

    def events(self):
        return [(json.loads(p), r) for t, p, r in self.client.published if t == EVENT]

    def wash(self, program=9):
        """ready, three running minutes with energy counting up, then the end screen."""
        f = self.fake
        self.feed(frame(f, READY, 239, program),
                  frame(f, RUNNING, 239, program, kwh=0), frame(f, RUNNING, 238, program, kwh=5),
                  frame(f, RUNNING, 1, program, kwh=27, water=(24, 0)),
                  frame(f, RUNNING, 0, program, kwh=28, water=(24, 35)))


class CycleRecordTest(CycleCase):
    async def test_an_acked_delay_does_not_outlive_the_cycle(self):
        self.bridge.acked["DelayStartTime"] = 3
        self.feed(frame(self.fake, READY, 239))
        self.assertEqual(self.bridge.current("DelayStartTime"), 3)  # still pending a start
        self.wash()
        self.assertIsNone(self.bridge.current("DelayStartTime"))

    async def test_completed_cycle_is_saved_once_with_the_washers_end_values(self):
        self.wash()
        self.feed(frame(self.fake, RUNNING, 0, kwh=28, water=(24, 35)))  # the end screen stays up
        with open(self.path) as fh:
            saved = json.load(fh)
        self.assertEqual(len(saved), 1)
        rec = saved[0]
        self.assertEqual((rec["program_id"], rec["program"], rec["temperature"], rec["spin"]),
                         (9, "Eco 40-60", "40 °C", "1400 rpm"))
        self.assertEqual((rec["kwh"], rec["water_l"]), (0.28, 24.35))
        self.assertEqual(rec["duration_min"], 3)  # first running frame to the end screen
        self.assertTrue(rec["start"] and rec["end"] > rec["start"])
        last = [json.loads(p) for t, p, r in self.client.published if t == "hisense_local/last_cycle" and r]
        self.assertEqual(last[-1], rec)

    async def test_stopped_cycle_is_not_a_completed_one(self):
        f = self.fake
        self.feed(frame(f, READY, 239), frame(f, RUNNING, 239), frame(f, STOPPED, 200),
                  frame(f, RUNNING, 0))
        self.assertEqual(self.bridge.cycles.records, [])
        self.assertEqual(self.events(), [])
        self.wash()  # and the next real one still counts
        self.assertEqual(len(self.bridge.cycles.records), 1)

    async def test_joined_mid_cycle_keeps_the_end_values_but_no_start(self):
        f = self.fake
        self.feed(frame(f, RUNNING, 30, kwh=20), frame(f, RUNNING, 0, kwh=28, water=(24, 35)))
        rec, = self.bridge.cycles.records
        self.assertIsNone(rec["start"])
        self.assertIsNone(rec["duration_min"])
        self.assertEqual(rec["kwh"], 0.28)

    async def test_energy_falls_back_to_the_last_value_seen_running(self):
        f = self.fake
        self.feed(frame(f, READY, 15, 11), frame(f, RUNNING, 15, 11, kwh=9, water=(8, 50)),
                  frame(f, RUNNING, 0, 11))
        rec, = self.bridge.cycles.records
        self.assertEqual((rec["program"], rec["kwh"], rec["water_l"]), ("Quick 15'", 0.09, 8.5))


class DoneEventTest(CycleCase):
    async def test_event_on_the_live_edge_only_not_retained(self):
        self.wash()
        (payload, retained), = self.events()
        self.assertFalse(retained)
        self.assertEqual(payload["event_type"], "cycle_done")
        self.assertEqual((payload["program"], payload["duration_min"], payload["kwh"], payload["water_l"]),
                         ("Eco 40-60", 3, 0.28, 24.35))

    async def test_no_event_on_the_first_frame_after_a_restart(self):
        self.feed(frame(self.fake, RUNNING, 0, kwh=28))  # end screen already up when the add-on starts
        self.assertEqual(self.events(), [])
        self.assertEqual(self.bridge.cycles.records, [])
        self.feed(frame(self.fake, READY, 239))
        self.wash()
        self.assertEqual(len(self.events()), 1)

    async def test_no_event_on_the_first_frame_after_a_reconnect(self):
        f = self.fake
        self.feed(frame(f, READY, 239), frame(f, RUNNING, 10))
        self.bridge.on_link(False)  # link lost, washer logs in again on the end screen
        self.feed(frame(f, RUNNING, 0, kwh=28))
        self.assertEqual(self.events(), [])
        self.wash()
        self.assertEqual(len(self.events()), 1)

    async def test_a_relogin_mid_cycle_forgets_the_start(self):
        f = self.fake
        self.feed(frame(f, READY, 239), frame(f, RUNNING, 30))
        self.bridge.on_link(False)  # the start seen before may belong to an older cycle
        self.feed(frame(f, RUNNING, 20), frame(f, RUNNING, 0, kwh=28))
        rec, = self.bridge.cycles.records
        self.assertEqual((rec["start"], rec["duration_min"], rec["kwh"]), (None, None, 0.28))
        self.assertEqual(len(self.events()), 1)

    async def test_an_unreadable_frame_between_running_and_done_keeps_the_edge(self):
        f = self.fake
        self.feed(frame(f, READY, 239), frame(f, RUNNING, 2), [0] * 20, frame(f, RUNNING, 0, kwh=28))
        self.assertEqual(len(self.events()), 1)

    async def test_a_failing_store_never_breaks_the_status_path(self):
        class Broken(cycles.Store):
            def add(self, record):
                raise RuntimeError("disk gone")
        self.bridge = self.make(cycles=Broken())
        with self.assertLogs("bridge", "ERROR"):
            self.wash()
        self.assertEqual(self.client.last("hisense_local/state")["machine_status"], "done")
        self.assertEqual(len(self.events()), 1)  # the event left before the store failed

    async def test_discovery_offers_the_event_on_its_own_topic(self):
        cmps = self.bridge.discovery()[0][1]["cmps"]
        self.assertEqual(cmps["cycle_done"]["p"], "event")
        self.assertEqual(cmps["cycle_done"]["event_types"], ["cycle_done"])
        self.assertEqual(cmps["cycle_done"]["stat_t"], EVENT)
        self.assertEqual(cmps["last_cycle"]["stat_t"], "hisense_local/last_cycle")
        for key in ("cycle_done", "last_cycle"):  # add-on availability only: the washer sleeps when idle
            self.assertNotIn("avty", cmps[key])
        per = dict(self.make(per_entity=True).discovery())
        event = per["homeassistant/event/hisense_local/cycle_done/config"]
        self.assertEqual(event["stat_t"], EVENT)  # overrides the shared state topic
        self.assertEqual(per["homeassistant/sensor/hisense_local/last_cycle/config"]["dev_cla"], "timestamp")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "cycles.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_file_then_reload(self):
        cycles.Store(self.path).add({"program_id": 9})
        self.assertEqual(cycles.Store(self.path).records, [{"program_id": 9}])
        self.assertEqual(oct(os.stat(self.path).st_mode & 0o777), "0o600")

    def test_unreadable_file_is_never_overwritten(self):
        for content in ("{broken", '{"a": 1}', "[1, 2]"):
            with open(self.path, "w") as fh:
                fh.write(content)
            with self.assertLogs("cycles", "ERROR"):
                store = cycles.Store(self.path)
            store.add({"program_id": 9})
            self.assertEqual(store.records, [{"program_id": 9}])  # still shown, in memory
            with open(self.path) as fh:
                self.assertEqual(fh.read(), content)

    def test_list_is_capped(self):
        with open(self.path, "w") as fh:
            json.dump([{"n": i} for i in range(cycles.MAX_RECORDS)], fh)
        store = cycles.Store(self.path)
        store.add({"n": "new"})
        with open(self.path) as fh:
            saved = json.load(fh)
        self.assertEqual(len(saved), cycles.MAX_RECORDS)
        self.assertEqual((saved[0], saved[-1]), ({"n": 1}, {"n": "new"}))


class DrumCleanTest(CycleCase):
    async def test_counts_cycles_since_the_last_drum_clean(self):
        with open(self.path, "w") as fh:
            json.dump([{"program_id": 9}, {"program_id": 6}, {"program_id": 7}], fh)
        self.bridge = self.make(cycles=cycles.Store(self.path), drum_clean_every=2)
        self.assertEqual(catalog.PROGRAMS[cycles.DRUM_CLEAN], "Drum clean")
        self.wash()
        state = self.client.last("hisense_local/state")
        self.assertEqual((state["cycles_since_drum_clean"], state["drum_clean_due"]), (2, "ON"))
        self.wash(program=6)
        state = self.client.last("hisense_local/state")
        self.assertEqual((state["cycles_since_drum_clean"], state["drum_clean_due"]), (0, "OFF"))

    async def test_entities_only_when_the_reminder_is_on(self):
        cmps = self.make(drum_clean_every=30).discovery()[0][1]["cmps"]
        self.assertEqual(cmps["drum_clean_due"]["p"], "binary_sensor")
        self.assertEqual(cmps["cycles_since_drum_clean"]["p"], "sensor")
        self.assertNotIn("avty", cmps["drum_clean_due"])
        cmps = self.make(drum_clean_every=0).discovery()[0][1]["cmps"]
        self.assertNotIn("drum_clean_due", cmps)
        self.assertNotIn("cycles_since_drum_clean", self.bridge.state())


if __name__ == "__main__":
    unittest.main()
