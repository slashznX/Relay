import gc
import tempfile
import time
import tkinter as tk
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from assistente.audicao.fontes import sf
from assistente.audicao.qualidade import Qualidade, calibrar, Verificacao, sonda
from assistente.audicao.sinal import Ouvido
from assistente.fala import Voz
from assistente.voz.oficina import Oficina, ler
from assistente.voz.rede import comparar
from assistente.interface import abrir
from assistente.telas import Painel
from testes.test_audicao import filhos


def tom(hz):
    t = np.arange(16000)/16000
    return (.25*np.sin(2*np.pi*hz*t)).astype("float32")


class OficinaTeste(TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.b = Oficina(self.pasta)

    def test_calibracao(self):
        self.assertIn("6/6", calibrar())
        for sinal, esperado in [(tom(0), "silêncio"), (tom(230)*.01, "fraco"),
                                (tom(200)*4, "saturação"), (tom(250), "sem alerta")]:
            self.assertIn(esperado, Qualidade().medir(sinal).resumo())

    def test_sonda(self):
        for x, correto in ((sonda(),True), (sonda()[::-1],False), (tom(450),False)):
            o = Ouvido()
            o.verificacao = Verificacao()
            o.receber(np.r_[np.zeros(950), x])
            self.assertEqual("3/3" in o.verificacao.resultado(0), correto)
            self.assertNotIn("3/3", o.verificacao.resultado(1))

    def test_rejeita(self):
        for x in (tom(0), tom(200)*5, np.full(8000, np.nan), tom(300)[:300]):
            with self.assertRaises(ValueError):
                self.b.incluir("a", x)
        self.assertFalse(self.b.arquivo.exists())

    def test_arquivo(self):
        p = self.pasta/"x.wav"
        sf.write(p, np.column_stack([tom(200), tom(200)]), 16000)
        np.testing.assert_allclose(ler(p), tom(200), atol=.00004)

