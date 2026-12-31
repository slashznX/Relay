from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch, call

from assistente.central import Central
from assistente.celular.painel import permitido


class Sequencias(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.c = Central(self.pasta)
        self.pedir = self.c.responder
        self.abrir = self.enterContext(patch("assistente.computador.windows.abrir", return_value="Solicitado"))

    def test_previa_unica(self):
        previa = self.pedir("abra a calculadora e depois abra o bloco de notas")
        self.assertIn("/fluxo confirmar", previa)
        self.abrir.assert_not_called()
        self.pedir("/fluxo confirmar")
        self.pedir("/fluxo confirmar")
        self.assertEqual(self.abrir.call_args_list, [call("calculadora"), call("bloco de notas")])

    def test_nao_encaminhar(self):
        self.pedir("/agenda adicionar /pc abrir paint")
        resumo = self.pedir("Resuma meu dia")
        self.assertIn("/pc abrir paint", resumo)
        self.assertIsNone(self.c.modulos["/fluxo"].pendente)
        self.pedir("/fluxo minhas tarefas | salvar em Lista")
        self.assertIn("Conteúdo conferido", self.pedir("/fluxo confirmar"))
        self.assertIn("/pc abrir paint", self.pedir("leia a nota Lista"))
        self.abrir.assert_not_called()

    def test_mudanca_entre_etapas(self):
        self.pedir("/fluxo minhas tarefas | salvar em Lista")
        self.c.agenda.executar("/agenda adicionar Teste")
        self.assertIn("mudou", self.pedir("/fluxo confirmar"))
        self.assertFalse((self.pasta / "notas").exists())
        self.pedir("/fluxo confirmar")
        self.pedir("/fluxo minhas tarefas | salvar em Lista")
        self.assertIn("Lista 2.txt", self.pedir("/fluxo confirmar"))
        self.assertEqual(len(list((self.pasta / "notas").glob("*.txt"))), 2)

    def test_falha_interrompe(self):
        self.abrir.side_effect = ["Sucesso", OSError()]
        self.pedir("/fluxo abra a calculadora | abra paint | abra o bloco de notas")
        saida = self.pedir("/fluxo confirmar")
        self.assertIn("Sucesso", saida)
        self.assertIn("Interrompi na etapa 2", saida)
        self.assertEqual(self.abrir.call_count, 2)

    def test_protecao(self):
        for entrada in ("/discord confirmar", "/acao site exemplo", "/pc confirmar", "/fluxo confirmar",
                        "/agenda apagar 1", "abra a calculadora", "salvar em backup"):
            with self.assertRaises(ValueError):
                self.pedir("/fluxo abra a calculadora | " + entrada)
        self.pedir("prepare meu ambiente de estudo")
        self.pedir("/cancelar")
        self.pedir("/fluxo confirmar")
        self.pedir("prepare meu ambiente de estudo")
        with patch("assistente.planejamento.sequencias.monotonic", return_value=1e20):
            self.pedir("/fluxo confirmar")
        self.abrir.assert_not_called()
        self.assertFalse(permitido("prepare meu ambiente de estudo"))
        self.assertFalse(permitido("/fluxo confirmar"))

    def test_resumo_semanal(self):
        self.pedir("/guardar Caminhada | Ana | Parque | hoje")
        self.assertIn("Caminhada", self.pedir("salve um resumo da semana"))
        self.assertIn("Conteúdo conferido", self.pedir("/fluxo confirmar"))
        self.assertIn("Resumo semana", self.pedir("minhas notas"))

    def test_ensinar_sem_executar(self):
        self.pedir("/fluxo ensinar Revisão | minhas tarefas | abra a calculadora")
        self.pedir("/fluxo confirmar")
        self.abrir.assert_not_called()
        c = Central(self.pasta)
        self.assertIn("Revisão", c.responder("/fluxo listar"))
        self.assertIn("calculadora", c.responder("/fluxo ver revisao"))
        c.responder("crie uma tarefa Ler")
        self.assertIn("Ler", c.responder("execute a sequência Revisão"))
        self.abrir.assert_not_called()
        c.responder("/fluxo confirmar")
        self.abrir.assert_called_once_with("calculadora")
        self.assertFalse(permitido("execute a sequência Revisão"))
        c.responder("/fluxo apagar revisão")
        c.responder("/cancelar")
        self.assertIn("Revisão", c.responder("/fluxo listar"))
        c.responder("/fluxo apagar revisão")
        c.responder("/fluxo confirmar")
        self.assertNotIn("Revisão", c.responder("/fluxo listar"))
        self.assertIn("Ler", c.responder("minhas tarefas"))

    def test_cadastro_sem_recursao(self):
        for etapa in ("/fluxo usar notas", "/fluxo confirmar", "/discord confirmar", "/rede ligar"):
            with self.assertRaises(ValueError):
                self.pedir("/fluxo ensinar Atalho | " + etapa)
        self.pedir("/fluxo ensinar Rotina | minhas tarefas")
        self.pedir("/fluxo confirmar")
        self.assertIn("já existe", self.pedir("/fluxo ensinar rotina | abra o bloco de notas"))
        self.assertIn("Tarefas em aberto", self.pedir("/fluxo usar Rotina"))
        self.assertFalse(self.c.modulos["/fluxo"].pendente)
        self.abrir.assert_not_called()
