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
import sys
import json
import struct
import threading
import time
import tkinter as tk
from tkinter import filedialog, simpledialog, messagebox
import urllib.request

import pyautogui

import hud_ui


# ==========================================================
# CONFIGURATION
# ==========================================================

RECEIVER_PORT = 5001

BUFFER_SIZE = 1024 * 1024

MODEL_FILE = "hand_landmarker.task"

MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/"
    "hand_landmarker/hand_landmarker/float16/1/"
    "hand_landmarker.task"
)

# Where the saved IP lives. Sits NEXT TO the .exe (or the .py
# file when run directly) so it survives app restarts and
# never requires rebuilding.
def get_app_dir():
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))

CONFIG_FILE = os.path.join(get_app_dir(), "sender_config.json")
MODEL_FILE = os.path.join(get_app_dir(), "hand_landmarker.task")

# Filled in at startup by load_or_ask_ip(), and can be changed
# later at any time by pressing "I" in the camera window.
RECEIVER_IP = None


# ==========================================================
# IP CONFIG (load saved IP, or ask for it, or edit it live)
# ==========================================================

def is_valid_ip(value):
    try:
        socket.inet_aton(value)
        return True
    except OSError:
        return False


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(data):
    try:
        with open(CONFIG_FILE, "w") as f:
            json.dump(data, f)
    except Exception as e:
        print("Could not save config:", e)


def load_saved_ip():
    data = load_config()
    ip = data.get("receiver_ip")
    if ip and is_valid_ip(ip):
        return ip
    return None


def save_ip(ip):
    data = load_config()
    data["receiver_ip"] = ip
    save_config(data)


def load_saved_camera_index():
    data = load_config()
    index = data.get("camera_index")
    if isinstance(index, int) and index >= 0:
        return index
    return None


def save_camera_index(index):
    data = load_config()
    data["camera_index"] = index
    save_config(data)


def ask_for_ip(current_ip=None):
    root = tk.Tk()
    root.withdraw()

    try:
        root.attributes("-topmost", True)
    except:
        pass

    while True:
        ip = simpledialog.askstring(
            "Receiver IP Address",
            "Enter your friend's IP address:",
            initialvalue=current_ip or "192.168.0.107",
            parent=root,
        )

        if ip is None:
            # User cancelled. Keep the old IP if we have one,
            # otherwise force them to enter something.
            if current_ip:
                root.destroy()
                return current_ip
            continue

        ip = ip.strip()

        if is_valid_ip(ip):
            root.destroy()
            return ip

        messagebox.showerror(
            "Invalid IP",
            f"'{ip}' doesn't look like a valid IP address (e.g. 192.168.0.107).",
            parent=root,
        )


def load_or_ask_ip():
    saved = load_saved_ip()

    if saved:
        return saved

    ip = ask_for_ip()
    save_ip(ip)
    return ip


def ask_for_camera_index(current_index=None):
    root = tk.Tk()
    root.withdraw()

    try:
        root.attributes("-topmost", True)
    except:
        pass

    while True:
        index = simpledialog.askinteger(
            "Camera Index",
            "Which camera should this app use?\n\n"
            "0 = usually your built-in webcam\n"
            "1, 2, 3... = external cams / virtual cams "
            "(e.g. Camo Studio, OBS Virtual Cam)\n\n"
            "Not sure? Just try 0 first — you can switch "
            "live later by pressing C.",
            initialvalue=current_index if current_index is not None else 0,
            minvalue=0,
            maxvalue=10,
            parent=root,
        )

        if index is None:
            # User cancelled. Keep the old index if we have one,
            # otherwise default to 0.
            root.destroy()
            return current_index if current_index is not None else 0

        root.destroy()
        return index


def load_or_ask_camera_index():
    saved = load_saved_camera_index()

    if saved is not None:
        return saved

    index = ask_for_camera_index()
    save_camera_index(index)
    return index


# ==========================================================
# GLOBAL VARIABLES
# ==========================================================

selected_file = None

status = "PINCH TO OPEN FILE PICKER"

