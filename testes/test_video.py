"""Testes do fluxo de vídeo: streaming SSE, alimentador de quadros e laço contínuo."""
import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from assistente.tela import captura
from assistente.tela.controlador import ControladorTela
from assistente.tela.provedor import Provedor
from testes.test_tela import FakeEntrada, FakeOverlay, _imagem_teste


class ServidorSSE:
    """Servidor local OpenAI-compatível que responde em streaming (SSE)."""

    def __init__(self, respostas):
        self.pedidos = []
        self.respostas = list(respostas)  # texto ou (texto, atraso_em_segundos)
        self.evento_pedido = threading.Event()
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                corpo = json.loads(self.rfile.read(n))
                servidor.pedidos.append({"caminho": self.path, "cabecalho": dict(self.headers), "corpo": corpo})
                servidor.evento_pedido.set()
                item = servidor.respostas.pop(0) if servidor.respostas else '{"tipo":"fim"}'
                texto, atraso = item if isinstance(item, tuple) else (item, 0)
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                try:
                    if atraso:
                        time.sleep(atraso)
                    for i in range(0, len(texto), 7):
                        parte = texto[i:i+7]
                        linha = "data: " + json.dumps({"choices": [{"delta": {"content": parte}}]}) + "\n\n"
                        self.wfile.write(linha.encode("utf8"))
                        self.wfile.flush()
                    self.wfile.write(b"data: [DONE]\n\n")
                    self.wfile.flush()
                except Exception:
                    pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d/v1" % self.http.server_port

    def fechar(self):
        self.http.shutdown()
        self.http.server_close()


class FakeFonte:
    """Fonte de quadros controlada pelo teste. repetir=True devolve o mesmo quadro sempre."""

    def __init__(self, inicial, repetir=False):
        self.cv = threading.Condition()
        self.atual = inicial
        self.nova = True
        self.repetir = repetir
        self.fechado = False
        self.via = "fake"

    def trocar(self, arr):
        with self.cv:
            self.atual = arr
            self.nova = True
            self.cv.notify_all()

    def quadro_bgra(self, timeout_ms=5):
        with self.cv:
            if self.fechado:
                return None
            if self.nova or self.repetir:
                self.nova = False
                return self.atual
            self.cv.wait(timeout_ms/1000.0)
            if self.nova:
                self.nova = False
                return self.atual
            return None

    def fechar(self):
        with self.cv:
            self.fechado = True
            self.cv.notify_all()


def _pil_para_bgra(img):
    import numpy as np
    rgb = np.asarray(img.convert("RGB"))
    arr = np.empty((rgb.shape[0], rgb.shape[1], 4), dtype=np.uint8)
    arr[..., 0] = rgb[..., 2]
    arr[..., 1] = rgb[..., 1]
    arr[..., 2] = rgb[..., 0]
    arr[..., 3] = 255
    return arr


