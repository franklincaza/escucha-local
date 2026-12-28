// Service worker mínimo: permite instalar la app. No guarda nada en caché (privacidad: las
// conversaciones nunca se almacenan en el teléfono fuera de lo que el navegador ya haga).
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (e) => e.waitUntil(self.clients.claim()));
self.addEventListener("fetch", () => {});