sending = False
waiting_for_open = False
file_picker_active = False

last_pinch_time = 0
pinch_active = False
last_click_time = 0
last_double_click_time = 0
pinky_active = False
two_finger_active = False

# Cursor-control smoothing / bounds. The index finger acts as a virtual mouse.
cursor_initialized = False
last_cursor_x = None
last_cursor_y = None

status_lock = threading.Lock()

# Progress for the radial HUD ring (0-100, -1 = hidden)
transfer_percent = -1


# ==========================================================
# STATUS
# ==========================================================

def set_status(text):
    global status

    with status_lock:
        status = text

    print(text)


# ==========================================================
# DOWNLOAD MEDIAPIPE MODEL
# ==========================================================

def download_model():

    if os.path.exists(MODEL_FILE):
        return True

    print("Downloading MediaPipe hand model...")
    print("Please wait...")

    try:

        urllib.request.urlretrieve(
            MODEL_URL,
            MODEL_FILE
        )

        print("Model downloaded successfully.")
        return True

    except Exception as e:

        print("MODEL DOWNLOAD ERROR:")
        print(e)

        try:
            root = tk.Tk()
            root.withdraw()
            try:
                root.attributes("-topmost", True)
            except:
                pass
            messagebox.showerror(
                "Model Download Failed",
                "Could not download the hand-tracking model.\n\n"
                "Check your internet connection, then try again.\n\n"
                f"Details: {e}",
                parent=root,
            )
            root.destroy()
        except:
            pass

        return False


# ==========================================================
# SELECT FILE
# ==========================================================

def select_file():

    global selected_file
    global file_picker_active

    root = tk.Tk()
    root.withdraw()

    try:
        root.attributes("-topmost", True)
    except:
        pass

    try:
        file_path = filedialog.askopenfilename(
            title="Select file to send",
            parent=root
        )
    finally:
        root.destroy()

    if file_path:

        selected_file = file_path

        set_status(
            "FILE SELECTED: "
            + os.path.basename(file_path)
        )

        return True

    else:

        set_status("NO FILE SELECTED")
        return False


def select_file_thread():
    global file_picker_active
    global waiting_for_open

    try:
        if select_file():
            # This was the important missing state change:
            # after the file picker closes, the Sender must wait
            # for the next OPEN PALM gesture before sending.
            waiting_for_open = True
            set_status("FILE SELECTED - NOW SHOW OPEN PALM TO SEND")
    finally:
        file_picker_active = False


# ==========================================================
# PINCH DETECTION
# ==========================================================

def is_pinch(landmarks):

    thumb = landmarks[4]
    index = landmarks[8]

    distance = (
        (
            (thumb.x - index.x) ** 2
            +
            (thumb.y - index.y) ** 2
        )
        ** 0.5
    )

    return distance < 0.055


def _finger_extended(landmarks, tip_idx, pip_idx):
    return landmarks[tip_idx].y < landmarks[pip_idx].y


def is_index_only(landmarks):
    # Index raised; middle/ring/pinky folded. Thumb is intentionally ignored.
    return (
        _finger_extended(landmarks, 8, 6)
        and not _finger_extended(landmarks, 12, 10)
        and not _finger_extended(landmarks, 16, 14)
        and not _finger_extended(landmarks, 20, 18)
        and not is_pinch(landmarks)
    )


def is_pinky_only(landmarks):
    # Pinky raised; the other four fingers remain folded.
    return (
        _finger_extended(landmarks, 20, 18)
        and not _finger_extended(landmarks, 8, 6)
        and not _finger_extended(landmarks, 12, 10)
        and not _finger_extended(landmarks, 16, 14)
    )


def is_two_finger(landmarks):
    # Index + middle raised, ring + pinky folded.
    return (
        _finger_extended(landmarks, 8, 6)
        and _finger_extended(landmarks, 12, 10)
        and not _finger_extended(landmarks, 16, 14)
        and not _finger_extended(landmarks, 20, 18)
        and not is_pinch(landmarks)
    )


