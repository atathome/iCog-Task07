"""Recursive HTN planning with backtracking.

The planner is a depth-first search over task decompositions.  For a compound
task it tries each registered method in order.  A method's subtasks are
prepended to the remaining task list, so a failure in a *later* task propagates
back into the compound-task choice and the next method is tried.  Primitive
tasks are simulated with :func:`htn_starter.actions.apply_action`; the real
starting state is never mutated.

Cycle/depth policy
------------------
A branch is abandoned when the exact ``(state, remaining tasks)`` pair is
visited twice on the same path (a decomposition cycle), or when decomposition
depth exceeds :data:`MAX_DEPTH`.  Both events are recorded in the trace.  The
planner returns ``None`` on failure and a (possibly empty) list of primitive
action names on success.
"""
from .actions import ActionError, apply_action, ACTIONS
from .domain import METHODS
from .trace import Trace
from .world import State

MAX_DEPTH = 100


def _solve(state: State, tasks: list[str], trace: Trace, depth: int,
           greedy: bool, path: frozenset) -> list[str] | None:
    if depth > MAX_DEPTH:
        trace.record("condition_failed", f"depth limit {MAX_DEPTH} exceeded", depth)
        return None
    if not tasks:
        return []

    key = (state, tuple(tasks))
    if key in path:
        trace.record("condition_failed", "cycle detected: same state and tasks revisited", depth)
        return None
    path = path | {key}

    task, rest = tasks[0], tasks[1:]

    if task in ACTIONS:
        try:
            next_state = apply_action(state, task)
        except ActionError as exc:
            trace.record("condition_failed", str(exc), depth)
            return None
        tail = _solve(next_state, rest, trace, depth, greedy, path)
        if tail is None:
            if greedy:
                trace.record("condition_failed",
                             f"greedy stops after {task}; remaining tasks failed",
                             depth)
            else:
                trace.record("backtrack", f"remaining tasks failed after {task}", depth)
            return None
        return [task] + tail

    methods = METHODS.get(task)
    if methods is None:
        trace.record("condition_failed", f"unknown task: {task!r}", depth)
        return None

    trace.record("expand", task, depth)
    for method in methods:
        subtasks = method(state)
        name = getattr(method, "__name__", repr(method))
        if subtasks is None:
            trace.record("condition_failed", f"{task}: {name} not applicable", depth + 1)
            continue
        trace.record("method", f"{task} -> {name}: {subtasks}", depth + 1)
        result = _solve(state, list(subtasks) + rest, trace, depth + 1, greedy, path)
        if result is not None:
            return result
        if greedy:
            trace.record("condition_failed",
                         f"{task}: greedy commits to {name}; not trying later methods",
                         depth)
            return None
        trace.record("backtrack", f"{task}: {name} failed; trying next method", depth)
    return None


def plan(state: State, tasks: list[str], trace: Trace) -> list[str] | None:
    """Return a primitive plan, or ``None`` when no decomposition works."""
    task_list = list(tasks)
    result = _solve(state, task_list, trace, 0, False, frozenset())
    if result is None:
        trace.record("plan", f"failure for tasks {task_list!r}", 0)
    else:
        trace.record("plan", f"solved {task_list!r} -> {result}", 0)
    return result


def plan_greedy(state: State, tasks: list[str], trace: Trace) -> list[str] | None:
    """Same method order as :func:`plan`, but never revisits a method choice.

    The first applicable method for each compound task is committed to.  If a
    later subtask fails, the whole plan fails instead of backtracking.  This
    intentionally shows why local feasibility is not mission success.
    """
    task_list = list(tasks)
    result = _solve(state, task_list, trace, 0, True, frozenset())
    if result is None:
        trace.record("plan", f"greedy failure for tasks {task_list!r}", 0)
    else:
        trace.record("plan", f"greedy solved {task_list!r} -> {result}", 0)
    return result
