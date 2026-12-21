import DOMPurify from "dompurify";
import { marked } from "marked";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Chat as Conversacion, type MensajeChat, type ResumenChat } from "../api";

/** Chat con historial. Con `sesion` queda limitado a las conversaciones de esa grabación. */
export function Chat({ sesion, titulos = {} }: { sesion?: string; titulos?: Record<string, string> }) {
  const [lista, setLista] = useState<ResumenChat[]>([]);
  const [busqueda, setBusqueda] = useState("");
  const [sel, setSel] = useState<string | null>(null); // null = conversación nueva
  const [abierto, setAbierto] = useState<Conversacion | null>(null);
  const [texto, setTexto] = useState("");
  // pregunta esperando respuesta, y la conversación en la que se hizo
  const [enviado, setEnviado] = useState<{ texto: string; chat: string | null } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const hilo = useRef<HTMLDivElement>(null);
  const actual = useRef<string | null>(null); // conversación visible cuando llega una respuesta
  actual.current = sel;

  const recargar = useCallback(
    () => api.chats.listar(sesion, busqueda).then(setLista).catch((e) => setError(e.message)),
    [sesion, busqueda],
  );

  useEffect(() => {
    recargar();
  }, [recargar]);

  const elegir = (id: string | null) => {
    setSel(id);
    setAbierto(null);
    setError(null);
    if (id)
      api.chats
        .leer(id)
        .then((c) => actual.current === id && setAbierto(c))
        .catch((e) => setError(e.message));
  };

  useEffect(() => {
    if (hilo.current) hilo.current.scrollTop = hilo.current.scrollHeight;
  }, [abierto, enviado]);

  const enviar = async () => {
    const pregunta = texto.trim();
    if (!pregunta || enviado !== null) return;
    const origen = sel;
    setEnviado({ texto: pregunta, chat: origen });
    setTexto("");
    setError(null);
    try {
      const c = await api.chats.enviar(pregunta, origen, sesion);
      // si mientras tanto abrió otra conversación, no se la cambiamos
      if (actual.current === origen) {
        setSel(c.id);
        setAbierto(c);
      }
      recargar();
    } catch (e) {
      setTexto(pregunta); // no se pierde lo escrito
      setError((e as Error).message);
    } finally {
      setEnviado(null);
    }
  };

  const renombrar = (c: ResumenChat) => {
    const titulo = prompt("Nuevo título", c.titulo)?.trim();
    if (titulo)
      api.chats
        .renombrar(c.id, titulo)
        .then(recargar)
        .catch((e) => setError(e.message));
  };

  const borrar = (c: ResumenChat) => {
    if (!confirm(`¿Borrar la conversación "${c.titulo}"? No se puede deshacer.`)) return;
    api.chats
      .borrar(c.id)
      .then(() => {
        if (sel === c.id) elegir(null);
        recargar();
      })
      .catch((e) => setError(e.message));
  };

  const mensajes = abierto?.mensajes ?? [];
  const esperando = enviado && enviado.chat === sel ? enviado.texto : null; // solo en su conversación

  return (
    <div className={`chat ${sesion ? "en-sesion" : ""}`}>
      <aside className="chat-historial">
        <button className="btn primario" onClick={() => elegir(null)}>
          + Nueva conversación
        </button>
        <input value={busqueda} onChange={(e) => setBusqueda(e.target.value)} placeholder="Buscar en el historial…" />
        <ul>
          {lista.map((c) => (
            <li key={c.id} className={sel === c.id ? "sel" : ""}>
              <button className="chat-item" onClick={() => elegir(c.id)}>
                <span>{c.titulo}</span>
                <small>
                  {new Date(c.actualizado * 1000).toLocaleDateString("es-CO", { day: "numeric", month: "short" })}
                  {!sesion && c.sesion && ` · ${titulos[c.sesion] ?? "una sesión"}`}
                </small>
              </button>
              <button className="chat-accion" title="Renombrar" aria-label="Renombrar" onClick={() => renombrar(c)}>
                ✎
              </button>
              <button className="chat-accion" title="Borrar" aria-label="Borrar" onClick={() => borrar(c)}>
                ✕
              </button>
            </li>
          ))}
          {lista.length === 0 && (
            <li className="vacio">{busqueda ? "Sin resultados." : "Aún no hay conversaciones."}</li>
          )}
        </ul>
      </aside>

      <section className="chat-hilo">
        <div className="chat-mensajes" ref={hilo}>
          {!sel && esperando === null && (
            <p className="vacio">
              {sesion
                ? "Pregunta lo que quieras sobre esta sesión: tareas, decisiones, quién dijo qué."
                : "Pregunta sobre cualquiera de tus grabaciones. Por ejemplo: ¿qué tareas me han quedado?"}
            </p>
          )}
          {!sesion && abierto?.sesion && (
            <p className="ayuda">Conversación sobre: {titulos[abierto.sesion] ?? abierto.sesion}</p>
          )}
          {mensajes.map((m, i) => (
            <Burbuja key={`${sel}-${i}`} m={m} />
          ))}
          {esperando !== null && (
            <>
              <Burbuja m={{ rol: "user", texto: esperando, t: 0 }} />
              <p className="ayuda">
                <span className="girando" /> Pensando…
              </p>
            </>
          )}
        </div>
        {error && <div className="banda error">{error}</div>}
        <div className="chat-entrada">
          <textarea
            value={texto}
            onChange={(e) => setTexto(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
                e.preventDefault();
                enviar();
              }
            }}
            placeholder="Escribe tu pregunta… (Enter envía, Shift+Enter baja de línea)"
            rows={2}
          />
          <button className="btn primario" disabled={enviado !== null || !texto.trim()} onClick={enviar}>
            Enviar
          </button>
        </div>
      </section>
    </div>
  );
}

function Burbuja({ m }: { m: MensajeChat }) {
  const html = useMemo(
    () => (m.rol === "assistant" ? DOMPurify.sanitize(marked.parse(m.texto, { async: false }) as string) : ""),
    [m],
  );
  if (m.rol === "user") return <div className="burbuja usuario">{m.texto}</div>;
  return (
    <div className="burbuja ia">
      <article className="md" dangerouslySetInnerHTML={{ __html: html }} />
      <button className="enlace" onClick={() => navigator.clipboard.writeText(m.texto)}>
        Copiar
      </button>
    </div>
  );
}
