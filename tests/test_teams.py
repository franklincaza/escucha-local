"""Importación de transcripciones de Teams. Ejecutar: python -m unittest discover tests"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import unittest
import zipfile

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ, os.path.join(RAIZ, "agente")]

from nucleo import procesar, teams  # noqa: E402
from nucleo.config import leer_sesion  # noqa: E402
from subida import leer_formulario  # noqa: E402

VTT = """WEBVTT

a1b2/1-0
00:00:03.210 --> 00:00:05.890
<v Laura Gómez>Franklin, necesito el informe</v>

00:00:06.000 --> 00:00:09.000
<v Laura Gómez>para el viernes &amp; sin falta.</v>

01:02:03.000 --> 01:02:05.000
<v Franklin Ramírez>Listo,
yo lo envío.</v>
""".encode()

CFG = {"general": {"idioma": "es"}, "transcripcion": {}, "ia": {"proveedor": "ninguno"},
       "hablantes": {"nombre_yo": "Yo", "nombre_teams": "franklin ramirez"}, "audio": {}}


def docx(*parrafos: str) -> bytes:
    """Un .docx mínimo; "\\n" dentro de un párrafo es un salto de línea, como exporta Teams."""
    cuerpo = ""
    for p in parrafos:
        corridas = "<w:br/>".join(f'<w:t xml:space="preserve">{x}</w:t>' for x in p.split("\n"))
        cuerpo += f"<w:p><w:r>{corridas}</w:r></w:p>"
    xml = ('<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
           f"<w:body>{cuerpo}</w:body></w:document>")
    salida = io.BytesIO()
    with zipfile.ZipFile(salida, "w") as z:
        z.writestr("word/document.xml", xml)
    return salida.getvalue()


class Lectura(unittest.TestCase):
    def test_vtt(self):
        segs = teams.leer("r.vtt", VTT)
        self.assertEqual([s["quien"] for s in segs], ["Laura Gómez", "Laura Gómez", "Franklin Ramírez"])
        self.assertEqual(segs[1]["texto"], "para el viernes & sin falta.")
        self.assertEqual(segs[2]["ini"], 3723.0)
        self.assertEqual(segs[2]["texto"], "Listo, yo lo envío.")

    def test_docx_nombre_y_hora(self):
        segs = teams.leer("r.docx", docx(
            "Reunión semanal", "15 de diciembre de 2026", "45m 2s",
            "Laura Gómez   0:03\nHola a todos.\nNos vemos a las 3:00",
            "\nFranklin Ramírez 1:02:03\nListo.",
            "Laura Gómez detuvo la transcripción"))
        self.assertEqual([(s["quien"], s["ini"], s["fin"]) for s in segs],
                         [("Laura Gómez", 3.0, 3723.0), ("Franklin Ramírez", 3723.0, 3723.4)])
        self.assertEqual(segs[0]["texto"], "Hola a todos. Nos vemos a las 3:00")

    def test_docx_con_flechas(self):
        segs = teams.leer("r.docx", docx("0:0:3.0 --> 0:0:5.5", "Laura Gómez", "Hola.",
                                         "0:0:6.0 --> 0:0:7.0\nFranklin\nBuenas."))
        self.assertEqual([(s["quien"], s["texto"], s["fin"]) for s in segs],
                         [("Laura Gómez", "Hola.", 5.5), ("Franklin", "Buenas.", 7.0)])

    def test_archivos_que_no_sirven(self):
        for nombre, datos in (("r.docx", b"no es un zip"), ("r.docx", docx("Un documento cualquiera")),
                              ("r.vtt", b"WEBVTT\n"), ("r.pdf", b"x")):
            with self.subTest(nombre=nombre, datos=datos[:12]), self.assertRaises(teams.ErrorTeams):
                teams.leer(nombre, datos)


class Sesion(unittest.TestCase):
    def test_importar_y_procesar(self):
        with tempfile.TemporaryDirectory() as base:
            nombre = "Comité de ventas-20261215_140000-Meeting Recording.vtt"
            sid = teams.crear_sesion(base, nombre, VTT)
            carpeta = os.path.join(base, sid)
            self.assertEqual(sid, "2026-12-15_1400_reunion_teams")
            self.assertEqual(leer_sesion(carpeta)["titulo"], "Comité de ventas")
            procesar.procesar_sesion(carpeta, CFG)
            self.assertEqual(leer_sesion(carpeta)["estado"], "listo")
            with open(os.path.join(carpeta, "transcripcion.json"), encoding="utf-8") as f:
                segs = json.load(f)["segmentos"]
            self.assertEqual([s["quien"] for s in segs], ["Laura Gómez", "Yo"])
            with open(os.path.join(carpeta, "notas.md"), encoding="utf-8") as f:
                self.assertIn("necesito el informe", f.read())

    def test_archivo_malo_no_deja_carpeta(self):
        with tempfile.TemporaryDirectory() as base:
            with self.assertRaises(teams.ErrorTeams):
                teams.crear_sesion(base, "r.vtt", b"WEBVTT\n")
            self.assertEqual(os.listdir(base), [])


class Formulario(unittest.TestCase):
    def test_campos_y_archivo(self):
        datos = bytes(range(256)) * 5000 + b"\r\n"
        cuerpo = (b'--XX\r\nContent-Disposition: form-data; name="archivo"; filename="Reuni\xc3\xb3n.vtt"\r\n'
                  b"Content-Type: text/vtt\r\n\r\n" + datos +
                  b'\r\n--XX\r\nContent-Disposition: form-data; name="modo"\r\n\r\nreunion\r\n--XX--\r\n')
        salida = io.BytesIO()
        campos, nombre = leer_formulario(io.BytesIO(cuerpo), "multipart/form-data; boundary=XX",
                                         len(cuerpo), salida)
        self.assertEqual((campos, nombre), ({"modo": "reunion"}, "Reunión.vtt"))
        self.assertEqual(salida.getvalue(), datos)


if __name__ == "__main__":
    unittest.main()
