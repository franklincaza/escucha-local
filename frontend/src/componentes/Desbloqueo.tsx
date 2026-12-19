import { useState } from "react";
import { api, type EstadoBoveda } from "../api";
import { BotonTema, Logo } from "../tema";

/** Pantalla inicial, como KeePass: confirmar la ubicación de la base y escribir la contraseña. */
export function Desbloqueo({ inicial, alAbrir }: { inicial: EstadoBoveda; alAbrir: () => void }) {
  const [crear, setCrear] = useState(!inicial.existe);
  const [ruta, setRuta] = useState(inicial.ruta);
  const [clave, setClave] = useState("");
  const [repetida, setRepetida] = useState("");
  const [ocupado, setOcupado] = useState(false);
  const [error, setError] = useState("");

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
    <div className="cfg-pagina">
      <BotonTema className="btn tema-flotante" />
      <form className="cfg-sec" style={{ maxWidth: 560, width: "100%", justifySelf: "center" }} onSubmit={enviar}>
        <Logo className="logo-portada" alt="Escucha Local" />
        <h2>{crear ? "Crear tu base de datos" : "Desbloquear Escucha Local"}</h2>
        <p className="cfg-desc">
          {crear
            ? "Sin base de datos no se graba nada. Elige dónde guardarla y ponle una contraseña maestra."
            : "Confirma la ubicación y escribe tu contraseña. Hasta entonces no se graba ni se muestra nada."}
        </p>

        <label className="cfg-campo">
          Ubicación de la base de datos
          <input value={ruta} onChange={e => setRuta(e.target.value)} placeholder="D:\Respaldos\historial.escucha" />
        </label>
        <div className="cfg-disp-acciones" style={{ marginBottom: 12 }}>
          <button type="button" className="btn" disabled={ocupado} onClick={examinar}>Examinar…</button>
        </div>

        <label className="cfg-campo">
          Contraseña maestra
          <input type="password" autoFocus value={clave} onChange={e => setClave(e.target.value)} />
          {crear && <small>Mínimo 8 caracteres. Si la olvidas, el historial no se puede recuperar.</small>}
        </label>
        {crear && (
          <label className="cfg-campo">
            Repetir contraseña
            <input type="password" value={repetida} onChange={e => setRepetida(e.target.value)} />
          </label>
        )}

        <div className="cfg-pie">
          <button className="btn primario" disabled={ocupado || !ruta || !clave}>
            {ocupado ? "Abriendo…" : crear ? "Crear y entrar" : "Abrir"}
          </button>
          <button type="button" className="btn fantasma" disabled={ocupado}
            onClick={() => { setCrear(!crear); setError(""); setRepetida(""); }}>
            {crear ? "Ya tengo una base" : "Crear una nueva"}
          </button>
        </div>
        {error && <p className="error">{error}</p>}
      </form>
    </div>
  );
}
