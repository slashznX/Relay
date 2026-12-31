from unittest import TestCase
from unittest.mock import AsyncMock, patch
from types import SimpleNamespace
import asyncio

from assistente.discord.resenha import DEMO,analisar
from assistente.discord.personagem import Personagem, ROTULO
from assistente.discord import bot_resenha as bot


class PersonagemTeste(TestCase):
    def setUp(self):
        self.p = Personagem(analisar(DEMO),"Curiosa","anime, jogos","futebol")

    def test_contexto(self):
        self.assertIn("anime",self.p.responder("Gosta de anime?"))
        self.assertIn("anime",self.p.responder("e você?"))
        self.assertIn("anima",self.p.responder("por quê?"))
        self.assertIn("topo",self.p.responder("bora?"))
        self.assertIn("anime",self.p.responder("o que combinamos?"))
        self.p.reiniciar()
        self.assertEqual(self.p.assunto,"")
        self.assertNotIn("anime",self.p.responder("o que combinamos?"))

    def test_discordar(self):
        texto = self.p.responder("bora futebol?")
        self.assertIn("anime",texto)
        self.assertNotIn("topo",texto)
        self.assertEqual(self.p.opiniao,-1)
        self.assertIn("estilo",self.p.responder("pq"))

    def test_preferencias_separadas(self):
        self.p.responder("eu gosto de futebol?")
        self.assertEqual(self.p.gostos_visitante,{})
        self.assertIn("discorda",self.p.responder("eu gosto de futebol"))
        self.assertIn("futebol",self.p.responder("do que eu gosto?"))
        self.assertIn("mudou",self.p.responder("eu não gosto de futebol"))
        self.assertIn("futebol",self.p.responder("do que eu não gosto?"))
        self.p.responder("outro assunto")
        self.assertFalse(self.p.assunto)
        self.p.reiniciar()
        self.assertFalse(self.p.gostos_visitante)

    def test_sem_identidade_real(self):
        self.assertIn("personagem",self.p.responder("quem é você?"))
        self.assertNotIn("kkkk",self.p.responder("estou triste"))
        self.assertNotIn("kkkk",self.p.responder("eu queria contar"))
        self.p.responder("vamos mudar de assunto")
        self.assertFalse(self.p.acolher)

    def test_configuracao(self):
        with self.assertRaises(ValueError):
            Personagem(self.p.estilo,"Direta","café","CAFE")
        with self.assertRaises(ValueError):
            Personagem(self.p.estilo,"Direta","@everyone")
        self.assertNotEqual(self.p.responder("oi"),Personagem(self.p.estilo,"Direta").responder("oi"))

    def test_restricoes(self):
        for guild,user in [(10,1),(20,2),(None,1)]:
            texto = bot.resposta(self.p,20,1,guild,user,"bora anime?")
            self.assertIn("privado",texto)
        self.assertEqual(self.p.rodada,0)
        self.assertTrue(bot.resposta(self.p,20,1,20,1,"bora anime?").startswith(ROTULO))
        self.assertEqual(self.p.rodada,1)
        bot.resposta(self.p,20,1,20,1,"reiniciar")
        self.assertEqual(self.p.rodada,0)

    def test_comando_privado(self):
        if not (bot.PASTA/"discord").exists():
            self.skipTest("Dependência opcional do bot separada")
        async def conferir():
            with patch("socket.create_connection",side_effect=AssertionError):
                b = bot.criar(20,self.p)
                self.assertEqual(b.intents.value,0)
                self.assertFalse(b.tree.get_commands())
                guild = bot.biblioteca()[0].Object(id=20)
                cmd, = b.tree.get_commands(guild=guild)
                self.assertEqual(cmd.name,"resenha")
                b.dono = 1
                enviar = AsyncMock()
                it = SimpleNamespace(guild_id=20,user=SimpleNamespace(id=1),
                                     response=SimpleNamespace(send_message=enviar))
                await cmd.callback(it,"Oi")
                self.assertTrue(enviar.call_args.kwargs["ephemeral"])
                self.assertIn(ROTULO,enviar.call_args.args[0])
                self.assertEqual(enviar.call_args.kwargs["allowed_mentions"].to_dict()["parse"],[])
        asyncio.run(conferir())
