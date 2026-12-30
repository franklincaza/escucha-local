import { View } from "react-native";
import { router } from "expo-router";
import type { Sesion } from "@/api/tipos";
import { TEXTO_ESTADO } from "@/envio";
import { Boton, Texto, color, e } from "@/ui";

// Estado de una sesión recién enviada al PC (en cola → transcribiendo → listo).
export function TarjetaSesion({ sesion }: { sesion: Sesion }) {
  return (
    <View style={e.tarjeta}>
      <Texto style={{ fontWeight: "600" }}>{sesion.titulo}</Texto>
      <Texto style={{ color: sesion.estado === "error" ? color.error : color.acento }}>{TEXTO_ESTADO[sesion.estado] ?? sesion.estado}</Texto>
      {sesion.estado === "error" && !!sesion.error && <Texto style={{ color: color.suave, fontSize: 13 }}>{sesion.error}</Texto>}
      {sesion.estado === "listo" && <Boton texto="Abrir sesión" onPress={() => router.replace({ pathname: "/sesion/[id]", params: { id: sesion.id } })} />}
    </View>
  );
}

export const BarraProgreso = ({ valor }: { valor: number }) => (
  <View style={{ height: 6, backgroundColor: color.tarjeta, borderRadius: 3 }}>
    <View style={{ height: 6, width: `${Math.round(valor * 100)}%`, backgroundColor: color.acento, borderRadius: 3 }} />
  </View>
);
