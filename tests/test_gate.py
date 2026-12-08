import asyncio
import datetime
import os
import unittest
from unittest import mock

from hisense_local import bridge as bridgelib
from hisense_local import gate as gatelib
from tests import fakes
from tests.test_bridge import StubClient, StubGateway, msg

UTC = datetime.timezone.utc


def at(hour, minute=0):
    return datetime.datetime(2026, 12, 8, hour, minute, tzinfo=UTC).timestamp()


class SpanTest(unittest.TestCase):
    def test_parse_and_overnight_span(self):
        span = gatelib.parse_quiet("22:00-07:00")
        self.assertEqual(span, (22 * 60, 7 * 60))
        self.assertTrue(gatelib.in_span(23 * 60, span) and gatelib.in_span(6 * 60 + 59, span))
        self.assertFalse(gatelib.in_span(7 * 60, span) or gatelib.in_span(12 * 60, span))
        day = gatelib.parse_quiet(" 12:30 - 14:00 ")
        self.assertTrue(gatelib.in_span(13 * 60, day))
        self.assertFalse(gatelib.in_span(14 * 60, day))
        self.assertIsNone(gatelib.parse_quiet(""))
        for bad in ("22-07", "25:00-07:00", "22:00", "07:00-07:00", "x"):
            with self.assertRaises(ValueError):
                gatelib.parse_quiet(bad)


class GateCase(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.client = StubClient()
        self.gw = StubGateway(fakes.FakeSession().session())
        self.now = at(23)
        self.gate = gatelib.Gate("22:00-07:00", zone=UTC, clock=lambda: self.now)
        self.bridge = bridgelib.Bridge(self.client, asyncio.get_running_loop(), self.gw, gate=self.gate)

    async def deliver(self, message):
        self.bridge.on_message(self.client, None, message)
        for _ in range(5):
            await asyncio.sleep(0)

    def result(self):
        return self.client.last("hisense_local/result")["result"]


class QuietHoursTest(GateCase):
    async def test_start_and_resume_held_back_stop_and_pause_never(self):
        await self.deliver(msg("hisense_local/set/Actions", "2"))
        self.assertEqual(self.result(), "refused quiet hours")
        await self.deliver(msg("hisense_local/set/Remote_hold", "0"))
        self.assertEqual(self.result(), "refused quiet hours")
        await self.deliver(msg("hisense_local/set/Remote_hold", "1"))
        await self.deliver(msg("hisense_local/set/Actions", "1"))
        self.assertEqual(self.gw.sent, ["Remote_hold=1", "Actions=1"])
        self.assertEqual(self.client.last("hisense_local/state")["last_result"], "Actions=1: ok")
        self.now = at(12)
        await self.deliver(msg("hisense_local/set/Actions", "2"))
        self.assertEqual(self.gw.sent[-1], "Actions=2")

    async def test_delay_start_is_judged_at_the_time_it_would_run(self):
        self.now = at(20)
        await self.deliver(msg("hisense_local/set/DelayStartTime", "3 h"))  # would run at 23:00
        await self.deliver(msg("hisense_local/set/Actions", "2"))
        self.assertEqual(self.result(), "refused quiet hours")
        self.now = at(5)  # 05:00 + 3 h = 08:00, after quiet hours
        await self.deliver(msg("hisense_local/set/Actions", "2"))
        self.assertEqual(self.gw.sent, ["DelayStartTime=3", "Actions=2"])
        await self.deliver(msg("hisense_local/set/Remote_hold", "0"))  # resume ignores the delay
        self.assertEqual(self.result(), "refused quiet hours")

    async def test_not_offered_wins_over_a_refusal(self):
        await self.deliver(msg("hisense_local/set/Remote_hold", "7"))
        self.assertEqual(self.result(), "not offered")


class InhibitTest(GateCase):
    async def asyncSetUp(self):
        await super().asyncSetUp()
        self.now = at(12)

    async def test_retained_inhibit_holds_back_starts_only(self):
        await self.deliver(msg("hisense_local/inhibit", "on", retain=True))
        await self.deliver(msg("hisense_local/set/Actions", "2"))
        self.assertEqual(self.result(), "refused inhibit")
        await self.deliver(msg("hisense_local/set/Actions", "1"))
        self.assertEqual(self.gw.sent, ["Actions=1"])
        await self.deliver(msg("hisense_local/inhibit", "OFF"))
        await self.deliver(msg("hisense_local/set/Actions", "2"))
        self.assertEqual(self.gw.sent, ["Actions=1", "Actions=2"])

    async def test_unknown_payload_keeps_the_flag_and_empty_clears_it(self):
        await self.deliver(msg("hisense_local/inhibit", "ON"))
        with self.assertLogs("gate", "WARNING"):
            await self.deliver(msg("hisense_local/inhibit", "maybe"))
        self.assertTrue(self.gate.inhibit)
        await self.deliver(msg("hisense_local/inhibit", "", retain=True))  # a cleared retained message
        self.assertFalse(self.gate.inhibit)
        self.assertEqual(self.gw.sent, [])  # the inhibit topic is never a command

    def test_inhibit_is_subscribed(self):
        self.bridge.loop = mock.Mock()
        self.bridge.on_connect(self.client, None, {}, 0)
        self.assertIn(("hisense_local/inhibit", 0), self.client.subscribed)


class TimezoneTest(unittest.TestCase):
    def test_missing_or_unknown_tz_fails_open_with_a_warning(self):
        for env in ({}, {"TZ": "Nowhere/Atlantis"}):
            with mock.patch.dict(os.environ, env, clear=True), self.assertLogs("gate", "WARNING"):
                gate = gatelib.Gate("00:00-23:59", clock=lambda: at(12))
            self.assertIsNone(gate.refusal("Actions=2"))
        with mock.patch.dict(os.environ, {"TZ": "UTC"}, clear=True):
            gate = gatelib.Gate("00:00-23:59", clock=lambda: at(12))
        self.assertEqual(gate.refusal("Actions=2"), "refused quiet hours")

    def test_bad_quiet_hours_turn_the_check_off(self):
        with self.assertLogs("gate", "WARNING"):
            gate = gatelib.Gate("10pm-7am", zone=UTC, clock=lambda: at(23))
        self.assertIsNone(gate.refusal("Actions=2"))
        gate.inhibit = True
        self.assertEqual(gate.refusal("Actions=2"), "refused inhibit")

    def test_quiet_hours_follow_the_local_zone(self):
        cet = datetime.timezone(datetime.timedelta(hours=1))
        gate = gatelib.Gate("22:00-07:00", zone=cet, clock=lambda: at(21, 30))  # 22:30 local
        self.assertEqual(gate.refusal("Actions=2"), "refused quiet hours")
        self.assertIsNone(gatelib.Gate("22:00-07:00", zone=UTC, clock=lambda: at(21, 30)).refusal("Actions=2"))


if __name__ == "__main__":
    unittest.main()
