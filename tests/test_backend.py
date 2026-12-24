"""Backend FastAPI y transcripción local con Whisper falso (sin modelos ni GPU).

Si `fastapi` no está instalado (el .venv del agente no lo trae), las pruebas de la API se omiten.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile
import types
import unittest
import wave
from unittest import mock

import numpy as np

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ]

from nucleo import procesar  # noqa: E402

try:
    from fastapi.testclient import TestClient
    from backend import api
    HAY_FASTAPI = True
except ImportError:  # pragma: no cover
    HAY_FASTAPI = False


def _wav(ruta: str, segundos: float = 2.0):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes((np.ones(int(16000 * segundos)) * 3000).astype(np.int16).tobytes())


def _whisper_falso(segmentos, fallo_en_cuda: bool = False):
    """Módulo faster_whisper falso. `fallo_en_cuda` simula la falta de cuBLAS/cuDNN."""
    creados: list = []

    class WhisperModel:
        def __init__(self, nombre, device="cpu", compute_type="int8", download_root=None):
            self.device = device
            creados.append(self)

        def transcribe(self, audio, **kw):
            if fallo_en_cuda and self.device == "cuda":
                raise RuntimeError("Library cublas64_12.dll is not found")
            assert isinstance(audio, np.ndarray), "a Whisper se le pasa el audio cargado, no la ruta"
            return iter([types.SimpleNamespace(start=a, end=b, text=t) for a, b, t in segmentos]), None

    m = types.ModuleType("faster_whisper")
    m.WhisperModel = WhisperModel
    m.creados = creados
    return m


class WhisperLocal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.ruta = os.path.join(self.tmp, "a.wav")
        _wav(self.ruta)
        capt = mock.patch.object(procesar, "_MODELO_WHISPER", None)
        capt.start()
        self.addCleanup(capt.stop)

    def _correr(self, falso, **cfg):
        cfg = {"dispositivo": "cpu", "modelo_local": "base", **cfg}
        with mock.patch.dict(sys.modules, {"faster_whisper": falso}):
            return procesar._whisper_local(self.ruta, cfg, "es")

    def test_devuelve_segmentos_sin_vacios(self):
        falso = _whisper_falso([(0, 1, " Hola "), (1, 2, "   "), (2, 3, "mundo")])
        self.assertEqual(self._correr(falso), [
            {"ini": 0.0, "fin": 1.0, "texto": "Hola"}, {"ini": 2.0, "fin": 3.0, "texto": "mundo"}])

    def test_pasa_el_audio_como_ndarray(self):
        # el fake lanza AssertionError si recibe una ruta (PyAV cambió su API)
        self._correr(_whisper_falso([(0, 1, "x")]))

    def test_si_falla_la_gpu_sigue_con_cpu(self):
        falso = _whisper_falso([(0, 1, "ok")], fallo_en_cuda=True)
        self.assertEqual(self._correr(falso, dispositivo="cuda")[0]["texto"], "ok")
        self.assertEqual([m.device for m in falso.creados], ["cuda", "cpu"])

    def test_error_de_disco_lleno_se_explica(self):
        falso = _whisper_falso([])
        falso.WhisperModel = mock.Mock(side_effect=OSError("[Errno 112] There is not enough space on the disk"))
        with self.assertRaisesRegex(RuntimeError, "espacio en el disco"):
            self._correr(falso)


@unittest.skipUnless(HAY_FASTAPI, "fastapi no está instalado")
class ApiBackend(unittest.TestCase):
    def setUp(self):
        self.base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.base, True)
        for nombre, parche in (("BASE", self.base), ("_en_cola", set())):
            capt = mock.patch.object(api, nombre, parche)
            capt.start()
            self.addCleanup(capt.stop)
        self.cliente = TestClient(api.app)  # sin "with": no arranca los hilos de fondo
        self._sesion("2026-01-01_10-00", {"titulo": "Mi_reunion", "inicio": 1, "estado": "listo"},
                     {"notas.md": "# Notas", "secreto.txt": "no"})
        self._sesion("2026-01-02_10-00", {"titulo": "Otra", "inicio": 2, "estado": "grabado"})

    def _sesion(self, sid, meta, archivos=None):
        ruta = os.path.join(self.base, sid)
        os.makedirs(ruta)
        with open(os.path.join(ruta, "sesion.json"), "w", encoding="utf-8") as f:
            json.dump(meta, f)
        for nombre, txt in (archivos or {}).items():
            with open(os.path.join(ruta, nombre), "w", encoding="utf-8") as f:
                f.write(txt)

    def test_salud(self):
        self.assertTrue(self.cliente.get("/api/salud").json()["ok"])

    def test_lista_ordenada_de_la_mas_reciente(self):
        ids = [s["id"] for s in self.cliente.get("/api/sesiones").json()]
        self.assertEqual(ids, ["2026-01-02_10-00", "2026-01-01_10-00"])

    def test_detalle_trae_notas_y_titulo_legible(self):
        d = self.cliente.get("/api/sesiones/2026-01-01_10-00").json()
        self.assertEqual(d["notas"], "# Notas")
        self.assertEqual(d["titulo"], "Mi reunion")
        self.assertEqual(d["archivos"], ["notas.md"])  # secreto.txt no es público

    def test_sesion_inexistente_da_404(self):
        self.assertEqual(self.cliente.get("/api/sesiones/nada").status_code, 404)

    def test_id_con_rutas_no_sale_de_la_carpeta(self):
        self.assertIn(self.cliente.get("/api/sesiones/..%2F..%2Fetc").status_code, (400, 404))
        self.assertEqual(self.cliente.get("/api/sesiones/.oculta").status_code, 400)

    def test_solo_sirve_archivos_publicos(self):
        sid = "2026-01-01_10-00"
        self.assertEqual(self.cliente.get(f"/api/sesiones/{sid}/archivos/notas.md").status_code, 200)
        self.assertEqual(self.cliente.get(f"/api/sesiones/{sid}/archivos/secreto.txt").status_code, 404)
        self.assertEqual(self.cliente.get(f"/api/sesiones/{sid}/archivos/sesion.json").status_code, 404)

    def test_borrar_exige_confirmacion(self):
        sid = "2026-01-02_10-00"
        self.assertEqual(self.cliente.delete(f"/api/sesiones/{sid}").status_code, 400)
        self.assertTrue(os.path.isdir(os.path.join(self.base, sid)))
        self.assertEqual(self.cliente.delete(f"/api/sesiones/{sid}?confirmar=true").status_code, 200)
        self.assertFalse(os.path.exists(os.path.join(self.base, sid)))

    def test_editar_titulo_y_modo_valido(self):
        sid = "2026-01-01_10-00"
        r = self.cliente.patch(f"/api/sesiones/{sid}", json={"titulo": "Nuevo", "modo": "clase"}).json()
        self.assertEqual((r["titulo"], r["modo"]), ("Nuevo", "clase"))
        r = self.cliente.patch(f"/api/sesiones/{sid}", json={"modo": "inventado"}).json()
        self.assertEqual(r["modo"], "clase")

    def test_reprocesar_deja_pendiente_y_en_cola(self):
        sid = "2026-01-02_10-00"
        self.assertTrue(self.cliente.post(f"/api/sesiones/{sid}/procesar").json()["ok"])
        self.assertIn(sid, api._en_cola)
        self.assertEqual(api.leer_sesion(os.path.join(self.base, sid))["estado"], "pendiente")
        self.assertEqual(self.cliente.get("/api/sesiones/" + sid).json()["estado"], "en cola")
        api.cola.get_nowait()

    def test_renombrar_sin_transcripcion_da_409(self):
        r = self.cliente.post("/api/sesiones/2026-01-02_10-00/renombrar", json={"Persona 1": "Ana"})
        self.assertEqual(r.status_code, 409)

    def test_vigilante_encola_pendientes(self):
        self._sesion("2026-01-03_10-00", {"estado": "pendiente"})
        with mock.patch.object(api.time, "sleep", side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                api.vigilante()
        self.assertIn("2026-01-03_10-00", api._en_cola)
        api.cola.get_nowait()

    def test_vigilante_recupera_procesando_huerfano(self):
        self._sesion("2026-01-04_10-00", {"estado": "procesando", "procesado_por": "backend"})
        with mock.patch.object(api.time, "sleep", side_effect=StopIteration):
            with self.assertRaises(StopIteration):
                api.vigilante()
        self.assertEqual(api.leer_sesion(os.path.join(self.base, "2026-01-04_10-00"))["estado"], "pendiente")
        api.cola.get_nowait()

    # ------------------------------------------------------------ cobertura ampliada
    def test_config_publica_y_resumen_con_hablantes(self):
        c = self.cliente.get("/api/config").json()
        self.assertEqual({"transcripcion", "ia", "hablantes", "agente"}, set(c))
        sid = "2026-01-05_10-00"
        self._sesion(sid, {"titulo": "T", "inicio": 5, "estado": "listo"},
                     {"transcripcion.json": json.dumps({"segmentos": [{"quien": "Ana"}, {"quien": "Luis"}, {"quien": "Ana"}]})})
        self.assertEqual(["Ana", "Luis"], self.cliente.get(f"/api/sesiones/{sid}").json()["hablantes"])
        with open(os.path.join(self.base, sid, "transcripcion.json"), "w") as f:
            f.write("no es json")
        self.assertEqual([], api.resumen(sid)["hablantes"])
        os.makedirs(os.path.join(self.base, "sin-sesion"))
        self.assertEqual(4, len(self.cliente.get("/api/sesiones").json()) + 1)  # la carpeta sin sesion.json se ignora

    def test_renombrar_hablantes(self):
        sid = "2026-01-06_10-00"
        self._sesion(sid, {"titulo": "T", "inicio": 6}, {"transcripcion.json": json.dumps(
            {"meta": {}, "segmentos": [{"ini": 0, "fin": 1, "quien": "Persona 1", "texto": "hola"}]})})
        with mock.patch.object(api.procesar, "renombrar") as ren:
            r = self.cliente.post(f"/api/sesiones/{sid}/renombrar", json={"Persona 1": " Ana ", "Persona 2": ""})
        self.assertEqual(200, r.status_code)
        self.assertEqual({"Persona 1": "Ana"}, ren.call_args_list[0].args[1])
        self.assertEqual(2, ren.call_count)  # ahora y las notas en segundo plano

    def test_trabajador_procesa_y_libera_la_cola(self):
        api._en_cola.add("a")
        api._en_cola.add("b")
        api.cola.put("a")
        api.cola.put("b")
        llamadas = []

        def procesar(ruta, cfg, quien):
            llamadas.append(os.path.basename(ruta))
            if len(llamadas) == 1:
                raise RuntimeError("falló")
            raise SystemExit

        with mock.patch.object(api.procesar, "procesar_sesion", procesar), mock.patch("builtins.print"):
            with self.assertRaises(SystemExit):
                api.trabajador()
        self.assertEqual(["a", "b"], llamadas)
        self.assertEqual(set(), api._en_cola)  # se liberan siempre, incluso si falla el procesado

    def test_arranque_lanza_los_hilos(self):
        with mock.patch.object(api.threading, "Thread") as hilo:
            api._arranque()
        self.assertEqual(2, hilo.call_count)

    def test_vigilante_sigue_si_falta_la_carpeta(self):
        with mock.patch.object(api, "BASE", os.path.join(self.base, "no-existe")):
            with mock.patch.object(api.os, "listdir", side_effect=[[], FileNotFoundError]):
                with mock.patch.object(api.time, "sleep", side_effect=StopIteration):
                    with self.assertRaises(StopIteration):
                        api.vigilante()
        with mock.patch.object(api.time, "sleep", side_effect=StopIteration):
            os.makedirs(os.path.join(self.base, "roto"))
            with open(os.path.join(self.base, "roto", "sesion.json"), "w") as f:
                f.write("{no")
            with self.assertRaises(StopIteration):
                api.vigilante()

    def test_archivo_inexistente_da_404(self):
        self.assertEqual(404, self.cliente.get("/api/sesiones/2026-01-01_10-00/archivos/audio.wav").status_code)

    def _ffmpeg(self, codigo=0):
        def correr(cmd, **kw):
            if codigo == 0:
                with wave.open(cmd[-1], "wb") as w:
                    w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
                    w.writeframes(b"\0\0" * 16000)
            return types.SimpleNamespace(returncode=codigo, stderr="mal formato")
        return mock.patch.object(api.subprocess, "run", correr)

    def test_importar_audio_y_video(self):
        with self._ffmpeg():
            a = self.cliente.post("/api/importar", files={"archivo": ("clase.mp3", b"x")}, data={"modo": "raro"})
            v = self.cliente.post("/api/importar", files={"archivo": ("video.mp4", b"x")}, data={"modo": "reunion"})
        self.assertEqual(("clase", 1.0), (a.json()["modo"], a.json()["duracion"]))
        self.assertIn("grabacion.mp4", v.json()["archivos"])
        self.assertEqual(2, api.cola.qsize())
        while not api.cola.empty():
            api.cola.get_nowait()

    def test_importar_con_error_de_ffmpeg_y_teams(self):
        with self._ffmpeg(1):
            r = self.cliente.post("/api/importar", files={"archivo": ("a.mp3", b"x")})
        self.assertEqual(400, r.status_code)
        self.assertIn("No pude leer", r.json()["detail"])
        vtt = b"WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n<v Ana>Hola</v>\n"
        ok = self.cliente.post("/api/importar", files={"archivo": ("r.vtt", vtt)}, data={"modo": "reunion"})
        self.assertEqual(200, ok.status_code)
        malo = self.cliente.post("/api/importar", files={"archivo": ("r.vtt", b"nada")})
        self.assertEqual(400, malo.status_code)
        while not api.cola.empty():
            api.cola.get_nowait()


if __name__ == "__main__":
    unittest.main()
