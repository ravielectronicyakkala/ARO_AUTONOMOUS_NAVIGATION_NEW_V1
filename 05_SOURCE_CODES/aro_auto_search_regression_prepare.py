from pathlib import Path
import hashlib

root = Path("/home/airobat")

old_hash = "24cff777eb0771863040a9837c9d2cf17e87eea6f9fe7ae5bd3a55b2f18b549c"
new_hash = "c6f9940766165012356615ea06e86ea2f463c17d9fef08463d530b74610cac16"

source = root / "aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"

assert hashlib.sha256(source.read_bytes()).hexdigest() == new_hash

tests = {
    "offline": "aro_auto_search_offline_test.py",
    "worker": "aro_auto_search_worker_test.py",
    "reconnect": "aro_auto_search_reconnect_test.py",
    "recovery": "aro_auto_search_recovery_test.py"
}

def replace_once(text, old, new):
    assert text.count(old) == 1, "Patch anchor mismatch"
    return text.replace(old, new, 1)

prepared = []
original_hashes = {}

for kind, filename in tests.items():

    original = root / filename
    target = root / filename.replace(
        "_test.py",
        "_regression_test.py"
    )

    original_hashes[original] = hashlib.sha256(
        original.read_bytes()
    ).hexdigest()

    s = original.read_text()

    s = replace_once(s, old_hash, new_hash)

    if kind == "worker":

        s = replace_once(
            s,
            'env = {\n',
            'env = {\n'
            '    "esp_lock": threading.Lock(),\n'
            '    "esp_connection_generation": 0,\n'
        )

    if kind == "reconnect":

        s = replace_once(
            s,
            'env = {\n',
            'env = {\n'
            '    "esp_connection_generation": 0,\n'
        )

    if kind == "recovery":

        s = replace_once(
            s,
            '    "auto_search_generation",',
            '    "auto_search_generation",\n'
            '    "esp_connection_generation",'
        )

    compile(s, str(target), "exec")

    if target.exists():
        assert target.read_text() == s, (
            "Existing regression file mismatch: "
            + str(target)
        )

    prepared.append((kind, target, s))

print("=== ARO-0008.5.3.3.6.5 ===")

for kind, target, s in prepared:

    if not target.exists():
        with target.open("x") as f:
            f.write(s)

    assert target.read_text() == s

    print(kind.upper() + " REGRESSION COPY: PASS")
    print("FILE:", target)
    print(
        "SHA256:",
        hashlib.sha256(target.read_bytes()).hexdigest()
    )
    print("SYNTAX: PASS")

for original, expected in original_hashes.items():
    assert hashlib.sha256(
        original.read_bytes()
    ).hexdigest() == expected

assert hashlib.sha256(
    source.read_bytes()
).hexdigest() == new_hash

print("==============================")
print("REGRESSION COPIES: 4/4")
print("ORIGINAL TEST SCRIPTS UNCHANGED: PASS")
print("DEVELOPMENT SOURCE UNCHANGED: PASS")
print("TEST EXPECTATIONS CHANGED: NO")
print("TEST EXECUTION: NO")
print("REGRESSION PREPARATION PASS")