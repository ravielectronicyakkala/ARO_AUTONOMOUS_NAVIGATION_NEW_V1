import ast
import io
import json
import threading
import hashlib
from pathlib import Path
from types import SimpleNamespace

source = Path(
    "/home/airobat/aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"
)

expected = "c6f9940766165012356615ea06e86ea2f463c17d9fef08463d530b74610cac16"

assert hashlib.sha256(source.read_bytes()).hexdigest() == expected

tree = ast.parse(source.read_text())

commands = []
failures = []
results = []
mock_responses = []
current_state = "SEARCH_UP"
iterations = 0

class MockEvent:
    def is_set(self):
        return iterations >= 3

    def wait(self, interval):
        global iterations
        iterations += 1

def mock_send(command):
    commands.append(command)

    if mock_responses:
        return mock_responses.pop(0)

    return True

def mock_open(*args, **kwargs):
    return io.StringIO(json.dumps({
        "state": current_state,
        "timestamp": 100.0
    }))

env = {
    "esp_lock": threading.Lock(),
    "esp_connection_generation": 0,
    "threading": threading,
    "json": json,
    "time": SimpleNamespace(
        time=lambda: 100.0,
        monotonic=lambda: 100.0
    ),
    "open": mock_open,
    "send_head_command": mock_send,
    "face_track_stop": MockEvent(),
    "face_track_pause_until": 0.0,
    "FACE_TRACK_ENABLED": True,
    "FACE_TRACK_STATE_FILE": "/mock/state.json",
    "FACE_TRACK_MAX_AGE": 1.5,
    "FACE_TRACK_INTERVAL": 0.4
}

names = {
    "AUTO_SEARCH_ENABLED",
    "auto_search_lock",
    "auto_search_generation",
    "auto_search_stop_pending"
}

nodes = []

for node in tree.body:
    if isinstance(node, ast.Assign):
        if any(
            isinstance(t, ast.Name) and t.id in names
            for t in node.targets
        ):
            nodes.append(node)

    elif isinstance(node, ast.FunctionDef):
        if node.name in {
            "set_auto_search",
            "face_tracking_worker"
        }:
            nodes.append(node)

module = ast.Module(body=nodes, type_ignores=[])

exec(compile(module, str(source), "exec"), env)

def check(name, condition):
    if condition:
        results.append(name)
        print(name + ": PASS")
    else:
        failures.append(name)
        print(name + ": FAIL")

def reset(enabled=False, pending=False, state="SEARCH_UP"):
    global iterations
    global current_state

    iterations = 0
    current_state = state

    commands.clear()
    mock_responses.clear()

    env["AUTO_SEARCH_ENABLED"] = enabled
    env["auto_search_stop_pending"] = pending
    env["auto_search_generation"] = 0

def run_worker():
    env["face_tracking_worker"]()

print("=== ARO-0008.5.3.3.6 WORKER TEST ===")

reset(False, True)
run_worker()

check(
    "STARTUP STOP",
    commands == ["TRACK_STOP"]
)

reset(False, False)
run_worker()

check(
    "OFF BLOCKS AUTO SEARCH",
    "FACE_SEARCH_UP" not in commands
)

reset(True, False)
run_worker()

check(
    "ON STARTS AUTO SEARCH",
    "FACE_SEARCH_UP" in commands
)

check(
    "NO DUPLICATE SEARCH COMMAND",
    commands.count("FACE_SEARCH_UP") == 1
)

reset(False, True)
mock_responses.extend([False, True])
run_worker()

check(
    "AUTOMATIC STOP RETRY",
    commands == ["TRACK_STOP", "TRACK_STOP"]
)

check(
    "RETRY CLEARS PENDING",
    env["auto_search_stop_pending"] is False
)

reset(True, True)
mock_responses.extend([False, False, False])
run_worker()

check(
    "PENDING STOP BLOCKS SEARCH",
    "FACE_SEARCH_UP" not in commands
)

reset(True, True)
run_worker()

check(
    "STOP BEFORE SEARCH",
    commands[:2] == ["TRACK_STOP", "FACE_SEARCH_UP"]
)

reset(False, False, "LEFT/CENTER")
run_worker()

check(
    "FACE TRACKING WITH SEARCH OFF",
    "TRACK_LEFT" in commands
)

reset(True, False, "FACE_CONFIRMING")
run_worker()

check(
    "FACE CONFIRMATION STOP",
    "TRACK_STOP" in commands
)

reset(False, False, "CENTER/CENTER")
run_worker()

check(
    "CENTERED FACE STOP",
    "TRACK_STOP" in commands
)

reset(False, False, "NO_FACE")
run_worker()

check(
    "TEMPORARY FACE LOSS STOP",
    "TRACK_STOP" in commands
)

allowed = {
    "TRACK_STOP",
    "FACE_SEARCH_UP",
    "TRACK_LEFT",
    "TRACK_RIGHT",
    "TRACK_UP",
    "TRACK_DOWN",
    "HEAD_CENTER"
}

check(
    "FINAL SCENARIO HEAD COMMANDS ONLY",
    all(command in allowed for command in commands)
)

print("==============================")
print("PASSED:", len(results))
print("FAILED:", len(failures))
print("REAL SERIAL PORT USED: NO")
print("ROBOT HARDWARE USED: NO")
print("SERVICE RESTART: NO")

if failures:
    print("OFFLINE WORKER TEST: FAIL")
    raise SystemExit(1)

print("OFFLINE WORKER TEST: PASS")