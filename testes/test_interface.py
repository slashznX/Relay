"""Percorre os botões da janela com dados temporários e sem rede."""
import gc
import tempfile
import time
import tkinter as tk
from pathlib import Path
from tkinter.scrolledtext import ScrolledText
from unittest import TestCase
from unittest.mock import patch

from assistente.interface import abrir
from assistente.telas import Painel as PainelTela


def widgets(pai):
    for filho in pai.winfo_children():
        yield filho
        yield from widgets(filho)


class TestJanela(TestCase):
    def setUp(self):
        # Os ciclos de callbacks do Tcl devem ser liberados pela thread da janela
        # antes que outro teste crie threads de rede ou de execução.
        self.addCleanup(gc.collect)
        self.pasta = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch("http.client.HTTPSConnection", side_effect=AssertionError))
        self.janela = abrir(self.pasta)
        self.addCleanup(self.fechar)
        self.janela.withdraw()
        self.campo = next(w for w in widgets(self.janela) if isinstance(w, tk.Entry))
        self.chat = next(w for w in widgets(self.janela) if isinstance(w, ScrolledText))
        self.botoes = {w["text"]: w for w in widgets(self.janela) if isinstance(w, tk.Button)}

    def fechar(self):
        self.janela.destroy()
        self.botoes.clear()
        del self.campo, self.chat, self.janela

    def clicar(self, nome, texto=""):
        if texto:
            self.campo.insert(0, texto)
        antes = self.chat.get("1.0", "end")
        self.botoes[nome].invoke()
        limite = time.monotonic() + 4
        while time.monotonic() < limite:
            self.janela.update()
            conteudo = self.chat.get("1.0", "end")
            novo = conteudo.removeprefix(antes.rstrip("\n"))
            if novo.strip() and novo.strip().count("\n\n") >= 1:
                self.assertNotIn("Falha inesperada", novo)
                return novo
            time.sleep(.01)
        self.fail(f"Sem resposta para {nome}")

    def test_fluxos(self):
        for botao in ("Minha história", "Agenda", "Tarefas abertas", "Rotinas",
                      "Meu computador", "Discord", "WhatsApp", "Ajuda"):
            self.clicar(botao)
        self.assertIn("DEMO", self.clicar("Enviar", "/discord demo"))
        self.assertIn("DEMO", self.clicar("Enviar", "/discord ler 200"))
        self.assertIn("Agendado", self.clicar("Enviar", "me lembre em 15 minutos de ler"))
        self.assertIn("ler", self.clicar("Tarefas abertas"))
        self.assertIn("Rotina criada", self.clicar("Enviar", "/rotina criar Caminhada"))
        self.assertIn("Caminhada", self.clicar("Enviar", "/rotina hoje"))

    def test_painel_celular(self):
        from assistente.celular.servidor import Pedido, Servidor
        servidor = Servidor()
        with patch("assistente.celular.servidor.enderecos", return_value=["127.0.0.1"]), \
             patch("assistente.celular.servidor.Servidor", return_value=servidor):
            self.botoes["Celular"].invoke()
            tela = next(w for w in widgets(self.janela) if isinstance(w, PainelTela))
            botoes = {w["text"]: w for w in widgets(tela) if isinstance(w, tk.Button)}
            botoes["Iniciar sessão de 30 minutos"].invoke()
            self.addCleanup(servidor.fechar)
            pedido = Pedido("crie uma tarefa Ler")
            servidor.pedidos.put_nowait(pedido)
            limite = time.monotonic() + 3
            while not pedido.resposta.done() and time.monotonic() < limite:
                self.janela.update()
                botoes["Autorizar e devolver resposta"].invoke()
                time.sleep(.01)
            self.assertIn("Agendado", pedido.resposta.result(timeout=.1))
            botoes["Desconectar"].invoke()
            self.assertFalse(servidor.thread.is_alive())

    def test_token_temporario(self):
        self.botoes["Configurar bot"].invoke()
        tela = next(w for w in widgets(self.janela) if isinstance(w, PainelTela))
        entrada = next(w for w in widgets(tela) if isinstance(w, tk.Entry))
        entrada.insert(0, "teste.segredo")
        next(w for w in widgets(tela) if isinstance(w, tk.Button) and w["text"] == "Salvar").invoke()
        self.assertNotIn("teste.segredo", self.chat.get("1.0", "end"))
        self.assertIn("temporária", self.chat.get("1.0", "end"))
        for f in self.pasta.iterdir():
            if f.is_file():
                self.assertNotIn(b"teste.segredo", f.read_bytes())

    def test_planejar_estudo(self):
        self.botoes["Planejar"].invoke()
        tela = next(w for w in widgets(self.janela) if isinstance(w, PainelTela))
        campos = [w for w in widgets(tela) if isinstance(w, tk.Entry)]
        campos[1].insert(0, "Física")
        next(w for w in widgets(tela) if isinstance(w, tk.Button) and w["text"] == "Ver prévia").invoke()
        limite = time.monotonic() + 3
        while "/plano confirmar" not in self.chat.get("1.0", "end") and time.monotonic() < limite:
            self.janela.update()
            time.sleep(.01)
        self.assertIn("Prévia · Física", self.chat.get("1.0", "end"))
        self.assertIn("Horários conferidos", self.clicar("Enviar", "/plano confirmar"))
        self.assertIn("Física", self.clicar("Enviar", "O que faço agora?"))

    def test_editor_de_sequencias(self):
        def abrir_editor():
            self.botoes["Sequências"].invoke()
            return next(w for w in widgets(self.janela) if isinstance(w, PainelTela))

        def pressionar(tela, nome, espera):
            next(w for w in widgets(tela) if isinstance(w, tk.Button) and w["text"] == nome).invoke()
            limite = time.monotonic()+3
            while espera not in self.chat.get("1.0", "end") and time.monotonic() < limite:
                self.janela.update()
                time.sleep(.01)
            self.assertIn(espera, self.chat.get("1.0", "end"))

        tela = abrir_editor()
        next(w for w in widgets(tela) if isinstance(w, tk.Entry)).insert(0, "Meu dia")
        pressionar(tela, "Salvar…", "Guardar a sequência")
        self.assertIn("Sequência gravada", self.clicar("Enviar", "/fluxo confirmar"))
        pressionar(abrir_editor(), "Usar", "Criar notas/Revisão.txt")
        self.assertFalse((self.pasta / "notas").exists())
        self.assertIn("Conteúdo conferido", self.clicar("Enviar", "/fluxo confirmar"))
        self.assertTrue((self.pasta / "notas/Revisão.txt").is_file())

    def test_todos_os_paineis_na_mesma_janela(self):
        for nome in ("Aplicativos e sites", "Pastas autorizadas", "Conectores",
                     "Configurar bot", "Sequências", "Planejar", "+ Guardar momento"):
            with self.subTest(botao=nome):
                self.botoes[nome].invoke()
                self.janela.update()
                painel = next(w for w in widgets(self.janela) if isinstance(w, PainelTela))
                self.assertFalse(any(isinstance(w, tk.Toplevel) for w in widgets(self.janela)))
                painel.fechar()
                self.janela.update()
                self.assertFalse(any(isinstance(w, PainelTela) for w in widgets(self.janela)))
                self.assertEqual(self.chat.winfo_manager(), "pack")

    def test_rascunho(self):
        self.campo.insert(0, "rascunho da conversa")
        self.botoes["Planejar"].invoke()
        gestor = self.janela._gestor_telas
        tela = gestor.pilha[-1]
        campo = next(w for w in widgets(tela) if isinstance(w, tk.Entry))
        campo.insert(0, "Estudo")
        texto = campo.get()
        next(w for w in widgets(tela.moldura) if isinstance(w, tk.Button)
             and w["text"] == "Manter rascunho").invoke()
        self.assertFalse(gestor.pilha)
        self.assertEqual(self.campo.get(), "rascunho da conversa")
        self.botoes["Planejar"].invoke()
        self.assertIs(gestor.pilha[-1], tela)
        self.assertEqual(campo.get(), texto)
        tela.fechar()

    def test_interromper_consulta(self):
        from threading import Event
        iniciou, liberar = Event(), Event()

        def esperar(termo):
            iniciou.set()
            liberar.wait(3)
            return [("RESULTADO_TARDIO", "texto", "https://example.org")]

        self.clicar("Enviar", "/rede ligar")
        self.clicar("Enviar", "/pesquisa wiki teste")
        with patch("assistente.pesquisa.consultar", side_effect=esperar):
            self.campo.insert(0, "/pesquisa confirmar")
            self.botoes["Enviar"].invoke()
            try:
                self.assertTrue(iniciou.wait(2))
                self.botoes["Parar espera"].invoke()
                self.assertIn("gostos", self.clicar("Enviar", "/perfil"))
            finally:
                liberar.set()
        self.assertIn("Escolha", self.clicar("Enviar", "/pesquisa abrir 1"))
        self.assertNotIn("RESULTADO_TARDIO", self.chat.get("1.0", "end"))

    def test_controles_de_acesso(self):
        self.botoes["Pastas autorizadas"].invoke()
        tela = next(w for w in widgets(self.janela) if isinstance(w, PainelTela))
        self.assertEqual(tela.title(), "Pastas autorizadas")
        tela.destroy()
        self.assertEqual(self.chat.winfo_manager(), "pack")
        self.botoes["Conectores"].invoke()
        tela = next(w for w in widgets(self.janela) if isinstance(w, PainelTela))
        self.assertEqual(tela.title(), "Conectores")
        entradas = [w for w in widgets(tela) if isinstance(w, tk.Entry)]
        entradas[0].insert(0, "teste")
        entradas[1].insert(0, "https://example.org/hook")
        next(w for w in widgets(tela) if isinstance(w, tk.Button) and w["text"] == "Salvar conector").invoke()
        self.assertIn("salvo", "\n".join(w["text"] for w in widgets(tela) if isinstance(w, tk.Label)))
        self.assertTrue((self.pasta / "conectores.json").is_file())
        tela.destroy()
        self.assertIn("Conexões permitidas", self.clicar("Rede desligada  ·  Ligar"))
        self.assertIn("Modo local", self.clicar("Enviar", "/rede desligar"))
        self.assertIn("Modo local", self.clicar("Enviar", "/discord status"))
