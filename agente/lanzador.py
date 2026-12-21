"""Ícono del escritorio: un doble clic abre Escucha Local; si ya está abierta, la cierra o la muestra.

  pythonw agente/lanzador.py                    lo que hace el ícono
  python  agente/lanzador.py --crear-acceso     crea el ícono (también: `instalar acceso`)
"""
from __future__ import annotations

import ctypes
import json
import os
import subprocess
import sys
import threading
import time
import urllib.request
import webbrowser

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)

from nucleo.config import cargar_config  # noqa: E402

NOMBRE_ACCESO = "Escucha Local.lnk"
ICONO = os.path.join(RAIZ, "frontend", "public", "favicon.ico")
_abrir = urllib.request.build_opener(urllib.request.ProxyHandler({})).open


# ---------------------------------------------------------------------
#  Acceso directo
# ---------------------------------------------------------------------
def escritorio() -> str:
    """El escritorio real del usuario (puede estar dentro de OneDrive)."""
    ruta = ctypes.create_unicode_buffer(260)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0x10, None, 0, ruta)  # CSIDL_DESKTOPDIRECTORY
    return ruta.value or os.path.join(os.path.expanduser("~"), "Desktop")


def ruta_acceso(carpeta: str | None = None) -> str:
    return os.path.join(carpeta or escritorio(), NOMBRE_ACCESO)


_PS = """$a = (New-Object -ComObject WScript.Shell).CreateShortcut($env:EL_LNK)
$a.TargetPath = $env:EL_DESTINO
$a.Arguments = $env:EL_ARGS
$a.WorkingDirectory = $env:EL_RAIZ
$a.IconLocation = $env:EL_ICONO
$a.Description = 'Abrir o cerrar Escucha Local'
$a.Save()"""


def crear_acceso(carpeta: str | None = None) -> str:
    pythonw = os.path.join(RAIZ, ".venv", "Scripts", "pythonw.exe")
    if not os.path.isfile(pythonw):
        pythonw = os.path.join(os.path.dirname(sys.executable), "pythonw.exe")
    destino = ruta_acceso(carpeta)
    entorno = {**os.environ, "EL_LNK": destino, "EL_DESTINO": pythonw, "EL_RAIZ": RAIZ,
               "EL_ARGS": f'"{os.path.abspath(__file__)}"', "EL_ICONO": ICONO}
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", _PS], env=entorno, check=True)
    return destino


# ---------------------------------------------------------------------
#  Abrir y cerrar
# ---------------------------------------------------------------------
def url_agente() -> str:
    return f"http://127.0.0.1:{cargar_config()['agente'].get('puerto', 8765)}"


def vivo(url: str) -> bool:
    try:
        with _abrir(url + "/api/salud", timeout=1.5) as r:
            return bool(json.load(r).get("ok"))
    except Exception:  # noqa: BLE001
        return False


def pedir_cierre(url: str) -> None:
    peticion = urllib.request.Request(url + "/api/salir", data=b"{}", method="POST",
                                      headers={"Content-Type": "application/json"})
    with _abrir(peticion, timeout=10):
        pass


def arrancar() -> subprocess.Popen:
    """El mismo arranque de iniciar_todo.bat, con su consola minimizada."""
    info = subprocess.STARTUPINFO()
    info.dwFlags = subprocess.STARTF_USESHOWWINDOW
    info.wShowWindow = 7  # minimizada y sin quitar el foco
    return subprocess.Popen(["cmd.exe", "/c", os.path.join(RAIZ, "iniciar_todo.bat")], cwd=RAIZ,
                            env={**os.environ, "ESCUCHA_ATAJO": "1"}, startupinfo=info,
                            creationflags=subprocess.CREATE_NEW_CONSOLE)


def _ventana(texto: str):
    import tkinter as tk

    v = tk.Tk()
    v.title("Escucha Local")
    v.resizable(False, False)
    v.attributes("-topmost", True)
    try:
        v.iconbitmap(ICONO)
    except tk.TclError:
        pass
    etiqueta = tk.Label(v, text=texto, font=("Segoe UI", 11), padx=28, pady=18, justify="center")
    etiqueta.pack()
    fila = tk.Frame(v, padx=16, pady=12)
    fila.pack()
    v.eval("tk::PlaceWindow . center")
    return v, etiqueta, fila


def _boton(fila, texto: str, accion):
    import tkinter as tk

    b = tk.Button(fila, text=texto, command=accion, font=("Segoe UI", 10), width=14)
    b.pack(side="left", padx=4)
    return b


def ventana_abierta(url: str) -> None:
    v, etiqueta, fila = _ventana("Escucha Local está abierta.")
    botones = []

    def mostrar():
        webbrowser.open(url + "/sesiones")
        v.destroy()

    def esperar_cierre():
        if vivo(url):
            v.after(700, esperar_cierre)
        else:
            v.destroy()

    def cerrar():
        for b in botones:
            b.config(state="disabled")
        etiqueta.config(text="Guardando y cerrando…")
        try:
            pedir_cierre(url)
        except Exception as ex:  # noqa: BLE001
            etiqueta.config(text=f"No pude cerrarla:\n{ex}")
            botones[-1].config(state="normal")
            return
        v.after(700, esperar_cierre)

    botones += [_boton(fila, "Abrir", mostrar), _boton(fila, "Cerrar la app", cerrar),
                _boton(fila, "Cancelar", v.destroy)]
    v.mainloop()


def ventana_arranque(url: str) -> None:
    proceso = arrancar()
    v, etiqueta, fila = _ventana("Abriendo Escucha Local…\nLa primera vez puede tardar unos minutos.")
    _boton(fila, "Ocultar", v.withdraw)
    limite = time.time() + 900

    def revisar():
        # la consulta va en otro hilo para que la ventana no se congele
        listo = threading.Event()
        threading.Thread(target=lambda: vivo(url) and listo.set(), daemon=True).start()

        def decidir():
            if listo.is_set():
                v.destroy()  # el agente abre el navegador
            elif proceso.poll() is not None or time.time() > limite:
                v.deiconify()
                etiqueta.config(text="No pudo arrancar.\nRevisa la ventana minimizada «Escucha Local».")
            else:
                v.after(200, revisar)
        v.after(1800, decidir)

    revisar()
    v.mainloop()


def main() -> None:
    url = url_agente()
    if vivo(url):
        return ventana_abierta(url)
    # un segundo doble clic mientras arranca no debe lanzar otro agente
    ctypes.windll.kernel32.CreateMutexW(None, False, "EscuchaLocal.Lanzador")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        v, _, fila = _ventana("Ya se está abriendo, espera un momento.")
        _boton(fila, "Aceptar", v.destroy)
        return v.mainloop()
    ventana_arranque(url)


if __name__ == "__main__":
    if "--crear-acceso" in sys.argv:
        print(f"✔ Ícono creado: {crear_acceso()}")
    else:
        main()