class TestVideo(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.limpar = patch.dict(os.environ, {}, clear=False)
        self.limpar.start()
        for nome in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY",
                     "ASSISTENTE_TELA_CHAVE", "ASSISTENTE_TELA_BASE_URL", "ASSISTENTE_TELA_MODELO"):
            os.environ.pop(nome, None)
        self.addCleanup(self.limpar.stop)
        self.overlay = FakeOverlay()
        self.entrada = FakeEntrada()
        self.falado = []
        from PIL import ImageDraw
        self.quadro_a = _pil_para_bgra(_imagem_teste(800, 600))
        img_b = _imagem_teste(800, 600)
        ImageDraw.Draw(img_b).rectangle((400, 300, 700, 500), fill=(60, 180, 90))
        self.quadro_b = _pil_para_bgra(img_b)
        img_c = _imagem_teste(800, 600)
        ImageDraw.Draw(img_c).ellipse((100, 100, 650, 520), fill=(90, 120, 220))
        self.quadro_c = _pil_para_bgra(img_c)

    def _ctrl(self, fonte, base=None, chave="k-teste", intervalo=0.05):
        prov = Provedor(self.pasta)
        if base is not None:
            prov.salvar(base, "modelo-visao", chave)
        ctrl = ControladorTela(self.pasta, provedor=prov, fonte=lambda: fonte, entrada=self.entrada,
                               overlay=self.overlay, falar=self.falado.append, usar_atalho=False,
                               intervalo_quadro=intervalo,
                               monitor=dict(indice=0, nome="teste", x=0, y=0, largura=800, altura=600, principal=True))
        ctrl.ocultar_apos = 0.05
        ctrl.ligar()
        self.addCleanup(ctrl.desligar)
        return ctrl, prov

    def _imagens_pedidos(self, srv):
        import base64
        saidas = []
        for p in srv.pedidos:
            conteudo = p["corpo"]["messages"][-1]["content"]
            url = conteudo[1]["image_url"]["url"]
            saidas.append(base64.b64decode(url.split(",", 1)[1]))
        return saidas

    def test_provedor_streaming_sse_e_parciais(self):
        srv = ServidorSSE(['{"tipo":"fim","falar":"Terminei pelo stream."}'])
        self.addCleanup(srv.fechar)
        p = Provedor(self.pasta)
        p.salvar(srv.base, "modelo-visao", "sk-stream-123")
        parciais = []
        r = p.completar("oi", b"\xff\xd8\xff\xd9", ao_texto=parciais.append)
        self.assertEqual(r["tipo"], "fim")
        self.assertEqual(r["falar"], "Terminei pelo stream.")
        self.assertGreaterEqual(len(parciais), 2)
        self.assertEqual(parciais[-1], '{"tipo":"fim","falar":"Terminei pelo stream."}')
        self.assertTrue(srv.pedidos[0]["corpo"]["stream"])
        self.assertIn("text/event-stream", srv.pedidos[0]["cabecalho"].get("Accept", ""))
        self.assertEqual(srv.pedidos[0]["cabecalho"].get("Authorization"), "Bearer sk-stream-123")

    def test_alimentador_publica_so_quando_muda(self):
        from assistente.tela.video import AlimentadorQuadros
        fonte = FakeFonte(self.quadro_a, repetir=True)
        al = AlimentadorQuadros(fonte, intervalo=0.03)
        al.iniciar()
        self.addCleanup(al.juntar)
        time.sleep(0.35)
        st = al.estatisticas()
        self.assertGreater(st["quadros_vistos"], 20)
        self.assertEqual(st["quadros_mudados"], 1)
        self.assertEqual(st["quadros_enviados"], 1)
        self.assertEqual(al.seq, 1)
        fonte.trocar(self.quadro_b)
        time.sleep(0.25)
        st = al.estatisticas()
        self.assertEqual(st["quadros_mudados"], 2)
        self.assertEqual(st["quadros_enviados"], 2)
        self.assertEqual(al.seq, 2)
        q = al.aguardar(desde_seq=1, timeout=0.2)
        self.assertEqual(q["seq"], 2)
        self.assertIsNotNone(q["jpeg"])

    def test_laco_video_so_envia_quadros_mudados_e_mede_tempos(self):
        class EntradaVideo(FakeEntrada):
            def __init__(self, fonte, quadros):
                super().__init__()
                self.fonte = fonte
                self.quadros = list(quadros)

            def clicar(self, x, y, botao="left", vezes=1):
                super().clicar(x, y, botao, vezes)
                if self.quadros:
                    self.fonte.trocar(self.quadros.pop(0))

            def digitar(self, texto):
                super().digitar(texto)
                if self.quadros:
                    self.fonte.trocar(self.quadros.pop(0))

        fonte = FakeFonte(self.quadro_a)
        self.entrada = EntradaVideo(fonte, [self.quadro_b, self.quadro_c])
        srv = ServidorSSE([
            '{"tipo":"clicar","x":500,"y":500,"descricao":"botão Salvar","falar":"Clicando"}',
            '{"tipo":"digitar","texto":"segredo-xyz","descricao":"preencheu o campo"}',
            '{"tipo":"fim","falar":"Pronto, terminei."}',
        ])
        self.addCleanup(srv.fechar)
        ctrl, _ = self._ctrl(fonte, srv.base)
        r = ctrl.perguntar("Clique em Salvar e digite")
        self.assertTrue(r["ok"])
        self.assertEqual(r["tipo"], "modelo")
        ctrl.aguardar(10)
        self.assertEqual(self.entrada.chamadas, [("clicar", 400, 300, "left", 1), ("digitar", "segredo-xyz")])
        self.assertEqual(self.falado, ["Pronto, terminei."])
        self.assertEqual(len(srv.pedidos), 3)
        imgs = self._imagens_pedidos(srv)
        self.assertNotEqual(imgs[0], imgs[1], "o segundo pedido deve levar o quadro novo (B)")
        self.assertNotEqual(imgs[1], imgs[2], "o terceiro pedido deve levar o quadro novo (C)")
        self.assertIn("mudou", srv.pedidos[1]["corpo"]["messages"][-1]["content"][0]["text"])
        m = ctrl.status()["metricas"]
        self.assertEqual(m["modo"], "video")
        self.assertEqual(m["quadros_enviados"], 3)
        self.assertEqual(m["pedidos"], 3)
        self.assertGreaterEqual(m["primeira_acao_ms"], 0)
        self.assertGreaterEqual(m["total_ms"], m["primeira_acao_ms"])
        texto = ctrl.historico_arquivo.read_text(encoding="utf8")
        self.assertNotIn("segredo-xyz", texto)

    def test_quadro_novo_durante_a_resposta_entra_no_proximo_pedido(self):
        fonte = FakeFonte(self.quadro_a)
        srv = ServidorSSE([
            ('{"tipo":"esperar","ms":30}', 0.4),
            '{"tipo":"fim","falar":"ok"}',
        ])
        self.addCleanup(srv.fechar)
        ctrl, _ = self._ctrl(fonte, srv.base, intervalo=0.04)

        def trocar_durante():
            srv.evento_pedido.wait(3)
            time.sleep(0.12)
            fonte.trocar(self.quadro_c)

        t = threading.Thread(target=trocar_durante, daemon=True)
        t.start()
        ctrl.perguntar("espere e continue")
        ctrl.aguardar(10)
        t.join(2)
        self.assertEqual(len(srv.pedidos), 2)
        imgs = self._imagens_pedidos(srv)
        self.assertNotEqual(imgs[0], imgs[1])
        self.assertIn("mudou", srv.pedidos[1]["corpo"]["messages"][-1]["content"][0]["text"])
        self.assertEqual(ctrl.status()["metricas"]["quadros_enviados"], 2)


