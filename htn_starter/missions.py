"""Mission definitions shared by the CLI runner and the web interface."""
from typing import Callable
from .world import State, mission_success


def repair_bridge_and_return_goal(state: State) -> bool:
    """A usable bridge and the character back at camp; supplies are optional."""
    return state.bridge_usable and state.location == "camp"


MISSIONS: dict[str, dict] = {
    "retrieve_supplies": {
        "tasks": ["retrieve_supplies"],
        "goal": mission_success,
        "description": "Collect the island supplies and return to camp.",
    },
    "repair_bridge_and_return": {
        "tasks": ["repair_bridge_and_return"],
        "goal": repair_bridge_and_return_goal,
        "description": "Make the bridge usable and return to camp.",
    },
}


def goal_for(mission: str) -> Callable[[State], bool]:
    return MISSIONS[mission]["goal"]
