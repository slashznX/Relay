from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch
import io
import wave
import time
import tkinter as tk
import gc

import numpy as np

from assistente.interface import abrir
from assistente.central import Central
from assistente.audicao.contexto import sintetizar
from assistente.audicao.sinal import Ouvido
from assistente.audicao.exemplos import Exemplos
from assistente.audicao.palavras import Palavras
from testes.test_audicao import amostra
from assistente.voz_propria import wav
from assistente.fala import Voz
from testes.test_audicao import filhos


class ContextoAudio(TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.pasta = Path(self.enterContext(TemporaryDirectory()))

    def test_aprendizado_pessoal(self):
        exemplos = Exemplos(self.pasta)
        modelo = Palavras(None)
        for nome in ("diário", "campainha"):
            exemplos.ensinar(nome, amostra(440))
            exemplos.ensinar(nome, amostra(445))
            with patch.object(modelo, "classificar", return_value="agenda"):
                self.assertEqual(modelo.sugerir(amostra(442), exemplos),
                                 "diário" if nome == "diário" else None)
            self.assertIsNone(exemplos.consulta(amostra(442)))
            exemplos.esquecer(nome)

    def test_contexto(self):
        c = Central(self.pasta)
        o = Ouvido()
        o.receber(.5*np.sin(2*np.pi*200*np.arange(16000)/16000))
        o.finalizar()
        c.som.atualizar("PC", sintetizar(o, "Saída"))
        c.som.atualizar("microfone", sintetizar(o, "Entrada"))
        self.assertIn("Saída", c.responder("O que você ouviu no PC?"))
        self.assertIn("200 Hz", c.responder("E o tom?"))
        self.assertIn("Saída", c.responder("E o ritmo?"))
        self.assertIn("Não consigo contar", c.responder("Quem falou?"))
        c.responder("/limpar")
        self.assertIn("Sem medições", c.responder("O que você ouviu?"))
        self.assertFalse(c.perfil.momentos.itens)

    def test_voz_sem_reproducao(self):
        v = Voz()
        v.propria = True
        destino = self.pasta / "voz.wav"
        with patch("subprocess.Popen") as processo:
            v.falar("Bom dia!", arquivo_teste=destino)
            processo.assert_not_called()
        with wave.open(io.BytesIO(destino.read_bytes())) as som:
            self.assertEqual(som.getframerate(), 22050)
            pcm = np.frombuffer(som.readframes(som.getnframes()), dtype="<i2")
            self.assertGreater(np.std(pcm), 100)
            self.assertLess(np.abs(pcm).max(), 23000)
        self.assertNotEqual(destino.read_bytes(), wav("Boa tarde."))

    def test_revisar_antes_de_salvar(self):
        arquivo = self.pasta / "voz.wav"
        arquivo.write_bytes(wav("Minha agenda"))
        with patch("assistente.audicao.fontes.entradas", return_value={}), \
             patch("tkinter.filedialog.askopenfilename", return_value=str(arquivo)):
            raiz = abrir(self.pasta)
            self.addCleanup(raiz.destroy)
            raiz.withdraw()
            def botao(nome):
                return next(w for w in filhos(raiz) if isinstance(w, tk.Button) and w["text"] == nome)
            botao("Microfone").invoke()
            botao("Abrir áudio ou vídeo").invoke()
            fim = time.monotonic()+5
            while botao("Analisar sessão")["state"] == "disabled" and time.monotonic() < fim:
                raiz.update()
                time.sleep(.02)
            botao("Analisar sessão").invoke()
            botao("Revisar para guardar").invoke()
            self.assertFalse((self.pasta / "momentos.json").exists())
            botao("Guardar").invoke()
            perfil = Central(self.pasta).perfil
            self.assertEqual(perfil.momentos.itens[0]["origem"], "análise local")
            self.assertIn("Análise revisada", perfil.responder("/lembrar"))
