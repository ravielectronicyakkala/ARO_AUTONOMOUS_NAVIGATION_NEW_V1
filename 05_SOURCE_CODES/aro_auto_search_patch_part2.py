from pathlib import Path
import hashlib

root = Path("/home/airobat")
original = root / "aro_live_SMART_CLASSROOM_V2_DEV.py"
dev = root / "aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"

original_hash = "60f18a977a80067007da05c9b65fda8536bc6d2a52f659866b941660254233fb"
dev_hash = "e403c75a7e531cd4d18f5344bdf0fe18a7777256fe2cbe919aa9cb096ca54f5b"

assert hashlib.sha256(original.read_bytes()).hexdigest() == original_hash
assert hashlib.sha256(dev.read_bytes()).hexdigest() == dev_hash

s = dev.read_text()

def replace_once(old, new):
    global s
    assert s.count(old) == 1, "Patch anchor mismatch: " + old[:60]
    s = s.replace(old, new, 1)

replace_once(
    "AUTO_SEARCH_ENABLED = False\n",
    """AUTO_SEARCH_ENABLED = False
auto_search_lock = threading.Lock()
auto_search_generation = 0
auto_search_stop_pending = True

def set_auto_search(enabled):
    global AUTO_SEARCH_ENABLED
    global auto_search_generation
    global auto_search_stop_pending

    with auto_search_lock:
        AUTO_SEARCH_ENABLED = enabled
        auto_search_generation += 1

        if enabled:
            print("[AUTO SEARCH] ENABLED", flush=True)
        else:
            auto_search_stop_pending = True
            if send_head_command("TRACK_STOP"):
                auto_search_stop_pending = False
                print("[AUTO SEARCH] OFF - STOP SENT", flush=True)
            else:
                print("[AUTO SEARCH] OFF - STOP PENDING", flush=True)

"""
)

replace_once(
    "    confirmation_stop_sent = False\n\n    while not face_track_stop.is_set():",
    """    confirmation_stop_sent = False
    seen_search_generation = -1

    while not face_track_stop.is_set():
        global auto_search_stop_pending

        with auto_search_lock:
            if seen_search_generation != auto_search_generation:
                search_up_sent = False
                seen_search_generation = auto_search_generation

            if auto_search_stop_pending:
                if send_head_command("TRACK_STOP"):
                    auto_search_stop_pending = False
"""
)

replace_once(
    """                if not search_up_sent:
                    print("[FACE SEARCH V2] FACE_SEARCH_UP", flush=True)
                    if not FACE_TRACK_ENABLED or send_head_command("FACE_SEARCH_UP"):
                        search_up_sent = True""",
    """                with auto_search_lock:
                    if not AUTO_SEARCH_ENABLED:
                        search_up_sent = False
                    elif not auto_search_stop_pending and not search_up_sent:
                        print("[FACE SEARCH V2] FACE_SEARCH_UP", flush=True)
                        if not FACE_TRACK_ENABLED or send_head_command("FACE_SEARCH_UP"):
                            search_up_sent = True"""
)

replace_once(
    """                    head_command = parse_head_command(
                        head_text
                    )""",
    """                    if drive_text == "auto search off":
                        set_auto_search(False)
                        state["last_activity"] = time.monotonic()
                        continue

                    if drive_text == "auto search on":
                        if not teacher_enabled:
                            set_auto_search(True)
                        else:
                            print("[TEACHER] Auto search ON ignored")
                        state["last_activity"] = time.monotonic()
                        continue

                    head_command = parse_head_command(
                        head_text
                    )"""
)

compile(s, str(dev), "exec")
dev.write_text(s)

print("=== ARO-0008.5.3.3.3 ===")
print("AUTO SEARCH ON/OFF LOGIC: ADDED")
print("DEFAULT OFF: CONFIGURED")
print("AUTO SEARCH RESTART BLOCK: ADDED")
print("THREAD LOCK: ADDED")
print("STOP RETRY LOGIC: ADDED")
print("PYTHON SYNTAX: PASS")
print("ORIGINAL SHA256:", hashlib.sha256(original.read_bytes()).hexdigest())
print("DEVELOPMENT SHA256:", hashlib.sha256(dev.read_bytes()).hexdigest())
print("DEVELOPMENT PATCH PART 2 PASS")