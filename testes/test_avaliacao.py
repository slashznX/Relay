from unittest import TestCase
from unittest.mock import patch
from experimentos.preferencias import avaliar, cenario, inedito, resultado, voto


class TestAvaliacao(TestCase):
    def test_rotulos_separados(self):
        vistos = set()
        for gerar in (cenario, inedito):
            rede, treino, testes = gerar(0)
            alvos = [t for grupo in testes.values() for t in grupo]
            self.assertEqual(len(set(alvos)), 10)
            self.assertTrue(set(alvos).isdisjoint(treino))
            self.assertTrue(set(alvos).issubset(rede.nomes))
            self.assertTrue(vistos.isdisjoint(rede.nomes))
            vistos.update(rede.nomes)

    def test_voto(self):
        rede, treino, _ = cenario(1)
        scores = voto(rede, treino)
        self.assertEqual(scores["flores"], 1)
        self.assertEqual(scores["buzina"], -1)
        self.assertEqual(scores["porto"], 0)
        self.assertEqual(scores["mudas"], 0)
        self.assertEqual(resultado(0, False), "empate")
        self.assertEqual(resultado(None, False), "abstenção")
        self.assertEqual(resultado(-1, True), "erro")

    def test_repetir(self):
        for gerar in (cenario, inedito):
            resumo, instaveis = avaliar(3, gerar)
            for metodo in ("rede", "voto"):
                self.assertEqual(resumo["total", metodo].total(), 30)
                self.assertFalse(instaveis[metodo])

    @patch("experimentos.preferencias.prever", side_effect=[{}, {"feira": 0}])
    def test_instabilidade(self, modelo):
        resumo, instaveis = avaliar(2)
        self.assertEqual(instaveis["rede"], ["feira"])
        self.assertEqual(resumo["total", "rede"]["abstenção"], 19)
