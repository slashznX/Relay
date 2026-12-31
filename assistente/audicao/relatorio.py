"""Visualização temporária independente dos exemplos salvos."""
import tkinter as tk
from tkinter import ttk
import numpy as np

from .palavras import CONSULTAS
from ..telas import Tela


def mostrar(pai, ouvido, exemplos, modelo, ensinar, consultar, guardar):
    p = ouvido.percepcao
    trechos = list(p.trechos)[::-1]
    resumo = p.resumo()
    fundo, painel, verde, branco = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
    tela = Tela(pai, bg=fundo, padx=16, pady=14)
    tela.title("Análise da sessão")
    tela.transient(pai)
    tela.geometry("790x650")
    tela.minsize(690, 560)
    tela.grab_set()

    def texto(msg, cor=branco, tamanho=10):
        label = tk.Label(tela, text=msg, bg=fundo, fg=cor, anchor="w", justify="left",
                         wraplength=670, font=("Segoe UI", tamanho))
        label.pack(fill="x", pady=3)
        return label

    texto("Linha do tempo", verde, 16)
    texto(ouvido.qualidade.resumo())
    texto(resumo)
    canvas = tk.Canvas(tela, bg=painel, height=72, highlightthickness=0)
    canvas.pack(fill="x", pady=4)
    duracao = max(p.duracao_video, ouvido.tempo/50, .02)
    inicio = max(0., duracao-300)
    niveis = np.asarray(p.niveis)

    def desenho(evento):
        canvas.delete("all")
        largura = max(1, evento.width)
        def x(t):
            return (t-inicio)/(duracao-inicio)*largura
        if niveis.size:
            for i, grupo in enumerate(np.array_split(niveis, min(largura//2+1, len(niveis)))):
                altura = min(64, max(1, 65+grupo.max()))
                pos = i*largura/min(largura//2+1, len(niveis))
                canvas.create_line(pos, 70-altura, pos, 70, fill=verde)
        for t in p.cortes:
            canvas.create_line(x(t), 0, x(t), 72, fill="#ffb899", width=2)
    canvas.bind("<Configure>", desenho)
    texto("Verde · nível sonoro dos últimos 5 min      Laranja · variação brusca da imagem", "#afbece")
    botoes = tk.Frame(tela, bg=fundo)
    botoes.pack(side="bottom", fill="x", pady=5)
    detalhe = tk.Label(tela, bg=fundo, fg=branco, wraplength=670, justify="left", anchor="w",
                       font=("Segoe UI", 10), height=4)
    detalhe.pack(side="bottom", fill="x")
    lista = ttk.Treeview(tela, columns=("tempo", "grupo", "tom", "rotulo", "sugestao"),
                         show="headings", height=6, selectmode="browse")
    for c, titulo, largura in zip(lista["columns"],
          ("Início", "Grupo", "Tom", "Som ensinado", "Consulta sugerida"), (75,55,90,235,150)):
        lista.heading(c, text=titulo)
        lista.column(c, width=largura, minwidth=50)
    lista.pack(fill="both", expand=True)
    sugestoes = [modelo.sugerir(t.vetor, exemplos) for t in trechos]
    for i, t in enumerate(trechos):
        lista.insert("", "end", iid=str(i), values=(f"{t.inicio:.1f} s", t.grupo,
                     f"{t.tom:.0f} Hz" if t.tom else "—", exemplos.identificar(t.vetor), sugestoes[i] or "—"))

    def selecionado():
        return int(lista.selection()[0]) if lista.selection() else None

    def atualizar(evento=None):
        idx = selecionado()
        if idx is None:
            return
        msg = trechos[idx].detalhes() + "\nGrupos indicam semelhança sonora. Não identificam pessoas ou emoções."
        if sugestoes[idx]:
            msg += "\nHipótese experimental. Confira antes de consultar."
        detalhe.configure(text=msg)
        consulta.configure(state="normal" if consultar and sugestoes[idx] else "disabled")

    def ensinar_selecao():
        idx = selecionado()
        if idx is not None:
            tela.destroy()
            ensinar(trechos[idx].vetor)

    def solicitar():
        idx = selecionado()
        if idx is not None and sugestoes[idx] and consultar:
            cmd = CONSULTAS[sugestoes[idx]]
            tela.destroy()
            consultar(cmd)

    def memoria():
        tela.destroy()
        guardar("Análise local de áudio e imagem\n" + resumo)

    def botao(nome, acao, ativo=True):
        b = tk.Button(botoes, text=nome, command=acao, fg=branco, bg=painel, relief="flat",
                      padx=8, pady=6, state="normal" if ativo else "disabled")
        b.pack(side="left", padx=(0, 5))
        return b

    botao("Ensinar trecho", ensinar_selecao, bool(trechos))
    consulta = botao("Consultar sugestão", solicitar, False)
    botao("Revisar para guardar", memoria, bool(guardar and (trechos or p.duracao_video)))
    botao("Fechar", tela.destroy)
    lista.bind("<<TreeviewSelect>>", atualizar)
    if trechos:
        lista.selection_set("0")
        atualizar()
    tela.bind("<Escape>", lambda _: tela.destroy())
