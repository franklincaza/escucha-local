// Chat con historial: lista las conversaciones anteriores (de la sesión o generales) y deja abrir cualquiera.
import { useCallback, useEffect, useRef, useState } from "react";
import { KeyboardAvoidingView, Platform, ScrollView, TextInput, TouchableOpacity, View } from "react-native";
import { router } from "expo-router";
import type { Chat, ResumenChat } from "@/api/tipos";
import { Md } from "@/markdown";
import { useAgente } from "@/sesion";
import { Boton, Falla, Texto, color, e } from "@/ui";

const fecha = (t: number) => new Date(t * 1000).toLocaleDateString("es-CO", { day: "2-digit", month: "short" });

export function ChatPanel({ sesion }: { sesion?: string }) {
  const { cliente } = useAgente();
  const [lista, setLista] = useState<ResumenChat[]>([]);
  const [abierto, setAbierto] = useState<Chat | null>(null); // null = conversación nueva
  const [pregunta, setPregunta] = useState<string | null>(null); // en espera de respuesta
  const [texto, setTexto] = useState("");
  const [error, setError] = useState<Error | null>(null);
  const hilo = useRef<any>(null);

  const recargar = useCallback(async () => {
    try {
      setLista(await cliente!.chats(sesion ?? ""));
    } catch (x) {
      setError(x as Error);
    }
  }, [cliente, sesion]);

  useEffect(() => {
    if (cliente) recargar();
  }, [cliente, recargar]);

  async function abrir(id: string) {
    setError(null);
    try {
      setAbierto(await cliente!.chat(id));
    } catch (x) {
      setError(x as Error);
    }
  }

  async function enviar() {
    const p = texto.trim();
    if (!p || pregunta !== null || !cliente) return;
    setPregunta(p);
    setTexto("");
    setError(null);
    try {
      setAbierto(await cliente.enviar(p, abierto?.id ?? null, sesion));
      recargar();
    } catch (x) {
      setTexto(p); // no se pierde lo escrito
      setError(x as Error);
    } finally {
      setPregunta(null);
    }
  }

  return (
    <KeyboardAvoidingView style={{ flex: 1, gap: 8 }} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      {/* historial */}
      <ScrollView horizontal showsHorizontalScrollIndicator={false} style={{ flexGrow: 0 }} contentContainerStyle={{ gap: 8 }}>
        <TouchableOpacity onPress={() => (setAbierto(null), setError(null))} style={[chip, !abierto && chipSel]}>
          <Texto style={{ color: !abierto ? color.tinta : color.acento, fontWeight: "700" }}>+ Nueva</Texto>
        </TouchableOpacity>
        {lista.map((c) => (
          <TouchableOpacity key={c.id} onPress={() => abrir(c.id)} style={[chip, abierto?.id === c.id && chipSel]}>
            <Texto style={{ color: abierto?.id === c.id ? color.tinta : color.texto, fontSize: 13 }} >
              {c.titulo.length > 24 ? `${c.titulo.slice(0, 24)}…` : c.titulo} · {fecha(c.actualizado)}
            </Texto>
          </TouchableOpacity>
        ))}
      </ScrollView>
      {lista.length === 0 && !abierto && <Texto style={{ color: color.suave, fontSize: 13 }}>Aún no hay conversaciones{sesion ? " de esta sesión" : ""}. Escribe tu primera pregunta.</Texto>}

      {/* hilo */}
      <ScrollView ref={hilo} style={{ flex: 1 }} contentContainerStyle={{ gap: 8 }} onContentSizeChange={() => hilo.current?.scrollToEnd({ animated: true })}>
        {abierto?.mensajes.map((m, i) => (
          <View key={i} style={[e.tarjeta, m.rol === "user" && { backgroundColor: color.mio, alignSelf: "flex-end", maxWidth: "88%" }]}>
            {m.rol === "user" ? <Texto>{m.texto}</Texto> : <Md texto={m.texto} />}
          </View>
        ))}
        {pregunta && (
          <>
            <View style={[e.tarjeta, { backgroundColor: color.mio, alignSelf: "flex-end", maxWidth: "88%" }]}><Texto>{pregunta}</Texto></View>
            <Texto style={{ color: color.suave }}>Pensando…</Texto>
          </>
        )}
      </ScrollView>

      {error && <Falla error={error} onDesbloquear={() => router.push("/desbloqueo")} />}
      <TextInput style={e.entrada} value={texto} onChangeText={setTexto} placeholder={sesion ? "Pregunta sobre esta sesión" : "Pregunta sobre todas tus sesiones"} placeholderTextColor={color.suave} multiline />
      <Boton texto={pregunta ? "Pensando…" : "Enviar"} onPress={enviar} />
    </KeyboardAvoidingView>
  );
}

const chip = { backgroundColor: "#182a4d", borderRadius: 16, paddingHorizontal: 12, paddingVertical: 6, borderWidth: 1, borderColor: "#2ec4b0" } as const;
const chipSel = { backgroundColor: "#2ec4b0" } as const;
