// Grabadora del teléfono para llamadas en altavoz, reuniones de Teams/Meet y clases:
// graba la voz en el teléfono y, al detener, la envía al PC para transcribirla y sacar notas.
import { useEffect, useState } from "react";
import { Alert, ScrollView, View } from "react-native";
import { requestRecordingPermissionsAsync, setAudioModeAsync, useAudioRecorder, useAudioRecorderState } from "expo-audio";
import { activateKeepAwakeAsync, deactivateKeepAwake } from "expo-keep-awake";
import type { Archivo, Modo } from "@/api/subida";
import { BarraProgreso, TarjetaSesion } from "@/componentes/TarjetaSesion";
import { useEnvio } from "@/envio";
import Constants, { ExecutionEnvironment } from "expo-constants";
import { PRESET_VOZ, nombreGrabacion, prepararGrabador } from "@/grabacion";
import { Boton, Falla, Texto, color, e, reloj } from "@/ui";

export default function Grabadora() {
  const grabador = useAudioRecorder(PRESET_VOZ);
  const estado = useAudioRecorderState(grabador, 500);
  const envio = useEnvio();
  const [modo, setModo] = useState<Modo>("reunion");
  const [archivo, setArchivo] = useState<Archivo | null>(null); // grabación terminada, aún no enviada
  const [aviso, setAviso] = useState<string | null>(null);
  const [nota, setNota] = useState<string | null>(null); // informativa (no es un error)

  useEffect(() => () => void deactivateKeepAwake("grabadora"), []);

  async function iniciar() {
    setAviso(null);
    const permiso = await requestRecordingPermissionsAsync();
    if (!permiso.granted) return setAviso("Sin permiso del micrófono no se puede grabar. Actívalo en los ajustes del teléfono.");
    try {
      // en Expo Go no existe el servicio de segundo plano (necesita el plugin de un build propio)
      const enExpoGo = Constants.executionEnvironment === ExecutionEnvironment.StoreClient;
      const segundoPlano = await prepararGrabador(grabador, setAudioModeAsync, !enExpoGo);
      setNota(segundoPlano ? null : "Esta versión graba solo con la app abierta y la pantalla encendida (el segundo plano requiere el build propio de la app).");
      grabador.record();
      activateKeepAwakeAsync("grabadora"); // la pantalla no se apaga mientras graba
      setArchivo(null);
      envio.reiniciar();
    } catch (x) {
      setAviso(`No se pudo iniciar la grabación: ${(x as Error).message}`);
    }
  }

  async function detener() {
    try {
      await grabador.stop();
    } finally {
      deactivateKeepAwake("grabadora");
    }
    if (!grabador.uri) return setAviso("La grabación no generó ningún archivo.");
    const a: Archivo = { uri: grabador.uri, name: nombreGrabacion(new Date()), mimeType: "audio/mp4" };
    setArchivo(a);
    envio.enviar(a, modo); // se envía de inmediato; si falla queda guardada para reintentar
  }

  const confirmarDetener = () =>
    Alert.alert("¿Detener la grabación?", "Se enviará al PC para transcribirla.", [{ text: "Seguir grabando" }, { text: "Detener y enviar", onPress: detener }]);

  const grabando = estado.isRecording;
  return (
    <ScrollView style={{ backgroundColor: color.fondo }} contentContainerStyle={[e.pantalla, { flexGrow: 1 }]}>
      <View style={[e.tarjeta, { alignItems: "center", paddingVertical: 28, gap: 12 }]}>
        <View style={{ width: 18, height: 18, borderRadius: 9, backgroundColor: grabando ? color.error : color.suave }} />
        <Texto style={{ fontSize: 44, fontWeight: "700" }}>{reloj(estado.durationMillis / 1000)}</Texto>
        <Texto style={{ color: color.suave }}>{grabando ? "Grabando…" : archivo ? "Grabación terminada" : "Lista para grabar"}</Texto>
      </View>

      {!grabando && !envio.sesion && !envio.subiendo && (
        <View style={{ flexDirection: "row", gap: 8 }}>
          {(["reunion", "clase"] as Modo[]).map((m) => (
            <View key={m} style={{ flex: 1 }}>
              <Boton secundario={modo !== m} texto={m === "reunion" ? "Reunión / llamada" : "Clase"} onPress={() => setModo(m)} />
            </View>
          ))}
        </View>
      )}

      {grabando ? <Boton texto="Detener y enviar" onPress={confirmarDetener} /> : !envio.subiendo && !envio.sesion && <Boton texto={archivo ? "Grabar de nuevo" : "Iniciar grabación"} onPress={iniciar} />}

      {aviso && <Texto style={{ color: color.error }}>{aviso}</Texto>}
      {nota && grabando && <Texto style={{ color: color.suave, fontSize: 13 }}>{nota}</Texto>}
      {envio.subiendo && (
        <>
          <Texto>Enviando al PC… {Math.round(envio.progreso * 100)} %</Texto>
          <BarraProgreso valor={envio.progreso} />
        </>
      )}
      {envio.error && archivo && (
        <>
          <Falla error={envio.error} onReintentar={() => envio.enviar(archivo, modo)} />
          <Texto style={{ color: color.suave, fontSize: 13 }}>La grabación sigue guardada en el teléfono: reintenta cuando haya conexión.</Texto>
        </>
      )}
      {envio.sesion && <TarjetaSesion sesion={envio.sesion} />}

      <View style={[e.tarjeta, { marginTop: 8 }]}>
        <Texto style={{ fontWeight: "700" }}>Para llamadas y reuniones (Teams, Meet, Zoom)</Texto>
        <Texto style={{ color: color.suave, fontSize: 13 }}>
          Android e iOS no dejan capturar el audio interno de una llamada. Pon la llamada o la reunión en ALTAVOZ y acerca el micrófono: se graba tu voz y la de los demás por el aire.
          Avisa a los participantes que se está grabando. Mantén la app abierta mientras grabas.
        </Texto>
      </View>
    </ScrollView>
  );
}
