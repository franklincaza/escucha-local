@echo off
rem Copia la configuracion de Claude Code (permisos y comandos /diagnosticar /verificar /nueva-funcion) a .claude
cd /d "%~dp0"
xcopy /e /i /y claude-config .claude >nul
if errorlevel 1 (echo No se pudo copiar. & pause & exit /b 1)
echo Configuracion de Claude Code lista en .claude\
echo Ya puedes abrir esta carpeta con Claude Code.
pause
