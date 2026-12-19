import { useEffect, useState } from "react";
import { api, reloj, type EstadoBoveda } from "../api";

const tamano = (b: number) => (b > 1e9 ? `${(b / 1e9).toFixed(2)} GB` : `${(b / 1e6).toFixed(1)} MB`);

export function Boveda() {
  const [est, setEst] = useState<EstadoBoveda | null>(null);
  const [disponible, setDisponible] = useState(true);
  const [ruta, setRuta] = useState("");
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const [claveImportar, setClaveImportar] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [msg, setMsg] = useState<{ texto: string; error?: boolean } | null>(null);

  useEffect(() => {
    api.boveda.estado()
      .then(e => { setEst(e); setRuta(e.ruta); })
      .catch(() => setDisponible(false));
  }, []);

  const hacer = async (tarea: () => Promise<string | void>) => {
    setOcupado(true);
    setMsg(null);
    try {
      const texto = await tarea();
      const e = await api.boveda.estado();
      setEst(e);
      if (texto) setMsg({ texto });
    } catch (ex) {
      setMsg({ texto: (ex as Error).message, error: true });
    } finally {
      setOcupado(false);
    }
  };

  const usar = (accion: "crear" | "abrir") => hacer(async () => {
    if (accion === "crear" && clave !== repetida) throw new Error("Las dos contraseñas no coinciden.");
    const e = await api.boveda.usar(accion, ruta, clave);
    setRuta(e.ruta);
    setClave("");
    setRepetida("");
    return accion === "crear" ? "Base creada. Guarda la contraseña: no se puede recuperar." : "Base abierta.";
  });

  const examinar = (modo: "crear" | "abrir") => hacer(async () => {
    const r = await api.boveda.elegir(modo);
    if (r.ruta) setRuta(r.ruta);
  });

  const importar = (archivo: File) => hacer(async () => {
    if (!claveImportar) throw new Error("Escribe primero la contraseña de la base que vas a importar.");
    const r = await api.boveda.importar(archivo, claveImportar);
    setClaveImportar("");
    return `${r.cuantas} conversación(es) importada(s). Las que ya tenías no se tocaron.`;
  });

  if (!disponible) {
    return (
      <div className="cfg-sec">
        <h2>Base de datos</h2>
        <p className="cfg-desc">Disponible solo en la interfaz del agente (http://127.0.0.1:8765).</p>
      </div>
    );
  }
  if (!est) return null;
  const faltan = est.sesiones.filter(s => !s.local).length;

  return (
    <div className="cfg-sec">
      <h2>Base de datos (historial portátil)</h2>
      <p className="cfg-desc">
        Un solo archivo cifrado con tus conversaciones, audio y video. Cópialo a otra máquina, ábrelo con tu
        contraseña y restaura. La carpeta <code>grabaciones/</code> de este PC sigue sin cifrar.
      </p>

      {est.abierta ? (
        <>
          <p className="ayuda">
            <strong>Abierta:</strong> {est.ruta} · {tamano(est.tam)} · {est.sesiones.length} conversación(es)
            {est.ultimo && ` · ${est.ultimo}`}
          </p>
          <p className="ayuda">Las conversaciones nuevas se guardan solas cada minuto mientras esté abierta.</p>
          <div className="cfg-disp-acciones">
            <button className="btn primario" disabled={ocupado} onClick={() => hacer(async () => {
              const r = await api.boveda.accion("guardar");
              return `${r.cuantas} conversación(es) nuevas o modificadas guardadas.`;
            })}>Guardar ahora</button>
            <button className="btn" disabled={ocupado || !faltan} onClick={() => hacer(async () => {
              const r = await api.boveda.accion("restaurar");
              return `${r.cuantas} conversación(es) restauradas en este PC.`;
            })}>Restaurar en este PC ({faltan})</button>
            <a className="btn" href="/api/boveda/descargar" download>Descargar copia</a>
            <button className="btn" disabled={ocupado} onClick={() => hacer(async () => {
              await api.boveda.accion("cerrar");
            })}>Cerrar</button>
          </div>
          {est.sesiones.length > 0 && (
            <div className="cfg-disp-lista">
              {est.sesiones.map(s => (
                <div key={s.id} className="cfg-disp-item">
                  <span className="cfg-disp-nombre">{s.titulo.replace(/_/g, " ")} · {reloj(s.duracion || 0)}</span>
                  {!s.local && <span className="cfg-disp-tag">no está en este PC</span>}
                </div>
              ))}
            </div>
          )}
        </>
      ) : (
        <>
          <label className="cfg-campo">
            Ubicación del archivo
            <input value={ruta} onChange={e => setRuta(e.target.value)} placeholder="D:\Respaldos\historial.escucha" />
          </label>
          <div className="cfg-disp-acciones">
            <button className="btn" disabled={ocupado} onClick={() => examinar("abrir")}>Buscar existente…</button>
            <button className="btn" disabled={ocupado} onClick={() => examinar("crear")}>Elegir dónde crearla…</button>
          </div>
          <div className="cfg-fila">
            <label className="cfg-campo">
              Contraseña maestra
              <input type="password" value={clave} onChange={e => setClave(e.target.value)} />
              <small>Mínimo 8 caracteres. Si la olvidas, el historial no se puede recuperar.</small>
            </label>
            <label className="cfg-campo">
              Repetir (solo para crear)
              <input type="password" value={repetida} onChange={e => setRepetida(e.target.value)} />
            </label>
          </div>
          <div className="cfg-disp-acciones">
            <button className="btn primario" disabled={ocupado || !ruta || !clave} onClick={() => usar("abrir")}>Abrir</button>
            <button className="btn" disabled={ocupado || !ruta || !clave} onClick={() => usar("crear")}>Crear nueva</button>
          </div>
        </>
      )}

      <h3>Importar desde otro archivo</h3>
      <label className="cfg-campo">
        Contraseña de ese archivo
        <input type="password" value={claveImportar} onChange={e => setClaveImportar(e.target.value)} />
      </label>
      <input type="file" accept=".escucha" disabled={ocupado} onChange={e => {
        const f = e.target.files?.[0];
        e.target.value = "";
        if (f) importar(f);
      }} />

      {ocupado && <p className="ayuda">Trabajando… con video puede tardar.</p>}
      {msg && <p className={msg.error ? "error" : "cfg-ok"}>{msg.texto}</p>}
    </div>
  );
}
