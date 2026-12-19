import { useState } from "react";
import { api, type EstadoBoveda } from "../api";
import { MarcoAcceso } from "./MarcoAcceso";
import { Proveedores } from "./Proveedores";

/** Pantalla inicial, como KeePass: confirmar la ubicación de la base y escribir la contraseña. */
export function Desbloqueo({ inicial, alAbrir }: { inicial: EstadoBoveda; alAbrir: () => void }) {
  const [crear, setCrear] = useState(!inicial.existe);
  const [ruta, setRuta] = useState(inicial.ruta);
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState("");
  const [ver, setVer] = useState(false);

  const hacer = async (tarea: () => Promise<void>) => {
    setOcupado(true);
    setError("");
    try {
      await tarea();
    } catch (ex) {
      setError((ex as Error).message);
    } finally {
      setOcupado(false);
    }
  };

  const enviar = (e: React.FormEvent) => {
    e.preventDefault();
    hacer(async () => {
      if (crear && clave !== repetida) throw new Error("Las dos contraseñas no coinciden.");
      await api.boveda.usar(crear ? "crear" : "abrir", ruta, clave);
      alAbrir();
    });
  };

  const examinar = () => hacer(async () => {
    const r = await api.boveda.elegir(crear ? "crear" : "abrir");
    if (r.ruta) setRuta(r.ruta);
  });

  return (
    <MarcoAcceso
      titulo={crear ? "Crea tu base de datos" : "Bienvenido de nuevo"}
      subtitulo={crear
        ? "Elige dónde guardarla y ponle una contraseña maestra. Sin ella no se graba nada."
        : "Desbloquea tu base para empezar a grabar y ver tus sesiones."}
    >
      <form className="acceso-form" onSubmit={enviar}>
        <label className="cfg-campo">
          Ubicación de la base de datos
          <span className="campo-accion">
            <input value={ruta} onChange={e => setRuta(e.target.value)} placeholder="D:\Respaldos\historial.escucha" />
            <button type="button" className="btn" disabled={ocupado} onClick={examinar}>Examinar…</button>
          </span>
        </label>

        <label className="cfg-campo">
          Contraseña maestra
          <span className="campo-accion">
            <input type={ver ? "text" : "password"} autoFocus value={clave} onChange={e => setClave(e.target.value)}
              autoComplete={crear ? "new-password" : "current-password"} />
            <button type="button" className="btn" aria-pressed={ver} onClick={() => setVer(!ver)}>
              {ver ? "Ocultar" : "Ver"}
            </button>
          </span>
          {crear && <small>Mínimo 8 caracteres. Si la olvidas, el historial no se puede recuperar.</small>}
        </label>
        {crear && (
          <label className="cfg-campo">
            Repetir contraseña
            <input type={ver ? "text" : "password"} value={repetida} autoComplete="new-password"
              onChange={e => setRepetida(e.target.value)} />
          </label>
        )}

        {error && <p className="banda error acceso-error" role="alert">{error}</p>}

        <button className="btn primario ancho" disabled={ocupado || !ruta || !clave}>
          {ocupado ? "Abriendo…" : crear ? "Crear y entrar" : "Desbloquear"}
        </button>
      </form>

      <Proveedores />

      <p className="acceso-cambio">
        {crear ? "¿Ya tienes una base?" : "¿Primera vez?"}{" "}
        <button type="button" className="enlace" disabled={ocupado}
          onClick={() => { setCrear(!crear); setError(""); setRepetida(""); }}>
          {crear ? "Abrirla" : "Crear una nueva"}
        </button>
      </p>
    </MarcoAcceso>
  );
}
