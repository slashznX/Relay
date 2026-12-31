import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from assistente.computador import Computador


class TestePC(unittest.TestCase):
    def setUp(self):
        pasta = tempfile.TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.raiz = Path(pasta.name)
        self.dados = self.raiz / "dados"
        self.dados.mkdir()
        self.pc = Computador(self.dados)
        self.notas = self.dados / "notas"

    def pc_cmd(self, texto):
        return self.pc.executar("/pc " + texto)

    def test_ajuda(self):
        self.assertIn("/pc confirmar", self.pc.executar("/pc"))
        self.assertIn("calculadora", self.pc_cmd("apps"))
        self.assertIn("notas", self.pc_cmd("pastas"))
        self.assertEqual(list(self.dados.iterdir()), [])

    @patch("assistente.computador.windows.abrir")
    def test_confirmacao_unica(self, abrir):
        abrir.return_value = "ok"
        self.assertIn("confirmar", self.pc_cmd("abrir CALCULADORA"))
        abrir.assert_not_called()
        self.assertEqual(self.pc_cmd("confirmar"), "ok")
        self.assertIn("Nenhuma", self.pc_cmd("confirmar"))
        abrir.assert_called_once_with("calculadora")

    @patch("assistente.computador.windows.volume")
    def test_cancelamento(self, volume):
        for interrupcao in ("cancelar", "ajuda", "confirmar extra", "listar", None):
            self.pc_cmd("volume baixar")
            self.pc_cmd(interrupcao) if interrupcao else self.pc.cancelar()
            self.pc_cmd("confirmar")
        volume.assert_not_called()
        self.pc_cmd("volume alternar mudo")
        self.pc_cmd("confirmar")
        volume.assert_called_once_with("alternar mudo")

    @patch("assistente.computador.time.monotonic", side_effect=[3, 63])
    @patch("assistente.computador.windows.abrir")
    def test_expiracao(self, abrir, relogio):
        self.pc_cmd("abrir paint")
        self.assertIn("expirou", self.pc_cmd("confirmar"))
        abrir.assert_not_called()

    @patch("assistente.computador.windows.abrir")
    def test_rejeita_linha_de_comando(self, abrir):
        for entrada in ("cmd", "calc.exe", "paint arquivo", "C:/calc.exe", "paint & calc"):
            self.assertIn("não permitido", self.pc_cmd("abrir " + entrada))
            self.pc_cmd("confirmar")
        abrir.assert_not_called()

    def test_nota(self):
        self.pc_cmd("nota Lista de compras | Café | pão")
        self.assertFalse(self.notas.exists())
        self.pc_cmd("confirmar")
        self.assertIn("Café | pão", self.pc_cmd("ler notas/Lista de compras.txt"))
        self.assertIn("Lista de compras.txt", self.pc_cmd("buscar notas | COMPRAS"))
        self.assertIn("já existe", self.pc_cmd("nota Lista de compras | outro"))
        self.assertEqual((self.notas / "Lista de compras.txt").read_text(encoding="utf8"), "Café | pão")

    def test_conflito_apos_previa(self):
        self.pc_cmd("nota exemplo | novo")
        self.notas.mkdir()
        arquivo = self.notas / "exemplo.txt"
        arquivo.write_text("original")
        self.assertIn("já existe", self.pc_cmd("confirmar"))
        self.assertEqual(arquivo.read_text(), "original")

    def test_caminhos(self):
        self.notas.mkdir()
        (self.dados / "privado.txt").write_text("segredo")
        for entrada in ("notas/../privado.txt", r"notas\..\privado.txt", "notas/C:/privado.txt",
                        "notas//privado.txt", "notas/privado.txt:arquivo.txt", "notas/.. /privado.txt"):
            self.assertNotIn("segredo", self.pc_cmd("ler " + entrada))
        for nome in ("/privado", "../privado", "nome:fluxo", "a.txt", "nome.cmd", "a/b"):
            self.assertNotIn("confirmar", self.pc_cmd(f"nota {nome} | oi"))

    def test_limites(self):
        self.notas.mkdir()
        for nome, conteudo in (("a.exe", b"abc"), ("b.txt", b"\0abc"), ("c.txt", b"abc" * 7000)):
            (self.notas / nome).write_bytes(conteudo)
            self.assertNotIn("abc", self.pc_cmd("ler notas/" + nome))

    def test_pasta_explicita(self):
        leitura = self.raiz / "material"
        (leitura / "Aulas").mkdir(parents=True)
        (leitura / "Aulas" / "Teste.md").write_text("matematica")
        self.assertNotIn("matematica", self.pc_cmd("ler livros/Aulas/Teste.md"))
        (self.dados / "pastas_pc.json").write_text(json.dumps({"livros": str(leitura)}), encoding="utf8")
        self.assertIn("Aulas/Teste.md", self.pc_cmd("buscar livros | teste"))
        self.assertIn("matematica", self.pc_cmd("ler livros/Aulas/Teste.md"))
        self.assertNotIn("confirmar", self.pc_cmd("nota livros/novo | oi"))

    def test_hardlink(self):
        self.notas.mkdir()
        privado = self.dados / "privado.txt"
        privado.write_text("segredo")
        os.link(privado, self.notas / "atalho.txt")
        self.assertNotIn("segredo", self.pc_cmd("ler notas/atalho.txt"))

    def test_troca_raiz(self):
        self.pc_cmd("nota teste | oi")
        self.notas.write_text("preservar")
        self.pc_cmd("confirmar")
        self.assertEqual(self.notas.read_text(), "preservar")
