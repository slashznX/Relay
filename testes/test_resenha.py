import gc
import json
import tempfile
from pathlib import Path
import tkinter as tk
from unittest import TestCase
from unittest.mock import patch
from assistente.discord.resenha import analisar, importar, selecionar, DEMO, Contagem
from assistente.interface import abrir
from testes.test_interface import widgets
from assistente.linguagem import modelo


class Resenha(TestCase):
    def setUp(self):
        self.addCleanup(gc.collect)
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("http.client.HTTPSConnection",side_effect=AssertionError))

    def test_regras(self):
        estilo = analisar(DEMO)
        self.assertEqual(estilo.escrever("Você vai jogar hoje?"),"[Imitação local] mano vc vai jogar hj?? kkkkk")
        self.assertIn("bora",estilo.responder("Vamos jogar?"))
        self.assertNotIn("kkkk",estilo.responder("Estou triste"))
        self.assertNotEqual(estilo.escrever("Oi"),estilo.escrever("Oi",1))

    def test_ignorar(self):
        for s in ("@everyone","https://exemplo.org","/pc confirmar","<@123>","123456789"):
            with self.assertRaises(ValueError):
                analisar(DEMO).escrever(s)
        with self.assertRaises(ValueError):
            analisar("oi\n"*30)

    def test_filtros(self):
        msg = dict(id="100",author={"id":"99"},guild_id="20",content="exemplo")
        stats = Contagem()
        outros = [msg,msg,dict(msg,author={"id":"88"}),dict(msg,flags=64),
                  dict(msg,author={"id":"99","bot":True}),dict(msg,guild_id="900")]
        self.assertEqual(list(selecionar(outros,"99","20",stats)),["exemplo"])
        self.assertEqual((stats.lidas,stats.ignoradas,stats.repetidas),(6,4,1))
        with self.assertRaises(ValueError):
            list(selecionar([msg]))

    def test_arquivos(self):
        p = self.pasta/"exemplos.json"
        p.write_text(json.dumps(DEMO.splitlines()),encoding="utf8")
        self.assertEqual(importar(p),DEMO)
        with self.assertRaises(ValueError):
            importar(p,"99")
        p.write_text(json.dumps({"messages":[{"author_id":"99","content":s} for s in DEMO.splitlines()]}))
        self.assertEqual(importar(p,"99"),DEMO)
        txt = self.pasta/"minhas.txt"
        txt.write_text(DEMO,encoding="utf8")
        self.assertEqual(importar(txt),DEMO)

    def test_paineis(self):
        root = abrir(self.pasta)
        self.addCleanup(root.destroy)
        root.withdraw()
        erros = []
        root.report_callback_exception = lambda *args: erros.append(args)
        def clicar(nome):
            next(w for w in widgets(root) if isinstance(w,tk.Button) and w["text"]==nome).invoke()
            root.update()
        clicar("Resenha")
        clicar("Demonstração")
        self.assertTrue(any(isinstance(w,tk.Label) and "[Imitação local]" in w["text"] for w in widgets(root)))
        clicar("Simular resposta")
        clicar("Limpar")
        root._gestor_telas.pilha[-1].destroy()
        self.assertFalse(erros,erros)
