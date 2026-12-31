import json
import os
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import patch

from assistente.tela import captura, comandos, entrada, seguranca
from assistente.tela.controlador import Aprovacao, ControladorTela
from assistente.tela.overlay import Overlay
from assistente.tela.provedor import Provedor, endpoint, validar_endereco


class TestCaptura(unittest.TestCase):
    def test_captura_real_da_tela(self):
        m = captura.medir_captura()
        self.assertGreaterEqual(m["tamanho"][0], 640)
        self.assertGreaterEqual(m["tamanho"][1], 480)
        self.assertGreater(m["variacao"], 5, "a tela capturada parece vazia")
        self.assertGreater(m["jpeg_bytes"], 1000)
        self.assertLessEqual(m["envio"][0], captura.LARGURA_ENVIO)
        self.assertLess(m["tempo_ms"], 5000)

    def test_grade_e_pixel(self):
        w, h = 1920, 1080
        self.assertEqual(captura.pixel(0, 0, w, h), (0, 0))
        self.assertEqual(captura.pixel(1000, 1000, w, h), (w-1, h-1))
        self.assertEqual(captura.pixel(500, 500, w, h), (960, 540))
        self.assertEqual(captura.normalizar(960, 540, w, h), (500, 500))


class TestEntradaReal(unittest.TestCase):
    """Move o mouse e digita de verdade, só dentro de uma janela Tk temporária."""

    def setUp(self):
        import tkinter as tk
        captura.preparar_dpi()
        if captura.sessao_bloqueada():
            self.skipTest("Sessão do Windows bloqueada: a entrada real só chega à tela de bloqueio. Desbloqueie o PC e repita.")
        self.tk = tk
        self.original = entrada.posicao()
        self.raiz = tk.Tk()
        self.raiz.title("Teste real de entrada")
        self.raiz.geometry("440x320+80+80")
        self.raiz.attributes("-topmost", True)
        self.clicado = []
        self.campo = tk.Entry(self.raiz, width=30)
        self.campo.place(x=20, y=20, width=240, height=28)
        self.botao = tk.Button(self.raiz, text="Confirmar", command=lambda: self.clicado.append(True))
        self.botao.place(x=20, y=60, width=120, height=32)
        self.texto = tk.Text(self.raiz, width=40, height=8)
        self.texto.place(x=20, y=110, width=400, height=180)
        self.texto.insert("1.0", "\n".join("linha %d" % i for i in range(1, 80)))
        self.raiz.update()
        self.raiz.lift()
        self.raiz.focus_force()
        self.raiz.update()
        time.sleep(0.35)
        self.raiz.update()

    def tearDown(self):
        try:
            self.raiz.destroy()
        except Exception:
            pass
        try:
            entrada.mover(*self.original)
        except Exception:
            pass

    def _centro(self, widget):
        return widget.winfo_rootx() + widget.winfo_width()//2, widget.winfo_rooty() + widget.winfo_height()//2

    def test_clicar_digitar_atalho_e_rolar(self):
        # clique real em um botão Tk
        x, y = self._centro(self.botao)
        entrada.clicar(x, y)
        for _ in range(30):
            self.raiz.update()
            if self.clicado:
                break
            time.sleep(0.03)
        self.assertEqual(self.clicado, [True], "o clique real não chegou ao botão")

        # digitação real com acento
        x, y = self._centro(self.campo)
        entrada.clicar(x, y)
        self.raiz.update()
        time.sleep(0.15)
        entrada.digitar("Olá ação 123")
        self.raiz.update()
        time.sleep(0.15)
        self.assertEqual(self.campo.get(), "Olá ação 123")

        # atalho real ctrl+a seguido de nova digitação
        entrada.tecla("ctrl+a")
        time.sleep(0.08)
        entrada.digitar("ok")
        self.raiz.update()
        time.sleep(0.1)
        self.assertEqual(self.campo.get(), "ok")

        # rolagem real sob o ponteiro
        self.texto.focus_force()
        self.raiz.update()
        x, y = self._centro(self.texto)
        antes = self.texto.yview()[0]
        entrada.rolar(x, y, 3)
        for _ in range(20):
            self.raiz.update()
            time.sleep(0.03)
        depois = self.texto.yview()[0]
        self.assertGreater(depois, antes, "a rolagem real não moveu o texto")


