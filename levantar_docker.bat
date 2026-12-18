@echo off
rem Levanta backend + frontend en Docker y abre la interfaz
cd /d "%~dp0"
docker version >nul 2>&1
if errorlevel 1 (echo Docker Desktop no esta abierto o no esta instalado. & pause & exit /b 1)
if not exist .env copy .env.example .env >nul
if not exist grabaciones mkdir grabaciones
if not exist modelos mkdir modelos
docker compose up -d --build
if errorlevel 1 (pause & exit /b 1)
echo.
echo Listo: http://localhost:8080   (deja abierto iniciar_agente.bat para grabar)
start http://localhost:8080
timeout /t 5 >nul
