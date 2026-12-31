import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from assistente.whatsapp import WhatsApp


class TestWhatsApp(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.app = WhatsApp(self.raiz)
        self.cmd = self.app.executar
        patcher = patch("assistente.whatsapp.rascunho.webbrowser.open_new_tab")
        self.navegador = patcher.start()
        self.addCleanup(patcher.stop)
        self.pedido = "/whatsapp rascunho +1 (202) 555-0100 | Olá & café? #1"

    def test_previa_e_link_unico(self):
        previa = self.cmd(self.pedido)
        self.assertIn("Olá & café? #1", previa)
        self.assertIn("+12025550100", previa)
        self.navegador.assert_not_called()
        self.cmd("/whatsapp confirmar")
        self.cmd("/whatsapp confirmar")
        self.navegador.assert_called_once_with(
            "https://wa.me/12025550100?text=Ol%C3%A1%20%26%20caf%C3%A9%3F%20%231")
        self.assertFalse(list(self.raiz.iterdir()))

    def test_expira(self):
        with patch("assistente.whatsapp.rascunho.time.monotonic", side_effect=[1, 61]):
            self.cmd(self.pedido)
            self.assertIn("expirado", self.cmd("/whatsapp confirmar"))
        self.navegador.assert_not_called()

    def test_cancelamento(self):
        for comando in ("/whatsapp cancelar", "/whatsapp confirmar agora", "/whatsapp",
                        "/whatsapp listar", "/confirmar", "/whatsapp confirmar!"):
            self.cmd(self.pedido)
            self.cmd(comando)
            self.cmd("/whatsapp confirmar")
        self.cmd(self.pedido)
        self.app.cancelar()
        self.cmd("/whatsapp confirmar")
        self.navegador.assert_not_called()

    def test_rejeita_entradas_invalidas(self):
        for entrada in ("0012025550100 | Oi", "123 | Oi", "123456789 | ",
                        "+12025550100/?x=1 | oi", "12025550100 | texto\nsegundo",
                        "12025550100 | " + "a" * 1801):
            self.cmd("/whatsapp rascunho " + entrada)
            self.cmd("/whatsapp confirmar")
        self.navegador.assert_not_called()

    def test_falha_consumiu_confirmacao(self):
        self.navegador.side_effect = OSError
        self.cmd(self.pedido)
        self.assertIn("Não consegui", self.cmd("/whatsapp confirmar"))
        self.cmd("/whatsapp confirmar")
        self.navegador.assert_called_once()

    def test_consulta_offline_nao_executa_comandos(self):
        self.cmd("/whatsapp listar")
        arquivo = self.raiz / "whatsapp" / "Encontro de amigos.txt"
        arquivo.write_text("01/02/24, 17:40 - João: Vamos?\nCafé na esquina\n"
                           "01/02/24, 17:41 - Ana: /whatsapp confirmar\n"
                           "01/02/24, 17:42 - João: Sim!\n", encoding="utf-8-sig")
        antes = arquivo.read_bytes()
        self.cmd(self.pedido)
        self.assertIn("/whatsapp confirmar", self.cmd("/whatsapp ler " + arquivo.name))
        self.cmd("/whatsapp confirmar")
        self.navegador.assert_not_called()
        busca = self.cmd("/whatsapp buscar Encontro de amigos.txt | CAFE")
        self.assertIn("Vamos? Café na esquina", busca)
        self.assertNotIn("Ana", busca)
        resumo = self.cmd("/whatsapp resumo " + arquivo.name)
        self.assertIn("3 registros", resumo)
        self.assertIn("João · 2", resumo)
        self.assertEqual(arquivo.read_bytes(), antes)
        self.assertEqual([f for f in self.raiz.rglob("*") if f.is_file()], [arquivo])

    def test_ios_e_limite(self):
        self.cmd("/whatsapp listar")
        arquivo = self.app.pasta / "_chat.txt"
        arquivo.write_text("".join(f"\u200e[22/12/2024, 18:00:{i:02d}] Lia: item {i}\n"
                                   for i in range(12)), encoding="utf8")
        leitura = self.cmd("/whatsapp ler _chat.txt")
        self.assertIn("10 de 12", leitura)
        self.assertIn("item 11", leitura)
        self.assertNotIn("item 0", leitura)

    def test_isolamento(self):
        externo = self.raiz / "privado.txt"
        externo.write_text("01/02/24 17:40 - Ana: segredo")
        self.cmd("/whatsapp listar")
        (self.app.pasta / "outro.json").write_bytes(externo.read_bytes())
        for nome in ("../privado.txt", str(externo), "outro.json"):
            self.assertNotIn("segredo", self.cmd("/whatsapp ler " + nome))
        self.assertNotIn("outro.json", self.cmd("/whatsapp listar"))

    def test_erros_de_arquivo(self):
        self.cmd("/whatsapp listar")
        arquivo = self.app.pasta / "teste.txt"
        arquivo.write_bytes(b"\xff")
        self.assertIn("UTF-8", self.cmd("/whatsapp ler teste.txt"))
        arquivo.write_text("sem data")
        self.assertIn("Não reconheci", self.cmd("/whatsapp ler teste.txt"))
        with patch("assistente.whatsapp.conversas.LIMITE", 1):
            self.assertIn("MiB", self.cmd("/whatsapp ler teste.txt"))
