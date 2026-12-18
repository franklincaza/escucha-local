import { useEffect, useState } from "react";
import { agente, reloj, type EstadoAgente } from "../api";

const OPCIONES_RESCATE = [5, 10, 15, 30];

export function Grabadora({ alTerminar }: { alTerminar: (id: string) => void }) {
  const [est, setEst] = useState<EstadoAgente | null>(null);
  const [conectado, setConectado] = useState(true);
  const [minutos, setMinutos] = useState(30);
  const [ocupado, setOcupado] = useState(false);
  const [aviso, setAviso] = useState<string | null>(null);

  useEffect(() => {
    let vivo = true;
    const tick = () =>
      agente
        .estado()
        .then((e) => {
          if (!vivo) return;
          setEst(e);
          setConectado(true);
        })
        .catch(() => vivo && setConectado(false));
    tick();
    const id = setInterval(tick, 1000);
    return () => {
      vivo = false;
      clearInterval(id);
    };
  }, []);

  const accion = async (fn: () => Promise<{ ok: boolean; mensaje?: string; carpeta?: string }>) => {
    setOcupado(true);
    setAviso(null);
    try {
      const r = await fn();
      if (!r.ok) setAviso(r.mensaje || "No se pudo.");
      return r;
    } catch (e) {
      setAviso(String((e as Error).message));
    } finally {
      setOcupado(false);
    }
  };

  if (!conectado) {
    return (
      <section className="grabadora desconectada">
        <span className="punto apagado" />
        <div>
          <strong>Agente de grabación apagado</strong>
          <p>
            Abre <code>iniciar_agente.bat</code> en Windows. La captura de audio corre fuera de Docker
            porque Docker no puede ver tu micrófono ni tus parlantes.
          </p>
        </div>
      </section>
    );
  }
  if (!est) return <section className="grabadora">Conectando con el agente…</section>;

  const fuentesMal = Object.entries(est.fuentes).filter(([, v]) => v !== "ok");
  const buffer = Math.min(1, est.buffer_segundos / Math.max(1, est.buffer_max_segundos));
  const disponibleMin = Math.floor(est.buffer_segundos / 60);

  return (
    <section className={`grabadora ${est.grabando ? "activa" : ""}`}>
      <div className="estado-grab">
        <span className={`punto ${est.grabando ? "rojo" : "verde"}`} />
        <div>
          <strong>{est.grabando ? `Grabando · ${reloj(est.segundos)}` : "Escuchando en segundo plano"}</strong>
          <div className="buffer" title={`Búfer: ${disponibleMin} de ${est.buffer_max_segundos / 60} min`}>
            <div style={{ width: `${buffer * 100}%` }} />
          </div>
          <small>
            {est.grabando
              ? est.carpeta
              : `Puedes rescatar hasta ${disponibleMin} min hacia atrás · pantalla: ${est.pantalla}`}
          </small>
        </div>
      </div>

      <div className="controles">
        <div className="segmento" role="group" aria-label="Modo">
          {(["reunion", "clase"] as const).map((m) => (
            <button
              key={m}
              className={est.modo === m ? "on" : ""}
              onClick={() => agente.modo(m)}
              disabled={est.grabando}
            >
              {m === "reunion" ? "Reunión" : "Clase"}
            </button>
          ))}
        </div>

        {est.grabando ? (
          <button
            className="btn peligro"
            disabled={ocupado}
            onClick={async () => {
              const r = await accion(agente.detener);
              if (r?.ok && r.carpeta) alTerminar(r.carpeta);
            }}
          >
            ■ Detener y generar notas
          </button>
        ) : (
          <>
            <div className="rescate">
              <button className="btn primario" disabled={ocupado} onClick={() => accion(() => agente.iniciar(minutos))}>
                ⟲ Rescatar últimos
              </button>
              <select value={minutos} onChange={(e) => setMinutos(Number(e.target.value))} aria-label="Minutos">
                {OPCIONES_RESCATE.map((m) => (
                  <option key={m} value={m}>
                    {m} min
                  </option>
                ))}
              </select>
            </div>
            <button className="btn" disabled={ocupado} onClick={() => accion(() => agente.iniciar(0))}>
              ● Grabar desde ahora
            </button>
          </>
        )}
      </div>

      {(aviso || fuentesMal.length > 0) && (
        <div className="avisos">
          {aviso && <span>{aviso}</span>}
          {fuentesMal.map(([n, v]) => (
            <span key={n} title={v}>
              {n}: no disponible
            </span>
          ))}
        </div>
      )}
    </section>
  );
}