class TestSeguranca(unittest.TestCase):
    def test_classificacao_do_modelo(self):
        perigoso = seguranca.classificar(dict(tipo="clicar", x=500, y=500, descricao="clicou no botão Comprar"), modelo=True)
        self.assertTrue(perigoso["aprovar"])
        self.assertEqual(perigoso["categoria"], "pagar")
        for descricao, categoria in [("apagar arquivo", "apagar"), ("instalar programa", "instalar"),
                                     ("enviar mensagem", "enviar"), ("executar comando no terminal", "executar")]:
            r = seguranca.classificar(dict(tipo="clicar", x=100, y=100, descricao=descricao), modelo=True)
            self.assertTrue(r["aprovar"], descricao)
            self.assertEqual(r["categoria"], categoria)
        r = seguranca.classificar(dict(tipo="tecla", tecla="ctrl+a", descricao="selecionar tudo"), modelo=True)
        self.assertFalse(r["aprovar"])
        r = seguranca.classificar(dict(tipo="clicar", x=100, y=100, descricao="botão Salvar"), modelo=True)
        self.assertFalse(r["aprovar"])
        r = seguranca.classificar(dict(tipo="digitar", texto="oi", risco="instalar"), modelo=True)
        self.assertTrue(r["aprovar"])
        self.assertIn("instalar", r["motivo"])

    def test_atalhos_risco_e_local(self):
        for combo in ("alt+f4", "ctrl+w", "ctrl+q", "win+d"):
            self.assertTrue(seguranca.classificar(dict(tipo="tecla", tecla=combo), modelo=False)["aprovar"], combo)
        self.assertFalse(seguranca.classificar(dict(tipo="tecla", tecla="enter"), modelo=False)["aprovar"])
        self.assertFalse(seguranca.classificar(dict(tipo="digitar", texto="comprar leite"), modelo=False)["aprovar"])
        self.assertFalse(seguranca.classificar(dict(tipo="rolar", dy=3), modelo=False)["aprovar"])

    def test_validacao(self):
        for acao in [dict(tipo="voar"), dict(tipo="clicar", x=2000, y=0), dict(tipo="clicar", x="a", y=0),
                     dict(tipo="digitar", texto=""), dict(tipo="rolar", dy=0), dict(tipo="tecla", tecla="xyz"),
                     dict(tipo="esperar", ms=99999), dict(tipo="clicar", x=1, y=1, vezes=9)]:
            with self.assertRaises(ValueError):
                seguranca.normalizar(acao)
        n = seguranca.normalizar(dict(tipo="click", x=500, y=250, botao="right", vezes=2))
        self.assertEqual(n["tipo"], "clicar")
        self.assertEqual(n["vezes"], 2)

    def test_historico_nao_guarda_texto_digitado(self):
        resumo = seguranca.resumo_historico(dict(tipo="digitar", texto="minha senha secreta", descricao="digitou a senha"))
        self.assertNotIn("minha senha", resumo)
        self.assertIn("19 caracteres", resumo)
        desc = seguranca.descrever(dict(tipo="clicar", x=500, y=500, descricao="botão Salvar"))
        self.assertIn("botão Salvar", desc)


class _ServidorModelo:
    def __init__(self, respostas, status=200, cabecalho=None):
        self.pedidos = []
        self.respostas = list(respostas)
        self.status = status
        self.cabecalho = cabecalho or {}
        servidor = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_POST(self):
                n = int(self.headers.get("Content-Length", 0))
                corpo = json.loads(self.rfile.read(n))
                servidor.pedidos.append(dict(caminho=self.path, cabecalho=dict(self.headers), corpo=corpo))
                if servidor.status != 200:
                    dados = json.dumps({"erro": "chave sk-teste-123 inválida"}).encode()
                    self.send_response(servidor.status)
                    for k, v in servidor.cabecalho.items():
                        self.send_header(k, v)
                    self.send_header("Content-Length", str(len(dados)))
                    self.end_headers()
                    self.wfile.write(dados)
                    return
                resposta = servidor.respostas.pop(0) if servidor.respostas else {"falar": "fim", "tipo": "fim"}
                conteudo = resposta if isinstance(resposta, str) else json.dumps(resposta, ensure_ascii=False)
                dados = json.dumps({"choices": [{"message": {"role": "assistant", "content": conteudo}}]}).encode()
                self.send_response(200)
                for k, v in servidor.cabecalho.items():
                    self.send_header(k, v)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(dados)))
                self.end_headers()
                self.wfile.write(dados)

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d/v1" % self.http.server_port

    def fechar(self):
        self.http.shutdown()
        self.http.server_close()


class TestProvedor(unittest.TestCase):
    def setUp(self):
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.limpar = patch.dict(os.environ, {}, clear=False)
        self.limpar.start()
        for nome in ("OPENAI_API_KEY", "OPENROUTER_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY",
                     "ASSISTENTE_TELA_CHAVE", "ASSISTENTE_TELA_BASE_URL", "ASSISTENTE_TELA_MODELO"):
            os.environ.pop(nome, None)

    def tearDown(self):
        self.limpar.stop()

    def test_sem_chave_avisa_claramente(self):
        p = Provedor(self.pasta)
        st = p.status()
        self.assertFalse(st["configurado"])
        self.assertIn("modelo local", st["aviso"])
        with self.assertRaises(ValueError) as e:
            p.completar("oi", b"\xff\xd8\xff\xd9")
        self.assertIn("modelo local", str(e.exception))

    def test_enderecos(self):
        self.assertEqual(validar_endereco("https://api.openai.com/v1/"), "https://api.openai.com/v1")
        self.assertEqual(endpoint("http://127.0.0.1:11434/v1"), "http://127.0.0.1:11434/v1/chat/completions")
        for ruim in ("http://example.com/v1", "https://user:pass@example.com/v1", "https://example.com/v1?x=1",
                     "https://example.com/v1#a", "ftp://example.com", ""):
            with self.assertRaises(ValueError):
                validar_endereco(ruim)

    def test_salva_chave_com_dpapi_e_conversa_com_servidor_local(self):
        srv = _ServidorModelo(['```json\n{"tipo":"clicar","x":500,"y":250,"descricao":"botão Salvar","falar":"cliquei"}\n```'])
        self.addCleanup(srv.fechar)
        p = Provedor(self.pasta)
        st = p.salvar(srv.base, "modelo-visao", "sk-teste-123")
        self.assertTrue(st["configurado"])
        self.assertTrue(st["chave_presente"])
        bruto = p.arquivo.read_text(encoding="utf8")
        self.assertNotIn("sk-teste-123", bruto)
        self.assertIn("chave_dpapi", bruto)
        self.assertIn("modelo-visao", bruto)
        self.assertEqual(p.config()["chave"], "sk-teste-123")
        jpeg, _ = captura.para_modelo(captura.capturar(), 320)
        acao = p.completar("clique em Salvar", jpeg, historico=[{"role": "assistant", "content": "{}"}])
        self.assertEqual(acao["tipo"], "clicar")
        self.assertEqual(acao["x"], 500)
        pedido = srv.pedidos[0]
        self.assertEqual(pedido["caminho"], "/v1/chat/completions")
        self.assertEqual(pedido["cabecalho"].get("Authorization"), "Bearer sk-teste-123")
        self.assertEqual(pedido["corpo"]["model"], "modelo-visao")
        conteudo = pedido["corpo"]["messages"][-1]["content"]
        self.assertTrue(conteudo[1]["image_url"]["url"].startswith("data:image/jpeg;base64,"))
        self.assertIn("clique em Salvar", conteudo[0]["text"])

    def test_erro_http_nao_expoe_chave(self):
        srv = _ServidorModelo([], status=401)
        self.addCleanup(srv.fechar)
        p = Provedor(self.pasta)
        p.salvar(srv.base, "m", "sk-teste-123")
        with self.assertRaises(ValueError) as e:
            p.completar("oi", b"\xff\xd8\xff\xd9")
        self.assertIn("401", str(e.exception))
        self.assertNotIn("sk-teste-123", str(e.exception))

    def test_redirecionamento_recusado(self):
        srv = _ServidorModelo([], status=302, cabecalho={"Location": "https://example.org/x"})
        self.addCleanup(srv.fechar)
        p = Provedor(self.pasta)
        p.salvar(srv.base, "m", "sk-teste-123")
        with self.assertRaises(ValueError) as e:
            p.completar("oi", b"\xff\xd8\xff\xd9")
        self.assertIn("302", str(e.exception))

    def test_sem_chave_mas_local(self):
        srv = _ServidorModelo(["{\"tipo\": \"fim\"}"])
        self.addCleanup(srv.fechar)
        p = Provedor(self.pasta)
        st = p.salvar(srv.base, "qwen-vl")
        self.assertTrue(st["configurado"])
        self.assertFalse(st["chave_presente"])

    def test_resposta_invalida(self):
        srv = _ServidorModelo(["não é json", "{\"tipo\": \"fim\"}"])
        self.addCleanup(srv.fechar)
        p = Provedor(self.pasta)
        p.salvar(srv.base, "m", "k-123")
        with self.assertRaises(ValueError):
            p.completar("oi", b"\xff\xd8\xff\xd9")
        self.assertEqual(p.completar("oi", b"\xff\xd8\xff\xd9")["tipo"], "fim")


