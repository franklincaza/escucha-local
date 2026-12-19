import { useEffect, useState } from "react";
import { api, type ConfigData, type ListaDispositivos, type ResultadoPrueba } from "../api";
import { Boveda } from "./Boveda";

const PRESETS_IA = [
  { nombre: "Ollama (local)", proveedor: "openai_compatible", base_url: "http://localhost:11434/v1", api_key_env: "", modelo: "" },
  { nombre: "Claude", proveedor: "anthropic", base_url: "https://api.anthropic.com", api_key_env: "ANTHROPIC_API_KEY", modelo: "claude-sonnet-5-5" },
  { nombre: "Groq", proveedor: "openai_compatible", base_url: "https://api.groq.com/openai/v1", api_key_env: "GROQ_API_KEY", modelo: "llama-3.3-70b-versatile" },
  { nombre: "OpenAI", proveedor: "openai_compatible", base_url: "https://api.openai.com/v1", api_key_env: "OPENAI_API_KEY", modelo: "gpt-4o-mini" },
  { nombre: "Sin IA", proveedor: "ninguno", base_url: "", api_key_env: "", modelo: "" },
];

const WHISPER = [
  { v: "tiny",           l: "tiny — 45 MB, muy rápido (calidad baja)" },
  { v: "base",           l: "base — 145 MB, rápido" },
  { v: "small",          l: "small — 480 MB, bueno  ★ recomendado" },
  { v: "medium",         l: "medium — 1.5 GB, muy bueno" },
  { v: "large-v3-turbo", l: "large-v3-turbo — 1.6 GB, mejor calidad" },
];

type Sec = keyof ConfigData;

function Btn({ g, ok, onClick }: { g: boolean; ok: boolean; onClick: () => void }) {
  return (
    <div className="cfg-pie">
      <button className="btn primario" disabled={g} onClick={onClick}>
        {g ? "Guardando…" : "Guardar sección"}
      </button>
      {ok && <span className="cfg-ok">✓ Guardado</span>}
    </div>
  );
}

export function Configuracion() {
  const [cfg, setCfg] = useState<ConfigData | null>(null);
  const [guardando, setGuardando] = useState<Sec | null>(null);
  const [exito, setExito] = useState<Sec | null>(null);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    api.leerConfig().then(setCfg).catch(() => setErr("No se pudo cargar. ¿Está el agente corriendo?"));
  }, []);

  const guardar = async (sec: Sec, vals: Record<string, unknown>) => {
    setGuardando(sec);
    setErr(null);
    try {
      await api.guardarConfig({ [sec]: vals });
      setCfg(prev => prev ? { ...prev, [sec]: { ...(prev[sec] as object), ...vals } } as ConfigData : prev);
      setExito(sec);
      setTimeout(() => setExito(null), 2500);
    } catch (ex) {
      setErr((ex as Error).message);
    } finally {
      setGuardando(null);
    }
  };

  if (err && !cfg) return <div className="cfg-pagina"><p className="error">{err}</p></div>;
  if (!cfg) return <div className="cfg-pagina"><p className="vacio">Cargando configuración…</p></div>;

  const g = (s: Sec) => guardando === s;
  const ok = (s: Sec) => exito === s;

  return (
    <div className="cfg-pagina">
      <div className="cfg-titulo">
        <h1>Configuración</h1>
        <p className="ayuda">
          Los cambios se guardan en <code>config.local.json</code> y tienen prioridad sobre <code>config.toml</code>.
          Los cambios de audio y búfer toman efecto al reiniciar el agente.
        </p>
      </div>
      {err && <div className="banda error">{err}</div>}

      <IA inicial={cfg.ia} guardando={g("ia")} exito={ok("ia")} onGuardar={v => guardar("ia", v)} />
      <Transcripcion inicial={cfg.transcripcion} guardando={g("transcripcion")} exito={ok("transcripcion")} onGuardar={v => guardar("transcripcion", v)} />
      <General inicial={cfg.general} guardando={g("general")} exito={ok("general")} onGuardar={v => guardar("general", v)} />
      <Audio inicial={cfg.audio} guardando={g("audio")} exito={ok("audio")} onGuardar={v => guardar("audio", v)} />
      <Boveda />
      <Docs />
    </div>
  );
}

