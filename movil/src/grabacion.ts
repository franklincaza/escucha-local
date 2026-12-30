import { RecordingPresets, type RecordingOptions } from "expo-audio";

// Voz en mono a 16 kHz (lo que usa Whisper) y 48 kbps: ~21 MB por hora de reunión.
export const PRESET_VOZ: RecordingOptions = {
  ...RecordingPresets.HIGH_QUALITY,
  sampleRate: 16000,
  numberOfChannels: 1,
  bitRate: 48000,
};

const dos = (n: number) => String(n).padStart(2, "0");

export const nombreGrabacion = (f: Date, ext = "m4a") =>
  `grabacion-${f.getFullYear()}-${dos(f.getMonth() + 1)}-${dos(f.getDate())}_${dos(f.getHours())}${dos(f.getMinutes())}.${ext}`;

export interface Preparable {
  prepareToRecordAsync(): Promise<void>;
}
type FijarModo = (m: { allowsRecording: boolean; playsInSilentMode: boolean; allowsBackgroundRecording: boolean }) => Promise<void>;

// Prepara el grabador. El segundo plano necesita el servicio nativo del plugin de expo-audio, que Expo Go no
// trae: si falla (o se sabe que no está), se graba solo con la app abierta en vez de romper la grabadora.
// Devuelve true si quedó activo el segundo plano.
export async function prepararGrabador(g: Preparable, fijarModo: FijarModo, segundoPlano: boolean): Promise<boolean> {
  const modo = (bg: boolean) => fijarModo({ allowsRecording: true, playsInSilentMode: true, allowsBackgroundRecording: bg });
  if (segundoPlano) {
    try {
      await modo(true);
      await g.prepareToRecordAsync();
      return true;
    } catch {
      /* sin servicio de segundo plano: se reintenta sin él */
    }
  }
  await modo(false);
  await g.prepareToRecordAsync();
  return false;
}