class ServidorLento:
    """Aceita o pedido e segura a resposta até ser liberado (para testar cancelamento)."""

    def __init__(self):
        self.pedidos = 0
        self.recebido = threading.Event()
        self.liberar = threading.Event()
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                self.rfile.read(n)
                servidor.pedidos += 1
                servidor.recebido.set()
                servidor.liberar.wait(8)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.end_headers()
                    self.wfile.write(b'data: {"choices":[{"delta":{"content":"{\\"tipo\\":\\"fim\\"}"}}]}\n\ndata: [DONE]\n\n')
                    self.wfile.flush()
                except Exception:
                    pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d/v1" % self.http.server_port

    def fechar(self):
        self.liberar.set()
        self.http.shutdown()
        self.http.server_close()


class TestCancelar(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.limpar = patch.dict(os.environ, {}, clear=False)
        self.limpar.start()
        for nome in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY",
                     "ASSISTENTE_TELA_CHAVE", "ASSISTENTE_TELA_BASE_URL", "ASSISTENTE_TELA_MODELO"):
            os.environ.pop(nome, None)
        self.addCleanup(self.limpar.stop)
        self.overlay = FakeOverlay()
        self.entrada = FakeEntrada()
        self.falado = []
        self.fonte = FakeFonte(_pil_para_bgra(_imagem_teste(800, 600)))
        self.srv = ServidorLento()
        self.addCleanup(self.srv.fechar)
        prov = Provedor(self.pasta)
        prov.salvar(self.srv.base, "modelo-visao", "k-cancel")
        self.ctrl = ControladorTela(self.pasta, provedor=prov, fonte=lambda: self.fonte, entrada=self.entrada,
                                    overlay=self.overlay, falar=self.falado.append, usar_atalho=False,
                                    intervalo_quadro=0.04,
                                    monitor=dict(indice=0, nome="teste", x=0, y=0, largura=800, altura=600, principal=True))
        self.ctrl.ocultar_apos = 0.05
        self.ctrl.ligar()
        self.addCleanup(self.ctrl.desligar)

    def _perguntar_e_esperar_pedido(self):
        self.ctrl.perguntar("faça algo")
        self.assertTrue(self.srv.recebido.wait(3), "o pedido não chegou ao servidor")

    def test_parar_cancela_chamada_em_andamento_na_hora(self):
        self._perguntar_e_esperar_pedido()
        # um quadro novo fica pendente enquanto a resposta não chega
        self.fonte.trocar(_pil_para_bgra(_imagem_teste(800, 600)))
        time.sleep(0.12)
        t0 = time.monotonic()
        self.ctrl.parar("botão Parar")
        self.ctrl.aguardar(2.0)
        dt = time.monotonic() - t0
        self.assertLess(dt, 0.6, "Parar demorou %.2f s; a chamada não foi cancelada na hora" % dt)
        st = self.ctrl.status()
        self.assertEqual(st["ultima_resposta"], "Interrompido.")
        self.assertEqual(st["motivo_parada"], "botão Parar")
        self.assertTrue(st["metricas"]["cancelado"])
        self.assertFalse(st["ocupado"])
        self.assertEqual(self.srv.pedidos, 1, "nenhum pedido novo deve sair depois de Parar")
        self.assertEqual(self.entrada.chamadas, [])
        self.assertIsNone(self.ctrl.alimentador)
        time.sleep(0.2)
        self.assertEqual(self.srv.pedidos, 1)
        self.assertEqual(self.falado, ["Interrompido."])

    def test_esc_duas_vezes_cancela_chamada_em_andamento(self):
        self._perguntar_e_esperar_pedido()
        self.entrada.esc = True
        t0 = time.monotonic()
        # simula duas pressões com soltura entre elas
        self.ctrl.esc.verificar(True)
        self.ctrl.esc.verificar(False)
        self.ctrl.esc.verificar(True)
        self.ctrl.parar("Esc pressionado duas vezes")
        self.ctrl.aguardar(2.0)
        self.assertLess(time.monotonic() - t0, 0.6)
        self.assertEqual(self.ctrl.status()["ultima_resposta"], "Interrompido.")
        self.assertEqual(self.srv.pedidos, 1)

    def test_desligar_cancela_chamada_em_andamento(self):
        self._perguntar_e_esperar_pedido()
        t0 = time.monotonic()
        self.ctrl.desligar()
        self.assertLess(time.monotonic() - t0, 1.0)
        self.assertFalse(self.ctrl.ocupado)
        self.assertFalse(self.ctrl.ligado)
        self.assertEqual(self.ctrl.status()["ultima_resposta"], "Interrompido.")

