@echo off
title Escucha Local
cls

powershell -NoLogo -NoProfile -Command "& { $b = '  ' + ('=' * 56); Write-Host ''; Write-Host $b -ForegroundColor DarkCyan; Write-Host '    ESCUCHA LOCAL  -  Grabador de reuniones y clases' -ForegroundColor White; Write-Host $b -ForegroundColor DarkCyan; Write-Host '' }"

cd /d "%~dp0"

echo.
echo  [1/4] Verificando dependencias del agente...
call instalar.bat
if errorlevel 1 (
    powershell -NoLogo -NoProfile -Command "Write-Host '  [ERROR] Fallo la instalacion. Revisa el mensaje anterior.' -ForegroundColor Red"
    echo.
    pause & exit /b 1
)
powershell -NoLogo -NoProfile -Command "Write-Host '  [OK] Agente listo.' -ForegroundColor Green"
echo.

echo  [2/4] Verificando la interfaz web...
if not exist "%~dp0frontend\dist\index.html" (
    echo         Construyendo por primera vez, puede tardar 1-2 min...
    pushd "%~dp0frontend"
    call npm install --no-fund --no-audit --loglevel=error 2>nul
    call npm run build 2>nul
    popd
    if not exist "%~dp0frontend\dist\index.html" (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [AVISO] No se pudo construir. Instala Node.js desde nodejs.org' -ForegroundColor Yellow"
    ) else (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [OK] Interfaz construida.' -ForegroundColor Green"
    )
) else (
    powershell -NoLogo -NoProfile -Command "Write-Host '  [OK] Interfaz lista.' -ForegroundColor Green"
)
echo.

echo  [3/4] Verificando backend Docker (Whisper, diarizacion)...
wsl docker version >nul 2>&1
if not errorlevel 1 (
    if not exist "%~dp0.env" (if exist "%~dp0.env.example" copy "%~dp0.env.example" "%~dp0.env" >nul)
    if not exist "%~dp0grabaciones" mkdir "%~dp0grabaciones"
    if not exist "%~dp0modelos" mkdir "%~dp0modelos"
    echo         Levantando contenedores en WSL...
    wsl bash "%~dp0docker_up.sh"
    if errorlevel 1 (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [AVISO] Docker no arranco. Procesamiento local activo.' -ForegroundColor Yellow"
    ) else (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [OK] Backend Docker activo.' -ForegroundColor Green"
    )
) else (
    powershell -NoLogo -NoProfile -Command "Write-Host '  [AVISO] Docker no disponible. Procesamiento local activo.' -ForegroundColor Yellow"
)
echo.

powershell -NoLogo -NoProfile -Command "& { $l = '  ' + ('-' * 56); Write-Host '  [4/4] Iniciando el agente...' -ForegroundColor White; Write-Host ''; Write-Host '  Interfaz : http://127.0.0.1:8765  (se abre automaticamente)' -ForegroundColor Cyan; Write-Host '  Atajos   : Ctrl+Alt+R rescatar  |  Ctrl+Alt+N grabar  |  Ctrl+Alt+S detener' -ForegroundColor DarkGray; Write-Host '  Consola  : escribe q + Enter para salir' -ForegroundColor DarkGray; Write-Host $l -ForegroundColor DarkGray; Write-Host '' }"

:agente
.venv\Scripts\python agente\agente.py escuchar %*

echo.
powershell -NoLogo -NoProfile -Command "Write-Host '  El agente se detuvo. Cierra esta ventana o presiona una tecla.' -ForegroundColor DarkGray"
echo.
pause
