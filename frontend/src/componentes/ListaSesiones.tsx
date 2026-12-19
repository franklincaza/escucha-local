import { useRef, useState } from "react";
import { api, reloj, type Sesion } from "../api";

const ETIQUETA: Record<string, string> = {
  grabado: "Sin procesar",
  pendiente: "Pendiente",
  "en cola": "En cola",
  procesando: "Procesando…",
  listo: "Listo",
  error: "Error",
};

interface Props {
  sesiones: Sesion[];
  seleccion: string | null;
  alElegir: (id: string) => void;
  alCambiar: () => void;
}

export function ListaSesiones({ sesiones, seleccion, alElegir, alCambiar }: Props) {
  const [filtro, setFiltro] = useState("");
  const [subiendo, setSubiendo] = useState(false);
  const archivo = useRef<HTMLInputElement>(null);

  const visibles = sesiones.filter((s) =>
    `${s.titulo} ${s.inicio_legible} ${s.modo} ${s.hablantes.join(" ")}`.toLowerCase().includes(filtro.toLowerCase()),
  );

  const importar = async (f: File) => {
    // una transcripción de Teams siempre es una reunión
    const esTeams = /\.(vtt|docx)$/i.test(f.name);
    const modo =
      !esTeams && window.confirm("¿Es una CLASE? (Aceptar = clase, Cancelar = reunión)") ? "clase" : "reunion";
    setSubiendo(true);
    try {
      const s = await api.importar(f, modo);
      alCambiar();
      alElegir(s.id);
    } catch (e) {
      alert("No se pudo importar: " + (e as Error).message);
    } finally {
      setSubiendo(false);
      if (archivo.current) archivo.current.value = "";
    }
  };

  return (
    <aside className="lista">
      <div className="lista-cabecera">
        <input placeholder="Buscar sesión, persona…" value={filtro} onChange={(e) => setFiltro(e.target.value)} />
        <button className="btn" disabled={subiendo} onClick={() => archivo.current?.click()} title="Importar grabación o transcripción de Teams (.vtt, .docx)">
          {subiendo ? "Subiendo…" : "＋ Importar"}
        </button>
        <input
          ref={archivo}
          type="file"
          hidden
          accept="audio/*,video/*,.mp4,.m4a,.mp3,.wav,.webm,.ogg,.mkv,.mov,.vtt,.docx"
          onChange={(e) => e.target.files?.[0] && importar(e.target.files[0])}
        />
      </div>

      {visibles.length === 0 && (
        <p className="vacio">{sesiones.length ? "Nada coincide." : "Aún no hay sesiones. Graba o importa una grabación o una transcripción de Teams."}</p>
      )}

      <ul>
        {visibles.map((s) => (
          <li key={s.id}>
            <button className={`item ${seleccion === s.id ? "sel" : ""}`} onClick={() => alElegir(s.id)}>
              <span className={`modo ${s.modo}`}>{s.modo === "clase" ? "Clase" : "Reunión"}</span>
              <span className="titulo">{s.titulo}</span>
              <span className="meta">
                {s.inicio_legible} · {reloj(s.duracion)}
                <span className={`estado e-${s.estado.replace(" ", "-")}`}>{ETIQUETA[s.estado] ?? s.estado}</span>
              </span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}
