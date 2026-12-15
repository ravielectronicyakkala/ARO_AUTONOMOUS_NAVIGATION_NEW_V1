from pathlib import Path
import hashlib

root = Path("/home/airobat")

original = root / "aro_live_SMART_CLASSROOM_V2_DEV.py"
dev = root / "aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"

original_hash = "60f18a977a80067007da05c9b65fda8536bc6d2a52f659866b941660254233fb"
dev_hash = "24cff777eb0771863040a9837c9d2cf17e87eea6f9fe7ae5bd3a55b2f18b549c"

assert hashlib.sha256(original.read_bytes()).hexdigest() == original_hash
assert hashlib.sha256(dev.read_bytes()).hexdigest() == dev_hash

s = dev.read_text()

def replace_once(old, new):
    global s
    assert s.count(old) == 1, "Patch anchor mismatch"
    s = s.replace(old, new, 1)

replace_once(
    "def connect_esp():\n    global esp_serial",
    "esp_connection_generation = 0\n\n"
    "def connect_esp():\n"
    "    global esp_serial\n"
    "    global esp_connection_generation"
)

replace_once(
    """            print("[AUTO SEARCH] CONNECTION STOP SENT", flush=True)""",
    """            esp_connection_generation += 1
            print("[AUTO SEARCH] CONNECTION STOP SENT", flush=True)
            print(
                "[AUTO SEARCH] CONNECTION GENERATION:",
                esp_connection_generation,
                flush=True
            )"""
)

replace_once(
    "    seen_search_generation = -1",
    "    seen_search_generation = -1\n"
    "    seen_connection_generation = -1"
)

replace_once(
    """        with auto_search_lock:
            if seen_search_generation != auto_search_generation:""",
    """        with auto_search_lock:
            with esp_lock:
                connection_generation = esp_connection_generation

            if seen_connection_generation != connection_generation:
                seen_connection_generation = connection_generation
                search_up_sent = False

            if seen_search_generation != auto_search_generation:"""
)

compile(s, str(dev), "exec")

backup = root / "aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV_BEFORE_PART4.py"

if backup.exists():
    assert hashlib.sha256(backup.read_bytes()).hexdigest() == dev_hash
else:
    with backup.open("xb") as f:
        f.write(dev.read_bytes())

assert hashlib.sha256(backup.read_bytes()).hexdigest() == dev_hash

dev.write_text(s)

print("=== ARO-0008.5.3.3.6.4 ===")
print("PRE-PATCH BACKUP: PASS")
print("CONNECTION GENERATION COUNTER: ADDED")
print("WORKER CONNECTION CHANGE DETECTION: ADDED")
print("SEARCH FLAG RESET ON RECONNECT: ADDED")
print("PYTHON SYNTAX: PASS")
print("ORIGINAL SHA256:", hashlib.sha256(original.read_bytes()).hexdigest())
print("DEVELOPMENT SHA256:", hashlib.sha256(dev.read_bytes()).hexdigest())
print("DEVELOPMENT PATCH PART 4 PASS")