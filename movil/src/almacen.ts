// Conexión guardada en el almacén seguro del teléfono (Keychain / Keystore). Solo URL y token.
import * as SecureStore from "expo-secure-store";
import type { Conexion } from "./api/cliente";

const CLAVE = "conexion";

export async function leerConexion(): Promise<Conexion | null> {
  const t = await SecureStore.getItemAsync(CLAVE);
  if (!t) return null;
  try {
    const c = JSON.parse(t);
    return c.url && c.token ? c : null;
  } catch {
    return null;
  }
}

export const guardarConexion = (c: Conexion) => SecureStore.setItemAsync(CLAVE, JSON.stringify(c));
export const borrarConexion = () => SecureStore.deleteItemAsync(CLAVE);
