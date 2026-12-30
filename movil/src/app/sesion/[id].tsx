import { useEffect, useMemo, useState } from "react";
import { ScrollView, TouchableOpacity, View } from "react-native";
import { Stack, router, useLocalSearchParams } from "expo-router";
import type { SesionDetalle } from "@/api/tipos";
import { ChatPanel } from "@/componentes/ChatPanel";
import { Md } from "@/markdown";
import { useAgente } from "@/sesion";
import { agruparTurnos } from "@/transcripcion";
import { Falla, Texto, color, e, reloj } from "@/ui";

type Vista = "notas" | "transcripcion" | "chat";
const ETIQUETA: Record<Vista, string> = { notas: "Notas", transcripcion: "Transcripción", chat: "Chat" };

export default function Detalle() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const { cliente } = useAgente();
  const [s, setS] = useState<SesionDetalle | null>(null);
  const [vista, setVista] = useState<Vista>("notas");
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    cliente?.sesion(id).then(setS).catch(setError);
  }, [cliente, id]);

  const turnos = useMemo(() => agruparTurnos(s?.segmentos ?? []), [s]);

  return (
    <View style={e.pantalla}>
      <Stack.Screen options={{ title: s?.titulo ?? "Sesión" }} />
      {error && <Falla error={error} onDesbloquear={() => router.push("/desbloqueo")} />}
      <View style={{ flexDirection: "row", gap: 8 }}>
        {(Object.keys(ETIQUETA) as Vista[]).map((v) => (
          <TouchableOpacity key={v} onPress={() => setVista(v)} style={{ flex: 1, borderBottomWidth: 2, borderBottomColor: vista === v ? color.acento : "transparent", paddingBottom: 6 }}>
            <Texto style={{ textAlign: "center", color: vista === v ? color.acento : color.suave, fontWeight: "700" }}>{ETIQUETA[v]}</Texto>
          </TouchableOpacity>
        ))}
      </View>

      {vista === "notas" && (
        <ScrollView style={{ flex: 1 }}>{s?.notas ? <Md texto={s.notas} /> : <Texto style={{ color: color.suave }}>{s ? "Sin notas todavía." : "Cargando…"}</Texto>}</ScrollView>
      )}

      {vista === "transcripcion" && (
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ gap: 14 }}>
          {s && turnos.length === 0 && <Texto style={{ color: color.suave }}>Sin transcripción todavía.</Texto>}
          {turnos.map((t, i) => (
            <View key={i} style={{ gap: 2 }}>
              <Texto style={{ fontWeight: "700", color: color.acento }}>
                {t.quien} <Texto style={{ color: color.suave, fontWeight: "400", fontSize: 12 }}>{reloj(t.ini)}</Texto>
              </Texto>
              <Texto>{t.textos.join(" ")}</Texto>
            </View>
          ))}
        </ScrollView>
      )}

      {vista === "chat" && <ChatPanel sesion={id} />}
    </View>
  );
}
