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

## App móvil (Android / iOS con Expo)

Cliente del teléfono para tu **agente del PC**: ves tus sesiones, lees notas y transcripciones, preguntas a la IA y mandas audios al PC. Es una app [Expo](https://expo.dev) (React Native + TypeScript, SDK 58, `expo-router`) que vive en [`movil/`](movil/). **El procesamiento sigue ocurriendo en tu PC**: el teléfono solo se conecta por [Tailscale](https://tailscale.com) con un token, nada pasa por servidores de terceros.

> Las capturas de esta sección usan **datos de demostración inventados** (no son grabaciones reales).

| Conexión | Sesiones | Notas |
|:--:|:--:|:--:|
| <img src="docs/screenshots/movil-1-conexion.png" width="220"> | <img src="docs/screenshots/movil-2-sesiones.png" width="220"> | <img src="docs/screenshots/movil-3-notas.png" width="220"> |
| URL del PC (Tailscale) y token | Lista de sesiones y accesos rápidos | Notas en Markdown: tareas, decisiones, tablas |

| Transcripción | Chat con historial | Grabadora | Importar audio |
|:--:|:--:|:--:|:--:|
| <img src="docs/screenshots/movil-4-transcripcion.png" width="170"> | <img src="docs/screenshots/movil-5-chat-historial.png" width="170"> | <img src="docs/screenshots/movil-6-grabadora.png" width="170"> | <img src="docs/screenshots/movil-7-importar.png" width="170"> |
| Diálogo por persona con la hora | Conversaciones anteriores y respuestas con formato | Llamadas, reuniones de Teams/Meet y clases | Audio o video del teléfono al PC |

### Qué incluye
- **Conexión segura** (`#35`, `#36`): URL `https://<pc>.<tailnet>.ts.net` + token (`ESCUCHA_TOKEN`), guardados con `expo-secure-store`. Si la base cifrada está bloqueada, se desbloquea desde la app; la contraseña **no se guarda** en el teléfono. Sin caché persistente de tus datos.
- **Errores claros**: sin red/Tailscale, token inválido (401), acceso remoto desactivado (403), base bloqueada (423), archivo demasiado grande o no válido; con el error técnico a la vista para depurar.
- **Sesiones** (`#36`): lista, detalle con **Notas** (Markdown con encabezados, listas, tablas y tareas ☐/☑), **Transcripción** agrupada por persona y **Chat** por sesión.
- **Historial de chat**: se ven las conversaciones anteriores (de la sesión o generales), se abre cualquiera o se crea una nueva. Pantalla de **Chat general** sobre todas las sesiones.
- **Importar audio o video** (`#37`): elige un archivo del teléfono (grabadora, WhatsApp, llamada grabada), modo Reunión o Clase, barra de progreso, reintentos ante cortes de red y seguimiento del estado hasta "Listo". El agente limita el tamaño a 2 GB.
- **Grabadora**: graba la voz en el teléfono (mono, 16 kHz, ~21 MB por hora) y al detener la envía al PC para transcribirla y sacar notas. Pensada para **llamadas en altavoz, reuniones de Teams/Meet/Zoom y clases**.
- **Marca**: logo, iconos (normal, adaptable y monocromo de Android), splash y paleta de la web. Se generan con `scripts/generar_iconos_movil.py`.

### Cómo probarla
1. En el PC: agente abierto (`iniciar_agente.bat`), `ESCUCHA_TOKEN` en `.env` y `tailscale serve --bg 8765` (ver [docs/acceso-movil.md](docs/acceso-movil.md)).
2. En el teléfono: instala **Tailscale** (misma cuenta que el PC) y **Expo Go** (versión compatible con SDK 58).
3. En el PC: `cd movil`, `npm install` y `npx expo start`. Escanea el QR con Expo Go.
4. En la app abre **Conexión**, escribe la URL de Tailscale del PC y el token, y toca *Probar y guardar*.

```powershell
cd movil
npm install            # con npm_config_cache en D: para no llenar C:
npx expo start         # QR para Expo Go
npm test               # Jest (cliente, subida, almacén, formato, grabadora)
npm run typecheck      # tsc
```

### Limitaciones actuales
- **Audio de llamadas:** Android e iOS no permiten capturar el audio interno de una llamada. Pon la llamada o la reunión en **altavoz** y acerca el micrófono; avisa a los participantes que se graba.
- **Expo Go graba solo con la app abierta y la pantalla encendida.** Grabar con la app cerrada o con la pantalla apagada requiere un build propio (`#47`) y es la tarea `#57`.
- Los tipos de `movil/src/api/tipos.ts` son una copia de `frontend/src/api.ts`: mantenerlos en sincronía.

### Pendientes de la app móvil (en el GitHub Project)
Móvil: `#50` endpoint de trozos para recibir audio, `#38` grabar con segundo plano y Rescatar, `#47` empaquetar el APK, `#56` recibir audios desde "Compartir", `#57` **grabar con la app cerrada o la pantalla apagada** (la última de la cadena). Futuro: `#51` modelo de monetización, `#52` servicio opcional en la nube, `#53` publicación en Google Play.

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

**El teléfono** no captura audio del PC: la app móvil ([`movil/`](movil/), Expo) se conecta al agente de Windows por Tailscale con un token y consulta sesiones, chat y notas, o le manda audios para procesar. Ver [App móvil](#app-móvil-android--ios-con-expo).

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

## Tutorial: configurar los modelos

Escucha Local usa **tres tipos de modelo**, cada uno con su propio ajuste:

| Para qué | Sección de `config.toml` | Opciones |
|---|---|---|
| Pasar la voz a texto | `[transcripcion]` | Whisper local (`motor = "local"`) o por API (`motor = "api"`) |
| Separar quién habla | `[hablantes]` | pyannote (opcional, necesita token de Hugging Face) |
| Escribir notas, tareas y chat | `[ia]` | Ollama local, otro proveedor por API, Claude, o ninguno |

**La IA se configura completa desde la web**, sin editar `.env`, `config.toml` ni JSON. Whisper también se elige en la misma pantalla. Hay tres formas de hacerlo y todas dan el mismo resultado:

1. **Pantalla Configuración** de la interfaz web (la más cómoda; es la que explica este tutorial).
2. **Comandos de la consola**: `ia ollama`, `ia claude`, `ia llave`, `ia modelos`, `ia probar`, `ia ninguno` y `config`.
3. **Editar `config.toml`** a mano (opción avanzada; reinicia el agente después).

### Paso 1 — Elegir el modelo de transcripción (Whisper)

```toml
[transcripcion]
motor = "local"
modelo_local = "small"     # tiny | base | small | medium | large-v3-turbo
dispositivo = "auto"       # auto | cpu | cuda
```

- Si tu PC es modesto, usa `base`; si quieres la mejor calidad y tienes GPU NVIDIA, `large-v3-turbo`.
- El modelo se descarga solo la primera vez en `modelos/` (nunca en C:). Si cambias de modelo, la primera transcripción tardará más por la descarga.
- `dispositivo = "auto"` usa la GPU si puede; si falta cuBLAS/cuDNN cae a CPU sin que hagas nada.
- El tamaño y el dispositivo también se cambian en **Configuración → Transcripción (Whisper)**.
- Para transcribir en la nube (el **audio sale de tu PC**): `motor = "api"`, y completa `api_base_url`, `api_modelo` y `api_key_env` en `config.toml` (esa parte de Whisper por API aún no tiene pantalla); la llave va en `.env`.

### Paso 2 — Elegir la IA de las notas (desde la web)

Abre la interfaz (`http://127.0.0.1:8765`), entra a **Configuración** y ve a la sección **Inteligencia Artificial**. Cada tarjeta dice si el texto se queda en tu PC o se envía a internet.

![Tarjetas de proveedores de IA](docs/screenshots/ia-1-proveedores.png)

1. Pulsa la tarjeta del proveedor que quieres: **Ollama (local)**, **Claude**, **Groq**, **OpenAI**, **Azure AI Foundry**, **LiteLLM** o **Sin IA**.
2. Si es Ollama, la lista de **Modelo** se llena sola con los que tienes instalados. Si es un proveedor en la nube, pega tu llave (Paso 3) y pulsa **Ver modelos**.
3. Elige el modelo en la lista. «Automático» usa el primero disponible.
4. Pulsa **Probar conexión**: la app le pide al modelo una respuesta mínima y te dice si funciona o por qué falla (Ollama cerrado, llave rechazada, sin saldo…).
5. Pulsa **Guardar sección**. El cambio se aplica al momento, sin reiniciar.

![Modelo elegido y conexión probada](docs/screenshots/ia-2-modelo-probado.png)

**Ollama (100 % privado).** Si aún no lo tienes: en la consola `/instalar ollama` y `/instalar modelo-ia` (descarga `llama3.1:8b`, ~5 GB), o a mano `ollama pull llama3.1:8b`. Si Ollama está abierto pero sin modelos, la web te lo avisa con ese mismo comando.

> **Poco espacio en C:** Ollama guarda sus modelos en C: por defecto. Antes de descargar, define la variable de entorno de Windows `OLLAMA_MODELS` con una carpeta en D: (por ejemplo `D:\ollama\modelos`) y reinicia Ollama.

> Si Ollama no está abierto al procesar, las notas se generan igual pero **sin IA** (tareas y fechas por reglas).

### Paso 3 — Pegar la llave de un proveedor en la nube

Al elegir Claude, Groq, OpenAI, Azure o LiteLLM aparece el campo **Llave de API** (con un enlace «¿dónde la consigo?» a la página del proveedor).

![Campo de llave de API](docs/screenshots/ia-3-llave.png)

- Pega la llave y pulsa **Probar conexión** para comprobarla **antes** de guardar.
- Al guardar, la llave se escribe sola en el archivo `.env` de tu PC (que Git ignora). Tú no tienes que abrirlo.
- Nunca se vuelve a mostrar: la pantalla solo indica que hay una guardada. Para cambiarla, escribe otra; para quitarla, pulsa **Borrar**.
- Ver (u ocultar) lo que escribes: botón **Ver**.

> **Privacidad:** con un proveedor en la nube, el texto de tus transcripciones sale de tu PC. Si no lo quieres, usa Ollama o **Sin IA**.

### Azure AI Foundry y LiteLLM

Ambos hablan el formato OpenAI, por eso no necesitan nada especial: solo cambia qué datos pide cada tarjeta.

**Azure AI Foundry** (los modelos que desplegaste en tu cuenta de Azure; [documentación de la API v1](https://learn.microsoft.com/azure/foundry/openai/api-version-lifecycle)):

![Azure AI Foundry](docs/screenshots/ia-4-azure.png)

1. En [ai.azure.com](https://ai.azure.com) abre tu recurso y copia su **endpoint** y una **llave**.
2. Pega la dirección en **Dirección (URL)**. Debe terminar en `/openai/v1`, por ejemplo `https://mi-empresa.openai.azure.com/openai/v1`.
3. Pega la llave en **Llave de API**.
4. En **Modelo** escribe el **nombre de tu despliegue** (el que pusiste al desplegar el modelo), no el nombre del modelo. Azure no ofrece lista, por eso aquí se escribe.
5. **Probar conexión** y **Guardar sección**.

Si falla con «404», revisa que la URL termine en `/openai/v1` y que el nombre del despliegue esté bien escrito.

**LiteLLM** (tu proxy o gateway con varios modelos detrás):

![LiteLLM](docs/screenshots/ia-5-litellm.png)

1. Con el proxy en marcha, la tarjeta propone `http://localhost:4000/v1` (el puerto por defecto de LiteLLM). Cámbiala si lo corres en otro puerto o servidor.
2. La **llave es opcional**: solo si tu proxy tiene `LITELLM_MASTER_KEY` o llaves virtuales. En tu propio PC (`localhost`) puedes dejarla vacía.
3. La lista de **Modelo** muestra los nombres (alias) que definiste en tu `config.yaml` de LiteLLM; elige uno.
4. **Probar conexión** y **Guardar sección**.

> **Privacidad:** con LiteLLM depende de a dónde reenvíe tu proxy. Si detrás hay un modelo en la nube, el texto sale de tu PC.

En la consola: `ia azure` o `ia litellm`, y luego `config ia.base_url ...`, `config ia.modelo ...` e `ia llave`.

**Otros servicios** (LM Studio, OpenRouter, Gemini, DeepSeek…): abre **Opciones avanzadas**, elige «Compatible con OpenAI» y escribe la URL base y, si lleva llave, un nombre interno para ella (por ejemplo `MI_SERVICIO_API_KEY`). Ejemplo: LM Studio es `http://localhost:1234/v1` y no lleva llave.

### Paso 4 — Lo mismo desde la consola

Todo lo de la web tiene su comando (escribe `/ia` y Tab para ver las opciones):

```text
ia claude       # elige el proveedor (ollama | claude | groq | openai | azure | litellm | ninguno)
ia llave        # pide la llave con asteriscos y la guarda (no queda en el historial)
ia modelos      # lista los modelos disponibles
config ia.modelo claude-sonnet-5-5   # elige uno
ia probar       # prueba la conexión
```

<details>
<summary>Opción avanzada: configurar a mano con config.toml y .env</summary>

Los mismos ajustes se pueden escribir en `config.toml` (la web y la consola guardan su elección aparte, en `config.local.json`, y tiene prioridad). Las llaves van en `.env` en la raíz, nunca en `config.toml`:

```toml
[ia]
proveedor = "anthropic"            # "ninguno" | "openai_compatible" | "anthropic"
base_url = "https://api.anthropic.com"
api_key_env = "ANTHROPIC_API_KEY"  # el NOMBRE de la variable, no la llave
modelo = "claude-sonnet-5-5"       # vacío = el primero disponible
```

```env
ANTHROPIC_API_KEY=sk-ant-...
```

Reinicia el agente después de editar a mano.
</details>

> **Si procesas con Docker:** el backend lee `config.toml` y las variables de `docker-compose.yml`, **no** lo guardado desde la web. Con Docker, deja la IA en `config.toml` y la llave en `.env`, y reconstruye con `docker compose up -d --build`. El backend reescribe `localhost` por `host.docker.internal` para llegar al Ollama de tu PC. Con `procesamiento = "local"` (o sin Docker) todo lo de la web aplica.

### Paso 5 — Separación de hablantes (opcional)

Para que la transcripción diga «Persona 1, Persona 2, Persona 3…» en vez de solo «Yo» y «Otros», sigue la guía ilustrada [Separar quién habla](#separación-de-hablantes-pyannote): necesita una cuenta gratuita de Hugging Face, aceptar las condiciones de un modelo y un token en `.env`.

### Paso 6 — Comprobar que funciona

```powershell
.venv\Scripts\python agente\agente.py probar       # prueba de audio (8 s)
.venv\Scripts\python agente\agente.py procesar     # reprocesa la última sesión con los modelos actuales
```

En la consola, `/diagnostico` muestra qué piezas faltan. Si cambiaste de modelo, abre una sesión antigua y vuelve a procesarla para ver la diferencia.

### Problemas frecuentes

| Síntoma | Causa y solución |
|---|---|
| «No hay modelos instalados» | Ollama está abierto pero sin modelos: `ollama pull llama3.1:8b`. |
| Las notas salen sin IA | Ollama cerrado o URL incorrecta. Ábrelo y pulsa **Probar conexión** en Configuración. |
| «La llave fue rechazada» / «Falta la llave» | Pega la llave otra vez en Configuración → IA y pulsa **Probar conexión**. |
| Whisper muy lento | Baja a `base`/`small`, o instala cuBLAS/cuDNN para usar la GPU. |
| Disco C: lleno | Los modelos Whisper ya van a `modelos/`; mueve los de Ollama con `OLLAMA_MODELS`. |
| Cambié `config.toml` y no pasa nada | Reinicia el agente. Lo guardado desde la web tiene prioridad sobre `config.toml`. |

---

## Separación de hablantes (pyannote)

Sin esto, las voces de los demás salen todas como **«Otros»**. Con esto, cada persona sale como **Persona 1, Persona 2…** (y puedes renombrarlas en la sesión). Tu micrófono sigue siendo **«Yo»**.

**Qué necesitas (una sola vez, todo gratis):** una cuenta de Hugging Face, aceptar las condiciones del modelo `pyannote/speaker-diarization-community-1`, un token de solo lectura y ~1,5 GB libres en `modelos/` (nunca en C:).

**Privacidad:** el audio nunca sale de tu PC. El token solo sirve para descargar el modelo. La app desactiva la telemetría de pyannote y de Hugging Face, y una vez descargado el modelo trabaja sin conexión.

### 1. Aceptar las condiciones del modelo

1. Crea tu cuenta en [huggingface.co/join](https://huggingface.co/join) (o inicia sesión).
2. Abre [hf.co/pyannote/speaker-diarization-community-1](https://hf.co/pyannote/speaker-diarization-community-1), llena el formulario y pulsa **Agree and access repository**.

![Aceptar las condiciones del modelo](docs/screenshots/hablantes-1-condiciones.svg)

> Hazlo con **la misma cuenta** con la que crearás el token. Sin este paso la descarga falla con `403 GatedRepoError` aunque el token sea correcto.

### 2. Crear el token

1. Ve a [hf.co/settings/tokens](https://hf.co/settings/tokens) → **Create new token**.
2. Elige el tipo **Read**, ponle un nombre (por ejemplo `escucha-local`) y pulsa **Create token**.
3. Copia el texto que empieza por `hf_`: **solo se muestra una vez**.

![Crear el token de Hugging Face](docs/screenshots/hablantes-2-token.svg)

> Si eliges **Fine-grained**, usa el preajuste **Read-Only**. Un token fine-grained sin permiso de lectura a repositorios da el mismo 403.

### 3. Pegar el token en `.env`

Abre `.env` en la raíz del proyecto (si no existe, cópialo de `.env.example`) y pega el token justo después de `HF_TOKEN=`:

```
HF_TOKEN=hf_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

![Línea HF_TOKEN en el archivo .env](docs/screenshots/hablantes-3-env.svg)

Después **cierra el agente** (`q` + Enter) y ábrelo otra vez: solo lee `.env` al arrancar. El token no debe ir en `config.toml` ni subirse a git (`.env` ya está ignorado).

Para comprobar que quedó guardado sin mostrar el token (PowerShell, desde la raíz):

```powershell
$l = (Get-Content .env) | Where-Object { $_ -like 'HF_TOKEN=*' }
"largo del valor: " + ($l.Substring(9)).Length        # debe ser ~37, no 0
"empieza con hf_: " + $l.Substring(9).StartsWith('hf_')   # debe ser True
```

### 4. Instalar y descargar el modelo

En la consola del agente (o con `instalar_separacion_hablantes.bat` para la librería):

```
instalar hablantes           # la librería pyannote.audio (~2 GB con PyTorch)
instalar modelo-hablantes    # descarga el modelo (~1,5 GB) a modelos/
```

![Descarga del modelo desde la consola](docs/screenshots/hablantes-4-instalar.svg)

Verifica con `/diagnostico`: `hablantes` y `modelo-hablantes` deben salir como **✔ instalado**. Luego abre una sesión con varias personas y pulsa **Reprocesar**. En `config.toml` puedes ayudar al modelo con `[hablantes] min_hablantes` / `max_hablantes` (por ejemplo `max_hablantes = 5`; `0` = automático).

Con Docker: pon `HF_TOKEN` en `.env` y reconstruye con `docker compose build --build-arg CON_HABLANTES=true backend`.

### Si algo falla

Cuando no se pueden separar las voces, la sesión muestra una banda roja con el motivo y se guarda en `sesion.json` → `diarizacion`.

| Lo que ves | Causa | Solución |
|---|---|---|
| `Falta HF_TOKEN` (aunque lo pegaste) | `HF_TOKEN=` está vacío, el archivo se llama `.env.txt`, tiene espacios o comillas, o el agente no se reinició | Revisa con el comando de arriba (largo ~37), guarda como `.env` y reinicia el agente |
| `403 GatedRepoError` / `Sin acceso al modelo` | No aceptaste las condiciones con la cuenta del token, o el token es fine-grained sin permiso | Paso 1 con la misma cuenta; revisa [hf.co/settings/gated-repos](https://hf.co/settings/gated-repos); crea un token **Read** |
| `pyannote.audio no está instalado` | Falta la librería | `instalar hablantes` |
| Todos salen como «Otros» y no hay aviso | La sesión se procesó antes de configurar esto | Ábrela y pulsa **Reprocesar** |
| Dos personas salen como una sola (o una como dos) | Voces parecidas o mucho eco | Indica `min_hablantes`/`max_hablantes`, usa audífonos y renombra o une personas en la sesión |
| Muy lento | pyannote en CPU tarda ~1–2× la duración del audio | Usa GPU (CUDA) si la tienes; el procesamiento corre en segundo plano |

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
