@echo off
cd /d "%~dp0"
py -m pip install opencv-python mediapipe numpy
py GestureTransfer.py
pause
