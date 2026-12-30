import type { Segmento } from "./api/tipos";

export interface Turno {
  quien: string;
  ini: number;
  textos: string[];
}

// Junta los segmentos seguidos de la misma persona en un solo turno: se lee como un diálogo.
export function agruparTurnos(segmentos: Segmento[]): Turno[] {
  const turnos: Turno[] = [];
  for (const s of segmentos) {
    const texto = s.texto.trim();
    if (!texto) continue;
    const ultimo = turnos[turnos.length - 1];
    if (ultimo && ultimo.quien === s.quien) ultimo.textos.push(texto);
    else turnos.push({ quien: s.quien, ini: s.ini, textos: [texto] });
  }
  return turnos;
}
