import tempfile
import unittest
from pathlib import Path

from assistente.central import Central


class TestIniciativa(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.c = Central(self.pasta)
        self.enviar = self.c.responder
        self.enviar("/guardar Relato privado | Lia | Praça | hoje")
        self.enviar("/juntos Planejamos uma festa | Lia | Casa | ontem")
        self.enviar("/juntos Escolhemos uma música | João | Casa | hoje")

    def test_convite(self):
        self.assertIsNone(self.c.iniciativa())
        self.enviar("/recordar ligar")
        pergunta = self.c.iniciativa()
        self.assertIn("lugar", pergunta)
        self.assertNotIn("Casa", pergunta)
        self.assertNotIn("João", pergunta)
        self.assertIsNone(self.c.iniciativa())
        resposta = self.enviar("sim")
        self.assertIn("festa", resposta)
        self.assertIn("música", resposta)
        self.assertNotIn("privado", resposta)
        self.assertEqual(self.c.perfil.eventos, [])
        self.assertIsNone(self.c.iniciativa())
        self.assertIsNone(Central(self.pasta).iniciativa())

    def test_cancelamento(self):
        self.enviar("/recordar ligar")
        self.enviar("/pc abrir paint")
        self.assertIsNone(self.c.iniciativa())
        self.enviar("/cancelar")
        self.assertTrue(self.c.iniciativa())
        self.enviar("/limpar")
        self.assertNotIn("música", self.enviar("sim"))
        self.enviar("/juntos Um novo momento")
        self.enviar("/pausar")
        self.assertIsNone(self.c.iniciativa())
        self.enviar("/retomar")
        self.assertTrue(self.c.iniciativa())
        self.assertNotIn("novo momento", self.enviar("pular"))

    def test_diario(self):
        self.assertIn("música", self.enviar("Como foi meu dia?"))
        self.assertNotIn("festa", self.enviar("/diário hoje"))
        self.assertIn("festa", self.enviar("Como foi minha semana?"))

    def test_motivo_e_resposta(self):
        self.enviar("livro = janela")
        self.c.iniciativa()
        self.assertIn("previsão", self.enviar("Por quê?"))
        self.enviar("não")
        self.assertEqual(self.c.perfil.gostos, {"janela": False})
