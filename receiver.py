# ==========================================================
# FIRST-RUN DEPENDENCY CHECK
# ==========================================================
import importlib.util
import subprocess
import sys

_REQUIRED_PACKAGES = {
    "cv2": "opencv-python",
    "mediapipe": "mediapipe",
    "numpy": "numpy",
    "pyautogui": "pyautogui",
}

def _ensure_dependencies():
    missing = [pkg for mod, pkg in _REQUIRED_PACKAGES.items()
               if importlib.util.find_spec(mod) is None]
    if not missing:
        return
    print("Missing packages detected:", ", ".join(missing))
    print("Installing them automatically. Please wait...")
    subprocess.check_call([sys.executable, "-m", "pip", "install", *missing])

_ensure_dependencies()

import cv2
import mediapipe as mp
import socket
import os
from pathlib import Path
import json
import struct
import threading
import time
import urllib.request
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox

import pyautogui

import hud_ui


# ==========================================================
# CONFIGURATION
# ==========================================================

HOST = "0.0.0.0"
PORT = 5001

BUFFER_SIZE = 1024 * 1024

MODEL_FILE = "hand_landmarker.task"

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/"
    "hand_landmarker.task"
)

# Camo Studio
# Persistent receiver configuration
def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(get_app_dir(), "receiver_config.json")
MODEL_FILE = os.path.join(get_app_dir(), "hand_landmarker.task")
CAMERA_INDEX = None

def load_config():
    try:
        if os.path.exists(CONFIG_FILE):
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return {}

def save_config(data):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
    except Exception as e:
        print("Could not save receiver config:", e)

def load_saved_camera_index():
    value = load_config().get("camera_index")
    return value if isinstance(value, int) and value >= 0 else None

def save_camera_index(index):
    data = load_config()
    data["camera_index"] = int(index)
    save_config(data)

def ask_for_camera_index(current=None):
    root = tk.Tk(); root.withdraw()
    try: root.attributes("-topmost", True)
    except Exception: pass
    value = simpledialog.askinteger(
        "Camera Index",
        "Which camera should Receiver use?\n\n0 = built-in webcam\n1, 2, 3... = external / virtual cameras\n\nYou can change it later with C.",
        initialvalue=current if current is not None else 0,
        minvalue=0, maxvalue=20, parent=root)
    root.destroy()
    return current if value is None and current is not None else (value if value is not None else 0)

def load_or_ask_camera_index():
    saved = load_saved_camera_index()
    if saved is not None:
        return saved
    value = ask_for_camera_index()
    save_camera_index(value)
    return value

def build_camera_option_list(preferred_index):
    options = [(preferred_index, cv2.CAP_DSHOW), (preferred_index, cv2.CAP_MSMF), (preferred_index, cv2.CAP_ANY)]
    for idx in range(0, 8):
        if idx != preferred_index:
            options.append((idx, cv2.CAP_ANY))
    return options


# ==========================================================
# GLOBAL VARIABLES
# ==========================================================

current_status = "STARTING..."

current_file = ""
last_received_file = ""

status_lock = threading.Lock()

sender_connected = threading.Event()

receiver_ready = threading.Event()

hand_was_closed = False

gesture_triggered = False

gesture_lock = threading.Lock()

# Progress for the radial HUD ring (0-100, -1 = hidden)
transfer_percent = -1

# Gesture-controlled Windows mouse for the Receiver Save As dialog.
save_dialog_active = False
cursor_initialized = False
last_cursor_x = None
last_cursor_y = None
pinky_active = False
two_finger_active = False
last_click_time = 0
last_double_click_time = 0


# ==========================================================
# STATUS
# ==========================================================

def set_status(text):

    global current_status

    with status_lock:

        current_status = text

    print(text)


# ==========================================================
# DOWNLOAD MODEL
# ==========================================================

def download_model():

    if os.path.exists(MODEL_FILE):

        return True

    print()
    print("Downloading MediaPipe hand model...")
    print("Please wait...")
    print()

    try:

        urllib.request.urlretrieve(
            MODEL_URL,
            MODEL_FILE
        )

        print(
            "Model downloaded successfully."
        )

        return True

    except Exception as e:

        print(
            "MODEL DOWNLOAD ERROR:",
            e
        )

        return False


# ==========================================================
# OPEN CAMO CAMERA
# ==========================================================

