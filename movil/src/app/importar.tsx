import { useEffect, useRef, useState } from "react";
import { View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { router } from "expo-router";
import { subirArchivo, type Archivo, type Modo } from "@/api/subida";
import type { Sesion } from "@/api/tipos";
import { useAgente } from "@/sesion";
import { Boton, Falla, Texto, color, e } from "@/ui";

const mb = (b?: number | null) => (b ? `${(b / 1024 ** 2).toFixed(1)} MB` : "tamaño desconocido");
const TEXTO_ESTADO: Record<string, string> = {
  grabado: "Recibido", pendiente: "En cola en el PC", "en cola": "En cola en el PC",
  procesando: "Transcribiendo y sacando notas…", listo: "Listo", error: "Falló el procesamiento",
};

export default function Importar() {
  const { conexion, cliente } = useAgente();
  const [archivo, setArchivo] = useState<Archivo | null>(null);
  const [modo, setModo] = useState<Modo>("reunion");
  const [progreso, setProgreso] = useState(0);
  const [subiendo, setSubiendo] = useState(false);
  const [sesion, setSesion] = useState<Sesion | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const vivo = useRef(true);

  useEffect(() => () => void (vivo.current = false), []);

  // tras subir, se sigue el estado de la sesión hasta que termine
  useEffect(() => {
    if (!sesion || !cliente || sesion.estado === "listo" || sesion.estado === "error") return;
    const t = setInterval(async () => {
      try {
        const s = await cliente.sesion(sesion.id);
        if (vivo.current) setSesion(s);
      } catch {
        /* se reintenta en el siguiente ciclo */
      }
    }, 3000);
    return () => clearInterval(t);
  }, [sesion, cliente]);

  async function elegir() {
    setError(null);
    const r = await DocumentPicker.getDocumentAsync({ type: ["audio/*", "video/*"], copyToCacheDirectory: true });
    if (r.canceled || !r.assets?.[0]) return;
    const a = r.assets[0];
    setArchivo({ uri: a.uri, name: a.name, mimeType: a.mimeType, size: a.size });
    setSesion(null);
    setProgreso(0);
  }

  async function enviar() {
    if (!archivo || !conexion) return;
    setError(null);
    setSubiendo(true);
    try {
      setSesion(await subirArchivo(conexion, archivo, modo, { onProgreso: setProgreso }));
    } catch (x) {
      setError(x as Error);
    } finally {
      setSubiendo(false);
    }
  }

  return (
    <View style={e.pantalla}>
      <Texto>Elige un audio o video del teléfono (grabadora, WhatsApp, llamada grabada) para transcribirlo en tu PC.</Texto>
      <Boton secundario texto={archivo ? "Elegir otro archivo" : "Elegir archivo"} onPress={elegir} />
      {archivo && (
        <View style={e.tarjeta}>
          <Texto style={{ fontWeight: "600" }}>{archivo.name}</Texto>
          <Texto style={{ color: color.suave, fontSize: 13 }}>{mb(archivo.size)}</Texto>
        </View>
      )}
      {archivo && !sesion && (
        <>
          <View style={{ flexDirection: "row", gap: 8 }}>
            {(["reunion", "clase"] as Modo[]).map((m) => (
              <View key={m} style={{ flex: 1 }}>
                <Boton secundario={modo !== m} texto={m === "reunion" ? "Reunión" : "Clase"} onPress={() => setModo(m)} />
              </View>
            ))}
          </View>
          <Boton texto={subiendo ? `Enviando… ${Math.round(progreso * 100)} %` : "Enviar al PC"} onPress={subiendo ? () => {} : enviar} />
          {subiendo && (
            <View style={{ height: 6, backgroundColor: color.tarjeta, borderRadius: 3 }}>
              <View style={{ height: 6, width: `${Math.round(progreso * 100)}%`, backgroundColor: color.acento, borderRadius: 3 }} />
            </View>
          )}
        </>
      )}
      {error && <Falla error={error} onReintentar={archivo ? enviar : undefined} />}
      {sesion && (
        <View style={e.tarjeta}>
          <Texto style={{ fontWeight: "600" }}>{sesion.titulo}</Texto>
          <Texto style={{ color: sesion.estado === "error" ? color.error : color.acento }}>{TEXTO_ESTADO[sesion.estado] ?? sesion.estado}</Texto>
          {sesion.estado === "error" && !!sesion.error && <Texto style={{ color: color.suave, fontSize: 13 }}>{sesion.error}</Texto>}
          {sesion.estado === "listo" && <Boton texto="Abrir sesión" onPress={() => router.replace({ pathname: "/sesion/[id]", params: { id: sesion.id } })} />}
        </View>
      )}
    </View>
  );
}
