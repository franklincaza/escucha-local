@echo off
title Escucha Local
cls

powershell -NoLogo -NoProfile -Command "& { $b = '  ' + ('=' * 56); Write-Host ''; Write-Host $b -ForegroundColor DarkCyan; Write-Host '    ESCUCHA LOCAL  -  Grabador de reuniones y clases' -ForegroundColor White; Write-Host $b -ForegroundColor DarkCyan; Write-Host '' }"

cd /d "%~dp0"

rem Activar hooks de Git Flow en este clon (silencioso, idem-potente)
where git >nul 2>&1 && git config core.hooksPath .githooks >nul 2>&1

rem --- Auto-actualizacion desde GitHub ---
where git >nul 2>&1
if errorlevel 1 goto :post_update
git fetch origin main --quiet >nul 2>&1
if errorlevel 1 goto :post_update
set _CAMBIOS=0
for /f %%n in ('git rev-list HEAD..origin/main --count 2^>nul') do set _CAMBIOS=%%n
if "%_CAMBIOS%"=="0" goto :post_update
powershell -NoLogo -NoProfile -Command "Write-Host '  [->] %_CAMBIOS% cambio(s) nuevo(s). Actualizando desde GitHub...' -ForegroundColor Cyan"
for /f %%h in ('git rev-parse HEAD 2^>nul') do set _PREV=%%h
git pull origin main --quiet >nul 2>&1
if errorlevel 1 (
    powershell -NoLogo -NoProfile -Command "Write-Host '  [AVISO] No se pudo actualizar. Continuando con version local.' -ForegroundColor Yellow"
    goto :post_update
)
set _REQ=
for /f %%f in ('git diff --name-only %_PREV% HEAD -- agente\requirements.txt 2^>nul') do set _REQ=1
if defined _REQ (
    powershell -NoLogo -NoProfile -Command "Write-Host '  [->] Dependencias cambiadas, reinstalando...' -ForegroundColor Cyan"
    call "%~dp0instalar.bat"
)
set _FE=
for /f %%f in ('git diff --name-only %_PREV% HEAD -- frontend\src frontend\package.json 2^>nul') do set _FE=1
if defined _FE (
    if exist "%~dp0frontend\node_modules" (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [->] Frontend cambiado, reconstruyendo...' -ForegroundColor Cyan"
        pushd "%~dp0frontend"
        call npm run build --loglevel=error >nul 2>&1
        popd
    )
)
powershell -NoLogo -NoProfile -Command "Write-Host '  [OK] App actualizada.' -ForegroundColor Green"
echo.
:post_update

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
set _DOCKER_OK=0
rem Docker nativo (Docker Desktop para Windows) - sin WSL
docker version >nul 2>&1
if not errorlevel 1 set _DOCKER_OK=native
rem Docker via WSL - solo si el nativo no esta, con timeout de 5 s para no colgarse
if "%_DOCKER_OK%"=="0" (
    powershell -NoLogo -NoProfile -Command "try{$j=Start-Job{wsl docker version 2>$null};$ok=$j|Wait-Job -Timeout 5;Remove-Job $j -Force;if($ok){'wsl'}else{'0'}}catch{'0'}" > "%TEMP%\~escucha_wsl.tmp" 2>nul
    set /p _DOCKER_OK=<"%TEMP%\~escucha_wsl.tmp"
    del "%TEMP%\~escucha_wsl.tmp" >nul 2>&1
)
if "%_DOCKER_OK%"=="native" (
    if not exist "%~dp0grabaciones" mkdir "%~dp0grabaciones"
    if not exist "%~dp0modelos" mkdir "%~dp0modelos"
    echo         Levantando contenedores (Docker Desktop)...
    docker compose up -d >nul 2>&1
    if errorlevel 1 (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [AVISO] Docker no arranco. Procesamiento local activo.' -ForegroundColor Yellow"
    ) else (
        powershell -NoLogo -NoProfile -Command "Write-Host '  [OK] Backend Docker activo.' -ForegroundColor Green"
    )
) else if "%_DOCKER_OK%"=="wsl" (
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
