import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assistente.computador.permissoes import Permissoes


class TestPermissoes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.pasta = self.raiz / "dados"
        self.aulas = self.raiz / "Aulas de inglês"
        self.pasta.mkdir()
        self.aulas.mkdir()
        self.p = Permissoes(self.pasta)

    def test_conceder_e_revogar(self):
        exemplo = self.aulas / "teste.txt"
        exemplo.write_text("Exemplo")
        self.p.salvar("aulas", self.aulas)
        outra = Permissoes(self.pasta)
        self.assertIn("Exemplo", outra.arquivos.ler("aulas/teste.txt"))
        outra.salvar("aulas")
        with self.assertRaises(ValueError):
            self.p.arquivos.ler("aulas/teste.txt")
        self.assertTrue(exemplo.exists())

    def test_restricoes(self):
        for alias, pasta in (("notas", self.aulas), ("..", self.aulas), ("x", self.raiz),
                             ("x", self.pasta), ("x", "relativo")):
            with self.assertRaises(ValueError):
                self.p.salvar(alias, pasta)
        self.assertFalse(self.p.config.exists())

    def test_preservar_invalido(self):
        for texto in ('{', '{"nome":1}', '{"nome":"a","nome":"b"}'):
            self.p.config.write_text(texto)
            with self.assertRaises(ValueError):
                self.p.salvar("aluno", self.aulas)
            self.assertEqual(self.p.config.read_text(), texto)
            self.assertEqual(list(self.pasta.iterdir()), [self.p.config])

    def test_mudanca_externa(self):
        Permissoes(self.pasta).salvar("aluno", self.aulas)
        with self.assertRaises(ValueError):
            self.p.salvar("escola", self.aulas)
        self.assertIn("aluno", self.p.arquivos.raizes())

    def test_falha_atomica(self):
        self.p.salvar("aulas", self.aulas)
        with patch("os.replace", side_effect=PermissionError), self.assertRaises(PermissionError):
            self.p.salvar("aulas")
        self.assertEqual(self.p.atual, self.p.arquivos.raizes())
        self.assertEqual(list(self.pasta.iterdir()), [self.p.config])
