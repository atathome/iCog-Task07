"""Tests for the Python side of the canvas interface."""
from dataclasses import asdict
from pathlib import Path
import unittest

from htn_starter.scenarios import load_scenario
from htn_starter.web import build_plan_response, list_scenarios, mission_catalog

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"


class WebAPITests(unittest.TestCase):
    def test_scenario_and_mission_catalog(self):
        scenarios = list_scenarios()
        self.assertEqual(len(scenarios), 17)
        self.assertEqual(scenarios[0]["file"], "01_working_bridge.json")
        self.assertEqual([m["id"] for m in mission_catalog()],
                         ["retrieve_supplies", "repair_bridge_and_return"])

    def test_plan_response_contains_validated_snapshots(self):
        scenario = load_scenario(SCENARIOS / "02_bridge_repair.json")
        response = build_plan_response(asdict(scenario.state))
        self.assertTrue(response["solved"])
        self.assertTrue(response["valid"])
        self.assertTrue(response["goal_satisfied"])
        self.assertEqual(len(response["steps"]), len(response["plan"]))
        self.assertEqual(response["initial_state"], asdict(scenario.state))
        self.assertEqual(response["steps"][0]["before"], asdict(scenario.state))
        self.assertEqual(response["final_state"], response["steps"][-1]["after"])
        self.assertIn("[plan]", response["trace"])

    def test_bridge_toggle_changes_the_plan(self):
        broken = load_scenario(SCENARIOS / "02_bridge_repair.json").state
        repaired = asdict(broken) | {"bridge_usable": True}
        broken_response = build_plan_response(asdict(broken))
        repaired_response = build_plan_response(repaired)
        self.assertIn("repair_bridge", broken_response["plan"])
        self.assertNotIn("repair_bridge", repaired_response["plan"])
        self.assertEqual(repaired_response["plan"][1], "cross_bridge")

    def test_greedy_failure_is_reported(self):
        scenario = load_scenario(SCENARIOS / "02_bridge_repair.json")
        response = build_plan_response(asdict(scenario.state), greedy=True)
        self.assertFalse(response["solved"])
        self.assertFalse(response["valid"])
        self.assertIsNone(response["plan"])
        self.assertIn("greedy failure", response["trace"])

    def test_second_mission(self):
        scenario = load_scenario(SCENARIOS / "05_camp_store.json")
        response = build_plan_response(asdict(scenario.state),
                                       mission="repair_bridge_and_return")
        self.assertTrue(response["valid"])
        self.assertTrue(response["goal_satisfied"])
        self.assertIn("repair_bridge", response["plan"])

    def test_invalid_state_and_mission_are_rejected(self):
        start = asdict(load_scenario(SCENARIOS / "01_working_bridge.json").state)
        bad_states = [
            None,
            {},
            start | {"wood": -1},
            start | {"extra": 1},
            {k: v for k, v in start.items() if k != "rope"},
        ]
        for bad in bad_states:
            with self.subTest(state=bad), self.assertRaises(ValueError):
                build_plan_response(bad)
        with self.assertRaises(ValueError):
            build_plan_response(start, mission="missing_mission")


if __name__ == "__main__":
    unittest.main()
