@echo off
rem Instala todo desde cero: Python, el agente y lo que falte (ffmpeg, Node, interfaz, Whisper)
cd /d "%~dp0"
py -3 --version >nul 2>&1 || python --version >nul 2>&1
if errorlevel 1 goto sin_python
call instalar.bat
if errorlevel 1 (pause & exit /b 1)
.venv\Scripts\python agente\agente.py instalar todo
pause
exit /b
:sin_python
echo No encontre Python. Voy a instalarlo con winget (ocupa unos 150 MB en C:).
echo Cierra esta ventana si no quieres. Para continuar,
pause
winget install -e --id Python.Python.3.13
echo.
echo Cuando termine, cierra esta ventana y abre instalar_todo.bat otra vez.
pause
