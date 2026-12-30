import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { ProveedorAgente } from "@/sesion";
import { color } from "@/ui";

export default function Layout() {
  return (
    <ProveedorAgente>
      <StatusBar style="light" />
      <Stack screenOptions={{ headerStyle: { backgroundColor: color.tarjeta }, headerTintColor: color.texto, contentStyle: { backgroundColor: color.fondo } }}>
        <Stack.Screen name="index" options={{ title: "Escucha Local" }} />
        <Stack.Screen name="conexion" options={{ title: "Conexión" }} />
        <Stack.Screen name="desbloqueo" options={{ title: "Desbloquear base" }} />
        <Stack.Screen name="sesion/[id]" options={{ title: "Sesión" }} />
      </Stack>
    </ProveedorAgente>
  );
}
