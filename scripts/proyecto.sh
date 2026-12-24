#!/usr/bin/env bash
# proyecto.sh — gestiona las tareas del repo en el GitHub Project "Escucha Local".
#
# Cada tarea = un issue del repo que vive en el Project (columna Status:
# Todo -> In Progress -> Done). Los pendientes ya no se anotan en CLAUDE.md.
#
# Uso (Linux/macOS/Git Bash):  scripts/proyecto.sh <comando>
#      (PowerShell):           .\scripts\proyecto.ps1 <comando>
#
# Comandos:
#   bash scripts/proyecto.sh setup              crea el Project y carga los pendientes iniciales
#   bash scripts/proyecto.sh lista [estado]     lista las tareas (Todo | "In Progress" | Done)
#   bash scripts/proyecto.sh crear "titulo" [etiquetas]   nueva tarea (issue + Project)
#   bash scripts/proyecto.sh rama <n> [tipo]    crea la rama feature/<n>-slug desde develop
#   bash scripts/proyecto.sh estado <n> <Todo|"In Progress"|Done>
#   bash scripts/proyecto.sh hook-push          lo llama .githooks/pre-push (nunca bloquea)
#
# Requiere: gh con el permiso "project" -> gh auth refresh -s project

set -u
TITULO="Escucha Local"
REPO=$(gh repo view --json nameWithOwner -q .nameWithOwner 2>/dev/null) || { echo "[error] gh no ve el repo"; exit 1; }
OWNER=${REPO%%/*}

numero_proyecto() {
  gh project list --owner "$OWNER" --format json \
    --jq ".projects[] | select(.title==\"$TITULO\") | .number" 2>/dev/null | head -1
}

agregar() { # <issue> -> imprime el id del item en el Project
  gh project item-add "$NUM" --owner "$OWNER" --format json --jq .id \
    --url "https://github.com/$REPO/issues/$1" 2>/dev/null
}

mover() { # <issue> <estado>
  local issue=$1 estado=$2 pid item fid oid
  NUM=$(numero_proyecto)
  [ -z "$NUM" ] && { echo "[aviso] no existe el Project '$TITULO' (o falta: gh auth refresh -s project)"; return 1; }
  pid=$(gh project view "$NUM" --owner "$OWNER" --format json --jq .id)
  item=$(gh project item-list "$NUM" --owner "$OWNER" --limit 500 --format json \
    --jq ".items[] | select(.content.number==$issue) | .id" | head -1)
  [ -z "$item" ] && item=$(agregar "$issue")
  [ -z "$item" ] && { echo "[aviso] #$issue no se pudo agregar al Project"; return 1; }
  fid=$(gh project field-list "$NUM" --owner "$OWNER" --format json --jq '.fields[] | select(.name=="Status") | .id')
  oid=$(gh project field-list "$NUM" --owner "$OWNER" --format json \
    --jq ".fields[] | select(.name==\"Status\") | .options[] | select(.name==\"$estado\") | .id")
  [ -z "$fid" ] || [ -z "$oid" ] && { echo "[aviso] estado '$estado' no existe en el Project"; return 1; }
  gh project item-edit --id "$item" --project-id "$pid" --field-id "$fid" \
    --single-select-option-id "$oid" >/dev/null && echo "[info] #$issue -> $estado"
}

crear_issue() { # <titulo> <etiquetas> <cuerpo>
  local n
  n=$(gh issue list --state all --search "\"$1\" in:title" --json number,title \
    --jq ".[] | select(.title==\"$1\") | .number" | head -1)
  if [ -n "$n" ]; then echo "[info] ya existe #$n: $1"; return; fi
  local url
  url=$(gh issue create --title "$1" --label "$2" --body "$3") || return
  n=${url##*/}
  agregar "$n" >/dev/null
  echo "[info] creada #$n: $1"
}

