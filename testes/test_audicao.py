from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, MagicMock
import numpy as np
import tkinter as tk
from assistente.audicao.sinal import Ouvido, TAXA
from assistente.audicao.exemplos import Exemplos
from assistente.audicao.fontes import analisar_arquivo, Microfone, Loopback, sf
from assistente.interface import abrir


def tom(hz=440, taxa=TAXA):
    return np.sin(2*np.pi*hz*np.arange(taxa//2)/taxa).astype("float32")*.4


def amostra(hz):
    o = Ouvido()
    o.receber(tom(hz))
    return o.finalizar()[2]


def filhos(w):
    for c in w.winfo_children():
        yield c
        yield from filhos(c)


class TestOuvido(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.ex = Exemplos(self.pasta)

    def test_silencio(self):
        o = Ouvido()
        self.assertFalse(o.receber(np.zeros(TAXA)))
        self.assertIsNone(o.ultimo)

    def test_tom_segmentado(self):
        o = Ouvido()
        for dados in np.array_split(tom(), 19):
            o.receber(dados)
        self.assertEqual(o.pico, 450)
        self.assertEqual(len(o.receber(np.zeros(TAXA))), 1)
        self.assertEqual(o.ativos, 25)
        self.assertFalse(list(self.pasta.iterdir()))

    def test_exemplos(self):
        a, b = amostra(440), amostra(1600)
        self.ex.ensinar("agenda", a)
        self.assertIsNone(self.ex.consulta(a))
        self.ex.ensinar("agenda", a)
        self.assertIsNone(Exemplos(self.pasta).consulta(a))
        self.ex.ensinar("agenda", amostra(445))
        self.assertEqual(Exemplos(self.pasta).consulta(a), "/agenda hoje")
        self.assertIsNone(self.ex.consulta(b))
        self.ex.ensinar("outro", a)
        self.assertIsNone(self.ex.consulta(a))
        self.ex.esquecer("agenda")
        self.assertNotIn("agenda", Exemplos(self.pasta).identificar(a))
        self.ex.ensinar("/pc confirmar", b)
        self.ex.ensinar("/pc confirmar", b)
        self.assertIsNone(self.ex.consulta(b))

    def test_arquivo_estereo(self):
        dados = tom(440, 48000)
        for extensao in ("wav", "flac", "ogg", "mp3"):
            p = self.pasta / ("teste." + extensao)
            sf.write(p, np.column_stack([dados, dados]), 48000)
            o, eventos = analisar_arquivo(p, -42, self.ex)
            self.assertTrue(eventos)
            self.assertGreaterEqual(o.ativos, 24)

    @patch("assistente.audicao.fontes.sd.InputStream")
    def test_captura(self, stream):
        mic = Microfone(2, 48000)
        mic._audio(tom(440,48000)[:, None], 24000, None, False)
        o = Ouvido()
        mic.consumir(o)
        self.assertEqual(o.pico, 450)
        mic.fechar()
        stream.return_value.close.assert_called_once()

    def test_loopback(self):
        saidas = MagicMock()
        loop = Loopback(saidas, 16, 48000, 2)
        dados = tom(440, 48000)
        loop._receber(np.column_stack([dados, dados]).tobytes(), 24000, None, False)
        o = Ouvido()
        loop.consumir(o)
        self.assertEqual(o.pico, 450)
        loop.fechar()
        saidas.api.open.return_value.close.assert_called_once()

    @patch("assistente.audicao.fontes.entradas", return_value={"Entrada de teste": (1, 48000)})
    @patch("assistente.audicao.fontes.Microfone")
    @patch("assistente.audicao.fontes.SaidasPC")
    @patch("assistente.fala.Voz.falar")
    def test_controles(self, falar, saidas, mic, entradas):
        saidas.return_value.entradas.return_value = {"Som de teste": (2, 48000, 2)}
        raiz = abrir(self.pasta)
        raiz.withdraw()
        def clicar(texto):
            next(w for w in filhos(raiz) if isinstance(w, tk.Button) and w["text"] == texto).invoke()
        try:
            clicar("Microfone")
            clicar("Som do PC")
            mic.assert_not_called()
            saidas.return_value.abrir.assert_not_called()
            clicar("Ligar microfone")
            clicar("Ligar áudio do PC")
            clicar("Ligar voz")
            falar.assert_called_once()
            clicar("Voz ligada")
            clicar("Desligar microfone")
            mic.return_value.fechar.assert_called_once()
        finally:
            raiz.destroy()
        saidas.return_value.abrir.return_value.fechar.assert_called_once()
        saidas.return_value.fechar.assert_called_once()