class FakeOverlay:
    def __init__(self):
        self.enviados = []
        self.iniciado = False
        self.fechado = False

    def iniciar(self):
        self.iniciado = True

    def enviar(self, cmd):
        self.enviados.append(cmd)
        return True

    def fechar(self):
        self.fechado = True

    def ultimo_estado(self):
        for c in reversed(self.enviados):
            if c.get("cmd") == "estado":
                return c
        return None


class FakeEntrada:
    def __init__(self):
        self.chamadas = []
        self.pos = (100, 100)
        self.esc = False

    def posicao(self):
        return self.pos

    def clicar(self, x, y, botao="left", vezes=1):
        self.chamadas.append(("clicar", x, y, botao, vezes))

    def digitar(self, texto):
        self.chamadas.append(("digitar", texto))

    def tecla(self, combo):
        self.chamadas.append(("tecla", combo))

    def rolar(self, x, y, dy):
        self.chamadas.append(("rolar", x, y, dy))

    def arrastar(self, x1, y1, x2, y2):
        self.chamadas.append(("arrastar", x1, y1, x2, y2))

    def mover(self, x, y):
        self.pos = (x, y)

    def esc_pressionado(self):
        return self.esc


def _imagem_teste(w=800, h=600):
    from PIL import Image, ImageDraw
    img = Image.new("RGB", (w, h), (40, 44, 52))
    d = ImageDraw.Draw(img)
    d.rectangle((50, 50, 300, 150), fill=(217, 119, 87))
    d.text((80, 90), "Tela de teste", fill=(255, 255, 255))
    return img


class _BaseControlador(unittest.TestCase):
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
        self.imagem = _imagem_teste()

    def criar(self, srv=None, chave="k-teste", usar_atalho=False, barra=None):
        prov = Provedor(self.pasta)
        if srv is not None:
            prov.salvar(srv.base, "modelo-visao", chave)
        ctrl = ControladorTela(self.pasta, provedor=prov, capturar=lambda: self.imagem, entrada=self.entrada,
                               overlay=self.overlay, falar=self.falado.append, usar_atalho=usar_atalho, barra=barra)
        ctrl.ocultar_apos = 0.05
        ctrl.ligar()
        self.addCleanup(ctrl.desligar)
        return ctrl, prov

    def wait_pendente(self, ctrl, timeout=3.0):
        fim = time.monotonic() + timeout
        while time.monotonic() < fim:
            p = ctrl.status()["pendente"]
            if p:
                return p
            time.sleep(0.02)
        self.fail("a aprovação não apareceu")


