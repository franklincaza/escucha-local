# Escucha Local — guía para Claude Code

Grabador personal de reuniones y clases para **Windows**: graba el micrófono, todo lo que suena en el PC y la pantalla. Luego transcribe, separa por persona y saca notas y tareas. Es **solo para el usuario**: no se comparte nada y por defecto no sale nada del PC.

El usuario es Franklin (Colombia) y habla **español**. Responde, comenta el código y escribe los mensajes de la interfaz en español.

## Casos de uso que guían todo
1. **"No alcanzamos a grabar":** el jefe da indicaciones rápidas en una llamada. El agente graba siempre en un búfer circular (últimos 30 min). Con *Rescatar* (Ctrl+Alt+R) ese búfer se vuelca a disco y la grabación sigue. Las notas en modo `reunion` deben dejar **tareas ejecutables** (qué, quién lo pidió, plazo y [mm:ss]).
2. **Clases:** modo `clase` → apuntes, definiciones, TAREA con fecha de entrega y preguntas de repaso.

## Arquitectura (y por qué)
```
Windows (host)                                Docker (docker-compose.yml)
┌──────────────────────────────┐              ┌─────────────────────────────────┐
│ agente/  (Python, .venv)     │  grabaciones/│ backend/  FastAPI :8000         │
│  captura.py  WASAPI mic +    │◄────────────►│  cola de procesamiento          │
│   loopback de TODAS las      │   (carpeta   │  nucleo/procesar.py (Whisper,   │
│   salidas + ffmpeg pantalla  │   compartida)│   pyannote, notas con IA)       │
│  agente.py   consola, atajos,│              ├─────────────────────────────────┤
│   API 127.0.0.1:8765         │◄── fetch ────│ frontend/ React+Vite → nginx    │
└──────────────────────────────┘  (navegador) │  :8080, proxy /api → backend    │
                                              └─────────────────────────────────┘
Ollama (host :11434) ← backend vía host.docker.internal
```
- **La captura NO puede ir en Docker:** el contenedor Linux no ve los dispositivos de audio ni la pantalla de Windows. No intentes moverla.
- `nucleo/` es compartido. El agente lo importa desde la raíz y el backend lo copia en la imagen. Cualquier cambio en `nucleo/` debe funcionar en Windows (Python 3.13) y en Linux (Python 3.12 slim).
- **Estado de cada sesión** en `sesion.json` → `estado`: `grabado` → `pendiente` → `procesando` → `listo` | `error`. El agente marca `pendiente` si el backend responde en `/api/salud` (`[agente] procesamiento = "auto"`). Si no responde, procesa él mismo. El backend vigila `pendiente` cada 3 s.
- `config.toml` es único para los dos. Rutas relativas = relativas a la raíz. En Docker, `ESCUCHA_HOST_LOCAL=host.docker.internal` reescribe `localhost` en `[ia].base_url`.

## Estructura
| Ruta | Qué es |
|---|---|
| `agente/agente.py` | CLI (`escuchar`, `probar`, `procesar`, `importar`, `renombrar`, `dispositivos`) + clase `Escucha` + API HTTP local |
| `agente/consola.py`, `agente/comandos.py` | estilo de la consola (Rich, logo, logs a color) y comandos interactivos (prompt_toolkit); los comandos usan la misma API HTTP local que la web: una función nueva necesita su comando |
| `agente/ayuda.py`, `agente/instalador.py` | catálogo de comandos (todo comando nuevo va en `COMANDOS`), autocompletado con `/`; piezas instalables (`instalar`, `diagnostico`, `instalar_todo.bat`) |
| `agente/lanzador.py` | ícono del escritorio: abre la app o la cierra con `POST /api/salir` |
| `agente/mcp_servidor.py`, `mcp_panel.html`, `mcp_registro.py` | MCP por stdio (solo lectura, sin dependencias) sobre la API del agente; paneles con botones (MCP Apps); registro en VS Code y Claude Desktop (`instalar mcp`) |
| `nucleo/chat.py` | chat con historial en `grabaciones/.chats/` (general o por sesión); la bóveda lo incluye |
| `agente/captura.py` | `FuenteAudio` (búfer circular, relleno de silencio por reloj, reapertura), `VigilanteDispositivos`, backend PyAudioWPatch / soundcard, `GrabadorPantalla` (ffmpeg gdigrab), mezcla |
| `nucleo/config.py` | `cargar_config`, `leer_sesion`, `guardar_sesion` (escritura atómica), `marcar_estado` |
| `nucleo/procesar.py` | transcripción (faster-whisper local o API), diarización (pyannote), quitar eco, unir, salidas .md/.srt/.json |
| `nucleo/teams.py` | importa transcripciones de Teams (`.vtt`/`.docx`) como sesiones sin audio (`fuente = "teams"`); `agente/subida.py` lee el multipart (Python 3.13 no tiene `cgi`) |
| `nucleo/boveda.py`, `agente/api_boveda.py` | historial portátil cifrado (`.escucha`, SQLCipher); la contraseña solo en memoria; nunca sobrescribe sesiones locales; sin base abierta el agente no captura (`Escucha.activar`) y `/api/*` responde 423 |
| `nucleo/ia.py` | prompts `reunion`/`clase`, proveedores `ninguno` / `openai_compatible` / `anthropic`, resumen por bloques; `listar_modelos` y `probar` para la pantalla Configuración |
| `agente/ia_ajustes.py` | la llave de la IA se pega en la web y se escribe en `.env` (nunca se devuelve a la web); endpoints `/api/ia/llave\|modelos\|probar` |
| `backend/api.py` | FastAPI: sesiones, detalle, archivos, procesar, renombrar, editar, borrar, importar |
| `movil/` | app Expo (React Native, SDK 58, expo-router) que usa la API del agente por Tailscale con token: `src/api/` (cliente, subida, tipos), `src/app/` (pantallas), `src/envio.ts`, `src/grabacion.ts`. Pruebas: `cd movil; npm test`. Iconos: `scripts/generar_iconos_movil.py` |
| `frontend/src/` | `App.tsx`, `componentes/Grabadora.tsx` (habla con el agente), `ListaSesiones.tsx`, `DetalleSesion.tsx` |
| `claude-config/` | fuente versionada de `.claude/` (permisos y comandos). `configurar_claude_code.bat` la copia; si cambias `.claude/`, actualiza también esta carpeta |
| `*.bat` (raíz) | lanzadores para el usuario (instalar, iniciar_agente, probar_audio, procesar_ultima, levantar_docker) |
| `grabaciones/`, `modelos/`, `tmp/`, `.venv/` | datos locales: **gitignored, nunca subir** |

