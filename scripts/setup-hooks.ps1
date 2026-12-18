# setup-hooks.ps1 — Activa Git Flow hooks locales (Windows PowerShell)
# Ejecutar una vez por clon: .\scripts\setup-hooks.ps1

$Root = git rev-parse --show-toplevel
Set-Location $Root

git config core.hooksPath .githooks

Write-Host ""
Write-Host "  [OK] Hooks de Git Flow activados." -ForegroundColor Green
Write-Host "  Ruta configurada: .githooks/" -ForegroundColor Cyan
Write-Host ""
Write-Host "  Reglas activas:" -ForegroundColor White
Write-Host "    - Commits bloqueados en main y develop"
Write-Host "    - Nombres de rama validados (feature/, bugfix/, hotfix/, etc.)"
Write-Host "    - Formato obligatorio: [tipo]: descripcion"
Write-Host "    - Push a main/develop bloqueado"
Write-Host ""
Write-Host "  Siguiente paso:" -ForegroundColor Yellow
Write-Host "    git checkout -b develop"
Write-Host "    git push -u origin develop"
Write-Host ""
