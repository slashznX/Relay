import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from assistente.agenda import Agenda


class TestAgenda(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.agora = datetime(2026, 12, 31, 23, 50)
        self.agenda = Agenda(self.pasta, lambda: self.agora)

    def test_passagem_de_ano(self):
        self.agenda.executar("Me lembre amanhã às 09:00 de ler")
        self.agenda.executar("me lembra em 15 minutos de alongar")
        self.assertIn("01/01/2027 00:05", self.agenda.executar("/agenda listar"))
        self.assertFalse(self.agenda.avisos())
        self.agora += timedelta(minutes=15)
        nova = Agenda(self.pasta, lambda: self.agora)
        self.assertIn("alongar", nova.avisos()[0])
        self.assertFalse(nova.avisos())
        self.agora += timedelta(hours=9)
        self.assertIn("ler", nova.avisos()[0])

    def test_adiamento(self):
        self.agenda.executar("/agenda adicionar Alongar")
        self.agenda.executar("/agenda adiar 1 5")
        self.assertIn("Alongar", self.agenda.executar("/agenda hoje"))
        self.agenda.executar("/agenda concluir 1")
        self.agora += timedelta(hours=2)
        self.assertFalse(self.agenda.avisos())
        self.assertIn("Alongar", self.agenda.executar("/agenda feitas"))

    def test_exclusao(self):
        self.agenda.executar("/agenda adicionar Compras")
        self.agenda.executar("/agenda apagar 1")
        self.agora += timedelta(minutes=2)
        self.agenda.executar("/agenda confirmar")
        self.assertIn("Compras", self.agenda.executar("/agenda listar"))
        self.agenda.executar("/agenda apagar 1")
        self.agenda.executar("/agenda confirmar")
        self.assertNotIn("Compras", self.agenda.executar("/agenda listar"))

    def test_invalidos(self):
        for msg in ("hoje às 15:00 de sair", "amanhã às 25:00 de sair",
                    "em 0 min de sair", "31/02/2028 08:00 de sair"):
            with self.assertRaises(ValueError):
                self.agenda.executar("me lembre " + msg)
        self.assertNotIn("sair", self.agenda.executar("/agenda listar"))
