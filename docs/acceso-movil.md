# Acceso desde el teléfono (Tailscale + token)

Solo entre tus dispositivos; nada se publica en internet.

1. Instala [Tailscale](https://tailscale.com) en el PC y en el teléfono (misma cuenta).
2. En `.env` (raíz) define un token largo: `ESCUCHA_TOKEN=<16+ caracteres aleatorios>`.
3. Con el agente abierto, en el PC: `tailscale serve --bg 8765` (da una URL `https://<pc>.<tailnet>.ts.net`).
4. En el teléfono abre `https://<pc>.<tailnet>.ts.net/?token=<tu token>` una vez: se guarda una cookie
   (HttpOnly, SameSite=Lax; Secure si es HTTPS) y ya puedes "Instalar app" / "Añadir a pantalla de inicio".

Cómo se protege: el agente reconoce las peticiones que llegan por el proxy (cabeceras `X-Forwarded-For`
/ `Tailscale-User-Login`) y les exige el token; sin `ESCUCHA_TOKEN` válido las rechaza (403). El uso
directo en el PC (`127.0.0.1:8765`) no cambia. La base cifrada sigue pidiendo su contraseña (423).
El service worker no guarda nada en caché. El cierre (`/api/salir`) solo funciona desde el propio PC.

## App móvil (Expo)

Con este acceso configurado también funciona la app nativa de [`movil/`](../movil/): en *Conexión* se escribe la URL `https://<pc>.<tailnet>.ts.net` y el token. Ver la sección *App móvil* del [README](../README.md#app-móvil-android--ios-con-expo).
