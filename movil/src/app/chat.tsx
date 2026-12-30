import { View } from "react-native";
import { ChatPanel } from "@/componentes/ChatPanel";
import { e } from "@/ui";

// Chat general sobre todas las sesiones (con su historial).
export default function ChatGeneral() {
  return (
    <View style={e.pantalla}>
      <ChatPanel />
    </View>
  );
}
