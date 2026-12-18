@echo off
cd /d "%~dp0"
call instalar.bat
if errorlevel 1 (pause & exit /b 1)
.venv\Scripts\python -m pip install --no-cache-dir -r agente\requirements-hablantes.txt
pause
