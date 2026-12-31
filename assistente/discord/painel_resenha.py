"""Painel efêmero, sem credenciais, envio ou gravação."""
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from tkinter.scrolledtext import ScrolledText

from .. import tema as t
from ..telas import Tela
from .resenha import DEMO, analisar, importar, Contagem
from .personagem import Personagem, TONS
from .dialogos import Roteiro


def abrir(raiz):
    painel = Tela(raiz,bg=t.FUNDO,padx=14,pady=12)
    painel.title("Resenha")
    perfil = None
    personagem = None
    roteiro = None
    rodada = 0

    def linha():
        f = tk.Frame(painel,bg=t.FUNDO)
        f.pack(fill="x",pady=4)
        return f

    def texto(s,cor=t.TEXTO,fonte=t.CORPO):
        l = tk.Label(painel,text=s,font=fonte,bg=t.FUNDO,fg=cor,anchor="w",justify="left",wraplength=450)
        l.pack(fill="x",pady=3)
        return l

    def botao(pai,nome,acao):
        tk.Button(pai,text=nome,command=acao,relief="flat",bg=t.SUPERFICIE_2,fg=t.ACENTO,
                  cursor="hand2",padx=10,pady=6).pack(side="left",padx=(0,6))

    def limpar():
        nonlocal perfil,rodada,personagem,roteiro
        roteiro = None
        citado.delete(0,"end")
        perfil = None
        personagem = None
        gosta.delete(0,"end")
        evita.delete(0,"end")
        tom.current(0)
        rodada = 0
        exemplos.delete("1.0","end")
        frase.delete(0,"end")
        autor.delete(0,"end")
        servidor.delete(0,"end")
        saida.config(text="")
        resumo.config(text="Estilo descartado.")

    def aplicar(s):
        nonlocal perfil,rodada,personagem
        personagem = None
        try:
            novo = analisar(s)
        except ValueError as e:
            perfil = None
            resumo.config(text=str(e))
            saida.config(text="")
            return
        perfil = novo
        rodada = 0
        exemplos.delete("1.0","end")
        saida.config(text="")
        resumo.config(text=perfil.resumo())

    def arquivo():
        p = filedialog.askopenfilename(parent=painel,title="Exemplos autorizados de um autor",
                                       filetypes=[("Texto ou lista JSON","*.txt *.json")])
        if p:
            try:
                stats = Contagem()
                aplicar(importar(p,autor.get().strip(),servidor.get().strip(),stats))
                if perfil and stats.lidas:
                    resumo.config(text=perfil.resumo()+f"\n{stats.lidas} lidas · {stats.ignoradas} ignoradas · {stats.repetidas} IDs repetidos")
            except (ValueError,OSError,RecursionError) as e:
                limpar()
                resumo.config(text=f"Não consegui importar. {e}")

    def gerar(responder):
        nonlocal rodada,personagem
        if not perfil:
            saida.config(text="Use a demonstração ou analise exemplos primeiro.")
            return
        try:
            if responder:
                config = tom.get(),gosta.get(),evita.get()
                if personagem is None or config!=(personagem.tom,personagem.gosta,personagem.evita):
                    personagem = Personagem(perfil,*config,roteiro)
                resposta = personagem.responder(frase.get(),citado.get())
                citado.delete(0,"end")
                frase.delete(0,"end")
                saida.config(text=resposta)
            else:
                saida.config(text=perfil.escrever(frase.get(),rodada))
            rodada = (rodada+1)%3
        except ValueError as e:
            saida.config(text=str(e))

    def demo():
        nonlocal roteiro
        limpar()
        aplicar(DEMO)
        roteiro = Roteiro.abrir(Path(__file__).resolve().parents[2]/"docs/amostras/roteiro-resenha.json")
        tom.set("Brincalhona")
        gosta.insert(0,"anime, jogos")
        evita.insert(0,"futebol")
        frase.insert(0,"Você vai jogar hoje?")
        gerar(False)

    texto("Resenha · imitação local",t.ACENTO,t.TITULO)
    texto("Cole mensagens suas ou cedidas por uma única pessoa, uma por linha. Use pelo menos cinco diferentes. Nada é enviado ao Discord.",t.TEXTO_2)
    estilo = dict(bg=t.SUPERFICIE,fg=t.TEXTO,insertbackground=t.ACENTO,relief="flat",font=t.CORPO)
    exemplos = ScrolledText(painel,wrap="word",height=5,width=40,undo=False,**estilo)
    exemplos.pack(fill="x",pady=6)
    f = linha()
    def filtro(titulo):
        tk.Label(f,text=titulo,bg=t.FUNDO,fg=t.TEXTO_2).pack(side="left")
        w = tk.Entry(f,width=19,**estilo)
        w.pack(side="left",padx=4)
        return w
    autor = filtro("Autor no JSON")
    servidor = filtro("Servidor")
    f = linha()
    botao(f,"Analisar exemplos",lambda: aplicar(exemplos.get("1.0","end-1c")))
    botao(f,"Importar arquivo",arquivo)
    botao(f,"Demonstração",demo)
    botao(f,"Limpar",limpar)
    resumo = texto("O texto de exemplo sai do campo após a análise. O estilo dura até fechar o painel.",t.TEXTO_2)
    texto("Personagem fictícia · separe os assuntos por vírgulas",t.ACENTO)
    f = linha()
    tom = ttk.Combobox(f,values=TONS,state="readonly",width=15)
    tom.current(0)
    tom.pack(side="left")
    gosta = filtro("Curte")
    f = linha()
    evita = filtro("Evita")
    def reiniciar():
        nonlocal personagem
        personagem = None
        citado.delete(0,"end")
        saida.config(text="Contexto da personagem apagado.")
    botao(f,"Reiniciar conversa",reiniciar)
    def carregar():
        nonlocal roteiro
        p = filedialog.askopenfilename(parent=painel,title="Roteiro de falas fictícias",
                                       filetypes=[("Roteiro JSON","*.json")])
        if p:
            try:
                roteiro = Roteiro.abrir(p)
                reiniciar()
                saida.config(text=f"{len(roteiro.pares)} falas disponíveis.")
            except (OSError,ValueError,RecursionError) as e:
                saida.config(text=str(e))
    botao(f,"Roteiro",carregar)
    texto("Mensagem citada (opcional)",t.TEXTO_2)
    citado = tk.Entry(painel,**estilo)
    citado.pack(fill="x",ipady=5)
    texto("Digite uma frase para reescrever ou uma mensagem para responder.")
    frase = tk.Entry(painel,**estilo)
    frase.pack(fill="x",ipady=6)
    f = linha()
    botao(f,"Reescrever",lambda: gerar(False))
    botao(f,"Simular resposta",lambda: gerar(True))
    frase.bind("<Return>",lambda e:gerar(True))
    saida = texto("",t.ACENTO,t.SUBTITULO)
    texto("A personagem lembra o assunto nesta sessão. Trocar os traços reinicia a conversa. São respostas por regras.",t.TEXTO_2)
    return painel
