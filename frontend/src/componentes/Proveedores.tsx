/** Inicio de sesión con terceros: todavía no existe; los botones quedan deshabilitados. */
const PROVEEDORES = [
  {
    nombre: "Google",
    icono: (
      <>
        <path fill="#4285F4" d="M22.6 12.2c0-.8-.1-1.500-.2-2.200H12v4.200h5.900a5 5 0 0 1-2.2 3.300v2.800h3.600c2.100-1.900 3.3-4.800 3.300-8.100Z" />
        <path fill="#34A853" d="M12 23c3 0 5.400-1 7.300-2.700l-3.600-2.800c-1 .7-2.300 1.100-3.700 1.100-2.900 0-5.300-1.900-6.200-4.500H2.100v2.900A11 11 0 0 0 12 23Z" />
        <path fill="#FBBC05" d="M5.8 14.100a6.600 6.600 0 0 1 0-4.200V7H2.1a11 11 0 0 0 0 9.900l3.700-2.8Z" />
        <path fill="#EA4335" d="M12 5.400c1.600 0 3.100.6 4.200 1.600l3.200-3.2A11 11 0 0 0 2.100 7l3.700 2.900C6.700 7.300 9.100 5.400 12 5.400Z" />
      </>
    ),
  },
  {
    nombre: "Microsoft",
    icono: (
      <>
        <path fill="#F25022" d="M2 2h9.5v9.5H2z" />
        <path fill="#7FBA00" d="M12.5 2H22v9.5h-9.5z" />
        <path fill="#00A4EF" d="M2 12.5h9.5V22H2z" />
        <path fill="#FFB900" d="M12.5 12.5H22V22h-9.5z" />
      </>
    ),
  },
  {
    nombre: "GitHub",
    icono: (
      <path
        fill="currentColor"
        d="M12 1.5a10.500 10.500 0 0 0-3.3 20.500c.5.1.7-.2.7-.5v-1.800c-2.9.6-3.5-1.4-3.5-1.4-.5-1.2-1.2-1.500-1.2-1.500-1-.7.1-.6.1-.6 1 .1 1.6 1.1 1.6 1.100.9 1.6 2.4 1.100 3 .9.1-.7.4-1.100.7-1.400-2.300-.3-4.800-1.2-4.800-5.2 0-1.100.4-2.100 1.100-2.800-.1-.3-.5-1.300.1-2.800 0 0 .9-.3 2.9 1.100a10 10 0 0 1 5.2 0c2-1.400 2.9-1.100 2.900-1.100.6 1.500.2 2.500.1 2.800.7.7 1.100 1.700 1.100 2.800 0 4-2.5 4.9-4.800 5.200.4.3.7.9.7 1.900v2.800c0 .3.2.6.7.5A10.500 10.500 0 0 0 12 1.5Z"
      />
    ),
  },
];

export function Proveedores() {
  return (
    <div className="proveedores">
      <p className="separador"><span>o continúa con</span></p>
      {PROVEEDORES.map((p) => (
        <button key={p.nombre} type="button" className="btn proveedor" disabled title="Disponible próximamente">
          <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">{p.icono}</svg>
          Continuar con {p.nombre}
          <small>Pronto</small>
        </button>
      ))}
    </div>
  );
}
