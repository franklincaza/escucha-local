import { useEffect, useState } from "react";
import { TextInput, View } from "react-native";
import { router } from "expo-router";
import { useAgente } from "@/sesion";
import { Boton, Falla, Texto, color, e } from "@/ui";

// La contraseña se envía al PC una sola vez y NO se guarda en el teléfono.
export default function Desbloqueo() {
  const { cliente } = useAgente();
  const [ruta, setRuta] = useState("");
  const [clave, setClave] = useState("");
  const [error, setError] = useState<Error | null>(null);

  useEffect(() => {
    cliente?.boveda.estado().then((b) => setRuta(b.ruta)).catch(() => {});
  }, [cliente]);

  async function abrir() {
    setError(null);
    try {
      await cliente!.boveda.abrir(ruta, clave);
      setClave("");
      router.replace("/");
    } catch (x) {
      setError(x as Error);
    }
  }

  return (
    <View style={e.pantalla}>
      <Texto>Base: {ruta || "(sin ruta)"}</Texto>
      <TextInput style={e.entrada} value={clave} onChangeText={setClave} placeholder="Contraseña de la base" placeholderTextColor={color.suave} secureTextEntry autoCapitalize="none" />
      <Boton texto="Desbloquear" onPress={abrir} />
      {error && <Falla error={error} />}
    </View>
  );
}
