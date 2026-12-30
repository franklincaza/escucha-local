import { ErrorAgente } from "../src/api/cliente";
import { MAXIMO_BYTES, subirArchivo, validarArchivo } from "../src/api/subida";

const con = { url: "pc.ts.net", token: "tok" };
const audio = { uri: "file:///a.m4a", name: "a.m4a", mimeType: "audio/mp4", size: 1000 };

// XHR falso: guarda lo enviado y responde según el guion
function xhrFalso(guion: { estado?: number; cuerpo?: unknown; error?: boolean; progreso?: [number, number] }) {
  const x: any = {
    cabeceras: {} as Record<string, string>,
    upload: {} as any,
    open: jest.fn(),
    setRequestHeader(k: string, v: string) {
      x.cabeceras[k] = v;
    },
    send: jest.fn((datos: FormData) => {
      x.datos = datos;
      setTimeout(() => {
        if (guion.progreso) x.upload.onprogress({ lengthComputable: true, loaded: guion.progreso[0], total: guion.progreso[1] });
        if (guion.error) return x.onerror();
        x.status = guion.estado ?? 200;
        x.responseText = typeof guion.cuerpo === "string" ? guion.cuerpo : JSON.stringify(guion.cuerpo ?? {});
        x.onload();
      }, 0);
    }),
  };
  return x as XMLHttpRequest & Record<string, any>;
}
const sinEspera = async () => {};

describe("validarArchivo", () => {
  it("rechaza vacío y demasiado grande", () => {
    expect(() => validarArchivo({ ...audio, size: MAXIMO_BYTES + 1 })).toThrow(/demasiado grande/);
    expect(() => validarArchivo({ ...audio, size: 0 })).toThrow(/vacío/);
    expect(() => validarArchivo({ ...audio, size: null })).not.toThrow();
  });
});

describe("subirArchivo", () => {
  afterEach(() => jest.restoreAllMocks());

  it("envía token, archivo y modo, informa el progreso y devuelve la sesión", async () => {
    const agregados: [string, unknown][] = [];
    jest.spyOn(FormData.prototype, "append").mockImplementation((k: string, v: any) => void agregados.push([k, v]));
    const x = xhrFalso({ cuerpo: { id: "s1", estado: "pendiente" }, progreso: [50, 100] });
    const avance: number[] = [];
    const s = await subirArchivo(con, audio, "reunion", { nuevoXhr: () => x, onProgreso: (f) => avance.push(f) });
    expect(s).toMatchObject({ id: "s1", estado: "pendiente" });
    expect(x.open).toHaveBeenCalledWith("POST", "https://pc.ts.net/api/importar");
    expect(x.cabeceras.Authorization).toBe("Bearer tok");
    expect(avance).toEqual([0.5, 1]);
    expect(agregados.find((p) => p[0] === "modo")![1]).toBe("reunion");
    expect(agregados.find((p) => p[0] === "archivo")![1]).toMatchObject({ name: "a.m4a", type: "audio/mp4" });
  });

  it.each([
    [400, { error: "ffmpeg no encontrado" }, "archivo", /ffmpeg/],
    [413, { error: "grande" }, "archivo", /demasiado grande/],
    [401, {}, "token", /token/],
    [423, {}, "bloqueada", /bloqueada/],
  ])("el %i del agente se explica y no se reintenta", async (estado, cuerpo, tipo, texto) => {
    const nuevoXhr = jest.fn(() => xhrFalso({ estado, cuerpo }));
    await expect(subirArchivo(con, audio, "clase", { nuevoXhr, espera: sinEspera })).rejects.toMatchObject({ tipo, message: expect.stringMatching(texto) });
    expect(nuevoXhr).toHaveBeenCalledTimes(1);
  });

  it("reintenta si se corta la red y termina bien", async () => {
    const guion = [xhrFalso({ error: true }), xhrFalso({ error: true }), xhrFalso({ cuerpo: { id: "s2" } })];
    const nuevoXhr = jest.fn(() => guion.shift()!);
    const s = await subirArchivo(con, audio, "clase", { nuevoXhr, espera: sinEspera });
    expect(s.id).toBe("s2");
    expect(nuevoXhr).toHaveBeenCalledTimes(3);
  });

  it("se rinde tras agotar los reintentos", async () => {
    const nuevoXhr = jest.fn(() => xhrFalso({ error: true }));
    const p = subirArchivo(con, audio, "clase", { nuevoXhr, espera: sinEspera, reintentos: 1 });
    await expect(p).rejects.toBeInstanceOf(ErrorAgente);
    await expect(p).rejects.toMatchObject({ tipo: "red" });
    expect(nuevoXhr).toHaveBeenCalledTimes(2); // 1 intento + 1 reintento
  });

  it("una respuesta 200 sin JSON es un error, no una sesión", async () => {
    const x = xhrFalso({ estado: 200, cuerpo: "no es json" });
    await expect(subirArchivo(con, audio, "clase", { nuevoXhr: () => x })).rejects.toBeInstanceOf(ErrorAgente);
  });

  it("no sube un archivo que ya sabe que es demasiado grande", async () => {
    const nuevoXhr = jest.fn();
    await expect(subirArchivo(con, { ...audio, size: MAXIMO_BYTES + 1 }, "clase", { nuevoXhr })).rejects.toMatchObject({ tipo: "archivo" });
    expect(nuevoXhr).not.toHaveBeenCalled();
  });
});
