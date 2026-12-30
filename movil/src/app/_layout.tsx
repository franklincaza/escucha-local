import { Stack } from "expo-router";
import { StatusBar } from "expo-status-bar";
import { ProveedorAgente } from "@/sesion";
import { Marca, color } from "@/ui";

export default function Layout() {
  return (
    <ProveedorAgente>
      <StatusBar style="light" />
      <Stack screenOptions={{ headerStyle: { backgroundColor: color.barra }, headerTintColor: color.texto, contentStyle: { backgroundColor: color.fondo } }}>
        <Stack.Screen name="index" options={{ headerTitle: () => <Marca /> }} />
        <Stack.Screen name="grabadora" options={{ title: "Grabadora" }} />
        <Stack.Screen name="chat" options={{ title: "Chat con tus sesiones" }} />
        <Stack.Screen name="importar" options={{ title: "Importar audio" }} />
        <Stack.Screen name="conexion" options={{ title: "Conexión" }} />
        <Stack.Screen name="desbloqueo" options={{ title: "Desbloquear base" }} />
        <Stack.Screen name="sesion/[id]" options={{ title: "Sesión" }} />
      </Stack>
    </ProveedorAgente>
  );
}
