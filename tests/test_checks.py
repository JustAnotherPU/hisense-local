import asyncio
import datetime
import json
import unittest
import urllib.error
import urllib.request

from hisense_local import bridge as bridgelib
from hisense_local import catalog, web
from hisense_local import gate as gatelib
from tests import fakes
from tests.test_bridge import StubClient, StubGateway
from tests.test_cycles import RUNNING, frame
from tests.test_gate import at


class BridgeChecksTest(unittest.IsolatedAsyncioTestCase):
    async def test_checks_follow_login_status_and_gate(self):
        now = [at(23)]
        fake = fakes.FakeSession()
        gw = StubGateway(fake.session())
        gw.ready = False
        bridge = bridgelib.Bridge(StubClient(), asyncio.get_running_loop(), gw,
                                  offsets=dict(catalog.PROFILES["WF5I1045BWQ"]), model="WF5I1045BWQ",
                                  gate=gatelib.Gate("22:00-07:00", zone=datetime.timezone.utc,
                                                    clock=lambda: now[0]), clock=lambda: now[0])
        got = bridge.checks()
        self.assertEqual((got["washer_logged_in"], got["last_login"], got["last_status_age_s"]),
                         (False, None, None))
        gw.ready = True
        bridge.on_link(True)
        bridge.on_status(frame(fake, RUNNING, 30))
        now[0] += 42
        bridge.gate.inhibit = True
        got = bridge.checks()
        self.assertTrue(got["mqtt_connected"] and got["washer_logged_in"] and got["session"])
        self.assertTrue(got["last_login"])
        self.assertEqual(got["last_status_age_s"], 42)
        self.assertEqual(got["recorded_commands"], len(fake.LABELS))
        self.assertEqual((got["model"], got["profile_loaded"]), ("WF5I1045BWQ", True))
        self.assertIn("machine_status", got["status_fields"])
        self.assertEqual(got["gate"], {"quiet_hours": "22:00-07:00", "time_zone": "UTC",
                                       "quiet_now": True, "inhibit": True})
        json.dumps(got)  # served as JSON as is


class IngressRoutesTest(unittest.TestCase):
    def setUp(self):
        self.checks = {"mqtt_connected": True}
        self.httpd = web.serve_ingress(0, lambda: {}, lambda learn: None, host="127.0.0.1",
                                       checks_getter=lambda: self.checks,
                                       cycles_getter=lambda: [{"program": "Eco 40-60", "kwh": 0.28}])
        self.base = "http://127.0.0.1:%d" % self.httpd.server_address[1]

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as resp:
            return resp.read()

    def test_checks_and_cycles_are_served(self):
        self.assertEqual(json.loads(self.get("/api/checks")), {"mqtt_connected": True})
        self.assertEqual(json.loads(self.get("/api/cycles")), [{"program": "Eco 40-60", "kwh": 0.28}])

    def test_a_failing_getter_answers_500_and_the_panel_stays_up(self):
        self.checks = None
        web._Handler.checks_getter = staticmethod(lambda: 1 / 0)
        with self.assertRaises(urllib.error.HTTPError) as err:
            self.get("/api/checks")
        self.assertEqual(err.exception.code, 500)
        self.assertIn(b"api/status", self.get("/"))

    def test_page_reads_the_new_routes_relative_to_ingress(self):
        page = web.PAGE
        self.assertIn("fetch('api/checks'", page)
        self.assertIn("fetch('api/cycles'", page)
        self.assertNotIn("fetch('/api", page)
        self.assertIn("cannot see the router", page)


if __name__ == "__main__":
    unittest.main()
