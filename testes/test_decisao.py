from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from assistente.central import Central


class TestDecisao(TestCase):
    def setUp(self):
        self.c = Central(Path(self.enterContext(TemporaryDirectory())))
        self.c.agenda.relogio = lambda: datetime(2028, 1, 2, 10, 0)
        self.enviar = self.c.responder

    def test_janela(self):
        self.enviar("crie uma tarefa Ler")
        self.enviar("me lembre hoje às 10:20 de sair")
        resposta = self.enviar("O que devo fazer agora?")
        self.assertIn("20 min", resposta)
        self.assertIn("Nenhuma etapa", resposta)
        self.assertIn("10 min", self.enviar("Tenho 10 minutos, o que posso fazer?"))

    def test_sem_efeitos(self):
        self.assertIn("Não encontrei", self.enviar("Por onde começo?"))
        self.enviar("crie uma tarefa Escrever")
        self.assertIn("Escrever", self.enviar("qual é a prioridade?"))
        self.assertIn("Escrever", self.enviar("/agenda listar"))
        self.enviar("/agenda concluir 1")
        self.assertIn("Não encontrei", self.enviar("Por onde começo?"))
