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