def move_cursor_with_index(landmarks, frame_width, frame_height):
    global cursor_initialized, last_cursor_x, last_cursor_y

    try:
        screen_width, screen_height = pyautogui.size()
        index = landmarks[8]

        # Small edge margin prevents the cursor from getting stuck at the camera border.
        margin = 0.05
        nx = min(1.0 - margin, max(margin, index.x))
        ny = min(1.0 - margin, max(margin, index.y))

        target_x = int((nx - margin) / (1.0 - 2 * margin) * (screen_width - 1))
        target_y = int((ny - margin) / (1.0 - 2 * margin) * (screen_height - 1))

        if not cursor_initialized:
            last_cursor_x = target_x
            last_cursor_y = target_y
            cursor_initialized = True

        # Smooth the cursor so tiny landmark jitter does not shake the pointer.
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
        set_status("SINGLE CLICK")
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
# OPEN HAND DETECTION
# More reliable than the original version
# ==========================================================

def is_open_hand(landmarks):
    """
    Reliable open-palm detection.

    The four main fingers are considered open when their fingertips
    are above their PIP joints. The thumb is checked separately.
    Four or more open fingers are enough to trigger SEND.
    """

    index_open = landmarks[8].y < landmarks[6].y
    middle_open = landmarks[12].y < landmarks[10].y
    ring_open = landmarks[16].y < landmarks[14].y
    pinky_open = landmarks[20].y < landmarks[18].y

    fingers_open = sum([
        index_open,
        middle_open,
        ring_open,
        pinky_open
    ])

    # If all four main fingers are extended, it is an open palm.
    if fingers_open >= 4:
        return True

    # Allow the thumb to help when one finger is slightly bent.
    thumb_open = landmarks[4].x != landmarks[3].x or landmarks[4].y < landmarks[3].y

    return fingers_open >= 3 and thumb_open


# ==========================================================
# SEND FILE
# ==========================================================

def send_file():

    global sending
    global selected_file
    global waiting_for_open
    global transfer_percent

    if selected_file is None:

        sending = False
        waiting_for_open = False

        return

    client = None

    try:

        filename = os.path.basename(
            selected_file
        )

        file_size = os.path.getsize(
            selected_file
        )

        set_status(
            "CONNECTING TO FRIEND..."
        )

        client = socket.socket(
            socket.AF_INET,
            socket.SOCK_STREAM
        )

        client.settimeout(30)

        client.connect(
            (
                RECEIVER_IP,
                RECEIVER_PORT
            )
        )

        set_status(
            "CONNECTED - WAITING FOR FRIEND'S OPEN HAND"
        )

        header = {
            "filename": filename,
            "size": file_size
        }

        header_bytes = json.dumps(
            header
        ).encode("utf-8")

        client.sendall(
            struct.pack(
                "!I",
                len(header_bytes)
            )
        )

        client.sendall(
            header_bytes
        )

        ready_message = client.recv(5)

        if ready_message != b"READY":

            raise Exception(
                "Receiver did not send READY"
            )

        set_status(
            "FRIEND READY - SENDING FILE..."
        )

        sent = 0
        transfer_percent = 0

        with open(
            selected_file,
            "rb"
        ) as file:

            while True:

                data = file.read(
                    BUFFER_SIZE
                )

                if not data:
                    break

                client.sendall(data)

                sent += len(data)

                if file_size > 0:

                    percent = int(
                        sent / file_size * 100
                    )

                else:

                    percent = 100

                transfer_percent = percent

                set_status(
                    f"SENDING {percent}%"
                )

        client.close()
        client = None

        set_status(
            "FILE SENT SUCCESSFULLY!"
        )

        time.sleep(2)

        selected_file = None
        waiting_for_open = False
        transfer_percent = -1

        set_status(
            "PINCH TO SELECT NEXT FILE"
        )

    except Exception as e:

        set_status(
            f"ERROR: {e}"
        )

        print(
            "Transfer error:",
            e
        )

        waiting_for_open = False
        transfer_percent = -1

        time.sleep(2)

    finally:

        if client is not None:

            try:
                client.close()
            except:
                pass

        sending = False


