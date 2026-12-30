import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import { borrarConexion, guardarConexion, leerConexion } from "../src/almacen";

jest.mock("expo-secure-store", () => ({
  getItemAsync: jest.fn(),
  setItemAsync: jest.fn(),
  deleteItemAsync: jest.fn(),
}));

const c = { url: "https://pc.ts.net", token: "t" };
const ss = SecureStore as jest.Mocked<typeof SecureStore>;

describe("almacén en el teléfono", () => {
  beforeEach(() => {
    Platform.OS = "android";
    jest.resetAllMocks();
  });

  it("guarda y lee con SecureStore", async () => {
    await borrarConexion();
    await guardarConexion(c);
    expect(ss.setItemAsync).toHaveBeenCalledWith("conexion", JSON.stringify(c));
    ss.getItemAsync.mockResolvedValue(JSON.stringify(c));
    expect(await leerConexion()).toEqual(c);
    await borrarConexion();
    expect(ss.deleteItemAsync).toHaveBeenCalledWith("conexion");
  });

  it("devuelve null si no hay nada, está corrupto o el almacén falla", async () => {
    await borrarConexion();
    ss.getItemAsync.mockResolvedValueOnce(null);
    expect(await leerConexion()).toBeNull();
    ss.getItemAsync.mockResolvedValueOnce("{no json");
    expect(await leerConexion()).toBeNull();
    ss.getItemAsync.mockResolvedValueOnce(JSON.stringify({ url: "x" }));
    expect(await leerConexion()).toBeNull();
    ss.getItemAsync.mockRejectedValueOnce(new Error("getValueWithKeyAsync is not a function"));
    expect(await leerConexion()).toBeNull();
  });

  it("si el módulo nativo falla, la app sigue con la conexión en memoria", async () => {
    const roto = new Error("getValueWithKeyAsync is not a function");
    ss.setItemAsync.mockRejectedValue(roto);
    ss.getItemAsync.mockRejectedValue(roto);
    ss.deleteItemAsync.mockRejectedValue(roto);
    await guardarConexion(c);
    expect(await leerConexion()).toEqual(c);
    await borrarConexion();
    expect(await leerConexion()).toBeNull();
  });

  it("en web no toca SecureStore y usa sessionStorage", async () => {
    Platform.OS = "web";
    const datos: Record<string, string> = {};
    (global as any).sessionStorage = {
      getItem: (k: string) => datos[k] ?? null,
      setItem: (k: string, v: string) => (datos[k] = v),
      removeItem: (k: string) => delete datos[k],
    };
    await guardarConexion(c);
    expect(await leerConexion()).toEqual(c);
    await borrarConexion();
    expect(await leerConexion()).toBeNull();
    expect(ss.getItemAsync).not.toHaveBeenCalled();
    expect(ss.setItemAsync).not.toHaveBeenCalled();
    delete (global as any).sessionStorage;
  });
});
