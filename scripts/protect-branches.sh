#!/usr/bin/env bash
# protect-branches.sh — Configura proteccion de ramas en GitHub via gh CLI
#
# REQUISITOS:
#   - gh auth login  (con permisos admin en el repo)
#   - Que la rama 'develop' ya exista en GitHub
#   - Que el workflow gitflow-check.yml haya corrido al menos una vez
#     (GitHub necesita ver el check antes de poder requerirlo)
#
# NO LO EJECUTA CLAUDE. Ejecutalo tu:
#   bash scripts/protect-branches.sh

set -e

OWNER=$(gh repo view --json owner -q .owner.login 2>/dev/null)
REPO=$(gh repo view --json name -q .name 2>/dev/null)

if [ -z "$OWNER" ] || [ -z "$REPO" ]; then
    echo "Error: no se pudo detectar el repo. Ejecuta 'gh auth login' primero."
    exit 1
fi

echo "Protegiendo ramas de $OWNER/$REPO ..."

protect_branch() {
    BRANCH=$1
    echo "  -> Configurando $BRANCH ..."
    gh api -X PUT "repos/$OWNER/$REPO/branches/$BRANCH/protection" \
        --input - <<'JSON'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["gitflow-check"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": false,
    "required_approving_review_count": 1
  },
  "restrictions": null,
  "allow_force_pushes": false,
  "allow_deletions": false
}
JSON
    echo "  [OK] $BRANCH protegida."
}

protect_branch "main"
protect_branch "develop"

echo ""
echo "  [OK] Proteccion configurada en main y develop:"
echo "    - PR obligatorio con minimo 1 aprobacion"
echo "    - Status check 'gitflow-check' obligatorio"
echo "    - Aprobaciones anteriores descartadas al nuevo push"
echo "    - Force push bloqueado"
echo "    - Borrado de rama bloqueado"
echo "    - Aplica tambien a administradores"
echo ""
echo "  NOTA: si trabajas solo, considera bajar required_approving_review_count a 0"
echo "  para poder hacer merge sin esperar aprobacion de otro."
echo ""