function IA({ inicial, guardando, exito, onGuardar }: {
  inicial: ConfigData["ia"]; guardando: boolean; exito: boolean;
  onGuardar: (v: Record<string, unknown>) => void;
}) {
  const [v, setV] = useState({ ...inicial });
  const s = (k: string, val: unknown) => setV(p => ({ ...p, [k]: val }));

  return (
    <div className="cfg-sec">
      <h2>Inteligencia Artificial</h2>
      <p className="cfg-desc">Proveedor que genera las notas y responde preguntas sobre la sesión.</p>

      <div className="cfg-presets">
        {PRESETS_IA.map(p => (
          <button key={p.nombre} className="btn" onClick={() =>
            setV(prev => ({ ...prev, proveedor: p.proveedor, base_url: p.base_url, api_key_env: p.api_key_env, modelo: p.modelo }))
          }>{p.nombre}</button>
        ))}
      </div>

      <label className="cfg-campo">
        Proveedor
        <select value={v.proveedor} onChange={e => s("proveedor", e.target.value)}>
          <option value="ninguno">Sin IA (extrae tareas por reglas, sin modelo)</option>
          <option value="openai_compatible">OpenAI-compatible (Ollama, Groq, OpenAI, LM Studio…)</option>
          <option value="anthropic">Anthropic (Claude)</option>
        </select>
      </label>

      {v.proveedor !== "ninguno" && (
        <>
          <div className="cfg-fila">
            <label className="cfg-campo">
              URL base
              <input value={v.base_url} onChange={e => s("base_url", e.target.value)} placeholder="http://localhost:11434/v1" />
            </label>
            <label className="cfg-campo">
              Modelo
              <input value={v.modelo} onChange={e => s("modelo", e.target.value)} placeholder="(vacío = detectar automáticamente)" />
              <small>vacío = usa el primer modelo disponible</small>
            </label>
          </div>
          <label className="cfg-campo">
            Variable de entorno con la API key
            <input value={v.api_key_env} onChange={e => s("api_key_env", e.target.value)} placeholder="ANTHROPIC_API_KEY" />
            <small>El <em>nombre</em> de la variable, no el valor. Vacío si es local (Ollama, LM Studio).</small>
          </label>
        </>
      )}

      <Btn g={guardando} ok={exito} onClick={() => onGuardar(v)} />
    </div>
  );
}

function Transcripcion({ inicial, guardando, exito, onGuardar }: {
  inicial: ConfigData["transcripcion"]; guardando: boolean; exito: boolean;
  onGuardar: (v: Record<string, unknown>) => void;
}) {
  const [v, setV] = useState({ ...inicial });
  const s = (k: string, val: unknown) => setV(p => ({ ...p, [k]: val }));

  return (
    <div className="cfg-sec">
      <h2>Transcripción (Whisper)</h2>
      <p className="cfg-desc">Convierte el audio a texto. Con motor local no necesitas internet ni API key.</p>

      <div className="cfg-fila">
        <label className="cfg-campo">
          Motor
          <select value={v.motor} onChange={e => s("motor", e.target.value)}>
            <option value="local">Local (faster-whisper, sin internet)</option>
            <option value="api">API (Groq, OpenAI…)</option>
          </select>
        </label>
        <label className="cfg-campo">
          Dispositivo de cómputo
          <select value={v.dispositivo} onChange={e => s("dispositivo", e.target.value)}>
            <option value="auto">auto (GPU si hay, si no CPU)</option>
            <option value="cpu">CPU (siempre)</option>
            <option value="cuda">CUDA / GPU NVIDIA</option>
          </select>
        </label>
      </div>

      {v.motor === "local" && (
        <label className="cfg-campo">
          Modelo Whisper
          <select value={v.modelo_local} onChange={e => s("modelo_local", e.target.value)}>
            {WHISPER.map(m => <option key={m.v} value={m.v}>{m.l}</option>)}
          </select>
          <small>Los modelos se descargan automáticamente en <code>modelos/</code> (disco D:).</small>
        </label>
      )}

      <Btn g={guardando} ok={exito} onClick={() => onGuardar(v)} />
    </div>
  );
}

