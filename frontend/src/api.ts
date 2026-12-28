// Dos orígenes de datos:
//  - backend (Docker) en /api        -> sesiones, notas, transcripciones
//  - agente (Windows) en 127.0.0.1   -> grabar / rescatar / detener

export type Estado = "grabado" | "pendiente" | "en cola" | "procesando" | "listo" | "error";

export interface Segmento {
  ini: number;
  fin: number;
  texto: string;
  quien: string;
}

export interface Sesion {
  id: string;
  titulo: string;
  modo: "reunion" | "clase";
  inicio: number | null;
  inicio_legible: string;
  duracion: number;
  estado: Estado;
  error?: string | null;
  diarizacion?: { ok: boolean; motivo: string; n_hablantes: number } | null;
  archivos: string[];
  hablantes: string[];
}

export interface SesionDetalle extends Sesion {
  notas: string | null;
  segmentos: Segmento[];
}

export interface MensajeChat {
  rol: "user" | "assistant";
  texto: string;
  t: number;
}

export interface ResumenChat {
  id: string;
  titulo: string;
  sesion: string | null;
  creado: number;
  actualizado: number;
  n: number;
}

export interface Chat extends Omit<ResumenChat, "n"> {
  mensajes: MensajeChat[];
}

export interface ConfigData {
  ia: { proveedor: string; base_url: string; api_key_env: string; modelo: string; max_caracteres_por_bloque: number; llave_guardada?: boolean };
  transcripcion: { motor: string; modelo_local: string; dispositivo: string };
  general: { idioma: string; minutos_buffer: number; modo_por_defecto: string };
  audio: { microfono: string; parlantes: string; quitar_eco: boolean; grabar_microfono: boolean; grabar_sistema: boolean };
}

export interface BorradorIA {
  proveedor: string;
  base_url: string;
  api_key_env: string;
  modelo: string;
  llave?: string; // solo para probar sin guardar
}

export interface ResultadoIA {
  ok: boolean;
  mensaje: string;
  modelo: string;
  ms: number;
}

export interface EstadoBoveda {
  ruta: string;
  existe: boolean;
  abierta: boolean;
  tam: number;
  ultimo: string;
  sesiones: { id: string; titulo: string; duracion: number; local: boolean }[];
  cuantas?: number;
}

export interface ListaDispositivos {
  micros: string[];
  salidas: string[];
  loopbacks: string[];
  default_mic: string;
  default_salida: string;
  error?: string;
}

export interface ResultadoPrueba {
  ok: boolean;
  nivel: number;
  rms?: number;
  mensaje: string;
}

export interface EstadoAgente {
  grabando: boolean;
  modo: "reunion" | "clase";
  carpeta: string | null;
  segundos: number;
  buffer_segundos: number;
  buffer_max_segundos: number;
  fuentes: Record<string, string>;
  pantalla: string;
  ultima: { carpeta: string; fin: number } | null;
}

async function json<T>(r: Response): Promise<T> {
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const b = await r.json();
      msg = b.detail || b.mensaje || msg;
    } catch {
      /* sin cuerpo */
    }
    throw new Error(msg);
  }
  return r.json() as Promise<T>;
}

// el agente responde los errores en "error" (el backend usa "detail")
async function jsonError<T>(r: Response): Promise<T> {
  if (!r.ok) {
    const b = await r.json().catch(() => null);
    throw new Error(b?.error || `${r.status} ${r.statusText}`);
  }
  return r.json() as Promise<T>;
}

const jsonPost = (body: unknown, method = "POST"): RequestInit => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

