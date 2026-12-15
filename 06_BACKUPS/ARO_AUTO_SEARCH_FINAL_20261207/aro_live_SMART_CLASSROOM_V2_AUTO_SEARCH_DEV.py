import os
import sys
import time
import json
import asyncio
import subprocess
import threading

import serial
import sys
sys.path.insert(0, "/home/airobat")
from electronics_teacher.teacher_mode import build_instruction, detect_teacher_command
from aro_serial_diagnostic import receive_available, reset_receiver_buffer

import vosk
from google import genai
from google.genai import types

# ============================================================
# ARO ROBOT VOICE + ESP32-S3 HEAD CONTROL
# ============================================================

# ---------- GEMINI ----------
GEMINI_MODEL = "gemini-3.8-live"
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY")

# ---------- AUDIO ----------
MIC_DEVICE = "plughw:CARD=Device,DEV=0"
SPEAKER_DEVICE = "plughw:CARD=MAX98357A,DEV=0"
STOP_AUDIO_FILE = "/home/airobat/airobat_voice/stop_message.wav"
SAMPLE_RATE = 16000
CHUNK_BYTES = 1600

# ---------- VOICE SETTINGS ----------
VOICE_NAME = "Algenib"

# More reliable idle/stop behavior
SILENCE_TIMEOUT = 8.0
MIC_RESUME_DELAY = 0.5
VOICE_LEVEL = 1100
SPEECH_CONFIRM_CHUNKS = 3
WAKE_COOLDOWN = 2.0
BOT_SPEAKING_WATCHDOG = 30.0

# ---------- VOSK ----------
VOSK_MODEL = "vosk-model-small-en-us-0.15"
WAKE_WORDS = {"aro", "aero"}

# ---------- ESP32-S3 ----------
ESP_PORT = "/dev/serial/by-id/usb-Espressif_USB_JTAG_serial_debug_unit_28:84:85:8A:26:C8-if00"
ESP_BAUD = 115200

# Persistent serial connection
esp_serial = None
esp_lock = threading.Lock()

# ============================================================
# ESP32-S3 SERIAL
# ============================================================

esp_connection_generation = 0

def connect_esp():
    global esp_serial
    global esp_connection_generation

    with esp_lock:
        if esp_serial is not None and esp_serial.is_open:
            return True

        try:
            esp_serial = serial.Serial(
                ESP_PORT,
                ESP_BAUD,
                timeout=0.2,
                write_timeout=1
            )

            # ESP32-S3 may reboot when USB serial is opened.
            time.sleep(2.0)
            esp_serial.reset_input_buffer()
            reset_receiver_buffer()

            # Stop any previous surrounding scan after reconnect.
            stop_data = b"TRACK_STOP\n"
            if esp_serial.write(stop_data) != len(stop_data):
                raise IOError("Incomplete startup STOP write")

            esp_serial.flush()
            esp_connection_generation += 1
            print("[AUTO SEARCH] CONNECTION STOP SENT", flush=True)
            print(
                "[AUTO SEARCH] CONNECTION GENERATION:",
                esp_connection_generation,
                flush=True
            )

            print(f"[ESP] Connected: {ESP_PORT}")
            return True

        except Exception as e:
            try:
                if esp_serial is not None:
                    esp_serial.close()
            except Exception:
                pass

            esp_serial = None
            print(f"[ESP] Not connected: {e}")
            return False


def close_esp():
    global esp_serial

    with esp_lock:
        try:
            if esp_serial is not None:
                esp_serial.close()
        except Exception:
            pass

        esp_serial = None




# ============================================================
# V53 CAMERA FACE TRACKING
# Development mode: disabled until integration is tested
# ============================================================
FACE_TRACK_ENABLED = True
AUTO_SEARCH_ENABLED = False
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

FACE_TRACK_STATE_FILE = "/tmp/aro_face_state.json"
FACE_TRACK_MAX_AGE = 1.5
FACE_TRACK_INTERVAL = 0.4

face_track_stop = threading.Event()

# Voice head commands override camera tracking temporarily.
face_track_pause_until = 0.0
FACE_TRACK_VOICE_PAUSE = 5.0

def pause_face_tracking_for_voice():
    global face_track_pause_until
    face_track_pause_until = time.monotonic() + FACE_TRACK_VOICE_PAUSE


