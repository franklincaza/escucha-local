---
description: Implementa una funcionalidad nueva respetando la arquitectura agente / nucleo / backend / frontend
---
Funcionalidad pedida: $ARGUMENTS

Antes de escribir código:
1. Decide en qué capa va: captura de dispositivos → `agente/` (solo Windows); lógica de procesamiento compartida → `nucleo/`; API → `backend/api.py`; interfaz → `frontend/src/`.
2. Si cambia el formato de `sesion.json` o `transcripcion.json`, mantenlo compatible con las sesiones ya grabadas.
3. Escribe textos de la interfaz y mensajes en español.
4. Termina ejecutando /verificar y actualiza la lista de pendientes en CLAUDE.md.
