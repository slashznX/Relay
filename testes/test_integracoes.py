import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from assistente.central import Central
from assistente.integracoes import Conectores
from assistente.integracoes import conectores as mod
from assistente.linguagem.pedidos import traduzir


def resposta(corpo=b'{"ok": true}', status=200):
    item = Mock(status=status)
    item.read.return_value = corpo
    return item


TELEGRAM = {
    "url": "https://api.telegram.org/bot{chave}/sendMessage",
    "consulta": "https://api.telegram.org/bot{chave}/getMe",
    "campo": "text",
    "fixos": {"chat_id": "42"},
    "chave": "12345:SEGREDO",
}


class Base(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.http = self.enterContext(patch("assistente.integracoes.conectores.http.client.HTTPSConnection"))
        self.enterContext(patch("assistente.integracoes.conectores.http.client.HTTPConnection",
                                side_effect=AssertionError))
        self.conexao = self.http.return_value
        self.conexao.getresponse.return_value = resposta()
        self.app = Conectores(self.pasta)
        self.app.online = True
        self.cmd = self.app.executar


class TestConectores(Base):
    def test_demo_offline(self):
        self.app.online = False
        self.http.side_effect = AssertionError
        self.assertIn("Conectores", self.cmd("/conector"))
        self.assertIn("Nenhum", self.cmd("/conector listar"))
        self.cmd("/conector demo")
        self.assertIn("exemplo", self.cmd("/conector listar"))
        self.assertIn("fictício", self.cmd("/conector consultar exemplo"))
        previa = self.cmd("/conector enviar exemplo | /conector confirmar")
        self.assertIn("Prévia", previa)
        self.assertIn("simulado", self.cmd("/conector confirmar"))
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.assertIn("desativada", self.cmd("/conector sair"))
        self.assertIn("Modo local", self.cmd("/conector consultar exemplo"))
        self.http.assert_not_called()

    def test_modo_local_no_modulo(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        self.app.online = False
        self.assertIn("Modo local", self.cmd("/conector consultar telegram"))
        self.assertIn("Modo local", self.cmd("/conector enviar telegram | Oi"))
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.assertIsNone(self.app.pendente)
        self.assertIn("telegram", self.cmd("/conector listar"))
        self.assertNotIn("SEGREDO", self.cmd("/conector listar"))
        self.http.assert_not_called()

    def test_envio_real(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        self.conexao.getresponse.return_value = resposta(b'{"ok": true, "result": {"message_id": 7}}')
        previa = self.cmd("/conector enviar telegram | Olá,  mundo!\nSegunda linha")
        self.assertIn("Prévia", previa)
        self.assertIn("bot<oculto>", previa)
        self.assertNotIn("SEGREDO", previa)
        self.conexao.request.assert_not_called()
        saida = self.cmd("/conector confirmar")
        self.assertIn("HTTP 200", saida)
        self.assertIn("message_id", saida)
        self.assertNotIn("SEGREDO", saida)
        metodo, caminho, corpo, cabecalhos = self.conexao.request.call_args.args
        self.assertEqual((metodo, caminho), ("POST", "/bot12345:SEGREDO/sendMessage"))
        self.assertEqual(cabecalhos["Content-Type"], "application/json; charset=utf-8")
        self.assertEqual(json.loads(corpo), {"chat_id": "42", "text": "Olá,  mundo!\nSegunda linha"})
        self.assertEqual(self.http.call_args.kwargs, {"timeout": 8})
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.assertEqual(self.conexao.request.call_count, 1)

    def test_consulta_e_cabecalho(self):
        mod.salvar(self.pasta, "notion", {
            "url": "https://api.notion.com/v1/pages",
            "consulta": "https://api.notion.com/v1/users/me",
            "campo": "content",
            "cabecalho": "Authorization",
            "formato": "Bearer {chave}",
            "chave": "TOKEN-SECRETO",
        })
        self.conexao.getresponse.return_value = resposta(b'{"ok": true, "eco": "TOKEN-SECRETO"}')
        saida = self.cmd("/conector consultar notion")
        self.assertIn("Conteúdo externo", saida)
        self.assertIn("HTTP 200", saida)
        self.assertNotIn("TOKEN-SECRETO", saida)
        self.assertIn("<oculto>", saida)
        metodo, caminho, corpo, cabecalhos = self.conexao.request.call_args.args
        self.assertEqual((metodo, caminho, corpo), ("GET", "/v1/users/me", None))
        self.assertEqual(cabecalhos["Authorization"], "Bearer TOKEN-SECRETO")
        self.assertNotIn("TOKEN-SECRETO", self.cmd("/conector listar"))
        self.cmd("/conector enviar notion | texto")
        self.cmd("/conector confirmar")
        self.assertEqual(self.conexao.request.call_args.args[0], "POST")
        self.assertEqual(self.conexao.request.call_args.args[1], "/v1/pages")

        mod.salvar(self.pasta, "webhook", {"url": "https://example.org/hook", "campo": "text"})
        self.assertIn("não tem URL de consulta", self.cmd("/conector consultar webhook"))
        self.cmd("/conector enviar webhook | aviso")
        self.cmd("/conector confirmar")
        metodo, caminho, corpo, cabecalhos = self.conexao.request.call_args.args
        self.assertEqual((metodo, caminho), ("POST", "/hook"))
        self.assertEqual(json.loads(corpo), {"text": "aviso"})
        self.assertNotIn("Authorization", cabecalhos)

    def test_erros_http(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        for status, trecho in ((302, "redirecionou"), (401, "chave"), (403, "permissões"),
                               (404, "endereço"), (429, "Aguarde"), (500, "HTTP 500")):
            self.conexao.getresponse.return_value = resposta(b"detalhe secreto", status)
            saida = self.cmd("/conector consultar telegram")
            self.assertIn(trecho, saida)
            self.assertNotIn("SEGREDO", saida)
            self.assertNotIn("detalhe", saida)
        self.conexao.getresponse.side_effect = OSError("falha")
        self.assertIn("Sem resposta válida", self.cmd("/conector consultar telegram"))
        self.conexao.getresponse.side_effect = None

    def test_resposta_limites(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        self.conexao.getresponse.return_value = resposta(b"x" * (mod.MAX_CORPO + 50))
        saida = self.cmd("/conector consultar telegram")
        self.assertIn("…", saida)
        self.assertLess(len(saida), mod.MAX_RESPOSTA + 120)
        self.conexao.getresponse.return_value = resposta(b"")
        self.assertIn("(resposta vazia)", self.cmd("/conector consultar telegram"))

    def test_confirmacao_segura(self):
        dados = mod.salvar(self.pasta, "telegram", TELEGRAM)
        with patch("assistente.integracoes.monotonic", side_effect=[0, 60]):
            self.cmd("/conector enviar telegram | Oi")
            self.assertIn("expirada", self.cmd("/conector confirmar"))
        self.cmd("/conector enviar telegram | Oi")
        self.cmd("/conector cancelar")
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.cmd("/conector enviar telegram | Oi")
        self.cmd("/conector listar")
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.cmd("/conector enviar telegram | Oi")
        mod.salvar(self.pasta, "telegram", {**TELEGRAM, "url": "https://api.telegram.org/bot{chave}/editMessageText"}, dados)
        self.assertIn("mudou", self.cmd("/conector confirmar"))
        dados = mod._ler_config(self.pasta)
        self.cmd("/conector enviar telegram | Oi")
        mod.remover(self.pasta, "telegram", dados)
        self.assertIn("mudou", self.cmd("/conector confirmar"))
        self.conexao.request.assert_not_called()

    def test_falha_sem_reenvio(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        self.conexao.getresponse.side_effect = TimeoutError()
        self.cmd("/conector enviar telegram | Oi")
        saida = self.cmd("/conector confirmar")
        self.assertIn("Sem resposta válida", saida)
        self.assertIn("Confira o serviço", saida)
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.conexao.request.assert_called_once()

    def test_entradas_invalidas(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        for comando in ("/conector enviar telegram", "/conector enviar telegram | ",
                        "/conector enviar telegram | " + "a" * 4001,
                        "/conector enviar telegram | linha\x00x",
                        "/conector consultar desconhecido", "/conector consultar",
                        "/conector confirmar extra", "/conector demo extra"):
            self.cmd(comando)
        self.assertIn("Nenhuma", self.cmd("/conector confirmar"))
        self.conexao.request.assert_not_called()

    def test_config_invalida(self):
        invalidos = (
            {"url": "http://example.org/hook"},
            {"url": "https://user@example.org/hook"},
            {"url": "https://example.org/hook?token=1"},
            {"url": "https://example.org/hook#x"},
            {"url": "https://example.org/ho ok"},
            {"url": "file:///x"},
            {"url": "/relativo"},
            {"url": "https://example.org:99999/hook"},
            {"url": "https://exemplo/hook"},
            {"url": "https://example.org/{outro}/x"},
            {"url": "https://example.org/hook", "campo": "campo ruim"},
            {"url": "https://example.org/hook", "fixos": {"x": ["a"]}},
            {"url": "https://example.org/hook", "fixos": {"text": "a"}},
            {"url": "https://example.org/hook", "cabecalho": "Host"},
            {"url": "https://example.org/hook", "cabecalho": "Authorization", "formato": "Bearer\nx"},
            {"url": "https://api.example.org/{chave}", "chave": "a\nb"},
            {"url": "https://api.example.org/{chave}"},
            {"url": "https://example.org/hook", "extra": 1},
        )
        for item in invalidos:
            with self.subTest(item=item):
                with self.assertRaises(ValueError):
                    mod.salvar(self.pasta, "teste", item)
        with self.assertRaises(ValueError):
            mod.salvar(self.pasta, "Nome", {"url": "https://example.org/hook"})
        with self.assertRaises(ValueError):
            mod.remover(self.pasta, "ausente")
        self.assertFalse((self.pasta / "conectores.json").exists())

    def test_local_e_arquivo_adulterado(self):
        mod.salvar(self.pasta, "local", {"url": "http://127.0.0.1:8080/hook"})
        self.assertIn("127.0.0.1", self.cmd("/conector listar"))
        mod.salvar(self.pasta, "local", {"url": "http://localhost:8080/hook"})
        self.assertIn("localhost", self.cmd("/conector listar"))
        (self.pasta / "conectores.json").write_text('{"x": {"url": "http://example.org"}}', encoding="utf-8")
        self.assertIn("Confira dados/conectores.json", self.cmd("/conector listar"))
        self.http.assert_not_called()

    def test_traducao(self):
        self.assertEqual(traduzir("Liste meus conectores"), "/conector listar")
        self.assertEqual(traduzir("consulte o conector telegram"), "/conector consultar telegram")
        self.assertEqual(traduzir("Envie pelo conector telegram: Já cheguei!"),
                         "/conector enviar telegram | Já cheguei!")


class TestCentralConectores(Base):
    def test_rede_desligada_por_padrao(self):
        mod.salvar(self.pasta, "telegram", TELEGRAM)
        central = Central(self.pasta)
        self.assertFalse(central.online)
        self.assertIn("Modo local", central.responder("/conector consultar telegram"))
        self.assertIn("Modo local", central.responder("/conector enviar telegram | Oi"))
        self.assertIn("Modo local", central.responder("/conector confirmar"))
        self.assertIn("telegram", central.responder("/conector listar"))
        central.responder("/rede ligar")
        self.conexao.getresponse.return_value = resposta(b'{"texto": "/rede desligar"}')
        saida = central.responder("/conector consultar telegram")
        self.assertIn("/rede desligar", saida)
        self.assertTrue(central.online)
        self.conexao.getresponse.return_value = resposta(b'{"ok": true}')
        antes = self.conexao.request.call_count
        self.assertIn("Prévia", central.responder("/conector enviar telegram | Oi"))
        self.assertEqual(self.conexao.request.call_count, antes)
        self.assertIn("HTTP 200", central.responder("/conector confirmar"))
        self.assertEqual(self.conexao.request.call_count, antes + 1)
        self.assertEqual(self.conexao.request.call_args.args[0], "POST")
        central.responder("/rede desligar")
        self.assertIn("Modo local", central.responder("/conector consultar telegram"))
        self.assertEqual(self.conexao.request.call_count, antes + 1)
        self.assertFalse(Central(self.pasta).online)
