import { useEffect, useState } from "react";
import { ScrollView, TextInput, TouchableOpacity, View } from "react-native";
import { Stack, router, useLocalSearchParams } from "expo-router";
import type { Chat, SesionDetalle } from "@/api/tipos";
import { useAgente } from "@/sesion";
import { Boton, Falla, Texto, color, e, reloj } from "@/ui";

type Vista = "notas" | "transcripcion" | "chat";

export default function Detalle() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { cliente } = useAgente();
  const [s, setS] = useState<SesionDetalle | null>(null);
  const [vista, setVista] = useState<Vista>("notas");
  const [chat, setChat] = useState<Chat | null>(null);
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    cliente?.sesion(id).then(setS).catch(setError);
  }, [cliente, id]);

  async function enviar() {
    if (!texto.trim() || !cliente) return;
    setEnviando(true);
    try {
      setChat(await cliente.enviar(texto.trim(), chat?.id ?? null, id));
      setTexto("");
    } catch (x) {
      setError(x as Error);
    } finally {
      setEnviando(false);
    }
  }

  return (
    <View style={e.pantalla}>
      <Stack.Screen options={{ title: s?.titulo ?? "Sesión" }} />
      {error && <Falla error={error} onDesbloquear={() => router.push("/desbloqueo")} />}
      <View style={{ flexDirection: "row", gap: 8 }}>
        {(["notas", "transcripcion", "chat"] as Vista[]).map((v) => (
          <TouchableOpacity key={v} onPress={() => setVista(v)} style={{ flex: 1 }}>
            <Texto style={{ textAlign: "center", color: vista === v ? color.acento : color.suave, fontWeight: "600" }}>{v === "transcripcion" ? "transcripción" : v}</Texto>
          </TouchableOpacity>
        ))}
      </View>
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ gap: 8 }}>
        {vista === "notas" && <Texto>{s?.notas ?? (s ? "Sin notas todavía." : "Cargando…")}</Texto>}
        {vista === "transcripcion" &&
          s?.segmentos.map((g, i) => (
            <Texto key={i}>
              <Texto style={{ color: color.acento }}>[{reloj(g.ini)}] {g.quien}: </Texto>
              {g.texto}
            </Texto>
          ))}
        {vista === "chat" &&
          chat?.mensajes.map((m, i) => (
            <View key={i} style={[e.tarjeta, m.rol === "user" && { backgroundColor: color.mio }]}>
              <Texto>{m.texto}</Texto>
            </View>
          ))}
      </ScrollView>
      {vista === "chat" && (
        <View style={{ gap: 8 }}>
          <TextInput style={e.entrada} value={texto} onChangeText={setTexto} placeholder="Pregunta sobre esta sesión" placeholderTextColor={color.suave} multiline />
          <Boton texto={enviando ? "Pensando…" : "Enviar"} onPress={enviar} />
        </View>
      )}
    </View>
  );
}
