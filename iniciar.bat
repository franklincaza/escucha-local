@echo off
cd /d "%~dp0"
call instalar.bat
if errorlevel 1 (pause & exit /b 1)
rem (compatibilidad) igual que iniciar_agente.bat
.venv\Scripts\python agente\agente.py escuchar %*
pause
