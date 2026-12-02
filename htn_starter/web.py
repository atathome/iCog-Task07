"""Local HTTP + canvas interface for the Python HTN planner.

All planning, action effects, validation, and scenario loading stay here in
Python.  The browser receives only state snapshots and plan/trace text; the
JavaScript never re-implements world rules.
"""
import argparse
from dataclasses import asdict, fields
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from urllib.parse import urlparse

from .actions import ACTIONS, apply_action
from .domain import METHODS
from .missions import MISSIONS
from .planner import plan, plan_greedy
from .scenarios import load_scenario
from .trace import Trace
from .validation import PlanValidationError, validate_plan
from .world import State

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCENARIO_DIR = PROJECT_ROOT / "scenarios"
WEB_DIR = Path(__file__).resolve().parent / "web"
STATE_FIELDS = {field.name for field in fields(State)}


def list_scenarios() -> list[dict]:
    scenarios = []
    for path in sorted(SCENARIO_DIR.glob("*.json")):
        scenario = load_scenario(path)
        scenarios.append({
            "file": path.name,
            "name": scenario.name,
            "expected_solvable": scenario.expected_solvable,
            "state": asdict(scenario.state),
        })
    return scenarios


def mission_catalog() -> list[dict]:
    return [
        {"id": name, "description": data["description"]}
        for name, data in MISSIONS.items()
    ]


def parse_state(raw) -> State:
    if not isinstance(raw, dict):
        raise ValueError("state must be a JSON object")
    keys = set(raw)
    missing = sorted(STATE_FIELDS - keys)
    extra = sorted(keys - STATE_FIELDS)
    if missing or extra:
        parts = []
        if missing:
            parts.append("missing: " + ", ".join(missing))
        if extra:
            parts.append("unexpected: " + ", ".join(extra))
        raise ValueError("invalid state fields (" + "; ".join(parts) + ")")
    try:
        return State(**raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"invalid state: {exc}") from exc


def build_plan_response(raw_state, mission: str = "retrieve_supplies",
                        greedy: bool = False) -> dict:
    if not isinstance(mission, str) or mission not in MISSIONS:
        raise ValueError(f"unknown mission: {mission!r}")
    if not isinstance(greedy, bool):
        raise ValueError("greedy must be a boolean")
    state = parse_state(raw_state)
    mission_data = MISSIONS[mission]
    goal = mission_data["goal"]
    trace = Trace()
    planner_fn = plan_greedy if greedy else plan
    result = planner_fn(state, list(mission_data["tasks"]), trace)

    payload = {
        "mission": mission,
        "greedy": greedy,
        "solved": result is not None,
        "valid": False,
        "plan": result,
        "steps": [],
        "initial_state": asdict(state),
        "final_state": asdict(state),
        "goal_satisfied": False,
        "trace": trace.render(),
        "error": None,
    }
    if result is None:
        payload["error"] = "planner reported failure (None)"
        payload["goal_satisfied"] = goal(state)
        return payload

    try:
        final_state = validate_plan(state, result, goal=goal)
    except PlanValidationError as exc:
        payload["error"] = f"invalid plan: {exc}"
        return payload

    current = state
    steps = []
    for index, action in enumerate(result, 1):
        before = current
        current = apply_action(current, action)
        steps.append({
            "index": index,
            "action": action,
            "before": asdict(before),
            "after": asdict(current),
        })

    payload.update({
        "valid": True,
        "steps": steps,
        "final_state": asdict(final_state),
        "goal_satisfied": goal(final_state),
    })
    return payload


class Handler(BaseHTTPRequestHandler):
    server_version = "HTNIsland/1.0"

    def log_message(self, fmt, *args):
        print(f"{self.address_string()} - {fmt % args}")

    def _send_bytes(self, body: bytes, content_type: str, status: int = 200):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, data, status: int = 200):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status)

    def _send_error_json(self, message: str, status: int = 400):
        self._send_json({"error": message}, status)

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/api/scenarios":
            try:
                self._send_json({
                    "scenarios": list_scenarios(),
                    "missions": mission_catalog(),
                    "actions": sorted(ACTIONS),
                    "compound_tasks": sorted(METHODS),
                })
            except (OSError, ValueError, TypeError) as exc:
                self._send_error_json(f"could not load scenarios: {exc}", 500)
            return

        static_files = {
            "/": "index.html",
            "/index.html": "index.html",
            "/app.js": "app.js",
            "/style.css": "style.css",
        }
        filename = static_files.get(path)
        if filename is None:
            self._send_error_json("not found", 404)
            return
        target = WEB_DIR / filename
        try:
            body = target.read_bytes()
        except OSError:
            self._send_error_json(f"missing web asset: {filename}", 500)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in ("application/javascript",):
            content_type += "; charset=utf-8"
        self._send_bytes(body, content_type)

    def do_POST(self):
        path = urlparse(self.path).path
        if path != "/api/plan":
            self._send_error_json("not found", 404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._send_error_json("invalid Content-Length", 400)
            return
        if length <= 0 or length > 1_000_000:
            self._send_error_json("request body must be a small JSON object", 400)
            return
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
            if not isinstance(body, dict):
                raise ValueError("request body must be a JSON object")
            response = build_plan_response(
                body.get("state"),
                mission=body.get("mission", "retrieve_supplies"),
                greedy=body.get("greedy", False),
            )
        except (UnicodeDecodeError, json.JSONDecodeError, ValueError, TypeError) as exc:
            self._send_error_json(str(exc), 400)
            return
        self._send_json(response)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Serve the HTN island canvas interface.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)

    server = ThreadingHTTPServer((args.host, args.port), Handler)
    print(f"HTN island planner: http://{args.host}:{args.port}")
    print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
