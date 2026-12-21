<p align="center">
  <img src="frontend/public/logo.svg" alt="Logo de Escucha Local" width="140">
</p>

<h1 align="center">Escucha Local</h1>

> **Personal meeting & class recorder for Windows.**
> Grabs your mic, all system audio, and your screen — then transcribes, separates speakers, and generates AI notes with actionable tasks.
> Everything stays on your PC.

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue)](https://www.python.org/downloads/)
[![Platform: Windows](https://img.shields.io/badge/Platform-Windows%2010%2F11-blue)](https://www.microsoft.com/windows)
[![Node 18+](https://img.shields.io/badge/Node.js-18%2B-green)](https://nodejs.org/)

---

## ¿Qué hace?

| Función | Descripción |
|---|---|
| **Grabación continua** | Graba siempre en un búfer circular. Nunca pierdas el inicio de una reunión. |
| **Rescatar** `Ctrl+Alt+R` | Vuelca los últimos N minutos a disco y sigue grabando. |
| **Transcripción local** | Whisper (faster-whisper) corre en tu PC, sin enviar audio a ningún servidor. |
| **Separación de hablantes** | pyannote.audio identifica quién habló cuándo. |
| **Notas con IA** | Modo *reunión*: tareas ejecutables con quién las pidió y marca de tiempo. Modo *clase*: apuntes, TAREA y preguntas de repaso. |
| **Preguntar a la IA** | Chat sobre la sesión usando tus notas y transcripción como contexto. |
| **Interfaz web local** | App React accesible en `http://127.0.0.1:8765` sin Docker. |
| **Configuración visual** | Panel para cambiar IA, Whisper, audio y más sin editar archivos. |

---

## Ícono en el escritorio

`instalar.bat` crea el ícono **Escucha Local** (una sola vez; para recrearlo: comando `instalar acceso`).
Doble clic abre la app con la consola minimizada. Si ya está abierta, permite **Abrir** o **Cerrar**
(cerrar detiene la grabación y guarda en tu base antes de salir).

## Chat con la IA

La pestaña **Chat** guarda todas las conversaciones: se pueden continuar, buscar, renombrar y borrar.
Cada sesión grabada tiene además su propio chat. El historial viaja cifrado en tu base `.escucha`.
En la consola: `chat`, `chat 1`, `chat nuevo`, `chat borrar 1`.

## MCP: consultar desde VS Code (Copilot) o Claude Desktop

En la consola escribe `instalar mcp` y reinicia VS Code o Claude Desktop. Luego pregunta, por ejemplo,
«¿qué tareas tengo pendientes en Escucha Local?». Los clientes compatibles con MCP Apps muestran paneles
con botones; los demás, texto.

- Necesita la app abierta y la base desbloqueada. Es de solo lectura.
- **Privacidad:** lo que ese cliente consulte se envía a su modelo (Copilot, Claude): sale de tu PC.

## Instalar todo de una vez

```bat
instalar_todo.bat
```

Instala lo que falte (Python, librerías, ffmpeg, Node, la interfaz y el modelo Whisper) y pregunta antes. Desde la consola: `/diagnostico` muestra qué falta y `/instalar <pieza>` añade lo opcional (separación de hablantes, Ollama, un modelo de IA, Docker).

---

## Consola

`iniciar_todo.bat` abre una consola con el logo, logs a color y una barra de estado en vivo. Todo lo de la web se puede hacer desde ahí. Escribe `/` y una palabra: el comando se completa solo (por ejemplo, `/contraseña` propone `/desbloquear`). `/ayuda` muestra qué hacer según el momento.

| Para | Comandos |
|---|---|
| Abrir o bloquear tu base | `desbloquear`, `crear-base`, `bloquear`, `base` |
| Grabar | `r`, `r5`, `n`, `s`, `c`, `e` |
| Sesiones | `sesiones`, `ver`, `transcripcion`, `preguntar`, `renombrar`, `titulo`, `exportar`, `importar`, `borrar` |
| Ajustes | `config`, `ia`, `dispositivos`, `usar`, `probar` |

El tema de la web (automático, claro u oscuro) se cambia con el botón de la cabecera.

---

## Capturas de pantalla

**Pantalla principal — grabando en segundo plano, lista de sesiones y controles:**

![Sesiones](docs/screenshots/sesiones.jpg)

**Pantalla de Configuración — IA, Whisper, audio y más sin editar archivos:**

![Configuración](docs/screenshots/configuracion.jpg)

---

## Requisitos

| Componente | Versión mínima | Obligatorio |
|---|---|---|
| Windows | 10 / 11 (64-bit) | ✅ |
| Python | 3.11+ | ✅ |
| ffmpeg | cualquiera | ✅ |
| Node.js | 18+ | ✅ (para construir la interfaz) |
| WSL2 + Docker | cualquiera | ❌ opcional (procesamiento potenciado) |

### Instalar requisitos rápido (como administrador)

```powershell
# Python (incluye el Python Launcher 'py')
winget install Python.Python.3.13

# ffmpeg
winget install Gyan.FFmpeg

# Node.js
winget install OpenJS.NodeJS.LTS
```

> **Sin disco C:** Todo lo pesado (modelos Whisper, pip cache, temporales) se guarda
> en la carpeta del proyecto, **no en C:**. Puedes tener el proyecto en D:, E:, etc.

---

## Instalación

```bash
# 1. Clona el repositorio (o descarga el ZIP)
git clone https://github.com/tu-usuario/escucha-local.git
cd escucha-local

# 2. Ejecuta el instalador (crea .venv, instala dependencias Python)
instalar.bat

# 3. Prueba que el audio funciona
probar_audio.bat
```

---

## Inicio rápido

```
iniciar_todo.bat
```

Eso es todo. El script:
1. Verifica las dependencias del agente
2. Construye la interfaz React (solo la primera vez, ~1 min)
3. Levanta el backend Docker si está disponible (opcional)
4. Arranca el agente → abre `http://127.0.0.1:8765` en tu navegador

### Atajos de teclado (desde cualquier ventana)

| Atajo | Acción |
|---|---|
| `Ctrl + Alt + R` | **Rescatar** los últimos N minutos y seguir grabando |
| `Ctrl + Alt + N` | Iniciar **nueva** sesión desde ahora |
| `Ctrl + Alt + S` | **Detener** sesión y generar notas |

---

## Arquitectura

```
Windows (host)                                Docker / WSL2 (opcional)
┌──────────────────────────────┐              ┌─────────────────────────────┐
│  agente/  (Python + .venv)   │  grabaciones/│  backend/  FastAPI :8000    │
│                              │◄────────────►│  Whisper, pyannote, notas   │
│  captura.py                  │   (carpeta   │                             │
│    WASAPI mic + loopback      │   compartida)│                             │
│    todas las salidas de audio │              │                             │
│    ffmpeg para la pantalla    │              │                             │
│                              │              └─────────────────────────────┘
│  agente.py                   │
│    consola + atajos globales  │  Ollama (host :11434) ← usa el tuyo
│    API + frontend en :8765    │
│    sirve React desde dist/    │
│    cola de procesamiento      │
└──────────────────────────────┘
         ↑
  Navegador → http://127.0.0.1:8765
  (React app servida por el agente)
```

**¿Por qué el agente no va en Docker?**
Docker en Linux no puede acceder a los dispositivos de audio WASAPI ni a la pantalla de Windows. La captura siempre corre en Windows.

---

## Configuración

Edita `config.toml` o usa la pantalla **Configuración** en la interfaz (guarda en `config.local.json`).

### Inteligencia Artificial

```toml
[ia]
# Opciones: "ninguno" | "openai_compatible" | "anthropic"
proveedor = "openai_compatible"

# Ollama local (predeterminado, 100% privado):
base_url = "http://localhost:11434/v1"
api_key_env = ""
modelo = ""  # vacío = usa el primer modelo instalado

# Claude (Anthropic):
# proveedor = "anthropic"
# base_url = "https://api.anthropic.com"
# api_key_env = "ANTHROPIC_API_KEY"
# modelo = "claude-sonnet-5-5"

# Groq (rápido y gratuito con límites):
# base_url = "https://api.groq.com/openai/v1"
# api_key_env = "GROQ_API_KEY"
# modelo = "llama-3.3-70b-versatile"
```

> **Las API keys nunca van en config.toml.** Usa variables de entorno o un archivo `.env`.

### Transcripción Whisper

```toml
[transcripcion]
motor = "local"           # "local" (sin internet) | "api"
modelo_local = "small"    # tiny | base | small | medium | large-v3-turbo
dispositivo = "auto"      # auto | cpu | cuda
```

Los modelos se descargan automáticamente en `modelos/` la primera vez.

| Modelo | Tamaño | Velocidad | Calidad |
|---|---|---|---|
| tiny | 45 MB | ⚡⚡⚡⚡ | ★★☆☆☆ |
| base | 145 MB | ⚡⚡⚡ | ★★★☆☆ |
| **small** | 480 MB | ⚡⚡ | ★★★★☆ **recomendado** |
| medium | 1.5 GB | ⚡ | ★★★★★ |
| large-v3-turbo | 1.6 GB | ⚡ | ★★★★★ |

### Audio

```toml
[audio]
grabar_microfono = true
grabar_sistema   = true       # todo lo que suena en el PC
parlantes        = "todos"    # mezcla todas las salidas (Realtek, auriculares, HDMI…)
microfono        = ""         # "" = predeterminado de Windows; o parte del nombre: "WEBCAM"
quitar_eco       = true       # útil si no usas auriculares
```

### General

```toml
[general]
minutos_buffer    = 60        # cuánto puedes rescatar hacia atrás (la sesión es ilimitada)
modo_por_defecto  = "reunion" # "reunion" | "clase"
idioma            = "es"      # "es", "en", "" (detectar)
```

---

## Separación de hablantes (pyannote)

```bash
# 1. Acepta las condiciones en https://hf.co/pyannote/speaker-diarization-community-1
# 2. Obtén tu token en https://hf.co/settings/tokens
# 3. Agrega a .env:
#    HF_TOKEN=hf_...

instalar_separacion_hablantes.bat

# Con Docker:
docker compose build --build-arg CON_HABLANTES=true backend
```

---

## Backend Docker (procesamiento potenciado)

Opcional. Mejora la velocidad de transcripción si tienes GPU NVIDIA.

```bash
# Requisito: WSL2 con Ubuntu y Docker instalados
wsl --install -d Ubuntu
# Luego instala Docker dentro de Ubuntu:
# https://docs.docker.com/engine/install/ubuntu/

# Levanta los contenedores:
levantar_docker.bat
# o desde WSL:
docker compose up -d --build
```

El agente detecta automáticamente si el backend Docker está disponible y le delega el procesamiento.

---

## Importar reuniones de Microsoft Teams

1. En Teams, abre la reunión → **Recap / Resumen** → **Transcripción** → **Descargar** (`.docx` o `.vtt`).
2. En Escucha Local pulsa **＋ Importar** y elige el archivo. También por consola:
   `.venv\Scripts\python agente\agente.py importar "reunion.vtt" --modo reunion`

Se crea una sesión con la transcripción por persona y las notas, y queda en tu base de datos cifrada junto al archivo original. No se conecta a Microsoft: todo sale del archivo que descargaste.

Para que las tareas salgan a tu nombre, escribe en `config.toml` cómo apareces en Teams:

```toml
[hablantes]
nombre_teams = "Nombre Apellido"
```

Si procesas con Docker, reconstruye antes el backend: `docker compose up -d --build`.

## Modos de notas

### Modo reunión
Genera: **Resumen · Tareas para mí · Tareas de otras personas · Decisiones · Datos clave · Dudas**

Cada tarea incluye quién la pidió, plazo si se mencionó y marca de tiempo `[mm:ss]`.

### Modo clase
Genera: **Tema y resumen · Apuntes por secciones · Definiciones · Ejemplos · TAREA con fecha · Fechas importantes · Preguntas de repaso**

---

## Desarrollo

```bash
# Frontend con hot-reload
cd frontend
npm install
npm run dev        # http://localhost:5173  (proxy /api → :8765)

# Backend Python
.venv\Scripts\python agente\agente.py escuchar   # agente + API
.venv\Scripts\python agente\agente.py probar      # test de audio

# Docker backend
docker compose up -d --build
docker compose logs -f backend
```

### Estructura del proyecto

```
escucha-local/
├── agente/
│   ├── agente.py          # CLI, API HTTP, frontend server, cola de procesamiento
│   ├── captura.py         # Captura WASAPI (mic + loopback) y pantalla (ffmpeg)
│   └── requirements.txt
├── nucleo/                # Compartido entre agente y backend
│   ├── config.py          # Carga config.toml + config.local.json
│   ├── procesar.py        # Transcripción, diarización, notas
│   └── ia.py              # Conectores IA (openai_compatible / anthropic / ninguno)
├── backend/               # FastAPI (Docker)
│   ├── api.py
│   ├── Dockerfile
│   └── requirements.txt
├── frontend/              # React + Vite + TypeScript
│   └── src/
│       ├── App.tsx
│       └── componentes/
│           ├── Grabadora.tsx
│           ├── ListaSesiones.tsx
│           ├── DetalleSesion.tsx
│           └── Configuracion.tsx
├── config.toml            # Configuración principal
├── instalar.bat           # Crea .venv e instala dependencias
└── iniciar_todo.bat       # Todo en un comando
```

---

## Privacidad

- **Sin telemetría.** El código no envía nada a ningún servidor externo.
- **Todo local por defecto.** Whisper corre en tu PC, Ollama también.
- **APIs opcionales.** Si configuras Groq, OpenAI o Anthropic, el texto de la transcripción se envía a esos servicios. Solo tú controlas esa configuración.
- **Las grabaciones son tuyas.** La carpeta `grabaciones/` está en `.gitignore` y nunca se sube al repositorio.
- **Las API keys** solo van en variables de entorno o `.env` (también en `.gitignore`), **nunca en el código fuente**.

---

## Aviso legal / Consentimiento

> ⚠️ **Importante antes de usar**

Grabar conversaciones sin el consentimiento de los participantes puede ser **ilegal** dependiendo de tu país y jurisdicción:

- **Colombia** (Ley 1266 de 2008, Art. 15 Constitución): interceptar comunicaciones privadas sin consentimiento es ilegal.
- **España / GDPR**: requiere consentimiento explícito para grabar voz.
- **EE.UU.**: varía por estado; algunos requieren consentimiento de todos los participantes (*all-party consent*).
- **Muchos otros países**: leyes similares.

**Uso recomendado y ético:**
- Grabar tus propias clases para tomar apuntes.
- Grabar reuniones de las que formas parte, informando a los participantes.
- Frase sugerida: *"Voy a tomar notas automáticas de esta reunión para no perder ningún punto."*

Este software es una herramienta. La responsabilidad del uso legal y ético es completamente del usuario.

---

## Dependencias principales

| Librería | Licencia | Uso |
|---|---|---|
| [faster-whisper](https://github.com/SYSTRAN/faster-whisper) | MIT | Transcripción de voz a texto |
| [pyannote.audio](https://github.com/pyannote/pyannote-audio) | MIT | Separación de hablantes |
| [PyAudioWPatch](https://github.com/s0d3s/PyAudioWPatch) | MIT | Captura loopback WASAPI |
| [soundcard](https://github.com/bastibe/SoundCard) | BSD | Backend de audio alternativo |
| [FastAPI](https://fastapi.tiangolo.com/) | MIT | API backend (Docker) |
| [React](https://react.dev/) | MIT | Interfaz de usuario |
| [Vite](https://vitejs.dev/) | MIT | Build del frontend |
| [DOMPurify](https://github.com/cure53/DOMPurify) | Apache 2.0 | Sanitización de HTML |

Todas las dependencias son compatibles con la licencia MIT de este proyecto.

---

## Contribuir

¡Las contribuciones son bienvenidas! Por favor:

1. Haz fork del repositorio.
2. Crea una rama: `git checkout -b mi-mejora`.
3. Haz tus cambios y pruébalos.
4. Envía un Pull Request describiendo qué cambiaste y por qué.

**Áreas donde se agradece ayuda:**
- Pruebas automáticas (pytest con dispositivos y Whisper falsos)
- Transcripción en tiempo real mientras se graba
- Ícono en la bandeja del sistema y arranque con Windows
- Exportar tareas a Notion / Outlook / GitHub Issues
- Soporte para más idiomas en la interfaz
- Búsqueda en transcripciones desde el frontend

Ver `CLAUDE.md` para la arquitectura completa y los pendientes técnicos.

---

## Licencia

[MIT](LICENSE) — Copyright © 2024 Franklin

Puedes usar, copiar, modificar y distribuir este software libremente, incluso para fines comerciales, siempre que incluyas el aviso de copyright original.

## Llevar el historial a otra máquina

Al abrir la app (http://127.0.0.1:8765) se pide la base de datos, como en KeePass: **sin base abierta no se graba ni se muestra nada**.

1. La primera vez, crea una base `.escucha` con una contraseña maestra. Las conversaciones se guardan solas en ella.
2. Copia el archivo (o usa **Configuración → Descargar copia**) a la otra máquina.
3. Allí, indica su ubicación y la contraseña: el historial se restaura al abrir.

Al borrar una conversación también se borra de la base.
La contraseña no se guarda en disco ni se puede recuperar, y hay que escribirla cada vez que se reinicia el agente.
La carpeta `grabaciones/` local no va cifrada.
