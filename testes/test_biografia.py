import tempfile
import unittest
from pathlib import Path

from assistente.memoria.biografia import Biografia
from assistente.perfil import Perfil


class TesteBiografia(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = Path(pasta.name)
        self.perfil = Perfil(self.pasta)
        self.bio = Biografia(self.perfil)
        salvar = self.perfil.guardar_momento
        salvar("Tarde de sol", "Júlia, Ana", "São Paulo", "10/01/2020", True)
        salvar("Piquenique", "Mariana", "São Paulo")
        salvar("Chuva", "Julia", "Curitiba", "09/01/2020")
        salvar("Leitura", "Ana", "Sao Paulo", "10/01/2020")
        salvar("Júlia na praia", "Maria", "Rio de Janeiro")

    def test_linha(self):
        texto = self.bio.executar("/história linha")
        self.assertLess(texto.index("Chuva"), texto.index("Tarde de sol"))
        self.assertLess(texto.index("Tarde de sol"), texto.index("Leitura"))
        self.assertLess(texto.index("Leitura"), texto.index("Sem data informada"))
        self.assertLess(texto.index("Sem data informada"), texto.index("Piquenique"))
        self.assertIn("Você me contou", texto)

    def test_relacoes(self):
        texto = self.bio.executar("/historia relacionados #1")
        self.assertNotIn("Tarde de sol", texto)
        self.assertNotIn("Júlia na praia", texto)
        self.assertIn("Pessoas em comum · Julia", texto)
        self.assertIn("Mesmo lugar · São Paulo", texto)
        self.assertLess(texto.index("Leitura"), texto.index("Chuva"))
        self.assertIn("existente", self.bio.executar("/historia relacionados 0"))

    def test_nomes_e_lugares(self):
        self.assertNotIn("Mariana", self.bio.executar("/historia pessoa Ana"))
        self.assertNotIn("Júlia na praia", self.bio.executar("/historia pessoa julia"))
        self.assertIn("Tarde de sol", self.bio.executar("/historia pessoa julia"))
        self.assertEqual(self.bio.executar("/historia lugar sao paulo").count("Você me contou"), 3)
        self.assertIn("Nenhum", self.bio.executar("/historia lugar Paulo"))
        self.assertEqual(self.bio.executar("/historia juntos").count("Você me contou"), 1)

    def test_ausencias(self):
        self.perfil.guardar_momento("A")
        self.perfil.guardar_momento("B")
        self.assertIn("Nenhum outro", self.bio.executar("/historia relacionados 6"))

    def test_leitura_sem_cache(self):
        self.perfil.responder("gosto de café")
        self.perfil.responder("/corrigir não gosto de café")
        antes = {f: f.read_bytes() for f in self.pasta.iterdir()}
        self.assertIn("Correções registradas · 1", self.bio.executar("/historia preferencias"))
        self.assertIn("Relatos · 5", self.bio.executar("/historia"))
        self.bio.cancelar()
        self.assertEqual(antes, {f: f.read_bytes() for f in self.pasta.iterdir()})
        self.perfil.momentos.apagar({1})
        self.assertNotIn("Tarde de sol", self.bio.executar("/historia linha"))
