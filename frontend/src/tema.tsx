import { useEffect, useState } from "react";

/** Tema de la interfaz: sigue a Windows ("auto") o queda fijo en claro u oscuro. */
type Tema = "auto" | "claro" | "oscuro";
const SIGUIENTE: Record<Tema, Tema> = { auto: "claro", claro: "oscuro", oscuro: "auto" };
const NOMBRE: Record<Tema, string> = { auto: "◐ Auto", claro: "☀ Claro", oscuro: "☾ Oscuro" };

export function BotonTema({ className }: { className?: string }) {
  const [tema, setTema] = useState<Tema>(() => (localStorage.getItem("tema") as Tema) || "auto");

  useEffect(() => {
    const sistema = matchMedia("(prefers-color-scheme: dark)");
    const aplicar = () => {
      const oscuro = tema === "oscuro" || (tema === "auto" && sistema.matches);
      document.documentElement.dataset.tema = oscuro ? "oscuro" : "claro";
    };
    localStorage.setItem("tema", tema);
    aplicar();
    sistema.addEventListener("change", aplicar);
    return () => sistema.removeEventListener("change", aplicar);
  }, [tema]);

  return (
    <button type="button" className={className} title="Cambiar tema" onClick={() => setTema(SIGUIENTE[tema])}>
      {NOMBRE[tema]}
    </button>
  );
}

export function Logo({ className, alt = "" }: { className: string; alt?: string }) {
  return (
    <>
      <img className={`${className} logo-claro`} src="/logo-claro.svg" alt={alt} />
      <img className={`${className} logo-oscuro`} src="/logo-oscuro.svg" alt={alt} />
    </>
  );
}
