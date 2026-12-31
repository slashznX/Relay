import asyncio
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import AsyncMock

from assistente.discord import bot_resenha as bot
from assistente.discord.dialogos import Roteiro
from assistente.discord.mencoes import Mencoes
from assistente.discord.resenha import DEMO,analisar
from assistente.discord.personagem import Personagem,ROTULO


class MencoesTeste(TestCase):
    def setUp(self):
        roteiro = Roteiro.abrir(Path(__file__).resolve().parents[1]/"docs/amostras/roteiro-resenha.json")
        self.p = Personagem(analisar(DEMO),"Curiosa","anime, jogos","futebol",roteiro)
        self.agora = 12
        self.s = Mencoes(10,20,30,lambda:self.agora)

    def msg(self,texto="<@40> e você?",autor=50,canal=20,servidor=10,citado=None):
        return NS(author=NS(id=autor,bot=False,send=AsyncMock()),content=texto,webhook_id=None,
                  mention_everyone=False,guild=NS(id=servidor),channel=NS(id=canal),
                  mentions=[NS(id=40),NS(id=30)],reference=NS(resolved=citado))

    def enviar(self,msg):
        return self.s.processar(msg,40,50,self.p)

    def test_privado(self):
        for msg in (self.msg(autor=12),self.msg(canal=12),self.msg(servidor=12),
                    self.msg("oi"),self.msg("<@30> oi"),self.msg("<@40> <@30> oi")):
            self.assertIsNone(self.enviar(msg))
        self.assertIn(ROTULO,self.enviar(self.msg()))
        self.assertIsNone(self.enviar(self.msg()))
        self.assertEqual(self.p.rodada,1)

    def test_aceite(self):
        real = self.msg("<@30> bora anime?")
        self.assertIsNone(self.enviar(real))
        self.assertIsNone(self.s.controle(50,20,"aceito participar",self.p))
        self.s.controle(30,20,"participar",self.p)
        self.assertIsNone(self.enviar(real))
        self.s.controle(30,20,"aceito participar",self.p)
        self.assertIn("anime",self.enviar(real))
        self.agora += 1801
        self.assertIsNone(self.enviar(real))
        self.assertFalse(self.p.assunto)
        self.s.controle(30,20,"aceito participar",self.p)
        self.s.controle(30,20,"sair",self.p)
        self.assertIsNone(self.enviar(real))

    def test_citacao(self):
        self.p.responder("futebol")
        self.assertIn("topo",self.enviar(self.msg("<@40> bora amanhã?",citado=self.msg("vamos ver anime"))))
        self.assertIn("amanhã",self.p.combinado)
        self.p.responder("hoje não")
        self.assertFalse(self.p.combinado)
        self.assertIn("futebol",self.p.responder("e antes?"))

    def test_roteiro(self):
        pergunta = "qual foi a melhor parte?"
        self.assertIn("episódio",self.p.responder(pergunta,"falando de anime"))
        self.assertIn("gol",self.p.responder(pergunta,"futebol"))
        self.assertNotIn("gol",self.p.responder(pergunta,"um tema desconhecido"))
        self.assertNotIn("gol",self.p.responder("qual não foi a melhor parte?"))

    def test_ignorar_terceiro(self):
        self.enviar(self.msg(citado=self.msg("anime",autor=80)))
        self.assertFalse(self.p.assunto)

    def test_mesma_pergunta_contextos_distintos(self):
        for primeira,esperado in (("ganhei a partida","vitória"),("perdi a partida","revanche")):
            self.p.responder(primeira)
            self.assertIn(esperado,self.p.responder("e agora?"))

    def test_contexto_por_papel_e_ordem(self):
        self.p.responder("ganhei a partida")
        self.assertIn("mudou",self.p.responder("foi sim"))
        self.assertIn("virada",self.p.responder("a estratégia"))
        self.p.reiniciar()
        self.p.responder("foi de virada")
        self.assertNotIn("mudou",self.p.responder("foi sim"))
        self.p.responder("terminei o anime")
        self.assertIn("final",self.p.responder("sim"))
        self.p.responder("estou começando um anime")
        self.assertIn("abertura",self.p.responder("sim"))
        self.assertLessEqual(len(self.p.turnos),4)

    def test_apagar_e_nao_inverter_contexto(self):
        self.p.responder("ganhei a partida")
        self.p.reiniciar()
        self.assertFalse(self.p.turnos)
        self.assertNotIn("vitória",self.p.responder("e agora"))
        self.p.responder("não ganhei a partida")
        self.assertNotIn("vitória",self.p.responder("e agora"))
        self.p.responder("ganhei a partida")
        self.assertIn("revanche",self.p.responder("e agora","perdi a partida"))
        self.p.responder("ganhei a partida")
        self.p.responder("outro assunto")
        self.assertNotIn("vitória",self.p.responder("e agora"))

    def test_dm(self):
        if not (bot.PASTA/"discord").exists():
            self.skipTest("Biblioteca opcional ausente")
        async def testar():
            b = bot.criar(10,self.p,20)
            self.assertFalse(b.intents.message_content)
            self.assertTrue(b.intents.guild_messages)
            b._connection.user = NS(id=40)
            b.dono = 50
            msg = self.msg()
            await b.on_message(msg)
            msg.author.send.assert_awaited_once()
            self.assertIn(ROTULO,msg.author.send.call_args.args[0])
        asyncio.run(testar())
