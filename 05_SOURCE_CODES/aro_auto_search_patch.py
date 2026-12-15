from pathlib import Path
import hashlib

root = Path("/home/airobat")

original = root / "aro_live_SMART_CLASSROOM_V2_DEV.py"
dev = root / "aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"

expected = "60f18a977a80067007da05c9b65fda8536bc6d2a52f659866b941660254233fb"

assert hashlib.sha256(original.read_bytes()).hexdigest() == expected
assert hashlib.sha256(dev.read_bytes()).hexdigest() == expected

s = dev.read_text()

changes = [
    (
        "FACE_TRACK_ENABLED = True\n",
        "FACE_TRACK_ENABLED = True\nAUTO_SEARCH_ENABLED = False\n"
    ),
    (
        '    "robot stop",\n    "[unk]"',
        '    "robot stop",\n'
        '    "auto search on",\n'
        '    "auto search off",\n'
        '    "[unk]"'
    )
]

for old, new in changes:
    assert s.count(old) == 1, "Patch anchor mismatch"
    s = s.replace(old, new, 1)

compile(s, str(dev), "exec")

dev.write_text(s)

print("=== ARO-0008.5.3.3.2 ===")
print("DEFAULT AUTO SEARCH: OFF")
print("VOICE GRAMMAR: ON/OFF ADDED")
print("PYTHON SYNTAX: PASS")
print("ORIGINAL SHA256:", hashlib.sha256(original.read_bytes()).hexdigest())
print("DEVELOPMENT SHA256:", hashlib.sha256(dev.read_bytes()).hexdigest())
print("DEVELOPMENT PATCH PART 1 PASS")