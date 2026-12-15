import ast
import threading
import hashlib
from pathlib import Path

source = Path(
    "/home/airobat/aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"
)

expected = "c6f9940766165012356615ea06e86ea2f463c17d9fef08463d530b74610cac16"

assert hashlib.sha256(source.read_bytes()).hexdigest() == expected

tree = ast.parse(source.read_text())

commands = []
results = []
failures = []

mock_success = True

def mock_send(command):
    commands.append(command)
    return mock_success

env = {
    "threading": threading,
    "send_head_command": mock_send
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
        if node.name == "set_auto_search":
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

print("=== ARO-0008.5.3.3.5 OFFLINE TEST ===")

check(
    "DEFAULT OFF",
    env["AUTO_SEARCH_ENABLED"] is False
)

check(
    "STARTUP STOP PENDING",
    env["auto_search_stop_pending"] is True
)

env["set_auto_search"](True)

check(
    "AUTO SEARCH ON",
    env["AUTO_SEARCH_ENABLED"] is True
)

env["set_auto_search"](False)

check(
    "AUTO SEARCH OFF",
    env["AUTO_SEARCH_ENABLED"] is False
)

check(
    "STOP COMMAND SENT",
    commands[-1:] == ["TRACK_STOP"]
)

check(
    "STOP PENDING CLEARED",
    env["auto_search_stop_pending"] is False
)

mock_success = False

env["set_auto_search"](False)

check(
    "FAILED STOP REMAINS PENDING",
    env["auto_search_stop_pending"] is True
)

mock_success = True

env["set_auto_search"](False)

check(
    "STOP RESEND SUCCESS",
    env["auto_search_stop_pending"] is False
)

generation = env["auto_search_generation"]

env["set_auto_search"](True)

check(
    "SEARCH GENERATION UPDATED",
    env["auto_search_generation"] == generation + 1
)

env["set_auto_search"](False)

check(
    "FINAL STATE OFF",
    env["AUTO_SEARCH_ENABLED"] is False
)

print("==============================")
print("PASSED:", len(results))
print("FAILED:", len(failures))
print("REAL SERIAL PORT USED: NO")
print("ROBOT HARDWARE USED: NO")
print("SERVICE RESTART: NO")

if failures:
    print("OFFLINE CONTROL TEST: FAIL")
    raise SystemExit(1)

print("OFFLINE CONTROL TEST: PASS")