def face_tracking_worker():
    last_center_sent = False
    search_up_sent = False
    last_command_time = 0.0
    next_axis = 0
    confirmation_stop_sent = False
    seen_search_generation = -1
    seen_connection_generation = -1

    while not face_track_stop.is_set():
        global auto_search_stop_pending

        with auto_search_lock:
            with esp_lock:
                connection_generation = esp_connection_generation

            if seen_connection_generation != connection_generation:
                seen_connection_generation = connection_generation
                search_up_sent = False

            if seen_search_generation != auto_search_generation:
                search_up_sent = False
                seen_search_generation = auto_search_generation

            if auto_search_stop_pending:
                if send_head_command("TRACK_STOP"):
                    auto_search_stop_pending = False

        if time.monotonic() < face_track_pause_until:
            face_track_stop.wait(FACE_TRACK_INTERVAL)
            continue
        try:
            with open(FACE_TRACK_STATE_FILE) as f:
                data = json.load(f)

            state = data.get("state", "")
            timestamp = float(data.get("timestamp", 0))
            age = time.time() - timestamp

            if age < 0 or age > FACE_TRACK_MAX_AGE:
                face_track_stop.wait(FACE_TRACK_INTERVAL)
                continue

            if state == "SEARCH_UP":
                confirmation_stop_sent = False
                with auto_search_lock:
                    if not AUTO_SEARCH_ENABLED:
                        search_up_sent = False
                    elif not auto_search_stop_pending and not search_up_sent:
                        print("[FACE SEARCH V2] FACE_SEARCH_UP", flush=True)
                        if not FACE_TRACK_ENABLED or send_head_command("FACE_SEARCH_UP"):
                            search_up_sent = True

            elif state == "FACE_CONFIRMING":
                search_up_sent = False
                last_center_sent = False
                if not confirmation_stop_sent:
                    print("[FACE TRACK V2] TRACK_STOP - FACE CONFIRMING", flush=True)
                    if not FACE_TRACK_ENABLED or send_head_command("TRACK_STOP"):
                        confirmation_stop_sent = True

            elif state == "CENTER/CENTER":
                search_up_sent = False
                confirmation_stop_sent = False
                if not last_center_sent:
                    print("[FACE TRACK V2] TRACK_STOP - FACE CENTERED", flush=True)
                    if not FACE_TRACK_ENABLED or send_head_command("TRACK_STOP"):
                        last_center_sent = True

            elif state == "AUTO_CENTER":
                if not last_center_sent:
                    print("[FACE TRACK TEST] HEAD_CENTER", flush=True)
                    if FACE_TRACK_ENABLED:
                        if send_head_command("HEAD_CENTER"):
                            last_center_sent = True
                    else:
                        last_center_sent = True

            elif state == "NO_FACE":
                if not confirmation_stop_sent:
                    print("[FACE TRACK V2] TRACK_STOP - TEMPORARY LOSS", flush=True)
                    if not FACE_TRACK_ENABLED or send_head_command("TRACK_STOP"):
                        confirmation_stop_sent = True

            elif state == "STOPPED":
                pass

            else:
                last_center_sent = False
                search_up_sent = False
                confirmation_stop_sent = False

                parts = state.split("/")
                if len(parts) != 2:
                    face_track_stop.wait(FACE_TRACK_INTERVAL)
                    continue

                horizontal, vertical = parts
                commands = []

                if horizontal in ("LEFT", "RIGHT"):
                    commands.append("TRACK_" + horizontal)

                if vertical in ("UP", "DOWN"):
                    commands.append("TRACK_" + vertical)

                if commands:
                    now = time.monotonic()
                    if now - last_command_time >= 0.5:
                        if len(commands) == 2:
                            command = commands[next_axis]
                            next_axis = 1 - next_axis
                        else:
                            command = commands[0]

                        print("[FACE TRACK TEST] " + command, flush=True)
                        if FACE_TRACK_ENABLED:
                            if send_head_command(command):
                                last_command_time = now
                        else:
                            last_command_time = now

        except (OSError, ValueError, TypeError, json.JSONDecodeError):
            pass

        face_track_stop.wait(FACE_TRACK_INTERVAL)

diagnostic_stop = threading.Event()

def diagnostic_receiver():
    import json
    import time

    log_path = "/home/airobat/aro_serial_live.jsonl"

    while not diagnostic_stop.is_set():
        try:
            with esp_lock:
                if esp_serial is not None and esp_serial.is_open:
                    messages = receive_available(esp_serial, limit=10)
                else:
                    messages = []

            if messages:
                with open(log_path, "a") as f:
                    for msg in messages:
                        f.write(json.dumps(msg) + "\n")

        except Exception as e:
            print("[DIAGNOSTIC] Receiver error:", e)

        time.sleep(0.1)


