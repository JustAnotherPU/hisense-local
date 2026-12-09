import json
import os
import tempfile
import types
import unittest
from unittest import mock

import tests  # noqa: F401  (puts addon/ on the path)
from hisense_local import app


class CalibrateOnceTest(unittest.TestCase):
    """calibrate left on must not step the washer again at the next start."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.args = types.SimpleNamespace(data=self.tmp.name, options=os.path.join(self.tmp.name, "o.json"))
        self.calls = []

    def tearDown(self):
        self.tmp.cleanup()

    def start(self, calibrate):
        with open(self.args.options, "w") as fh:
            json.dump({"calibrate": calibrate}, fh)

        async def cal(args, opts):
            self.calls.append("calibrate")

        async def serve(args, opts):
            self.calls.append("serve")

        with mock.patch.object(app, "calibrate_async", cal), mock.patch.object(app, "run_async", serve):
            app.run(self.args)

    def test_runs_once_then_serves_until_switched_off_and_on(self):
        self.start(True)
        self.start(True)  # e.g. a host reboot with the option still on
        self.start(False)
        self.start(True)
        self.assertEqual(self.calls, ["calibrate", "serve", "serve", "calibrate"])


class PickOffsetsTest(unittest.TestCase):
    def test_profile_only_without_a_calibration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "status_offsets.json")
            got = app.pick_offsets(path, "WF5I1045BWQ")
            self.assertEqual(got["minutes_left"], 29)
            self.assertEqual(got["machine_status"]["at"], 92)
            self.assertEqual(len(got), len(app.catalog.PROFILES["WF5I1045BWQ"]))  # every entry is valid
            self.assertIsNone(app.open_learner(path, tmp, got))  # nothing left to learn
            self.assertEqual(app.pick_offsets(path, "other"), {})
            with open(path, "w") as fh:
                json.dump({"offsets": {"temperature": 7}}, fh)
            got = app.pick_offsets(path, "WF5I1045BWQ")  # a calibration wins, except where it never looks
            self.assertEqual(set(got), {"temperature", "cycle_energy", "cycle_water"})
            self.assertEqual(got["temperature"], 7)
            self.assertEqual(app.pick_offsets(path, "other"), {"temperature": 7})
            with open(path, "w") as fh:  # calibrated State byte: profile adds the names it lacks, never overrides
                json.dump({"offsets": {"machine_status": {"at": 92, "map": {"127": "ready", "64": "stopped"}}}}, fh)
            got = app.pick_offsets(path, "WF5I1045BWQ")["machine_status"]
            self.assertEqual(got["map"]["71"], "ready")
            self.assertEqual(got["map"]["64"], "stopped")
            with open(path, "w") as fh:  # a State byte at another offset: profile names do not apply
                json.dump({"offsets": {"machine_status": {"at": 5, "map": {"127": "ready"}}}}, fh)
            self.assertEqual(app.pick_offsets(path, "WF5I1045BWQ")["machine_status"], {"at": 5, "map": {"127": "ready"}})


class OpenLearnerTest(unittest.TestCase):
    def test_rebuilds_candidates_only_from_the_matching_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "status_offsets.json")
            with open(path, "w") as fh:
                json.dump({"offsets": {"minutes_left": 2}, "at": 100.0}, fh)
            report = {"started": 100.0, "steps": [], "timeline": [
                {"values": [32, 127]}, {"label": "Actions=2", "result": "ok"}, {"values": [67, 64]},
                {"label": "Actions=1", "result": "ok"}, {"values": [0, 74]}]}
            with open(os.path.join(tmp, "calibration.json"), "w") as fh:
                json.dump(report, fh)
            learner = app.open_learner(path, tmp, {"minutes_left": 2})
            self.assertEqual(learner.remaining()["machine_status"][0]["at"], 0)
            report["started"] = 99.0  # a report from another run says nothing about these offsets
            with open(os.path.join(tmp, "calibration.json"), "w") as fh:
                json.dump(report, fh)
            self.assertIsNone(app.open_learner(path, tmp, {"minutes_left": 2}))
            with open(os.path.join(tmp, "calibration.json"), "w") as fh:
                fh.write("{broken")
            self.assertIsNone(app.open_learner(path, tmp, {}))


class MqttLoginTest(unittest.TestCase):
    SVC = {"host": "core-mosquitto", "port": 1883, "ssl": False, "username": "addons", "password": "pw"}

    class FakeClient:  # paho is not needed to check which login is chosen
        def __init__(self, **kw):
            self._username = None

        def username_pw_set(self, user, password=None):
            self._username = user.encode()

        def tls_set(self):
            pass

        def will_set(self, *a, **kw):
            pass

    def client(self, opts, svc):
        client_mod = types.SimpleNamespace(Client=self.FakeClient)
        pkg = types.SimpleNamespace(client=client_mod)
        mods = {"paho": types.SimpleNamespace(mqtt=pkg), "paho.mqtt": pkg, "paho.mqtt.client": client_mod}
        with mock.patch.dict("sys.modules", mods), \
                mock.patch.object(app, "supervisor_mqtt", return_value=svc) as asked:
            client, host, port = app.mqtt_client(opts)
        return client, host, port, asked.called

    def test_default_broker_without_login_uses_supervisor(self):
        client, host, port, asked = self.client({"mqtt_url": "mqtt://core-mosquitto:1883"}, self.SVC)
        self.assertTrue(asked)
        self.assertEqual((host, port), ("core-mosquitto", 1883))
        self.assertEqual(client._username, b"addons")

    def test_own_login_is_kept(self):
        client, _, _, asked = self.client({"mqtt_url": "mqtt://core-mosquitto:1883", "mqtt_user": "me", "mqtt_password": "x"}, self.SVC)
        self.assertFalse(asked)
        self.assertEqual(client._username, b"me")

    def test_other_broker_never_gets_supervisor_login(self):
        client, host, _, asked = self.client({"mqtt_url": "mqtt://192.168.1.9:1883"}, self.SVC)
        self.assertFalse(asked)
        self.assertEqual(host, "192.168.1.9")
        self.assertIsNone(client._username)

    def test_no_supervisor_answer_stays_anonymous(self):
        client, host, _, asked = self.client({}, None)
        self.assertTrue(asked)
        self.assertEqual(host, "core-mosquitto")
        self.assertIsNone(client._username)

    def test_no_token_means_no_request(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(app.supervisor_mqtt())


class ReadyValuesTest(unittest.TestCase):
    def test_every_program_ready_value_is_named(self):
        from hisense_local import catalog
        m = catalog.PROFILES["WF5I1045BWQ"]["machine_status"]["map"]
        for raw in ("127", "71", "111", "119"):  # each program's ready value, read on the test washer
            self.assertEqual(m[raw], "ready", raw)
        self.assertEqual((m["64"], m["74"]), ("running", "stopped"))