function General({ inicial, guardando, exito, onGuardar }: {
  inicial: ConfigData["general"]; guardando: boolean; exito: boolean;
  onGuardar: (v: Record<string, unknown>) => void;
}) {
  const [v, setV] = useState({ ...inicial });
  const s = (k: string, val: unknown) => setV(p => ({ ...p, [k]: val }));

  return (
    <div className="cfg-sec">
      <h2>General</h2>
      <p className="cfg-desc">Preferencias de grabación y comportamiento por defecto.</p>

      <div className="cfg-fila">
        <label className="cfg-campo">
          Modo por defecto
          <select value={v.modo_por_defecto} onChange={e => s("modo_por_defecto", e.target.value)}>
            <option value="reunion">Reunión — tareas, decisiones, datos clave</option>
            <option value="clase">Clase — apuntes, TAREA, preguntas de repaso</option>
          </select>
        </label>
        <label className="cfg-campo">
          Idioma de las grabaciones
          <select value={v.idioma} onChange={e => s("idioma", e.target.value)}>
            <option value="es">Español</option>
            <option value="en">English</option>
            <option value="fr">Français</option>
            <option value="pt">Português</option>
            <option value="">Detectar automáticamente</option>
          </select>
        </label>
      </div>

      <label className="cfg-campo">
        Búfer de rescate (minutos)
        <input type="number" min={5} max={240} value={v.minutos_buffer}
          onChange={e => s("minutos_buffer", Number(e.target.value))} />
        <small>
          Cuánto puedes recuperar con <kbd>Ctrl+Alt+R</kbd>. La sesión en sí es <strong>ilimitada</strong>.
          Más minutos = más RAM (cada 30 min usa ~115 MB por fuente de audio).
        </small>
      </label>

      <Btn g={guardando} ok={exito} onClick={() => onGuardar(v)} />
    </div>
  );
}

function NivelAudio({ resultado }: { resultado: ResultadoPrueba | null; cargando: boolean }) {
  if (!resultado) return null;
  const pct = Math.round(resultado.nivel * 100);
  const color = resultado.nivel > 0.3 ? "var(--ok)" : resultado.nivel > 0.05 ? "var(--aviso)" : "var(--acento)";
  return (
    <div className="cfg-nivel">
      <div className="cfg-nivel-barra">
        <div style={{ width: `${pct}%`, background: color }} />
      </div>
      <span className="cfg-nivel-txt" style={{ color: resultado.ok && resultado.nivel > 0.3 ? "var(--ok)" : resultado.nivel > 0.05 ? "var(--aviso)" : "var(--acento)" }}>
        {resultado.mensaje}
      </span>
    </div>
  );
}

