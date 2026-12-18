---
description: Revisa escucha.log y el estado del agente/backend y propone la corrección
---
Diagnostica Escucha Local:
1. Lee `grabaciones/escucha.log`. Concéntrate en las últimas 80 líneas: errores, `access violation`, `Audio abierto` y resultados de `PRUEBA`.
2. Revisa si el backend responde: `docker compose ps` y `docker compose logs --tail 60 backend`.
3. Lista las sesiones con `estado` distinto de `listo`. Lee solo los `sesion.json`, nunca el audio ni las transcripciones.
4. Explica la causa en español, en pocas líneas, y propón o aplica la corrección. Consulta "Problemas ya resueltos" en CLAUDE.md para no reintroducir errores.
$ARGUMENTS
