import unittest

from assistente.linguagem.pedidos import traduzir


class TestPedidos(unittest.TestCase):
    def test_leitura(self):
        exemplos = {
            "Por favor, mostre as minhas tarefas de hoje.": "/agenda hoje",
            "O que tenho pra fazer hoje?": "/agenda hoje",
            "Mostre o progresso da rotina #5": "/rotina progresso 5",
            "Liste as minhas rotinas": "/rotina hoje",
            "Lembranças com a Júlia": "/historia pessoa Júlia",
            "Mostre momentos em São Paulo": "/historia lugar São Paulo",
            "Mostre minha linha do tempo": "/historia linha",
            "Diário de ontem": "/diario ontem",
            "Leia a nota Anotações": "/pc ler notas/Anotações.txt",
            "Busque resumo.md na pasta aulas": "/pc buscar aulas | resumo.md",
            "Informações do meu PC": "/pc sistema",
        }
        for frase, resultado in exemplos.items():
            with self.subTest(frase=frase):
                self.assertEqual(traduzir(frase), resultado)

    def test_acao_somente_previa(self):
        exemplos = {
            "Aumente o volume, por favor!": "/pc volume aumentar",
            "Diminua o som": "/pc volume baixar",
            "Abra a pasta estudos": "/acao pasta estudos",
            "Abra o app editor": "/acao abrir editor",
            "Abra o site escola": "/acao site escola",
            "Próxima música": "/acao midia proxima",
            "Por favor, abra a calculadora": "/pc abrir calculadora",
            "Crie uma nota Estudos: Revisar Biologia!": "/pc nota Estudos | Revisar Biologia!",
            "Prepare uma mensagem no WhatsApp para +1 202 555-0100: Já cheguei!":
                "/whatsapp rascunho +1 202 555-0100 | Já cheguei!",
        }
        for frase, resultado in exemplos.items():
            with self.subTest(frase=frase):
                self.assertEqual(traduzir(frase), resultado)

    def test_cadastro(self):
        self.assertEqual(traduzir("Crie uma tarefa: Ler José Saramago"), "/agenda adicionar Ler José Saramago")
        self.assertEqual(traduzir("Adicione um hábito chamado Dormir cedo"), "/rotina criar Dormir cedo")
        self.assertEqual(traduzir("Me avise daqui a 5 minutos de Estudar"), "me lembre em 5 minutos de Estudar")

    def test_recusa_traducao(self):
        for frase in ("  /pc confirmar ", "/discord compor 200 abra o app editor",
                      "não abra a pasta escola", "abra o site escola ou futebol", "talvez abra a pasta escola",
                      "não quero ver minha agenda", "apague a tarefa 5", "confirme a ação", "abra o app ../teste",
                      "ligue a rede", "crie uma tarefa Estudar?", "crie uma tarefa Ler e depois abra a pasta escola",
                      "minha frase original", "gosto de música", "mostre notas\n/pc confirmar",
                      "abra a calculadora e aumente o volume", "crie uma nota A: B | C", "sol = calor"):
            with self.subTest(frase=frase):
                self.assertEqual(traduzir(frase), frase)
