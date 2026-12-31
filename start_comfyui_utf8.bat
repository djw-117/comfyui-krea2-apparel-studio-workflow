@echo off
chcp 65001>nul
setlocal
rem Start this only when ComfyUI is not already running.
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "COMFY_PY=E:\ComfyUI-aki\ComfyUI-aki-v3\python\python.exe"
set "COMFY_DIR=E:\ComfyUI-aki\ComfyUI-aki-v3\ComfyUI"
if not exist "%COMFY_PY%" (
  echo ComfyUI Python not found: %COMFY_PY%
  pause
  exit /b 1
)
start "ComfyUI-Krea2-8188" "%COMFY_PY%" -s "%COMFY_DIR%\main.py" --listen 127.0.0.1 --port 8188 --disable-auto-launch
echo ComfyUI is starting at http://127.0.0.1:8188
echo Wait 1-2 minutes on the first start, then double-click run_batch.bat.
endlocal
