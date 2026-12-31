"""Compositor de objetivos. Toda ação passa pela mesma central do chat."""
import tkinter as tk

from ..telas import Tela


def abrir(raiz, enviar):
    fundo, painel, verde, branco = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
    tela = Tela(raiz, bg=fundo, padx=22, pady=18)
    tela.title("Planejar")
    tela.transient(raiz)
    tipo = tk.StringVar(tela, "Estudo")

    def rotulo(txt, cor=branco, tam=11):
        item = tk.Label(tela, text=txt, bg=fundo, fg=cor, wraplength=470, justify="left",
                        anchor="w", font=("Segoe UI", tam))
        item.pack(fill="x", pady=4)
        return item

    def entrada():
        item = tk.Entry(tela, bg=painel, fg=branco, insertbackground=verde,
                        relief="flat", width=48, font=("Segoe UI", 12))
        item.pack(fill="x", ipady=5)
        return item

    rotulo("Organizar meu tempo", verde, 18)
    linha = tk.Frame(tela, bg=fundo)
    linha.pack(fill="x", pady=8)
    descricao = rotulo("", "#afbece")
    rotulo("Início · deixe vazio para começar em cerca de 5 min")
    inicio = entrada()
    inicio.insert(0, "amanhã 09:00")
    nome_campo = rotulo("Assunto ou título")
    assunto = entrada()
    rotulo("Minutos disponíveis para o estudo")
    minutos = entrada()
    minutos.insert(0, "60")
    rotulo("Etapas do projeto · minutos e descrição, uma por linha")
    etapas = tk.Text(tela, height=4, width=42, bg=painel, fg=branco, insertbackground=verde,
                     font=("Segoe UI", 11), relief="flat")
    etapas.pack(fill="x", pady=4)
    etapas.insert("1.0", "15 Pesquisar\n25 Escrever\n10 Revisar")
    erro = rotulo("", "#ffb899", 10)

    def selecionar():
        modo = tipo.get()
        descricao.configure(text={
            "Dia": "Vou distribuir até 12 tarefas sem horário em blocos de 25 min, com 5 min entre elas.",
            "Retomar": "Informe o número do plano salvo. Vou propor novos horários para as etapas abertas. Conclusões e adiamentos individuais serão mantidos.",
            "Estudo": "Vou dividir a sessão entre preparação, estudo, prática e revisão, com pausas nas sessões maiores.",
            "Projeto": "Vou reservar um intervalo contínuo para executar as etapas na ordem em que você escrever."
        }[modo])
        nome_campo.configure(text="Número do plano" if modo == "Retomar" else "Assunto ou título")
        for item, ativo in ((assunto, modo != "Dia"), (minutos, modo == "Estudo"), (etapas, modo == "Projeto")):
            item.configure(state="normal" if ativo else "disabled", bg=painel if ativo else "#141b24")
        erro.configure(text="")

    for nome in ("Dia", "Estudo", "Projeto", "Retomar"):
        tk.Radiobutton(linha, text=nome, variable=tipo, value=nome, bg=fundo,
                       selectcolor=painel, activebackground=fundo, activeforeground=verde,
                       fg=branco, command=selecionar, font=("Segoe UI", 11)).pack(side="left", padx=4)

    def concluir(cmd):
        tela.destroy()
        enviar(cmd)

    def previa():
        titulo, hora = assunto.get().strip(), inicio.get().strip()
        modo = tipo.get()
        partes = [s.strip() for s in etapas.get("1.0", "end").splitlines() if s.strip()]
        if "|" in titulo + hora or any("|" in s for s in partes):
            erro.configure(text="Retire a barra vertical dos campos.")
            return
        if modo != "Dia" and not titulo:
            erro.configure(text="Preencha o assunto ou título.")
            return
        if modo == "Retomar":
            numero = titulo.removeprefix("#")
            if not numero.isascii() or not numero.isdigit() or len(numero) > 12:
                erro.configure(text="Consulte Planos salvos e informe o número do plano.")
                return
            pedido = f"retomar {numero} {hora}"
        elif modo == "Dia":
            pedido = "dia " + hora
        elif modo == "Estudo":
            tempo = minutos.get().strip()
            if not tempo.isascii() or not tempo.isdigit() or len(tempo) > 3 or not 15 <= int(tempo) <= 240:
                erro.configure(text="Escolha uma duração entre 15 e 240 minutos.")
                return
            pedido = f"estudar {titulo} por {tempo} minutos {hora}"
        else:
            if not partes:
                erro.configure(text="Informe pelo menos uma etapa.")
                return
            pedido = " | ".join(["projeto " + titulo, hora, *partes])
        concluir("/plano " + pedido.strip())

    rodape = tk.Frame(tela, bg=fundo)
    rodape.pack(fill="x", pady=6)
    for titulo, funcao in (("Ver prévia", previa), ("Planos salvos", lambda: concluir("/plano listar")),
                           ("Cancelar", tela.destroy)):
        tk.Button(rodape, text=titulo, command=funcao, relief="flat", padx=12, pady=7,
                  bg=verde if funcao == previa else painel, fg=fundo if funcao == previa else branco,
                  font=("Segoe UI", 10)).pack(side="left", padx=(0, 6))
    selecionar()
    tela.bind("<Escape>", lambda _: tela.destroy())
    tela.grab_set()
    assunto.focus_set()
