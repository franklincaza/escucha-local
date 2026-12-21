"""Bóveda: el historial completo en UN archivo cifrado (SQLCipher), como un .kdbx de KeePass.

grabaciones/ sigue siendo el área de trabajo; la bóveda es la copia portátil: te llevas
el archivo a otra máquina, lo abres con tu contraseña y restauras las sesiones.
La contraseña nunca se escribe en disco: solo vive en memoria mientras el programa corre.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import threading
import time
from contextlib import contextmanager

from nucleo import chat
from nucleo.config import leer_sesion

EXTENSION = ".escucha"
TROZO = 1 << 20          # los archivos se guardan en trozos de 1 MB (video incluido)
MIN_CLAVE = 8
_SID_OK = re.compile(r"^\w[\w\-. ]*$")
_LOCK = threading.RLock()

_ESQUEMA = """
CREATE TABLE IF NOT EXISTS info (clave TEXT PRIMARY KEY, valor TEXT);
CREATE TABLE IF NOT EXISTS sesiones (
    id TEXT PRIMARY KEY, titulo TEXT, modo TEXT, inicio REAL, duracion REAL,
    huella TEXT, guardado REAL);
CREATE TABLE IF NOT EXISTS archivos (
    sesion TEXT, nombre TEXT, mtime REAL, PRIMARY KEY (sesion, nombre));
CREATE TABLE IF NOT EXISTS trozos (
    sesion TEXT, nombre TEXT, n INTEGER, datos BLOB, PRIMARY KEY (sesion, nombre, n));
