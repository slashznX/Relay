"""Uma sessão temporária para um telefone."""
import asyncio
from concurrent.futures import Future
from dataclasses import dataclass, field
import ipaddress
from pathlib import Path
from queue import Queue
import secrets
import socket
from threading import Thread
from time import monotonic

from aiohttp import web
from .certificado import criar

WEB = Path(__file__).with_name("web")
PAGINAS = {"/": ("index.html", "text/html"), "/app.js": ("app.js", "text/javascript"),
           "/app.css": ("app.css", "text/css")}
HEADERS = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
           "Referrer-Policy": "no-referrer",
           "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"}


def enderecos():
    redes = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]
    ips = {r[4][0] for r in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)}
    return sorted(ip for ip in ips if any(ipaddress.ip_address(ip) in rede for rede in redes))


@dataclass
class Pedido:
    texto: str
    validade: float = field(default_factory=lambda: monotonic() + 50)
    resposta: Future = field(default_factory=Future)

    def valido(self):
        return not self.resposta.done() and monotonic() < self.validade


def erro(motivo, status=400):
    return web.json_response({"erro": motivo}, status=status, headers=HEADERS)


class Servidor:
    def __init__(self):
        self.pedidos = Queue(maxsize=1)
        self.codigo = f"{secrets.randbelow(10**10):010}"
        self.token = ""
        self.estado = "Preparando"
        self.tentativas = 0
        self.pendente = None
        self.pronto = Future()
        self.loop = self.fim = self.thread = None

    def iniciar(self, ip):
        if ip != "127.0.0.1" and ip not in enderecos():
            raise ValueError("Selecione um endereço privado deste PC.")
        if self.thread:
            raise ValueError("Crie outra sessão para reiniciar.")
        self.thread = Thread(target=self._rodar, args=(ip,), daemon=True, name="painel-local")
        self.thread.start()
        try:
            return self.pronto.result(timeout=6)
        except Exception:
            self.fechar()
            raise

    def _rodar(self, ip):
        try:
            asyncio.run(self._servir(ip))
        except Exception as exc:
            if not self.pronto.done():
                self.pronto.set_exception(exc)
        finally:
            self.estado = "Encerrado"
            self.token = self.codigo = ""

    async def _servir(self, ip):
        self.loop = asyncio.get_running_loop()
        self.fim = asyncio.Event()
        tls, self.digital = criar(ip)
        app = web.Application(client_max_size=8192)
        app.router.add_route("*", "/{rota:.*}", self._receber)
        runner = web.AppRunner(app, access_log=None, shutdown_timeout=0.3,
                               handler_cancellation=True, auto_decompress=False)
        await runner.setup()
        try:
            await web.TCPSite(runner, ip, 0, ssl_context=tls).start()
            self.host = f"{ip}:{runner.addresses[0][1]}"
            self.url = "https://" + self.host
            self.estado = "Aguardando código"
            self.limite = monotonic() + 180
            if self.pronto.cancelled():
                return
            self.pronto.set_result(self.url)
            while not self.fim.is_set() and monotonic() < self.limite:
                try:
                    await asyncio.wait_for(self.fim.wait(), 0.5)
                except TimeoutError:
                    pass
        finally:
            if self.pendente:
                self.pendente.resposta.cancel()
            await runner.cleanup()
            # Permite ao Windows finalizar o encerramento dos transportes TLS.
            await asyncio.sleep(0.25)

    def fechar(self):
        self.pronto.cancel()
        if self.loop and self.fim and not self.loop.is_closed():
            try:
                self.loop.call_soon_threadsafe(self.fim.set)
            except RuntimeError:
                pass
        if self.thread:
            self.thread.join(timeout=2)

    async def _receber(self, req):
        if req.host != self.host or req.query_string or self.fim.is_set() or monotonic() >= self.limite:
            return erro("Sessão indisponível.", 403)
        if req.method == "GET" and req.path in PAGINAS:
            nome, tipo = PAGINAS[req.path]
            return web.Response(body=(WEB / nome).read_bytes(), content_type=tipo,
                                charset="utf-8", headers=HEADERS)
        if (req.method != "POST" or req.path not in ("/parear", "/pedido", "/sair")
                or req.headers.get("Origin") != self.url or req.content_type != "application/json"
                or req.headers.get("Content-Encoding")):
            return erro("Origem ou formato recusado.", 403)
        try:
            dados = await asyncio.wait_for(req.json(), 4)
        except (TimeoutError, ValueError, LookupError, web.HTTPRequestEntityTooLarge):
            return erro("Pedido inválido.")
        if not isinstance(dados, dict) or self.fim.is_set() or monotonic() >= self.limite:
            return erro("Pedido indisponível.")
        if req.path == "/parear":
            if not self.codigo or self.tentativas >= 5:
                return erro("Inicie uma nova sessão no PC.", 403)
            self.tentativas += 1
            if not secrets.compare_digest(str(dados.get("codigo", "")).encode(), self.codigo.encode()):
                if self.tentativas >= 5:
                    self.fim.set()
                return erro("Código incorreto.", 403)
            self.codigo = ""
            self.token = secrets.token_urlsafe(32)
            self.limite = monotonic() + 1800
            self.estado = "Pareado"
            return web.json_response({"token": self.token}, headers=HEADERS)
        auth = req.headers.get("Authorization", "")
        if not self.token or not secrets.compare_digest(auth.encode(), ("Bearer " + self.token).encode()):
            return erro("Sessão inválida. Pareie novamente.", 401)
        if req.path == "/sair":
            self.token = ""
            self.fim.set()
            return web.json_response({}, headers=HEADERS)
        texto = dados.get("texto")
        if not isinstance(texto, str) or not texto.isprintable() or not 1 <= len(texto.strip()) <= 1000:
            return erro("Use uma linha com até 1000 caracteres.")
        if self.pendente or self.pedidos.full():
            return erro("Aguarde o pedido anterior.", 409)
        pedido = Pedido(texto.strip())
        self.pendente = pedido
        self.pedidos.put_nowait(pedido)
        try:
            resposta = await asyncio.wait_for(asyncio.wrap_future(pedido.resposta), 50)
            return web.json_response({"resposta": resposta}, headers=HEADERS)
        except TimeoutError:
            return erro("Prazo esgotado. Confira o PC antes de repetir.", 408)
        finally:
            pedido.resposta.cancel()
            self.pendente = None
