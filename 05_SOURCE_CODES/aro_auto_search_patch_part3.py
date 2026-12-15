from pathlib import Path
import hashlib

root = Path("/home/airobat")
original = root / "aro_live_SMART_CLASSROOM_V2_DEV.py"
dev = root / "aro_live_SMART_CLASSROOM_V2_AUTO_SEARCH_DEV.py"

original_hash = "60f18a977a80067007da05c9b65fda8536bc6d2a52f659866b941660254233fb"
dev_hash = "0b7c73e15e70c0a99e0993fb06e86c547ac9596287c386b8afb28a44c79cde14"

assert hashlib.sha256(original.read_bytes()).hexdigest() == original_hash
assert hashlib.sha256(dev.read_bytes()).hexdigest() == dev_hash

s = dev.read_text()

def replace_once(old, new):
    global s
    assert s.count(old) == 1, "Patch anchor mismatch"
    s = s.replace(old, new, 1)

replace_once(
    """            reset_receiver_buffer()
            print(f"[ESP] Connected: {ESP_PORT}")""",
    """            reset_receiver_buffer()

            # Stop any previous surrounding scan after reconnect.
            stop_data = b"TRACK_STOP\\n"
            if esp_serial.write(stop_data) != len(stop_data):
                raise IOError("Incomplete startup STOP write")

            esp_serial.flush()
            print("[AUTO SEARCH] CONNECTION STOP SENT", flush=True)

            print(f"[ESP] Connected: {ESP_PORT}")"""
)

replace_once(
    """        except Exception as e:
            esp_serial = None
            print(f"[ESP] Not connected: {e}")""",
    """        except Exception as e:
            try:
                if esp_serial is not None:
                    esp_serial.close()
            except Exception:
                pass

            esp_serial = None
            print(f"[ESP] Not connected: {e}")"""
)

replace_once(
    """            esp_serial.write((command + "\\n").encode("utf-8"))
            esp_serial.flush()""",
    """            payload = (command + "\\n").encode("utf-8")
            if esp_serial.write(payload) != len(payload):
                raise IOError("Incomplete head command write")

            esp_serial.flush()"""
)

compile(s, str(dev), "exec")
dev.write_text(s)

print("=== ARO-0008.5.3.3.4 ===")
print("STARTUP STOP WRITE: ADDED")
print("RECONNECTION STOP WRITE: ADDED")
print("SERIAL PARTIAL WRITE CHECK: ADDED")
print("SERIAL ERROR CLEANUP: ADDED")
print("PYTHON SYNTAX: PASS")
print("ORIGINAL SHA256:", hashlib.sha256(original.read_bytes()).hexdigest())
print("DEVELOPMENT SHA256:", hashlib.sha256(dev.read_bytes()).hexdigest())
print("DEVELOPMENT PATCH PART 3 PASS")