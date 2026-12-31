import msvcrt
import tempfile
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from assistente.estudio import RAIZ
from assistente.estudio import __main__ as inicio
from assistente.estudio.servico import Estudio


class Iniciar(TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.raiz = Path(temp.name)
        self.app = Estudio(self.raiz/"dados")

    def test_entrada_unica(self):
        self.assertEqual(list(RAIZ.glob("*.cmd")), [RAIZ/"Iniciar.cmd"])
        self.assertFalse(list(RAIZ.glob("*.vbs")))
        texto = (RAIZ/"Iniciar.cmd").read_text(encoding="ascii")
        self.assertNotIn("manual", texto.lower())
        self.assertIn("estudio-gpui\\target\\release\\estudio-gpui.exe",texto)

    def test_segunda_abertura(self):
        pasta = self.app.pasta/"estudio"
        pasta.mkdir(parents=True)
        with (pasta/"sessao.lock").open("a+b") as f:
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            with patch.object(inicio,"RAIZ",self.raiz), patch.object(inicio,"mostrar_existente") as foco, patch.object(inicio,"servidor") as servidor:
                with patch("ctypes.windll.user32.MessageBoxW"):
                    inicio.main()
                foco.assert_called_once()
                servidor.assert_not_called()

    def test_espera(self):
        with patch("assistente.estudio.servico.abrir_modulo") as abrir:
            for op,modo in (("esperar","--fundo"),("encerrar_espera","--sair"),("assistente","")):
                self.app.api(dict(op=op))
                abrir.assert_called_with("assistente",modo)

    def test_chave(self):
        pasta = self.app.pasta/"resenha"
        with patch("assistente.discord.credencial.guardar") as salvar:
            self.app.api(dict(op="guardar_chave",chave="teste"))
            salvar.assert_called_once_with("teste",pasta)
            with (pasta/"execucao.lock").open("a+b") as f:
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
                with self.assertRaises(ValueError):
                    self.app.api(dict(op="guardar_chave",chave="outra"))
            self.assertEqual(salvar.call_count,1)
        (pasta/"bot.dpapi").write_bytes(b"teste")
        with self.assertRaises(ValueError):
            self.app.api(dict(op="remover_chave"))
        self.assertTrue(self.app.status()["chave"])
        self.assertFalse(self.app.api(dict(op="remover_chave",confirmado=True))["chave"])
