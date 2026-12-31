import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from assistente.computador import Computador


class TestGestao(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.dados = self.raiz / "dados"
        self.dados.mkdir()
        self.notas = self.dados / "notas"
        self.notas.mkdir()
        self.pc = Computador(self.dados)

    def cmd(self, texto):
        return self.pc.executar("/pc " + texto)

    def test_info_e_analisar_texto(self):
        (self.notas / "a.txt").write_text("uma linha\nduas palavras", encoding="utf8")
        self.assertIn("bytes", self.cmd("info notas/a.txt"))
        self.assertIn("2 linhas", self.cmd("analisar notas/a.txt"))
        self.assertIn("não encontrado", self.cmd("info notas/sumiu.txt"))

    def test_editar_guarda_anterior_e_restaurar(self):
        (self.notas / "a.txt").write_text("antigo", encoding="utf8")
        self.assertIn("confirmar", self.cmd("editar notas/a.txt | novo"))
        self.assertEqual((self.notas / "a.txt").read_text(encoding="utf8"), "antigo")
        saida = self.cmd("confirmar")
        self.assertEqual((self.notas / "a.txt").read_text(encoding="utf8"), "novo")
        ident = saida.split("/pc restaurar ")[1].split()[0]
        self.assertIn("a.txt", self.cmd("lixeira"))
        self.assertIn("confirmar", self.cmd(f"restaurar {ident} | notas/a-anterior.txt"))
        self.assertIn("Restaurado", self.cmd("confirmar"))
        self.assertEqual((self.notas / "a-anterior.txt").read_text(encoding="utf8"), "antigo")
        # restaurar no original exige outro destino porque o original existe
        self.assertIn("já existe", self.cmd(f"restaurar {ident}"))
        # a cópia foi preservada
        self.assertIn(ident, self.cmd("lixeira"))

    def test_editar_recusa_arquivo_alterado_apos_previa(self):
        arquivo = self.notas / "a.txt"
        arquivo.write_text("um", encoding="utf8")
        self.cmd("editar notas/a.txt | dois")
        arquivo.write_text("mudou", encoding="utf8")
        self.assertIn("mudou", self.cmd("confirmar"))
        self.assertEqual(arquivo.read_text(encoding="utf8"), "mudou")
        self.assertNotIn("lixeira", self.cmd("lixeira"))

    def test_acrescentar(self):
        arquivo = self.notas / "a.txt"
        arquivo.write_text("linha", encoding="utf8")
        self.cmd("acrescentar notas/a.txt | duas")
        self.cmd("confirmar")
        self.assertEqual(arquivo.read_text(encoding="utf8"), "linha\nduas")

    def test_excluir_recuperar(self):
        arquivo = self.notas / "a.txt"
        arquivo.write_text("conteudo", encoding="utf8")
        self.assertIn("confirmar", self.cmd("excluir notas/a.txt"))
        self.assertTrue(arquivo.exists())
        self.cmd("confirmar")
        self.assertFalse(arquivo.exists())
        ident = self.cmd("lixeira").split()[0]
        self.assertIn("Restaurar", self.cmd(f"restaurar {ident}"))
        self.cmd("confirmar")
        self.assertEqual(arquivo.read_text(encoding="utf8"), "conteudo")
        self.assertTrue((self.dados / "recuperacao").is_dir())
        self.assertNotIn("notas/a.txt", self.cmd("listar notas"))

    def test_excluir_recusa_id_errado(self):
        self.assertIn("ID", self.cmd("restaurar ../../fora"))

    def test_copiar_mover_renomear_criar_pasta(self):
        (self.notas / "a.txt").write_text("um", encoding="utf8")
        self.cmd("copiar notas/a.txt | notas/b.txt")
        self.cmd("confirmar")
        self.assertEqual((self.notas / "b.txt").read_text(encoding="utf8"), "um")
        self.cmd("mover notas/b.txt | notas/c.txt")
        self.cmd("confirmar")
        self.assertFalse((self.notas / "b.txt").exists())
        self.assertTrue((self.notas / "c.txt").exists())
        self.cmd("renomear notas/c.txt | d.txt")
        self.cmd("confirmar")
        self.assertTrue((self.notas / "d.txt").exists())
        self.assertIn("extensão", self.cmd("renomear notas/d.txt | d.exe").casefold())
        self.cmd("criar notas/e.md | texto")
        self.cmd("confirmar")
        self.assertEqual((self.notas / "e.md").read_text(encoding="utf8"), "texto")
        self.cmd("pasta notas/sub")
        self.cmd("confirmar")
        self.assertTrue((self.notas / "sub").is_dir())
        self.assertIn("já existe", self.cmd("pasta notas/sub"))

    def test_caminhos_e_links(self):
        privado = self.dados / "segredo.txt"
        privado.write_text("segredo", encoding="utf8")
        os.link(privado, self.notas / "link.txt")
        self.assertIn("comum", self.cmd("excluir notas/link.txt"))
        self.assertNotIn("segredo", self.cmd("analisar notas/link.txt"))
        self.assertNotIn("segredo", self.cmd("ler notas/../segredo.txt"))
        self.assertIn("Confira o ID", self.cmd("restaurar abc"))

    @patch("assistente.audicao.midia._rodar")
    def test_analisar_imagem(self, rodar):
        (self.notas / "foto.png").write_bytes(b"fake")
        rodar.side_effect = [b'{"streams":[{"width":100,"height":50}]}', bytes(96 * 96 * 3)]
        saida = self.cmd("analisar notas/foto.png")
        self.assertIn("100 × 50", saida)
        self.assertIn("Imagem", saida)

    @patch("assistente.audicao.fontes.analisar_arquivo")
    def test_analisar_midia(self, analisar):
        (self.notas / "som.wav").write_bytes(b"fake")
        from unittest.mock import MagicMock
        ouvido = MagicMock()
        ouvido.percepcao.resumo.return_value = "som calmo"
        ouvido.qualidade.resumo.return_value = "nível ok"
        analisar.return_value = (ouvido, None)
        saida = self.cmd("analisar notas/som.wav")
        self.assertIn("som calmo", saida)
        self.assertIn("nível ok", saida)
        analisar.assert_called_once()
        self.assertEqual(analisar.call_args[0][0], self.notas / "som.wav")
