import DOMPurify from "dompurify";
import { marked } from "marked";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, reloj, type SesionDetalle } from "../api";

type Pestana = "notas" | "transcripcion" | "hablantes" | "preguntar";
const COLORES = ["#3b82f6", "#e5484d", "#30a46c", "#f59e0b", "#8e4ec6", "#12a594", "#d6409f", "#6e56cf"];
const EN_CURSO = ["pendiente", "en cola", "procesando"];

export function DetalleSesion({ id, alCambiar }: { id: string; alCambiar: () => void }) {
  const [s, setS] = useState<SesionDetalle | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pestana, setPestana] = useState<Pestana>("notas");
  const medio = useRef<HTMLMediaElement | null>(null);

  const cargar = () =>
    api
      .sesion(id)
      .then((d) => {
        setS(d);
        setError(null);
      })
      .catch((e) => setError(e.message));

  useEffect(() => {
    setS(null);
    setPestana("notas");
    cargar();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  // mientras se procesa, refresca solo
  useEffect(() => {
    if (!s || !EN_CURSO.includes(s.estado)) return;
    const t = setInterval(cargar, 3000);
    return () => clearInterval(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [s?.estado]);

  const colores = useMemo(() => {
    const m: Record<string, string> = {};
    (s?.hablantes ?? []).forEach((h, i) => (m[h] = h === "Yo" ? "#71717a" : COLORES[i % COLORES.length]));
    return m;
  }, [s?.hablantes]);

  const notasHtml = useMemo(
    () => (s?.notas ? DOMPurify.sanitize(marked.parse(s.notas, { async: false }) as string) : ""),
    [s?.notas],
  );

  if (error) return <main className="detalle"><p className="error">{error}</p></main>;
  if (!s) return <main className="detalle"><p className="vacio">Cargando…</p></main>;

  const video = s.archivos.includes("grabacion.mp4") ? "grabacion.mp4" : null;
  const audio =
    video ?? ["grabacion.m4a", "sistema.wav", "audio.wav", "microfono.wav"].find((a) => s.archivos.includes(a));
  const saltar = (t: number) => {
    if (medio.current) {
      medio.current.currentTime = t;
      medio.current.play();
    }
  };

  return (
    <main className="detalle">
      <header className="detalle-cab">
        <div>
          <h1
            contentEditable
            suppressContentEditableWarning
            onBlur={(e) => {
              const t = e.currentTarget.textContent?.trim();
              if (t && t !== s.titulo) api.editar(s.id, { titulo: t }).then(alCambiar);
            }}
            title="Clic para cambiar el título"
          >
            {s.titulo}
          </h1>
          <p className="sub">
            {s.modo === "clase" ? "Clase" : "Reunión"} · {s.inicio_legible} · {reloj(s.duracion)}
            {s.hablantes.length > 0 && ` · ${s.hablantes.length} voces`}
          </p>
        </div>
        <div className="acciones">
          <button
            className="btn"
            disabled={EN_CURSO.includes(s.estado)}
            onClick={() => api.procesar(s.id).then(() => { cargar(); alCambiar(); })}
          >
            {s.estado === "grabado" ? "Procesar" : "Reprocesar"}
          </button>
          {s.archivos.includes("notas.md") && (
            <a className="btn" href={api.archivo(s.id, "notas.md")} download>
              Descargar notas
            </a>
          )}
          <button
            className="btn fantasma"
            onClick={() => {
              if (confirm(`¿Borrar "${s.titulo}" y todos sus archivos? No se puede deshacer.`))
                api.borrar(s.id).then(alCambiar);
            }}
          >
            Borrar
          </button>
        </div>
      </header>

      {EN_CURSO.includes(s.estado) && (
        <div className="banda">
          <span className="girando" /> {s.estado === "procesando" ? "Transcribiendo y generando notas…" : "En cola para procesar…"}
        </div>
      )}
      {s.estado === "error" && <div className="banda error">Error al procesar: {s.error}</div>}

      {audio &&
        (video ? (
          <video ref={(el) => { medio.current = el; }} controls src={api.archivo(s.id, video)} className="reproductor" />
        ) : (
          <audio ref={(el) => { medio.current = el; }} controls src={api.archivo(s.id, audio)} className="reproductor" />
        ))}

      <nav className="pestanas">
        {(["notas", "transcripcion", "hablantes", "preguntar"] as Pestana[]).map((p) => (
          <button key={p} className={pestana === p ? "on" : ""} onClick={() => setPestana(p)}>
            {p === "notas" ? "Notas"
              : p === "transcripcion" ? `Transcripción (${s.segmentos.length})`
              : p === "hablantes" ? "Hablantes"
              : "Preguntar a la IA"}
          </button>
        ))}
      </nav>

      {pestana === "notas" &&
        (s.notas ? (
          <article className="md" dangerouslySetInnerHTML={{ __html: notasHtml }} />
        ) : (
          <p className="vacio">Todavía no hay notas para esta sesión.</p>
        ))}

      {pestana === "transcripcion" && (
        <ol className="transcripcion">
          {s.segmentos.map((g, i) => (
            <li key={i}>
              <button className="tiempo" onClick={() => saltar(g.ini)} title="Ir a este momento">
                {reloj(g.ini)}
              </button>
              <span className="quien" style={{ color: colores[g.quien] }}>
                {g.quien}
              </span>
              <p>{g.texto}</p>
            </li>
          ))}
          {s.segmentos.length === 0 && <p className="vacio">Sin transcripción todavía.</p>}
        </ol>
      )}

      {pestana === "hablantes" && <Hablantes s={s} colores={colores} alGuardar={() => { cargar(); alCambiar(); }} />}

      {pestana === "preguntar" && (
        <Preguntar id={s.id} tieneContenido={!!(s.notas || s.segmentos.length)} />
      )}
    </main>
  );
}

function Preguntar({ id, tieneContenido }: { id: string; tieneContenido: boolean }) {
  const [pregunta, setPregunta] = useState("");
  const [respuesta, setRespuesta] = useState<string | null>(null);
  const [buscando, setBuscando] = useState(false);

  const respHtml = useMemo(
    () => (respuesta ? DOMPurify.sanitize(marked.parse(respuesta, { async: false }) as string) : ""),
    [respuesta],
  );

  const preguntar = async () => {
    if (!pregunta.trim() || buscando) return;
    setBuscando(true);
    setRespuesta(null);
    try {
      const r = await api.preguntar(id, pregunta);
      setRespuesta(r.respuesta);
    } catch (ex) {
      setRespuesta(`**Error:** ${(ex as Error).message}`);
    } finally {
      setBuscando(false);
    }
  };

  if (!tieneContenido)
    return (
      <div className="preguntar">
        <p className="vacio">Procesa la sesión primero para tener transcripción y notas.</p>
      </div>
    );

  return (
    <div className="preguntar">
      <div className="config-ia">
        IA configurada en <code>config.toml → [ia]</code>. Proveedor actual: Ollama local · Para usar Claude cambia a{" "}
        <code>proveedor = "anthropic"</code> y pon tu <code>ANTHROPIC_API_KEY</code>.
      </div>
      <div className="preguntar-form">
        <textarea
          value={pregunta}
          onChange={(e) => setPregunta(e.target.value)}
          onKeyDown={(e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) preguntar(); }}
          placeholder="¿Qué tareas me quedaron? ¿Qué se decidió sobre el presupuesto? ¿Quién mencionó la fecha de entrega?"
          rows={3}
          disabled={buscando}
        />
        <button className="btn primario" disabled={buscando || !pregunta.trim()} onClick={preguntar}>
          {buscando ? (
            <>
              <span className="girando" style={{ display: "inline-block", marginRight: 6 }} /> Pensando…
            </>
          ) : (
            "Preguntar"
          )}
        </button>
      </div>
      {respuesta && <article className="md resp" dangerouslySetInnerHTML={{ __html: respHtml }} />}
    </div>
  );
}

function Hablantes({
  s,
  colores,
  alGuardar,
}: {
  s: SesionDetalle;
  colores: Record<string, string>;
  alGuardar: () => void;
}) {
  const [nombres, setNombres] = useState<Record<string, string>>({});
  const [guardando, setGuardando] = useState(false);

  const ejemplo = (h: string) => s.segmentos.find((g) => g.quien === h)?.texto.slice(0, 140) ?? "";
  const palabras = (h: string) =>
    s.segmentos.filter((g) => g.quien === h).reduce((n, g) => n + g.texto.split(/\s+/).length, 0);

  if (!s.hablantes.length) return <p className="vacio">Procesa la sesión para ver quién habló.</p>;

  return (
    <div className="hablantes">
      <p className="ayuda">
        Ponle nombre a cada voz (ej. <em>Persona 1 → Jefe</em>). Se actualizan la transcripción y las notas.
      </p>
      {s.hablantes.map((h) => (
        <label key={h} className="hablante">
          <span className="chip" style={{ background: colores[h] }} />
          <span className="actual">{h}</span>
          <span className="flecha">→</span>
          <input
            placeholder={h}
            value={nombres[h] ?? ""}
            onChange={(e) => setNombres({ ...nombres, [h]: e.target.value })}
          />
          <small>
            {palabras(h)} palabras · “{ejemplo(h)}…”
          </small>
        </label>
      ))}
      <button
        className="btn primario"
        disabled={guardando || !Object.values(nombres).some((v) => v.trim())}
        onClick={async () => {
          setGuardando(true);
          try {
            await api.renombrar(s.id, nombres);
            setNombres({});
            alGuardar();
          } catch (e) {
            alert((e as Error).message);
          } finally {
            setGuardando(false);
          }
        }}
      >
        Guardar nombres
      </button>
    </div>
  );
}
