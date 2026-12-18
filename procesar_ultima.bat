@echo off
cd /d "%~dp0"
call instalar.bat
if errorlevel 1 (pause & exit /b 1)
.venv\Scripts\python agente\agente.py procesar %*
pause
