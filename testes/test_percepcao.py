import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import numpy as np

from assistente.audicao.exemplos import Exemplos
from assistente.audicao.fontes import analisar_arquivo
from assistente.audicao.palavras import Palavras, CONSULTAS, MODELO
from assistente.audicao.sinal import Ouvido, TAXA, BANDAS


def onda(hz, segundos=1):
    return .25*np.sin(2*np.pi*np.arange(int(TAXA*segundos))*hz/TAXA)


class Percepcao(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))

    def test_tom_pausa_e_grupo(self):
        o = Ouvido()
        o.receber(np.concatenate([onda(180), np.zeros(TAXA), onda(320), np.zeros(TAXA), onda(180)]))
        o.finalizar()
        a, b, c = o.percepcao.trechos
        self.assertAlmostEqual(a.tom, 180, delta=4)
        self.assertAlmostEqual(b.tom, 320, delta=6)
        self.assertEqual(a.grupo, c.grupo)
        self.assertNotEqual(a.grupo, b.grupo)
        self.assertAlmostEqual(c.salto, 1)
        self.assertIn("pausa", c.detalhes())

    def test_entonacao(self):
        o = Ouvido()
        o.receber(np.r_[onda(180), onda(240)])
        o.finalizar()
        self.assertEqual(o.percepcao.trechos[0].contorno, "ascendente")

    def test_pulso(self):
        o = Ouvido()
        o.receber(np.tile(np.r_[onda(250,.1), np.zeros(6400)], 16))
        self.assertAlmostEqual(o.percepcao.pulso(), 120, delta=1)

    def test_pesos(self):
        self.assertTrue(MODELO.is_file())
        m = Palavras()
        self.assertEqual(len(m.ids), 90)
        self.assertEqual(set(m.ids), set(range(len(CONSULTAS))))
        self.assertIsNone(m.classificar(np.zeros((32, BANDAS))))

    def test_video_com_som(self):
        video = self.pasta / "teste.mp4"
        subprocess.run([shutil.which("ffmpeg"), "-nostdin", "-loglevel", "error",
                        "-f", "lavfi", "-i", "color=black:s=96x54:d=1",
                        "-f", "lavfi", "-i", "color=white:s=96x54:d=1",
                        "-f", "lavfi", "-i", "sine=frequency=240:duration=2",
                        "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0[v]",
                        "-map", "[v]", "-map", "2:a", "-c:v", "mpeg4", "-c:a", "aac", str(video)],
                       timeout=15, check=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        o, eventos = analisar_arquivo(video, -42, Exemplos(self.pasta))
        self.assertTrue(eventos)
        self.assertAlmostEqual(o.percepcao.cortes[0], 1, delta=.2)
        self.assertIn("durante som", o.percepcao.resumo())
        self.assertFalse((self.pasta / "sons.sqlite3").exists())
