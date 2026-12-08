# GestureTransfer — Windows Desktop Build

## Important: MediaPipe EXE fix

The previous Windows build could start but fail with:

`No module named 'mediapipe.tasks.c'`

This version fixes the PyInstaller packaging by explicitly collecting the complete MediaPipe package and its `mediapipe.tasks.c` submodules.

## Build

1. Extract this folder on Windows.
2. Open a terminal in this folder.
3. Run `BUILD_WINDOWS.bat`.
4. Wait for the build to finish.
5. Open `GestureTransfer-App`.
6. Double-click `GestureTransfer.exe`.

The build uses a private Python 3.12 virtual environment, so it does not modify your normal Python installation.

## Network

The Receiver listens on `0.0.0.0:5001` and does not need the Sender IP.
The Sender stores the Receiver's IPv4 address and connects to port 5001.

## Controls

- Sender: `I` = change Receiver IP, `C` = change camera, `Q` = quit
- Receiver: `C` = change camera, `Q` = quit
- Sender: pinch selects a file; open palm sends
- Receiver: fist accepts an incoming file, then choose save location


Sender gesture controls:
- PINCH: open file picker
- INDEX ONLY: move system cursor in all directions
- PINKY ONLY: single left-click/select
- INDEX + MIDDLE: double left-click/open
- OPEN PALM: send selected file
- Receiver FIST: accept incoming transfer
