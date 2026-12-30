import { Image, StyleSheet, Text, TouchableOpacity, View, type TextStyle } from "react-native";
import { ErrorAgente } from "./api/cliente";

// Paleta de la marca (igual que el logo web): tinta #132040, verde #2ec4b0, coral #ff6b5e, texto crema.
export const color = {
  fondo: "#0e1a33", tarjeta: "#182a4d", barra: "#132040", texto: "#ede9e1", suave: "#9aa6bd",
  acento: "#2ec4b0", tinta: "#132040", error: "#ff6b5e", mio: "#1f4a5c",
};

// Logo + nombre para la cabecera.
export const Marca = () => (
  <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
    <Image source={require("../assets/images/logo.png")} style={{ width: 30, height: 30 }} />
    <Text style={{ color: color.texto, fontSize: 18, fontWeight: "700" }}>Escucha Local</Text>
  </View>
);

export const Boton = ({ texto, onPress, secundario }: { texto: string; onPress: () => void; secundario?: boolean }) => (
  <TouchableOpacity onPress={onPress} style={[e.boton, secundario && e.botonSec]}>
    <Text style={[e.botonTexto, secundario && { color: color.acento }]}>{texto}</Text>
  </TouchableOpacity>
);

export const Texto = ({ children, style }: { children: React.ReactNode; style?: TextStyle }) => (
  <Text style={[{ color: color.texto, fontSize: 15 }, style]}>{children}</Text>
);

// Muestra el motivo del error y, si la base está bloqueada, el acceso para desbloquearla.
export function Falla({ error, onDesbloquear, onReintentar }: { error: Error; onDesbloquear?: () => void; onReintentar?: () => void }) {
  const tipo = error instanceof ErrorAgente ? error.tipo : "servidor";
  return (
    <View style={e.falla}>
      <Texto style={{ color: color.error }}>{error.message}</Texto>
      {tipo === "bloqueada" && onDesbloquear && <Boton texto="Desbloquear base" onPress={onDesbloquear} />}
      {onReintentar && <Boton secundario texto="Reintentar" onPress={onReintentar} />}
    </View>
  );
}

export const reloj = (s: number) => {
  s = Math.max(0, Math.floor(s));
  const h = Math.floor(s / 3600);
  const m = String(Math.floor((s % 3600) / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return h ? `${h}:${m}:${ss}` : `${m}:${ss}`;
};

export const e = StyleSheet.create({
  pantalla: { flex: 1, backgroundColor: color.fondo, padding: 16, gap: 12 },
  tarjeta: { backgroundColor: color.tarjeta, borderRadius: 10, padding: 14, gap: 4 },
  entrada: { backgroundColor: color.tarjeta, color: color.texto, borderRadius: 8, padding: 12, fontSize: 15 },
  boton: { backgroundColor: color.acento, borderRadius: 8, padding: 12, alignItems: "center" },
  botonSec: { backgroundColor: "transparent", borderWidth: 1, borderColor: color.acento },
  botonTexto: { color: color.tinta, fontWeight: "700" },
  falla: { gap: 10, padding: 8 },
});
