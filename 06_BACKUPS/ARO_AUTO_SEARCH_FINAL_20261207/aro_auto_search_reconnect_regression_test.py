import ast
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

results = []
failures = []
connections = []
writes = []

partial_next = False
fail_next = False

class MockSerial:
    def __init__(self, *args, **kwargs):
        self.is_open = True
        connections.append(self)

    def reset_input_buffer(self):
        pass

    def write(self, data):
        global partial_next
        global fail_next

        if not self.is_open:
            raise IOError("Mock serial closed")

        writes.append(data)

        if fail_next:
            fail_next = False
            raise IOError("Mock serial failure")

        if partial_next:
            partial_next = False
            return len(data) - 1

        return len(data)

    def flush(self):
        pass

    def close(self):
        self.is_open = False

env = {
    "esp_connection_generation": 0,
    "esp_serial": None,
    "esp_lock": threading.Lock(),
    "ESP_PORT": "/mock/serial",
    "ESP_BAUD": 115200,
    "ESP_BAUDRATE": 115200,
    "serial": SimpleNamespace(Serial=MockSerial),
    "time": SimpleNamespace(sleep=lambda seconds: None),
    "reset_receiver_buffer": lambda: None
}

nodes = [
    node for node in tree.body
    if isinstance(node, ast.FunctionDef)
    and node.name in {
        "connect_esp",
        "close_esp",
        "send_head_command"
    }
]

assert len(nodes) == 3

module = ast.Module(body=nodes, type_ignores=[])

exec(compile(module, str(source), "exec"), env)

def check(name, condition):
    if condition:
        results.append(name)
        print(name + ": PASS")
    else:
        failures.append(name)
        print(name + ": FAIL")

def reset():
    global partial_next
    global fail_next

    env["close_esp"]()
    connections.clear()
    writes.clear()
    partial_next = False
    fail_next = False

connect = env["connect_esp"]
close = env["close_esp"]
send = env["send_head_command"]

print("=== ARO-0008.5.3.3.6.2 RECONNECTION TEST ===")

reset()

check("STARTUP CONNECTION", connect() is True)

check(
    "STARTUP STOP WRITE",
    writes == [b"TRACK_STOP\n"]
)

check(
    "EXISTING CONNECTION REUSED",
    connect() is True and len(connections) == 1
)

close()
writes.clear()

check("SERIAL RECONNECTION", connect() is True)

check(
    "RECONNECTION STOP WRITE",
    writes == [b"TRACK_STOP\n"]
)

reset()

check(
    "STOP BEFORE HEAD COMMAND",
    send("FACE_SEARCH_UP") is True
    and writes == [
        b"TRACK_STOP\n",
        b"FACE_SEARCH_UP\n"
    ]
)

reset()
partial_next = True

check(
    "STARTUP PARTIAL WRITE REJECTED",
    connect() is False
)

check(
    "STARTUP ERROR CLEANUP",
    env["esp_serial"] is None
    and bool(connections)
    and not connections[-1].is_open
)

reset()
fail_next = True

check(
    "STARTUP WRITE FAILURE REJECTED",
    connect() is False
)

check(
    "STARTUP FAILURE CONNECTION CLOSED",
    env["esp_serial"] is None
    and bool(connections)
    and not connections[-1].is_open
)

reset()
assert connect() is True
partial_next = True

check(
    "HEAD PARTIAL WRITE REJECTED",
    send("FACE_SEARCH_UP") is False
)

check(
    "HEAD WRITE ERROR CLEANUP",
    env["esp_serial"] is None
    and not connections[-1].is_open
)

writes.clear()

check(
    "RECOVERY STOP BEFORE SEARCH",
    send("FACE_SEARCH_UP") is True
    and writes == [
        b"TRACK_STOP\n",
        b"FACE_SEARCH_UP\n"
    ]
)

reset()
assert connect() is True
fail_next = True

check(
    "HEAD WRITE FAILURE REJECTED",
    send("TRACK_STOP") is False
)

check(
    "HEAD FAILURE CONNECTION CLOSED",
    env["esp_serial"] is None
    and not connections[-1].is_open
)

close()

print("==============================")
print("PASSED:", len(results))
print("FAILED:", len(failures))
print("REAL SERIAL PORT USED: NO")
print("ROBOT HARDWARE USED: NO")
print("SERVICE RESTART: NO")

if failures:
    print("OFFLINE RECONNECTION TEST: FAIL")
    raise SystemExit(1)

print("OFFLINE RECONNECTION TEST: PASS")