## Comandos
```powershell
# Agente (Windows, desde la raíz)
.\instalar.bat                                   # crea/actualiza .venv (sin caché en C:)
.venv\Scripts\python agente\agente.py probar     # 8 s de prueba de mic + salidas
.venv\Scripts\python agente\agente.py escuchar   # consola + API :8765
.venv\Scripts\python agente\agente.py procesar   # reprocesa la última sesión localmente

# Docker
docker compose up -d --build                     # http://localhost:8080
docker compose logs -f backend
docker compose build --build-arg CON_HABLANTES=true backend   # con pyannote (+~1.5 GB)

# Frontend en desarrollo (hot reload; /api se redirige a :8080)
cd frontend; npm install; npm run dev            # http://localhost:5173
npm run build                                    # verificación de tipos + build
```

## Pruebas
No hay suite formal todavía (es una tarea pendiente). Mientras tanto:
- Lógica de captura sin hardware: simula `pyaudiowpatch` con un módulo falso en `PYTHONPATH` y fuerza `captura._usar_pyaudio = lambda: True`. Así se validaron el cruce de dispositivos, los canales de la webcam y el rescate.
- Backend sin Whisper real: un `faster_whisper.py` falso en `PYTHONPATH` y `fastapi.testclient.TestClient(backend.api.app)`.
- Frontend: `npm run build` debe pasar sin errores de TypeScript.
- **Calidad (obligatoria):** el hook `pre-commit` exige pruebas OK y cobertura **total >= 95 %** de `agente/`, `nucleo/` y `backend/` en todo commit que toque código de la app (`scripts/cobertura.py`). Hoy está en 98 %. Todo código nuevo lleva su prueba; si baja del 95 %, solo se pueden commitear pruebas (`tests/`) hasta recuperarlo. Informe: `.venv\Scripts\python scripts\cobertura.py --total`. Detalle: `docs/pruebas.md`.

Pruebas (captura con PyAudioWPatch falso, backend con Whisper falso, Teams, consola, chat, MCP, cierre e ícono): `.venv\Scripts\python -m unittest discover tests`. Las de la API del backend (`tests/test_backend.py`) se omiten si `fastapi` no está en el `.venv`; para correrlas: `pip install --no-cache-dir --target tmp\deps fastapi httpx python-multipart` y `PYTHONPATH=tmp\deps`.

## Problemas ya resueltos (no reintroducir)
- **PortAudio no es thread-safe al iniciar:** una sola instancia `_pa()` y `_PA_LOCK` para enumerar/abrir/cerrar. Sin eso los dispositivos se cruzaban (el mic abría la salida NVIDIA) y había `access violation`.
- **Webcam "Invalid number of channels":** `_StreamPA.__enter__` prueba combinaciones de canales y frecuencias.
- **El loopback de WASAPI no entrega datos en silencio:** `FuenteAudio.run` rellena con ceros según el reloj; `Escucha.disponible()` usa **max**, no min (con min, rescatar devolvía 0 s).
- **Bluetooth / dispositivos que cambian:** PortAudio solo ve los que existían al iniciarse; `VigilanteDispositivos` detecta cambios y llama a `reiniciar_audio()`. Los flujos van en modo callback: una lectura bloqueante impediría cerrarlos. `soundcard` se importa antes de inicializar COM en el hilo.
- **PyAV cambió su API** (`metadata_errors`): a Whisper se le pasa el audio como `np.ndarray` (`leer_wav`), nunca la ruta.
- **Disco C: lleno:** modelos en `modelos/` (`HF_HOME`), temporales en `tmp/`, pip con `--no-cache-dir`. No descargues nada a `~/.cache`.
- La GPU (cuda) puede fallar por falta de cuBLAS/cuDNN: `_whisper_local` cae a CPU solo.
- ffmpeg instalado con winget puede no estar en el PATH: `asegurar_ffmpeg()` lo busca.

