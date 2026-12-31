import gc
from pathlib import Path
from tempfile import TemporaryDirectory
import tkinter as tk
from tkinter.scrolledtext import ScrolledText
from unittest import TestCase
from unittest.mock import patch

from assistente.apoio import Pausa, sugerir
from assistente.central import Central
from assistente.interface import abrir
from testes.test_interface import widgets


class TestApoio(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.c = Central(self.pasta)

    def test_historico_sem_esquecimento(self):
        self.c.responder("gosto de café")
        self.c.responder("não gosto mais de café")
        perfil = Central(self.pasta).perfil
        ajuda = sugerir(perfil, "Você ainda gosta de café?")
        self.assertEqual(ajuda.sugestao, "Não gosto de café.")
        self.assertIn("/origem café", ajuda.fontes[0])
        self.assertEqual(len(perfil.eventos), 2)

    def test_antigo_mais_relevante_e_conflito(self):
        p = self.c.perfil
        p.guardar_momento("Projeto jardim fica no bloco A")
        for i in range(5):
            p.guardar_momento(f"Projeto distinto {i}")
        pergunta = "Onde fica o projeto jardim?"
        self.assertIn("#1 ", sugerir(p, pergunta).fontes[0])
        p.guardar_momento("Projeto jardim fica no bloco B")
        ajuda = sugerir(p, pergunta)
        self.assertIn("qual situação", ajuda.sugestao)
        self.assertEqual(len(ajuda.fontes), 2)
        self.assertTrue(all("jardim" in f for f in ajuda.fontes))
        self.assertEqual(len(p.momentos.itens), 7)

    def test_sem_comandos_ou_gravacao_automatica(self):
        self.c.responder("estudar inglês amanhã às nove")
        for texto in ("/plano confirmar", "/rede ligar", "gosto de café"):
            sugerir(self.c.perfil, texto)
        self.assertFalse(self.c.online)
        self.assertFalse(self.c.perfil.gostos)
        self.assertIn("Nenhum", self.c.responder("/plano listar"))
        self.assertFalse(sugerir(self.c.perfil, "Qual a senha?").fontes)
        self.assertEqual(sugerir(self.c.perfil, "O que é fotossíntese?").pesquisa, "fotossíntese")

    def test_pausa_sem_repeticao(self):
        p = Pausa()
        for t, v, esperado in [(0,0,False), (8,0,False), (9,1,False), (13,2,False),
                               (17,2,False), (18,2,True), (21,2,False), (25,0,False),
                               (26,None,False), (28,None,True)]:
            self.assertEqual(p.pronta("Quando?", v, t), esperado)

    def test_painel(self):
        self.addCleanup(gc.collect)
        with patch("assistente.apoio.painel.consultar") as wiki, patch("assistente.apoio.painel.Leitor") as leitor:
            self.c.responder("gosto de chá")
            raiz = abrir(self.pasta)
            try:
                raiz.withdraw()
                def clicar(titulo):
                    next(w for w in widgets(raiz) if isinstance(w, tk.Button) and w["text"] == titulo).invoke()
                clicar("Apoio à conversa")
                painel = raiz._gestor_telas.pilha[-1]
                entrada, saida, resultado = [w for w in widgets(painel) if isinstance(w, ScrolledText)]
                entrada.insert("1.0", "Você gosta de chá?")
                clicar("Sugerir resposta")
                self.assertIn("Gosto de chá.", saida.get("1.0", "end"))
                clicar("Pesquisar")
                self.assertIn("Rede desligada", resultado.get("1.0", "end"))
                wiki.assert_not_called()
                leitor.assert_not_called()
                clicar("Apontar texto")
                painel.fechar()
                leitor.return_value.parar.assert_called_once()
                self.assertFalse(raiz._gestor_telas.pilha)
            finally:
                raiz.destroy()
