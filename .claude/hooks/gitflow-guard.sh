#!/usr/bin/env bash
# gitflow-guard.sh — Claude Code PreToolUse hook
# Bloquea comandos Bash que rompen el flujo Git Flow.
# Recibe el tool call como JSON por stdin; sale con codigo 2 para bloquear.

INPUT=$(cat)

# Extraer el comando del JSON
if command -v python &>/dev/null; then
    CMD=$(echo "$INPUT" | python -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(d.get('tool_input', {}).get('command', ''))
except Exception:
    pass
" 2>/dev/null)
elif command -v python3 &>/dev/null; then
    CMD=$(echo "$INPUT" | python3 -c "
import sys, json
try:
    d = json.load(sys.stdin)
    print(d.get('tool_input', {}).get('command', ''))
except Exception:
    pass
" 2>/dev/null)
else
    CMD=$(echo "$INPUT" | grep -o '"command"[^,}]*' | sed 's/"command"[^"]*"\([^"]*\)".*/\1/' | head -1)
fi

[ -z "$CMD" ] && exit 0

BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo "")
PROTECTED_RE='^(main|develop)$'
BRANCH_REGEX='^(main|develop|(feature|bugfix|hotfix|refactor|docs|test|chore)\/[a-z0-9._-]+|release\/[0-9]+\.[0-9]+\.[0-9]+)$'

bloq() {
    echo "" >&2
    echo "  [Git Flow bloqueado] $1" >&2
    echo "" >&2
    echo "  Flujo correcto:" >&2
    echo "    1. git pull origin develop" >&2
    echo "    2. git checkout -b feature/descripcion  (o bugfix/, hotfix/, etc.)" >&2
    echo "    3. git commit -m '[feat]: descripcion del cambio'" >&2
    echo "    4. git push -u origin feature/descripcion" >&2
    echo "    5. gh pr create --base develop --title '[feat]: descripcion'" >&2
    echo "    6. NUNCA hagas merge. Espera aprobacion humana." >&2
    echo "" >&2
    exit 2
}

# --- push hacia main/develop ---
if echo "$CMD" | grep -qE '^\s*git push'; then
    if echo "$CMD" | grep -qE '\b(main|develop)\b'; then
        bloq "No puedes hacer push directo a main o develop. Crea un PR."
    fi
    if echo "$CMD" | grep -qE '\s(-f|--force)\b'; then
        DEST=$(echo "$CMD" | grep -oE '\b(main|develop)\b' | head -1)
        [ -n "$DEST" ] && bloq "No puedes hacer force push a '$DEST'."
    fi
fi

# --- no-verify: salta los hooks ---
if echo "$CMD" | grep -qE '\-\-no-verify'; then
    echo "" >&2
    echo "  [Git Flow bloqueado] --no-verify salta los hooks de Git Flow. No esta permitido." >&2
    echo "" >&2
    exit 2
fi

# --- commit en main/develop ---
if echo "$CMD" | grep -qE '^\s*git commit' && echo "$BRANCH" | grep -qE "$PROTECTED_RE"; then
    bloq "No puedes hacer commits directamente en '$BRANCH'."
fi

# --- merge en main/develop ---
if echo "$CMD" | grep -qE '^\s*git merge' && echo "$BRANCH" | grep -qE "$PROTECTED_RE"; then
    bloq "No hagas merge manual en '$BRANCH'. Usa un PR en GitHub."
fi

# --- reset --hard en rama protegida ---
if echo "$CMD" | grep -qE '^\s*git reset\s+--hard' && echo "$BRANCH" | grep -qE "$PROTECTED_RE"; then
    bloq "No puedes hacer reset --hard en '$BRANCH'."
fi

# --- rebase en rama protegida ---
if echo "$CMD" | grep -qE '^\s*git rebase' && echo "$BRANCH" | grep -qE "$PROTECTED_RE"; then
    bloq "No hagas rebase en '$BRANCH'. Usa un PR."
fi

# --- gh pr merge (siempre bloqueado para Claude) ---
if echo "$CMD" | grep -qE '^\s*gh pr merge'; then
    echo "" >&2
    echo "  [Git Flow bloqueado] Los merges los aprueba un humano en GitHub." >&2
    echo "  Muestra el link del PR al usuario y espera su aprobacion." >&2
    echo "" >&2
    exit 2
fi

# --- checkout -b o switch -c con nombre invalido ---
NEW_BRANCH=""
if echo "$CMD" | grep -qE 'git checkout\s+-[bB]\s+'; then
    NEW_BRANCH=$(echo "$CMD" | sed -E 's/.*checkout\s+-[bB]\s+([^ ]+).*/\1/')
elif echo "$CMD" | grep -qE 'git switch\s+-c\s+'; then
    NEW_BRANCH=$(echo "$CMD" | sed -E 's/.*switch\s+-c\s+([^ ]+).*/\1/')
fi

if [ -n "$NEW_BRANCH" ] && ! echo "$NEW_BRANCH" | grep -qE "$BRANCH_REGEX"; then
    echo "" >&2
    echo "  [Git Flow bloqueado] Nombre de rama invalido: '$NEW_BRANCH'" >&2
    echo "" >&2
    echo "  Ejemplos validos:" >&2
    echo "    feature/agregar-exportacion-notion" >&2
    echo "    bugfix/error-en-transcripcion" >&2
    echo "    hotfix/fallo-critico-en-captura" >&2
    echo "    release/1.3.0" >&2
    echo "" >&2
    exit 2
fi

exit 0
