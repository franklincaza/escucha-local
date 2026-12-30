// Subida de un audio/video del teléfono al agente (POST /api/importar, multipart), con progreso y reintentos.
// Se usa XMLHttpRequest porque fetch no informa del avance de la subida.
import { ErrorAgente, errorDeEstado, normalizarUrl, type Conexion } from "./cliente";
import type { Sesion } from "./tipos";

export const MAXIMO_BYTES = 2 * 1024 ** 3; // igual que MAXIMO_IMPORTAR del agente
export type Modo = "reunion" | "clase";

export interface Archivo {
  uri: string;
  name: string;
  mimeType?: string | null;
  size?: number | null;
}

export interface Opciones {
  onProgreso?: (fraccion: number) => void;
  reintentos?: number; // solo ante fallos de red; los errores del agente no se reintentan
  nuevoXhr?: () => XMLHttpRequest;
  espera?: (ms: number) => Promise<void>;
}

export function validarArchivo(a: Archivo): void {
  if (a.size != null && a.size > MAXIMO_BYTES) throw errorDeEstado(413, null);
  if (a.size === 0) throw new ErrorAgente("archivo", "El archivo está vacío.");
}

function unIntento(con: Conexion, a: Archivo, modo: Modo, op: Opciones): Promise<Sesion> {
  return new Promise((ok, falla) => {
    const xhr = op.nuevoXhr ? op.nuevoXhr() : new XMLHttpRequest();
    const red = () => falla(new ErrorAgente("red", "Se cortó la conexión con el PC al subir el archivo."));
    xhr.open("POST", `${normalizarUrl(con.url)}/api/importar`);
    xhr.setRequestHeader("Authorization", `Bearer ${con.token}`);
    xhr.upload.onprogress = (e) => e.lengthComputable && op.onProgreso?.(e.loaded / e.total);
    xhr.onerror = red;
    xhr.ontimeout = red;
    xhr.onload = () => {
      let cuerpo: any = null;
      try {
        cuerpo = JSON.parse(xhr.responseText);
      } catch {
        /* sin cuerpo JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300 && cuerpo) {
        op.onProgreso?.(1);
        ok(cuerpo as Sesion);
      } else falla(errorDeEstado(xhr.status, cuerpo));
    };
    const datos = new FormData();
    // en React Native un archivo se adjunta como { uri, name, type }
    datos.append("archivo", { uri: a.uri, name: a.name, type: a.mimeType || "application/octet-stream" } as any);
    datos.append("modo", modo);
    xhr.send(datos);
  });
}

export async function subirArchivo(con: Conexion, a: Archivo, modo: Modo, op: Opciones = {}): Promise<Sesion> {
  validarArchivo(a);
  const espera = op.espera ?? ((ms) => new Promise<void>((r) => setTimeout(r, ms)));
  const max = op.reintentos ?? 2;
  for (let n = 0; ; n++) {
    try {
      return await unIntento(con, a, modo, op);
    } catch (x) {
      const reintentable = x instanceof ErrorAgente && x.tipo === "red";
      if (!reintentable || n >= max) throw x;
      op.onProgreso?.(0);
      await espera(1000 * (n + 1));
    }
  }
}
