# Island supplies: an HTN planner with a canvas interface

Python 3.10+ and the standard library only. Run commands from this project directory. No installation, external services, or third-party graphics libraries are needed.

The simulator and the HTN planner are complete. The planner supports compound tasks, ordered alternative methods, recursive decomposition, precondition/effect simulation, backtracking after a later task fails, cycle/depth protection, a decision trace, a greedy comparison mode, and a second mission. A small local web server provides a canvas interface; the JavaScript only renders state snapshots and sends edited states, while every planning and world-rule decision remains in Python.

## Run it

```sh
python3 --version
python3 -m htn_starter.demo
python3 -m unittest discover -s tests -v
python3 -m htn_starter.runner
python3 -m htn_starter.runner scenarios/03_new_raft.json
python3 -m htn_starter.runner scenarios/02_bridge_repair.json --greedy
python3 -m htn_starter.runner scenarios/05_camp_store.json --mission repair_bridge_and_return
python3 -m htn_starter.runner --help
```

Start the browser interface with:

```sh
python3 -m htn_starter.web
# then open http://127.0.0.1:8000
```

Use `--host` and `--port` to change the address:

```sh
python3 -m htn_starter.web --host 0.0.0.0 --port 9000
```

The runner exits **0** for a validated success or an expected failure, and **1** for invalid input, an invalid plan, or a result that disagrees with the scenario expectation. The `--greedy` option uses the same method order but never revisits a method choice. The `--mission` option selects `retrieve_supplies` (default) or `repair_bridge_and_return`; the scenario's `expected_solvable` flag is only used for the default mission.

## World rules

Locations are `camp`, `riverbank`, and `island`. Camp and riverbank are directly connected. The riverbank and island can be crossed only using a usable bridge or a raft on your side. Materials are limited; there is no carrying limit and no replenishment.

State fields are `location`, inventory counts `wood` and `rope`, camp-store counts `store_wood` and `store_rope`, boolean `bridge_usable`, `raft_location` (`null`, `riverbank`, or `island` in JSON), and boolean `supplies_collected`. Counts must be nonnegative integers. The original mission succeeds only when the character is at camp **and** supplies are collected.

| Action | Preconditions | Effects |
| --- | --- | --- |
| `gather_materials` | At camp; store contains wood or rope | Transfer all store materials to inventory; empty store |
| `move_to_riverbank` | At camp | Move to riverbank |
| `move_to_camp` | At riverbank | Move to camp |
| `repair_bridge` | At riverbank; bridge broken; at least 2 wood | Consume 2 wood; make bridge usable |
| `build_raft` | At riverbank; no raft anywhere; at least 1 wood and 1 rope | Consume 1 wood and 1 rope; put raft at riverbank |
| `cross_bridge` | At riverbank or island; bridge usable | Move to opposite side; consume nothing; raft stays where it is |
| `cross_raft` | At riverbank or island; raft on same side | Move character and raft to opposite side; consume nothing |
| `collect_supplies` | On island; at least 1 rope; supplies not collected | Mark supplies collected; keep the rope |

Every action checks all its preconditions before applying effects, returns a new `State` on success, and raises `ActionError` with a reason on failure. Input states never change, including after a failure. `apply_action(state, name)` accepts an action name; unknown names raise `ActionError`. Invalid state construction raises `ValueError`.

## HTN domain

`htn_starter/domain.py` defines the compound tasks and their methods. A task is a string. Primitive names are in `ACTIONS`; compound names are keys in `METHODS`. Each method accepts a simulated state and returns a list of subtasks or `None` if not applicable. An empty list is an applicable method needing no work. Methods are registered in preference order.

The main decomposition is:

```
retrieve_supplies
  -> prepare_resources
  -> reach_island
  -> collect_supplies
  -> return_to_camp
```

`reach_island` tries alternatives in this order:

1. already on the island;
2. use an existing raft at the riverbank;
3. build a new raft;
4. cross a usable bridge;
5. repair the bridge, then cross it.

Raft routes intentionally come before bridge routes. Scenario `02_bridge_repair` therefore builds a raft first. That is locally legal because one wood and one rope are available, but it consumes the only rope, so `collect_supplies` fails. The planner then backtracks to the earlier `reach_island` choice, tries bridge repair, and finds the rope-preserving plan.

`prepare_resources` gathers the camp store when the character is at camp. `go_to_riverbank` also gathers first if the store still has materials, then moves. `return_to_camp` prefers the bridge when usable and otherwise uses a raft on the same side.

The second mission, `repair_bridge_and_return`, has its own methods. It succeeds when the bridge is usable and the character is at camp; supplies do not need to be collected. It handles an already-usable bridge, wood available in the camp store, and a character already at the riverbank who must walk home to fetch store wood and return.

## Planner contract

`plan(state, tasks, trace)` returns only primitive action names on success, and `None` on failure. `[]` is a successful empty plan. Use `result is None`, not truthiness, to detect failure. The input task list and starting state are never mutated.

