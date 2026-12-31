"""Controle da sessão e aprovação local dos pedidos do telefone."""
from concurrent.futures import InvalidStateError
from queue import Empty
import tkinter as tk
from tkinter import messagebox, ttk

from ..central import destino
from ..telas import Tela

FUNDO, PAINEL, VERDE, TEXTO = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
CONSULTAS = {"/agenda listar", "/agenda hoje", "/rotina hoje", "/diario hoje", "/pc sistema"}


def permitido(texto):
    nome, pedido = destino(texto)
    partes = pedido.casefold().split()
    if nome == "/pc" and len(partes)>1:
        from ..computador.gestao import ACOES
        if partes[1] in ACOES:
            return False
    if nome == "/plano":
        return len(partes) == 1 or partes[1] in ("listar", "ver", "estudar", "projeto", "dia", "agora")
    if nome in ("/agenda", "/rotina", "/acao", "/pc"):
        return len(partes) > 1 and partes[1] not in ("apagar", "confirmar", "cancelar", "site")
    return nome in {"/diario", "/historia", "/lembrar", "/pessoas", "/lugares", "/perfil",
                    "/histórico", "/historico", "/guardar", "/ajuda"} or pedido.casefold() == "/juntos"


def devolver(pedido, resposta):
    if pedido.valido():
        try:
            pedido.resposta.set_result(resposta)
        except InvalidStateError:
            pass


class Painel:
    def __init__(self, raiz, ocupado, processar):
        self.raiz, self.ocupado, self.processar = raiz, ocupado, processar
        self.servico = self.tela = self.pedido = self.timer = None

    def fechar(self):
        if self.timer:
            self.raiz.after_cancel(self.timer)
            self.timer = None
        if self.servico:
            self.servico.fechar()
            self.servico = None
        self.pedido = None
        if self.tela and self.tela.winfo_exists():
            self.tela.destroy()
        self.tela = None

    def abrir(self):
        if self.tela:
            self.tela.deiconify()
            self.tela.lift()
            return
        try:
            from .servidor import enderecos
            ips = enderecos()
        except (ImportError, OSError) as erro:
            messagebox.showerror("Celular", str(erro), parent=self.raiz)
            return
        t = self.tela = Tela(self.raiz, bg=FUNDO, padx=20, pady=18)
        t.title("Celular • sessão local")
        t.protocol("WM_DELETE_WINDOW", self.fechar)

        def rotulo(texto, cor=TEXTO, tamanho=10):
            item = tk.Label(t, text=texto, bg=FUNDO, fg=cor, anchor="w",
                            justify="left", wraplength=530, font=("Segoe UI", tamanho))
            item.pack(fill="x", pady=4)
            return item

        rotulo("Conectar um celular", VERDE, 18)
        rotulo("Use apenas sua rede doméstica de confiança. O PC e o telefone precisam estar na mesma rede. Fechar esta janela encerra a sessão.")
        self.ip = ttk.Combobox(t, values=ips, state="readonly")
        self.ip.pack(fill="x", pady=6)
        if ips:
            self.ip.current(0)
        self.rapido = tk.BooleanVar(t)
        tk.Checkbutton(t, variable=self.rapido, bg=FUNDO, fg=TEXTO, selectcolor=PAINEL,
                       activebackground=FUNDO, activeforeground=VERDE, anchor="w",
                       text="Autorizar consultas rápidas sem perguntar a cada vez").pack(fill="x")
        rotulo("Inclui tarefas abertas, agenda e rotinas de hoje, diário de hoje e dados do sistema.", "#afbece")
        self.botao = tk.Button(t, text="Iniciar sessão de 30 minutos", command=self.iniciar,
                               bg=VERDE, relief="flat", pady=7)
        self.botao.pack(fill="x")
        self.estado = rotulo("Desligado" if ips else "Nenhum endereço de rede local disponível.", VERDE, 12)
        self.detalhes = rotulo("")
        self.convite = rotulo("", "#ffcb88")
        self.conteudo = tk.Text(t, height=5, width=62, state="disabled", wrap="word",
                                bg=PAINEL, fg=TEXTO, font=("Segoe UI", 10))
        self.conteudo.pack(fill="x")
        barra = tk.Frame(t, bg=FUNDO)
        barra.pack(fill="x", pady=(8, 0))
        self.aceitar = tk.Button(barra, text="Autorizar e devolver resposta", bg=VERDE,
                                 command=lambda: self.decidir(True), state="disabled")
        self.aceitar.pack(side="left")
        self.recusar = tk.Button(barra, text="Recusar", command=lambda: self.decidir(False), state="disabled")
        self.recusar.pack(side="left", padx=6)
        tk.Button(barra, text="Desconectar", command=self.fechar).pack(side="right")

    def iniciar(self):
        from .servidor import Servidor
        servidor = Servidor()
        try:
            servidor.iniciar(self.ip.get())
        except Exception as erro:
            self.estado.configure(text=f"Falha ao iniciar. {erro}")
            return
        self.servico = servidor
        self.ip.configure(state="disabled")
        self.botao.configure(state="disabled")
        self.detalhes.configure(text=f"Abra {servidor.url} no navegador do telefone. Confira a impressão SHA-256 do certificado antes de informar o código. Se não puder conferir, encerre.\n{servidor.digital}")
        self.atualizar()

    def mostrar(self, texto=""):
        self.conteudo.configure(state="normal")
        self.conteudo.delete("1.0", "end")
        self.conteudo.insert("end", texto)
        self.conteudo.configure(state="disabled")
        self.convite.configure(text="Pedido do celular. A resposta será exibida no telefone." if texto else "")
        for botao in (self.aceitar, self.recusar):
            botao.configure(state="normal" if texto else "disabled")

    def decidir(self, autorizado):
        pedido = self.pedido
        if not pedido:
            return
        self.pedido = None
        self.mostrar()
        if not pedido.valido():
            return
        if not autorizado or self.ocupado():
            devolver(pedido, "O PC está ocupado ou recusou o pedido.")
        else:
            self.processar(pedido)

    def atualizar(self):
        s = self.servico
        if s.estado == "Encerrado":
            self.mostrar()
            self.estado.configure(text="Sessão encerrada. Feche e reabra para iniciar outra.")
            self.detalhes.configure(text="")
            self.timer = None
            return
        self.estado.configure(text=f"Código de uso único · {s.codigo} · válido por 3 minutos" if s.codigo else s.estado)
        if self.pedido and not self.pedido.valido():
            self.pedido = None
            self.mostrar()
        if not self.pedido and not self.ocupado() and self.raiz.grab_current() is None:
            try:
                pedido = s.pedidos.get_nowait()
            except Empty:
                pass
            else:
                if pedido.valido():
                    if not permitido(pedido.texto):
                        devolver(pedido, "Esse pedido só está disponível diretamente no PC.")
                    else:
                        self.pedido = pedido
                        if self.rapido.get() and pedido.texto in CONSULTAS:
                            self.decidir(True)
                        else:
                            self.mostrar(pedido.texto)
                            self.tela.deiconify()
                            self.tela.lift()
        self.timer = self.raiz.after(250, self.atualizar)
