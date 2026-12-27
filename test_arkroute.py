import unittest
from pathlib import Path
from arkroute import candidates, current, inspect_plan, read


class RouteTest(unittest.TestCase):
    def setUp(self):
        base = Path(__file__).parent
        self.route = read(base / "route.json")
        self.data = read(base / "sample.json")
        self.win = dict(stage="9-4", plan=101, stars=2, unlocked="9-5")
        self.loss = dict(stage="9-4", plan=101, stars=0, reason="漏怪")

    def state(self, *events):
        return current(self.route, events)

    def test_advance(self):
        self.assertEqual(self.state(self.win)["stage"], "9-5")

    def test_final(self):
        event = dict(stage="9-5", plan=103, stars=2, reason="漏怪")
        self.assertEqual(self.state(self.win, event)["stage"], "9-5")
        self.assertEqual(self.state(self.win, dict(event, stars=3))["action"], "done")

    def test_no_unlock(self):
        with self.assertRaises(ValueError):
            self.state(dict(self.win, unlocked=None))

    def test_unknown(self):
        with self.assertRaises(ValueError):
            self.state(dict(self.win, stars=None))

    def test_failure(self):
        self.assertEqual(candidates(self.state(self.loss), self.data)[0], ["102"])
        self.assertEqual(self.state(self.loss, dict(self.loss, plan=102))["action"], "review")
        with self.assertRaises(ValueError):
            self.state(self.loss, self.loss)

    def test_wrong_stage(self):
        with self.assertRaises(ValueError):
            candidates(self.state(self.win), self.data)
        self.data["data"]["plans"][0]["stage"] = "main_09-03#f#"
        self.assertEqual(candidates(self.state(), self.data)[0], ["102"])

    def test_uncertain(self):
        self.data["data"]["plans"][2]["unchecked"] = ["unknown"]
        ids, checks = candidates(self.state(), self.data)
        self.assertNotIn("103", ids)
        self.assertEqual(checks[0]["id"], "103")

    def test_inspect(self):
        result = inspect_plan(dict(stage_name="test", actions=[{"kills":4,"type":"Skill"}]))
        self.assertEqual(result["kill_triggers"], [4])
        self.assertEqual(result["manual_skills"], 1)
