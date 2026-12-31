from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest import TestCase
from unittest.mock import patch

import numpy as np
from assistente.audicao import codificador
from assistente.audicao.exemplos import Exemplos
from assistente.audicao.sinal import Ouvido
from assistente.voz import neural
from assistente.voz.oficina import salvar


class Codificador(TestCase):
    def test_ocultar(self):
        x = np.arange(40*32).reshape(40,32)
        a = codificador.contexto(x,np.array([15]))
        self.assertEqual(a.shape,(1,128))
        np.testing.assert_equal(a.reshape(4,32),x[[7,11,19,23]])

    def test_escuta(self):
        with TemporaryDirectory() as pasta:
            destino = Path(pasta)/"voz"/"audicao.npz"
            salvar(destino,dict(w=np.random.default_rng(9).normal(0,.04,7680).astype("f"),centro=np.zeros(32),escala=np.ones(32),
                                melhor=.1,base=.5))
            o = Ouvido(exemplos=Exemplos(Path(pasta)))
            for tamanho in (1600,16000,1600):
                o.receber(.18*np.sin(np.arange(tamanho)*.06))
                o.finalizar()
            self.assertEqual(o.total,3)
            self.assertIsNotNone(o.percepcao.trechos[1].erro)
            self.assertFalse(o.onda)
            self.assertEqual(len({len(c) for c in o.percepcao.centros}),1)

    def test_acentos(self):
        d = neural.carregar()
        for a,b in (("avô","avó"),("sábia","sabiá"),("pê","pé")):
            self.assertIn(a,d["nomes"])
            self.assertIn(b,d["nomes"])
            self.assertFalse(np.array_equal(neural.sintetizar(a,d),neural.sintetizar(b,d)))