class TestMonitores(unittest.TestCase):
    MONS = [dict(indice=0, nome="A", x=0, y=0, largura=1920, altura=1080, principal=True),
            dict(indice=1, nome="B", x=1920, y=0, largura=2560, altura=1440, principal=False)]

    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.limpar = patch.dict(os.environ, {}, clear=False)
        self.limpar.start()
        for nome in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY",
                     "ASSISTENTE_TELA_CHAVE", "ASSISTENTE_TELA_BASE_URL", "ASSISTENTE_TELA_MODELO"):
            os.environ.pop(nome, None)
        self.addCleanup(self.limpar.stop)
        self.overlay = FakeOverlay()
        self.entrada = FakeEntrada()
        self.entrada.pos = (2500, 500)  # dentro do monitor 1
        self.falado = []

    def _ctrl(self, fonte, base):
        prov = Provedor(self.pasta)
        prov.salvar(base, "modelo-visao", "k")
        ctrl = ControladorTela(self.pasta, provedor=prov, fonte=lambda: fonte, entrada=self.entrada,
                               overlay=self.overlay, falar=self.falado.append, usar_atalho=False,
                               intervalo_quadro=0.04)
        ctrl.ocultar_apos = 0.05
        ctrl.ligar()
        self.addCleanup(ctrl.desligar)
        return ctrl

    def test_monitor_do_ponteiro_overlay_e_coordenadas(self):
        from PIL import Image
        fonte = FakeFonte(_pil_para_bgra(_imagem_teste(800, 600)))
        srv = ServidorSSE(['{"tipo":"clicar","x":500,"y":500,"descricao":"botão"}', '{"tipo":"fim","falar":"ok"}'])
        self.addCleanup(srv.fechar)
        with patch.object(captura, "monitores", lambda: self.MONS):
            ctrl = self._ctrl(fonte, srv.base)
            ctrl.perguntar("clique no botão")
            ctrl.aguardar(10)
            self.assertEqual(self.entrada.chamadas[0][:3], ("clicar", 3200, 720))
            estados = [c for c in self.overlay.enviados if c.get("cmd") == "estado" and c.get("monitor")]
            self.assertTrue(estados)
            self.assertEqual(estados[0]["monitor"], [1920, 0, 2560, 1440])
            st = ctrl.status()
            self.assertEqual(st["monitor"], {"indice": None, "atual": 1})
            self.assertEqual(len(st["monitores"]), 2)
            # fixar o monitor principal para a próxima tarefa
            ctrl.selecionar_monitor(0)
            self.entrada.chamadas.clear()
            fonte2 = FakeFonte(_pil_para_bgra(_imagem_teste(800, 600)))
            ctrl.fonte_fn = lambda: fonte2
            srv.respostas = ['{"tipo":"clicar","x":500,"y":500,"descricao":"botão"}', '{"tipo":"fim","falar":"ok"}']
            ctrl.perguntar("clique no botão de novo")
            ctrl.aguardar(10)
            self.assertEqual(self.entrada.chamadas[0][:3], ("clicar", 960, 540))
            ultimo = [c for c in self.overlay.enviados if c.get("cmd") == "estado" and c.get("monitor")][-1]
            self.assertEqual(ultimo["monitor"], [0, 0, 1920, 1080])
            self.assertEqual(ctrl.status()["monitor"], {"indice": 0, "atual": 0})
            # ponteiro no monitor 1, mas monitor fixo 0: continua no 0
            ctrl.selecionar_monitor(None)
            with self.assertRaises(ValueError):
                ctrl.selecionar_monitor(7)

    def test_overlay_move_para_o_monitor_do_estado(self):
        import tkinter as tk
        from assistente.tela.overlay import Overlay
        raiz = tk.Tk()
        raiz.withdraw()

        def fechar():
            try:
                raiz.destroy()
            except Exception:
                pass
        self.addCleanup(fechar)
        ov = Overlay(raiz=raiz, oculto=True, monitor=dict(x=0, y=0, largura=1920, altura=1080, principal=True))
        self.assertEqual((ov.mx, ov.my, ov.w, ov.h), (0, 0, 1920, 1080))
        ov.aplicar({"cmd": "estado", "texto": "t", "monitor": [1920, 0, 2560, 1440],
                    "marcar": {"x": 100, "y": 120, "rotulo": "alvo"}, "aprovacao": None})
        self.assertEqual((ov.mx, ov.my, ov.w, ov.h), (1920, 0, 2560, 1440))
        self.assertEqual(ov.raiz.geometry(), "2560x1440+1920+0")
        xbarra = 1920 + (2560-640)//2
        self.assertEqual(ov.barra.geometry(), "640x62+%d+%d" % (xbarra, 18))
        self.assertGreater(len(ov.quadro.find_withtag("marca")), 0)

    def test_estudio_escolhe_monitor(self):
        from assistente.estudio.servico import Estudio
        est = Estudio(self.pasta)
        self.addCleanup(est.encerrar)
        ctrl = ControladorTela(self.pasta, provedor=Provedor(self.pasta), capturar=lambda: _imagem_teste(),
                               entrada=self.entrada, overlay=FakeOverlay(), falar=self.falado.append,
                               usar_atalho=False)
        ctrl.ligar()
        self.addCleanup(ctrl.desligar)
        criado = {}

        def falso(pasta, **kw):
            criado.update(kw)
            return ctrl
        with patch("assistente.tela.controlador.ControladorTela", falso), \
                patch.object(captura, "monitores", lambda: self.MONS):
            st = est.api({"op": "tela_ligar"})
            self.assertTrue(criado.get("pill"), "o Estúdio deve ligar o modo pill")
            self.assertEqual(len(st["monitores"]), 2)
            st = est.api({"op": "tela_monitor", "indice": 1})
            self.assertEqual(ctrl.monitor_indice, 1)
            self.assertEqual(st["monitor"]["indice"], 1)
            st = est.api({"op": "tela_monitor", "indice": None})
            self.assertIsNone(ctrl.monitor_indice)
            self.assertIsNone(st["monitor"]["indice"])
            with self.assertRaises(ValueError):
                est.api({"op": "tela_monitor", "indice": 5})