def open_camera(preferred_index=0):
    for index, backend in build_camera_option_list(preferred_index):
        print(f"Trying camera {index}...")
        camera = cv2.VideoCapture(index, backend)
        if camera.isOpened():
            time.sleep(0.35)
            ok, frame = camera.read()
            if ok and frame is not None:
                print(f"Camera {index} opened successfully.")
                return camera, index
        try: camera.release()
        except Exception: pass
    print("ERROR: NO CAMERA FOUND")
    return None, None


# ==========================================================
# DIRECT DOWNLOADS SAVE
# ==========================================================

def get_download_path(filename):
    """Return a unique path in the current user's Downloads folder."""
    downloads = Path(os.path.expanduser("~/Downloads"))
    downloads.mkdir(parents=True, exist_ok=True)
    base = downloads / os.path.basename(filename)

    if not base.exists():
        return str(base)

    stem = base.stem
    suffix = base.suffix
    counter = 1
    while True:
        candidate = downloads / f"{stem} ({counter}){suffix}"
        if not candidate.exists():
            return str(candidate)
        counter += 1


# RECEIVE EXACT DATA
# ==========================================================

def receive_exact(
    connection,
    amount
):

    data = b""

    while len(data) < amount:

        packet = connection.recv(
            min(
                BUFFER_SIZE,
                amount - len(data)
            )
        )

        if not packet:

            raise ConnectionError(
                "Connection closed"
            )

        data += packet

    return data


# ==========================================================
# RECEIVE FILE
# ==========================================================

def receive_file(connection):

    global current_file
    global last_received_file
    global transfer_percent

    try:

        raw_length = receive_exact(
            connection,
            4
        )

        header_length = struct.unpack(
            "!I",
            raw_length
        )[0]

        if (
            header_length <= 0
            or header_length > 1024 * 1024
        ):

            raise Exception(
                "Invalid header"
            )

        header_data = receive_exact(
            connection,
            header_length
        )

        header = json.loads(
            header_data.decode("utf-8")
        )

        filename = os.path.basename(
            header["filename"]
        )

        file_size = int(
            header["size"]
        )

        if file_size < 0:

            raise Exception(
                "Invalid file size"
            )

        current_file = filename

        set_status(
            f"FILE: {filename}"
        )

        set_status(
            "CLOSE PALM ACCEPTED - SAVING TO DOWNLOADS..."
        )

        save_path = get_download_path(filename)

        print(
            "Saving directly to:",
            save_path
        )

        connection.sendall(
            b"READY"
        )

        set_status(
            "RECEIVING FILE..."
        )

        received = 0
        transfer_percent = 0

        with open(
            save_path,
            "wb"
        ) as file:

            while received < file_size:

                remaining = (
                    file_size
                    - received
                )

                chunk_size = min(
                    BUFFER_SIZE,
                    remaining
                )

                chunk = connection.recv(
                    chunk_size
                )

                if not chunk:

                    raise ConnectionError(
                        "File transfer interrupted"
                    )

                file.write(
                    chunk
                )

                received += len(
                    chunk
                )

                if file_size > 0:

                    percent = int(
                        received /
                        file_size *
                        100
                    )

                else:

                    percent = 100

                transfer_percent = percent

                set_status(
                    f"RECEIVING {percent}%"
                )

        current_file = os.path.basename(
            save_path
        )
        last_received_file = current_file

        set_status(
            f"SUCCESSFULLY DOWNLOADED: {current_file}"
        )

        print()
        print("=" * 60)
        print("FILE RECEIVED SUCCESSFULLY")
        print("=" * 60)
        print("Received file:", current_file)
        print("Successfully downloaded to:", save_path)
        print("=" * 60)
        print()

        time.sleep(4)

        transfer_percent = -1

        set_status(
            "WAITING FOR NEXT SENDER..."
        )

    except Exception as e:

        set_status(
            f"TRANSFER ERROR: {e}"
        )

        print(
            "Transfer error:",
            e
        )

        transfer_percent = -1

    finally:

        try:
            connection.close()
        except:
            pass

        receiver_ready.clear()

        sender_connected.clear()

        with gesture_lock:

            global hand_was_closed
            global gesture_triggered

            hand_was_closed = False

            gesture_triggered = False


# ==========================================================
# SERVER
# ==========================================================