## Entorno del usuario
- Windows, Python 3.13 en `C:\Python313`, proyecto en `D:\App.Proyectos\EscuchaLocal`. **C: casi sin espacio**: todo lo pesado va en D:.
- Mic: `Micrófono (GENERAL WEBCAM)` (solo acepta mono). Salidas: `DigitalOutput (NVIDIA…)` (predeterminada), `Speaker (Realtek)`, `Auriculares (Lenovo Services E09)` (las que más usa). `parlantes = "todos"` graba todas y las mezcla en una sola pista; si se elige una salida concreta, también se graba la predeterminada.
- Tiene Ollama instalado (`[ia] proveedor = "openai_compatible"`, `modelo = ""` = el primero instalado).

## Convenciones
- Python: `from __future__ import annotations`, tipado ligero, funciones cortas, mensajes al usuario en español con prefijos `[info]`, `[aviso]` y `[error]`. Errores y tracebacks del agente → `captura.registrar()` (también van a `grabaciones/escucha.log`).
- Privacidad ante todo: nada de telemetría, nada en la nube sin que el usuario lo configure. Las llaves solo en variables de entorno o `.env`, nunca en `config.toml`.
- No leas el contenido de `grabaciones/` salvo para depurar y con permiso: son conversaciones privadas. `escucha.log` sí se puede leer.
- No borres sesiones ni modelos sin confirmación explícita.

## Flujo Git Flow (obligatorio para Claude)

**Regla de oro: NUNCA hagas commit ni push directo a `main` o `develop`. Siempre PR.**

### Pasos que Claude debe seguir
1. **Actualizar la base:** `git pull origin develop` (o `main` para hotfix).
2. **Crear la rama** con el prefijo correcto:
   - `feature/<desc>` → cambio nuevo  
   - `bugfix/<desc>` → corrección de bug  
   - `hotfix/<desc>` → urgente en producción  
   - `release/<x.y.z>` → preparar versión  
   - `docs/`, `refactor/`, `test/`, `chore/` → según el caso
3. **Commits** con formato `[tipo]: descripcion en minúscula, imperativo` (5-72 chars).
4. `git push -u origin <rama>`.
5. **Crear el PR:** `gh pr create --base develop --title "[tipo]: descripcion"` con cuerpo usando `.github/pull_request_template.md`.
6. **NUNCA hacer merge.** Mostrar el link del PR y esperar aprobación humana.
7. Para hotfix y release: crear **dos PR** (uno a main, otro a develop).

### Tipos válidos de commit y rama
| Rama        | Destino | Tipo commit |
|-------------|---------|-------------|
| feature/*   | develop | [feat]      |
| bugfix/*    | develop | [fix]       |
| hotfix/*    | main+develop | [hotfix] o [fix] |
| release/*   | main+develop | [release]   |
| refactor/*  | develop | [refactor]  |
| docs/*      | develop | [docs]      |
| test/*      | develop | [test]      |
| chore/*     | develop | [chore]     |

### Lo que está bloqueado (hooks + guard)
- Commits en `main` o `develop` → `pre-commit` lo rechaza
- Push a `main` o `develop` → `pre-push` lo rechaza
- `--no-verify`, `--force`, `gh pr merge` → `.claude/hooks/gitflow-guard.sh` lo bloquea
- Nombre de rama inválido → bloqueado en pre-commit y en el guard
- Commit de código con cobertura total < 95 %, o con pruebas que fallan → `pre-commit` lo rechaza

### Activar los hooks (una sola vez por clon)
```powershell
.\scripts\setup-hooks.ps1
```
O desde bash: `bash scripts/setup-hooks.sh`

---

## Pendientes: se gestionan en el GitHub Project "Escucha Local"
Desde 2026-12-24 los pendientes **ya no se anotan aquí**: cada tarea es un issue del repo dentro del Project (Status: `Todo` → `In Progress` → `Done`).
```powershell
gh auth refresh -s project                       # una sola vez (permiso del Project)
bash scripts/proyecto.sh setup                   # crea el Project y carga los pendientes iniciales
bash scripts/proyecto.sh lista [Todo|"In Progress"|Done]
bash scripts/proyecto.sh crear "titulo" [etiquetas]
bash scripts/proyecto.sh rama <n>                # crea feature/<n>-slug desde develop
```
- Tarea nueva o idea → `proyecto.sh crear`, no un texto en este archivo.
- La rama lleva el número del issue (`feature/12-descripcion`) o el commit cita `#12`: el hook `pre-push` mueve la tarea a `In Progress` (nunca bloquea el push).
- El cuerpo del PR lleva `Closes #12`: al fusionarse, el issue se cierra y el Project lo pasa a `Done` (flujo integrado del Project).
- Claude: al empezar trabajo, revisa `proyecto.sh lista Todo` y toma la tarea de mayor prioridad (`prioridad-alta`).
