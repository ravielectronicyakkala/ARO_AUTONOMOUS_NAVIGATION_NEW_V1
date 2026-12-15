import ast
import io
import json
import hashlib
import threading
from pathlib import Path
from types import SimpleNamespace

source = Path(
    "/home/airobat/aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"
)

expected = "c6f9940766165012356615ea06e86ea2f463c17d9fef08463d530b74610cac16"

assert hashlib.sha256(source.read_bytes()).hexdigest() == expected

tree = ast.parse(source.read_text())

writes = []
connections = []
results = []
failures = []

iterations = 0
reconnect_result = None

class MockSerial:
    def __init__(self, *args, **kwargs):
        self.is_open = True
        connections.append(self)

    def reset_input_buffer(self):
        pass

    def write(self, data):
        if not self.is_open:
            raise IOError("Mock serial closed")

        writes.append(data)
        return len(data)

    def flush(self):
        pass

    def close(self):
        self.is_open = False

class MockEvent:
    def is_set(self):
        return iterations >= 5

    def wait(self, interval):
        global iterations
        global reconnect_result

        iterations += 1

        if iterations == 1:
            print("[TEST] SIMULATED SERIAL DISCONNECT")

            env["close_esp"]()

            print("[TEST] SIMULATED SERIAL RECONNECT")

            reconnect_result = env["connect_esp"]()

def mock_open(*args, **kwargs):
    return io.StringIO(json.dumps({
        "state": "SEARCH_UP",
        "timestamp": 100.0
    }))

env = {
    "threading": threading,
    "json": json,
    "esp_serial": None,
    "esp_lock": threading.Lock(),
    "ESP_PORT": "/mock/serial",
    "ESP_BAUD": 115200,
    "ESP_BAUDRATE": 115200,
    "serial": SimpleNamespace(Serial=MockSerial),
    "time": SimpleNamespace(
        sleep=lambda seconds: None,
        time=lambda: 100.0,
        monotonic=lambda: 100.0
    ),
    "reset_receiver_buffer": lambda: None,
    "open": mock_open,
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
    "esp_connection_generation",
    "auto_search_stop_pending"
}

functions = {
    "connect_esp",
    "close_esp",
    "send_head_command",
    "set_auto_search",
    "face_tracking_worker"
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
        if node.name in functions:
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

def reset(enabled):
    global iterations
    global reconnect_result

    env["close_esp"]()

    iterations = 0
    reconnect_result = None

    writes.clear()
    connections.clear()

    env["AUTO_SEARCH_ENABLED"] = enabled
    env["auto_search_generation"] = 0
    env["auto_search_stop_pending"] = False

    assert env["connect_esp"]() is True

print("=== ARO-0008.5.3.3.6.3 RECOVERY TEST ===")

reset(True)

env["face_tracking_worker"]()

check(
    "INITIAL AUTO SEARCH STARTED",
    b"FACE_SEARCH_UP\n" in writes
)

check(
    "SERIAL RECONNECTION SUCCESS",
    reconnect_result is True
    and len(connections) == 2
)

check(
    "RECONNECTION STOP SENT",
    writes.count(b"TRACK_STOP\n") == 2
)

check(
    "ON MODE PRESERVED",
    env["AUTO_SEARCH_ENABLED"] is True
)

check(
    "AUTOMATIC SEARCH RECOVERY",
    writes == [
        b"TRACK_STOP\n",
        b"FACE_SEARCH_UP\n",
        b"TRACK_STOP\n",
        b"FACE_SEARCH_UP\n"
    ]
)

print("ON MODE COMMAND HISTORY:")

for command in writes:
    print(command.decode().strip())

reset(False)

env["face_tracking_worker"]()

check(
    "OFF MODE RECONNECTION SUCCESS",
    reconnect_result is True
    and len(connections) == 2
)

check(
    "OFF MODE PRESERVED",
    env["AUTO_SEARCH_ENABLED"] is False
)

check(
    "OFF MODE BLOCKS SEARCH AFTER RECONNECT",
    b"FACE_SEARCH_UP\n" not in writes
)

env["close_esp"]()

print("==============================")
print("PASSED:", len(results))
print("FAILED:", len(failures))
print("REAL SERIAL PORT USED: NO")
print("ROBOT HARDWARE USED: NO")
print("SERVICE RESTART: NO")

if failures:
    print("AUTOMATIC RECOVERY TEST: FAIL")
    raise SystemExit(1)

print("AUTOMATIC RECOVERY TEST: PASS")