CREATE TABLE IF NOT EXISTS chats (id TEXT PRIMARY KEY, sesion TEXT, actualizado REAL, datos TEXT);
"""


class ErrorBoveda(Exception):
    """Error con un mensaje apto para mostrar al usuario."""


@contextmanager
def _abrir(ruta: str, clave: str, crear: bool = False):
    try:
        import sqlcipher3
    except ImportError:
        raise ErrorBoveda("Falta el cifrado. Ejecuta instalar.bat y reinicia el agente.") from None
    if not crear and not os.path.isfile(ruta):
        raise ErrorBoveda(f"No existe el archivo: {ruta}")
    with _LOCK:
        con = sqlcipher3.connect(ruta)
        try:
            con.execute("PRAGMA cipher_log_level = NONE")  # sin ruido si la clave es mala
            con.execute("PRAGMA key = '{}'".format(clave.replace("'", "''")))
            try:
                con.execute("SELECT count(*) FROM sqlite_master").fetchone()
            except sqlcipher3.DatabaseError:
                raise ErrorBoveda("Contraseña incorrecta o el archivo no es una bóveda.") from None
            yield con
        finally:
            con.close()


def crear(ruta: str, clave: str) -> None:
    if len(clave) < MIN_CLAVE:
        raise ErrorBoveda(f"La contraseña debe tener al menos {MIN_CLAVE} caracteres.")
    if os.path.exists(ruta):
        raise ErrorBoveda("Ya existe un archivo ahí. Usa «Abrir» o elige otro nombre.")
    os.makedirs(os.path.dirname(ruta) or ".", exist_ok=True)
    with _abrir(ruta, clave, crear=True) as con:
        con.executescript(_ESQUEMA)
        con.execute("INSERT INTO info VALUES ('formato', '1')")
        con.commit()


def comprobar(ruta: str, clave: str) -> None:
    with _abrir(ruta, clave) as con:
        if not con.execute("SELECT 1 FROM sqlite_master WHERE name='info'").fetchone():
            raise ErrorBoveda("El archivo no es una bóveda de Escucha Local.")


def listar(ruta: str, clave: str) -> list[dict]:
    with _abrir(ruta, clave) as con:
        filas = con.execute("SELECT id, titulo, modo, inicio, duracion FROM sesiones ORDER BY inicio DESC")
        return [dict(zip(("id", "titulo", "modo", "inicio", "duracion"), f)) for f in filas]


def _archivos_de(carpeta: str) -> list[tuple[str, int, float]]:
    return sorted((e.name, e.stat().st_size, e.stat().st_mtime) for e in os.scandir(carpeta)
                  if e.is_file() and not e.name.endswith((".tmp", ".txt")))


def guardar(ruta: str, clave: str, base: str) -> int:
    """Copia a la bóveda las sesiones nuevas o modificadas. No borra las que falten en este PC."""
    guardadas = 0
    with _abrir(ruta, clave) as con:
        con.executescript(_ESQUEMA)  # las bóvedas anteriores no tienen la tabla de chats
        _guardar_chats(con, base)
        for sid in sorted(os.listdir(base)):
            carpeta = os.path.join(base, sid)
            if not _SID_OK.match(sid) or not os.path.isfile(os.path.join(carpeta, "sesion.json")):
                continue
            try:
                meta = leer_sesion(carpeta)
                if meta.get("estado") == "procesando":
                    continue
                archivos = _archivos_de(carpeta)
                huella = json.dumps([[n, t, int(m)] for n, t, m in archivos])
                previa = con.execute("SELECT huella FROM sesiones WHERE id=?", (sid,)).fetchone()
                if previa and previa[0] == huella:
                    continue
                with con:  # una transacción por sesión: queda entera o no queda
                    con.execute("DELETE FROM archivos WHERE sesion=?", (sid,))
                    con.execute("DELETE FROM trozos WHERE sesion=?", (sid,))
                    for nombre, _, mtime in archivos:
                        con.execute("INSERT INTO archivos VALUES (?,?,?)", (sid, nombre, mtime))
                        with open(os.path.join(carpeta, nombre), "rb") as f:
                            n = 0
                            while bloque := f.read(TROZO):
                                con.execute("INSERT INTO trozos VALUES (?,?,?,?)", (sid, nombre, n, bloque))
                                n += 1
                    con.execute("INSERT OR REPLACE INTO sesiones VALUES (?,?,?,?,?,?,?)",
                                (sid, meta.get("titulo") or sid, meta.get("modo"), meta.get("inicio"),
                                 meta.get("duracion"), huella, time.time()))
                guardadas += 1
            except OSError as e:  # archivo en uso o recién movido: se reintenta en la próxima pasada
                print(f"[aviso] No pude guardar {sid} en la bóveda: {e}")
    return guardadas


def _guardar_chats(con, base: str) -> None:
    previos = dict(con.execute("SELECT id, actualizado FROM chats").fetchall())
    with con:
        for c in chat.todos(base):
            if previos.get(c["id"], -1) < c["actualizado"]:
                con.execute("INSERT OR REPLACE INTO chats VALUES (?,?,?,?)",
                            (c["id"], c.get("sesion"), c["actualizado"], json.dumps(c, ensure_ascii=False)))


def _restaurar_chats(con, base: str) -> None:
    if not con.execute("SELECT 1 FROM sqlite_master WHERE name='chats'").fetchone():
        return
    carpeta = os.path.join(base, chat.CARPETA)
    for chat_id, datos in con.execute("SELECT id, datos FROM chats").fetchall():
        destino = os.path.join(carpeta, f"{chat_id}.json")
        if not re.fullmatch(r"[0-9a-f]{32}", chat_id) or os.path.exists(destino):
            continue
        os.makedirs(carpeta, exist_ok=True)
        with open(destino, "w", encoding="utf-8") as f:
            f.write(datos)


def borrar_chat(ruta: str, clave: str, chat_id: str) -> None:
    with _abrir(ruta, clave) as con, con:
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='chats'").fetchone():
            con.execute("DELETE FROM chats WHERE id=?", (chat_id,))


def borrar(ruta: str, clave: str, sid: str) -> None:
    """Quita una sesión de la bóveda (al borrarla en la app)."""
    with _abrir(ruta, clave) as con, con:
        tablas = [("trozos", "sesion"), ("archivos", "sesion"), ("sesiones", "id")]
        if con.execute("SELECT 1 FROM sqlite_master WHERE name='chats'").fetchone():
            tablas.append(("chats", "sesion"))
        for tabla, columna in tablas:
            con.execute(f"DELETE FROM {tabla} WHERE {columna}=?", (sid,))


def _nombre_seguro(nombre: str) -> bool:
    """El archivo importado puede venir de cualquier parte: nada de rutas dentro de los nombres."""
    return bool(_SID_OK.match(nombre)) and nombre == os.path.basename(nombre) and ".." not in nombre


def restaurar(ruta: str, clave: str, base: str) -> int:
    """Extrae a grabaciones/ las sesiones que no existan. Nunca sobrescribe una local."""
    restauradas = 0
    with _abrir(ruta, clave) as con:
        _restaurar_chats(con, base)
        for (sid,) in con.execute("SELECT id FROM sesiones").fetchall():
            destino = os.path.join(base, sid)
            if not _nombre_seguro(sid) or os.path.exists(destino):
                continue
            temporal = os.path.join(base, ".restaurando", sid)
            shutil.rmtree(temporal, ignore_errors=True)
            os.makedirs(temporal)
            try:
                for nombre, mtime in con.execute(
                        "SELECT nombre, mtime FROM archivos WHERE sesion=?", (sid,)).fetchall():
                    if not _nombre_seguro(nombre):
                        continue
                    salida = os.path.join(temporal, nombre)
                    with open(salida, "wb") as f:
                        for (datos,) in con.execute(
                                "SELECT datos FROM trozos WHERE sesion=? AND nombre=? ORDER BY n", (sid, nombre)):
                            f.write(datos)
                    os.utime(salida, (mtime, mtime))
                os.rename(temporal, destino)
                restauradas += 1
            finally:
                shutil.rmtree(temporal, ignore_errors=True)
    return restauradas


@contextmanager
def en_reposo():
    """Mientras dure, nadie escribe en la bóveda (para descargar una copia íntegra)."""
    with _LOCK:
        yield