def server_loop():

    server = socket.socket(
        socket.AF_INET,
        socket.SOCK_STREAM
    )

    server.setsockopt(
        socket.SOL_SOCKET,
        socket.SO_REUSEADDR,
        1
    )

    try:

        server.bind(
            (
                HOST,
                PORT
            )
        )

        server.listen(5)

    except Exception as e:

        print()
        print("SERVER ERROR:")
        print(e)
        print()

        return

    print()
    print("=" * 60)
    print("GESTURE FILE RECEIVER")
    print("=" * 60)
    print("Listening on port:", PORT)
    print("Camera index:", CAMERA_INDEX)
    print("Waiting for sender...")
    print("=" * 60)
    print()

    while True:

        connection = None

        try:

            connection, address = (
                server.accept()
            )

            print(
                "Sender connected:",
                address
            )

            receiver_ready.clear()

            sender_connected.set()

            with gesture_lock:

                global hand_was_closed
                global gesture_triggered

                hand_was_closed = False

                gesture_triggered = False

            set_status(
                "SENDER CONNECTED"
            )

            time.sleep(0.5)

            set_status(
                "CLOSE PALM / FIST TO ACCEPT & SAVE"
            )

            while not receiver_ready.is_set():

                time.sleep(0.05)

            set_status(
                "GESTURE ACCEPTED"
            )

            receive_file(
                connection
            )

        except Exception as e:

            print(
                "Server error:",
                e
            )

            if connection:

                try:
                    connection.close()
                except:
                    pass

            receiver_ready.clear()

            sender_connected.clear()

            time.sleep(1)


# ==========================================================
# VIRTUAL MOUSE GESTURES
# ==========================================================

def _finger_extended(landmarks, tip_idx, pip_idx):
    return landmarks[tip_idx].y < landmarks[pip_idx].y


def is_index_only(landmarks):
    return (
        _finger_extended(landmarks, 8, 6)
        and not _finger_extended(landmarks, 12, 10)
        and not _finger_extended(landmarks, 16, 14)
        and not _finger_extended(landmarks, 20, 18)
        and not is_pinch(landmarks)
    )


def is_pinch(landmarks):
    thumb = landmarks[4]
    index = landmarks[8]
    distance = (((thumb.x - index.x) ** 2 + (thumb.y - index.y) ** 2) ** 0.5)
    return distance < 0.055


def is_pinky_only(landmarks):
    return (
        _finger_extended(landmarks, 20, 18)
        and not _finger_extended(landmarks, 8, 6)
        and not _finger_extended(landmarks, 12, 10)
        and not _finger_extended(landmarks, 16, 14)
    )


def is_two_finger(landmarks):
    return (
        _finger_extended(landmarks, 8, 6)
        and _finger_extended(landmarks, 12, 10)
        and not _finger_extended(landmarks, 16, 14)
        and not _finger_extended(landmarks, 20, 18)
        and not is_pinch(landmarks)
    )


def move_cursor_with_index(landmarks):
    global cursor_initialized, last_cursor_x, last_cursor_y
    try:
        screen_width, screen_height = pyautogui.size()
        index = landmarks[8]
        margin = 0.05
        nx = min(1.0 - margin, max(margin, index.x))
        ny = min(1.0 - margin, max(margin, index.y))
        target_x = int((nx - margin) / (1.0 - 2 * margin) * (screen_width - 1))
        target_y = int((ny - margin) / (1.0 - 2 * margin) * (screen_height - 1))
        if not cursor_initialized:
            last_cursor_x = target_x
            last_cursor_y = target_y
            cursor_initialized = True
        smoothing = 0.35
        cursor_x = int(last_cursor_x + (target_x - last_cursor_x) * smoothing)
        cursor_y = int(last_cursor_y + (target_y - last_cursor_y) * smoothing)
        last_cursor_x = cursor_x
        last_cursor_y = cursor_y
        pyautogui.moveTo(cursor_x, cursor_y, duration=0)
    except Exception:
        pass


def reset_cursor_tracking():
    global cursor_initialized, last_cursor_x, last_cursor_y
    cursor_initialized = False
    last_cursor_x = None
    last_cursor_y = None


def do_single_click():
    global last_click_time
    now = time.time()
    if now - last_click_time < 0.45:
        return
    last_click_time = now
    try:
        pyautogui.click(button="left")
        set_status("SINGLE CLICK / SELECT")
    except Exception as e:
        set_status(f"MOUSE CLICK ERROR: {e}")


def do_double_click():
    global last_double_click_time
    now = time.time()
    if now - last_double_click_time < 0.8:
        return
    last_double_click_time = now
    try:
        pyautogui.doubleClick(button="left", interval=0.12)
        set_status("DOUBLE CLICK / OPEN")
    except Exception as e:
        set_status(f"MOUSE DOUBLE-CLICK ERROR: {e}")


