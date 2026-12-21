@echo off
rem Instala/actualiza el entorno del agente en .venv (todo en este disco, nada en C:)
cd /d "%~dp0"
set "TEMP=%~dp0tmp"
set "TMP=%~dp0tmp"
set "PIP_CACHE_DIR=%~dp0tmp\pip"
set "HF_HOME=%~dp0modelos"
if not exist tmp mkdir tmp
if exist .venv\Scripts\python.exe if exist .venv\.instalado fc /b agente\requirements.txt .venv\.instalado >nul 2>&1 && goto listo
echo.
echo Instalando / actualizando el agente (tarda unos minutos)...
echo No cierres esta ventana.
echo.
if exist .venv\Scripts\python.exe goto pip
if exist .venv rmdir /s /q .venv
py -3 -m venv .venv
if errorlevel 1 python -m venv .venv
if not exist .venv\Scripts\python.exe goto error
:pip
.venv\Scripts\python -m ensurepip --upgrade >nul 2>&1
.venv\Scripts\python -m pip install --no-cache-dir --upgrade pip
if errorlevel 1 goto error
.venv\Scripts\python -m pip install --no-cache-dir -r agente\requirements.txt
if errorlevel 1 goto error
copy /y agente\requirements.txt .venv\.instalado >nul
rem Activar hooks de Git Flow (funciona con cualquier cliente: VS Code, GitHub Desktop, CLI)
where git >nul 2>&1 && git config core.hooksPath .githooks >nul 2>&1
echo.
echo Instalacion completa.
:listo
rem Icono del escritorio: se crea una sola vez (si lo borras: comando "instalar acceso")
if not exist .venv\.acceso call :acceso
exit /b 0
:acceso
.venv\Scripts\python agente\lanzador.py --crear-acceso && type nul > .venv\.acceso
exit /b 0
:error
echo.
echo ==================================================
echo  ERROR en la instalacion. Copia el mensaje de arriba.
echo ==================================================
exit /b 1
