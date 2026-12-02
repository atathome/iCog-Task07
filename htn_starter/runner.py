"""CLI for the HTN planner and independent plan validation."""
import argparse
from pathlib import Path
from .missions import MISSIONS, goal_for
from .planner import plan, plan_greedy
from .scenarios import load_scenario
from .trace import Trace
from .validation import PlanValidationError, validate_plan
from .world import display

DEFAULT = Path(__file__).resolve().parent.parent / "scenarios/02_bridge_repair.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("scenario", nargs="?", type=Path, default=DEFAULT)
    parser.add_argument("--mission", choices=sorted(MISSIONS),
                        default="retrieve_supplies",
                        help="mission to plan for (default: retrieve_supplies)")
    parser.add_argument("--greedy", action="store_true",
                        help="use the non-backtracking greedy planner")
    args = parser.parse_args()
    try:
        scenario = load_scenario(args.scenario)
    except (OSError, ValueError, TypeError) as exc:
        print(f"Scenario error: {exc}")
        return 1

    mission = MISSIONS[args.mission]
    default_mission = args.mission == "retrieve_supplies"
    expected = scenario.expected_solvable if default_mission else None
    expected_text = ("expected solvable: " + str(expected)) if expected is not None else "expected: n/a for alternate mission"
    print(f"Scenario: {scenario.name} ({expected_text})")
    print(f"Mission: {args.mission} — {mission['description']}")
    print(display(scenario.state))

    trace = Trace()
    planner = plan_greedy if args.greedy else plan
    mode = "greedy" if args.greedy else "HTN"
    try:
        result = planner(scenario.state, list(mission["tasks"]), trace)
    except NotImplementedError as exc:
        print(f"\nUNFINISHED — {exc}")
        return 2
    finally:
        print(f"\n{mode} planning trace:\n{trace.render()}")

    if result is None:
        print(f"{mode} planner reported failure (None).")
        if expected is not None:
            return 1 if expected else 0
        return 0

    try:
        final = validate_plan(scenario.state, result, goal=goal_for(args.mission))
    except PlanValidationError as exc:
        print(f"Invalid plan: {exc}")
        return 1

    print(f"Validated plan: {result}\n{display(final)}")
    if expected is False:
        print("Unexpected success: inspect the scenario's expected result.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
