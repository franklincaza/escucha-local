"""Separación de voces: estado explicado, privacidad y asignación (con pyannote y torch falsos)."""
from __future__ import annotations

import os
import sys
import tempfile
import types
import unittest
import wave
from unittest import mock

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path[:0] = [RAIZ]

from nucleo import procesar  # noqa: E402

MODELO = "pyannote/speaker-diarization-community-1"
CFG = {"separar": True, "modelo": MODELO, "hf_token_env": "HF_TOKEN_PRUEBA"}


def _wav(carpeta: str) -> str:
    ruta = os.path.join(carpeta, "a.wav")
    with wave.open(ruta, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000)
        w.writeframes(b"\0\0" * 16000)
    return ruta


def _falsos(turnos):
    """Módulos torch y pyannote.audio falsos que devuelven `turnos` fijos."""
    class Anot:
        def itertracks(self, yield_label=True):
            return iter([(types.SimpleNamespace(start=a, end=b), None, lab) for a, b, lab in turnos])

    class Pipe:
        def to(self, _): pass
        def __call__(self, _datos, **kw): return Anot()

    torch = types.ModuleType("torch")
    torch.cuda = types.SimpleNamespace(is_available=lambda: False)
    torch.device = lambda x: x
    torch.from_numpy = lambda x: _T(x)
    pa, audio = types.ModuleType("pyannote"), types.ModuleType("pyannote.audio")
    audio.Pipeline = types.SimpleNamespace(from_pretrained=lambda *a, **k: Pipe())
    pa.audio = audio
    return {"torch": torch, "pyannote": pa, "pyannote.audio": audio}


class _T:
    def __init__(self, x): self.x = x
    def __getitem__(self, _): return self


class Diarizacion(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.wav = _wav(self.tmp.name)
        env = {"HF_HOME": self.tmp.name}
        p = mock.patch.dict(os.environ, env)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("HF_TOKEN_PRUEBA", None)

    def test_desactivada(self):
        info = {}
        self.assertIsNone(procesar.diarizar(self.wav, {"separar": False}, info))
        self.assertFalse(info["ok"])

    def test_sin_pyannote_explica_el_motivo(self):
        info = {}
        with mock.patch.dict(sys.modules, {"pyannote": None, "pyannote.audio": None, "torch": None}):
            self.assertIsNone(procesar.diarizar(self.wav, CFG, info))
        self.assertFalse(info["ok"])
        self.assertIn("pyannote.audio no está instalado", info["motivo"])

    def test_sin_token_ni_modelo(self):
        info = {}
        with mock.patch.dict(sys.modules, _falsos([])):
            self.assertIsNone(procesar.diarizar(self.wav, CFG, info))
        self.assertIn("HF_TOKEN", info["motivo"])

    def test_cuenta_hablantes(self):
        os.environ["HF_TOKEN_PRUEBA"] = "hf_x"
        info = {}
        turnos = [(0, 1, "A"), (1, 2, "B"), (2, 3, "C"), (3, 4, "A")]
        with mock.patch.dict(sys.modules, _falsos(turnos)):
            r = procesar.diarizar(self.wav, CFG, info)
        self.assertEqual(len(r), 4)
        self.assertTrue(info["ok"])
        self.assertEqual(info["n_hablantes"], 3)

    def test_privacidad(self):
        for v in ("PYANNOTE_METRICS_ENABLED", "HF_HUB_DISABLE_TELEMETRY", "HF_HUB_OFFLINE"):
            os.environ.pop(v, None)
        snap = os.path.join(self.tmp.name, "hub", "models--" + MODELO.replace("/", "--"), "snapshots", "abc")
        os.makedirs(snap)
        procesar._privacidad_hf(MODELO)
        self.assertEqual(os.environ["PYANNOTE_METRICS_ENABLED"], "0")
        self.assertEqual(os.environ["HF_HUB_DISABLE_TELEMETRY"], "1")
        self.assertEqual(os.environ["HF_HUB_OFFLINE"], "1")

    def test_asignar_tres_personas(self):
        segs = [{"ini": 0, "fin": 1, "texto": "a"}, {"ini": 1, "fin": 2, "texto": "b"}, {"ini": 2, "fin": 3, "texto": "c"}]
        procesar.asignar_hablantes(segs, [(0, 1, "X"), (1, 2, "Y"), (2, 3, "Z")])
        self.assertEqual([s["quien"] for s in segs], ["Persona 1", "Persona 2", "Persona 3"])


if __name__ == "__main__":
    unittest.main()
