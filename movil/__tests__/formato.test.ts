import { conCasillas } from "../src/markdown";
import { agruparTurnos } from "../src/transcripcion";
import { nombreGrabacion } from "../src/grabacion";

jest.mock("expo-audio", () => ({ RecordingPresets: { HIGH_QUALITY: { extension: ".m4a" } } }));

describe("agruparTurnos", () => {
  it("junta los segmentos seguidos de la misma persona y salta los vacíos", () => {
    const t = agruparTurnos([
      { ini: 1, fin: 2, quien: "Jefe", texto: " Hola " },
      { ini: 2, fin: 3, quien: "Jefe", texto: "tarea para el lunes" },
      { ini: 3, fin: 4, quien: "Yo", texto: "   " },
      { ini: 5, fin: 6, quien: "Yo", texto: "Listo" },
      { ini: 7, fin: 8, quien: "Jefe", texto: "Gracias" },
    ]);
    expect(t).toEqual([
      { quien: "Jefe", ini: 1, textos: ["Hola", "tarea para el lunes"] },
      { quien: "Yo", ini: 5, textos: ["Listo"] },
      { quien: "Jefe", ini: 7, textos: ["Gracias"] },
    ]);
  });
});

describe("conCasillas", () => {
  it("convierte las tareas de Markdown en casillas", () => {
    expect(conCasillas("- [ ] enviar informe\n  * [x] llamar\n- normal")).toBe("- ☐ enviar informe\n  * ☑ llamar\n- normal");
  });
});

describe("nombreGrabacion", () => {
  it("usa fecha y hora", () => {
    expect(nombreGrabacion(new Date(2026, 11, 30, 9, 5))).toBe("grabacion-2026-12-30_0905.m4a");
  });
});
