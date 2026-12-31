import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assistente.central import Central


class TestCentral(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.c = Central(self.pasta)
        self.enviar = self.c.responder

    def test_nota(self):
        self.enviar("crie uma nota Livros: ficção")
        self.assertFalse((self.pasta / "notas/Livros.txt").exists())
        self.enviar("/pc confirmar")
        self.assertIn("ficção", self.enviar("/pc ler notas/Livros.txt"))

    @patch("assistente.computador.windows.abrir")
    def test_cancelamento_cruzado(self, abrir):
        self.enviar("abra a calculadora")
        self.enviar("/juntos")
        self.enviar("/pc confirmar")
        abrir.assert_not_called()
        self.enviar("/guardar Viagem")
        self.enviar("/apagar 1")
        self.enviar("/pc apps")
        self.enviar("/confirmar")
        self.assertIn("Viagem", self.enviar("/lembrar"))

    @patch("assistente.computador.windows.abrir")
    @patch("http.client.HTTPSConnection", side_effect=AssertionError)
    def test_mensagem_nunca_vira_comando(self, http, abrir):
        self.enviar("/discord demo")
        self.enviar("/discord compor 200 /pc abrir calculadora")
        self.enviar("/discord confirmar")
        self.assertIn("/pc abrir calculadora", self.enviar("/discord ler 200"))
        self.enviar("/pc confirmar")
        abrir.assert_not_called()
        http.assert_not_called()
        self.assertFalse(self.c.perfil.eventos)

    @patch("webbrowser.open_new_tab")
    def test_rascunho(self, abrir):
        self.enviar("/rede ligar")
        self.enviar("/whatsapp rascunho +5511999999999 | teste")
        self.enviar("/agenda")
        self.enviar("/whatsapp confirmar")
        abrir.assert_not_called()

    @patch("webbrowser.open_new_tab")
    @patch("http.client.HTTPSConnection", side_effect=AssertionError)
    def test_modo_local(self, http, abrir):
        self.c.modulos["/discord"].configurar("token.teste")
        for acao in ("status", "servidores", "canais 100", "ler 200", "compor 200 oi", "confirmar"):
            self.assertIn("Modo local", self.enviar("/discord " + acao))
        self.assertIn("Simulação local", self.enviar("/whatsapp rascunho +12025550100 | teste"))
        self.enviar("/whatsapp confirmar")
        self.enviar("/rede ligar")
        self.enviar("/whatsapp confirmar")
        self.enviar("/whatsapp rascunho +12025550100 | teste")
        self.enviar("/rede desligar")
        self.enviar("/whatsapp confirmar")
        abrir.assert_not_called()
        http.assert_not_called()
        self.enviar("/rede ligar")
        self.enviar("/whatsapp rascunho +12025550100 | teste")
        self.enviar("/whatsapp confirmar")
        abrir.assert_called_once()
        self.assertFalse(Central(self.pasta).online)

    def test_edicao_interrompida(self):
        self.enviar("/guardar Piquenique")
        self.enviar("/editar 1 texto | Cinema")
        self.enviar("/rotina hoje")
        self.enviar("/confirmar")
        self.assertIn("Piquenique", self.enviar("/historia linha"))

    def test_aviso_inerte(self):
        self.enviar("Me lembre em 5 minutos de /pc abrir paint")
        self.assertIn("/pc abrir paint", self.enviar("/agenda listar"))
        self.assertFalse(self.c.perfil.gostos)

    def test_cancelar(self):
        self.enviar("/discord demo")
        self.enviar("/discord compor 200 teste")
        self.enviar("/cancelar")
        self.assertIn("Nenhuma", self.enviar("/discord confirmar"))
