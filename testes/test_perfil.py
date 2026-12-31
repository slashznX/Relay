import tempfile
import unittest
from assistente.perfil import Perfil


class Teste(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.pasta = pasta.name
        self.p = Perfil(self.pasta)

    def test_correcao(self):
        self.p.responder("Eu gosto de café!")
        self.p.responder("Não gosto mais de café.")
        self.assertEqual(Perfil(self.pasta).gostos, {"café": False})

    def test_pergunta(self):
        self.p.responder("chuva = janela")
        self.p.responder("janela = livros")
        self.assertIn("indireta", self.p.responder("chuva"))
        self.p.responder("/pausar")
        self.assertIsNone(self.p.iniciativa())
        self.p.responder("/retomar")
        self.assertIn("chuva", self.p.iniciativa())
        self.assertIsNone(self.p.iniciativa())
        self.p.responder("sim")
        self.assertEqual(self.p.gostos, {"chuva": True})

    def test_aprendizado(self):
        for frase in ["chuva = frio", "sol = calor", "gosto de chuva", "não gosto de sol"]:
            self.p.responder(frase)
        self.assertGreater(self.p.previsoes["frio"], self.p.previsoes["calor"])
        self.assertNotIn("frio", self.p.gostos)
        self.assertEqual(self.p.previsoes, Perfil(self.pasta).previsoes)
        self.p.responder("não gosto de chuva")
        self.assertFalse(self.p.previsoes)
