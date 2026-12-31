@echo off
chcp 65001>nul
setlocal
set "PYTHONUTF8=1"
set "PYTHONIOENCODING=utf-8"
set "COMFY_PY=E:\ComfyUI-aki\ComfyUI-aki-v3\python\python.exe"
if not exist "%COMFY_PY%" (
  echo ComfyUI Python not found: %COMFY_PY%
  echo Edit COMFY_PY in this file to your ComfyUI python.exe path.
  pause
  exit /b 1
)
"%COMFY_PY%" -u "%~dp0batch_convert.py" %*
set "RC=%ERRORLEVEL%"
if "%~1"=="" pause
endlocal & exit /b %RC%
