import { useCallback, useEffect, useState } from "react";
import { FlatList, RefreshControl, TouchableOpacity, View } from "react-native";
import { Redirect, router } from "expo-router";
import type { Sesion } from "@/api/tipos";
import { useAgente } from "@/sesion";
import { Boton, Falla, Texto, color, e, reloj } from "@/ui";

export default function Lista() {
  const { cargando, cliente } = useAgente();
  const [sesiones, setSesiones] = useState<Sesion[]>([]);
  const [error, setError] = useState<Error | null>(null);
  const [recargando, setRecargando] = useState(false);

  const cargar = useCallback(async () => {
    if (!cliente) return;
    setRecargando(true);
    try {
      setSesiones(await cliente.sesiones());
      setError(null);
    } catch (x) {
      setError(x as Error);
    } finally {
      setRecargando(false);
    }
  }, [cliente]);

  useEffect(() => {
    cargar();
  }, [cargar]);

  if (cargando) return null;
  if (!cliente) return <Redirect href="/conexion" />;

  return (
    <View style={e.pantalla}>
      {error && <Falla error={error} onDesbloquear={() => router.push("/desbloqueo")} onReintentar={cargar} />}
      <FlatList
        data={sesiones}
        keyExtractor={(s) => s.id}
        refreshControl={<RefreshControl refreshing={recargando} onRefresh={cargar} tintColor={color.acento} />}
        ItemSeparatorComponent={() => <View style={{ height: 8 }} />}
        ListEmptyComponent={<Texto style={{ color: color.suave }}>{error || recargando ? "" : "No hay sesiones."}</Texto>}
        renderItem={({ item }) => (
          <TouchableOpacity style={e.tarjeta} onPress={() => router.push({ pathname: "/sesion/[id]", params: { id: item.id } })}>
            <Texto style={{ fontWeight: "600" }}>{item.titulo}</Texto>
            <Texto style={{ color: color.suave, fontSize: 13 }}>
              {item.inicio_legible} · {reloj(item.duracion)} · {item.modo} · {item.estado}
            </Texto>
          </TouchableOpacity>
        )}
      />
      <Boton texto="● Grabar (llamada, reunión o clase)" onPress={() => router.push("/grabadora")} />
      <View style={{ flexDirection: "row", gap: 8 }}>
        <View style={{ flex: 1 }}><Boton secundario texto="Importar audio" onPress={() => router.push("/importar")} /></View>
        <View style={{ flex: 1 }}><Boton secundario texto="Chat" onPress={() => router.push("/chat")} /></View>
      </View>
      <Boton secundario texto="Conexión" onPress={() => router.push("/conexion")} />
    </View>
  );
}
