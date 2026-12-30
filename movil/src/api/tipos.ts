// Tipos de la API del agente. Copia de las interfaces de frontend/src/api.ts (mantenerlas en sincronía).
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

export interface EstadoBoveda {
  ruta: string;
  existe: boolean;
  abierta: boolean;
  tam: number;
  ultimo: string;
  sesiones: { id: string; titulo: string; duracion: number; local: boolean }[];
  cuantas?: number;
}
