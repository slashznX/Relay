from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from datetime import datetime, timedelta
from assistente.central import Central
from assistente.espera import vencido
from assistente.integracoes.conectores import salvar, _ler_config
from assistente.planejamento.repositorio import conectar


class Continuidade(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.c = Central(self.pasta)
        self.cmd = self.c.responder

    def test_duvida_nao_autoriza(self):
        for resposta in ("/plano confirmar?", "/plano confirmar!", "/plano confirmar não",
                         "/plano  confirmar", "/plano confirmar？", "não às dez",
                         "melhor às dez?", "talvez às dez", "não, às dez", "o segundo?"):
            with self.subTest(resposta=resposta):
                self.cmd("estudar inglês amanhã às 9")
                self.cmd(resposta)
                self.assertIsNone(self.c.modulos["/plano"].pendente)
                self.cmd("/plano confirmar")
                self.assertIn("Nenhum", self.cmd("/plano listar"))

    def test_horario_recusado_nao_escolhe_nem_a_outra_opcao(self):
        for resposta in ("não às dez", "não, às dez", "às dez não", "nem o segundo",
                         "às dez?", "talvez às dez", "não tenho certeza", "o primeiro？"):
            with self.subTest(resposta=resposta):
                self.cmd("estudar inglês amanhã às nove ou às dez")
                self.cmd(resposta)
                self.assertFalse(self.c.conversa.hora)
                self.assertFalse(self.c.conversa.opcoes)
                self.assertIsNone(self.c.modulos["/plano"].pendente)
                self.assertIn("inglês", self.cmd("às onze"))
                self.assertIn("11:00", self.cmd("como ficou?"))
                self.cmd("/cancelar")

    def test_consulta_paralela_invalida_previa_mas_preserva_materia(self):
        self.cmd("/agenda adicionar Ler")
        self.cmd("estudar inglês amanhã às nove")
        self.assertIn("Ler", self.cmd("quais são minhas tarefas?"))
        self.assertIn("válida", self.cmd("/plano confirmar"))
        self.assertIn("inglês", self.cmd("às onze"))
        self.assertIn("11:00", self.cmd("/plano confirmar"))
        self.assertIn("válida", self.cmd("/plano confirmar"))
        self.assertEqual(self.cmd("/plano listar").count("estudo"), 1)

    def test_troca_de_assunto_nao_vira_materia(self):
        for resposta in ("mude de assunto", "esquece isso", "não quero mais estudar",
                         "vamos falar de música", "outro assunto", "eu não gosto de chá"):
            with self.subTest(resposta=resposta):
                self.cmd("quero estudar amanhã às nove")
                self.cmd(resposta)
                self.assertFalse(self.c.conversa.vence)
                self.assertIn("Qual plano", self.cmd("melhor às dez"))
                self.cmd("/plano confirmar")
                self.assertIn("Nenhum", self.cmd("/plano listar"))
        self.assertEqual(self.c.perfil.gostos, {"chá": False})

    def test_recusa_da_materia_nao_preserva_alvo(self):
        for resposta in ("não é inglês", "não quero estudar inglês", "não amanhã", "cancele"):
            with self.subTest(resposta=resposta):
                self.cmd("estudar inglês amanhã às nove")
                self.cmd(resposta)
                self.cmd("às dez")
                self.assertIsNone(self.c.modulos["/plano"].pendente)
                self.cmd("/plano confirmar")
                self.assertIn("Nenhum", self.cmd("/plano listar"))

    def test_duvida_em_vez_de_materia(self):
        for resposta in ("não sei", "acho que não", "quem sabe", "talvez", "estou em dúvida",
                         "será", "melhor não", "pode ser", "tenho dúvidas", "não tenho certeza"):
            with self.subTest(resposta=resposta):
                self.cmd("quero estudar amanhã às nove")
                self.cmd(resposta)
                self.assertFalse(self.c.conversa.tema)
                self.cmd("/plano confirmar")
                self.assertIn("Nenhum", self.cmd("/plano listar"))

    def test_lembrete_nao_absorve_preferencia_ou_pergunta(self):
        self.cmd("me lembre amanhã às 09:00 de ler")
        self.cmd("melhor às dez")
        self.cmd("/agenda confirmar?")
        self.cmd("/agenda confirmar")
        self.assertIn("09:00", self.cmd("/agenda listar"))
        self.cmd("me lembre amanhã às 09:00 de ler")
        self.cmd("melhor às dez")
        self.cmd("hoje prefiro chá")
        self.assertTrue(self.c.perfil.gostos.get("chá"))
        self.cmd("melhor às onze")
        self.cmd("/agenda confirmar")
        self.assertIn("09:00", self.cmd("/agenda listar"))

    def test_materias_ambiguas_cancelam_previa_anterior(self):
        self.cmd("quero estudar inglês amanhã às 10")
        self.assertIn("Qual matéria", self.cmd("quero estudar física ou história amanhã"))
        self.assertIn("Qual matéria", self.cmd("como ficou?"))
        self.cmd("/plano confirmar")
        self.assertIn("Nenhum", self.cmd("/plano listar"))

    def test_consulta_nao_renova(self):
        from unittest.mock import patch
        self.cmd("estudar inglês amanhã às 9")
        plano = self.c.modulos["/plano"]
        pendente = plano.pendente
        self.cmd("como ficou?")
        self.assertIs(plano.pendente, pendente)
        with patch("assistente.planejamento.conversa.monotonic", return_value=pendente.vence+1):
            self.assertIn("expirou", self.cmd("como ficou?"))
        self.cmd("/plano confirmar")
        self.assertIn("Nenhum", self.cmd("/plano listar"))

    def test_preferencia_duvidosa(self):
        self.cmd("gosto de café")
        for texto in ("não gosto de cafe", "gosto de chá ou suco", "eu prefiro chá?",
                      "gosto de chá? talvez", "prefiro chá em vez de café",
                      "gosto de café, mas não de chá", "café = bolo?", "gosto de chá？"):
            self.cmd(texto)
        self.assertEqual(self.c.perfil.gostos, {"café":True})
        self.assertEqual(len(self.c.perfil.eventos), 1)
        self.assertFalse(self.c.perfil.rede.pares)

    def test_resposta_curta(self):
        self.cmd("livro = janela")
        self.c.iniciativa()
        self.cmd("sim?")
        self.cmd("sim")
        self.assertEqual(self.c.perfil.gostos, {})
        self.cmd("gosto de sol")
        self.cmd("chuva = frio")
        self.c.iniciativa()
        self.cmd("/perfil")
        self.cmd("não")
        self.assertEqual(self.c.perfil.gostos, {"sol":True})

    def test_convite_duvidoso(self):
        self.cmd("/juntos Texto privado")
        self.cmd("/recordar ligar")
        self.c.iniciativa()
        self.assertNotIn("Texto privado", self.cmd("sim?"))
        self.assertNotIn("Texto privado", self.cmd("sim"))

    def test_avisos_ambiguos(self):
        for texto in ("me lembre em 5 minutos de sair?", "me lembre amanhã às 09:00 de ler ou estudar",
                      "crie uma tarefa ler?!", "me lembre em 5 minutos de sair, não",
                      "me lembre amanhã às 09:00 de ler, talvez"):
            self.cmd(texto)
        self.assertIn("Nenhuma", self.cmd("/agenda listar"))
        self.cmd("me lembre amanhã às 09:00 de ler")
        self.cmd("melhor às 10")
        self.cmd("não às onze")
        self.cmd("/agenda confirmar")
        self.assertIn("09:00", self.cmd("/agenda listar"))

    def test_exclusao_desatualizada(self):
        self.cmd("/agenda adicionar Ler")
        self.cmd("/agenda apagar 1")
        with conectar(self.c.agenda.arquivo, True) as db:
            db.execute("UPDATE tarefas SET texto='Outro assunto'")
        self.assertIn("mudou", self.cmd("/agenda confirmar"))
        self.assertIn("Outro assunto", self.cmd("/agenda listar"))

    def test_duplicatas_sem_alvo(self):
        with conectar(self.c.agenda.arquivo, True) as db:
            db.executemany("INSERT INTO tarefas(texto) VALUES(?)", [("Ler",), ("Ler",)])
        self.cmd("/agenda adicionar Ler")
        self.cmd("melhor amanhã às 11")
        self.cmd("/agenda confirmar")
        self.assertEqual(self.cmd("/agenda listar").count("sem horário"), 2)

    def test_dialogos(self):
        for tema in ("inglês", "história", "biologia", "física", "música"):
            for inicio, fim, esperado in (("às nove","melhor às dez","10:00"),
                    ("8h", "às 11:20", "11:20"), ("às duas da tarde","na verdade 15h","15:00"),
                    ("às 9 ou às 10", "o segundo", "10:00"), ("às nove", "às 8h30","08:30"),
                    ("às três da tarde", "melhor às quatro da tarde", "16:00")):
                with self.subTest(tema=tema, fim=fim):
                    self.assertIn("horas", self.cmd(f"quero estudar {tema} amanhã"))
                    self.cmd(inicio)
                    self.assertIn(esperado, self.cmd(fim))
                    resumo = self.cmd("como ficou?")
                    self.assertIn(tema, resumo)
                    self.assertIn(esperado, resumo)
                    self.cmd("/cancelar")
        self.assertIn("Nenhum", self.cmd("/plano listar"))

    def test_retomar(self):
        self.cmd("quero estudar amanhã")
        self.cmd("português")
        self.cmd("às 9 ou às 11")
        self.assertIsNone(self.c.modulos["/plano"].pendente)
        self.cmd("o segundo")
        self.assertIn("11:00", self.cmd("/plano confirmar"))
        self.assertIn("Retomar plano #1", self.cmd("melhor às 14h"))
        self.assertIn("14:00", self.cmd("/plano confirmar"))
        self.assertIn("Já existe", self.cmd("quero estudar português amanhã às 14h"))
        self.assertEqual(self.cmd("/plano listar").count("estudo"), 1)

    def test_mudar_assunto(self):
        self.cmd("estudar física amanhã às 9")
        self.cmd("gosto de maçã")
        self.assertIn("Qual plano", self.cmd("melhor às 10"))
        self.assertIn("válida", self.cmd("/plano confirmar"))

    def test_lembrete(self):
        self.cmd("me lembre amanhã às 09:00 de ler")
        self.assertIn("Já está", self.cmd("me lembre amanhã às 09:00 de ler"))
        self.assertIn("Prévia", self.cmd("melhor às dez"))
        self.assertIn("10:00", self.cmd("/agenda confirmar"))
        self.assertIn("10:00", self.cmd("como ficou?"))
        self.cmd("melhor às onze")
        with conectar(self.c.agenda.arquivo, True) as db:
            db.execute("UPDATE tarefas SET texto='Comer'")
        self.assertIn("mudou", self.cmd("/agenda confirmar"))
        self.assertEqual(self.cmd("/agenda listar").count("#"), 1)

    def test_fonte(self):
        self.cmd("gosto de café")
        self.cmd("eu gostava de café, hoje prefiro chá")
        self.assertIn("preferência declarada", self.cmd("como você sabe disso?"))
        nova = Central(self.pasta)
        self.assertEqual(nova.perfil.gostos, {"chá":True})
        self.assertIn("gostava", nova.responder("/origem café"))
        nova.responder("chá")
        nova.responder("não gosto mais")
        self.assertIn("mudança", nova.responder("/origem chá"))
        self.assertFalse(nova.perfil.gostos["chá"])
        nova.responder("/esquecer café")
        nova.responder("/confirmar")
        self.assertNotIn("gostava", nova.responder("/histórico"))

    def test_momentos(self):
        self.c.perfil.guardar_momento("Férias com Ana", origem="análise local")
        self.cmd("/guardar Estudei com Ana")
        self.cmd("/lembrar Ana")
        self.assertIn("qual momento", self.cmd("de onde veio isso?"))
        self.assertIn("análise local", self.cmd("o segundo"))
        self.assertIn("registro em", self.cmd("/origem #2"))

    def test_convites(self):
        self.cmd("/iniciativa ligar")
        self.assertIn("resumo", self.c.iniciativa())
        self.assertIn("reduzir", self.cmd("não"))
        self.assertIsNone(self.c.iniciativa())

    def test_espera(self):
        self.c.agenda.relogio = lambda: datetime.now()-timedelta(days=1)
        self.cmd("me lembre em 10 minutos de ler")
        self.assertTrue(vencido(self.pasta))
        self.assertTrue(vencido(self.pasta))

    def test_cofre(self):
        salvar(self.pasta,"teste",{"url":"https://example.org/{chave}","chave":"SEGREDOTESTE"})
        self.assertNotIn("SEGREDOTESTE",(self.pasta/"conectores.json").read_text())
        self.assertEqual(_ler_config(self.pasta)["teste"]["chave"],"SEGREDOTESTE")

    def test_equipe(self):
        self.cmd("gosto de inglês")
        self.cmd("crie uma tarefa revisar inglês")
        r = self.cmd("/equipe inglês")
        self.assertIn("/origem inglês", r)
        self.assertIn("tarefa #1", r)
        self.assertIn("inválida", self.cmd("/sensor nan"))
        self.assertIn("virtual", self.cmd("/sensor 23"))
        self.assertIn("Ensaio", self.cmd("/fluxo ensaiar abra a calculadora"))
        self.assertIsNone(self.c.modulos["/fluxo"].pendente)

    def test_sugestoes(self):
        for frase in ("preciso organizar meus estudos", "planejar uma sessão de revisão", "separar tempo para estudar"):
            self.assertIn("/plano", self.cmd(frase))
            self.assertIsNone(self.c.modulos["/plano"].pendente)

    def test_frases(self):
        from assistente.voz.comparacao import FRASES
        from assistente.voz.neural import carregar, plano
        nomes = set(carregar()["nomes"])
        for s in FRASES:
            self.assertTrue(plano(s, nomes))
