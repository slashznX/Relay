import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from assistente.dados import preparar
from assistente.central import Central
from assistente.perfil import Perfil


class Episodios(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.raiz = Path(tmp.name)
        self.pasta = preparar(self.raiz)
        self.p = Perfil(self.pasta)

    def test_preferencia_adicional(self):
        c = Central(self.pasta)
        c.responder("gosto de água")
        c.responder("gosto de café")
        c.responder("Ainda gosto de café, mas prefiro chá.")
        nova = Central(self.pasta)
        self.assertEqual(nova.perfil.gostos, {"água": True, "café": True, "chá": True})
        self.assertIn("prefere chá a café", nova.responder("/perfil"))
        self.assertIn("prefere chá a café", nova.responder("/origem café"))
        self.assertIn("prefere chá a café", nova.responder("/histórico chá"))
        self.assertNotIn("passado", nova.responder("/histórico café"))

    def test_sem_contexto_anterior_e_correcao(self):
        self.p.responder("ainda gosto de café, mas prefiro chá")
        self.p.responder("eu não gosto mais")
        self.assertEqual(self.p.gostos, {"café": True, "chá": True})
        self.p.responder("gosto de chá mas prefiro café")
        self.assertEqual(self.p.comparacoes_atuais(), ["prefere café a chá"])
        self.p.responder("não gosto mais de café")
        nova = Perfil(self.pasta)
        self.assertEqual(nova.gostos, {"café": False, "chá": True})
        self.assertFalse(nova.comparacoes_atuais())
        self.assertIn("prefere café a chá", nova.responder("/histórico"))
        nova.responder("gosto de café")
        self.assertFalse(nova.comparacoes_atuais())

    def test_adicao_sem_hierarquia(self):
        self.p.responder("eu gosto de café e também de chá")
        self.p.responder("também gosto de suco")
        self.assertEqual(self.p.gostos, {"café": True, "chá": True, "suco": True})
        self.assertFalse(self.p.comparacoes_atuais())
        self.p.responder("não gosto mais de café, agora prefiro água")
        self.assertEqual(Perfil(self.pasta).gostos, {"café": False, "chá": True, "suco": True, "água": True})
        self.assertIn("mudança", self.p.responder("/histórico café"))

    def test_ressalva_nao_grava_metade(self):
        self.p.responder("não gosto de chá")
        antes = self.p.arquivo.read_bytes()
        for frase in ("ainda gosto de café, mas prefiro chá", "gosto de café, mas prefiro suco?",
                      "ainda gosto de café mas prefiro suco ou água", "gosto de café, mas talvez prefira chá",
                      "gosto de café mas prefiro cafe", "gosto de café mas não de chá"):
            with self.subTest(frase=frase):
                self.p.responder(frase)
                self.assertEqual(self.p.arquivo.read_bytes(), antes)
                self.assertEqual(self.p.gostos, {"chá": False})

    def test_par_atomico_e_esquecimento(self):
        with patch.object(Path, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.p.responder("ainda gosto de café, mas prefiro chá")
        self.assertFalse(self.p.eventos)
        self.assertFalse(self.p.gostos)
        self.p.responder("ainda gosto de café, mas prefiro chá")
        self.p.responder("/esquecer café")
        self.p.responder("/confirmar")
        nova = Perfil(self.pasta)
        self.assertEqual(nova.gostos, {"chá": True})
        self.assertNotIn("café", nova.arquivo.read_text(encoding="utf8"))

    def test_sequencia(self):
        for msg in ("gosto de café", "gosto de café", "gosto de chá",
                    "não gosto mais de café", "/corrigir gosto de café"):
            self.p.responder(msg)
        p = Perfil(self.pasta)
        self.assertEqual([e["tipo"] for e in p.eventos],
                         ["registro", "confirmação", "registro", "mudança", "correção"])
        self.assertTrue(all(datetime.fromisoformat(e["data"]).tzinfo for e in p.eventos))
        h = p.responder("/historico café")
        self.assertNotIn("chá", h)
        self.assertIn("não gosta de café [corrigido depois]", h)
        self.assertTrue(p.gostos["café"])

    def test_migracao(self):
        (self.raiz / "perfil.json").write_text('{"sol": false}', encoding="utf8")
        (self.raiz / "lembrancas.json").write_text('[["sol","praia"]]', encoding="utf8")
        p = Perfil(preparar(self.raiz))
        self.assertIn("data desconhecida", p.responder("/histórico"))
        self.assertIn("praia", p.rede.nomes)
        p.responder("agora gosto de sol")
        q = Perfil(preparar(self.raiz))
        self.assertIsNone(q.eventos[0]["data"])
        self.assertTrue(q.gostos["sol"])
        self.assertEqual(json.loads(q.arquivo.read_text(encoding="utf8"))["versao"], 2)

    def test_conflito(self):
        self.p.responder("gosto de sol")
        antigo = self.raiz / "perfil.json"
        antigo.write_text("{}")
        with self.assertRaises(FileExistsError):
            preparar(self.raiz)
        self.assertEqual(antigo.read_text(), "{}")
        self.assertTrue(Perfil(self.pasta).gostos["sol"])

    def test_origem_e_hipoteses(self):
        for msg in ("chuva = frio", "sol = calor", "gosto de chuva", "não gosto de sol"):
            self.p.responder(msg)
        self.p.iniciativa()
        self.assertEqual(len(Perfil(self.pasta).eventos), 2)
        self.p.responder("sim")
        self.assertEqual(Perfil(self.pasta).eventos[-1]["origem"], "resposta")

    def test_esquecer(self):
        for msg in ("chá = água", "água = gelo", "gosto de chá", "não gosto de chá",
                    "gosto de gelo", "/esquecer chá", "/cancelar", "/confirmar"):
            self.p.responder(msg)
        self.assertIn("chá", self.p.gostos)
        self.p.responder("/esquecer chá")
        self.assertIsNone(self.p.iniciativa())
        self.p.responder("/confirmar")
        p = Perfil(self.pasta)
        self.assertEqual(p.gostos, {"gelo": True})
        self.assertNotIn("chá", p.responder("/histórico"))
        self.assertEqual(p.rede.pares, [("água", "gelo")])
        self.assertNotIn("chá", self.p.previsoes)

    def test_falha_de_gravacao(self):
        self.p.responder("gosto de sol")
        with patch.object(Path, "replace", side_effect=OSError):
            with self.assertRaises(OSError):
                self.p.responder("não gosto de sol")
        self.assertEqual(self.p.eventos, Perfil(self.pasta).eventos)
        self.assertEqual(len(self.p.eventos), 1)

    def test_nao_inventar(self):
        for msg in ("gosto de sol?", "/corrigir gosto de sol", "/histórico"):
            self.p.responder(msg)
        self.assertFalse(self.p.eventos)
        self.assertFalse(self.p.arquivo.exists())