def send_head_command(command):
    global esp_serial

    if command not in {
        "HEAD_LEFT",
        "HEAD_RIGHT",
        "HEAD_UP",
        "HEAD_DOWN",
        "HEAD_CENTER",
        "TALK_ON",
        "TALK_OFF",
        "TRACK_LEFT",
        "TRACK_RIGHT",
        "TRACK_UP",
        "TRACK_DOWN",
        "TRACK_STOP",
        "FACE_SEARCH_UP"
    }:
        return False

    if not connect_esp():
        return False

    try:
        with esp_lock:
            payload = (command + "\n").encode("utf-8")
            if esp_serial.write(payload) != len(payload):
                raise IOError("Incomplete head command write")

            esp_serial.flush()

        print(f"[HEAD] -> {command}")
        return True

    except Exception as e:
        print(f"[ESP] Send error: {e}")
        close_esp()
        return False


def send_voice_emergency_stop():
    global esp_serial

    try:
        # Existing connection only. No reconnect.
        with esp_lock:
            if esp_serial is None or not esp_serial.is_open:
                print(
                    "[VOICE STOP] NOT SENT - SERIAL NOT OPEN",
                    flush=True
                )
                return False

            esp_serial.write(b"V21CSTOP\n")
            esp_serial.flush()

        print("[VOICE STOP] -> V21CSTOP", flush=True)
        return True

    except Exception as e:
        print(f"[VOICE STOP] SEND ERROR: {e}", flush=True)
        return False



# ============================================================
# HEAD VOICE COMMAND DETECTION
# ============================================================

HEAD_GRAMMAR = json.dumps([
    "left",
    "right",
    "up",
    "down",
    "center",
    "centre",
    "look left",
    "look right",
    "look up",
    "look down",
    "look center",
    "look centre",
    "head left",
    "head right",
    "head up",
    "head down",
    "head center",
    "head centre",
    "center head",
    "centre head",
    "go forward",
    "move forward",
    "go backward",
    "move backward",
    "turn left",
    "turn right",
    "stop moving",
    "robot stop",
    "auto search on",
    "auto search off",
    "[unk]"
])


def parse_head_command(text):
    t = " ".join(text.lower().strip().split())

    if t in {"left", "look left", "head left"}:
        return "HEAD_LEFT"

    if t in {"right", "look right", "head right"}:
        return "HEAD_RIGHT"

    if t in {"up", "look up", "head up"}:
        return "HEAD_UP"

    if t in {"down", "look down", "head down"}:
        return "HEAD_DOWN"

    if t in {
        "center",
        "centre",
        "look center",
        "look centre",
        "head center",
        "head centre",
        "center head",
        "centre head"
    }:
        return "HEAD_CENTER"

    return None