class TestQwenSobDemanda(_BaseControlador):
    def preparar(self):
        os.environ["ESTUDIO_QWEN"] = "1"
        ctrl = ControladorTela(self.pasta, capturar=lambda: self.imagem, entrada=self.entrada,
                               overlay=self.overlay, falar=self.falado.append, usar_atalho=False)
        ctrl.provedor.salvar("http://127.0.0.1:8080/v1", "qwen4")
        ctrl.ligado = True  # no global hooks or screen capture
        ctrl.ocultar_apos = None
        self.addCleanup(ctrl.desligar)
        return ctrl

    def test_apenas_tarefa_de_modelo_aguarda(self):
        c = self.preparar()
        with patch("urllib.request.urlopen", side_effect=AssertionError("consulta ociosa")), \
             patch.object(c, "_trabalho_local", return_value="local"), \
             patch.object(c, "_trabalho_modelo", return_value="resposta") as tarefa:
            self.assertTrue(c.provedor.status()["configurado"])
            self.assertIsNone(c.qwen_pedido)
            c.perguntar("rolar para baixo 2")
            c.aguardar()
            self.assertIsNone(c.qwen_pedido)
            c.perguntar("descreva o que você vê")
            pedido = c.qwen_pedido
            self.assertTrue(pedido)
            c.responder_qwen("antigo", "")
            tarefa.assert_not_called()
            c.responder_qwen(pedido, "")
            c.aguardar()
            tarefa.assert_called_once()
            self.assertIsNone(c.qwen_pedido)

    def test_erro_e_cancelamento_na_carga(self):
        c = self.preparar()
        with patch.object(c, "_trabalho_modelo") as tarefa:
            c.perguntar("descreva o que você vê")
            c.responder_qwen(c.qwen_pedido, "Modelo Qwen4 não encontrado")
            c.aguardar()
            self.assertIn("não encontrado", c._ultima_resposta)
            c.perguntar("descreva o que você vê")
            c.parar("teste")
            c.aguardar()
            self.assertIsNone(c.qwen_pedido)
            tarefa.assert_not_called()

    def test_estudio_responde_pelo_canal_de_status(self):
        from assistente.estudio.servico import Estudio
        c = self.preparar()
        est = Estudio(self.pasta)
        self.addCleanup(est.encerrar)
        est.tela = c
        with patch.object(c, "_trabalho_modelo", return_value="feito") as tarefa, \
             patch("assistente.tela.voz.resumo", return_value={}), \
             patch.object(c, "_status_voz_treinada", return_value=(False, "")):
            st = est.api({"op": "tela_perguntar", "texto": "descreva a janela atual"})
            self.assertTrue(st["qwen_pedido"])
            tarefa.assert_not_called()
            est.api({"op": "tela_inicio", "qwen_pedido": st["qwen_pedido"], "qwen_erro": None})
            c.aguardar()
            tarefa.assert_called_once()
            self.assertIsNone(est.api({"op": "tela_inicio"})["qwen_pedido"])

    def test_outros_provedores_independentes(self):
        from assistente.tela.provedor import qwen_gerenciado
        os.environ["ESTUDIO_QWEN"] = "1"
        self.assertTrue(qwen_gerenciado("http://localhost:8080/v1/"))
        self.assertFalse(qwen_gerenciado("http://127.0.0.1:11434/v1"))
        self.assertFalse(qwen_gerenciado("https://example.org/v1"))
        os.environ.pop("ESTUDIO_QWEN")
        self.assertFalse(qwen_gerenciado("http://localhost:8080/v1"))


class TestEscDuploEAprovacao(unittest.TestCase):
    def test_esc_duas_vezes(self):
        e = entrada.EscDuplo(janela=1.0)
        self.assertFalse(e.alimentar(0.0))
        self.assertTrue(e.alimentar(0.4))
        self.assertFalse(e.alimentar(2.0))
        self.assertFalse(e.alimentar(3.5))
        e = entrada.EscDuplo(janela=1.0)
        self.assertFalse(e.verificar(True, 0.0))
        self.assertFalse(e.verificar(True, 0.2))
        self.assertFalse(e.verificar(False, 0.3))
        self.assertTrue(e.verificar(True, 0.5))
        self.assertFalse(e.verificar(False, 0.6))
        self.assertFalse(e.verificar(True, 2.0))

    def test_aprovacao_prazo_e_resposta_unica(self):
        a = Aprovacao()
        pid = a.preparar("apagar arquivo", "apagar", timeout=0.15)
        self.assertEqual(a.pendente()["id"], pid)
        self.assertFalse(a.responder("outro", True))
        self.assertTrue(a.responder(pid, False))
        self.assertFalse(a.responder(pid, True))
        self.assertEqual(a.aguardar(pid, threading.Event()), "recusado")
        pid = a.preparar("pagar", "pagar", timeout=0.12)
        self.assertEqual(a.aguardar(pid, threading.Event()), "expirou")
        self.assertIsNone(a.pendente())
        pid = a.preparar("instalar", "instalar", timeout=5)
        ev = threading.Event()
        ev.set()
        self.assertEqual(a.aguardar(pid, ev), "parado")
        self.assertIsNone(a.pendente())

    def test_comandos_locais(self):
        self.assertEqual(comandos.interpretar("rolar para baixo")["dy"], 3)
        self.assertEqual(comandos.interpretar("rolar para cima 2")["dy"], -2)
        self.assertEqual(comandos.interpretar("desça 4")["dy"], 4)
        self.assertEqual(comandos.interpretar("subir 5")["dy"], -5)
        self.assertEqual(comandos.interpretar("clique direito")["botao"], "right")
        self.assertEqual(comandos.interpretar("clique duplo")["vezes"], 2)
        self.assertEqual(comandos.interpretar("digitar Olá mundo")["texto"], "Olá mundo")
        self.assertEqual(comandos.interpretar('digitar "teste"')["texto"], "teste")
        self.assertEqual(comandos.interpretar("tecla ctrl+a")["tecla"], "ctrl+a")
        self.assertEqual(comandos.interpretar("etiqueta Olhe aqui")["texto"], "Olhe aqui")
        self.assertEqual(comandos.interpretar("parar")["tipo"], "parar")
        for frase in ("abra a calculadora", "rolar", "clique no botão azul", "digitar"):
            self.assertIsNone(comandos.interpretar(frase), frase)