function SelectorDispositivo({
  tipo, titulo, valor, onChange,
}: {
  tipo: "microfono" | "salida";
  titulo: string;
  valor: string;
  onChange: (v: string) => void;
}) {
  const [lista, setLista] = useState<ListaDispositivos | null>(null);
  const [cargando, setCargando] = useState(false);
  const [probando, setProbando] = useState(false);
  const [resultado, setResultado] = useState<ResultadoPrueba | null>(null);

  const detectar = async () => {
    setCargando(true);
    setResultado(null);
    try {
      const d = await api.dispositivos();
      setLista(d);
    } finally {
      setCargando(false);
    }
  };

  const probar = async () => {
    setProbando(true);
    setResultado(null);
    try {
      const r = await api.probarDispositivo(tipo, valor, 3);
      setResultado(r);
    } catch (ex) {
      setResultado({ ok: false, nivel: 0, mensaje: (ex as Error).message });
    } finally {
      setProbando(false);
    }
  };

  // Para salida mostramos los loopbacks (lo que realmente graba el sistema) + salidas como referencia
  const opciones = lista
    ? tipo === "microfono"
      ? lista.micros
      : lista.loopbacks?.length
        ? lista.loopbacks
        : lista.salidas
    : [];
  const defecto = lista ? (tipo === "microfono" ? lista.default_mic : lista.default_salida) : "";

  return (
    <div className="cfg-campo">
      <div className="cfg-disp-header">
        <span>{titulo}</span>
        <button className="btn" style={{ fontSize: 12, padding: "3px 10px" }} disabled={cargando} onClick={detectar}>
          {cargando ? "Detectando…" : "Detectar dispositivos"}
        </button>
      </div>

      <input
        value={valor}
        onChange={e => onChange(e.target.value)}
        placeholder={tipo === "microfono" ? "(vacío = predeterminado de Windows)" : "todos"}
      />

      {lista && lista.error && (
        <small style={{ color: "var(--acento)" }}>Error al leer dispositivos: {lista.error}</small>
      )}

      {opciones.length > 0 && (
        <div className="cfg-disp-lista">
          {opciones.map(nombre => (
            <button
              key={nombre}
              className={`cfg-disp-item${valor && nombre.toLowerCase().includes(valor.toLowerCase()) ? " activo" : ""}${nombre === defecto ? " defecto" : ""}`}
              onClick={() => { onChange(nombre.slice(0, 40)); setResultado(null); }}
              title={nombre}
            >
              <span className="cfg-disp-nombre">{nombre}</span>
              {nombre === defecto && <span className="cfg-disp-tag">predeterminado</span>}
            </button>
          ))}
          {tipo === "salida" && (
            <button
              className={`cfg-disp-item${valor === "todos" ? " activo" : ""}`}
              onClick={() => { onChange("todos"); setResultado(null); }}
            >
              <span className="cfg-disp-nombre">todos (mezcla todas las salidas)</span>
              <span className="cfg-disp-tag">recomendado</span>
            </button>
          )}
        </div>
      )}

      <div className="cfg-disp-acciones">
        <button className="btn" disabled={probando} onClick={probar}>
          {probando
            ? <><span className="girando" style={{ display: "inline-block", marginRight: 6 }} />Grabando 3 s…</>
            : "Probar (3 s)"}
        </button>
        {tipo === "microfono" && (
          <small>Habla mientras se graba para ver el nivel.</small>
        )}
        {tipo === "salida" && (
          <small>Reproduce algo en el PC mientras se graba.</small>
        )}
      </div>

      {probando && (
        <div className="cfg-nivel">
          <div className="cfg-nivel-barra"><div style={{ width: "100%", background: "var(--acento-2)", animation: "carga 3s linear" }} /></div>
          <span className="cfg-nivel-txt">Grabando…</span>
        </div>
      )}
      <NivelAudio resultado={resultado} cargando={probando} />
    </div>
  );
}

function Audio({ inicial, guardando, exito, onGuardar }: {
  inicial: ConfigData["audio"]; guardando: boolean; exito: boolean;
  onGuardar: (v: Record<string, unknown>) => void;
}) {
  const [v, setV] = useState({ ...inicial });
  const s = (k: string, val: unknown) => setV(p => ({ ...p, [k]: val }));

  return (
    <div className="cfg-sec">
      <h2>Audio</h2>
      <p className="cfg-desc">
        Fuentes de captura. Usa <strong>Detectar dispositivos</strong> para ver los disponibles en tu equipo y
        <strong> Probar</strong> para verificar que captura correctamente. Los cambios toman efecto al reiniciar el agente.
      </p>

      <div className="cfg-checks" style={{ marginBottom: 16 }}>
        <label><input type="checkbox" checked={!!v.grabar_microfono} onChange={e => s("grabar_microfono", e.target.checked)} /> Grabar micrófono (tu voz)</label>
        <label><input type="checkbox" checked={!!v.grabar_sistema} onChange={e => s("grabar_sistema", e.target.checked)} /> Grabar audio del sistema (reuniones, videos, música)</label>
        <label><input type="checkbox" checked={!!v.quitar_eco} onChange={e => s("quitar_eco", e.target.checked)} /> Quitar eco (activa si no usas auriculares)</label>
      </div>

      <SelectorDispositivo
        tipo="microfono"
        titulo="Micrófono (entrada)"
        valor={v.microfono}
        onChange={val => s("microfono", val)}
      />

      <SelectorDispositivo
        tipo="salida"
        titulo="Audio del sistema (loopback — lo que suena en el PC)"
        valor={v.parlantes}
        onChange={val => s("parlantes", val)}
      />

      <Btn g={guardando} ok={exito} onClick={() => onGuardar(v)} />
    </div>
  );
}

