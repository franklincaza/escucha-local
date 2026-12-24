# Pruebas y política de cobertura

Las pruebas no necesitan micrófono, GPU ni modelos: usan un `pyaudiowpatch` falso y un `faster_whisper` falso. Corren en cualquier PC con el `.venv` del proyecto.

## Qué hay en `tests/`

| Archivo | Qué prueba |
|---|---|
| `test_captura.py` | Selección de dispositivos (el mic no abre una salida, `todos` sin Steam), canales de la webcam, búfer circular, rescate, relleno de silencio por reloj, reapertura tras un error |
| `test_backend.py` | Whisper local falso (audio como `ndarray`, caída de GPU a CPU, disco lleno) y la API FastAPI (rutas con `..`, archivos públicos, borrar con confirmación, reprocesar, vigilante) |
| `test_teams.py`, `test_chat_mcp.py`, `test_consola.py`, `test_hablantes.py`, `test_ia_ajustes.py` | Importación de Teams, chat y MCP, consola, separación de voces, ajustes de IA |

Las pruebas de la API del backend se omiten si `fastapi` no está instalado.

## Correrlas a mano

Desde la raíz del proyecto, en PowerShell:

```powershell
.venv\Scripts\python -m unittest discover tests                       # toda la suite
.venv\Scripts\python -m unittest discover tests -v                    # con el nombre de cada prueba
.venv\Scripts\python -m unittest tests.test_captura                   # un archivo
.venv\Scripts\python -m unittest tests.test_captura.BufferCircularYRescate.test_rescate_vuelca_el_buffer_y_sigue_grabando   # una prueba
```

Para que también corran las de la API del backend, instala las dependencias fuera del proyecto (sin caché en C:):

```powershell
.venv\Scripts\python -m pip install --no-cache-dir --target tmp\deps fastapi httpx python-multipart
$env:PYTHONPATH="tmp\deps"; .venv\Scripts\python -m unittest discover tests
```

`scripts\cobertura.py` instala esto solo la primera vez (en `tmp\deps`, que no se sube a Git).

## Medir la cobertura a mano

```powershell
.venv\Scripts\python scripts\cobertura.py --total
```

Imprime, por archivo, las líneas, las que no se probaron y el porcentaje. Informa y nunca bloquea. Referencia al 2026-12-24: **61 %** en total. Lo que más falta es código que necesita hardware real (`agente.py` 38 %, `lanzador.py` 35 %, la grabación de pantalla con ffmpeg).

Para ver las líneas exactas sin probar de un archivo:

```powershell
$env:PYTHONPATH="tmp\deps"; $env:COVERAGE_FILE="tmp\.coverage"
.venv\Scripts\python -m coverage report -m --include="agente\captura.py"
```

## Comprobar que una prueba sirve

Una prueba que nunca falla no protege nada. Rompe el código a propósito y mira que falle la prueba correspondiente. Por ejemplo, quita el `1` de la lista de canales en `_Entrada.abrir` y debe fallar `test_webcam_solo_mono_abre_probando_canales`. Después revierte con `git checkout <archivo>`.

## Política de cobertura (hook `pre-commit`)

**Regla:** en cada commit, al menos el **80 %** de las líneas de Python nuevas o modificadas en `agente/`, `nucleo/` y `backend/` debe estar cubierto por las pruebas.

- **Por qué por líneas cambiadas y no el 80 % del total:** el código antiguo está en 61 % y no se puede probar sin hardware. Exigir 80 % global bloquearía todos los commits. Con esta regla, el código nuevo nace probado y la cobertura total sube sola.
- **Qué hace el hook:** si el commit toca código de esas carpetas, corre toda la suite y mide solo las líneas del commit. Si las pruebas fallan o la cobertura queda por debajo del 80 %, el commit se rechaza y lista las líneas sin probar. Si el commit no toca esas carpetas (docs, frontend, `tests/`), no corre nada.
- **Cómo se activa:** va en `.githooks/pre-commit`, que ya activa `scripts\setup-hooks.ps1` (una vez por clon).
- **Cómo ver el resultado antes de commitear:** `git add` de tus archivos y luego `.venv\Scripts\python scripts\cobertura.py`.
- **Qué hacer si se rechaza:** agrega pruebas en `tests/` para las líneas que lista. No uses `--no-verify`: está prohibido por el flujo Git Flow del proyecto.
- **Líneas que no cuentan:** comentarios, líneas en blanco y cualquier línea que Python no ejecuta como instrucción.
- **Límites:** solo se mide lo que corren las pruebas. El código que depende de hardware (`GrabadorPantalla`, `VigilanteDispositivos`) se verifica a mano con `probar_audio.bat`.
