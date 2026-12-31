from unittest import TestCase
from unittest.mock import patch,Mock,AsyncMock
from tempfile import TemporaryDirectory
from types import SimpleNamespace as NS
from pathlib import Path
import asyncio
import os
from assistente.discord import credencial,bot_resenha
from assistente.discord.resenha import DEMO, analisar
from assistente.discord.personagem import Personagem


class Rapida(TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch("http.client.HTTPSConnection",side_effect=AssertionError))

    def test_recusa_pessoal(self):
        with patch.object(credencial.Cliente,"chamar",return_value={"bot":False}):
            with self.assertRaises(credencial.ErroDiscord):
                credencial.guardar("simulado",self.pasta)
        self.assertFalse(list(self.pasta.iterdir()))

    def test_cofre(self):
        if os.name!="nt":
            self.skipTest("DPAPI do Windows")
        with patch.object(credencial.Cliente,"chamar",return_value={"bot":True}):
            credencial.guardar("teste-de-credencial-local",self.pasta)
        self.assertNotIn(b"teste-de-credencial-local",(self.pasta/"bot.dpapi").read_bytes())
        self.assertEqual(credencial.carregar(self.pasta),"teste-de-credencial-local")
        credencial.remover(self.pasta)
        self.assertIsNone(credencial.carregar(self.pasta))

    def test_canal_do_dono(self):
        if not (bot_resenha.PASTA/"discord").exists():
            self.skipTest("Biblioteca opcional ausente")
        async def testar():
            p = Personagem(analisar(DEMO),gosta="anime")
            b = bot_resenha.criar(1,p,automatico=True)
            b.dono = 2
            b._connection.user = NS(id=3)
            self.assertFalse(b.intents.message_content)
            def mensagem(usuario,canal):
                return NS(guild=NS(id=1),author=NS(id=usuario,bot=False,send=AsyncMock()),
                          mentions=[NS(id=3)],channel=NS(id=canal),webhook_id=None,
                          mention_everyone=False,reference=None,content="<@3> bora anime?")
            outra = mensagem(4,55)
            await b.on_message(outra)
            outra.author.send.assert_not_awaited()
            dono = mensagem(2,66)
            await b.on_message(dono)
            dono.author.send.assert_awaited_once()
            comando, = b.tree.get_commands(guild=bot_resenha.biblioteca()[0].Object(id=1))
            resposta = AsyncMock()
            it = NS(guild_id=1,user=NS(id=2),channel_id=55,response=NS(send_message=resposta))
            await comando.callback(it,"oi")
            self.assertIn("canal",resposta.call_args.args[0])
            await comando.callback(it,"usar aqui")
            self.assertIn("selecionado",resposta.call_args.args[0])
            b.close = AsyncMock()
            it.user.id = 4
            await comando.callback(it,"desligar bot")
            b.close.assert_not_awaited()
            it.user.id = 2
            await comando.callback(it,"desligar bot")
            b.close.assert_awaited_once()
        asyncio.run(testar())