# ==========================================================
# OPEN HAND
# ==========================================================

def is_open_hand(landmarks):

    fingers_open = 0

    if landmarks[8].y < landmarks[6].y:

        fingers_open += 1

    if landmarks[12].y < landmarks[10].y:

        fingers_open += 1

    if landmarks[16].y < landmarks[14].y:

        fingers_open += 1

    if landmarks[20].y < landmarks[18].y:

        fingers_open += 1

    thumb_distance = abs(
        landmarks[4].x -
        landmarks[5].x
    )

    if thumb_distance > 0.06:

        fingers_open += 1

    return fingers_open >= 4


# ==========================================================
# CLOSED HAND
# ==========================================================

def is_closed_hand(landmarks):

    fingers_closed = 0

    if landmarks[8].y > landmarks[6].y:

        fingers_closed += 1

    if landmarks[12].y > landmarks[10].y:

        fingers_closed += 1

    if landmarks[16].y > landmarks[14].y:

        fingers_closed += 1

    if landmarks[20].y > landmarks[18].y:

        fingers_closed += 1

    return fingers_closed >= 3


# ==========================================================
# CAMERA LOOP
# ==========================================================

def camera_loop():

    global CAMERA_INDEX
    global hand_was_closed
    global gesture_triggered
    global save_dialog_active
    global pinky_active
    global two_finger_active

    if not download_model():

        return

    BaseOptions = mp.tasks.BaseOptions

    HandLandmarker = (
        mp.tasks.vision.HandLandmarker
    )

    HandLandmarkerOptions = (
        mp.tasks.vision.HandLandmarkerOptions
    )

    RunningMode = (
        mp.tasks.vision.RunningMode
    )

    options = HandLandmarkerOptions(

        base_options=BaseOptions(
            model_asset_path=MODEL_FILE
        ),

        running_mode=RunningMode.VIDEO,

        num_hands=1,

        min_hand_detection_confidence=0.5,

        min_hand_presence_confidence=0.5,

        min_tracking_confidence=0.5
    )

    camera, CAMERA_INDEX = open_camera(preferred_index=CAMERA_INDEX or 0)

    if camera is None:

        set_status("NO CAMERA FOUND")
        return

    save_camera_index(CAMERA_INDEX)

    set_status(
        "CAMERA READY"
    )

    with HandLandmarker.create_from_options(
        options
    ) as detector:

        while True:

            success, frame = camera.read()

            if not success:

                continue

            frame = cv2.flip(
                frame,
                1
            )

            rgb_frame = cv2.cvtColor(
                frame,
                cv2.COLOR_BGR2RGB
            )

            mp_image = mp.Image(
                image_format=mp.ImageFormat.SRGB,
                data=rgb_frame
            )

            timestamp = int(
                time.monotonic() * 1000
            )

            result = detector.detect_for_video(
                mp_image,
                timestamp
            )

            hand_detected = False

            hand_open = False

            hand_closed = False
            hand_index_only = False
            hand_pinky_only = False
            hand_two_finger = False

            # ------------------------------------------------
            # Holographic drifting grid behind everything
            # ------------------------------------------------

            hud_ui.draw_grid_overlay(frame)

            if result.hand_landmarks:

                hand_detected = True

                landmarks = (
                    result.hand_landmarks[0]
                )

                hand_open = is_open_hand(
                    landmarks
                )

                hand_closed = is_closed_hand(
                    landmarks
                )
                hand_index_only = is_index_only(landmarks)
                hand_pinky_only = is_pinky_only(landmarks)
                hand_two_finger = is_two_finger(landmarks)

                height, width = (
                    frame.shape[:2]
                )

                accent = hud_ui.AMBER if hand_closed else hud_ui.CYAN

                hud_ui.draw_hand_skeleton(
                    frame, landmarks, width, height,
                    line_color=accent, point_color=hud_ui.CYAN
                )

            # =================================================
            # RECEIVER ACCEPT GESTURE: CLOSE PALM / FIST
            # =================================================

            if (
                sender_connected.is_set()
                and not save_dialog_active
                and hand_closed
                and not gesture_triggered
            ):

                with gesture_lock:
                    gesture_triggered = True
                    hand_was_closed = True

                set_status("FIST DETECTED - ACCEPTED")
                receiver_ready.set()

            # =================================================
            # GESTURE MOUSE FOR SAVE AS DIALOG
            # =================================================
            if save_dialog_active and hand_detected:
                if hand_index_only:
                    move_cursor_with_index(landmarks)

                if hand_pinky_only and not pinky_active:
                    pinky_active = True
                    do_single_click()

                if hand_two_finger and not two_finger_active:
                    two_finger_active = True
                    do_double_click()

            if not hand_pinky_only:
                pinky_active = False

            if not hand_two_finger:
                two_finger_active = False

            # =================================================
            # HOLOGRAPHIC HUD PANEL
            # =================================================

            if not hand_detected:

                gesture_text = "NO HAND DETECTED"
                gesture_color = hud_ui.DANGER_RED

            elif hand_closed:

                gesture_text = "CLOSED HAND"
                gesture_color = hud_ui.AMBER

            elif save_dialog_active and hand_pinky_only:

                gesture_text = "PINKY / SINGLE CLICK"
                gesture_color = hud_ui.AMBER

            elif save_dialog_active and hand_two_finger:

                gesture_text = "2 FINGERS / DOUBLE CLICK"
                gesture_color = hud_ui.ELECTRIC_BLUE

            elif save_dialog_active and hand_index_only:

                gesture_text = "INDEX / CURSOR CONTROL"
                gesture_color = hud_ui.CYAN

            elif hand_open:

                gesture_text = "OPEN HAND"
                gesture_color = hud_ui.NEON_GREEN

            else:

                gesture_text = "HAND DETECTED"
                gesture_color = hud_ui.CYAN

            if not sender_connected.is_set():

                instruction = "WAITING FOR SENDER"

            elif save_dialog_active:

                instruction = "INDEX MOVE  |  PINKY SELECT  |  2 FINGERS OPEN"

            elif not receiver_ready.is_set():

                instruction = "CLOSE PALM / FIST TO ACCEPT & SAVE"

            else:

                instruction = "TRANSFER AUTHORIZED"

            with status_lock:

                display_status = (
                    current_status
                )
                received_name = last_received_file

            if received_name and transfer_percent < 0:
                display_status = f"DOWNLOADED: {received_name}"

            panel_accent = (
                hud_ui.NEON_GREEN if receiver_ready.is_set() else hud_ui.CYAN
            )

            hud_ui.draw_hud_panel(
                frame,
                10, 10, 660, 200,
                "// GESTURE FILE RECEIVER",
                [
                    (gesture_text, gesture_color),
                    (instruction, hud_ui.AMBER),
                    (display_status[:60], hud_ui.NEON_GREEN),
                ],
                accent=panel_accent,
            )

            if transfer_percent >= 0:

                h, w = frame.shape[:2]

                hud_ui.draw_radial_progress(
                    frame,
                    center=(w - 90, 100),
                    radius=55,
                    percent=transfer_percent,
                    color=hud_ui.NEON_GREEN,
                )

            hud_ui.glow_text(
                frame, "CLOSE PALM = ACCEPT    INDEX = MOVE    PINKY = CLICK    2 FINGERS = OPEN    C = CAMERA    Q = QUIT", (10, frame.shape[0] - 15),
                0.4, hud_ui.CYAN, 1, glow=3
            )

            cv2.imshow(
                "GestureTransfer Receiver",
                frame
            )

            key = cv2.waitKey(1) & 0xFF

            if key == ord("q"):

                break

            if key == ord("c") and not receiver_ready.is_set():

                chosen_index = ask_for_camera_index(CAMERA_INDEX)

                set_status(f"SWITCHING TO CAMERA {chosen_index}...")

                try:
                    camera.release()
                except Exception:
                    pass

                camera, CAMERA_INDEX = open_camera(preferred_index=chosen_index)

                if camera is None:
                    set_status("CAMERA NOT FOUND")
                    break

                save_camera_index(CAMERA_INDEX)
                set_status(f"NOW USING CAMERA INDEX {CAMERA_INDEX}")

    camera.release()

    cv2.destroyAllWindows()


# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":

    print()
    print("=" * 60)
    print("GESTURE FILE RECEIVER")
    print("=" * 60)
    print()
    CAMERA_INDEX = load_or_ask_camera_index()
    print("Camera index:", CAMERA_INDEX)
    print("Port:", PORT)
    print()
    print("Waiting for sender...")
    print("Receiver: CLOSE PALM/FIST=accept; file auto-saves to Downloads")
    print()

    server_thread = threading.Thread(
        target=server_loop,
        daemon=True
    )

    server_thread.start()

    time.sleep(1)

    camera_loop()
