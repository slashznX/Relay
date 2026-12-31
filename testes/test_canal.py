import asyncio
import json
from types import SimpleNamespace as NS
from unittest import TestCase
from unittest.mock import AsyncMock
from assistente.discord.canal import Canal
from assistente.discord import bot_resenha
from assistente.estudio import BASE, personagem
from assistente.estudio.historico import separar, extrair


class TestCanal(TestCase):
    def setUp(self):
        self.t = 1000
        self.c = Canal(1,30,personagem(BASE),relogio=lambda:self.t)

    def msg(self,quem,texto,canal=5):
        return NS(author=NS(id=quem,bot=False,display_name="Lia @everyone"),
                  channel=NS(id=canal),guild=NS(id=1),content=texto,
                  mention_everyone=False,webhook_id=None,reference=None,
                  mentions=[NS(id=x) for x in (20,30,40) if f"<@{x}>" in texto],
                  reply=AsyncMock(return_value=NS(id=88)))

    def enviar(self,quem,texto,canal=5):
        self.t+=2
        r=self.c.receber(self.msg(quem,texto,canal),20,10)
        if r:
            self.c.entregue(self.c.versao,88)
        return r

    def ativar(self):
        self.assertTrue(self.enviar(10,"<@20> iniciar"))
        self.assertTrue(self.enviar(30,"<@20> aceito"))

    def test_convite(self):
        self.assertIsNone(self.enviar(40,"<@20> iniciar"))
        self.assertTrue(self.enviar(10,"<@20> iniciar"))
        self.assertIsNone(self.enviar(30,"<@20> aceito",6))
        self.assertIsNone(self.enviar(40,"<@20> aceito"))
        self.assertIsNone(self.enviar(40,"<@30> oi"))
        self.t+=300
        self.assertIsNone(self.enviar(30,"<@20> aceito"))

    def test_papo(self):
        self.ativar()
        r=self.enviar(40,"<@30> oi")
        self.assertIn("Paródia de Lia",r)
        self.assertNotIn("@",r)
        self.assertTrue(self.enviar(40,"tudo bem?"))
        self.assertIsNone(self.enviar(40,"oi",6))
        self.assertTrue(self.enviar(40,"e você?"))
        self.assertIsNone(self.enviar(41,"oi"))
        self.assertIsNone(self.enviar(40,"oi"))
        self.assertTrue(self.enviar(41,"<@30> oi"))
        self.t+=60
        self.assertIsNone(self.enviar(41,"oi"))
        self.assertIsNone(self.c.contexto)

    def test_encerrar(self):
        self.ativar()
        self.enviar(40,"<@30> oi")
        self.assertIsNone(self.enviar(40,"parar"))
        self.assertIsNone(self.enviar(40,"oi"))
        self.assertTrue(self.enviar(30,"<@20> sair"))
        self.assertIsNone(self.enviar(40,"<@30> oi"))
        self.ativar()
        self.t+=1800
        self.assertIsNone(self.enviar(40,"<@30> oi"))
        self.assertFalse(self.c.ativo)

    def test_convite_em_turnos(self):
        self.ativar()
        self.assertIn("qual jogo",self.enviar(40,"<@30> bora jogar?"))
        self.assertIn("mais tarde",self.enviar(40,"xadrez"))
        self.assertIn("Fechou",self.enviar(40,"amanhã"))
        self.assertIn("amanha",self.enviar(40,"o que combinamos?"))

    def test_sem_entrega_e_referencia(self):
        self.ativar()
        self.c.receber(self.msg(40,"<@30> oi"),20,10)
        self.assertIsNone(self.enviar(40,"oi"))
        self.c.entregue(self.c.versao,88)
        m=self.msg(40,"sim")
        m.reference=NS(message_id=77)
        self.assertIsNone(self.c.receber(m,20,10))
        self.assertIsNone(self.c.contexto)

    def test_reply(self):
        if not (bot_resenha.PASTA/"discord").exists():
            self.skipTest("Dependência opcional")
        async def simular():
            b=bot_resenha.criar(1,personagem(BASE),participante=30,publico=True)
            self.assertTrue(b.intents.message_content)
            b._connection.user=NS(id=20)
            b.dono=10
            for autor,txt in [(10,"<@20> iniciar"),(30,"<@20> aceito"),(40,"<@30> oi"),(40,"e aí?")]:
                b.sala.proxima=0
                msg=self.msg(autor,txt)
                await b.on_message(msg)
                msg.reply.assert_awaited_once()
                self.assertFalse(msg.reply.await_args.kwargs["mention_author"])
        asyncio.run(simular())


class TestHistorico(TestCase):
    def test_importar(self):
        for prefixo in ("Lia: ","Lia — Hoje às 12:05\n","01/02/2026, 12:05 - Lia: "):
            d=separar("\n".join(prefixo+"fala "+str(i) for i in range(8)))
            self.assertEqual(d[0][0],"Lia")
            self.assertEqual(extrair(d,0)["usadas"],8)
        d=separar("autor;mensagem\nLia;olá\nLeo;oi")
        self.assertEqual(len(d),2)

    def test_separacao(self):
        d=separar(json.dumps([dict(author=dict(id=i,name="A"),content="Oi") for i in (1,2)]+[
            dict(author=dict(id=1),content="privada",flags=64),
            dict(author=dict(id=1,bot=True),content="bot")]))
        self.assertEqual(len(d),2)
        self.assertEqual(list(d[0][1]),["Oi"])
        with self.assertRaises(ValueError):
            extrair(d,0)
