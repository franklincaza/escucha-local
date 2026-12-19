import DOMPurify from "dompurify";
import { marked } from "marked";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, reloj, type SesionDetalle } from "../api";

type Pestana = "notas" | "transcripcion" | "hablantes" | "preguntar";
const COLORES = ["#3b82f6", "#e5484d", "#30a46c", "#f59e0b", "#8e4ec6", "#12a594", "#d6409f", "#6e56cf"];
const EN_CURSO = ["pendiente", "en cola", "procesando"];

// ---- utilidades de exportación ----

function descargar(contenido: string, nombre: string, tipo = "text/plain;charset=utf-8") {
  const blob = new Blob([contenido], { type: tipo });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = nombre;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  URL.revokeObjectURL(url);
}

function slugTitulo(titulo: string) {
  return titulo
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-z0-9]+/gi, "-")
    .replace(/^-|-$/g, "")
    .toLowerCase()
    .slice(0, 40) || "sesion";
}

function generarChatTxt(s: SesionDetalle): string {
  const lineas = [
    "Escucha Local — Transcripción",
    "=".repeat(44),
    `Titulo:    ${s.titulo}`,
    `Tipo:      ${s.modo === "reunion" ? "Reunion" : "Clase"}`,
    `Fecha:     ${s.inicio_legible}`,
    `Duracion:  ${reloj(s.duracion)}`,
  ];
  if (s.hablantes.length) lineas.push(`Voces:     ${s.hablantes.join(", ")}`);
  lineas.push("=".repeat(44), "");

  let hablanteActual = "";
  for (const seg of s.segmentos) {
    if (seg.quien !== hablanteActual) {
      if (hablanteActual) lineas.push("");
      lineas.push(`[${reloj(seg.ini)}] ${seg.quien}`);
      hablanteActual = seg.quien;
    }
    lineas.push(`  ${seg.texto}`);
  }
  return lineas.join("\n");
}

function generarChatMd(s: SesionDetalle): string {
  const lineas = [
    `# ${s.titulo}`,
    "",
    `**Tipo:** ${s.modo === "reunion" ? "Reunión" : "Clase"} · **Fecha:** ${s.inicio_legible} · **Duración:** ${reloj(s.duracion)}${s.hablantes.length ? ` · **Participantes:** ${s.hablantes.join(", ")}` : ""}`,
    "",
    "---",
    "",
    "## Transcripción",
    "",
  ];
  for (const seg of s.segmentos) {
    lineas.push(`**[${reloj(seg.ini)}] ${seg.quien}:**`);
    lineas.push(`${seg.texto}`);
    lineas.push("");
  }
  if (s.notas) {
    lineas.push("---", "", "## Notas generadas por IA", "", s.notas);
  }
  return lineas.join("\n");
}

function generarChatJson(s: SesionDetalle): string {
  const data = {
    titulo: s.titulo,
    tipo: s.modo,
    fecha: s.inicio_legible,
    duracion_segundos: s.duracion,
    participantes: s.hablantes,
    conversacion: s.segmentos.map((seg) => ({
      tiempo: reloj(seg.ini),
      tiempo_segundos: Math.round(seg.ini),
      hablante: seg.quien,
      texto: seg.texto,
    })),
    notas: s.notas ?? null,
  };
  return JSON.stringify(data, null, 2);
}

// Formato compatible con la API de Anthropic / OpenAI (mensajes de chat)
function generarApiJson(s: SesionDetalle): string {
  const contextoPrevio = `Transcripción de ${s.modo === "reunion" ? "reunión" : "clase"}: "${s.titulo}" (${s.inicio_legible}, duración ${reloj(s.duracion)})\n\n` +
    s.segmentos.map((seg) => `[${reloj(seg.ini)}] ${seg.quien}: ${seg.texto}`).join("\n");

  const data = {
    model: "claude-haiku-5-5",
    messages: [
      {
        role: "user",
        content: contextoPrevio + "\n\n---\n\n¿En qué te puedo ayudar sobre esta " + (s.modo === "reunion" ? "reunión" : "clase") + "?",
      },
    ],
  };
  return JSON.stringify(data, null, 2);
}

// ---- componente menú exportar ----

function ExportarMenu({ s }: { s: SesionDetalle }) {
  const [abierto, setAbierto] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!abierto) return;
    const fn = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setAbierto(false);
    };
    document.addEventListener("mousedown", fn);
    return () => document.removeEventListener("mousedown", fn);
  }, [abierto]);

  const nombre = slugTitulo(s.titulo);

  const exportar = (fn: () => void) => { fn(); setAbierto(false); };

  const tieneDatos = s.segmentos.length > 0 || !!s.notas;
  if (!tieneDatos) return null;

  return (
    <div className="exportar-cont" ref={ref}>
      <button className="btn" onClick={() => setAbierto((v) => !v)}>
        Exportar {abierto ? "▲" : "▼"}
      </button>
      {abierto && (
        <div className="exportar-dropdown">
          {s.segmentos.length > 0 && (
            <>
              <div className="exportar-etiqueta">Descargar conversación</div>
              <button onClick={() => exportar(() => descargar(generarChatTxt(s), `${nombre}.txt`))}>
                Chat limpio (.txt) — para leer o compartir
              </button>
              <button onClick={() => exportar(() => descargar(generarChatMd(s), `${nombre}.md`, "text/markdown"))}>
                Markdown (.md) — para pegar en Claude / ChatGPT
              </button>
              <button onClick={() => exportar(() => descargar(generarChatJson(s), `${nombre}.json`, "application/json"))}>
                JSON universal — con hablantes y tiempos
              </button>
              <button onClick={() => exportar(() => descargar(generarApiJson(s), `${nombre}-api.json`, "application/json"))}>
                JSON para API (Anthropic / OpenAI)
              </button>
            </>
          )}
          {(s.archivos.includes("notas.md") || s.archivos.includes("transcripcion.srt")) && (
            <div className="sep" />
          )}
          {s.archivos.includes("notas.md") && (
            <>
              <div className="exportar-etiqueta">Archivos generados</div>
              <a
                href={api.archivo(s.id, "notas.md")}
                download
                onClick={() => setAbierto(false)}
              >
                Notas IA (.md)
              </a>
            </>
          )}
          {["teams.vtt", "teams.docx"]
            .filter((a) => s.archivos.includes(a))
            .map((a) => (
              <a key={a} href={api.archivo(s.id, a)} download onClick={() => setAbierto(false)}>
                Original de Teams (.{a.split(".")[1]})
              </a>
            ))}
          {s.archivos.includes("transcripcion.srt") && (
            <a
              href={api.archivo(s.id, "transcripcion.srt")}
              download
              onClick={() => setAbierto(false)}
            >
              Subtítulos (.srt)
            </a>
          )}
        </div>
      )}
    </div>
  );
}

// ---- componente principal ----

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
          <ExportarMenu s={s} />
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
            {palabras(h)} palabras · "{ejemplo(h)}…"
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
