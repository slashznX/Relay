from unittest import TestCase

from assistente.estado_ui import VAZIO, CARREGANDO, ERRO, OK, estado, rotulo_status, eh_erro, eh_vazio


class TestEstadoUI(TestCase):
    def test_todos_estados_tem_icone_texto_cor(self):
        for modo in (VAZIO, CARREGANDO, ERRO, OK):
            d = estado(modo)
            self.assertIn("icone", d)
            self.assertIn("texto", d)
            self.assertIn("cor", d)
            self.assertTrue(d["icone"])

    def test_estado_desconhecido_cai_em_ok(self):
        self.assertEqual(estado("inexistente"), estado(OK))

    def test_rotulo_status_com_detalhe(self):
        self.assertEqual(rotulo_status(CARREGANDO, "(2 s)"), "Processando… (2 s)")

    def test_rotulo_status_sem_detalhe(self):
        self.assertEqual(rotulo_status(VAZIO), estado(VAZIO)["texto"])

    def test_eh_erro(self):
        self.assertTrue(eh_erro(ERRO))
        self.assertFalse(eh_erro(OK))

    def test_eh_vazio(self):
        self.assertTrue(eh_vazio(VAZIO))
        self.assertFalse(eh_vazio(CARREGANDO))
