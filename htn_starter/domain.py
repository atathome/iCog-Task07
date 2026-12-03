"""Compound tasks, goals, and ordered alternative methods.

Every primitive task is a key in :data:`htn_starter.actions.ACTIONS`.  A
compound task returns a list of subtasks (which may themselves be compound or
primitive), or ``None`` when the method's conditions do not hold in the given
state.  Methods are listed in preference order; the planner backtracks across
them when a later subtask fails.

The strategy order is deliberate: raft routes are attempted before bridge
routes.  In scenario 02 building a raft is locally legal but consumes the only
rope, so supply collection fails.  The planner must revisit that choice and
then discover bridge repair.
"""
from typing import Callable
from .world import State, mission_success

Method = Callable[[State], list[str] | None]


def _wood(state: State) -> int:
    """All wood still available to the character (inventory plus camp store)."""
    return state.wood + state.store_wood


def _rope(state: State) -> int:
    """All rope still available to the character (inventory plus camp store)."""
    return state.rope + state.store_rope


# ---------------------------------------------------------------------------
# retrieve_supplies: the original mission
# ---------------------------------------------------------------------------

def retrieve_goal_already_met(state: State) -> list[str] | None:
    return [] if mission_success(state) else None


def retrieve_return_only(state: State) -> list[str] | None:
    """Supplies are already collected; only the trip home remains."""
    return ["return_to_camp"] if state.supplies_collected else None


def retrieve_full_mission(state: State) -> list[str] | None:
    return ["prepare_resources", "reach_island", "collect_supplies",
            "return_to_camp"]


# ---------------------------------------------------------------------------
# prepare_resources: transfer the camp store into the inventory
# ---------------------------------------------------------------------------

def prepare_gather_store(state: State) -> list[str] | None:
    if state.location == "camp" and state.store_wood + state.store_rope > 0:
        return ["gather_materials"]
    return None


def prepare_fetch_store_from_riverbank(state: State) -> list[str] | None:
    if (state.location == "riverbank"
            and state.store_wood + state.store_rope > 0):
        return ["move_to_camp", "gather_materials", "move_to_riverbank"]
    return None


def prepare_nothing(state: State) -> list[str] | None:
    return []


# ---------------------------------------------------------------------------
# reach_island: ordered raft-first alternatives
# ---------------------------------------------------------------------------

def reach_island_already_there(state: State) -> list[str] | None:
    return [] if state.location == "island" else None


def reach_island_existing_raft(state: State) -> list[str] | None:
    if state.raft_location == "riverbank":
        return ["go_to_riverbank", "cross_raft"]
    return None


def reach_island_new_raft(state: State) -> list[str] | None:
    if state.raft_location is None and _wood(state) >= 1 and _rope(state) >= 1:
        return ["go_to_riverbank", "build_raft", "cross_raft"]
    return None


def reach_island_usable_bridge(state: State) -> list[str] | None:
    if state.bridge_usable:
        return ["go_to_riverbank", "cross_bridge"]
    return None


def reach_island_repair_bridge(state: State) -> list[str] | None:
    if not state.bridge_usable and _wood(state) >= 2:
        return ["go_to_riverbank", "repair_bridge", "cross_bridge"]
    return None


# ---------------------------------------------------------------------------
# go_to_riverbank: gather first when the camp store still has something
# ---------------------------------------------------------------------------

def go_to_riverbank_already_there(state: State) -> list[str] | None:
    return [] if state.location == "riverbank" else None


def go_to_riverbank_gather_then_move(state: State) -> list[str] | None:
    if state.location == "camp" and state.store_wood + state.store_rope > 0:
        return ["gather_materials", "move_to_riverbank"]
    return None


def go_to_riverbank_move(state: State) -> list[str] | None:
    return ["move_to_riverbank"] if state.location == "camp" else None


# ---------------------------------------------------------------------------
# return_to_camp
# ---------------------------------------------------------------------------

def return_to_camp_already_there(state: State) -> list[str] | None:
    return [] if state.location == "camp" else None


def return_to_camp_bridge(state: State) -> list[str] | None:
    if state.bridge_usable and state.location in ("riverbank", "island"):
        if state.location == "island":
            return ["cross_bridge", "move_to_camp"]
        return ["move_to_camp"]
    return None


def return_to_camp_raft(state: State) -> list[str] | None:
    if state.raft_location == state.location and state.location in ("riverbank", "island"):
        if state.location == "island":
            return ["cross_raft", "move_to_camp"]
        return ["move_to_camp"]
    return None


# ---------------------------------------------------------------------------
# repair_bridge_and_return: the second mission
# ---------------------------------------------------------------------------

def repair_goal_already_met(state: State) -> list[str] | None:
    if state.bridge_usable and state.location == "camp":
        return []
    return None


def repair_return_first(state: State) -> list[str] | None:
    return ["return_to_camp"] if state.bridge_usable else None


def repair_direct(state: State) -> list[str] | None:
    if not state.bridge_usable and _wood(state) >= 2:
        return ["prepare_resources", "go_to_riverbank", "repair_bridge",
                "move_to_camp"]
    return None


def repair_fetch_store_wood(state: State) -> list[str] | None:
    """At the riverbank with too little wood: walk home, gather, and return."""
    if (not state.bridge_usable and state.location == "riverbank"
            and state.wood < 2 and state.store_wood >= 2 - state.wood):
        return ["move_to_camp", "gather_materials", "move_to_riverbank",
                "repair_bridge", "move_to_camp"]
    return None


METHODS: dict[str, list[Method]] = {
    "retrieve_supplies": [
        retrieve_goal_already_met,
        retrieve_return_only,
        retrieve_full_mission,
    ],
    "prepare_resources": [
        prepare_gather_store,
        prepare_fetch_store_from_riverbank,
        prepare_nothing,
    ],
    "reach_island": [
        reach_island_already_there,
        reach_island_existing_raft,
        reach_island_new_raft,
        reach_island_usable_bridge,
        reach_island_repair_bridge,
    ],
    "go_to_riverbank": [
        go_to_riverbank_already_there,
        go_to_riverbank_gather_then_move,
        go_to_riverbank_move,
    ],
    "return_to_camp": [
        return_to_camp_already_there,
        return_to_camp_bridge,
        return_to_camp_raft,
    ],
    "repair_bridge_and_return": [
        repair_goal_already_met,
        repair_return_first,
        repair_direct,
        repair_fetch_store_wood,
    ],
}
