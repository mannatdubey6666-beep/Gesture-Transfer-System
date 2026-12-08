# GestureTransfer — Futuristic Build

## Gesture flow
- Sender: **Pinch** → choose file → **Open Palm** → send.
- Receiver: incoming file → **Close Palm / Make Fist** → accept → choose save location → receive.

## Configuration
- Sender saves receiver IP and camera index in `sender_config.json`.
- Receiver saves camera index in `receiver_config.json`.
- Press `C` in either camera window to change camera.
- Press `I` in Sender to change receiver IP.
- Press `Q` to quit.

## Startup
Run `GestureTransfer.py`. It gives you a futuristic Sender/Receiver launcher.
Missing `opencv-python`, `mediapipe`, or `numpy` are checked and installed automatically before the node imports them.

Keep `hand_landmarker.task` next to the scripts, or let the existing code download it on first start.


Sender gesture controls:
- PINCH: open file picker
- INDEX ONLY: move system cursor in all directions
- PINKY ONLY: single left-click/select
- INDEX + MIDDLE: double left-click/open
- OPEN PALM: send selected file
- Receiver FIST: accept incoming transfer
