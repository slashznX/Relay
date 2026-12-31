from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from assistente.memoria.diario import Diario
from assistente.perfil import Perfil


class TestDiario(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.p = Perfil(self.pasta)
        self.ler = Diario(self.p, lambda: date(2024, 3, 1)).executar
        self.p.guardar_momento("Viagem", "Júlia", "Recife", "23/02/2024")
        self.p.guardar_momento("Passeio", "Ana", "Natal", "24/02/2024")
        self.p.guardar_momento("Fizemos bolo", "", "Casa", "29/02/2024", True)
        self.p.guardar_momento("Caminhada", "", "", "01/03/2024")
        self.p.guardar_momento("Música", "", "", "", True)

    def test_semana(self):
        saida = self.ler("/diario semana")
        self.assertIn("Pessoas · Ana", saida)
        self.assertIn("Lugares · Casa, Natal", saida)
        self.assertNotIn("Viagem", saida)
        self.assertNotIn("Música", saida)
        self.assertLess(saida.index("Caminhada"), saida.index("Passeio"))

    def test_datas(self):
        self.assertIn("Caminhada", self.ler("/diario hoje"))
        self.assertEqual(self.ler("/diário ontem"), self.ler("/diario 29/02/2024"))
        self.assertIn("Fizemos bolo", self.ler("/diario ontem"))
        self.assertIn("Use /diario", self.ler("/diario 31/02/2024"))
        self.assertIn("Nenhum registro", self.ler("/diario 01/01/2000"))

    def test_juntos(self):
        self.p.registrar("chuva", True, origem="resposta")
        self.p.registrar("chuva", False, corrigir=True)
        self.p.registrar("vento", True)
        saida = self.ler("/diario juntos")
        self.assertIn("Música", saida)
        self.assertNotIn("Viagem", saida)
        self.assertNotIn("vento", saida)
        self.assertIn("resposta · gosta de chuva [corrigido depois]", saida)

    def test_sem_copias(self):
        antes = {p: p.read_bytes() for p in self.pasta.iterdir()}
        self.assertIn("Júlia", self.ler("/diario"))
        self.assertEqual(antes, {p: p.read_bytes() for p in self.pasta.iterdir()})
        self.p.responder("/apagar 1")
        self.p.responder("/confirmar")
        self.assertNotIn("Júlia", self.ler("/diario"))
