from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assistente.computador import acoes


class TestAcoes(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.a = acoes.Acoes(self.pasta)
        self.cmd = self.a.executar
        self.abrir = self.enterContext(patch.object(acoes.os, "startfile", create=True))
        self.app = self.enterContext(patch.object(acoes.subprocess, "Popen"))
        self.midia = self.enterContext(patch.object(acoes, "_midia"))

    def test_pasta(self):
        notas = self.pasta / "notas"
        notas.mkdir()
        for nome in ("notas/..", "c:", "outra"):
            self.cmd("/acao pasta " + nome)
            self.assertIsNone(self.a.pendente)
        self.cmd("/acao pasta notas")
        self.abrir.assert_not_called()
        self.cmd("/acao confirmar")
        self.cmd("/acao confirmar")
        self.abrir.assert_called_once_with(str(notas), "open")

    def test_site(self):
        acoes.salvar(self.pasta, "guia", "site", "https://example.org/guia", {})
        self.cmd("/acao site guia")
        self.assertIsNone(self.a.pendente)
        self.a.online = True
        self.assertIn("example.org", self.cmd("/acao site guia"))
        self.a.online = False
        self.cmd("/acao confirmar")
        self.abrir.assert_not_called()
        self.a.online = True
        self.cmd("/acao site guia")
        self.cmd("/acao confirmar")
        self.abrir.assert_called_once_with("https://example.org/guia", "open")

    def test_rejeitar(self):
        for site in ("file:///arquivo", "http://example.org", "https://x@example.invalid", "https://localhost",
                     "https://site.com/?senha", "https://a.com\n"):
            with self.assertRaises(ValueError):
                acoes.salvar(self.pasta, "teste", "site", site, {})
        for exe in ("cmd.exe", "python.exe", "pwsh.exe", "a.bat", "temp/chrome.exe", "vlc.exe --teste"):
            with self.assertRaises(ValueError):
                acoes.salvar(self.pasta, "teste", "abrir", str(self.pasta / exe), {})
        self.assertFalse((self.pasta / "atalhos.json").exists())

    def test_midia(self):
        with patch.object(acoes, "monotonic", side_effect=[3, 63]):
            self.cmd("/acao midia pausar")
            self.cmd("/acao confirmar")
        self.cmd("/acao midia pausar")
        self.cmd("/acao cancelar")
        self.cmd("/acao confirmar")
        self.midia.assert_not_called()
        self.cmd("/acao mídia próxima")
        self.cmd("/acao confirmar")
        self.midia.assert_called_once_with("proxima")

    def test_app(self):
        caminho = Path(self.pasta.anchor) / "Program Files" / "VLC" / "vlc.exe"
        with patch.object(acoes, "_app", return_value=str(caminho)):
            acoes.salvar(self.pasta, "player", "abrir", str(caminho), {})
            self.cmd("/acao abrir player")
            self.app.assert_not_called()
            self.cmd("/acao confirmar")
            self.app.assert_called_once()
            self.assertFalse(self.app.call_args.kwargs["shell"])
            self.assertEqual(self.app.call_args.args[0], [str(caminho)])

    def test_revogar(self):
        dados = acoes.salvar(self.pasta, "livros", "site", "https://example.org", {})
        self.a.online = True
        self.cmd("/acao site livros")
        acoes.salvar(self.pasta, "livros", "remover", "", dados)
        self.cmd("/acao confirmar")
        self.abrir.assert_not_called()
