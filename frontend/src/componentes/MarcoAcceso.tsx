import type { ReactNode } from "react";
import { BotonTema, Logo } from "../tema";

/** Marco de las pantallas previas a entrar: tarjeta centrada, igual en PC y celular. */
export function MarcoAcceso({ titulo, subtitulo, children }: { titulo: string; subtitulo: ReactNode; children: ReactNode }) {
  return (
    <main className="acceso">
      <BotonTema className="btn tema-flotante" />
      <section className="acceso-tarjeta">
        <header className="acceso-cab">
          <Logo className="logo-portada" alt="Escucha Local" />
          <h1>{titulo}</h1>
          <p>{subtitulo}</p>
        </header>
        {children}
      </section>
      <p className="acceso-pie">🔒 Solo para ti · tus grabaciones se quedan en tu PC</p>
    </main>
  );
}
