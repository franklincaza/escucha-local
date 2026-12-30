// Envío de un archivo al PC y seguimiento de su sesión (lo usan Importar y la Grabadora).
import { useCallback, useEffect, useRef, useState } from "react";
import { subirArchivo, type Archivo, type Modo } from "./api/subida";
import type { Sesion } from "./api/tipos";
import { useAgente } from "./sesion";

export const TEXTO_ESTADO: Record<string, string> = {
  grabado: "Recibido", pendiente: "En cola en el PC", "en cola": "En cola en el PC",
  procesando: "Transcribiendo y sacando notas…", listo: "Listo", error: "Falló el procesamiento",
};

export function useEnvio() {
  const { conexion, cliente } = useAgente();
  const [progreso, setProgreso] = useState(0);
  const [subiendo, setSubiendo] = useState(false);
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const vivo = useRef(true);
  useEffect(() => () => void (vivo.current = false), []);

  // tras subir, se sigue el estado de la sesión hasta que termine
  useEffect(() => {
    if (!sesion || !cliente || sesion.estado === "listo" || sesion.estado === "error") return;
    const t = setInterval(async () => {
      try {
        const s = await cliente.sesion(sesion.id);
        if (vivo.current) setSesion(s);
      } catch {
        /* se reintenta en el siguiente ciclo */
      }
    }, 3000);
    return () => clearInterval(t);
  }, [sesion, cliente]);

  const enviar = useCallback(
    async (archivo: Archivo, modo: Modo) => {
      if (!conexion) return;
      setError(null);
      setSubiendo(true);
      try {
        setSesion(await subirArchivo(conexion, archivo, modo, { onProgreso: setProgreso }));
      } catch (x) {
        setError(x as Error);
      } finally {
        setSubiendo(false);
      }
    },
    [conexion],
  );

  const reiniciar = useCallback(() => {
    setSesion(null);
    setError(null);
    setProgreso(0);
  }, []);

  return { progreso, subiendo, sesion, error, enviar, reiniciar };
}
