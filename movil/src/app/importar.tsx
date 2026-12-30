import { useState } from "react";
import { View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import type { Archivo, Modo } from "@/api/subida";
import { BarraProgreso, TarjetaSesion } from "@/componentes/TarjetaSesion";
import { useEnvio } from "@/envio";
import { Boton, Falla, Texto, color, e } from "@/ui";

const mb = (b?: number | null) => (b ? `${(b / 1024 ** 2).toFixed(1)} MB` : "tamaño desconocido");

export default function Importar() {
  const envio = useEnvio();
  const [archivo, setArchivo] = useState<Archivo | null>(null);
  const [modo, setModo] = useState<Modo>("reunion");

  async function elegir() {
    const r = await DocumentPicker.getDocumentAsync({ type: ["audio/*", "video/*"], copyToCacheDirectory: true });
    if (r.canceled || !r.assets?.[0]) return;
    const a = r.assets[0];
    setArchivo({ uri: a.uri, name: a.name, mimeType: a.mimeType, size: a.size });
    envio.reiniciar();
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
      {archivo && !envio.sesion && (
        <>
          <View style={{ flexDirection: "row", gap: 8 }}>
            {(["reunion", "clase"] as Modo[]).map((m) => (
              <View key={m} style={{ flex: 1 }}>
                <Boton secundario={modo !== m} texto={m === "reunion" ? "Reunión" : "Clase"} onPress={() => setModo(m)} />
              </View>
            ))}
          </View>
          <Boton texto={envio.subiendo ? `Enviando… ${Math.round(envio.progreso * 100)} %` : "Enviar al PC"} onPress={envio.subiendo ? () => {} : () => envio.enviar(archivo, modo)} />
          {envio.subiendo && <BarraProgreso valor={envio.progreso} />}
        </>
      )}
      {envio.error && <Falla error={envio.error} onReintentar={archivo ? () => envio.enviar(archivo, modo) : undefined} />}
      {envio.sesion && <TarjetaSesion sesion={envio.sesion} />}
    </View>
  );
}
