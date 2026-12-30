// Conexión guardada en el almacén seguro del teléfono (Keychain / Keystore). Solo URL y token.
// Si el módulo nativo no está disponible (web, o un Expo Go de otra versión que no trae
// expo-secure-store), la app NO se rompe: la conexión queda solo en memoria y se pide de nuevo al reabrir.
import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import type { Conexion } from "./api/cliente";

const CLAVE = "conexion";
let enMemoria: string | null = null;

const sesionWeb = (): Storage | null => {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
};

async function leer(): Promise<string | null> {
  if (Platform.OS === "web") return sesionWeb()?.getItem(CLAVE) ?? enMemoria;
  try {
    return (await SecureStore.getItemAsync(CLAVE)) ?? enMemoria;
  } catch {
    return enMemoria; // módulo nativo ausente
  }
}

export async function leerConexion(): Promise<Conexion | null> {
  try {
    const t = await leer();
    if (!t) return null;
    const c = JSON.parse(t);
    return c.url && c.token ? c : null;
  } catch {
    return null; // dato corrupto: se pide la conexión de nuevo
  }
}

export async function guardarConexion(c: Conexion): Promise<void> {
  const t = JSON.stringify(c);
  enMemoria = t;
  if (Platform.OS === "web") return void sesionWeb()?.setItem(CLAVE, t);
  try {
    await SecureStore.setItemAsync(CLAVE, t);
  } catch {
    /* queda en memoria */
  }
}

export async function borrarConexion(): Promise<void> {
  enMemoria = null;
  if (Platform.OS === "web") return void sesionWeb()?.removeItem(CLAVE);
  try {
    await SecureStore.deleteItemAsync(CLAVE);
  } catch {
    /* nada que borrar */
  }
}