// ---------------- backend ----------------
export const api = {
  sesiones: () => fetch("/api/sesiones").then(json<Sesion[]>),
  sesion: (id: string) => fetch(`/api/sesiones/${encodeURIComponent(id)}`).then(json<SesionDetalle>),
  procesar: (id: string) =>
    fetch(`/api/sesiones/${encodeURIComponent(id)}/procesar`, { method: "POST" }).then(json),
  renombrar: (id: string, cambios: Record<string, string>) =>
    fetch(`/api/sesiones/${encodeURIComponent(id)}/renombrar`, jsonPost(cambios)).then(json),
  editar: (id: string, datos: Partial<Pick<Sesion, "titulo" | "modo">>) =>
    fetch(`/api/sesiones/${encodeURIComponent(id)}`, jsonPost(datos, "PATCH")).then(json<Sesion>),
  borrar: (id: string) =>
    fetch(`/api/sesiones/${encodeURIComponent(id)}?confirmar=true`, { method: "DELETE" }).then(json),
  importar: (archivo: File, modo: string) => {
    const fd = new FormData();
    fd.append("archivo", archivo);
    fd.append("modo", modo);
    return fetch("/api/importar", { method: "POST", body: fd }).then(json<Sesion>);
  },
  chats: {
    listar: (sesion?: string, q = "") =>
      fetch(`/api/chats?${new URLSearchParams({ sesion: sesion ?? "", q })}`).then(jsonError<ResumenChat[]>),
    leer: (id: string) => fetch(`/api/chats/${id}`).then(jsonError<Chat>),
    enviar: (texto: string, id: string | null, sesion?: string) =>
      fetch(id ? `/api/chats/${id}` : "/api/chats", jsonPost({ texto, sesion })).then(jsonError<Chat>),
    renombrar: (id: string, titulo: string) =>
      fetch(`/api/chats/${id}`, jsonPost({ titulo }, "PATCH")).then(jsonError<Chat>),
    borrar: (id: string) => fetch(`/api/chats/${id}`, { method: "DELETE" }).then(jsonError<{ ok: boolean }>),
  },
  archivo: (id: string, nombre: string) =>
    `/api/sesiones/${encodeURIComponent(id)}/archivos/${encodeURIComponent(nombre)}`,
  leerConfig: () => fetch("/api/config").then(json<ConfigData>),
  guardarConfig: (cambios: Record<string, Record<string, unknown>>) =>
    fetch("/api/config", jsonPost(cambios)).then(json<{ ok: boolean }>),
  ia: {
    guardarLlave: (nombre: string, llave: string) =>
      fetch("/api/ia/llave", jsonPost({ nombre, llave })).then(jsonError<{ ok: boolean; llave_guardada: boolean }>),
    modelos: (b: BorradorIA) =>
      fetch("/api/ia/modelos", jsonPost(b)).then(jsonError<{ ok: boolean; modelos: string[]; mensaje?: string }>),
    probar: (b: BorradorIA) => fetch("/api/ia/probar", jsonPost(b)).then(jsonError<ResultadoIA>),
  },
  boveda: {
    estado: () => fetch("/api/boveda").then(json<EstadoBoveda>),
    bloqueo: () => fetch("/api/boveda/bloqueo").then(json<EstadoBoveda>),
    usar: (accion: "crear" | "abrir", ruta: string, clave: string) =>
      fetch(`/api/boveda/${accion}`, jsonPost({ ruta, clave })).then(jsonError<EstadoBoveda>),
    accion: (accion: "guardar" | "restaurar" | "cerrar") =>
      fetch(`/api/boveda/${accion}`, jsonPost({})).then(jsonError<EstadoBoveda>),
    elegir: (modo: "crear" | "abrir") =>
      fetch("/api/boveda/elegir", jsonPost({ modo })).then(jsonError<{ ruta: string }>),
    importar: (archivo: File, clave: string) =>
      fetch("/api/boveda/importar", {
        method: "POST",
        headers: { "Content-Type": "application/octet-stream", "X-Clave": encodeURIComponent(clave) },
        body: archivo,
      }).then(jsonError<{ cuantas: number }>),
  },
  salud: () => fetch("/api/salud").then(json<{ ok: boolean; cola: number }>),
  dispositivos: () => fetch("/api/dispositivos").then(json<ListaDispositivos>),
  probarDispositivo: (tipo: "microfono" | "salida", nombre: string, segundos = 3) =>
    fetch("/api/dispositivos/probar", jsonPost({ tipo, nombre, segundos }))
      .then(json<ResultadoPrueba>),
};

// ---------------- agente (Windows) ----------------
const PUERTO_AGENTE = Number(localStorage.getItem("puertoAgente") || 8765);
// Si la página la sirve el propio agente (puerto del agente o HTTPS por Tailscale), se usa el mismo
// origen: en el teléfono "127.0.0.1" sería el teléfono. En desarrollo/Docker se apunta al agente local.
const AGENTE =
  location.protocol === "https:" || location.port === String(PUERTO_AGENTE)
    ? ""
    : `http://127.0.0.1:${PUERTO_AGENTE}`;

export const agente = {
  estado: () => fetch(`${AGENTE}/estado`).then(json<EstadoAgente>),
  iniciar: (minutos_atras = 0) =>
    fetch(`${AGENTE}/iniciar`, jsonPost({ minutos_atras })).then(json<{ ok: boolean; mensaje?: string }>),
  detener: () => fetch(`${AGENTE}/detener`, jsonPost({})).then(json<{ ok: boolean; mensaje?: string }>),
  modo: (modo: string) => fetch(`${AGENTE}/modo`, jsonPost({ modo })).then(json),
};

export const reloj = (s: number) => {
  s = Math.max(0, Math.floor(s));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${String(m).padStart(2, "0")}:${ss}` : `${String(m).padStart(2, "0")}:${ss}`;
};
