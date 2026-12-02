"""Acceptance tests for the HTN planner, backtracking, greedy mode, and missions."""
from dataclasses import asdict
from pathlib import Path
import unittest
from unittest.mock import patch

from htn_starter import domain, planner
from htn_starter.missions import MISSIONS, repair_bridge_and_return_goal
from htn_starter.planner import plan, plan_greedy
from htn_starter.scenarios import load_scenario
from htn_starter.trace import Trace
from htn_starter.validation import validate_plan
from htn_starter.world import State, mission_success

SCENARIOS = Path(__file__).resolve().parents[1] / "scenarios"
EXPECTED = [True, True, True, False, True, False, True,
            True, True, False, True, False, True, True, True, False, True]


class PlannerTests(unittest.TestCase):
    def test_public_scenarios(self):
        paths = sorted(SCENARIOS.glob("*.json"))
        self.assertEqual(len(paths), 17)
        scenarios = [load_scenario(p) for p in paths]
        self.assertEqual([s.expected_solvable for s in scenarios], EXPECTED)
        for scenario in scenarios:
            with self.subTest(scenario=scenario.name):
                trace = Trace()
                result = plan(scenario.state, ["retrieve_supplies"], trace)
                if scenario.expected_solvable:
                    self.assertIsNotNone(result)
                    final = validate_plan(scenario.state, result)
                    self.assertTrue(mission_success(final))
                    self.assertIn("[plan]", trace.render())
                else:
                    self.assertIsNone(result)
                    self.assertIn("failure", trace.render())

    def test_backtracking_trace(self):
        scenario = load_scenario(SCENARIOS / "02_bridge_repair.json")
        trace = Trace()
        result = plan(scenario.state, ["retrieve_supplies"], trace)
        self.assertIsNotNone(result)
        self.assertIn("repair_bridge", result)
        self.assertNotIn("build_raft", result)
        validate_plan(scenario.state, result)

        rendered = trace.render()
        # The raft strategy is tried first, legally consumes the rope, and only
        # fails later when supplies are collected.
        self.assertIn("reach_island_new_raft", rendered)
        self.assertIn("need at least one rope", rendered)
        self.assertIn("[backtrack]", rendered)
        self.assertIn("reach_island: reach_island_new_raft failed; trying next method", rendered)
        self.assertIn("reach_island_repair_bridge", rendered)
        self.assertIn("[plan]", rendered)

    def test_planner_contract(self):
        start = State(wood=2, rope=1, bridge_usable=False)
        snapshot = asdict(start)
        tasks = ["retrieve_supplies"]
        result = plan(start, tasks, Trace())
        self.assertIsNotNone(result)
        self.assertEqual(tasks, ["retrieve_supplies"])
        self.assertEqual(asdict(start), snapshot)

        self.assertEqual(plan(start, [], Trace()), [])
        self.assertIsNone(plan(start, ["not_a_task"], Trace()))
        self.assertIsNone(plan(State(), ["collect_supplies"], Trace()))

        # An empty result is a legitimate plan for an already-finished mission.
        done = State(supplies_collected=True)
        self.assertEqual(plan(done, ["retrieve_supplies"], Trace()), [])

        impossible = State(wood=1, rope=1)
        snapshot = asdict(impossible)
        self.assertIsNone(plan(impossible, ["retrieve_supplies"], Trace()))
        self.assertEqual(asdict(impossible), snapshot)

    def test_greedy_comparison(self):
        scenario = load_scenario(SCENARIOS / "02_bridge_repair.json")
        htn_trace, greedy_trace = Trace(), Trace()
        htn_result = plan(scenario.state, ["retrieve_supplies"], htn_trace)
        greedy_result = plan_greedy(scenario.state, ["retrieve_supplies"], greedy_trace)

        # Both planners agree that building the raft is locally possible.  Only
        # the backtracking planner discovers that repair preserves the rope.
        self.assertIsNotNone(htn_result)
        self.assertIn("repair_bridge", htn_result)
        self.assertIsNone(greedy_result)
        self.assertIn("[backtrack]", htn_trace.render())
        self.assertNotIn("[backtrack]", greedy_trace.render())
        self.assertIn("greedy commits", greedy_trace.render())

        # The greedy planner still succeeds where its first choices happen to work.
        easy = load_scenario(SCENARIOS / "01_working_bridge.json")
        easy_result = plan_greedy(easy.state, ["retrieve_supplies"], Trace())
        self.assertIsNotNone(easy_result)
        validate_plan(easy.state, easy_result)

    def test_second_mission(self):
        tasks = MISSIONS["repair_bridge_and_return"]["tasks"]
        goal = repair_bridge_and_return_goal
        cases = [
            State(bridge_usable=True),
            State(location="riverbank", bridge_usable=True),
            State(store_wood=2),
            State(location="riverbank", wood=1, store_wood=2),
        ]
        for start in cases:
            with self.subTest(start=start):
                trace = Trace()
                result = plan(start, tasks, trace)
                self.assertIsNotNone(result)
                final = validate_plan(start, result, goal=goal)
                self.assertTrue(goal(final))

        repaired = plan(State(store_wood=2), tasks, Trace())
        self.assertIn("gather_materials", repaired)
        self.assertIn("repair_bridge", repaired)

        fetched = plan(State(location="riverbank", wood=1, store_wood=2), tasks, Trace())
        self.assertIn("gather_materials", fetched)
        self.assertIn("repair_bridge", fetched)

        self.assertIsNone(plan(State(wood=1, rope=1), tasks, Trace()))

    def test_cycle_and_depth_policy(self):
        with patch.dict(domain.METHODS, {"loop": [lambda state: ["loop"]]}):
            trace = Trace()
            self.assertIsNone(plan(State(), ["loop"], trace))
            self.assertIn("cycle detected", trace.render())

        with patch.dict(domain.METHODS,
                        {"grow": [lambda state: ["grow", "move_to_riverbank"]]}):
            with patch.object(planner, "MAX_DEPTH", 6):
                trace = Trace()
                self.assertIsNone(plan(State(), ["grow"], trace))
                self.assertIn("depth limit", trace.render())


if __name__ == "__main__":
    unittest.main()
