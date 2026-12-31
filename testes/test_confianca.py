import unittest

from assistente.aprendizado import prever
from assistente.memoria.associativa import Memoria


class Confianca(unittest.TestCase):
    def setUp(self):
        self.pares = [("trilha", "mata"), ("alarme", "sirene"), ("trilha", "morro"),
                      ("morro", "mirante"), ("selo", "carta")]
        self.gostos = {"trilha": True, "alarme": False, "neve": True}

    def test_reordenacao_das_ligacoes_e_preferencias(self):
        esperado = prever(Memoria(self.pares), self.gostos)
        self.assertGreater(esperado["mata"], 0)
        self.assertLess(esperado["sirene"], 0)
        invertidos = dict(reversed(self.gostos.items()))
        for i in range(len(self.pares)):
            outros = self.pares[i:] + self.pares[:i]
            self.assertEqual(prever(Memoria(outros), invertidos), esperado)

    def test_omite_conflitos_mesmo_com_repeticoes(self):
        extras = [("trilha", "viagem")] * 3 + [("alarme", "viagem"), ("sirene", "morro")]
        scores = prever(Memoria(self.pares + extras), self.gostos)
        self.assertNotIn("viagem", scores)
        self.assertNotIn("morro", scores)

    def test_sem_evidencia_ou_ja_confirmado(self):
        rede = Memoria(self.pares + [("mirante", "foto")])
        scores = prever(rede, self.gostos)
        self.assertTrue(scores.keys().isdisjoint({"foto", "selo", "carta", *self.gostos}))
        self.assertEqual(prever(Memoria(), self.gostos), {})
        self.assertEqual(prever(rede, {"trilha": True}), {})
