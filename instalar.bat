@echo off
cd /d "%~dp0"
echo === Instalando dependencias del bot ===
if not exist venv python -m venv venv
venv\Scripts\python -m pip install --upgrade pip
venv\Scripts\python -m pip install -r requirements.txt
echo.
echo Listo. Ahora ejecuta iniciar_bot.bat
pause