function Docs() {
  return (
    <div className="cfg-sec cfg-docs">
      <h2>Documentación y referencia</h2>
      <p className="cfg-desc">Guía rápida de uso.</p>

      <h3>Atajos de teclado (desde cualquier ventana)</h3>
      <div className="cfg-atajos">
        {[
          { teclas: ["Ctrl", "Alt", "R"], desc: "Rescatar los últimos N min y continuar grabando" },
          { teclas: ["Ctrl", "Alt", "N"], desc: "Iniciar nueva sesión desde ahora" },
          { teclas: ["Ctrl", "Alt", "S"], desc: "Detener sesión y generar notas" },
        ].map(a => (
          <div key={a.desc} className="cfg-atajo">
            <span>{a.desc}</span>
            <span className="cfg-atajo-teclas">
              {a.teclas.map((t, i) => (
                <span key={i}><kbd>{t}</kbd>{i < a.teclas.length - 1 ? "+" : ""}</span>
              ))}
            </span>
          </div>
        ))}
      </div>

      <h3>Modos de grabación</h3>
      <ul>
        <li><strong>Reunión:</strong> genera tareas ejecutables con quién las pidió, plazo y marca de tiempo [mm:ss].</li>
        <li><strong>Clase:</strong> genera apuntes, definiciones clave, TAREA con fecha de entrega y preguntas de repaso.</li>
      </ul>

      <h3>Flujo de trabajo</h3>
      <ol>
        <li>El agente graba siempre en segundo plano (búfer circular).</li>
        <li>Al inicio de algo importante: <kbd>Ctrl+Alt+R</kbd> rescata lo ya dicho, o <kbd>Ctrl+Alt+N</kbd> graba desde ahora.</li>
        <li>Al terminar: <kbd>Ctrl+Alt+S</kbd>. Se transcribe y generan notas automáticamente.</li>
        <li>Las notas aparecen aquí. Usa <strong>Preguntar a la IA</strong> en cada sesión para consultas adicionales.</li>
      </ol>

      <h3>Archivos generados por sesión</h3>
      <ul>
        <li><code>grabaciones/YYYY-MM-DD_HHmm_modo/</code></li>
        <li><code>sesion.json</code> — metadatos (estado, duración, hablantes)</li>
        <li><code>notas.md</code> — tareas, resumen y datos clave generados por IA</li>
        <li><code>transcripcion.md / .srt / .json</code> — texto completo con marcas de tiempo</li>
        <li><code>grabacion.mp4</code> — video + audio mezclado</li>
      </ul>

      <h3>Rutas del proyecto</h3>
      <ul>
        <li>Config base: <code>config.toml</code></li>
        <li>Config UI: <code>config.local.json</code> (sobreescribe config.toml)</li>
        <li>Grabaciones: <code>grabaciones/</code></li>
        <li>Modelos Whisper: <code>modelos/</code></li>
        <li>Log del agente: <code>grabaciones/escucha.log</code></li>
      </ul>

      <h3>Integración con IA externa</h3>
      <ul>
        <li><strong>Claude (Anthropic):</strong> configura el proveedor arriba con <code>ANTHROPIC_API_KEY</code>.</li>
        <li><strong>Desde Claude Code:</strong> abre las notas de la sesión y usa los MCP de GitHub, Notion, etc. para crear issues o guardar apuntes.</li>
        <li><strong>Ollama:</strong> instala un modelo con <code>ollama pull llama3.1:8b</code> y usa el preset "Ollama (local)".</li>
      </ul>
    </div>
  );
}
