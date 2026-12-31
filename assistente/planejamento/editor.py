"""Editor de sequências locais. A janela monta pedidos para a central."""
import tkinter as tk
from tkinter import ttk

from ..telas import Tela


def abrir(raiz, nomes, enviar):
    fundo, painel, branco, verde = "#10161e", "#1b2531", "#edf2f7", "#83e4c5"
    tela = Tela(raiz, bg=fundo, padx=22, pady=18)
    tela.title("Sequências")
    tela.transient(raiz)

    def texto(titulo, cor=branco, tamanho=11):
        item = tk.Label(tela, text=titulo, fg=cor, bg=fundo, anchor="w", wraplength=510,
                        justify="left", font=("Segoe UI", tamanho))
        item.pack(fill="x", pady=4)
        return item

    def botao(barra, titulo, acao, destacar=False):
        tk.Button(barra, text=titulo, command=acao, relief="flat", padx=10, pady=6,
                  bg=verde if destacar else painel, fg=fundo if destacar else branco,
                  font=("Segoe UI", 10)).pack(side="left", padx=(0, 8))

    def concluir(pedido):
        tela.destroy()
        enviar(pedido)

    texto("Sequências", verde, 18)
    if nomes:
        texto("Salvas neste computador")
        lista = ttk.Combobox(tela, values=nomes, state="readonly")
        lista.current(0)
        lista.pack(fill="x", pady=4)
        barra = tk.Frame(tela, bg=fundo)
        barra.pack(fill="x", pady=6)
        for titulo, acao in (("Ver etapas", "ver"), ("Usar", "usar"), ("Apagar…", "apagar")):
            botao(barra, titulo, lambda cmd=acao: concluir(f"/fluxo {cmd} {lista.get()}"))
    texto("Nova sequência", verde, 13)
    texto("Nome para salvar")
    estilo = dict(font=("Segoe UI", 11), bg=painel, fg=branco, insertbackground=verde, relief="flat")
    nome = tk.Entry(tela, width=52, **estilo)
    nome.pack(fill="x", ipady=5)
    texto("Uma ação por linha · até oito etapas")
    etapas = tk.Text(tela, width=52, height=7, wrap="word", **estilo)
    etapas.pack(fill="x", pady=5)
    exemplos = {
        "Revisão diária": ["minhas tarefas", "meus hábitos", "salvar em Revisão"],
        "Estudos": ["minha agenda de hoje", "abra o bloco de notas", "abra a calculadora"],
        "Semana": ["/diario semana", "salvar em Minha semana"],
    }

    def modelo(titulo):
        etapas.delete("1.0", "end")
        etapas.insert("1.0", "\n".join(exemplos[titulo]))

    modelos = tk.Frame(tela, bg=fundo)
    modelos.pack(fill="x", pady=6)
    for titulo in exemplos:
        botao(modelos, titulo, lambda t=titulo: modelo(t))
    modelo("Revisão diária")
    aviso = texto("Salvar registra as instruções sem executar. Para testar sem cadastrar, use Ver prévia. Consultas aparecem de imediato.", "#afbece", 10)

    def montar(salvar):
        titulo = nome.get().strip()
        linhas = [l.strip() for l in etapas.get("1.0", "end").splitlines() if l.strip()]
        if salvar and (not titulo or "|" in titulo):
            aviso.configure(text="Preencha um nome simples para a sequência.", fg="#ffb899")
            return
        if not 1 <= len(linhas) <= 8 or any("|" in l for l in linhas):
            aviso.configure(text="Use de uma a oito linhas, sem barras verticais.", fg="#ffb899")
            return
        prefixo = f"/fluxo ensinar {titulo} | " if salvar else "/fluxo executar "
        concluir(prefixo + " | ".join(linhas))

    rodape = tk.Frame(tela, bg=fundo)
    rodape.pack(fill="x", pady=6)
    botao(rodape, "Salvar…", lambda: montar(True), True)
    botao(rodape, "Ver prévia", lambda: montar(False))
    botao(rodape, "Ajuda", lambda: concluir("/fluxo"))
    botao(rodape, "Cancelar", tela.destroy)
    tela.bind("<Escape>", lambda _: tela.destroy())
    tela.grab_set()
    nome.focus_set()
