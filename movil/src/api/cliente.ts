// Cliente del agente local del PC (por Tailscale). Todas las peticiones llevan el token.
// Los errores se traducen a ErrorAgente con un motivo claro para mostrar al usuario.
import type { Chat, EstadoBoveda, ResumenChat, Sesion, SesionDetalle } from "./tipos";

export type TipoError = "red" | "token" | "acceso" | "bloqueada" | "no_encontrada" | "archivo" | "servidor";

export class ErrorAgente extends Error {
  constructor(public tipo: TipoError, mensaje: string, public estado = 0) {
    super(mensaje);
    this.name = "ErrorAgente";
  }
}

export interface Conexion {
  url: string;
  token: string;
}

export const normalizarUrl = (url: string) => {
  let u = url.trim().replace(/\/+$/, "");
  if (u && !/^https?:\/\//i.test(u)) u = `https://${u}`;
  return u;
};

const MENSAJES: Record<number, [TipoError, string]> = {
  401: ["token", "El token no es válido o falta. Revísalo en Conexión."],
  403: ["acceso", "El PC rechazó el acceso remoto (¿ESCUCHA_TOKEN definido en .env?)."],
  404: ["no_encontrada", "No se encontró lo pedido en el PC."],
  413: ["archivo", "El archivo es demasiado grande para el PC (máximo 2 GB)."],
  423: ["bloqueada", "La base de datos está bloqueada. Desbloquéala con tu contraseña."],
};

export function errorDeEstado(estado: number, cuerpo: { error?: string; detail?: string } | null): ErrorAgente {
  // 400 al importar: el agente explica el motivo (ffmpeg no encontrado, formato no válido...)
  if (estado === 400) return new ErrorAgente("archivo", cuerpo?.error || cuerpo?.detail || "El PC no pudo procesar la solicitud.", 400);
  const [tipo, base] = MENSAJES[estado] ?? ["servidor" as TipoError, `El PC respondió con error ${estado}.`];
  const extra = estado === 403 || estado === 401 ? "" : cuerpo?.error || cuerpo?.detail;
  return new ErrorAgente(tipo, extra && estado >= 500 ? `${base} ${extra}` : base, estado);
}

export function crearCliente(con: Conexion, f: typeof fetch = fetch) {
  const base = normalizarUrl(con.url);

  async function pedir<T>(ruta: string, init: RequestInit = {}): Promise<T> {
    let r: Response;
    try {
      r = await f(`${base}${ruta}`, {
        ...init,
        headers: {
          Authorization: `Bearer ${con.token}`,
          ...(init.body ? { "Content-Type": "application/json" } : {}),
        },
        cache: "no-store",
      });
    } catch (x) {
      // se muestra también el error técnico: sin él no se distingue Tailscale caído de un fallo del propio teléfono
      const detalle = x instanceof Error ? x.message : String(x);
      throw new ErrorAgente("red", `No se pudo conectar con el PC (${detalle}). ¿Tailscale está activo en los dos equipos?`);
    }
    if (!r.ok) throw errorDeEstado(r.status, await r.json().catch(() => null));
    return r.json() as Promise<T>;
  }
  const post = (cuerpo: unknown, method = "POST"): RequestInit => ({ method, body: JSON.stringify(cuerpo) });
  const id = encodeURIComponent;

  return {
    salud: () => pedir<{ ok: boolean }>("/api/salud"),
    sesiones: () => pedir<Sesion[]>("/api/sesiones"),
    sesion: (sid: string) => pedir<SesionDetalle>(`/api/sesiones/${id(sid)}`),
    chats: (sesion = "", q = "") => pedir<ResumenChat[]>(`/api/chats?${new URLSearchParams({ sesion, q })}`),
    chat: (cid: string) => pedir<Chat>(`/api/chats/${id(cid)}`),
    enviar: (texto: string, cid: string | null, sesion?: string) =>
      pedir<Chat>(cid ? `/api/chats/${id(cid)}` : "/api/chats", post({ texto, sesion })),
    boveda: {
      estado: () => pedir<EstadoBoveda>("/api/boveda"),
      // la contraseña viaja una vez y no se guarda en el teléfono
      abrir: (ruta: string, clave: string) => pedir<EstadoBoveda>("/api/boveda/abrir", post({ ruta, clave })),
    },
  };
}

export type Cliente = ReturnType<typeof crearCliente>;
