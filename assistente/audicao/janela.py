import tkinter as tk
from tkinter import ttk, filedialog, simpledialog, messagebox
from concurrent.futures import ThreadPoolExecutor
from collections import Counter
import sqlite3
import numpy as np

from .sinal import Ouvido
from .palavras import Palavras
from .relatorio import mostrar
from .contexto import sintetizar
from .qualidade import Verificacao, sonda
from ..telas import Tela
from time import monotonic


def abrir(raiz, exemplos, indicador, pc=False, ouvir=None, consultar=None, guardar=None, contexto=None):
    from .fontes import entradas, Microfone, analisar_arquivo, sd, SaidasPC
    saidas = SaidasPC() if pc else None
    origem = "áudio do PC" if pc else "microfone"
    painel_origem = "PC" if pc else "microfone"
    def publicar(fonte=None):
        if contexto:
            contexto.atualizar(painel_origem, sintetizar(ouvido, fonte) if fonte else None)
    modelo = Palavras()
    fundo, painel, verde, branco = "#10161e", "#1b2531", "#83e4c5", "#edf2f7"
    tela = Tela(raiz, bg=fundo, padx=18, pady=14)
    prazo = perdas = 0

    def testar():
        nonlocal prazo, perdas
        if mic is None:
            estado.configure(text="Ligue a captura antes de testar.")
            return
        if ouvido.verificacao is not None:
            return
        if not messagebox.askokcancel("Testar captura", "Vou tocar três tons na saída padrão do Windows. "
                "Use volume baixo. O microfone só recebe os tons se o som chegar até ele.", parent=tela.winfo_toplevel()):
            return
        try:
            sd.play(sonda(), 16000)
        except (sd.PortAudioError, OSError, ValueError) as erro:
            estado.configure(text=str(erro))
            return
        ouvido.verificacao = Verificacao()
        perdas = mic.perdas
        prazo = monotonic()+3.4
        estado.configure(text="Teste em andamento · consultas automáticas suspensas")
    tela.title("Audição local · " + origem)
    tela.geometry("690x670")
    tela.minsize(610, 590)
    def rotulo(txt, cor=branco, tam=10):
        item = tk.Label(tela, text=txt, fg=cor, bg=fundo, font=("Segoe UI", tam),
                        anchor="w", justify="left", wraplength=590)
        item.pack(fill="x", pady=3)
        return item

    def botao(pai, nome, acao):
        b = tk.Button(pai, text=nome, command=acao, bg=painel, fg=branco, relief="flat",
                      font=("Segoe UI", 10), padx=9, pady=5)
        b.pack(side="left", padx=(0, 6))
        return b

    def barra():
        f = tk.Frame(tela, bg=fundo)
        f.pack(fill="x", pady=5)
        return f

    rotulo("Audição local · " + origem, verde, 18)
    rotulo("Escolha a saída em uso. Inclui todos os programas que tocam nela." if pc else
           "Analiso sons curtos. Posso aprender uma frase curta por exemplos.")
    fonte = ttk.Combobox(tela, state="readonly")
    fonte.pack(fill="x", pady=4)
    controles = barra()
    estado = rotulo("Captura desligada", verde, 11)
    medidor = tk.Canvas(tela, height=92, bg=painel, highlightthickness=0)
    medidor.pack(fill="x")
    leitura = rotulo("Intensidade e distribuição de frequências", "#afbece")
    sensibilidade = tk.Scale(tela, from_=-72, to=-12, orient="horizontal", label="Detectar acima de (dBFS)",
                             bg=fundo, fg=branco, troughcolor=painel, highlightthickness=0)
    sensibilidade.set(-42)
    sensibilidade.pack(fill="x")
    rotulo("Segmentos recentes   •   até 4 segundos cada", verde)
    lista = tk.Listbox(tela, bg=painel, fg=branco, relief="flat", font=("Segoe UI", 10), height=5)
    lista.pack(fill="both", expand=True)
    ensino = barra()
    selecao = ttk.Combobox(ensino, width=20, state="readonly")
    consultas = tk.BooleanVar(tela, False)
    if not pc:
        tk.Checkbutton(tela, variable=consultas, text="Consultar ao reconhecer agenda, agora, rotinas ou prioridade",
                       bg=fundo, fg=branco, selectcolor=painel, activebackground=fundo,
                       activeforeground=verde).pack(anchor="w")
    rotulo("Ensine pelo menos dois exemplos por consulta. Fechar esta janela interrompe a captura. Ensinar salva uma assinatura acústica.", "#afbece")
    ouvido = Ouvido()
    mic = tarefa = None
    dispositivos = {}
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="audio-local")

    def atualizar_nomes():
        nomes = sorted(Counter(n for n, _ in exemplos.amostras))
        selecao.configure(values=nomes)
        selecao.set(nomes[0] if nomes else "")

    def atualizar():
        nonlocal dispositivos
        try:
            dispositivos = saidas.entradas() if pc else entradas()
            fonte.configure(values=list(dispositivos))
            fonte.set(next(iter(dispositivos), "Nenhuma entrada encontrada"))
        except (sd.PortAudioError, OSError):
            estado.configure(text="Não consegui listar as entradas de áudio.")

    def registrar(inicio, duracao, descricao):
        lista.insert(0, f"{inicio:6.1f} s   ·   {duracao:.2f} s   ·   {descricao}")
        if lista.size() > 50:
            lista.delete(50, "end")
        lista.yview_moveto(0)

    def desenhar():
        medidor.delete("all")
        w = medidor.winfo_width() / len(ouvido.bandas)
        for i, valor in enumerate(ouvido.bandas):
            altura = np.clip(70 + 10*np.log10(valor+1e-10), 1, 86)
            medidor.create_rectangle(i*w, 90-altura, (i+1)*w-2, 90, fill=verde, outline="")
        pico = f"pico {ouvido.pico} Hz" if ouvido.nivel >= ouvido.limite else "abaixo do limiar"
        leitura.configure(text=f"{ouvido.nivel:.1f} dBFS   ·   {pico}   ·   {ouvido.total} segmentos   ·   {ouvido.tempo/50:.1f} s")

    def parar():
        nonlocal mic
        ouvido.verificacao = None
        if mic is not None:
            anterior, mic = mic, None
            try:
                anterior.fechar()
            except (sd.PortAudioError, OSError):
                messagebox.showerror("Áudio", "Falha ao liberar a entrada. Feche o programa.", parent=tela.winfo_toplevel())
            evento = ouvido.finalizar()
            if evento:
                registrar(*evento[:2], exemplos.identificar(evento[2]))
            publicar(origem)
            desenhar()
        indicador(False)
        estado.configure(text="Captura desligada", fg=verde)
        ligar.configure(text="Ligar " + origem)
        fonte.configure(state="readonly")
        arquivo.configure(state="normal")

    def alternar():
        nonlocal mic, ouvido
        if mic is not None:
            parar()
            return
        if fonte.get() not in dispositivos:
            atualizar()
            return
        try:
            capturar = saidas.abrir if pc else Microfone
            mic = capturar(*dispositivos[fonte.get()])
        except (sd.PortAudioError, OSError, ValueError) as erro:
            estado.configure(text=f"Não consegui iniciar. Confira a entrada e a permissão do Windows. {erro}")
            return
        ouvido = Ouvido(sensibilidade.get(),exemplos)
        publicar()
        lista.delete(0, "end")
        estado.configure(text="● Captura ligada   ·   processamento local", fg="#ffb899")
        ligar.configure(text="Desligar " + origem)
        fonte.configure(state="disabled")
        arquivo.configure(state="disabled")
        indicador(True)

    def importar():
        nonlocal tarefa
        caminho = filedialog.askopenfilename(parent=tela.winfo_toplevel(), title="Analisar arquivo local",
                    filetypes=[("Áudio e vídeo", "*.wav *.flac *.ogg *.opus *.mp3 *.mp4 *.mkv *.webm *.mov *.avi *.aac *.m4a"), ("Arquivos", "*.*")])
        if caminho:
            publicar()
            for b in (ligar, arquivo, ensinar, esquecer, painel_analise):
                b.configure(state="disabled")
            estado.configure(text="Analisando o arquivo local…")
            tarefa = pool.submit(analisar_arquivo, caminho, sensibilidade.get(), exemplos)

    def gravar(vetor=None):
        if vetor is None:
            vetor = ouvido.ultimo
        if vetor is None:
            estado.configure(text="Aguarde um segmento terminar antes de ensinar.")
            return
        nome = simpledialog.askstring("Ensinar", "Qual o nome deste segmento?", parent=tela.winfo_toplevel())
        if nome:
            try:
                exemplos.ensinar(nome, vetor)
                atualizar_nomes()
                registrar(ouvido.tempo/50, 0, "Exemplo salvo · " + nome)
            except (sqlite3.Error, ValueError) as erro:
                messagebox.showerror("Exemplo", str(erro), parent=tela.winfo_toplevel())

    def remover():
        nome = selecao.get()
        if nome and messagebox.askyesno("Esquecer", f"Remover todos os exemplos de {nome}?", parent=tela.winfo_toplevel()):
            exemplos.esquecer(nome)
            atualizar_nomes()
            lista.delete(0, "end")

    def acompanhar():
        nonlocal tarefa, ouvido, timer
        if tarefa and tarefa.done():
            try:
                ouvido, segmentos = tarefa.result()
                publicar("Arquivo local no painel " + painel_origem)
                lista.delete(0, "end")
                for registro in segmentos:
                    registrar(*registro)
                estado.configure(text=f"Arquivo · {ouvido.tempo/50:.1f} s · {ouvido.ativos/50:.1f} s acima do limiar · captura desligada")
                desenhar()
            except (OSError, ValueError, RuntimeError, KeyError, TypeError) as erro:
                ouvido = Ouvido()
                lista.delete(0, "end")
                estado.configure(text=f"Falha na leitura. {erro}")
            tarefa = None
            for b in (ligar, arquivo, ensinar, esquecer, painel_analise):
                b.configure(state="normal")
        if mic is not None:
            ouvido.limite = sensibilidade.get()
            try:
                for a, b, vetor in mic.consumir(ouvido):
                    publicar(origem)
                    sugestao = modelo.sugerir(vetor, exemplos)
                    descricao = exemplos.identificar(vetor)
                    if sugestao:
                        descricao += " · hipótese: " + sugestao
                    registrar(a, b, descricao)
                    if not pc and consultas.get() and ouvir and ouvido.verificacao is None:
                        pedido = exemplos.consulta(vetor)
                        if pedido:
                            ouvir(pedido)
                desenhar()
                if ouvido.verificacao and monotonic() >= prazo:
                    estado.configure(text=ouvido.verificacao.resultado(mic.perdas-perdas))
                    ouvido.verificacao = None
                elif mic.perdas and not ouvido.verificacao:
                    estado.configure(text=f"● Captura ligada · {mic.perdas} avisos de captura")
            except (RuntimeError, OSError, sd.PortAudioError):
                parar()
                estado.configure(text="Entrada interrompida. Selecione o microfone novamente.")
        timer = tela.after(80, acompanhar)

    def liberar(evento):
        nonlocal mic
        if evento.widget is not tela:
            return
        tela.after_cancel(timer)
        publicar()
        pool.shutdown(wait=False, cancel_futures=True)
        try:
            if mic is not None:
                anterior, mic = mic, None
                anterior.fechar()
        finally:
            if saidas:
                saidas.fechar()
            indicador(False)

    ligar = botao(controles, "Ligar " + origem, alternar)
    arquivo = botao(controles, "Abrir áudio ou vídeo", importar)
    painel_analise = botao(controles, "Analisar sessão",
                           lambda: mostrar(tela, ouvido, exemplos, modelo, gravar, consultar, guardar))
    botao(controles, "Testar tons", testar)
    ensinar = botao(ensino, "Ensinar último som", gravar)
    selecao.pack(side="left", padx=5)
    esquecer = botao(ensino, "Esquecer exemplos", remover)
    atualizar()
    atualizar_nomes()
    timer = tela.after(80, acompanhar)
    tela.bind("<Destroy>", liberar)
    return tela, tela.destroy
