import { ErrorAgente, crearCliente, normalizarUrl } from "../src/api/cliente";

const respuesta = (estado: number, cuerpo: unknown = {}) =>
  ({ ok: estado < 400, status: estado, json: async () => cuerpo }) as Response;

const con = { url: "mi-pc.tailnet.ts.net/", token: "tok" };

describe("normalizarUrl", () => {
  it("agrega https y quita la barra final", () => {
    expect(normalizarUrl(" mi-pc.ts.net/ ")).toBe("https://mi-pc.ts.net");
    expect(normalizarUrl("http://192.168.1.5:8765")).toBe("http://192.168.1.5:8765");
  });
});

describe("cliente", () => {
  it("envía el token Bearer y devuelve el JSON", async () => {
    const f = jest.fn().mockResolvedValue(respuesta(200, [{ id: "a" }]));
    const r = await crearCliente(con, f as unknown as typeof fetch).sesiones();
    expect(r).toEqual([{ id: "a" }]);
    expect(f.mock.calls[0][0]).toBe("https://mi-pc.tailnet.ts.net/api/sesiones");
    expect(f.mock.calls[0][1].headers.Authorization).toBe("Bearer tok");
  });

  it.each([
    [401, "token"],
    [403, "acceso"],
    [404, "no_encontrada"],
    [423, "bloqueada"],
    [500, "servidor"],
  ])("traduce el %i a %s", async (estado, tipo) => {
    const f = jest.fn().mockResolvedValue(respuesta(estado, { error: "x" }));
    await expect(crearCliente(con, f as unknown as typeof fetch).sesiones()).rejects.toMatchObject({ tipo, estado });
  });

  it("sin conexión explica Tailscale", async () => {
    const f = jest.fn().mockRejectedValue(new TypeError("Network request failed"));
    const p = crearCliente(con, f as unknown as typeof fetch).salud();
    await expect(p).rejects.toBeInstanceOf(ErrorAgente);
    await expect(p).rejects.toMatchObject({ tipo: "red", message: expect.stringContaining("Network request failed") });
    await expect(p).rejects.toMatchObject({ message: expect.stringContaining("Tailscale") });
  });

  it("el error sin cuerpo JSON sigue siendo claro", async () => {
    const f = jest.fn().mockResolvedValue({ ok: false, status: 502, json: async () => { throw new Error("no json"); } });
    await expect(crearCliente(con, f as unknown as typeof fetch).sesiones()).rejects.toMatchObject({ tipo: "servidor" });
  });

  it("el chat envía el texto y la sesión; la bóveda manda la clave por POST", async () => {
    const f = jest.fn().mockResolvedValue(respuesta(200, {}));
    const c = crearCliente(con, f as unknown as typeof fetch);
    await c.enviar("hola", null, "s1");
    await c.enviar("otra", "c9");
    await c.boveda.abrir("/r.escucha", "clave");
    expect(f.mock.calls[0][0]).toMatch(/\/api\/chats$/);
    expect(JSON.parse(f.mock.calls[0][1].body)).toEqual({ texto: "hola", sesion: "s1" });
    expect(f.mock.calls[1][0]).toMatch(/\/api\/chats\/c9$/);
    expect(f.mock.calls[2][0]).toMatch(/\/api\/boveda\/abrir$/);
    expect(JSON.parse(f.mock.calls[2][1].body).clave).toBe("clave");
  });
});
