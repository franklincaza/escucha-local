// Contexto con la conexión y el cliente del agente.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { crearCliente, type Cliente, type Conexion } from "./api/cliente";
import { borrarConexion, guardarConexion, leerConexion } from "./almacen";

interface Ctx {
  cargando: boolean;
  conexion: Conexion | null;
  cliente: Cliente | null;
  conectar: (c: Conexion) => Promise<void>;
  desconectar: () => Promise<void>;
}

const Contexto = createContext<Ctx>(null as unknown as Ctx);
export const useAgente = () => useContext(Contexto);

export function ProveedorAgente({ children }: { children: ReactNode }) {
  const [cargando, setCargando] = useState(true);
  const [conexion, setConexion] = useState<Conexion | null>(null);

  useEffect(() => {
    leerConexion().then((c) => {
      setConexion(c);
      setCargando(false);
    });
  }, []);

  const valor = useMemo<Ctx>(
    () => ({
      cargando,
      conexion,
      cliente: conexion ? crearCliente(conexion) : null,
      conectar: async (c) => {
        await guardarConexion(c);
        setConexion(c);
      },
      desconectar: async () => {
        await borrarConexion();
        setConexion(null);
      },
    }),
    [cargando, conexion],
  );
  return <Contexto.Provider value={valor}>{children}</Contexto.Provider>;
}
