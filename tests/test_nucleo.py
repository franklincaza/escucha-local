"""Núcleo compartido: IA (proveedores, errores, bloques), transcripción por API y procesado de sesiones."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
import wave
from unittest import mock

import numpy as np
import requests

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ]

from nucleo import ia, procesar  # noqa: E402
from nucleo.config import guardar_sesion, leer_sesion  # noqa: E402


def respuesta(datos=None, codigo=200):
    r = mock.Mock(status_code=codigo)
    r.json.return_value = datos or {}
    if codigo >= 400:
        r.raise_for_status.side_effect = requests.exceptions.HTTPError(response=r)
    return r


class Proveedores(unittest.TestCase):
    OPENAI = {"proveedor": "openai_compatible", "base_url": "http://localhost:11434/v1", "modelo": "m"}
    CLAUDE = {"proveedor": "anthropic", "modelo": "claude-x", "api_key_env": "LLAVE_PRUEBA_ANT"}

    def test_openai_compatible_envia_la_conversacion(self):
        ok = respuesta({"choices": [{"message": {"content": "hola"}}]})
        with mock.patch.object(ia.requests, "post", return_value=ok) as post:
            self.assertEqual("hola", ia.completar(dict(self.OPENAI), "sistema", "pregunta"))
        cuerpo = post.call_args.kwargs["json"]
        self.assertEqual(["system", "user"], [m["role"] for m in cuerpo["messages"]])
        self.assertTrue(post.call_args.args[0].endswith("/chat/completions"))

    def test_modelo_automatico_toma_el_primero_sin_embeddings(self):
        modelos = respuesta({"data": [{"id": "nomic-embed"}, {"id": "llama3"}]})
        ok = respuesta({"choices": [{"message": {"content": "x"}}]})
        cfg = {**self.OPENAI, "modelo": ""}
        with mock.patch.object(ia.requests, "get", return_value=modelos), \
                mock.patch.object(ia.requests, "post", return_value=ok):
            ia.completar(cfg, "s", "u")
        self.assertEqual("llama3", cfg["modelo"])

    def test_sin_modelos_instalados(self):
        with mock.patch.object(ia.requests, "get", return_value=respuesta({"data": []})):
            with self.assertRaisesRegex(RuntimeError, "No hay modelos"):
                ia._modelo_auto("http://x/v1", {})

    def test_anthropic_une_los_bloques_de_texto(self):
        ok = respuesta({"content": [{"text": "a"}, {"type": "x"}, {"text": "b"}]})
        with mock.patch.dict(os.environ, {"LLAVE_PRUEBA_ANT": "k"}), \
                mock.patch.object(ia.requests, "post", return_value=ok) as post:
            self.assertEqual("ab", ia.conversar(dict(self.CLAUDE), "s", [{"role": "user", "content": "q"}]))
        self.assertEqual("k", post.call_args.kwargs["headers"]["x-api-key"])

    def test_proveedor_desconocido(self):
        with self.assertRaisesRegex(ValueError, "desconocido"):
            ia.conversar({"proveedor": "raro"}, "s", [])

    def test_falta_la_llave(self):
        with mock.patch.dict(os.environ, clear=False):
            os.environ.pop("LLAVE_PRUEBA_ANT", None)
            with self.assertRaisesRegex(ia.ErrorIA, "Falta la llave"):
                ia._key({"api_key_env": "LLAVE_PRUEBA_ANT", "base_url": "https://api.remoto.com"})
        self.assertEqual("", ia._key({}))


class ErroresExplicados(unittest.TestCase):
    def _http(self, codigo):
        return requests.exceptions.HTTPError(response=respuesta(codigo=codigo))

    def test_cada_error_tiene_su_mensaje(self):
        remoto = {"base_url": "https://api.remoto.com"}
        local = {"base_url": "http://localhost:11434/v1"}
        casos = [(requests.exceptions.ConnectionError(), local, "Ollama"),
                 (requests.exceptions.ConnectionError(), remoto, "internet"),
                 (requests.exceptions.Timeout(), remoto, "tardó"),
                 (self._http(401), remoto, "rechazada"),
                 (self._http(404), remoto, "404"),
                 (self._http(429), remoto, "429"),
                 (self._http(500), remoto, "500"),
                 (ValueError(""), remoto, "ValueError"),
                 (ValueError("raro"), remoto, "raro")]
        for ex, cfg, texto in casos:
            self.assertIn(texto, str(ia._explicar(ex, cfg)), ex)
        propio = ia.ErrorIA("ya explicado")
        self.assertIs(propio, ia._explicar(propio, remoto))

    def test_listar_modelos(self):
        datos = respuesta({"data": [{"id": "b"}, {"id": "a"}, {"id": "text-embed"}]})
        with mock.patch.object(ia.requests, "get", return_value=datos):
            self.assertEqual(["a", "b"], ia.listar_modelos({"proveedor": "openai_compatible", "base_url": "http://x"}))
            with mock.patch.dict(os.environ, {"K_ANT": "k"}):
                self.assertEqual(["a", "b"], ia.listar_modelos({"proveedor": "anthropic", "api_key_env": "K_ANT"}))
        self.assertEqual([], ia.listar_modelos({"proveedor": "ninguno"}))
        with self.assertRaisesRegex(ia.ErrorIA, "dirección"):
            ia.listar_modelos({"proveedor": "openai_compatible"})
        with mock.patch.object(ia.requests, "get", side_effect=requests.exceptions.Timeout()):
            with self.assertRaisesRegex(ia.ErrorIA, "tardó"):
                ia.listar_modelos({"proveedor": "openai_compatible", "base_url": "http://x"})

    def test_probar(self):
        self.assertTrue(ia.probar({"proveedor": "ninguno"})["ok"])
        self.assertIn("dirección", ia.probar({"proveedor": "openai_compatible"})["mensaje"])
        azure = {"proveedor": "openai_compatible", "base_url": "https://x.azure.com/openai/v1"}
        self.assertIn("despliegue", ia.probar(azure)["mensaje"])
        self.assertIn("Elige un modelo", ia.probar({"proveedor": "anthropic"})["mensaje"])
        with mock.patch.object(ia, "conversar", return_value="listo"):
            r = ia.probar({"proveedor": "openai_compatible", "base_url": "http://x", "modelo": "m"})
        self.assertTrue(r["ok"])
        with mock.patch.object(ia, "conversar", side_effect=RuntimeError("No hay modelos instalados")):
            r = ia.probar({"proveedor": "openai_compatible", "base_url": "http://x"})
        self.assertIn("ollama pull", r["mensaje"])
        with mock.patch.object(ia, "conversar", side_effect=requests.exceptions.Timeout()):
            r = ia.probar({"proveedor": "openai_compatible", "base_url": "http://x", "modelo": "m"})
        self.assertFalse(r["ok"])


class Notas(unittest.TestCase):
    def test_bloques_cortan_por_lineas(self):
        self.assertEqual(["abc"], ia._bloques("abc", 10))
        bloques = ia._bloques("aaaa\nbbbb\ncccc\n", 6)
        self.assertEqual(["aaaa\n", "bbbb\n", "cccc\n"], bloques)

    def test_sin_ia_usa_reglas(self):
        self.assertIn("Posibles tareas", ia.generar_notas("**[00:05] Jefe:** envía el informe", "reunion", {}))

    def test_un_bloque_y_varios_bloques(self):
        cfg = {"proveedor": "openai_compatible", "max_caracteres_por_bloque": 20}
        with mock.patch.object(ia, "completar", return_value="resumen") as c:
            ia.generar_notas("linea corta", "clase", {**cfg, "max_caracteres_por_bloque": 9999}, "contexto extra")
            self.assertEqual(1, c.call_count)
            self.assertIn("contexto extra", c.call_args.args[1])
            c.reset_mock()
            ia.generar_notas("primera linea larga\nsegunda linea larga\ntercera linea larga\n", "reunion", cfg)
            self.assertEqual(4, c.call_count)  # 3 fragmentos + la consolidación
            self.assertIn("Parte 3", c.call_args.args[2])


def escribir_wav(ruta, muestras, canales=1, tasa=16000):
    with wave.open(ruta, "wb") as w:
        w.setnchannels(canales), w.setsampwidth(2), w.setframerate(tasa)
        w.writeframes(np.asarray(muestras, np.int16).tobytes())


class Audio(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def ruta(self, nombre):
        return os.path.join(self.tmp.name, nombre)

    def test_leer_wav_estereo_y_remuestreo(self):
        escribir_wav(self.ruta("a.wav"), np.full(2 * 8000, 16384), canales=2, tasa=8000)
        x = procesar.leer_wav(self.ruta("a.wav"))
        self.assertEqual(16000, len(x))  # 1 s a 8 kHz pasa a 16 kHz
        self.assertAlmostEqual(0.5, float(x.mean()), places=2)

    def test_tiene_voz(self):
        escribir_wav(self.ruta("voz.wav"), np.full(16000 * 4, 5000))
        escribir_wav(self.ruta("silencio.wav"), np.zeros(16000 * 4))
        escribir_wav(self.ruta("vacio.wav"), [])
        escribir_wav(self.ruta("corto.wav"), np.full(500, 5000))
        self.assertTrue(procesar.tiene_voz(self.ruta("voz.wav")))
        self.assertFalse(procesar.tiene_voz(self.ruta("silencio.wav")))
        self.assertFalse(procesar.tiene_voz(self.ruta("vacio.wav")))
        self.assertFalse(procesar.tiene_voz(self.ruta("corto.wav")))  # menos de 3 ventanas
        self.assertFalse(procesar.tiene_voz(self.ruta("no-existe.wav")))

    def test_formatos_de_tiempo(self):
        self.assertEqual("01:05", procesar.mmss(65))
        self.assertEqual("1:01:05", procesar.mmss(3665))
        self.assertEqual("01:01:01,500", procesar.srt_t(3661.5))


class WhisperApi(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ruta = os.path.join(self.tmp.name, "a.wav")
        escribir_wav(self.ruta, np.zeros(16000 * 25))  # 25 s
        self.cfg = {"motor": "api", "api_base_url": "https://api.test/v1/", "api_modelo": "w",
                    "api_key_env": "LLAVE_WHISPER_PRUEBA"}

    def _ffmpeg(self, args, check):
        with open(args[-1], "wb") as f:
            f.write(b"audio")

    def test_trocea_y_corrige_los_tiempos(self):
        partes = [respuesta({"segments": [{"start": 1, "end": 2, "text": " hola "}, {"start": 3, "end": 4, "text": " "}]}),
                  respuesta({"segments": [{"start": 0.5, "end": 1, "text": "mundo"}]}),
                  respuesta({})]
        with mock.patch.object(procesar.subprocess, "run", self._ffmpeg), \
                mock.patch("requests.post", side_effect=partes) as post:
            segs = procesar._whisper_api(self.ruta, self.cfg, "es", trozo_seg=10)
            self.assertEqual(3, post.call_count)  # 25 s en trozos de 10 s
        self.assertEqual([{"ini": 1.0, "fin": 2.0, "texto": "hola"}, {"ini": 10.5, "fin": 11.0, "texto": "mundo"}],
                         segs)
        with mock.patch.object(procesar, "_whisper_api", return_value=["api"]):
            self.assertEqual(["api"], procesar.transcribir(self.ruta, self.cfg, "es"))
        self.assertEqual("https://api.test/v1/audio/transcriptions", post.call_args.args[0])
        self.assertEqual("es", post.call_args.kwargs["data"]["language"])

    def test_error_http_se_propaga(self):
        mala = respuesta(codigo=500)
        with mock.patch.object(procesar.subprocess, "run", self._ffmpeg), \
                mock.patch("requests.post", return_value=mala):
            with self.assertRaises(requests.exceptions.HTTPError):
                procesar._whisper_api(self.ruta, self.cfg, "")


class WhisperLocalExtra(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ruta = os.path.join(self.tmp.name, "a.wav")
        escribir_wav(self.ruta, np.zeros(16000))
        p = mock.patch.object(procesar, "_MODELO_WHISPER", None)
        p.start()
        self.addCleanup(p.stop)

    def _falso(self):
        m = types.ModuleType("faster_whisper")
        m.WhisperModel = lambda *a, **k: types.SimpleNamespace(
            transcribe=lambda audio, **kw: (iter([types.SimpleNamespace(start=0, end=1, text="x")]), None))
        return m

    def test_dispositivo_auto_usa_cuda_si_hay(self):
        ct2 = types.ModuleType("ctranslate2")
        ct2.get_cuda_device_count = lambda: 1
        with mock.patch.dict(sys.modules, {"faster_whisper": self._falso(), "ctranslate2": ct2}), \
                mock.patch.object(procesar, "_cargar_whisper", wraps=procesar._cargar_whisper) as cargar:
            procesar._whisper_local(self.ruta, {"dispositivo": "auto", "carpeta_modelos": self.tmp.name}, "es")
        self.assertEqual("cuda", cargar.call_args.args[1])
        self.assertTrue(os.path.isdir(os.path.join(self.tmp.name, "whisper")))

    def test_dispositivo_auto_sin_ctranslate_usa_cpu(self):
        with mock.patch.dict(sys.modules, {"faster_whisper": self._falso(), "ctranslate2": None}), \
                mock.patch.object(procesar, "_cargar_whisper", wraps=procesar._cargar_whisper) as cargar:
            procesar._whisper_local(self.ruta, {"dispositivo": "auto"}, "es")
        self.assertEqual("cpu", cargar.call_args.args[1])

    def test_error_desconocido_se_propaga(self):
        with mock.patch.object(procesar, "_cargar_whisper", side_effect=ValueError("raro")):
            with self.assertRaises(ValueError):
                procesar._whisper_local(self.ruta, {"dispositivo": "cpu"}, "es")


class Diarizacion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ruta = os.path.join(self.tmp.name, "a.wav")
        escribir_wav(self.ruta, np.zeros(16000))
        self.cfg = {"separar": True, "modelo": "org/modelo", "hf_token_env": "HF_TOKEN_PRUEBA_X",
                    "min_hablantes": 2, "max_hablantes": 3}
        p = mock.patch.dict(os.environ, {"HF_TOKEN_PRUEBA_X": "tok", "HF_HOME": self.tmp.name})
        p.start()
        self.addCleanup(p.stop)

    def _modulos(self, pipeline, cuda=False):
        torch = types.ModuleType("torch")
        torch.cuda = types.SimpleNamespace(is_available=lambda: cuda)
        torch.device = lambda n: n
        torch.from_numpy = lambda x: types.SimpleNamespace(__getitem__=None) if False else _Tensor(x)
        audio = types.ModuleType("pyannote.audio")
        audio.Pipeline = pipeline
        pya = types.ModuleType("pyannote")
        pya.audio = audio
        return mock.patch.dict(sys.modules, {"torch": torch, "pyannote": pya, "pyannote.audio": audio})

    def test_pyannote_3_y_gpu_con_parametros(self):
        visto = {}

        class Anot:
            def itertracks(self, yield_label):
                return [(types.SimpleNamespace(start=0, end=1), None, "A"),
                        (types.SimpleNamespace(start=1, end=2), None, "B")]

        class Pipe:
            def to(self, d):
                visto["gpu"] = d

            def __call__(self, datos, **kw):
                visto["kw"] = kw
                return Anot()

        class Pipeline:
            @staticmethod
            def from_pretrained(modelo, **kw):
                if "token" in kw:
                    raise TypeError  # pyannote 3.x usa use_auth_token
                visto["viejo"] = kw
                return Pipe()

        info = {}
        with self._modulos(Pipeline, cuda=True):
            turnos = procesar.diarizar(self.ruta, self.cfg, info)
        self.assertEqual([(0, 1, "A"), (1, 2, "B")], turnos)
        self.assertEqual({"min_speakers": 2, "max_speakers": 3}, visto["kw"])
        self.assertEqual("cuda", visto["gpu"])
        self.assertEqual({"use_auth_token": "tok"}, visto["viejo"])
        self.assertEqual(2, info["n_hablantes"])

    def test_modelo_inaccesible(self):
        class Pipeline:
            from_pretrained = staticmethod(lambda m, **k: None)

        info = {}
        with self._modulos(Pipeline):
            self.assertIsNone(procesar.diarizar(self.ruta, self.cfg, info))
        self.assertIn("acceso denegado", info["motivo"])

    def test_falla_al_cargar_y_al_separar(self):
        class Mala:
            from_pretrained = staticmethod(lambda m, **k: (_ for _ in ()).throw(OSError("sin red")))

        info = {}
        with self._modulos(Mala):
            self.assertIsNone(procesar.diarizar(self.ruta, self.cfg, info))
        self.assertIn("sin red", info["motivo"])

        class Pipe:
            def __call__(self, *a, **k):
                raise RuntimeError("memoria")

        class Pipeline:
            from_pretrained = staticmethod(lambda m, **k: Pipe())

        with self._modulos(Pipeline):
            self.assertIsNone(procesar.diarizar(self.ruta, {**self.cfg}, info))
        self.assertIn("memoria", info["motivo"])

    def test_asignar_hablantes(self):
        segs = [{"ini": 0, "fin": 1, "texto": "a"}, {"ini": 5, "fin": 6, "texto": "b"}]
        procesar.asignar_hablantes(segs, [(0, 1, "X"), (2, 3, "Y")])
        self.assertEqual(["Persona 1", "Persona 2"], [s["quien"] for s in segs])  # el 2.º usa el turno más cercano
        procesar.asignar_hablantes(segs, [])
        self.assertEqual({"Otros"}, {s["quien"] for s in segs})


class _Tensor:
    def __init__(self, x):
        self.x = x

    def __getitem__(self, k):
        return self


class ProcesarSesion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.carpeta = os.path.join(self.tmp.name, "s")
        os.makedirs(self.carpeta)
        escribir_wav(os.path.join(self.carpeta, "microfono.wav"), np.full(16000 * 4, 5000))
        escribir_wav(os.path.join(self.carpeta, "sistema.wav"), np.full(16000 * 4, 5000))
        guardar_sesion(self.carpeta, {"modo": "reunion", "inicio_legible": "hoy", "duracion": 4,
                                      "pistas": {"microfono": "microfono.wav", "sistema": "sistema.wav"}})
        self.cfg = {"general": {"idioma": "es"}, "transcripcion": {}, "hablantes": {"nombre_yo": "Yo"},
                    "audio": {"quitar_eco": True}, "ia": {"proveedor": "ninguno"}}

    def _transcribir(self, ruta, cfg, idioma):
        if "sistema" in ruta:
            return [{"ini": 0, "fin": 2, "texto": "envíame el informe del mes"}]
        return [{"ini": 0.5, "fin": 2, "texto": "envíame el informe del mes"},
                {"ini": 3, "fin": 4, "texto": "listo lo envío hoy"}]

    def test_dos_pistas_quitan_el_eco_y_etiquetan(self):
        with mock.patch.object(procesar, "transcribir", self._transcribir), \
                mock.patch.object(procesar, "diarizar", return_value=[(0, 4, "S")]):
            procesar.procesar_sesion(self.carpeta, self.cfg, quien="prueba")
        meta = leer_sesion(self.carpeta)
        self.assertEqual("listo", meta["estado"])
        datos = json.load(open(os.path.join(self.carpeta, "transcripcion.json"), encoding="utf-8"))
        self.assertEqual(["Persona 1", "Yo"], [s["quien"] for s in datos["segmentos"]])
        self.assertTrue(os.path.isfile(os.path.join(self.carpeta, "notas.md")))

    def test_una_sola_pista_se_separa_por_voces_y_guarda_el_resultado(self):
        guardar_sesion(self.carpeta, {"modo": "clase", "pistas": {"microfono": "microfono.wav"}})

        def diarizar(ruta, cfg_h, info):
            info.update(ok=True, motivo="", n_hablantes=1)
            return [(0, 4, "S")]

        with mock.patch.object(procesar, "transcribir", self._transcribir), \
                mock.patch.object(procesar, "diarizar", diarizar):
            procesar.procesar_sesion(self.carpeta, self.cfg)
        self.assertTrue(leer_sesion(self.carpeta)["diarizacion"]["ok"])

    def test_error_deja_la_sesion_en_error(self):
        with mock.patch.object(procesar, "transcribir", side_effect=RuntimeError("sin modelo")):
            with self.assertRaises(RuntimeError):
                procesar.procesar_sesion(self.carpeta, self.cfg)
        meta = leer_sesion(self.carpeta)
        self.assertEqual(("error", "sin modelo"), (meta["estado"], meta["error"]))

    def test_sin_voz_no_hay_notas_vacias_con_ia(self):
        escribir_wav(os.path.join(self.carpeta, "microfono.wav"), np.zeros(16000 * 4))
        escribir_wav(os.path.join(self.carpeta, "sistema.wav"), np.zeros(16000 * 4))
        procesar.procesar_sesion(self.carpeta, self.cfg)
        notas = open(os.path.join(self.carpeta, "notas.md"), encoding="utf-8").read()
        self.assertIn("No se detectó voz", notas)

    def test_si_la_ia_falla_se_hacen_notas_sin_ia(self):
        self.cfg["ia"] = {"proveedor": "openai_compatible", "base_url": "http://x", "modelo": "m"}
        with mock.patch.object(procesar, "transcribir", self._transcribir), \
                mock.patch.object(procesar, "diarizar", return_value=None), \
                mock.patch.object(ia, "generar_notas", side_effect=RuntimeError("caída")):
            procesar.procesar_sesion(self.carpeta, self.cfg)
        notas = open(os.path.join(self.carpeta, "notas.md"), encoding="utf-8").read()
        self.assertIn("Posibles tareas", notas)

    def test_renombrar_hablantes(self):
        with mock.patch.object(procesar, "transcribir", self._transcribir), \
                mock.patch.object(procesar, "diarizar", return_value=[(0, 4, "S")]):
            procesar.procesar_sesion(self.carpeta, self.cfg)
        procesar.renombrar(self.carpeta, {"Persona 1": "Jefe"}, self.cfg, regenerar_notas=False)
        self.assertIn("Jefe", open(os.path.join(self.carpeta, "transcripcion.md"), encoding="utf-8").read())

    def test_teams_pide_ubicar_al_usuario_si_no_hay_yo(self):
        segs = [{"ini": 0, "fin": 1, "quien": "Laura", "texto": "hola equipo"}]
        with mock.patch.object(ia, "generar_notas", return_value="x") as gen:
            procesar.escribir_salidas(self.carpeta, {"fuente": "teams", "modo": "reunion"}, segs, self.cfg)
        self.assertIn("agrupadas por persona", gen.call_args.args[3])

    def test_privacidad_y_cache_del_modelo(self):
        snap = os.path.join(self.tmp.name, "hub", "models--org--m", "snapshots", "abc")
        os.makedirs(snap)
        with mock.patch.dict(os.environ, {"HF_HOME": self.tmp.name}):
            os.environ.pop("HF_HUB_OFFLINE", None)
            self.assertTrue(procesar._modelo_en_cache("org/m"))
            procesar._privacidad_hf("org/m")
            self.assertEqual("1", os.environ["HF_HUB_OFFLINE"])
            os.environ.pop("HF_HUB_OFFLINE")
        self.assertFalse(procesar._modelo_en_cache("org/otro"))


if __name__ == "__main__":
    unittest.main()