class TestOverlay(unittest.TestCase):
    def test_overlay_oculto_desenha_e_emite_eventos(self):
        import tkinter as tk
        raiz = tk.Tk()
        raiz.withdraw()
        self.addCleanup(raiz.destroy)
        ov = Overlay(raiz=raiz, oculto=True)
        ov.aplicar({"cmd": "estado", "texto": "Olhando a tela…", "marcar": {"x": 120, "y": 140, "rotulo": "botão Salvar"}, "aprovacao": None})
        self.assertGreater(len(ov.quadro.find_withtag("marca")), 0)
        self.assertEqual(ov.rotulo.cget("text"), "Olhando a tela…")
        textos = [ov.quadro.itemcget(i, "text") for i in ov.quadro.find_withtag("marca") if ov.quadro.type(i) == "text"]
        self.assertIn("botão Salvar", textos)
        ov.aplicar({"cmd": "estado", "texto": "Aprovar: apagar arquivo · apagar", "aprovacao": "ap7", "marcar": {"x": 10, "y": 10}})
        self.assertEqual(ov.aprovacao_id, "ap7")
        ov.botao_aprovar.invoke()
        self.assertEqual(ov.eventos[-1], {"evento": "aprovar", "id": "ap7"})
        ov.botao_recusar.invoke()
        self.assertEqual(ov.eventos[-1], {"evento": "recusar", "id": "ap7"})
        ov.botao_parar.invoke()
        self.assertEqual(ov.eventos[-1], {"evento": "parar"})
        ov.aplicar({"cmd": "ocultar"})
        self.assertEqual(len(ov.quadro.find_withtag("marca")), 0)
        self.assertIsNone(ov.aprovacao_id)

    def test_processo_do_overlay_inicia_e_fecha(self):
        import subprocess, sys
        from assistente.tela import RAIZ
        p = subprocess.Popen([sys.executable, "-B", "-m", "assistente.tela.overlay"], cwd=str(RAIZ),
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                             text=True, encoding="utf8", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.addCleanup(lambda: p.poll() is None and p.kill())
        linha = p.stdout.readline().strip()
        self.assertEqual(json.loads(linha), {"evento": "pronto"})
        p.stdin.write(json.dumps({"cmd": "estado", "texto": "teste", "marcar": {"x": 50, "y": 60, "rotulo": "marca"}})+"\n")
        p.stdin.write(json.dumps({"cmd": "fechar"})+"\n")
        p.stdin.flush()
        self.assertEqual(p.wait(timeout=5), 0)
        for canal in (p.stdin, p.stdout, p.stderr):
            try:
                canal.close()
            except Exception:
                pass


class TestControlador(_BaseControlador):
    def test_laco_completo_com_servidor_local_e_overlay(self):
        srv = _ServidorModelo([
            {"tipo": "clicar", "x": 500, "y": 500, "descricao": "botão Salvar", "falar": "Clicando em Salvar"},
            {"tipo": "digitar", "texto": "conteudo-privado-xyz", "descricao": "preencheu o campo"},
            {"tipo": "rolar", "x": 500, "y": 500, "dy": 2, "descricao": "rolou a página"},
            {"tipo": "fim", "falar": "Pronto, terminei."},
        ])
        self.addCleanup(srv.fechar)
        ctrl, _ = self.criar(srv)
        r = ctrl.perguntar("Clique em Salvar, digite e role")
        self.assertTrue(r["ok"])
        self.assertEqual(r["tipo"], "modelo")
        ctrl.aguardar(10)
        self.assertEqual(self.entrada.chamadas, [
            ("clicar", 400, 300, "left", 1),
            ("digitar", "conteudo-privado-xyz"),
            ("rolar", 400, 300, 2),
        ])
        self.assertEqual(self.falado, ["Pronto, terminei."])
        self.assertEqual(ctrl.status()["ultima_resposta"], "Pronto, terminei.")
        self.assertEqual(ctrl.status()["ultimo_falar"], "Pronto, terminei.")
        self.assertTrue(any("Clicando em Salvar" in (c.get("texto") or "") for c in self.overlay.enviados))
        self.assertEqual(len(srv.pedidos), 4)
        marcas = [c["marcar"] for c in self.overlay.enviados if c.get("marcar")]
        self.assertEqual(marcas[0], {"x": 400, "y": 300, "rotulo": "botão Salvar"})
        self.assertTrue(all(c.get("aprovacao") is None for c in self.overlay.enviados))
        time.sleep(0.15)
        self.assertEqual(self.overlay.enviados[-1], {"cmd": "ocultar"})
        texto = ctrl.historico_arquivo.read_text(encoding="utf8")
        self.assertNotIn("conteudo-privado-xyz", texto)
        itens = [json.loads(l) for l in texto.splitlines()]
        acoes = [i["acao"] for i in itens]
        self.assertTrue(any("digitou" not in a and a.startswith("digitar 20 caracteres") for a in acoes), acoes)
        self.assertIn("fim", acoes)
        # o histórico sobrevive a uma nova instância
        outro, _ = self.criar()
        self.assertTrue(any(i["acao"] == "fim" for i in outro.historico))

    def test_acao_perigosa_recusada_nao_executa(self):
        srv = _ServidorModelo([{"tipo": "clicar", "x": 500, "y": 500, "descricao": "clicou no botão Comprar agora"}])
        self.addCleanup(srv.fechar)
        ctrl, _ = self.criar(srv)
        ctrl.perguntar("resolva isso")
        p = self.wait_pendente(ctrl)
        self.assertEqual(p["id"], "ap1")
        estado = self.overlay.ultimo_estado()
        self.assertEqual(estado["aprovacao"], p["id"])
        self.assertIn("Aprovar:", estado["texto"])
        self.assertIn("Comprar", estado["texto"])
        self.assertTrue(ctrl.recusar(p["id"]))
        ctrl.aguardar(5)
        self.assertEqual(self.entrada.chamadas, [])
        self.assertIn("recusada", ctrl.status()["ultima_resposta"])
        itens = [json.loads(l) for l in ctrl.historico_arquivo.read_text(encoding="utf8").splitlines()]
        self.assertEqual(itens[-1]["resultado"], "recusado")

    def test_acao_perigosa_aprovada_executa(self):
        srv = _ServidorModelo([
            {"tipo": "clicar", "x": 250, "y": 250, "descricao": "botão Comprar"},
            {"tipo": "fim", "falar": "Compra concluída"},
        ])
        self.addCleanup(srv.fechar)
        ctrl, _ = self.criar(srv)
        ctrl.perguntar("compre") 
        p = self.wait_pendente(ctrl)
        self.assertNotIn("clicar", [c[0] for c in self.entrada.chamadas])
        self.assertTrue(ctrl.aprovar(p["id"]))
        ctrl.aguardar(5)
        self.assertEqual(self.entrada.chamadas, [("clicar", 200, 150, "left", 1)])
        self.assertEqual(self.falado, ["Compra concluída"])
        self.assertIn("ok", [json.loads(l)["resultado"] for l in ctrl.historico_arquivo.read_text(encoding="utf8").splitlines()])

    def test_botao_parar_do_overlay_interrompe_aproximacao(self):
        srv = _ServidorModelo([{"tipo": "clicar", "x": 500, "y": 500, "descricao": "botão Excluir tudo"}])
        self.addCleanup(srv.fechar)
        ctrl, _ = self.criar(srv)
        ctrl.perguntar("faça") 
        p = self.wait_pendente(ctrl)
        ctrl._evento_overlay({"evento": "parar"})
        ctrl.aguardar(5)
        self.assertEqual(self.entrada.chamadas, [])
        self.assertEqual(ctrl.status()["ultima_resposta"], "Interrompido.")
        self.assertIn("parado", [json.loads(l)["resultado"] for l in ctrl.historico_arquivo.read_text(encoding="utf8").splitlines()])
        # responder depois de parar não aprova nada
        self.assertFalse(ctrl.aprovar(p["id"]))

    def test_comandos_locais_sem_chave_e_pedido_ao_modelo(self):
        ctrl, _ = self.criar()
        r = ctrl.perguntar("rolar para baixo 2")
        self.assertTrue(r["ok"])
        self.assertEqual(r["tipo"], "local")
        ctrl.aguardar(5)
        self.assertEqual(len(self.entrada.chamadas), 1)
        self.assertEqual(self.entrada.chamadas[0][0], "rolar")
        self.assertEqual(self.entrada.chamadas[0][3], 2)
        r = ctrl.perguntar("digitar Olá teste")
        ctrl.aguardar(5)
        self.assertIn(("digitar", "Olá teste"), self.entrada.chamadas)
        r = ctrl.perguntar("abrir uma planilha e calcular totais")
        self.assertFalse(r["ok"])
        self.assertEqual(r["tipo"], "sem_chave")
        self.assertIn("modelo local", r["resposta"])
        self.assertFalse(ctrl.status()["ocupado"])

    def test_comando_local_perigoso_pede_aprovacao(self):
        ctrl, _ = self.criar()
        ctrl.perguntar("tecla alt+f4")
        p = self.wait_pendente(ctrl)
        self.assertIn("fecha a janela", p["motivo"])
        ctrl.recusar(p["id"])
        ctrl.aguardar(5)
        self.assertEqual(self.entrada.chamadas, [])

    def test_etiqueta_local(self):
        ctrl, _ = self.criar()
        r = ctrl.perguntar("etiqueta Olhe aqui")
        self.assertTrue(r["ok"])
        ctrl.aguardar(5)
        self.assertEqual(self.entrada.chamadas, [])
        self.assertTrue(any(c.get("marcar", {}) and c["marcar"].get("rotulo") == "Olhe aqui" for c in self.overlay.enviados))
        self.assertEqual(ctrl.status()["ultima_resposta"], "Etiqueta mostrada.")

    def test_desligar_cancela_e_fecha_overlay(self):
        srv = _ServidorModelo([{"tipo": "clicar", "x": 500, "y": 500, "descricao": "botão Apagar"}])
        self.addCleanup(srv.fechar)
        ctrl, _ = self.criar(srv)
        ctrl.perguntar("faça") 
        p = self.wait_pendente(ctrl)
        ctrl.desligar()
        self.assertFalse(ctrl.ligado)
        self.assertTrue(self.overlay.fechado)
        self.assertEqual(self.entrada.chamadas, [])
        with self.assertRaises(ValueError):
            ctrl.perguntar("oi")


class TestAtalhoBarraEVoz(unittest.TestCase):
    def test_atalho_global_registra_e_recebe_mensagem(self):
        import ctypes
        from assistente.tela.atalho import criar_atalho
        evento = threading.Event()
        a = criar_atalho(evento.set)
        self.addCleanup(a.parar)
        self.assertTrue(a.registrado, a.erro)
        self.assertTrue(a.nome)
        # simula a mensagem que o Windows envia ao pressionar o atalho
        ctypes.windll.user32.PostThreadMessageW(a.tid, 0x0312, a.id, 0)
        self.assertTrue(evento.wait(2.0), "o atalho não chamou o retorno")
        a.parar()
        self.assertFalse(a.registrado)

    def test_atalho_abre_barra_e_executa_comando(self):
        from assistente.tela import captura as _cap, entrada as _ent, seguranca as _seg
        import ctypes
        # controlador com atalho real; a barra é simulada devolvendo o texto
        overlay, entrada = FakeOverlay(), FakeEntrada()
        falado = []
        from assistente.tela.provedor import Provedor
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ctrl = ControladorTela(tmp, provedor=Provedor(tmp), capturar=lambda: _imagem_teste(), entrada=entrada,
                               overlay=overlay, falar=falado.append, usar_atalho=True,
                               barra=lambda: "rolar para baixo 1")
        ctrl.ocultar_apos = 0.05
        ctrl.ligar()
        self.addCleanup(ctrl.desligar)
        self.assertTrue(ctrl.atalho.registrado, ctrl.atalho.erro)
        st = ctrl.status()
        self.assertTrue(st["atalho"]["registrado"])
        self.assertEqual(st["atalho"]["tecla"], ctrl.atalho.nome)
        ctypes.windll.user32.PostThreadMessageW(ctrl.atalho.tid, 0x0312, ctrl.atalho.id, 0)
        fim = time.monotonic() + 3
        while time.monotonic() < fim and not entrada.chamadas:
            time.sleep(0.02)
        ctrl.aguardar(3)
        self.assertEqual(len(entrada.chamadas), 1)
        self.assertEqual(entrada.chamadas[0][0], "rolar")
        self.assertEqual(entrada.chamadas[0][3], 1)
        self.assertEqual(ctrl.status()["ultima_resposta"], "Feito: rolar para baixo 1 — rolagem local")

    def test_barra_envia_fala_e_mostra_erro(self):
        import tkinter as tk
        from assistente.tela.barra import Barra
        def fechar_tk(r):
            try:
                r.destroy()
            except Exception:
                pass
        raiz = tk.Tk()
        raiz.withdraw()
        self.addCleanup(fechar_tk, raiz)
        b = Barra(raiz=raiz, oculto=True, ouvir=lambda: "abrir a calculadora")
        b.botao_falar.invoke()
        self.assertEqual(b.entrada.get(), "abrir a calculadora")
        b.entrada.delete(0, "end")
        b.entrada.insert(0, "  rolar para baixo 2  ")
        b.botao_enviar.invoke()
        self.assertEqual(b.eventos, [{"texto": "rolar para baixo 2"}])
        raiz2 = tk.Tk()
        raiz2.withdraw()
        self.addCleanup(fechar_tk, raiz2)

        def falha():
            raise ValueError("Não entendi a fala. Tente de novo ou digite.")
        b2 = Barra(raiz=raiz2, oculto=True, ouvir=falha)
        b2.botao_falar.invoke()
        self.assertIn("Não entendi", b2.aviso.cget("text"))
        self.assertEqual(b2.entrada.get(), "")

    def test_voz_local(self):
        from assistente.tela import voz
        lista = voz.reconhecedores()
        self.assertIsInstance(lista, list)
        r = voz.resumo()
        self.assertEqual(r["reconhecedores"], lista)
        self.assertEqual(r["aviso"], "")
        with patch.object(voz, "ouvir_streaming", return_value="olá mundo"):
            self.assertEqual(voz.ouvir(), "olá mundo")
        with patch.object(voz, "ouvir_streaming", side_effect=ValueError("Não entendi a fala. Tente de novo ou digite.")):
            with self.assertRaises(ValueError) as e:
                voz.ouvir()
            self.assertIn("Não entendi", str(e.exception))
class TestEstudioControlarPC(_BaseControlador):
    def test_operacoes_do_estudio(self):
        from assistente.estudio.servico import Estudio
        srv = _ServidorModelo([
            {"tipo": "clicar", "x": 500, "y": 500, "descricao": "botão Comprar"},
            {"tipo": "fim", "falar": "Compra concluída"},
        ])
        self.addCleanup(srv.fechar)
        est = Estudio(self.pasta)
        self.addCleanup(est.encerrar)
        st = est.api({"op": "tela_inicio"})
        self.assertFalse(st["ligado"])
        self.assertFalse(st["provedor"]["configurado"])
        self.assertIn("modelo local", st["provedor"]["aviso"])
        self.assertEqual(st["historico"], [])
        self.assertIn("reconhecedores", st["voz"])
        with self.assertRaises(ValueError):
            est.api({"op": "tela_perguntar", "texto": "oi"})
        ctrl = ControladorTela(self.pasta, provedor=Provedor(self.pasta), capturar=lambda: self.imagem,
                               entrada=self.entrada, overlay=self.overlay, falar=self.falado.append, usar_atalho=False)
        ctrl.ocultar_apos = 0.05
        criado = {}

        def falso(pasta, **kw):
            criado.update(kw)
            return ctrl
        with patch("assistente.tela.controlador.ControladorTela", falso):
            st = est.api({"op": "tela_ligar"})
            self.assertTrue(criado.get("pill"), "o Estúdio deve ligar o modo pill")
            self.assertTrue(st["ligado"])
            st = est.api({"op": "tela_salvar_provedor", "endereco": srv.base, "modelo": "modelo-visao", "chave": "sk-local-xyz"})
            self.assertTrue(st["provedor"]["configurado"])
            self.assertTrue(st["provedor"]["chave_presente"])
            self.assertNotIn("sk-local-xyz", json.dumps(st))
            self.assertNotIn("sk-local-xyz", (self.pasta/"tela"/"provedor.json").read_text(encoding="utf8"))
            st = est.api({"op": "tela_perguntar", "texto": "rolar para baixo 2"})
            self.assertTrue(st["resposta"]["ok"])
            self.assertEqual(st["resposta"]["tipo"], "local")
            ctrl.aguardar(5)
            self.assertEqual(len(self.entrada.chamadas), 1)
            self.assertEqual(self.entrada.chamadas[0][0], "rolar")
            self.falado.clear()
            st = est.api({"op": "tela_perguntar", "texto": "resolva isso"})
            self.assertEqual(st["resposta"]["tipo"], "modelo")
            p = self.wait_pendente(ctrl)
            st = est.api({"op": "tela_inicio"})
            self.assertEqual(st["pendente"]["id"], p["id"])
            with self.assertRaises(ValueError):
                est.api({"op": "tela_aprovar", "id": "inexistente"})
            st = est.api({"op": "tela_aprovar", "id": p["id"]})
            ctrl.aguardar(5)
            self.assertIn(("clicar", 400, 300, "left", 1), self.entrada.chamadas)
            self.assertEqual(self.falado, ["Compra concluída"])
            st = est.api({"op": "tela_inicio"})
            self.assertTrue(any(i["acao"] == "fim" for i in st["historico"]))
            st = est.api({"op": "tela_desligar"})
            self.assertFalse(st["ligado"])
            self.assertTrue(self.overlay.fechado)
        self.assertEqual(est.tela, None)


if __name__ == "__main__":
    unittest.main()


class TestCapturaGPU(unittest.TestCase):
    def test_lista_de_monitores(self):
        lista = captura.monitores()
        self.assertGreaterEqual(len(lista), 1)
        principal = captura.monitor(None)
        self.assertTrue(principal["principal"] or len(lista) == 1)
        self.assertGreater(principal["largura"], 100)
        self.assertGreater(principal["altura"], 100)
        w, h = captura.tamanho_tela()
        self.assertEqual((w, h), (principal["largura"], principal["altura"]))

    def test_gpu_captura_quadro_real(self):
        from assistente.tela import captura_gpu
        if not captura_gpu.disponivel():
            self.skipTest("DLL de captura GPU não compilada: " + captura_gpu.motivo_indisponivel())
        idx = captura.monitor(None)["indice"]
        try:
            gpu = captura_gpu.GpuCaptura(idx, largura_alvo=640)
        except captura_gpu.ErroGpu as e:
            self.skipTest("GPU indisponível agora: " + str(e))
        self.addCleanup(gpu.fechar)
        arr = None
        fim = time.monotonic() + 1.0
        while arr is None and time.monotonic() < fim:
            arr = gpu.quadro(timeout_ms=200)
        if arr is None:
            self.skipTest("Nenhum quadro novo em 1 s (tela de bloqueio ou saída perdida).")
        self.assertEqual(arr.shape[2], 4)
        self.assertEqual(arr.shape[1], 640)
        self.assertGreater(gpu.largura_tela, gpu.largura)

    def test_queda_para_pillow_quando_gpu_falha(self):
        from assistente.tela import captura_gpu
        from PIL import Image
        class GpuQuebrada:
            def __init__(self, *a, **k):
                raise captura_gpu.ErroGpu("simulado", access_lost=True)
        c = captura.Capturador(largura_alvo=1280)
        with patch.object(captura_gpu, "GpuCaptura", GpuQuebrada), \
                patch.object(captura.Capturador, "_gdi", lambda self: Image.new("RGB", (320, 180), (10, 20, 30))):
            img = c.capturar()
            self.assertEqual(c.via, "gdi")
            self.assertEqual(img.size, (320, 180))
            self.assertTrue(c.erro_gpu)
            self.assertIsNone(c.quadro_bgra(1))
        c.fechar()

    def test_capturador_usa_gpu_e_encolhe_na_dll(self):
        c = captura.Capturador(largura_alvo=640)
        self.addCleanup(c.fechar)
        img = c.capturar()
        if c.via == "gpu":
            self.assertEqual(img.size[0], 640)
            self.assertGreater(img.size[1], 100)
        else:
            self.assertIn(c.via, ("gdi",))


class TestDiferenca(unittest.TestCase):
    def _quadro(self, cor_fundo=(20, 30, 40), caixa=None):
        import numpy as np
        h, w = 270, 640  # proporção 16:9
        arr = np.zeros((h, w, 4), dtype=np.uint8)
        arr[:, :, 0], arr[:, :, 1], arr[:, :, 2], arr[:, :, 3] = cor_fundo[2], cor_fundo[1], cor_fundo[0], 255
        if caixa:
            x0, y0, x1, y1, cor = caixa
            arr[y0:y1, x0:x1, 0], arr[y0:y1, x0:x1, 1], arr[y0:y1, x0:x1, 2] = cor[2], cor[1], cor[0]
        return arr

    def test_primeiro_quadro_conta_tudo_e_parado_custa_nada(self):
        from assistente.tela.diferenca import Diferenca
        d = Diferenca()
        a = self._quadro()
        r = d.comparar(a)
        self.assertTrue(r["mudou"])
        self.assertEqual(len(r["tiles"]), 144)
        r = d.comparar(a.copy())
        self.assertFalse(r["mudou"])
        self.assertEqual(r["tiles"], [])
        self.assertEqual(r["fracao"], 0.0)
        self.assertIsNone(r["caixa"])
        self.assertLess(r["tempo_ms"], 5.0)

    def test_so_os_blocos_que_mudaram(self):
        from assistente.tela.diferenca import Diferenca
        d = Diferenca()
        a = self._quadro()
        d.comparar(a)
        # caixa no canto superior esquerdo: 1 bloco (640/16=40 px, 270/9=30 px)
        b = self._quadro(caixa=(0, 0, 40, 30, (255, 255, 255)))
        r = d.comparar(b)
        self.assertTrue(r["mudou"])
        self.assertEqual(r["tiles"], [0])
        self.assertAlmostEqual(r["fracao"], 1/144, places=3)
        self.assertEqual(r["caixa"], [0, 0, 40, 30])
        self.assertEqual(r["caixa_norm"], [0, 0, 62, 111])
        # volta ao original: mesmo bloco muda de novo
        r2 = d.comparar(a.copy())
        self.assertEqual(r2["tiles"], [0])

    def test_mudanca_pequena_abaixo_do_limiar_nao_conta(self):
        from assistente.tela.diferenca import Diferenca
        d = Diferenca(limiar=10)
        a = self._quadro()
        d.comparar(a)
        b = self._quadro(cor_fundo=(22, 30, 40))  # diferença 2 por canal
        r = d.comparar(b)
        self.assertFalse(r["mudou"])

    def test_reset_e_mudanca_de_formato(self):
        from assistente.tela.diferenca import Diferenca
        d = Diferenca()
        a = self._quadro()
        d.comparar(a)
        d.reset()
        r = d.comparar(a)
        self.assertTrue(r["mudou"])
        r = d.comparar(self._quadro(caixa=(80, 60, 120, 90, (0, 255, 0))))
        self.assertTrue(r["mudou"])
        self.assertEqual(r["tiles"], [34])
        self.assertEqual(r["caixa"], [80, 60, 40, 30])
        self.assertEqual(r["caixa_norm"], [125, 222, 188, 333])
