from unittest import TestCase

from experimentos.perguntas import gerar, ensaio


class Perguntas(TestCase):
    def test_alvos_ocultos(self):
        _, treino, candidatos, alvos = gerar(7)
        self.assertTrue(set(alvos).isdisjoint(set(treino) | set(candidatos)))
        for metodo in ("rede", "aleatória"):
            contagem, perguntas = ensaio(7, metodo)
            self.assertEqual(len(set(perguntas)), 8)
            self.assertTrue(set(perguntas) <= set(candidatos))
            for passo in (0, 2, 4, 8):
                self.assertEqual(sum(contagem[passo, "total", s] for s in
                                     ("acerto", "erro", "abstenção")), len(alvos))

    def test_reprodutivel(self):
        for metodo in ("rede", "aleatória"):
            self.assertEqual(ensaio(17, metodo), ensaio(17, metodo))