The planner is depth-first search over decompositions. When a compound task is expanded, each applicable method's subtasks are prepended to the remaining task list. If a later task fails, the failure propagates back to the compound task and its next method is tried. Every primitive action is simulated with `apply_action`; failed branches discard their simulated state.

**Cycle/depth policy:** a branch is abandoned when the exact `(state, remaining tasks)` pair is revisited on the same path, or when decomposition depth exceeds `MAX_DEPTH` (`100`). Both are recorded as `condition_failed` trace events. This prevents cyclic method definitions and runaway recursive growth even though the public domain is finite.

Trace events are `expand`, `method`, `condition_failed`, `backtrack`, and `plan`. A trace includes task names, method names, failure reasons, revisited method choices, and the final plan or failure.

### Greedy comparison

`plan_greedy` in `htn_starter/planner.py` uses the same method order but commits to the first applicable method at every compound task. It does not try later methods when a branch fails. On scenario 02 it fails: the raft is locally feasible, but consuming the rope makes the mission impossible when collection happens later. This demonstrates that local feasibility of a method does not guarantee mission success. The backtracking planner succeeds by trying bridge repair; neither implementation changes method order to force a result.

## Public scenarios

All scenarios begin at camp without collected supplies. The store is empty and no raft exists except where stated.

| File | Initial resources and infrastructure | Expected |
| --- | --- | --- |
| `01_working_bridge.json` | Usable bridge; 0 wood, 1 rope | Solvable |
| `02_bridge_repair.json` | Broken bridge; 2 wood, 1 rope | Solvable via repair |
| `03_new_raft.json` | Broken bridge; 1 wood, 2 rope | Solvable via raft |
| `04_insufficient_rope.json` | Broken bridge; 1 wood, 1 rope | Impossible |
| `05_camp_store.json` | Broken bridge; inventory 0 wood, 1 rope; store 2 wood | Solvable |
| `06_no_rope.json` | Usable bridge; no materials anywhere | Impossible |
| `07_existing_raft.json` | Broken bridge; raft at riverbank; 0 wood, 1 rope | Solvable |
| `08_camp_store_both.json` | Broken bridge; inventory 0 wood, 1 rope; store 1 wood, 1 rope | Solvable via gathered raft materials |
| `09_repair_from_store.json` | Broken bridge; inventory 0 wood, 1 rope; store 2 wood | Solvable via repair from store wood |
| `10_missing_wood.json` | Broken bridge; inventory 0 wood, 1 rope; store 1 wood | Impossible |
| `11_raft_on_island_broken_bridge.json` | Broken bridge; raft on island; 2 wood, 1 rope | Solvable via repair |
| `12_unreachable_raft.json` | Broken bridge; raft on island; 0 wood, 1 rope | Impossible |
| `13_plentiful_supplies.json` | Usable bridge; 5 wood, 5 rope | Solvable |
| `14_rope_in_store.json` | Broken bridge; 2 wood, 0 rope; store 2 rope | Solvable via gathered raft materials |
| `15_rope_trap_usable_bridge.json` | Usable bridge; 1 wood, 1 rope | Solvable via bridge after the raft branch fails |
| `16_rope_only.json` | Broken bridge; 0 wood, 2 rope | Impossible |
| `17_raft_on_island_usable_bridge.json` | Usable bridge; raft on island; 0 wood, 1 rope | Solvable via bridge |

The scenario's `expected_solvable` flag is evaluation metadata and is never supplied to the planner. To add a scenario, copy a JSON file, choose a descriptive filename and `name`, set `expected_solvable`, and edit all nine state fields. Keep exactly the three top-level keys. If you add files, update the public inventory count in `tests/test_simulator.py`.

## Canvas interface

`python3 -m htn_starter.web` serves `htn_starter/web/index.html`, `app.js`, and `style.css`, plus two JSON endpoints:

- `GET /api/scenarios` returns every scenario, mission catalog, action names, and compound task names.
- `POST /api/plan` accepts `{ "state": {...}, "mission": "...", "greedy": false }`, parses and validates the state in Python, runs the requested planner, independently replays the resulting plan, and returns the plan, per-step before/after state snapshots, final state, validation result, and full decision trace.

The page lets you:

- load any scenario from the dropdown;
- click the bridge to toggle it between broken and repaired;
- click the supplies crate to toggle collection;
- click an existing raft to cycle it between riverbank, island, and none;
- edit inventory, camp store, location, raft, bridge, and supplies from the sidebar;
- switch mission and toggle greedy planning;
- step through or play the validated plan, with each frame coming from Python's state snapshots.

`app.js` contains no action preconditions or effects. It only sends the edited state to Python and draws the snapshots, plan, status, and trace that Python returns.

## Tests

`tests/test_simulator.py` covers the immutable state, every action precondition and effect, the loader schema, the trace API, the validator, and the public scenario inventory.

`tests/test_planner.py` covers all seventeen scenarios, backtracking on scenario 02, base cases (`[]`, failure, unknown task), state and task-list preservation, greedy-vs-backtracking behavior, the cycle/depth policy, and the second mission (already usable bridge, store materials, and insufficient wood).
