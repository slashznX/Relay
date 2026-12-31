"""Painel de apoio temporário. Nenhuma mensagem externa é executada."""
from queue import Empty
from time import monotonic
import tkinter as tk
from tkinter.scrolledtext import ScrolledText

from . import Pausa, sugerir
from .leitor import Leitor
from ..pesquisa import consultar
from ..telas import Tela


def abrir(raiz, central, executor, guardar):
    fundo, cor, verde = "#0f1419", "#e8edf4", "#7ee8c7"
    tela = Tela(raiz, bg=fundo, padx=12, pady=8)
    tela.title("Apoio à conversa")
    estilo = dict(bg="#1a2332", fg=cor, insertbackground=verde, relief="flat",
                  font=("Segoe UI", 11))
    leitor = timer = busca = timer_busca = None
    pausa = Pausa()
    limite = 0

    def rotulo(texto, destaque=False):
        w = tk.Label(tela, text=texto, bg=fundo, fg=verde if destaque else cor,
                     font=("Segoe UI", 10), justify="left", wraplength=480, anchor="w")
        w.pack(fill="x", pady=4)
        return w

    def barra():
        linha = tk.Frame(tela, bg=fundo)
        linha.pack(fill="x", pady=4)
        return linha

    def botao(pai, texto, fn):
        b = tk.Button(pai, text=texto, command=fn, bg="#232d3f", fg=verde,
                      padx=8, pady=5, relief="flat", cursor="hand2")
        b.pack(side="left", padx=(0, 5))
        return b

    def escrever(w, texto):
        w.config(state="normal")
        w.delete("1.0", "end")
        w.insert("1.0", texto)
        w.config(state="disabled")

    def mensagem():
        return entrada.get("1.0", "end-1c").strip()

    def analisar():
        ajuda = sugerir(central.perfil, mensagem())
        escrever(saida, "\n\n".join((ajuda.sugestao, *ajuda.fontes)))
        pista.config(text="Tema sugerido para conferir · " + ajuda.pesquisa if ajuda.pesquisa else "")

    def parar(aviso="Leitura desligada."):
        nonlocal leitor, timer, pausa
        if timer is not None:
            tela.after_cancel(timer)
            timer = None
        if leitor:
            leitor.parar()
            leitor = None
            escrever(entrada, "")
            escrever(saida, "")
            pista.config(text="")
        pausa = Pausa()
        entrada.config(state="normal")
        campo.config(state="disabled")
        iniciar.config(state="normal")
        estado.config(text=aviso)

    def receber(prazo):
        nonlocal timer
        timer = None
        try:
            dados = leitor.respostas.get_nowait()
        except Empty:
            if monotonic() >= prazo:
                parar("O controle não respondeu. Cole o texto manualmente.")
            else:
                timer = tela.after(100, receber, prazo)
            return
        if not dados:
            parar("Controle indisponível. Selecione texto simples ou cole a mensagem.")
            return
        if getattr(leitor, "mudou_conversa", False):
            parar("Conversa mudou. Selecione novamente.")
            return
        texto, versao = dados["texto"], dados["versao"]
        if pausa.anterior != (texto, versao):
            escrever(entrada, texto)
            escrever(saida, "")
            pista.config(text="")
        if pausa.pronta(texto, versao, monotonic()):
            analisar()
        campo.config(state="normal")
        modo = "texto" if versao is None else "texto e atividade do campo"
        estado.config(text=f"Leitura ativa · {modo} · {max(0, int(limite-monotonic()))} s restantes")
        timer = tela.after(900, ler, "ler")

    def ler(acao):
        nonlocal timer
        timer = None
        if monotonic() >= limite or not tela.winfo_ismapped():
            parar("Leitura encerrada. Selecione novamente para continuar.")
            return
        leitor.pedir(acao)
        receber(monotonic()+4)

    def selecionar(acao, segundos=5):
        nonlocal leitor, timer, limite, pausa
        if segundos == 5:
            if not leitor:
                try:
                    leitor = Leitor()
                except (OSError, AttributeError):
                    parar("Leitor do Windows indisponível. Use a opção de colar o texto.")
                    return
                limite = monotonic()+600
            elif timer is not None:
                tela.after_cancel(timer)
            pausa = Pausa()
            iniciar.config(state="disabled")
            campo.config(state="disabled")
        if segundos:
            alvo = "o texto" if acao == "texto" else "o campo de resposta"
            estado.config(text=f"Deixe o ponteiro sobre {alvo} em {segundos} s. Parar cancela.")
            timer = tela.after(1000, selecionar, acao, segundos-1)
        else:
            ler(acao)

    def pesquisar():
        nonlocal busca
        termo = consulta.get().strip()
        if not central.online:
            escrever(resultado, "Rede desligada. Use /rede ligar na conversa antes de abrir o painel.")
        elif not 2 <= len(termo) <= 100:
            escrever(resultado, "Digite apenas o tema público, entre 2 e 100 caracteres.")
        else:
            pesquisar_btn.config(state="disabled")
            escrever(resultado, "Consultando a Wikipédia…")
            busca = executor.submit(consultar, termo)
            aguardar()

    def aguardar():
        nonlocal timer_busca
        timer_busca = None
        if not busca.done():
            timer_busca = tela.after(150, aguardar)
            return
        pesquisar_btn.config(state="normal")
        try:
            itens = busca.result()
            escrever(resultado, "\n\n".join("\n".join(i) for i in itens[:3]) or "Sem resultados.")
        except Exception:
            escrever(resultado, "Não consegui consultar a Wikipédia.")

    def revisar():
        trecho = mensagem()
        if trecho:
            parar()
            guardar(trecho)

    def destruir(evento):
        if evento.widget is tela:
            for agendado in (timer, timer_busca):
                if agendado is not None:
                    tela.after_cancel(agendado)
            if leitor:
                leitor.parar()
            if busca:
                busca.cancel()

    rotulo("Cole uma mensagem ou aponte um texto ou legenda acessível do Windows. "
           "Use com consentimento. A leitura dura até 10 minutos. Nenhuma resposta é enviada.")
    linha = barra()
    iniciar = botao(linha, "Apontar texto", lambda: selecionar("texto"))
    campo = botao(linha, "Apontar campo", lambda: selecionar("campo"))
    campo.config(state="disabled")
    botao(linha, "Parar", parar)
    estado = rotulo("Leitura desligada.", True)
    rotulo("O campo opcional serve para detectar 5 s de pausa. O leitor local compara "
           "o rascunho sem salvá-lo. Escolha somente o campo da conversa.")
    entrada = ScrolledText(tela, wrap="word", width=34, height=3, **estilo)
    entrada.pack(fill="x")
    linha = barra()
    botao(linha, "Sugerir resposta", analisar)
    botao(linha, "Revisar para guardar", revisar)
    rotulo("Sugestão e referências privadas", True)
    saida = ScrolledText(tela, wrap="word", width=34, height=5, state="disabled", **estilo)
    saida.pack(fill="x")
    pista = rotulo("")
    rotulo("Somente o termo digitado abaixo será enviado à Wikipédia ao clicar.")
    linha = barra()
    pesquisar_btn = botao(linha, "Pesquisar", pesquisar)
    consulta = tk.Entry(linha, **estilo)
    consulta.pack(fill="x", expand=True, ipady=4)
    resultado = ScrolledText(tela, wrap="word", width=34, height=3, state="disabled", **estilo)
    resultado.pack(fill="x")
    tela.bind("<Destroy>", destruir, add="+")
    tela.grab_set()
    return tela
