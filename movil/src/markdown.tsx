// Muestra Markdown (notas, respuestas del chat) con el estilo de la marca.
import Markdown from "react-native-markdown-display";
import { color } from "./ui";

const estilos = {
  body: { color: color.texto, fontSize: 15, lineHeight: 22 },
  heading1: { color: color.texto, fontSize: 22, fontWeight: "700", marginTop: 12, marginBottom: 6 },
  heading2: { color: color.acento, fontSize: 18, fontWeight: "700", marginTop: 12, marginBottom: 4 },
  heading3: { color: color.texto, fontSize: 16, fontWeight: "700", marginTop: 8, marginBottom: 2 },
  strong: { fontWeight: "700", color: color.texto },
  em: { fontStyle: "italic" },
  link: { color: color.acento },
  bullet_list: { marginVertical: 4 },
  ordered_list: { marginVertical: 4 },
  list_item: { marginVertical: 2 },
  code_inline: { backgroundColor: color.tarjeta, color: color.texto, borderRadius: 4, paddingHorizontal: 4 },
  code_block: { backgroundColor: color.tarjeta, color: color.texto, borderRadius: 8, padding: 10, borderWidth: 0 },
  fence: { backgroundColor: color.tarjeta, color: color.texto, borderRadius: 8, padding: 10, borderWidth: 0 },
  blockquote: { backgroundColor: color.tarjeta, borderLeftColor: color.acento, borderLeftWidth: 3, paddingHorizontal: 8 },
  hr: { backgroundColor: color.suave, height: 1 },
  table: { borderColor: color.suave, borderWidth: 1, borderRadius: 6 },
  th: { padding: 6, fontWeight: "700" },
  td: { padding: 6 },
  tr: { borderColor: color.suave },
} as const;

// Las tareas "- [ ] algo" y "- [x] algo" se muestran como casillas legibles.
export const conCasillas = (md: string) => md.replace(/^(\s*[-*]\s+)\[ \]/gm, "$1☐").replace(/^(\s*[-*]\s+)\[[xX]\]/gm, "$1☑");

export const Md = ({ texto }: { texto: string }) => <Markdown style={estilos as any}>{conCasillas(texto)}</Markdown>;