# ============================================================
# YOUTUBE MUSIC
# ============================================================
def stop_youtube_music():
    subprocess.run(
        ["pkill", "-f", "mpv"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    subprocess.run(
        ["pkill", "-f", "yt-dlp"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    print("[MUSIC] Stopped")



# ------------------------------------------------------------
# PHYSICAL MUSIC STOP BUTTON
# GPIO27 = Physical Pin 13
# Button other side = GND
# ------------------------------------------------------------
try:
    from gpiozero import Button

    music_stop_button = Button(
        27,
        pull_up=True,
        bounce_time=0.2
    )

    music_stop_button.when_pressed = stop_youtube_music

    print("[MUSIC] Stop button ready on GPIO27")

except Exception as e:
    music_stop_button = None
    print(f"[MUSIC] Stop button error: {e}")



def play_youtube_song(song_name):
    song_name = song_name.strip()

    if not song_name:
        return

    print(f"[MUSIC] Playing: {song_name}")

    update_dashboard("normal", "PLAYING MUSIC", song_name)
    try:
        yt_url = f"ytsearch1:{song_name}"

        yt = subprocess.Popen(
            [
                "/home/airobat/airobat_voice/venv/bin/yt-dlp",
                yt_url,
                "-f", "bestaudio",
                "-o", "-"
            ],
            stdout=subprocess.PIPE
        )

        player = subprocess.Popen(
            [
                "mpv",
                "--no-video",
                "--volume=110",
                "--audio-device=alsa/plughw:CARD=MAX98357A,DEV=0",
                "-"
            ],
            stdin=yt.stdout
        )

        yt.stdout.close()
        player.wait()
    finally:
        update_dashboard("normal", "LISTENING")

# ============================================================
# AUDIO HELPERS
# ============================================================

def start_microphone():
    return subprocess.Popen(
        [
            "arecord",
            "-q",
            "-D", MIC_DEVICE,
            "-f", "S16_LE",
            "-r", str(SAMPLE_RATE),
            "-c", "1",
            "-t", "raw"
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0
    )


def stop_process(proc):
    if proc is None:
        return

    try:
        proc.terminate()
        proc.wait(timeout=1)
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


speaker_proc = None
speaker_rate = None
speaker_lock = threading.Lock()


def start_speaker(rate=24000):
    global speaker_proc, speaker_rate

    with speaker_lock:
        if (
            speaker_proc is not None and
            speaker_proc.poll() is None and
            speaker_rate == rate
        ):
            return True

        stop_speaker()

        try:
            speaker_proc = subprocess.Popen(
                [
                    "aplay",
                    "-q",
                    "-D", SPEAKER_DEVICE,
                    "-f", "S16_LE",
                    "-r", str(rate),
                    "-c", "1",
                    "-t", "raw",
                    "--buffer-time=200000",
                    "--period-time=20000"
                ],
                stdin=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                bufsize=0
            )

            speaker_rate = rate
            return True

        except Exception as e:
            speaker_proc = None
            speaker_rate = None
            print(f"[SPEAKER] Start error: {e}")
            return False


def stop_speaker():
    global speaker_proc, speaker_rate

    proc = speaker_proc
    speaker_proc = None
    speaker_rate = None

    if proc is None:
        return

    try:
        if proc.stdin:
            proc.stdin.close()
    except Exception:
        pass

    try:
        proc.wait(timeout=1)
    except Exception:
        try:
            proc.terminate()
        except Exception:
            pass



def play_fixed_stop_audio():
    """Play the same prerecorded stop message every time."""
    if not os.path.isfile(STOP_AUDIO_FILE):
        print(f"[STOP AUDIO] Missing: {STOP_AUDIO_FILE}")
        return

    proc = subprocess.Popen(
        [
            "aplay",
            "-q",
            "-D", SPEAKER_DEVICE,
            STOP_AUDIO_FILE
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    try:
        proc.wait(timeout=30)
    except Exception:
        stop_process(proc)


def play_pcm(audio_bytes, rate=24000):
    global speaker_proc

    if not audio_bytes:
        return

    if not start_speaker(rate):
        return

    try:
        with speaker_lock:
            if speaker_proc is not None and speaker_proc.stdin:
                speaker_proc.stdin.write(audio_bytes)
                speaker_proc.stdin.flush()

    except Exception as e:
        print(f"[SPEAKER] Write error: {e}")
        stop_speaker()


def audio_level(pcm_bytes):
    if len(pcm_bytes) < 2:
        return 0

    total = 0
    count = 0

    for i in range(0, len(pcm_bytes) - 1, 2):
        sample = int.from_bytes(
            pcm_bytes[i:i + 2],
            byteorder="little",
            signed=True
        )
        total += abs(sample)
        count += 1

    if count == 0:
        return 0

    return total // count


# ============================================================
# VOSK
# ============================================================

def load_vosk_model():
    if not os.path.isdir(VOSK_MODEL):
        print(f"Vosk model not found: {VOSK_MODEL}")
        sys.exit(1)

    print("Loading Vosk...")
    model = vosk.Model(VOSK_MODEL)
    print("Vosk ready")
    return model

def make_wake_recognizer(model):
    grammar = json.dumps([
        "aro",
        "aero",
        "[unk]"
    ])

    return vosk.KaldiRecognizer(
        model,
        SAMPLE_RATE,
        grammar
    )
    return vosk.KaldiRecognizer(
        model,
        SAMPLE_RATE,
        grammar
    )


def make_stop_recognizer(model):
    # Do NOT constrain Vosk to only stop phrases.
    # A constrained grammar can mis-hear "Aro look left" as "Aro stop".
    # Use normal recognition, then has_stop_command() checks the exact words.
    return vosk.KaldiRecognizer(
        model,
        SAMPLE_RATE
    )


def make_head_recognizer(model):
    return vosk.KaldiRecognizer(
        model,
        SAMPLE_RATE,
        HEAD_GRAMMAR
    )


def get_result_text(recognizer):
    try:
        result = json.loads(recognizer.Result())
        return result.get("text", "").strip().lower()
    except Exception:
        return ""


def get_partial_text(recognizer):
    try:
        result = json.loads(recognizer.PartialResult())
        return result.get("partial", "").strip().lower()
    except Exception:
        return ""


def has_wake_word(text):
    words = set(text.split())
    return bool(words & WAKE_WORDS)


def has_stop_command(text):
    text = " ".join(text.strip().lower().split())

    return text in {
        "aro stop",
        "aero stop",
        "arrow stop",
        "stop",
        "stop now",
        "please stop",
        "please stop now",
        "stop no",
        "please stop no"
    }


# ============================================================
# GEMINI LIVE
# ============================================================

SYSTEM_INSTRUCTION = """
You are Aro, the voice assistant of a home robot.
Use a calm confident male voice with a slightly robotic speaking style.
Automatically detect whatever language the user speaks.
Reply naturally in the same language whenever possible.
Support every language that you can understand.
If the user changes language, change response language naturally.
If the user mixes languages, respond naturally using the same mix.
Keep normal answers reasonably short.
Do not introduce yourself unless asked.

The robot can physically move its head.
If the user gives a simple head-direction command such as look left,
look right, look up, look down, or center head, acknowledge briefly.
The physical head movement is handled locally by the robot controller.
"""
PLAY_SONG_TOOL = types.FunctionDeclaration(
    name="play_song",
    description="Play a requested song from YouTube.",
    parameters={
        "type": "OBJECT",
        "properties": {
            "song_name": {
                "type": "STRING",
                "description": "Song title or search phrase"
            }
        },
        "required": ["song_name"]
    }
)

import sys as classroom_sys

classroom_sys.path.insert(
    0, "/home/airobat/ARO_SMART_CLASSROOM_V2_DEV"
)

from classroom_bridge import show_lesson, classroom_standby
from classroom_tool import SHOW_LESSON_TOOL
from dashboard_bridge import update_dashboard

teacher_enabled = False

def make_live_config():
    instruction = build_instruction(SYSTEM_INSTRUCTION, teacher_enabled)

    if teacher_enabled:
        instruction += """

ARO SMART CLASSROOM V2:

When the student requests a technical lesson,
call show_lesson before giving the spoken explanation.

Provide:
- Subject and lesson topic
- Student education level
- Clear definition
- Relevant measurement unit
- Relevant formula
- Practical applications
- Worked example

Match the student's preferred language.
Keep display content concise and accurate.
Use Resistor as the topic name for resistor lessons
to enable the available component photo and diagram.

For topics without a relevant formula or unit,
leave those fields empty. Never invent information.

For every new technical lesson or requested topic change,
call show_lesson again before the spoken explanation.
Use the student's latest requested topic.
Never reuse the previous component for a different topic.

For every lesson, also provide:
- component_name: standard English component name
- component_category: accurate English technical category
- photo_keyword: relevant English component photo search phrase
- diagram_keyword: relevant English diagram search phrase

Do not assume a specific component subtype unless requested
or clearly established by the lesson.
Use empty strings for non-applicable component fields.

Match the requested language for the educational content.
Keep component identification and search keywords in English.
Do not call show_lesson for greetings or mode commands.
Do not claim the monitor was updated if the tool fails.

Continue teaching naturally using voice.
"""
    return types.LiveConnectConfig(
        response_modalities=["AUDIO"],
        system_instruction=instruction,
        tools=[
            types.Tool(
                function_declarations=(
                    [PLAY_SONG_TOOL, SHOW_LESSON_TOOL]
                    if teacher_enabled
                    else [PLAY_SONG_TOOL]
                )
            )
        ],
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(
                    voice_name=VOICE_NAME
                )
            )
        )
    )


async def speak_text(session, receiver_task, state, text):
    """
    Send a short text message to Gemini and wait until the returned
    audio turn has finished playing.
    """
    state["turn_done"].clear()

    await session.send_client_content(
        turns=types.Content(
            role="user",
            parts=[types.Part(text=text)]
        ),
        turn_complete=True
    )

    try:
        await asyncio.wait_for(
            state["turn_done"].wait(),
            timeout=20
        )
    except asyncio.TimeoutError:
        pass


async def receiver_loop(session, state):
    """
    Receives Gemini Live audio.
    While the robot is speaking, state['bot_speaking'] stays True.
    Mic audio is discarded during this period to prevent speaker echo.
    """

    try:
        while not state["stop_receiver"]:
            turn_had_audio = False

            async for response in session.receive():
                activity = getattr(response, "voice_activity", None)

                if activity is not None and not state["bot_speaking"]:
                    activity_type = getattr(activity, "voice_activity_type", None)
                    mode = "classroom" if teacher_enabled else "normal"

                    if activity_type == types.VoiceActivityType.ACTIVITY_START:
                        update_dashboard(mode, "LISTENING")
                        print("[DASHBOARD] LISTENING")

                    elif activity_type == types.VoiceActivityType.ACTIVITY_END:
                        update_dashboard(mode, "THINKING")
                        print("[DASHBOARD] THINKING")

                function_responses = []
                if response.tool_call:
                    function_responses = []

                    for fc in response.tool_call.function_calls:
                        if fc.name == "show_lesson":
                            if teacher_enabled:
                                try:
                                    show_lesson(dict(fc.args or {}))
                                    lesson_result = "Lesson data updated"
                                    print("[CLASSROOM] Lesson updated")
                                except Exception as e:
                                    print("[CLASSROOM ERROR]", e)
                                    lesson_result = "Lesson update failed"
                            else:
                                lesson_result = "Teacher Mode is OFF"

                            function_responses.append(
                                types.FunctionResponse(
                                    name=fc.name,
                                    id=fc.id,
                                    response={"result": lesson_result}
                                )
                            )

                        elif fc.name == "play_song":
                            song_name = fc.args.get("song_name", "").strip()

                            if song_name:
                                print(f"[GEMINI MUSIC] {song_name}")

                            if teacher_enabled:
                                print("[TEACHER] Music blocked")
                                music_result = "Music unavailable in Teacher Mode"
                            elif song_name:
                                await asyncio.to_thread(
                                    play_youtube_song,
                                    song_name
                                )
                                music_result = "Song played"
                            else:
                                music_result = "No song specified"

                            function_responses.append(
                                types.FunctionResponse(
                                    name=fc.name,
                                    id=fc.id,
                                    response={"result": music_result}
                                )
                            )

                if function_responses:
                    await session.send_tool_response(
                        function_responses=function_responses
                    )

                    continue

                if state["stop_receiver"]:
                    return

                server_content = getattr(
                    response,
                    "server_content",
                    None
                )

                if server_content is None:
                    continue

                model_turn = getattr(
                    server_content,
                    "model_turn",
                    None
                )

                if model_turn is not None:
                    parts = getattr(model_turn, "parts", []) or []

                    for part in parts:
                        inline_data = getattr(
                            part,
                            "inline_data",
                            None
                        )

                        if inline_data is not None:
                            data = getattr(
                                inline_data,
                                "data",
                                None
                            )

                            mime_type = getattr(
                                inline_data,
                                "mime_type",
                                ""
                            ) or ""

                            if data:
                                if not state["bot_speaking"]:
                                    state["bot_speaking_since"] = time.monotonic()
                                    send_head_command("TALK_ON")
                                    update_dashboard("classroom" if teacher_enabled else "normal", "SPEAKING")
                                state["bot_speaking"] = True
                                turn_had_audio = True

                                # Gemini Live audio normally arrives as PCM 24 kHz.
                                rate = 24000
                                if "rate=" in mime_type:
                                    try:
                                        rate = int(
                                            mime_type.split("rate=")[1]
                                            .split(";")[0]
                                        )
                                    except Exception:
                                        rate = 24000

                                play_pcm(data, rate=rate)

                if getattr(
                    server_content,
                    "turn_complete",
                    False
                ):
                    stop_speaker()
                    state["bot_speaking"] = False
                    send_head_command("TALK_OFF")
                    state["bot_speaking_since"] = 0.0
                    state["mute_until"] = (
                        time.monotonic() +
                        MIC_RESUME_DELAY
                    )
                    state["last_activity"] = state["mute_until"]
                    update_dashboard("classroom" if teacher_enabled else "normal", "LISTENING")
                    state["turn_done"].set()
                    break

            if turn_had_audio and state["bot_speaking"]:
                state["bot_speaking"] = False
                send_head_command("TALK_OFF")

    except asyncio.CancelledError:
        pass

    except Exception as e:
        print(f"[Gemini receiver] {e}")
        state["turn_done"].set()


async def active_conversation(client, vosk_model, mode_switched=False):
    global teacher_enabled
    print("[ARO] Gemini Live ON")

    stop_rec = make_stop_recognizer(vosk_model)
    head_rec = make_head_recognizer(vosk_model)
    music_rec = vosk.KaldiRecognizer(vosk_model, SAMPLE_RATE)
    teacher_grammar = json.dumps([
        "teacher mode on",
        "teacher mode off",
        "start teacher mode",
        "stop teacher mode",
        "electronics teacher on",
        "electronics teacher off",
        "[unk]"
    ])
    teacher_rec = vosk.KaldiRecognizer(
        vosk_model,
        SAMPLE_RATE,
        teacher_grammar
    )
    config = make_live_config()

    state = {
        "bot_speaking": False,
        "bot_speaking_since": 0.0,
        "mute_until": 0.0,
        "last_activity": time.monotonic(),
        "stop_receiver": False,
        "turn_done": asyncio.Event()
    }

    mic = None
    receiver_task = None
    speech_chunks = 0
    mode_changed = False

    try:
        async with client.aio.live.connect(
            model=GEMINI_MODEL,
            config=config
        ) as session:

            receiver_task = asyncio.create_task(
                receiver_loop(session, state)
            )

            # Wake acknowledgement / teacher mode confirmation
            if teacher_enabled:
                greeting = "Electronics Teacher Mode On. මම සූදානම්. අද මොන පාඩමද ඉගෙනගන්නේ?"
            elif mode_switched:
                greeting = "Say clearly in Sinhala that Teacher Mode is now OFF and Normal AI Mode is now ON. Then ask the user what they need."
            else:
                greeting = "ඔව් කියන්න"

            await speak_text(
                session,
                receiver_task,
                state,
                greeting
            )

            mic = start_microphone()
            update_dashboard("classroom" if teacher_enabled else "normal", "LISTENING")

            while True:
                chunk = await asyncio.to_thread(
                    mic.stdout.read,
                    CHUNK_BYTES
                )

                if not chunk:
                    await asyncio.sleep(0.01)
                    continue

                now = time.monotonic()

                # If Gemini ever leaves bot_speaking stuck, recover automatically.
                if state["bot_speaking"]:
                    if (
                        state["bot_speaking_since"] > 0 and
                        now - state["bot_speaking_since"] >
                        BOT_SPEAKING_WATCHDOG
                    ):
                        print("[ARO] Bot-speaking watchdog reset")
                        state["bot_speaking"] = False
                        state["bot_speaking_since"] = 0.0
                        state["mute_until"] = now + MIC_RESUME_DELAY
                        state["last_activity"] = state["mute_until"]
                    else:
                        continue

                if now < state["mute_until"]:
                    continue

                # Check timeout BEFORE normal mic processing.
                # This prevents noise/stuck audio from keeping Aro alive forever.
                if (
                    now - state["last_activity"] >=
                    (90.0 if teacher_enabled else SILENCE_TIMEOUT)
                ):
                    print("[ARO] Silence timeout -> OFF")
                    break

                # Require several loud chunks before counting them as activity.
                level = audio_level(chunk)

                if level >= VOICE_LEVEL:
                    speech_chunks += 1
                else:
                    speech_chunks = 0

                if speech_chunks >= SPEECH_CONFIRM_CHUNKS:
                    state["last_activity"] = now
                    speech_chunks = 0

                # --------------------------------------------
                # LOCAL STOP COMMAND - PARTIAL + FINAL
                # --------------------------------------------
                stop_done = stop_rec.AcceptWaveform(chunk)

                stop_partial = get_partial_text(stop_rec)
                if has_stop_command(stop_partial):
                    print(f"[STOP PARTIAL] {stop_partial}")
                    print("[ARO] Stop command", flush=True)
                    send_voice_emergency_stop()
                    stop_youtube_music()
                    break

                if stop_done:
                    stop_text = get_result_text(stop_rec)

                    if stop_text:
                        print(f"[STOP] {stop_text}")

                    if has_stop_command(stop_text):
                        print("[ARO] Stop command", flush=True)
                        send_voice_emergency_stop()
                        stop_youtube_music()
                        break

                # --------------------------------------------
                # TEACHER MODE COMMAND
                # --------------------------------------------
                if teacher_rec.AcceptWaveform(chunk):
                    teacher_text = get_result_text(teacher_rec)
                    if teacher_text:
                        print("[TEACHER HEARD]", teacher_text)
                    teacher_command = detect_teacher_command(teacher_text)

                    if teacher_command:
                        requested_mode = (teacher_command == "ON")

                        if requested_mode != teacher_enabled:
                            teacher_enabled = requested_mode
                            update_dashboard("classroom" if teacher_enabled else "normal", "LISTENING")
                            try:
                                classroom_standby()
                                print("[CLASSROOM] Screen reset")
                            except Exception as e:
                                print("[CLASSROOM ERROR]", e)
                            print("[TEACHER] Mode:", teacher_command)
                            mode_changed = True
                            stop_speaker()
                            break
                        else:
                            print("[TEACHER] Already in mode:", teacher_command)

                # --------------------------------------------
                # LOCAL HEAD COMMAND
                # --------------------------------------------
                # --------------------------------------------
                # LOCAL MUSIC COMMAND
                # --------------------------------------------
                if music_rec.AcceptWaveform(chunk):
                    music_text = get_result_text(music_rec).strip().lower()

                    if music_text:
                        print(f"[MUSIC VOICE] {music_text}")

                    if not teacher_enabled and music_text.startswith("play "):
                        song_name = music_text[5:].strip()

                        if song_name:
                            stop_process(mic)
                            mic = None

                            await asyncio.to_thread(
                                play_youtube_song,
                                song_name
                            )

                            mic = start_microphone()
                            state["last_activity"] = time.monotonic()
                            continue
                if head_rec.AcceptWaveform(chunk):
                    head_text = get_result_text(head_rec)

                    if head_text:
                        print(f"[HEAD VOICE] {head_text}")

                    drive_commands = {
                        "go forward": "FORWARD",
                        "move forward": "FORWARD",
                        "go backward": "BACKWARD",
                        "move backward": "BACKWARD",
                        "turn left": "LEFT",
                        "turn right": "RIGHT",
                        "stop moving": "STOP",
                        "robot stop": "STOP",
                    }

                    drive_text = " ".join(
                        head_text.lower().split()
                    )

                    if drive_text in drive_commands:
                        print(
                            "[VOICE DRIVE DEMO] "
                            + drive_commands[drive_text]
                            + " - MOTOR OFF, NO COMMAND SENT",
                            flush=True
                        )
                        state["last_activity"] = time.monotonic()

                    if drive_text == "auto search off":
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
                    )

                    if head_command:
                        if not teacher_enabled:
                            pause_face_tracking_for_voice()
                            send_head_command(
                                head_command
                            )
                        else:
                            print("[TEACHER] Head movement ignored")

                        # Treat the command as activity.
                        state["last_activity"] = (
                            time.monotonic()
                        )

                # --------------------------------------------
                # SEND MICROPHONE TO GEMINI
                # --------------------------------------------
                await session.send_realtime_input(
                    audio=types.Blob(
                        data=chunk,
                        mime_type=(
                            "audio/pcm;"
                            f"rate={SAMPLE_RATE}"
                        )
                    )
                )

                # Auto-idle is checked near the top of the loop.

            # Close mic BEFORE final robot message.
            stop_process(mic)
            mic = None

            # Do not play stop audio when switching teacher mode.
            if not mode_changed:
                await asyncio.to_thread(play_fixed_stop_audio)

            state["stop_receiver"] = True

            if receiver_task is not None:
                receiver_task.cancel()

                try:
                    await receiver_task
                except asyncio.CancelledError:
                    pass

    except Exception as e:
        print(f"[Gemini Live error] {e}")

    finally:
        stop_process(mic)

        if receiver_task is not None and not receiver_task.done():
            state["stop_receiver"] = True
            receiver_task.cancel()

        print("[ARO] Gemini Live OFF")

    return mode_changed


# ============================================================
# LOCAL WAKE LISTENER
# ============================================================

async def wait_for_wake(vosk_model):
    wake_rec = make_wake_recognizer(vosk_model)
    mic = start_microphone()

    update_dashboard("normal", "STANDBY")
    print("[ARO] Waiting for wake word: Aro")

    try:
        while True:
            chunk = await asyncio.to_thread(
                mic.stdout.read,
                CHUNK_BYTES
            )

            if not chunk:
                await asyncio.sleep(0.01)
                continue

            done = wake_rec.AcceptWaveform(chunk)

            # FAST WAKE:
            # Check partial Vosk result immediately.
            wake_partial = get_partial_text(wake_rec)
            if "shutdown" in wake_partial.lower():
                print("[ARO] Voice shutdown")
                subprocess.run(["sudo", "/sbin/shutdown", "-h", "now"])
                return

            # Final result remains as a fallback.
            if done:
                text = get_result_text(wake_rec)

                if text:
                    print(f"[WAKE] {text}")

                if text.strip().lower() in WAKE_WORDS:
                    print("[ARO] Wake detected")
                    return

    finally:
        stop_process(mic)


# ============================================================
# MAIN
# ============================================================

async def main():
    if not GEMINI_API_KEY:
        print("GEMINI_API_KEY is not set")
        sys.exit(1)

    vosk.SetLogLevel(-1)

    vosk_model = load_vosk_model()

    client = genai.Client(
        api_key=GEMINI_API_KEY,
    http_options=types.HttpOptions(api_version="v1alpha")
 )

    # Try ESP once at startup.
    # Voice assistant still works even if ESP is temporarily absent.
    connect_esp()

    # Diagnostic serial receiver
    diagnostic_stop.clear()
    diagnostic_thread = threading.Thread(
        target=diagnostic_receiver,
        daemon=True
    )
    diagnostic_thread.start()
    print("[DIAGNOSTIC] Receiver thread started")

    # V53 Face Tracking Worker
    face_track_stop.clear()
    face_thread = threading.Thread(
        target=face_tracking_worker,
        daemon=True
    )
    face_thread.start()
    print("[V53] Face tracking worker started")

    try:
        while True:
            await wait_for_wake(
                vosk_model
            )

            mode_switched = False
            while True:
                changed = await active_conversation(
                    client,
                    vosk_model,
                    mode_switched
                )
                if not changed:
                    break
                mode_switched = True
                print("[TEACHER] Switching Gemini session")

            # Reset Teacher Mode when conversation ends.
            global teacher_enabled
            teacher_enabled = False
            update_dashboard("normal", "STANDBY")
            try:
                classroom_standby()
            except Exception as e:
                print("[CLASSROOM ERROR]", e)
            print("[TEACHER] Reset to Normal Mode")

            print(f"[ARO] Wake lockout {WAKE_COOLDOWN:.0f}s")
            await asyncio.sleep(WAKE_COOLDOWN)

    finally:
        face_track_stop.set()
        face_thread.join(timeout=2)
        diagnostic_stop.set()
        diagnostic_thread.join(timeout=2)
        stop_speaker()
        close_esp()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        stop_speaker()
        close_esp()
        print("\nStopped")
