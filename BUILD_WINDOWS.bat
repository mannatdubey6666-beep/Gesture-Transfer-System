@echo off
setlocal EnableExtensions
cd /d "%~dp0"

title GestureTransfer - Two EXE Builder

echo.
echo ============================================================
echo   GESTURETRANSFER // TWO EXE WINDOWS BUILDER
echo ============================================================
echo.

where py >nul 2>nul
if errorlevel 1 (
  echo Python was not found on PATH.
  echo Install Python 3.12 from python.org and enable Add Python to PATH.
  pause
  exit /b 1
)

if not exist ".venv\Scripts\python.exe" (
  echo [1/6] Creating private Python environment...
  py -3.12 -m venv .venv
  if errorlevel 1 goto :fail
)

set "PY=.venv\Scripts\python.exe"

echo [2/6] Updating pip...
"%PY%" -m pip install --upgrade pip
if errorlevel 1 goto :fail

echo [3/6] Installing dependencies...
"%PY%" -m pip install --upgrade opencv-python mediapipe numpy pyautogui pyinstaller
if errorlevel 1 goto :fail

if not exist "hand_landmarker.task" (
  echo [4/6] Downloading MediaPipe hand model...
  powershell -NoProfile -ExecutionPolicy Bypass -Command "Invoke-WebRequest -UseBasicParsing 'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task' -OutFile 'hand_landmarker.task'"
  if errorlevel 1 goto :fail
) else (
  echo [4/6] Hand model already present.
)

echo [5/6] Building ONLY Sender and Receiver...
if exist build rmdir /s /q build
if exist dist rmdir /s /q dist
if exist GestureTransfer-Sender.spec del /q GestureTransfer-Sender.spec
if exist GestureTransfer-Receiver.spec del /q GestureTransfer-Receiver.spec

set "MPFLAGS=--collect-all mediapipe --collect-submodules mediapipe.tasks.c"

"%PY%" -m PyInstaller --noconfirm --clean --windowed --onefile --name GestureTransfer-Sender %MPFLAGS% sender.py
if errorlevel 1 goto :fail

"%PY%" -m PyInstaller --noconfirm --clean --windowed --onefile --name GestureTransfer-Receiver %MPFLAGS% receiver.py
if errorlevel 1 goto :fail

echo [6/6] Creating portable app folder...
if exist "GestureTransfer-App" rmdir /s /q "GestureTransfer-App"
mkdir "GestureTransfer-App"
copy /y "dist\GestureTransfer-Sender.exe" "GestureTransfer-App\GestureTransfer-Sender.exe" >nul
copy /y "dist\GestureTransfer-Receiver.exe" "GestureTransfer-App\GestureTransfer-Receiver.exe" >nul
copy /y "hand_landmarker.task" "GestureTransfer-App\hand_landmarker.task" >nul

>"GestureTransfer-App\README.txt" echo GestureTransfer Windows App - TWO EXE EDITION
>>"GestureTransfer-App\README.txt" echo.
>>"GestureTransfer-App\README.txt" echo Sender: run GestureTransfer-Sender.exe
>>"GestureTransfer-App\README.txt" echo Receiver: run GestureTransfer-Receiver.exe
>>"GestureTransfer-App\README.txt" echo Receiver does not need Sender IP. It listens on port 5001.
>>"GestureTransfer-App\README.txt" echo Sender stores Receiver IPv4 in sender_config.json.
>>"GestureTransfer-App\README.txt" echo Camera index is stored per computer. Press C to change it.
>>"GestureTransfer-App\README.txt" echo Sender: press I to change Receiver IP.
>>"GestureTransfer-App\README.txt" echo Sender: PINCH opens the file picker; INDEX moves cursor; PINKY single-clicks; 2-FINGERS double-clicks; OPEN PALM sends.
>>"GestureTransfer-App\README.txt" echo Receiver: CLOSE PALM / FIST accepts; then choose Save As location.

echo.
echo ============================================================
echo BUILD COMPLETE - ONLY TWO EXES CREATED
 echo.
echo   %CD%\GestureTransfer-App\GestureTransfer-Sender.exe
echo   %CD%\GestureTransfer-App\GestureTransfer-Receiver.exe
echo ============================================================
pause
exit /b 0

:fail
echo.
echo ============================================================
echo BUILD FAILED. Read the error above.
echo ============================================================
pause
exit /b 1
