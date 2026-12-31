import asyncio
import tempfile
import unittest
from pathlib import Path

from aiohttp import ClientSession, Fingerprint

from assistente.celular.painel import permitido, devolver
from assistente.celular.servidor import Servidor
from assistente.central import Central


class TestCelular(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.s = Servidor()
        self.url = await asyncio.to_thread(self.s.iniciar, "127.0.0.1")
        self.addCleanup(self.s.fechar)
        self.tls = Fingerprint(bytes.fromhex(self.s.digital.replace(":", "")))
        self.http = ClientSession()
        self.addAsyncCleanup(self.encerrar_cliente)
        self.headers = {"Origin": self.url}

    async def encerrar_cliente(self):
        await self.http.close()
        await asyncio.sleep(0.25)

    async def post(self, rota, dados, status=200):
        async with self.http.post(self.url + rota, json=dados, headers=self.headers,
                                  ssl=self.tls) as resp:
            self.assertEqual(resp.status, status)
            return await resp.json()

    async def test_fluxo(self):
        for caminho in ("/", "/app.js", "/app.css"):
            async with self.http.get(self.url + caminho, ssl=self.tls) as resp:
                self.assertEqual(resp.status, 200)
                self.assertEqual(resp.headers["Cache-Control"], "no-store")
                self.assertNotIn(self.s.codigo, await resp.text())
        codigo = self.s.codigo
        await self.post("/pedido", {"texto": "/agenda listar"}, 401)
        await self.post("/parear", {"codigo": "errado"}, 403)
        self.headers["Origin"] = "https://invalido.local"
        await self.post("/parear", {"codigo": codigo}, 403)
        self.headers["Origin"] = self.url
        dados = await self.post("/parear", {"codigo": codigo})
        await self.post("/parear", {"codigo": codigo}, 403)
        self.headers["Authorization"] = "Bearer " + dados["token"]
        await self.post("/pedido", {"texto": "teste\n/pc confirmar"}, 400)
        resposta = asyncio.create_task(self.post("/pedido", {"texto": "crie uma tarefa Ler"}))
        pedido = await asyncio.to_thread(self.s.pedidos.get, True, 3)
        self.assertTrue(permitido(pedido.texto))
        await self.post("/pedido", {"texto": "teste"}, 409)
        with tempfile.TemporaryDirectory() as pasta:
            c = Central(Path(pasta))
            devolver(pedido, c.responder(pedido.texto))
            self.assertIn("Agendado", (await resposta)["resposta"])
            self.assertIn("Ler", c.responder("minhas tarefas"))
        await self.post("/sair", {})
        await asyncio.to_thread(self.s.thread.join, 3)
        self.assertFalse(self.s.thread.is_alive())
        self.assertFalse(self.s.token)

    async def test_expiracao(self):
        for _ in range(5):
            await self.post("/parear", {"codigo": "x"}, 403)
        await asyncio.to_thread(self.s.thread.join, 3)
        self.assertFalse(self.s.thread.is_alive())


class TestEscopo(unittest.TestCase):
    def test_limites(self):
        for texto in ("/pc confirmar", "/acao confirmar", "/discord confirmar",
                      "/agenda apagar 1", "/rede ligar", "/whatsapp listar", "/confirmar",
                      "abra o site noticias", "/rotina confirmar", "/esquecer teste"):
            self.assertFalse(permitido(texto), texto)
        for texto in ("minhas tarefas", "próxima música", "/diario hoje", "abra a calculadora"):
            self.assertTrue(permitido(texto), texto)

