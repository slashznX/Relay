"""Comparação auditiva cega opcional. Registros ficam apenas nesta sessão."""
from random import SystemRandom
import tkinter as tk
from ..telas import Tela

FRASES = (
    "Vamos estudar agora? Temos tempo.", "Boa tarde. Vamos continuar?",
    "Quer conversar comigo? Estou aqui.", "Hoje, preciso descansar.",
    "Quanto tempo temos? Quinze minutos.", "Posso ajudar agora? Diga.",
    "Estou aprendendo. Pode falar devagar?", "Conta mais sobre essa história.",
    "Vamos tentar outra vez? Com calma.", "Você dormiu bem? Descansou?",
    "Olá, como você está hoje?", "Posso ouvir música? Agora?",
    "Temos tarefas para amanhã. Vamos planejar?", "Café? Água, por favor.",
    "Ainda temos cinco minutos. Vamos praticar?", "Boa noite. Até amanhã.",
    "Onde está minha agenda? Aqui.", "Essa pergunta é interessante.",
    "Vamos conversar depois? Preciso estudar.", "Você consegue falar português? Muito bem.",
)


def abrir(raiz, pasta, voz):
    tela = Tela(raiz, bg="#10161e", padx=16, pady=12)
    tela.title("Comparar pronúncia")
    tela.grab_set()
    sorteio = SystemRandom()
    fila = sorteio.sample(FRASES, len(FRASES))
    registros = []
    ordem = [1., .9]
    tocadas = set()

    def texto(msg):
        item = tk.Label(tela, text=msg, bg="#10161e", fg="#edf2f7", font=("Segoe UI", 11),
                        justify="left", wraplength=510)
        item.pack(anchor="w", pady=5)
        return item

    progresso = texto("")
    texto("Use fones em volume baixo. Cada botão toca a mesma frase em um ritmo diferente.")
    barra = tk.Frame(tela, bg=tela["bg"])
    barra.pack(anchor="w")
    texto("O que você entendeu? Deixe em branco se não entendeu.")
    resposta = tk.Entry(tela, width=54)
    resposta.pack(anchor="w")
    texto("Qual palavra ou pausa soou estranha?")
    problema = tk.Entry(tela, width=54)
    problema.pack(anchor="w")
    votos = tk.Frame(tela, bg=tela["bg"])
    votos.pack(anchor="w", pady=8)
    resumo = tk.Text(tela, height=9, width=58, wrap="word", state="disabled",
                     bg="#1b2531", fg="#edf2f7", relief="flat")
    resumo.pack(fill="both", expand=True)

    def proxima():
        tocadas.clear()
        sorteio.shuffle(ordem)
        progresso.configure(text=f"Frase {len(registros)+1} de {len(FRASES)}" if fila else "Comparação concluída.")
        for campo in (resposta, problema):
            campo.delete(0, "end")

    def tocar(i):
        if not fila:
            return
        from copy import copy
        teste = copy(voz)
        teste.velocidade = ordem[i]
        try:
            voz.tocar(teste.gerar(fila[-1], pasta, "Base neural"))
            tocadas.add(i)
        except (ValueError, RuntimeError, OSError) as erro:
            progresso.configure(text=str(erro))

    def votar(i):
        if not fila:
            return
        if len(tocadas) != 2:
            progresso.configure(text="Ouça A e B antes de comparar.")
            return
        voz.parar()
        from ..linguagem.modelo import tokens
        from difflib import SequenceMatcher
        alvo = fila.pop()
        palavras = tokens(alvo)
        acertos = sum(m.size for m in SequenceMatcher(None, palavras, tokens(resposta.get())).get_matching_blocks())
        ritmo = str(ordem[i])+"×" if i < 2 else "empate"
        registros.append((ritmo, acertos, len(palavras)))
        resumo.configure(state="normal")
        resumo.insert("1.0", f"{alvo} · {acertos}/{len(palavras)} palavras · {ritmo} · {problema.get()}\n")
        resumo.configure(state="disabled")
        proxima()
        if not fila:
            progresso.configure(text=f"Palavras reconhecidas · {sum(r[1] for r in registros)}/{sum(r[2] for r in registros)}")

    for i, letra in enumerate(("A", "B")):
        tk.Button(barra, text="Ouvir "+letra, command=lambda n=i: tocar(n)).pack(side="left", padx=4)
    for i, voto in enumerate(("Prefiro A", "Prefiro B", "Empate")):
        tk.Button(votos, text=voto, command=lambda n=i: votar(n)).pack(side="left", padx=4)
    tela.bind("<Destroy>", lambda e: voz.parar() if e.widget is tela else None)
    proxima()
