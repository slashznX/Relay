import tempfile
import unittest
from datetime import date, timedelta
from pathlib import Path
from unittest.mock import patch

from assistente.perfil import Perfil


class Momentos(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.pasta = Path(tmp.name)
        self.p = Perfil(self.pasta)

    def test_busca_apos_reinicio(self):
        self.p.responder("/guardar Exposição de cerâmica | Ana, João | São Paulo | 29/02/2024")
        self.p.responder("/guardar Aula de dança | Bia | Recife | hoje")
        p = Perfil(self.pasta)
        for termo in ("ANA", "joao", "sao paulo", "ceramica"):
            with self.subTest(termo=termo):
                resposta = p.responder("/lembrar " + termo)
                self.assertIn("Exposição de cerâmica", resposta)
                self.assertIn("29/02/2024", resposta)
                self.assertNotIn("Aula de dança", resposta)
        self.assertIn("João", p.responder("/pessoas"))
        self.assertIn("São Paulo", p.responder("/lugares"))

    def test_frases(self):
        self.p.responder("Guarde que ontem vi a Júlia na praia.")
        p = Perfil(self.pasta)
        for pergunta in ("Você lembra da Julia?", "O que aconteceu ontem?", "Quem é a Júlia?"):
            self.assertIn("vi a Júlia na praia", p.responder(pergunta))
        self.assertNotIn("Júlia", p.responder("/juntos"))

    def test_interacao_real(self):
        self.p.responder("pão = sal")
        self.p.iniciativa()
        self.p.responder("sim")
        self.p.responder("/corrigir não gosto de pão")
        p = Perfil(self.pasta)
        self.assertIn("Você respondeu sim. [corrigido depois]", p.responder("/juntos"))
        self.assertFalse(p.momentos.itens)
        p.responder("/esquecer pão")
        p.responder("/confirmar")
        self.assertNotIn("pão", Perfil(self.pasta).responder("/juntos"))

    def test_falha_e_ids(self):
        self.p.guardar_momento("Passeio")
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            self.p.guardar_momento("Cinema")
        self.assertNotIn("Cinema", self.p.responder("/lembrar"))
        self.p.responder("/apagar 1")
        self.p.responder("/confirmar")
        self.assertIn("#2", Perfil(self.pasta).guardar_momento("Viagem"))

    def test_compartilhado_exige_indicacao(self):
        self.p.guardar_momento("Passeio de barco", "Lia", "Ilha", "", False)
        self.p.responder("/juntos Escolhemos uma música | Lia | Casa | ontem")
        p = Perfil(self.pasta)
        juntos = p.responder("/juntos")
        self.assertIn("Escolhemos uma música", juntos)
        self.assertNotIn("Passeio de barco", juntos)
        self.assertIn("Passeio de barco", p.responder("/lembrar"))

    def test_datas_relativas(self):
        for palavra, dias in (("hoje", 0), ("ontem", 1)):
            with self.subTest(data=palavra):
                antes = date.today()
                self.p.guardar_momento("Encontro " + palavra, "", "", palavra, True)
                datas = {(dia - timedelta(days=dias)).strftime("%d/%m/%Y")
                         for dia in (antes, date.today())}
                resultado = Perfil(self.pasta).responder("/lembrar Encontro " + palavra)
                self.assertTrue(any(d in resultado for d in datas), resultado)

    def test_validacao_sem_gravacao_parcial(self):
        for texto, data in (("  ", ""), ("Visita", "31/02/2024"), ("Visita", "inexistente")):
            with self.subTest(texto=texto, data=data), self.assertRaises(ValueError):
                self.p.guardar_momento(texto, "Júlia", "Olinda", data, False)
        p = Perfil(self.pasta)
        self.assertNotIn("Visita", p.responder("/lembrar"))
        self.assertNotIn("Júlia", p.responder("/pessoas"))
        self.assertNotIn("Olinda", p.responder("/lugares"))

    def test_isolamento(self):
        self.p.guardar_momento("Gosto de sorvete", "Nina", "Parque", "", True)
        self.assertFalse(self.p.gostos)
        self.assertFalse(self.p.eventos)
        self.assertFalse(self.p.rede.pares)
        self.p.responder("gosto de girassol")
        self.assertNotIn("girassol", self.p.responder("/lembrar"))
        with tempfile.TemporaryDirectory() as outra:
            self.assertNotIn("sorvete", Perfil(Path(outra)).responder("/lembrar"))

    def test_apagar_por_id(self):
        self.p.guardar_momento("Tocamos violão", "Lu", "Praça", "", True)
        self.p.guardar_momento("Fizemos bolo", "Lu", "Casa", "", True)
        for comando in ("/apagar 1", "/cancelar", "/confirmar"):
            self.p.responder(comando)
        self.assertIn("Tocamos violão", Perfil(self.pasta).responder("/juntos"))
        self.p.responder("/apagar 1")
        self.p.responder("/confirmar")
        p = Perfil(self.pasta)
        self.assertNotIn("Tocamos violão", p.responder("/lembrar"))
        self.assertNotIn("Praça", p.responder("/lugares"))
        self.assertIn("Fizemos bolo", p.responder("/juntos"))
        self.assertIn("Lu", p.responder("/pessoas"))

    def test_esquecer_sem_apagar_nomes_parecidos(self):
        self.p.guardar_momento("Teatro", "Ana, João", "Curitiba", "ontem", False)
        self.p.guardar_momento("Museu", "Ana", "Recife", "hoje", True)
        self.p.guardar_momento("Cinema", "Mariana", "Olinda", "", False)
        self.p.responder("/esquecer ana")
        self.p.responder("/confirmar")
        p = Perfil(self.pasta)
        resultado = p.responder("/lembrar")
        self.assertNotIn("Teatro", resultado)
        self.assertNotIn("Museu", resultado)
        self.assertIn("Cinema", resultado)
        self.assertIn("Mariana", p.responder("/pessoas"))