# ==========================================================
# OPEN CAMERA (tries preferred index first, then falls back)
# ==========================================================

CAMERA_INDEX = None  # set at startup: saved config, or default 0

def build_camera_option_list(preferred_index):
    backends = [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]

    options = [(preferred_index, b) for b in backends]

    for fallback_index in [0, 1, 2, 3]:
        if fallback_index == preferred_index:
            continue
        options += [(fallback_index, cv2.CAP_ANY)]

    return options


def open_camera(preferred_index=0):

    camera_options = build_camera_option_list(preferred_index)

    for index, backend in camera_options:

        print(f"Trying camera index {index}...")

        camera = cv2.VideoCapture(index, backend)

        if camera.isOpened():

            time.sleep(0.5)

            success, frame = camera.read()

            if success and frame is not None:

                print(f"Camera {index} opened successfully.")
                return camera, index

        try:
            camera.release()
        except:
            pass

    print()
    print("==============================================")
    print("ERROR: NO CAMERA FOUND")
    print("==============================================")
    print()

    try:
        root = tk.Tk()
        root.withdraw()
        try:
            root.attributes("-topmost", True)
        except:
            pass
        messagebox.showerror(
            "No Camera Found",
            "Could not open a webcam.\n\n"
            "Make sure a camera is connected, not already in "
            "use by another app, and that this app has camera "
            "permission.",
            parent=root,
        )
        root.destroy()
    except:
        pass

    return None, None


# ==========================================================
# CAMERA LOOP
# ==========================================================

