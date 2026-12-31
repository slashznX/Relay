import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from assistente.rotinas import Rotinas


class TestRotinas(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.hoje = date(2024, 2, 28)
        self.app = Rotinas(self.raiz, lambda: self.hoje)
        self.cmd = self.app.executar
        self.cmd("/rotina criar Ler à noite")

    def test_duplicata_e_id(self):
        self.assertIn("já existe", self.cmd("/rotina criar ler   À NOITE"))
        self.assertIn("#2", self.cmd("/rotina criar Caminhar"))
        self.assertIn("não encontrada", self.cmd("/rotina marcar 3"))
        self.assertIn("Ler à noite", self.cmd("/rotina hoje"))

    def test_dia_unico_e_reinicio(self):
        self.cmd("/rotina marcar 1")
        self.assertIn("já marcado", self.cmd("/rotina marcar #1"))
        app = Rotinas(self.raiz, lambda: self.hoje)
        self.assertIn("feito", app.executar("/rotina hoje"))
        self.assertIn("1 de 1", app.executar("/rotina progresso 1"))
        app.executar("/rotina desmarcar 1")
        self.assertIn("em aberto", self.cmd("/rotina hoje"))
        self.assertIn("0 de 1", self.cmd("/rotina progresso 1"))

    def test_sequencia_interrompida(self):
        self.cmd("/rotina marcar 1")
        self.hoje += timedelta(days=1)
        self.assertIn("em aberto", self.cmd("/rotina hoje"))
        self.assertIn("1 dia", self.cmd("/rotina progresso 1"))
        self.cmd("/rotina marcar 1")
        self.assertIn("2 dias", self.cmd("/rotina progresso 1"))
        self.hoje += timedelta(days=2)
        self.assertIn("0 dias", self.cmd("/rotina progresso 1"))
        self.cmd("/rotina marcar 1")
        self.assertIn("3 de 4", self.cmd("/rotina progresso 1"))

    def test_semana_movel(self):
        for _ in range(9):
            self.cmd("/rotina marcar 1")
            self.hoje += timedelta(days=1)
        resumo = self.cmd("/rotina progresso 1")
        self.assertIn("6 de 7", resumo)
        self.assertIn("9 dias", resumo)
        self.assertNotIn("28/02", resumo)

    def test_cancelar(self):
        for outra in ("/rotina ajuda", "/rotina hoje", "/rotina cancelar", "/rotina confirmar agora"):
            self.cmd("/rotina apagar 1")
            self.cmd(outra)
            self.cmd("/rotina confirmar")
            self.assertIn("#1", self.cmd("/rotina hoje"))
        self.cmd("/rotina apagar 1")
        self.app.cancelar()
        self.cmd("/rotina confirmar")
        self.assertIn("#1", self.cmd("/rotina hoje"))

    def test_expiracao(self):
        with patch("assistente.rotinas.time.monotonic", side_effect=[0, 60]):
            self.cmd("/rotina apagar 1")
            self.cmd("/rotina confirmar")
        self.assertIn("#1", self.cmd("/rotina hoje"))

    def test_apagar_confirmado(self):
        self.cmd("/rotina marcar 1")
        self.cmd("/rotina criar Caminhar")
        self.cmd("/rotina marcar 2")
        self.cmd("/rotina apagar 1")
        self.cmd("/rotina confirmar")
        self.assertNotIn("Ler", self.cmd("/rotina hoje"))
        with closing(sqlite3.connect(self.app.arquivo)) as banco:
            self.assertEqual(banco.execute("SELECT habito FROM marcacoes").fetchall(), [(2,)])
        self.assertIn("#3", self.cmd("/rotina criar Ler à noite"))
