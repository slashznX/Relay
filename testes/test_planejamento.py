import sqlite3
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from assistente.agenda import Agenda
from assistente.central import Central
from assistente.celular.painel import permitido
from assistente.planejamento import Planejador
from assistente.planejamento.motor import estudo
from assistente.planejamento.repositorio import conectar


class Planejamento(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.agora = datetime(2028, 2, 28, 8, 0)
        self.agenda = Agenda(self.pasta, lambda: self.agora)
        self.p = Planejador(self.agenda)
        self.cmd = self.p.executar
        self.tarefa = self.agenda.executar

    def test_duracoes(self):
        for n in range(15, 241):
            partes = estudo("tema", n)
            self.assertEqual(sum(e.minutos for e in partes), n)
            self.assertTrue(all(0 < e.minutos <= 35 for e in partes))

    def test_conflito_e_reinicio(self):
        self.tarefa("me lembre hoje às 09:30 de sair")
        resposta = self.cmd("/plano estudar inglês por 60 minutos hoje 09:00")
        self.assertIn("09:45", resposta)
        self.assertNotIn("inglês", self.tarefa("/agenda listar"))
        self.assertIn("Plano #1", self.cmd("/plano confirmar"))
        self.assertIn("válida", self.cmd("/plano confirmar"))
        outro = Planejador(Agenda(self.pasta))
        self.assertIn("inglês", outro.executar("/plano ver 1"))
        self.assertIn("10:45", self.cmd("/plano projeto P | hoje 09:45 | 20 Rascunho"))
        self.agora = datetime(2028, 2, 28, 9, 45)
        self.assertTrue(any("Preparar" in x for x in self.agenda.avisos()))
        self.assertFalse(self.agenda.avisos())

    def test_replanejar(self):
        self.cmd("/plano projeto Aula | amanhã 08:00 | 25 Aula | 15 Revisão")
        self.tarefa("me lembre amanhã às 08:05 de sair")
        nova = self.cmd("/plano confirmar")
        self.assertIn("Nada foi salvo", nova)
        self.assertIn("08:20", nova)
        self.assertNotIn("Aula", self.tarefa("/agenda listar"))
        self.assertIn("29/02", self.cmd("/plano confirmar"))

    def test_etapa_atual(self):
        self.cmd("/plano projeto Aula | hoje 09:00 | 25 Texto | 15 Revisão")
        self.cmd("/plano confirmar")
        self.assertIn("A seguir", self.cmd("/plano agora"))
        self.agora = datetime(2028, 2, 28, 9, 25)
        resumo = self.cmd("/plano agora")
        self.assertIn("Em andamento", resumo)
        self.assertIn("Sem conclusão registrada · 1", resumo)
        self.tarefa("/agenda concluir 1")
        self.tarefa("/agenda concluir 2")
        self.assertIn("Nenhuma etapa", self.cmd("/plano agora"))

    def test_dia_aproveita_e_desfaz(self):
        for t in ("Um", "Dois", "Três"):
            self.tarefa("/agenda adicionar " + t)
        self.cmd("/plano dia hoje 10:00")
        self.cmd("/plano confirmar")
        self.assertEqual(len(self.tarefa("/agenda listar").splitlines()), 3)
        self.tarefa("/agenda concluir 1")
        self.tarefa("/agenda adiar 2 5")
        self.cmd("/plano desfazer 1")
        self.assertIn("Desfiz 1", self.cmd("/plano confirmar"))
        self.assertIn("sem horário · Três", self.tarefa("/agenda listar"))
        self.assertIn("reagendada", self.cmd("/plano ver 1"))
        self.assertIn("Um", self.tarefa("/agenda feitas"))

    def test_desfazer_confere_estado(self):
        self.cmd("/plano projeto Teste | hoje 09:00 | 20 Texto | 30 Vídeo")
        self.cmd("/plano confirmar")
        self.cmd("/plano desfazer 1")
        self.tarefa("/agenda concluir 1")
        self.assertIn("mudou", self.cmd("/plano confirmar"))
        self.assertIn("Vídeo", self.tarefa("/agenda listar"))
        self.cmd("/plano desfazer 1")
        self.cmd("/plano confirmar")
        self.assertNotIn("Vídeo", self.tarefa("/agenda listar"))
        self.tarefa("/agenda apagar 1")
        self.tarefa("/agenda confirmar")
        self.assertIn("Nenhum plano", self.cmd("/plano listar"))

    def test_atomicidade(self):
        self.cmd("/plano projeto Teste | hoje 09:00 | 20 Texto | 30 Vídeo")
        with conectar(self.agenda.arquivo, True) as db:
            db.execute("""CREATE TRIGGER simular BEFORE INSERT ON tarefas WHEN NEW.texto LIKE '%Vídeo'
                       BEGIN SELECT RAISE(FAIL, 'falha simulada'); END""")
        with self.assertRaises(sqlite3.IntegrityError):
            self.cmd("/plano confirmar")
        with conectar(self.agenda.arquivo) as db:
            for tabela in ("planos", "blocos", "tarefas"):
                self.assertEqual(db.execute("SELECT COUNT(*) FROM " + tabela).fetchone()[0], 0)

    def test_casos_limite(self):
        for pedido in ("estudar inglês por 5 minutos", "projeto A | hoje 23:55 | 20 ler",
                       "estudar álgebra por 25 minutos hoje 07:00", "dia", "projeto X | | -2 A"):
            with self.assertRaises(ValueError):
                self.cmd("/plano " + pedido)
        self.tarefa("/agenda adicionar Um")
        self.tarefa("/agenda adicionar Dois")
        self.assertIn("demais", self.cmd("/plano dia hoje 23:30"))
        with patch("assistente.planejamento.monotonic", return_value=1e20):
            self.assertIn("válida", self.cmd("/plano confirmar"))
        self.cmd("/plano dia hoje 08:01")
        self.agora += timedelta(minutes=1)
        self.assertIn("passou", self.cmd("/plano confirmar"))

    def test_central(self):
        c = Central(self.pasta)
        self.assertIn("Prévia", c.responder("Quero estudar história por 45 minutos amanhã às 09:00"))
        self.assertIsNone(c.iniciativa())
        c.responder("/pc sistema")
        self.assertIn("válida", c.responder("/plano confirmar"))
        c.responder("crie uma tarefa Revisar")
        self.assertIn("Revisar", c.responder("Organize meu dia amanhã às 10:00"))
        self.assertTrue(permitido("organize meu dia"))
        self.assertFalse(permitido("/plano confirmar"))
        self.assertFalse(permitido("/plano desfazer 1"))
        c.responder("/cancelar")
        self.assertIsNone(c.modulos["/plano"].pendente)

    def test_texto_inerte(self):
        self.cmd("/plano projeto Projeto | amanhã 11:00 | 5 /pc abrir paint | 10 /rede ligar")
        self.cmd("/plano confirmar")
        self.assertIn("/pc abrir paint", self.tarefa("/agenda listar"))
        self.assertIn("/rede ligar", self.tarefa("/agenda listar"))

    def test_retomada_sem_duplicar(self):
        self.cmd("/plano projeto Livro | hoje 09:00 | 10 Capa | 20 Texto | 30 Imagens")
        self.cmd("/plano confirmar")
        self.agora = datetime(2028, 2, 28, 11)
        self.assertEqual(len(self.agenda.avisos()), 3)
        self.tarefa("/agenda concluir 1")
        self.tarefa("/agenda adiar 2 60")
        novo = Planejador(self.agenda)
        previa = novo.executar("/plano retomar 1 hoje 12:00")
        self.assertIn("12:20", previa)
        self.assertIn("2 etapas mantidas", previa)
        self.assertIn("conferidas", novo.executar("/plano confirmar"))
        salva = Planejador(self.agenda).executar("/plano ver 1")
        self.assertIn("1/3", salva)
        self.assertIn("reagendada", salva)
        self.assertIn("12:20", salva)
        self.agora += timedelta(minutes=80)
        self.assertEqual(len(self.agenda.avisos()), 2)
        self.assertEqual(len(self.tarefa("/agenda listar").splitlines()), 2)

    def test_retomada_muda_antes_de_confirmar(self):
        self.cmd("/plano projeto Livro | hoje 09:00 | 10 Capa | 20 Texto")
        self.cmd("/plano confirmar")
        self.cmd("/plano retomar 1 amanhã 10:00")
        self.tarefa("/agenda concluir 1")
        self.assertIn("mudou", self.cmd("/plano confirmar"))
        self.assertIn("09:10", self.tarefa("/agenda listar"))
        self.cmd("/plano confirmar")
        self.assertIn("10:00", self.tarefa("/agenda listar"))

    def test_sem_espaco_para_retomada(self):
        self.tarefa("/agenda adicionar Ler")
        self.tarefa("/agenda adicionar Escrever")
        self.cmd("/plano dia amanhã 09:00")
        self.cmd("/plano confirmar")
        with self.assertRaises(ValueError):
            self.cmd("/plano retomar 1 amanhã 23:30")
        self.assertIn("09:00", self.tarefa("/agenda listar"))
        self.assertFalse(self.p.pendente)

    def test_retomada_em_portugues(self):
        c = Central(self.pasta)
        c.responder("crie uma tarefa Ler")
        c.responder("organize meu dia amanhã às 08:00")
        c.responder("/plano confirmar")
        self.assertIn("14:00", c.responder("Reorganize o plano 1 para amanhã às 14:00"))
        self.assertFalse(permitido("Reorganize o plano 1 para amanhã às 14:00"))
        c.responder("/plano confirmar")
        self.assertIn("14:00", c.responder("/plano ver 1"))