def camera_loop():

    global selected_file
    global sending
    global waiting_for_open
    global last_pinch_time
    global pinch_active
    global file_picker_active
    global pinky_active
    global two_finger_active
    global RECEIVER_IP
    global CAMERA_INDEX

    if not download_model():

        print("Cannot start without MediaPipe model.")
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

        print("ERROR: CAMERA NOT FOUND")
        return

    save_camera_index(CAMERA_INDEX)

    set_status(
        "CAMERA READY - SHOW YOUR HAND"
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
            hand_pinch = False
            hand_index_only = False
            hand_pinky_only = False
            hand_two_finger = False

            # ------------------------------------------------
            # Holographic drifting grid, drawn first so it
            # sits "behind" everything else
            # ------------------------------------------------

            hud_ui.draw_grid_overlay(frame)

            if result.hand_landmarks:

                hand_detected = True

                landmarks = result.hand_landmarks[0]

                hand_pinch = is_pinch(
                    landmarks
                )

                hand_open = is_open_hand(
                    landmarks
                )

                hand_index_only = is_index_only(landmarks)
                hand_pinky_only = is_pinky_only(landmarks)
                hand_two_finger = is_two_finger(landmarks)

                height, width = frame.shape[:2]

                accent = hud_ui.MAGENTA if hand_pinch else hud_ui.CYAN

                hud_ui.draw_hand_skeleton(
                    frame, landmarks, width, height,
                    line_color=accent, point_color=hud_ui.CYAN
                )

            # =================================================
            # PINCH TO SELECT FILE
            # =================================================

            if (
                hand_pinch
                and not pinch_active
                and selected_file is None
                and not sending
                and not file_picker_active
            ):

                pinch_active = True

                current_time = time.time()

                if current_time - last_pinch_time > 1:
                    last_pinch_time = current_time
                    file_picker_active = True
                    reset_cursor_tracking()
                    set_status(
                        "PINCH DETECTED - FILE PICKER OPENING"
                    )
                    threading.Thread(
                        target=select_file_thread,
                        daemon=True
                    ).start()

            if not hand_pinch:

                pinch_active = False

            # =================================================
            # VIRTUAL MOUSE CONTROLS WHILE FILE PICKER IS OPEN
            # =================================================
            if file_picker_active and hand_detected:
                if hand_index_only:
                    move_cursor_with_index(
                        landmarks, frame.shape[1], frame.shape[0]
                    )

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
            # OPEN HAND TO SEND
            # =================================================

            if (
                hand_open
                and selected_file is not None
                and waiting_for_open
                and not sending
            ):

                sending = True

                waiting_for_open = False

                set_status(
                    "OPEN HAND DETECTED - SENDING FILE!"
                )

                thread = threading.Thread(
                    target=send_file,
                    daemon=True
                )

                thread.start()

            # =================================================
            # HOLOGRAPHIC HUD PANEL
            # =================================================

            if selected_file:

                file_text = (
                    "FILE: "
                    + os.path.basename(
                        selected_file
                    )
                )[:60]

            else:

                file_text = "FILE: NONE"

            if not hand_detected:

                gesture_text = "NO HAND DETECTED"
                gesture_color = hud_ui.DANGER_RED

            elif hand_pinch:

                gesture_text = "PINCH / FILE PICKER"
                gesture_color = hud_ui.MAGENTA

            elif hand_pinky_only:

                gesture_text = "PINKY / SINGLE CLICK"
                gesture_color = hud_ui.AMBER

            elif hand_two_finger:

                gesture_text = "2 FINGERS / DOUBLE CLICK"
                gesture_color = hud_ui.ELECTRIC_BLUE

            elif hand_index_only:

                gesture_text = "INDEX / CURSOR CONTROL"
                gesture_color = hud_ui.CYAN

            elif hand_open:

                gesture_text = "OPEN HAND / SEND"
                gesture_color = hud_ui.NEON_GREEN

            else:

                gesture_text = "HAND DETECTED"
                gesture_color = hud_ui.CYAN

            with status_lock:
                display_status = status

            panel_accent = hud_ui.CYAN if not sending else hud_ui.NEON_GREEN

            hud_ui.draw_hud_panel(
                frame,
                10, 10, 620, 200,
                "// GESTURE FILE SENDER",
                [
                    (f"TARGET: {RECEIVER_IP}  (I=IP, C=camera)", hud_ui.ELECTRIC_BLUE),
                    (file_text, hud_ui.AMBER),
                    (gesture_text, gesture_color),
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
                frame, "Q = QUIT | PICKER: INDEX=MOVE  PINKY=CLICK  2-FINGERS=DOUBLE CLICK", (10, frame.shape[0] - 15),
                0.35, hud_ui.CYAN, 1, glow=3
            )

            cv2.imshow(
                "GestureTransfer Sender",
                frame
            )

            key = cv2.waitKey(1) & 0xFF

            if key == ord("q"):

                break

            if key == ord("i") and not sending:

                RECEIVER_IP = ask_for_ip(RECEIVER_IP)

                save_ip(RECEIVER_IP)

                set_status(f"TARGET IP UPDATED: {RECEIVER_IP}")

            if key == ord("c") and not sending:

                chosen_index = ask_for_camera_index(CAMERA_INDEX)

                set_status(f"SWITCHING TO CAMERA {chosen_index}...")

                try:
                    camera.release()
                except:
                    pass

                camera, CAMERA_INDEX = open_camera(preferred_index=chosen_index)

                if camera is None:

                    set_status("CAMERA NOT FOUND")
                    break

                save_camera_index(CAMERA_INDEX)

                set_status(f"NOW USING CAMERA INDEX {CAMERA_INDEX}")

    if camera is not None:
        camera.release()

    cv2.destroyAllWindows()


# ==========================================================
# MAIN
# ==========================================================

if __name__ == "__main__":

    print()
    print("=" * 60)
    print("GESTURE FILE SENDER")
    print("=" * 60)
    print()
    print("PINCH  = Open file picker")
    print("INDEX  = Move cursor")
    print("PINKY  = Single left-click")
    print("2 FINGERS = Double left-click / open")
    print("OPEN   = Send selected file")
    print("I      = Change receiver IP")
    print("C      = Change camera index")
    print("Q      = Quit")
    print()

    RECEIVER_IP = load_or_ask_ip()

    CAMERA_INDEX = load_or_ask_camera_index()

    print("Receiver IP:", RECEIVER_IP)
    print("Receiver Port:", RECEIVER_PORT)
    print("Preferred camera index:", CAMERA_INDEX)
    print()

    camera_loop()
