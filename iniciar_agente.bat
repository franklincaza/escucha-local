@echo off
cd /d "%~dp0"
call instalar.bat
if errorlevel 1 (pause & exit /b 1)
rem Graba en Windows. Control: esta consola, Ctrl+Alt+R/N/S o http://localhost:8080
.venv\Scripts\python agente\agente.py escuchar %*
pause
