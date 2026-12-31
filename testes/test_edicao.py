import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from assistente.memoria.biografia import Biografia
from assistente.perfil import Perfil


class TesteEdicao(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.pasta = temp.name
        self.p = Perfil(self.pasta)
        self.p.guardar_momento("Festa", "Ana", "Recife", "ontem")
        self.antes = self.p.momentos.itens[0].copy()

    def editar(self, pedido):
        self.assertIn("/confirmar", self.p.responder("/editar #1 " + pedido))
        self.assertIsNone(self.p.exclusao)
        self.assertIn("atualizado", self.p.responder("/confirmar"))

    def test_edicao(self):
        bio = Biografia(self.p)
        self.assertIn("Festa", self.p.responder("/editar 1"))
        self.assertIsNone(self.p.edicao)
        for pedido in ("texto | Baile!", "lugar | Rio", "pessoas | Júlia, julia, João",
                       "data | 01/02/2000", "juntos | sim"):
            self.editar(pedido)
        item = Perfil(self.pasta).momentos.itens[0]
        for campo in ("id", "registro", "origem"):
            self.assertEqual(item[campo], self.antes[campo])
        self.assertIsNotNone(datetime.fromisoformat(item["editado"]).tzinfo)
        self.assertEqual(item["pessoas"], ["Júlia", "João"])
        self.assertIn("Baile!", bio.executar("/historia pessoa julia"))
        self.assertNotIn("Baile!", bio.executar("/historia lugar Recife"))
        self.assertIn("01/02/2000", bio.executar("/historia juntos"))
        self.assertEqual(self.p.momentos.proximo, 2)

    def test_limpar_opcionais(self):
        for pedido in ("data |", "pessoas |", "lugar |"):
            self.editar(pedido)
        item = self.p.momentos.itens[0]
        self.assertIsNone(item["dia"])
        self.assertFalse(item["pessoas"])
        self.assertFalse(item["lugar"])

    def test_invalidos(self):
        for pedido in ("3", "1 origem | nova", "1 texto |", "1 juntos | talvez",
                       "1 data | 31/02/2010", "1 data | 01/01/9999", "1 lugar | Recife"):
            self.p.responder("/editar " + pedido)
            self.assertIsNone(self.p.edicao)
        self.assertEqual(Perfil(self.pasta).momentos.itens[0], self.antes)

    def test_cancelamento(self):
        for outra in ("/cancelar", "/perfil", "sim", "/juntos", "/confirmar!"):
            self.p.responder("/editar 1 lugar | Rio")
            self.p.responder(outra)
            self.p.responder("/confirmar")
            self.assertIsNone(self.p.edicao)
            self.assertEqual(self.p.momentos.itens[0], self.antes)

    def test_falha(self):
        self.p.responder("/editar 1 lugar | Rio")
        with patch.object(Path, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.p.responder("/confirmar")
        self.assertEqual(self.p.momentos.itens[0], self.antes)
        self.assertEqual(Perfil(self.pasta).momentos.itens[0], self.antes)
