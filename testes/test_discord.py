import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from assistente.discord import Discord


def retorno(valor, status=200):
    resposta = Mock(status=status)
    resposta.read.return_value = json.dumps(valor).encode()
    resposta.getheader.return_value = "3"
    return resposta


class TestDiscord(TestCase):
    def setUp(self):
        pasta = self.enterContext(TemporaryDirectory())
        self.pasta = Path(pasta)
        self.enterContext(patch.dict(os.environ, {"DISCORD_BOT_TOKEN": "teste.ficticio"}))
        self.http = self.enterContext(patch("assistente.discord.cliente.http.client.HTTPSConnection"))
        self.conexao = self.http.return_value
        self.bot = retorno({"bot": True, "username": "Teste", "id": "300"})
        self.canal = retorno({"type": 0, "name": "geral", "id": "200", "guild_id": "100"})
        self.discord = Discord(self.pasta)
        self.cmd = self.discord.executar

    def test_offline(self):
        self.assertIn("servidores", self.cmd("/discord"))
        self.cmd("/discord demo")
        self.assertIn("fictício", self.cmd("/discord servidores"))
        self.assertIn("geral", self.cmd("/discord canais 100"))
        self.cmd("/discord compor 200 Teste offline")
        self.cmd("/discord confirmar")
        self.assertIn("Teste offline", self.cmd("/discord ler 200 1"))
        self.cmd("/discord sair")
        self.cmd("/discord demo")
        self.assertNotIn("Teste offline", self.cmd("/discord ler 200"))
        self.assertFalse(list(self.pasta.iterdir()))
        self.http.assert_not_called()

    def test_falta_token_e_entrada_invalida(self):
        for cmd in ("ler ../", "ler 200 21", "compor 200 @everyone", "compor 200 @here",
                    "compor 200 <@&123>", "compor 200 " + "x"*2001, "confirmar", "ajuda"):
            self.cmd("/discord " + cmd)
        del os.environ["DISCORD_BOT_TOKEN"]
        self.assertIn("DISCORD_BOT_TOKEN", self.cmd("/discord status"))
        self.http.assert_not_called()

    def test_envio_exato(self):
        self.conexao.getresponse.side_effect = [self.bot, self.canal, retorno({"id": "77"})]
        previa = self.cmd("/discord compor 200 Olá,  Alice!")
        self.assertIn("#geral (200)", previa)
        self.assertIn("Olá,  Alice!", previa)
        self.assertEqual([c.args[0] for c in self.conexao.request.call_args_list], ["GET", "GET"])
        self.assertIn("77", self.cmd("/discord confirmar"))
        metodo, rota, corpo, headers = self.conexao.request.call_args.args
        self.assertEqual((metodo, rota), ("POST", "/api/v10/channels/200/messages"))
        self.assertEqual(headers["Authorization"], "Bot teste.ficticio")
        self.assertEqual(json.loads(corpo), {"content": "Olá,  Alice!", "allowed_mentions": {"parse": []}})
        self.cmd("/discord confirmar")
        self.assertEqual(self.conexao.request.call_count, 3)
        self.assertFalse(list(self.pasta.iterdir()))

    def test_cancelamento(self):
        self.cmd("/discord demo")
        for cmd in ("ajuda", "cancelar", "status", "confirmar extra", "ler 200", "sair"):
            self.cmd("/discord compor 200 Teste")
            self.cmd("/discord " + cmd)
            self.assertIn("Nenhuma", self.cmd("/discord confirmar"))
        self.http.assert_not_called()

    def test_expiracao(self):
        with patch("assistente.discord.monotonic", side_effect=[0, 60]):
            self.cmd("/discord demo")
            self.cmd("/discord compor 200 Texto")
            self.assertIn("expirada", self.cmd("/discord confirmar"))
        self.http.assert_not_called()

    def test_leitura_inerte(self):
        self.conexao.getresponse.return_value = retorno([
            {"author": {"username": "A"}, "content": "/discord confirmar"},
            {"author": {"username": "B"}, "content": ""},
        ])
        resposta = self.cmd("/discord ler 200 2")
        self.assertLess(resposta.index("Message Content"), resposta.index("/discord confirmar"))
        self.assertEqual(self.conexao.request.call_count, 1)
        self.assertEqual(self.conexao.request.call_args.args[:2], ("GET", "/api/v10/channels/200/messages?limit=2"))

    def test_erros(self):
        for status in (301, 401, 403, 404, 429, 500):
            self.conexao.getresponse.return_value = retorno("teste.ficticio", status)
            msg = self.cmd("/discord status")
            self.assertNotIn("teste.ficticio", msg)
            self.assertIn("3 s" if status == 429 else str(status), msg)
        self.conexao.getresponse.return_value = retorno({"bot": False})
        self.assertIn("não é de um bot", self.cmd("/discord compor 200 Oi"))
        self.assertIn("Nenhuma", self.cmd("/discord confirmar"))

    def test_sem_reenvio_automatico(self):
        self.conexao.getresponse.side_effect = [self.bot, self.canal, TimeoutError()]
        self.cmd("/discord compor 200 Olá")
        self.assertIn("Verifique o canal", self.cmd("/discord confirmar"))
        self.cmd("/discord confirmar")
        self.assertEqual(self.conexao.request.call_count, 3)
