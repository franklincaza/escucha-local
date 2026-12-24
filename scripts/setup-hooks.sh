#!/usr/bin/env bash
# setup-hooks.sh — Activa Git Flow hooks locales
# Ejecutar una vez por clon: bash scripts/setup-hooks.sh

set -e
cd "$(git rev-parse --show-toplevel)"

git config core.hooksPath .githooks
chmod +x .githooks/pre-commit .githooks/commit-msg .githooks/pre-push scripts/proyecto.sh

echo ""
echo "  [OK] Hooks de Git Flow activados."
echo "  Ruta configurada: .githooks/"
echo ""
echo "  Reglas activas:"
echo "    - Commits bloqueados en main y develop"
echo "    - Nombres de rama validados (feature/, bugfix/, hotfix/, etc.)"
echo "    - Formato obligatorio: [tipo]: descripcion"
echo "    - Push a main/develop bloqueado"
echo ""
echo "  Siguiente paso:"
echo "    git checkout -b develop"
echo "    git push -u origin develop"
echo ""