setup() {
  NUM=$(numero_proyecto)
  if [ -z "$NUM" ]; then
    NUM=$(gh project create --owner "$OWNER" --title "$TITULO" --format json --jq .number) \
      || { echo "[error] falta el permiso: gh auth refresh -s project"; exit 1; }
    gh project edit "$NUM" --owner "$OWNER" --visibility PRIVATE \
      --description "Pendientes de Escucha Local (se gestionan por issues)" >/dev/null
    echo "[info] Project creado: #$NUM"
  fi
  gh project link "$NUM" --owner "$OWNER" --repo "$REPO" >/dev/null 2>&1

  gh label create "pendiente-tecnico" --color 5319e7 --force >/dev/null
  gh label create "prioridad-alta"    --color d93f0b --force >/dev/null
  gh label create "movil"             --color 0e8a16 --force >/dev/null

  local T="pendiente-tecnico"
  crear_issue "Pruebas automáticas (pytest) de captura y backend con dispositivos y Whisper falsos" "$T,prioridad-alta" \
"Cubrir captura.py (cruce de dispositivos, canales de la webcam, rescate, relleno de silencio) y el backend con fakes. Ver 'Pruebas' y 'Problemas ya resueltos' en CLAUDE.md. Es la base para los demás cambios."
  crear_issue "Limpieza inicial: borrar archivos sueltos de la versión anterior" "$T" \
"Borrar de la raíz: app.py, captura.py, procesar.py, ia.py, requirements.txt, requirements-hablantes.txt (ya reemplazados por agente/ y nucleo/)."
  crear_issue "Transcripción en vivo mientras se graba" "$T" "Mostrar el texto en el frontend durante la grabación."
  crear_issue "Ícono en la bandeja del sistema y arranque con Windows" "$T" "En vez de consola; ya existe ícono de escritorio."
  crear_issue "Exportar tareas a FOFIGEST / Outlook / Notion" "$T" "El usuario ya tiene esos MCP."
  crear_issue "Recordar voces entre sesiones" "$T" "Ej. 'este es siempre mi jefe', con embeddings de pyannote."
  crear_issue "Buscar en todas las transcripciones desde el frontend" "$T" ""
  crear_issue "GPU: nvidia-container-toolkit en Docker o cuBLAS/cuDNN en el agente" "$T" ""

  crear_issue "Móvil 1: acceso seguro (Tailscale + HTTPS + token) y frontend PWA responsive" "movil,prioridad-alta" \
"Exponer la web y la API solo entre mis dispositivos (Tailscale serve = HTTPS). Token de acceso en backend y agente (hoy sin auth). Frontend responsive e instalable."
  crear_issue "Móvil 2: importar audio grabado en el teléfono" "movil" \
"Botón 'Importar audio' reutilizando el endpoint de importar y agente/subida.py. Cubre llamadas con grabador nativo."
  crear_issue "Móvil 3: grabar desde el móvil (llamada en altavoz) y sacar notas" "movil" \
"MediaRecorder en la PWA, sin cancelación de eco, subida por trozos cada 30 s, WakeLock, fuente='movil' en sesion.json, modo reunion con tareas. Limitación: Android/iOS no permiten capturar el audio de una llamada celular."
  crear_issue "Móvil 4 (opcional): app Android con servicio en primer plano" "movil" "Solo si la PWA se queda corta (pantalla apagada)."
  echo "[ok] Project: https://github.com/users/$OWNER/projects/$NUM"
}

CMD=${1:-}; shift || true
case "$CMD" in
  setup) setup ;;
  lista)
    NUM=$(numero_proyecto); [ -z "$NUM" ] && { echo "[error] no existe el Project"; exit 1; }
    FILTRO=${1:-}
    gh project item-list "$NUM" --owner "$OWNER" --limit 500 --format json \
      --jq ".items[] | select(\"$FILTRO\"==\"\" or .status==\"$FILTRO\") | \"#\(.content.number)\t[\(.status)]\t\(.title)\"" ;;
  crear)
    NUM=$(numero_proyecto)
    crear_issue "${1:?falta el titulo}" "${2:-pendiente-tecnico}" "${3:-}" ;;
  estado) NUM=$(numero_proyecto); mover "${1:?falta #}" "${2:?falta estado}" ;;
  rama)
    n=${1:?falta #}; tipo=${2:-feature}
    t=$(gh issue view "$n" --json title -q .title) || exit 1
    slug=$(echo "$t" | sed -E 's/á|Á/a/g; s/é|É/e/g; s/í|Í/i/g; s/ó|Ó/o/g; s/ú|Ú|ü|Ü/u/g; s/ñ|Ñ/n/g' | tr 'A-Z' 'a-z' \
      | sed -E 's/[^a-z0-9]+/-/g; s/^-|-$//g' | cut -c1-40 | sed 's/-$//')
    git fetch origin develop -q && git checkout -b "$tipo/$n-$slug" origin/develop ;;
  hook-push)
    # Mueve a "In Progress" las tareas citadas en la rama (feature/12-algo) o en los
    # commits (#12) que se van a subir. Nunca bloquea el push.
    issues=""
    b=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
    [[ "$b" =~ ^[a-z]+/([0-9]+)- ]] && issues="${BASH_REMATCH[1]}"
    issues=$(printf '%s\n%s\n' "$issues" "$(git log origin/develop..HEAD --format=%s%n%b 2>/dev/null | grep -oE '#[0-9]+' | tr -d '#')" | sort -un | grep -v '^$')
    for i in $issues; do mover "$i" "In Progress" || true; done ;;
  *) sed -n '2,16p' "$0" ;;
esac
