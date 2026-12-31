import tkinter as tk
from tkinter import messagebox
from pathlib import Path
from time import monotonic
from .fala import Voz
from .discord.cliente import ErroDiscord
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from tkinter.scrolledtext import ScrolledText
from .central import Central, destino
from .celular.painel import Painel, devolver
from .telas import GestorTelas, Tela, Rolagem


def abrir(pasta, intervalo=60000):
    central = Central(pasta)
    perfil = central.perfil
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="integracoes")
    ocupado = False
    consulta = None
    leituras = ThreadPoolExecutor(max_workers=2, thread_name_prefix="consultas")
    janela = tk.Tk()
    janela.title("Assistente pessoal • Central local")
    # Escala para telas com DPI alto (Windows).
    try:
        dpi = janela.winfo_fpixels("1i")
        escala = max(1.0, dpi / 96.0)
        if abs(escala - 1.0) > 0.05:
            janela.tk.call("tk", "scaling", escala)
    except tk.TclError:
        pass
    # Memória do tamanho da janela.
    from pathlib import Path as _Path
    import json as _json
    _arquivo_tamanho = _Path(pasta) / "ui.json"
    _geometria = "1080x720"
    try:
        _dados_ui = _json.loads(_arquivo_tamanho.read_text(encoding="utf-8"))
        if isinstance(_dados_ui, dict) and "geometria" in _dados_ui:
            _geometria = _dados_ui["geometria"]
    except (OSError, ValueError):
        pass
    janela.geometry(_geometria)
    janela.minsize(720, 480)
    janela.maxsize(1920, 1200)
    fundo, painel, verde, branco = "#0f1419", "#1a2332", "#7ee8c7", "#e8edf4"
    janela.configure(bg=fundo, padx=20, pady=20)
    menu = Rolagem(janela, 200)
    menu.pack(side="left", fill="y", padx=(0, 20))
    lateral = tk.Frame(menu.tela, bg=fundo)
    menu.montar(lateral)
    principal = tk.Frame(janela, bg=fundo)
    principal.pack(side="left", fill="both", expand=True)
    gestor = GestorTelas(janela, principal, ao_voltar=lambda: campo.focus_set())
    def rotulo(txt, cor, tamanho):
        tk.Label(principal, text=txt, fg=cor, bg=fundo, font=("Segoe UI", tamanho),
                 anchor="w").pack(fill="x", pady=3)
    cabecalho = tk.Frame(principal, bg=fundo)
    cabecalho.pack(fill="x")
    def alternar_menu():
        if menu.winfo_manager():
            menu.pack_forget()
        else:
            menu.pack(side="left", fill="y", padx=(0, 16), before=principal)

    tk.Button(cabecalho, text="☰  Menu", bg=painel, fg=branco, relief="flat",
              command=alternar_menu, padx=10, pady=4).pack(side="left")
    tk.Label(lateral, text="●   LOCAL", fg=verde, bg=fundo, anchor="w",
             font=("Segoe UI", 10, "bold")).pack(fill="x", pady=6)
    rede = tk.Button(cabecalho, text="Rede desligada  ·  Ligar", bg=painel, fg=verde,
                     relief="flat", cursor="hand2", padx=10, pady=4,
                     command=lambda: enviar(comando="/rede desligar" if central.online else "/rede ligar"))
    rede.pack(side="right")
    paineis = {}
    botoes_audio = {}
    exemplos = None
    voz = Voz()
    falar_respostas = False
    ultima_consulta = 0.

    def consulta_sonora(comando):
        nonlocal ultima_consulta
        if (ocupado or voz.ocupada() or monotonic()-ultima_consulta < 6 or campo.get().strip()
                or janela.grab_current() is not None or perfil.pendente or perfil.exclusao or perfil.edicao
                or central.convites.pendente or perfil.recordacoes.convite or any(getattr(m, "pendente", None)
                or getattr(m, "_pendente", None) for m in central.modulos.values())):
            return
        if comando in ("/agenda hoje", "/plano agora", "/rotina hoje", "O que devo fazer agora?"):
            ultima_consulta = monotonic()
            enviar(comando=comando, falado=True)

    def abrir_audio(pc):
        nonlocal exemplos
        if pc in paineis and paineis[pc].winfo_exists():
            paineis[pc].deiconify()
            paineis[pc].lift()
            return
        def indicador(ativo):
            botao_audio = botoes_audio[pc]
            if botao_audio.winfo_exists():
                nome = "Som do PC" if pc else "Microfone"
                botao_audio.configure(text=("● " if ativo else "") + nome, fg="#ffc875" if ativo else verde)
                ativos = [b["text"][2:] for b in botoes_audio.values() if b["text"].startswith("● ")]
                janela.title("Assistente pessoal • " + ("Captando " + ", ".join(ativos) if ativos else "Central local"))
            if pc in paineis and not paineis[pc].winfo_exists():
                paineis.pop(pc)
        try:
            from .audicao.janela import abrir as abrir_ouvido
            from .audicao.exemplos import Exemplos
            if exemplos is None:
                exemplos = Exemplos(Path(pasta))
            paineis[pc], _ = abrir_ouvido(janela, exemplos, indicador, pc, consulta_sonora,
                                          lambda cmd: enviar(comando=cmd), novo_momento, central.som)
        except (ImportError, OSError, RuntimeError, sqlite3.Error) as erro:
            mostrar("Ela", f"Áudio indisponível. Confira docs/AUDICAO.md. {erro}")

    def falar(texto):
        try:
            voz.falar(texto)
        except (OSError, RuntimeError):
            status.configure(text="Falha ao iniciar a voz local do Windows.")

    def alternar_voz():
        nonlocal falar_respostas
        falar_respostas = not falar_respostas
        botao_voz.configure(text="Voz ligada" if falar_respostas else "Ligar voz",
                            fg="#ffc875" if falar_respostas else verde)
        if falar_respostas:
            falar("Voz ligada. Vou ler as respostas locais em voz alta.")
        else:
            voz.parar()

    botao_voz = tk.Button(cabecalho, text="Ligar voz", command=alternar_voz, bg=painel,
                          fg=verde, relief="flat", cursor="hand2", padx=8, pady=4)
    botao_voz.pack(side="right", padx=4)
    def grupo_menu(titulo, aberto=False):
        bloco = tk.Frame(lateral, bg=fundo)
        bloco.pack(fill="x", pady=(4, 0))
        itens = tk.Frame(bloco, bg=fundo)
        def alternar():
            if itens.winfo_manager():
                itens.pack_forget()
                cab.configure(text="›   " + titulo)
            else:
                itens.pack(fill="x")
                cab.configure(text="−   " + titulo)
        cab = tk.Button(bloco, text="›   "+titulo, command=alternar, fg=verde, bg=fundo,
                        anchor="w", cursor="hand2", relief="flat", font=("Segoe UI", 10, "bold"))
        cab.pack(fill="x")
        if aberto:
            alternar()
        return itens

    som = grupo_menu("Voz e áudio")
    def abrir_estudio():
        from .estudio.servico import abrir_modulo
        abrir_modulo("assistente.estudio")
    tk.Button(som, text="Abrir Estúdio", command=abrir_estudio, bg=painel, fg=verde,
              relief="flat", cursor="hand2", pady=5).pack(fill="x")
    for pc, nome in ((True, "Som do PC"), (False, "Microfone")):
        botoes_audio[pc] = tk.Button(som, text=nome, command=lambda p=pc: abrir_audio(p),
                                    bg=painel, fg=verde, relief="flat", cursor="hand2", padx=8, pady=4)
        botoes_audio[pc].pack(fill="x", pady=1)
    rotulo("Conversa", branco, 19)
    atalhos = grupo_menu("Memória")

    def botao(pai, nome, acao, destaque=False):
        return tk.Button(pai, text=nome, command=acao, font=("Segoe UI", 10, "bold"),
                         bg=verde if destaque else painel, fg=fundo if destaque else branco,
                         activebackground="#b9f4df", activeforeground=fundo,
                         cursor="hand2", relief="flat", padx=8, pady=6)

    dica = "Enter para enviar    ·    /ajuda para ver os comandos"
    status = tk.Label(principal, text=dica, bg=fundo, fg="#9aa8ba", anchor="w",
                     font=("Segoe UI", 10), padx=4, pady=6)
    status.pack(side="bottom", fill="x")
    barra = tk.Frame(principal, bg=painel, padx=12, pady=10)
    barra.pack(side="bottom", fill="x", pady=(8, 0))
    campo = tk.Entry(barra, bg=painel, fg=branco, insertbackground=verde,
                     relief="flat", font=("Segoe UI", 12), highlightthickness=2,
                     highlightbackground="#2a3648", highlightcolor=verde)
    campo.pack(side="left", fill="x", expand=True, ipady=6, padx=(4, 8))
    chat = ScrolledText(principal, bg=painel, fg=branco, wrap="word", relief="flat",
                        padx=18, pady=14, font=("Segoe UI", 12), state="disabled",
                        borderwidth=0, highlightthickness=0)
    chat.pack(fill="both", expand=True, pady=(12, 8))
    chat.tag_configure("Ela", foreground=verde, font=("Segoe UI", 12, "bold"))
    chat.tag_configure("Você", foreground="#b8baff", font=("Segoe UI", 12, "bold"))
    chat.tag_configure("Agenda", foreground="#ffc875", font=("Segoe UI", 12, "bold"))
    chat.tag_configure("erro", foreground="#ff7a85", font=("Segoe UI", 12, "bold"))
    chat.tag_configure("aviso", foreground="#ffc875", font=("Segoe UI", 12, "bold"))
    # Blocos de mensagem (balões leves)
    chat.tag_configure("bloco-voce", background="#1f2a3a", lmargin1=14, lmargin2=14,
                       rmargin=14, spacing1=6, spacing3=6, relief="flat")
    chat.tag_configure("bloco-ela", background="#162230", lmargin1=14, lmargin2=14,
                       rmargin=14, spacing1=6, spacing3=6, relief="flat")
    chat.tag_configure("bloco-erro", background="#2a1a1f", lmargin1=14, lmargin2=14,
                       rmargin=14, spacing1=6, spacing3=6, relief="flat")
    chat.tag_configure("vazio", foreground="#6b7a8f", font=("Segoe UI", 11, "italic"))

    def mostrar(autor, mensagem, cor=None):
        chat.configure(state="normal")
        bloco = "bloco-erro" if cor == "erro" else ("bloco-voce" if autor == "Você" else "bloco-ela")
        tag = cor if cor else autor
        chat.insert("end", "\n", (bloco,))
        chat.insert("end", autor + "   ", (tag, bloco))
        chat.insert("end", mensagem + "\n", (tag, bloco) if cor else (bloco,))
        chat.insert("end", "\n", None)
        chat.configure(state="disabled")
        chat.see("end")

    def silencio():
        nonlocal timer
        if not ocupado and not gestor.pilha and not campo.get().strip() and janela.grab_current() is None:
            try:
                pergunta = central.iniciativa()
            except sqlite3.Error:
                pergunta = None
            if pergunta:
                mostrar("Ela", pergunta)
        timer = janela.after(intervalo, silencio)

    def reiniciar_timer():
        nonlocal timer
        janela.after_cancel(timer)
        timer = janela.after(intervalo, silencio)
        campo.focus_set()

    def acompanhar_voz():
        nonlocal timer_voz
        if voz.processo and voz.processo.poll() is not None:
            if voz.processo.returncode:
                status.configure(text="Falha na síntese de voz. Confira a saída e a opção de voz.")
            voz.processo = None
            voz.liberar = monotonic()+1
        timer_voz = janela.after(200 if voz.processo else 1000, acompanhar_voz)

    def avisar():
        nonlocal timer_agenda
        if not ocupado and not gestor.pilha and janela.grab_current() is None:
            try:
                avisos = central.agenda.avisos()
                for aviso in avisos:
                    mostrar("Agenda", aviso)
                if avisos:
                    if falar_respostas:
                        falar("Lembrete. " + ". ".join(avisos))
                    else:
                        janela.deiconify()
                        janela.lift()
            except sqlite3.Error:
                status.configure(text="Agenda indisponível. Tentando novamente em breve.")
        timer_agenda = janela.after(5000, avisar)

    def interromper():
        nonlocal ocupado, consulta, timer_resposta
        if not consulta:
            return
        consulta[0].cancel()
        consulta = None
        if timer_resposta is not None:
            janela.after_cancel(timer_resposta)
            timer_resposta = None
        ocupado = False
        parar_consulta.pack_forget()
        mostrar("Ela", "Parei de esperar. Uma consulta já enviada pode terminar no servidor. Vou ignorar a resposta.")
        status.configure(text=dica)
        campo.focus_set()

    parar_consulta = tk.Button(cabecalho, text="Parar espera", command=interromper,
                              relief="flat", bg=painel, fg="#ffc875")

    def entregar(futuro, apagar, autor, remoto=None):
        nonlocal ocupado, timer_resposta, consulta
        timer_resposta = None
        if not futuro.done():
            timer_resposta = janela.after(12, entregar, futuro, apagar, autor, remoto)
            return
        ocupado = False
        if consulta:
            if consulta[1] == "/pesquisa":
                central.modulos["/pesquisa"].resultados = consulta[2].resultados
            consulta = None
            parar_consulta.pack_forget()
        status.configure(text=dica)
        try:
            resposta = futuro.result()
            rede.configure(text="Rede ligada  ·  Desligar" if central.online else "Rede desligada  ·  Ligar",
                           fg="#ffc875" if central.online else verde)
            if apagar:
                chat.configure(state="normal")
                chat.delete("1.0", "end")
                chat.insert("end", "\n  " + "◌  Nenhuma mensagem. Digite abaixo ou use o menu.\n", "vazio")
            mostrar(autor, resposta)
            if falar_respostas and not remoto and autor in ("Ela", "Agenda", "Plano", "Rotina", "Diario"):
                falar(resposta)
            if remoto:
                if autor in ("Pc", "Acao", "Plano"):
                    resposta += "\nSe houver uma prévia, confirme diretamente no PC."
                devolver(remoto, resposta)
        except (ValueError, OSError, sqlite3.Error) as erro:
            mostrar("Ela", str(erro), cor="erro")
            if remoto:
                devolver(remoto, "Confira o erro na tela do PC.")
        except Exception as erro:
            central.cancelar()
            mostrar("Ela", f"Falha inesperada ({type(erro).__name__}). Confira o resultado antes de repetir.", cor="erro")
            if remoto:
                devolver(remoto, "Falha. Confira o PC antes de repetir.")
        reiniciar_timer()

    def enviar(event=None, comando=None, remoto=None, falado=False):
        nonlocal ocupado, consulta
        if ocupado and consulta and comando == "/cancelar":
            interromper()
            return
        if ocupado:
            status.configure(text="Ainda estou processando. Seu rascunho continua no campo.")
            return
        texto = comando or campo.get().strip()
        if not texto:
            return
        if not comando:
            campo.delete(0, "end")
        mostrar("Celular" if remoto else "Som reconhecido" if falado else "Você", texto)
        nome, pedido = destino(texto)
        apagar = nome == "/limpar" or bool(perfil.exclusao and texto.casefold() == "/confirmar")
        autor = nome[1:].capitalize() if nome in central.modulos else "Ela"
        ocupado = True
        try:
            from .estado_ui import rotulo_status, CARREGANDO
            status.configure(text=rotulo_status(CARREGANDO))
        except Exception:
            status.configure(text="Processando…")
        # Consultas de leitura recebem uma cópia isolada. Cancelar nunca repete envios.
        modulo = central.modulos.get(nome)
        wiki = (pedido.casefold() == "/pesquisa confirmar" and modulo.pendente
                and modulo.pendente[1] == "wiki")
        if central.online and not remoto and (wiki or pedido.casefold().startswith("/conector consultar ")):
            from copy import copy
            leitura = copy(modulo)
            leitura.online = True
            if wiki:
                leitura.resultados = []
            central.cancelar()
            futuro = leituras.submit(leitura.executar, pedido)
            consulta = (futuro, nome, leitura)
            parar_consulta.pack(side="left", padx=5)
        else:
            futuro = executor.submit(central.responder, texto)
        entregar(futuro, apagar, autor, remoto)

    telefone = Painel(janela, lambda: ocupado, lambda p: enviar(comando=p.texto, remoto=p))

    def montar_plano():
        if gestor.mostrar_existente("Planejar"):
            return
        if ocupado:
            return
        from .planejamento.janela import abrir as abrir_planos
        central.cancelar()
        abrir_planos(janela, lambda cmd: enviar(comando=cmd))

    def editar_sequencias():
        if gestor.mostrar_existente("Sequências"):
            return
        if ocupado:
            return
        from .planejamento.editor import abrir as abrir_editor
        central.cancelar()
        try:
            abrir_editor(janela, central.modulos["/fluxo"].nomes(), lambda cmd: enviar(comando=cmd))
        except sqlite3.Error:
            mostrar("Ela", "Não consegui consultar as sequências. Confira a agenda local.")

    def atalhos_pc():
        if gestor.mostrar_existente("Atalhos locais"):
            return
        if not ocupado:
            from .computador.acoes import configurar
            central.cancelar()
            configurar(janela, Path(pasta))

    def novo_momento(inicial=""):
        if gestor.mostrar_existente("Guardar momento"):
            return
        if ocupado:
            return
        central.cancelar()
        dialogo = Tela(janela, bg=fundo, padx=20, pady=16)
        dialogo.title("Guardar momento")
        dialogo.transient(janela)
        corpo = tk.Frame(dialogo, bg=fundo)
        corpo.pack(fill="both", expand=True)
        corpo.columnconfigure(0, weight=1)
        corpo.rowconfigure(1, weight=1)

        def titulo(linha, texto):
            tk.Label(corpo, text=texto, fg=branco, bg=fundo, font=("Segoe UI", 10, "bold")
                     ).grid(row=linha, column=0, sticky="w", pady=(6, 4))

        estilo = dict(bg=painel, fg=branco, insertbackground=verde, relief="flat",
                      font=("Segoe UI", 11))
        titulo(0, "O que aconteceu?")
        relato = tk.Text(corpo, height=4, width=50, wrap="word", padx=9, pady=8, **estilo)
        relato.grid(row=1, column=0, sticky="nsew")
        if inicial:
            relato.insert("1.0", inicial)

        def entrada(linha, nome):
            titulo(linha, nome)
            item = tk.Entry(corpo, **estilo)
            item.grid(row=linha+1, column=0, sticky="ew", ipady=5)
            return item

        pessoas = entrada(2, "Pessoas  •  separe os nomes por vírgula")
        lugar = entrada(4, "Lugar")
        data = entrada(6, "Quando  •  hoje, ontem, DD/MM/AAAA ou em branco")
        juntos = tk.BooleanVar(dialogo)
        tk.Checkbutton(corpo, text="Compartilhei esse momento com a assistente",
                       variable=juntos, bg=fundo, fg=verde, selectcolor=painel,
                       activebackground=fundo, activeforeground=branco, font=("Segoe UI", 10)
                       ).grid(row=8, column=0, sticky="w", pady=(10, 0))
        aviso = tk.Label(corpo, text="Só o relato é obrigatório.", fg="#9aa8ba", bg=fundo,
                         wraplength=410, justify="left", font=("Segoe UI", 10))
        aviso.grid(row=9, column=0, sticky="w", pady=6)

        def fechar(event=None):
            dialogo.destroy()
            reiniciar_timer()

        def salvar(event=None):
            texto = relato.get("1.0", "end-1c").strip()
            try:
                if not texto:
                    raise ValueError("Conte o que aconteceu antes de guardar.")
                resposta = perfil.guardar_momento(texto, pessoas.get().strip(), lugar.get().strip(),
                                                  data.get().strip(), juntos.get(),
                                                  origem="análise local" if inicial else "relato")
            except (ValueError, OSError) as erro:
                aviso.configure(text=str(erro), fg="#ffaca3")
                return
            mostrar("Ela", resposta)
            fechar()

        acoes = tk.Frame(corpo, bg=fundo)
        acoes.grid(row=10, column=0, sticky="e")
        botao(acoes, "Cancelar", fechar).pack(side="left", padx=8)
        botao(acoes, "Guardar", salvar, True).pack(side="left")
        dialogo.protocol("WM_DELETE_WINDOW", fechar)
        dialogo.bind("<Escape>", fechar)
        relato.bind("<Control-Return>", salvar)
        dialogo.update_idletasks()
        dialogo.minsize(dialogo.winfo_reqwidth(), dialogo.winfo_reqheight())
        dialogo.grab_set()
        relato.focus_set()

    botao(atalhos, "+ Guardar momento", novo_momento, True).pack(fill="x")
    botao(atalhos, "Perfil atual", lambda: enviar(comando="/perfil")).pack(fill="x", pady=2)
    for nome, comando in (("Lembrar", "/lembrar"), ("Pessoas", "/pessoas"),
                          ("Lugares", "/lugares"), ("Juntos", "/juntos")):
        botao(atalhos, nome, lambda c=comando: enviar(comando=c)).pack(fill="x", pady=1)
    def atalhos_conectores():
        if gestor.mostrar_existente("Conectores"):
            return
        if ocupado:
            return
        central.cancelar()
        from .integracoes import configurar
        configurar(janela, Path(pasta))

    def resenha():
        if ocupado or gestor.mostrar_existente("Resenha"):
            return
        from .discord.painel_resenha import abrir as abrir_resenha
        central.cancelar()
        abrir_resenha(janela)

    def configurar_bot():
        if gestor.mostrar_existente("Discord • credencial temporária"):
            return
        if ocupado:
            return
        central.cancelar()
        tela = Tela(janela, bg=fundo, padx=20, pady=16)
        tela.title("Discord • credencial temporária")
        tela.grab_set()
        tk.Label(tela, text="Token do bot para esta sessão", font=("Segoe UI", 16, "bold"),
                 bg=fundo, fg=verde).pack(anchor="w")
        tk.Label(tela, text="Nunca use senha pessoal. Deixe vazio para remover.\n"
                            "OK encerra a demonstração. A credencial fica só na memória da sessão.",
                 font=("Segoe UI", 10), bg=fundo, fg=branco, justify="left").pack(anchor="w", pady=(4, 10))
        campo_token = tk.Entry(tela, show="*", bg=painel, fg=branco, insertbackground=verde,
                               relief="flat", font=("Segoe UI", 11), width=52)
        campo_token.pack(fill="x", ipady=5)

        def salvar(evento=None):
            token = campo_token.get().strip()
            tela.destroy()
            try:
                mostrar("Discord", central.modulos["/discord"].configurar(token))
            except ErroDiscord as erro:
                mostrar("Discord", str(erro))
            reiniciar_timer()

        acoes = tk.Frame(tela, bg=fundo)
        acoes.pack(fill="x", pady=(12, 0))
        botao(acoes, "Cancelar", lambda: (tela.destroy(), reiniciar_timer())).pack(side="left", padx=(0, 8))
        botao(acoes, "Salvar", salvar, True).pack(side="left")
        campo_token.bind("<Return>", salvar)
        tela.bind("<Escape>", lambda e: (tela.destroy(), reiniciar_timer()))
        campo_token.focus_set()

    def gerenciar_pastas():
        if gestor.mostrar_existente("Pastas autorizadas"):
            return
        if ocupado:
            return
        from .computador.permissoes import abrir as abrir_pastas
        central.cancelar()
        abrir_pastas(janela, Path(pasta))

    def apoio_conversa():
        if ocupado or gestor.mostrar_existente("Apoio à conversa"):
            return
        from .apoio.painel import abrir as abrir_apoio
        central.cancelar()
        abrir_apoio(janela, central, leituras, novo_momento)

    def repousar():
        if ocupado or gestor.pilha or gestor.rascunhos or campo.get().strip():
            status.configure(text="Termine o pedido, feche os painéis e guarde seu rascunho antes de sair.")
            return
        if messagebox.askokcancel("Segundo plano",
                "Encerrar a conversa e ficar só com os avisos? O histórico da tela e as prévias "
                "serão descartados. Use Ctrl+Alt+J ou Estúdio → Meu PC → Abrir assistente.", parent=janela):
            janela.segundo_plano = True
            janela.destroy()

    for grupo, opcoes in (
        ("SESSÃO", [("Apoio à conversa", apoio_conversa), ("Segundo plano", repousar), ("Onde paramos?", "Onde paramos?"),
                    ("Resumo do dia", "resuma meu dia"), ("Equipe local", "/equipe")]),
        ("PESSOAL", [("Sequências", editar_sequencias), ("Minha história", "/historia"), ("Diário da semana", "/diario semana"), ("Agenda", "/agenda"),
                     ("Planejar", montar_plano), ("Tarefas abertas", "/agenda listar"), ("Rotinas", "/rotina")]),
        ("CONEXÕES", [("Pesquisar na web", "/pesquisa ajuda"), ("Celular", telefone.abrir), ("Meu computador", "/pc"),
                      ("Aplicativos e sites", atalhos_pc), ("Pastas autorizadas", gerenciar_pastas),
                      ("Discord", "/discord"), ("Resenha", resenha), ("Configurar bot", configurar_bot), ("Conectores", atalhos_conectores),
                      ("WhatsApp", "/whatsapp")]),
        ("CONVERSA", [("Ajuda", "/ajuda"), ("Cancelar ação", "/cancelar"),
                      ("Limpar tela", "/limpar")])):
        itens = grupo_menu(grupo.capitalize(), grupo in ("SESSÃO", "PESSOAL"))
        for titulo, cmd in opcoes:
            item = botao(itens, titulo, cmd if callable(cmd) else lambda c=cmd: enviar(comando=c))
            item.configure(anchor="w", width=18, pady=4, font=("Segoe UI", 10), bg=fundo)
            item.pack(fill="x", pady=1)
    janela.update_idletasks()
    menu.tela.configure(width=max(178, lateral.winfo_reqwidth()))
    janela.minsize(720, 480)

    campo.bind("<Return>", enviar)
    tk.Button(barra, text="Enviar", command=enviar, bg=verde, fg=fundo, relief="flat",
              padx=18, pady=8, font=("Segoe UI", 11, "bold")).pack(side="right", padx=5)
    mostrar("Ela", "O que vamos fazer hoje? Você pode começar com “Quero estudar inglês amanhã” e completar o horário depois.")
    timer = janela.after(intervalo, silencio)
    timer_agenda = janela.after(500, avisar)
    timer_voz = janela.after(200, acompanhar_voz)
    timer_resposta = None

    def encerrar(evento):
        if evento.widget is janela:
            try:
                import json as _json
                from pathlib import Path as _Path
                _Path(pasta).mkdir(parents=True, exist_ok=True)
                (_Path(pasta) / "ui.json").write_text(
                    _json.dumps({"geometria": janela.geometry()}, ensure_ascii=False),
                    encoding="utf-8")
            except (OSError, ValueError):
                pass
            voz.parar()
            telefone.fechar()
            for tarefa in (timer, timer_agenda, timer_resposta, timer_voz):
                if tarefa is not None:
                    janela.after_cancel(tarefa)
            executor.shutdown(wait=False, cancel_futures=True)
            leituras.shutdown(wait=False, cancel_futures=True)

    janela.bind("<Destroy>", encerrar)
    campo.focus_set()
    def voz_estudio():
        from .estudio import configurar_voz, ler
        try:
            ajustes = ler(Path(pasta)/"estudio"/"voz.json", {})
            configurar_voz(voz, pasta, ajustes)
            status.configure(text="Voz configurada. "+(voz.modo if ajustes else "Padrão do Windows"))
        except (ValueError, TypeError, OSError):
            status.configure(text="Confira os ajustes de voz no Estúdio.")
    if (Path(pasta)/"estudio"/"voz.json").exists():
        voz_estudio()

    def abrir_painel(nome):
        if ocupado:
            status.configure(text="Termine a operação antes de abrir outro painel.")
            return
        paineis = dict(
                       planejar=montar_plano, sequencias=editar_sequencias,
                       celular=telefone.abrir, pastas=gerenciar_pastas, atalhos=atalhos_pc,
                       conectores=atalhos_conectores, resenha=resenha, momento=novo_momento,
                       vozestudio=voz_estudio)
        paineis[nome]()
    janela.abrir_painel = abrir_painel
    return janela
