from unittest import TestCase
from assistente.linguagem import Sugerir
from assistente.linguagem.exemplos import EXEMPLOS


AVALIACAO = {
    "/lembrar": ("dá para buscar uma lembrança?", "você tem algum relato?", "rever minhas memórias"),
    "/juntos": ("o que vivemos juntos?", "rever nossos momentos", "quais experiências compartilhadas?"),
    "/pessoas": ("quero listar meus amigos", "quais pessoas citei aqui?", "mostre nomes conhecidos"),
    "/lugares": ("me diga onde passei", "quais foram os lugares visitados?", "ver cidades"),
    "/pc": ("como iniciar a calculadora?", "usar o paint", "me ajuda com meu computador"),
    "/discord": ("pode mostrar meus canais do discord?", "acessar discord", "quero ver os servidores"),
    "/whatsapp": ("o que há no whatsapp?", "como usar o zap?", "encontre o histórico do whatsapp"),
    "/agenda": ("quero meus lembretes", "como anda a agenda?", "agende algo amanhã"),
}
RUIDO = ("", "?!", "xpto qqq", "1234", "bom dia", "você gosta de música?", "obrigado",
         "a temperatura caiu", "quanto é dois mais três", "/discord confirmar", "a" * 300,
         "o que é energia solar?")


def medir(modelo):
    acertos = erros = recusas = 0
    for comando, frases in AVALIACAO.items():
        for frase in frases:
            resposta = modelo.sugerir(frase)
            if not resposta:
                recusas += 1
            elif comando in resposta:
                acertos += 1
            else:
                erros += 1
    return acertos, erros, recusas


class TestLinguagem(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.modelo = Sugerir()

    def test_separacao(self):
        treino = {frase for _, frases in EXEMPLOS.values() for frase in frases}
        self.assertEqual(set(AVALIACAO), set(EXEMPLOS))
        for frases in AVALIACAO.values():
            self.assertTrue(treino.isdisjoint(frases))

    def test_sugestoes(self):
        acertos, erros, _ = medir(self.modelo)
        self.assertGreaterEqual(acertos, 18)
        self.assertEqual(erros, 0)
        for comando, frases in AVALIACAO.items():
            self.assertTrue(any(comando in self.modelo.sugerir(f) for f in frases), comando)

    def test_ruido(self):
        for frase in RUIDO:
            with self.subTest(frase=frase):
                self.assertEqual(self.modelo.sugerir(frase), "")

    def test_apenas_texto(self):
        resposta = self.modelo.sugerir("me mostre o discord")
        self.assertIn("/discord", resposta)
        self.assertFalse(resposta.startswith("/"))