class TestFonteParada(unittest.TestCase):
    def _fonte(self, gpu_aberta):
        from assistente.tela.captura import FonteTela
        f = FonteTela(largura_alvo=320)
        f.capturador = type("Cap", (), {
            "_gpu": object() if gpu_aberta else None,
            "erro_gpu": "",
            "quadro_bgra": lambda self, timeout_ms=5: None,
            "_gdi": lambda self: __import__("PIL.Image", fromlist=["Image"]).new("RGB", (100, 50), (10, 20, 30)),
        })()
        return f

    def test_tela_parada_com_gpu_aberta_nao_cai_para_gdi(self):
        f = self._fonte(True)
        for _ in range(5):
            self.assertIsNone(f.quadro_bgra())
        self.assertEqual(f.via, "gpu")
        self.assertEqual(f.erro, "")

    def test_gpu_indisponivel_usa_gdi(self):
        f = self._fonte(False)
        arr = f.quadro_bgra()
        self.assertEqual(arr.shape, (50, 100, 4))
        self.assertEqual(f.via, "gdi")

class TestPill(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.overlay = FakeOverlay()
        self.entrada = FakeEntrada()
        self.falado = []

    def test_status_estado_e_atalho_abrem_o_pill_sem_barra_tk(self):
        import ctypes
        ctrl = ControladorTela(self.pasta, provedor=Provedor(self.pasta), capturar=lambda: _imagem_teste(),
                               entrada=self.entrada, overlay=self.overlay, falar=self.falado.append,
                               usar_atalho=True, pill=True)
        ctrl.ocultar_apos = 0.05
        ctrl.ligar()
        self.addCleanup(ctrl.desligar)
        st = ctrl.status()
        self.assertEqual(st["pill_pedido"], 0)
        self.assertEqual(st["estado"], "")
        ctrl._estado_overlay("Olhando a tela… (1/12)")
        self.assertEqual(ctrl.status()["estado"], "Olhando a tela… (1/12)")
        cmd = self.overlay.ultimo_estado()
        self.assertTrue(cmd.get("pill"))
        self.assertEqual(cmd.get("texto"), "")
        ctypes.windll.user32.PostThreadMessageW(ctrl.atalho.tid, 0x0312, ctrl.atalho.id, 0)
        fim = time.monotonic() + 2
        while time.monotonic() < fim and ctrl.status()["pill_pedido"] < 1:
            time.sleep(0.02)
        self.assertEqual(ctrl.status()["pill_pedido"], 1)
        self.assertFalse(ctrl._barra_aberta)
        self.assertIsNone(ctrl._barra_proc)

    def test_overlay_modo_pill_esconde_a_barra_e_mantem_a_marca(self):
        import tkinter as tk
        from assistente.tela.overlay import Overlay
        raiz = tk.Tk()
        raiz.withdraw()

        def fechar():
            try:
                raiz.destroy()
            except Exception:
                pass
        self.addCleanup(fechar)
        ov = Overlay(raiz=raiz, oculto=False)
        ov.aplicar({"cmd": "estado", "texto": "", "pill": True,
                    "marcar": {"x": 30, "y": 40, "rotulo": "alvo"}, "aprovacao": None})
        raiz.update()
        self.assertTrue(ov.modo_pill)
        self.assertFalse(ov.barra.winfo_ismapped())
        self.assertGreater(len(ov.quadro.find_withtag("marca")), 0)
        ov.aplicar({"cmd": "ocultar"})
        raiz.update()
        self.assertFalse(ov.barra.winfo_ismapped())
        self.assertEqual(len(ov.quadro.find_withtag("marca")), 0)
