import { useState } from "react";
import { View } from "react-native";
import { router } from "expo-router";
import { crearCliente, normalizarUrl } from "@/api/cliente";
import { useAgente } from "@/sesion";
import { Boton, Falla, Texto, e } from "@/ui";
import { TextInput } from "react-native";
import { color } from "@/ui";

export default function Conexion() {
  const { conexion, conectar, desconectar } = useAgente();
  const [url, setUrl] = useState(conexion?.url ?? "");
  const [token, setToken] = useState(conexion?.token ?? "");
  const [error, setError] = useState<Error | null>(null);
  const [probando, setProbando] = useState(false);

  async function guardar() {
    setError(null);
    setProbando(true);
    const c = { url: normalizarUrl(url), token: token.trim() };
    try {
      await crearCliente(c).salud();
      await conectar(c);
      router.replace("/");
    } catch (x) {
      setError(x as Error);
    } finally {
      setProbando(false);
    }
  }

  return (
    <View style={e.pantalla}>
      <Texto>Dirección del PC por Tailscale y el token (ESCUCHA_TOKEN del .env del PC).</Texto>
      <TextInput style={e.entrada} value={url} onChangeText={setUrl} placeholder="https://mi-pc.tailnet.ts.net" placeholderTextColor={color.suave} autoCapitalize="none" autoCorrect={false} keyboardType="url" />
      <TextInput style={e.entrada} value={token} onChangeText={setToken} placeholder="Token" placeholderTextColor={color.suave} autoCapitalize="none" autoCorrect={false} secureTextEntry />
      <Boton texto={probando ? "Probando…" : "Probar y guardar"} onPress={guardar} />
      {conexion && <Boton secundario texto="Olvidar conexión" onPress={desconectar} />}
      {error && <Falla error={error} />}
    </View>
  );
}
