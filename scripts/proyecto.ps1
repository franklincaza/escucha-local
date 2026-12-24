# proyecto.ps1 — envoltorio de PowerShell para scripts/proyecto.sh
# Uso: .\scripts\proyecto.ps1 lista | crear "titulo" | rama 12 | estado 12 Done | setup
# Prefiere Git Bash; si solo hay WSL, también funciona (se usa ruta relativa).
$Raiz = Split-Path -Parent $PSScriptRoot
$Bash = $null
foreach ($c in "$env:ProgramFiles\Git\bin\bash.exe", "${env:ProgramFiles(x86)}\Git\bin\bash.exe", "$env:LocalAppData\Programs\Git\bin\bash.exe") {
    if (Test-Path $c) { $Bash = $c; break }
}
if (-not $Bash) { $Bash = (Get-Command bash -ErrorAction SilentlyContinue).Source }
if (-not $Bash) { Write-Host "[error] no encuentro bash: instala Git para Windows o WSL" -ForegroundColor Red; exit 1 }
Push-Location $Raiz
try { & $Bash scripts/proyecto.sh @args; exit $LASTEXITCODE } finally { Pop-Location }
