import { useCallback, useEffect, useState } from "react";
import { api, type EstadoBoveda, type Sesion } from "./api";
import { Chat } from "./componentes/Chat";
import { Desbloqueo } from "./componentes/Desbloqueo";
import { Configuracion } from "./componentes/Configuracion";
import { MarcoAcceso } from "./componentes/MarcoAcceso";
import { DetalleSesion } from "./componentes/DetalleSesion";
import { Grabadora } from "./componentes/Grabadora";
import { ListaSesiones } from "./componentes/ListaSesiones";
import { BotonTema, Logo } from "./tema";

/** No se monta nada de la app hasta que la base de datos esté abierta. */
export function App() {
  const [bov, setBov] = useState<EstadoBoveda | "sin-agente" | null>(null);
  const revisar = useCallback(() => api.boveda.bloqueo().then(setBov).catch(() => setBov("sin-agente")), []);

  useEffect(() => {
    revisar();
    const t = setInterval(revisar, 3000);
    return () => clearInterval(t);
  }, [revisar]);

  if (!bov) return null;
  if (bov === "sin-agente") {
    return (
      <MarcoAcceso titulo="El agente está apagado" subtitulo="Enciéndelo para entrar a Escucha Local.">
        <div className="banda error acceso-error">
          <span>
            Abre <code>iniciar_todo.bat</code> y entra por <a href="http://127.0.0.1:8765">http://127.0.0.1:8765</a>.
          </span>
        </div>
      </MarcoAcceso>
    );
  }
  if (!bov.abierta) return <Desbloqueo inicial={bov} alAbrir={revisar} />;
  return <Principal alBloquear={() => api.boveda.accion("cerrar").finally(revisar)} />;
}

function Principal({ alBloquear }: { alBloquear: () => void }) {
  const [sesiones, setSesiones] = useState<Sesion[]>([]);
  const [sel, setSel] = useState<string | null>(() => {
    const h = location.hash.slice(1);
    return h && !h.startsWith("/") ? h : null;
  });
  const [pagina, setPagina] = useState<"sesiones" | "chat" | "config">(() =>
    location.hash === "#/config" ? "config" : location.hash === "#/chat" ? "chat" : "sesiones"
  );
  const [backendOk, setBackendOk] = useState(true);

  const recargar = useCallback(
    () =>
      api
        .sesiones()
        .then((l) => {
          setSesiones(l);
          setBackendOk(true);
        })
        .catch(() => setBackendOk(false)),
    [],
  );

  useEffect(() => {
    recargar();
    const t = setInterval(recargar, 5000);
    return () => clearInterval(t);
  }, [recargar]);

  useEffect(() => {
    if (pagina !== "sesiones") location.hash = `/${pagina}`;
    else if (sel) location.hash = sel;
    else location.hash = "";
  }, [pagina, sel]);

  // si la sesión elegida fue borrada, quitar la selección
  useEffect(() => {
    if (sel && sesiones.length && !sesiones.some((s) => s.id === sel)) setSel(null);
  }, [sesiones, sel]);

  return (
    <div className="app">
      <header className="barra">
        <div className="marca">
          <Logo className="logo" />
          Escucha Local
          <small>solo para ti · nada sale de tu PC</small>
        </div>
        <nav className="nav-app">
          <button className={pagina === "sesiones" ? "on" : ""} onClick={() => setPagina("sesiones")}>
            Sesiones
          </button>
          <button className={pagina === "chat" ? "on" : ""} onClick={() => setPagina("chat")}>
            Chat
          </button>
          <button className={pagina === "config" ? "on" : ""} onClick={() => setPagina("config")}>
            Configuración
          </button>
          <button onClick={alBloquear}>Bloquear</button>
          <BotonTema />
        </nav>
      </header>

      {pagina === "config" ? (
        <Configuracion />
      ) : pagina === "chat" ? (
        <Chat titulos={Object.fromEntries(sesiones.map((s) => [s.id, s.titulo]))} />
      ) : (
        <>
          <Grabadora
            alTerminar={(id) => {
              setTimeout(recargar, 1500);
              setSel(id);
            }}
          />

          {!backendOk && (
            <div className="banda error">
              No hay conexión con el agente. ¿Está corriendo <code>iniciar_todo.bat</code>?
            </div>
          )}

          <div className={`cuerpo ${sel ? "con-detalle" : ""}`}>
            <ListaSesiones sesiones={sesiones} seleccion={sel} alElegir={setSel} alCambiar={recargar} />
            {sel && (
              <button className="btn volver" onClick={() => setSel(null)}>← Sesiones</button>
            )}
            {sel ? (
              <DetalleSesion key={sel} id={sel} alCambiar={recargar} />
            ) : (
              <main className="detalle bienvenida">
                <Logo className="logo-bienvenida" />
                <h2>¿Tu jefe ya empezó a dar indicaciones?</h2>
                <p>
                  Pulsa <strong>Rescatar últimos</strong>: se guarda lo que ya se dijo y la grabación sigue. Al
                  detener, tendrás la transcripción por persona y tus tareas.
                </p>
                <p className="ayuda">
                  Atajos en cualquier ventana: <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>R</kbd> rescatar ·{" "}
                  <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>N</kbd> grabar · <kbd>Ctrl</kbd>+<kbd>Alt</kbd>+<kbd>S</kbd>{" "}
                  detener
                </p>
              </main>
            )}
          </div>
        </>
      )}
    </div>
  );
}
