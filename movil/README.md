# Escucha Local — app móvil (Expo)

Cliente del teléfono para el agente del PC (API de `agente/agente.py`), por Tailscale con el token de #35.

- **Conexión:** URL `https://<pc>.<tailnet>.ts.net` + token (`ESCUCHA_TOKEN`), guardados con `expo-secure-store`.
- **Desbloqueo:** la contraseña de la base se envía una vez y no se guarda en el teléfono.
- **Sesiones:** lista, detalle (notas, transcripción por hablante) y chat.
- **Errores:** sin red/Tailscale, 401 (token), 403 (acceso remoto), 423 (base bloqueada) muestran el motivo.
- Sin caché persistente de datos: todas las peticiones van con `cache: "no-store"` y nada se guarda salvo URL y token.

```powershell
cd movil
npm install --no-fund      # (npm_config_cache en D: para no llenar C:)
npx expo start             # abrir con Expo Go
npm test                   # Jest: manejo de errores del cliente
npm run typecheck
```

Tipos en `src/api/tipos.ts`: copia de las interfaces de `frontend/src/api.ts` (mantener en sincronía).
