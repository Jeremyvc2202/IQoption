@echo off
cd /d "%~dp0"
title Motor Trading Bot (no cerrar)
if not exist venv\Scripts\python.exe (
  echo Primero ejecuta instalar.bat
  pause
  exit /b
)
start "" "http://localhost/trading%%20bot/"
venv\Scripts\python bot\server.py
pause
