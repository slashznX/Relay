"""Roteamento exclusivo de entradas digitadas pelo usuário na janela local."""
import re
from pathlib import Path

from .agenda import Agenda
from .planejamento.conversa import Conversa, ajustar_lembrete
from .pesquisa import Pesquisa, traduzir_busca
from .audicao.contexto import ContextoSonoro
from .computador import Computador
from .computador.acoes import Acoes
from .linguagem.pedidos import traduzir
from .discord import Discord
from .integracoes import Conectores
from .linguagem import Sugerir
from .memoria.biografia import Biografia
from .memoria.diario import Diario
from .memoria.convites import Convites
from .perfil import Perfil, DESCONHECIDO
from .rotinas import Rotinas
from .whatsapp import WhatsApp
from .planejamento import Planejador, traduzir_plano
from .planejamento.sequencias import Sequencias, traduzir_fluxo
from .planejamento.decisao import pedido_decisao, recomendar


AJUDA = """Memória · /origem café, /origem #1, /lembrar [termo], /juntos, /perfil e /histórico
Pesquisar · /pesquisa ou pesquise no Google sistema solar
Equipe local · /equipe inglês, /sensor 24, /fluxo ensaiar nome\nConversa · quero estudar inglês amanhã, às nove, melhor às dez, como ficou?\nAprendizado · /completar seguido de algumas palavras
Som · /audio, o que você ouviu no PC, e o tom?
História · /historia linha ou /historia relacionados 1
Diário · /diario semana ou /diario juntos
Convites opcionais · /recordar ligar ou /iniciativa ligar para resumos e planos
Rotinas · /rotina criar Ler um capítulo
Agenda · me lembre em 15 minutos de alongar
Planos · organize meu dia ou quero estudar inglês por 45 minutos
Prioridades · tenho 20 minutos, o que devo fazer?
Sequências · resuma meu dia, salve um resumo da semana ou use /fluxo
Windows · abra a calculadora ou use /pc
Atalhos · /acao listar ou abra o aplicativo chrome
Discord · /discord demo para experimentar sem conta
WhatsApp · /whatsapp para consultar exportações ou preparar um rascunho
Conectores · /conector demo para simular ou /conector listar
Privacidade · /limpar limpa a janela. /cancelar descarta prévias.
Os avisos da agenda aparecem enquanto o programa está aberto."""


def destino(entrada):
    pesquisa = traduzir_busca(entrada)
    if pesquisa != entrada or entrada.strip().casefold().startswith(("/pesquisa ","/completar ")):
        return pesquisa.split()[0].casefold(),pesquisa.strip()
    texto = traduzir_fluxo(traduzir_plano(traduzir(entrada).strip())).strip()
    if not texto:
        return "", ""
    if texto.casefold().startswith("/diário"):
        texto = "/diario" + texto[7:]
    pedido = re.fullmatch(r"como foi (?:o meu dia|meu dia|o dia de hoje|a minha semana|minha semana|a nossa semana|ontem)[?!.]*", texto, re.I)
    if pedido:
        periodo = "semana" if "semana" in texto.casefold() else "ontem" if "ontem" in texto.casefold() else "hoje"
        return "/diario", "/diario " + periodo
    if re.match(r"me lembr[ae] ", texto, re.I) or re.match(r"lembrar (em |às |\d)", texto, re.I):
        return "/agenda", texto
    app = re.fullmatch(r"(?:abra|abrir|abre) (?:a |o )?(calculadora|bloco de notas|paint)[.!]?", texto, re.I)
    if app:
        return "/pc", "/pc abrir " + app[1].casefold()
    nota = re.fullmatch(r"(?:crie|criar) (?:uma )?nota (.+?)\s*:\s*(.+)", texto, re.I)
    if nota:
        return "/pc", f"/pc nota {nota[1]} | {nota[2]}"
    return texto.split(maxsplit=1)[0].casefold(), texto


class Central:
    def __init__(self, pasta):
        pasta = Path(pasta)
        self.pasta = pasta
        self.perfil = Perfil(pasta)
        self.som = ContextoSonoro()
        self.sugestoes = None
        self.agenda = Agenda(pasta)
        self.convites = Convites(self.agenda.arquivo)
        self.online = False
        self.modulos = {
            "/pesquisa": Pesquisa(),
            "/pc": Computador(pasta),
            "/acao": Acoes(pasta),
            "/discord": Discord(pasta),
            "/whatsapp": WhatsApp(pasta),
            "/conector": Conectores(pasta),
            "/agenda": self.agenda,
            "/plano": Planejador(self.agenda),
            "/historia": Biografia(self.perfil),
            "/diario": Diario(self.perfil),
            "/rotina": Rotinas(pasta),
        }
        self.modulos["/fluxo"] = Sequencias(self.modulos)
        self.conversa = Conversa(self.modulos["/plano"])

    def cancelar(self, exceto=None):
        if exceto != "/plano":
            self.conversa.limpar()
        for nome, modulo in self.modulos.items():
            if nome != exceto:
                modulo.cancelar()
        self.convites.pendente = ""
        self.perfil.exclusao = None
        self.perfil.edicao = None
        self.perfil.referencia = ""
        self.perfil.alternativas = ()
        self.perfil.pendente = None
        self.perfil.recordacoes.convite = ()

    def iniciativa(self):
        from time import monotonic
        if self.conversa.vence > monotonic():
            return
        if any(getattr(m, "pendente", None) or getattr(m, "_pendente", None)
               for m in self.modulos.values()):
            return
        if self.convites.pendente:
            return
        p = self.perfil
        if p.ativo and not (p.pendente or p.exclusao or p.edicao or p.recordacoes.convite):
            convite = self.convites.sugerir()
            if convite:
                return convite
        return self.perfil.iniciativa()

    def responder(self, entrada):
        bruto = entrada.strip().casefold()
        # A confirmação nunca é reconstruída a partir de pontuação ou de uma tradução.
        if (re.match(r"^/(?:\w+\s+)?confirmar\b", bruto)
                and not re.fullmatch(r"/(?:\w+ )?confirmar", bruto)):
            self.cancelar()
            return "Não confirmei nada. Peça uma nova prévia e use o comando exato."
        convite = self.convites.responder(bruto)
        if convite in ("/plano agora", "resuma meu dia"):
            entrada = convite
        elif convite:
            self.cancelar()
            return convite
        nome, texto = destino(entrada)
        if (self.conversa.vence and not bruto.startswith("/")
                and texto in ("/agenda listar", "/agenda hoje", "/agenda feitas")):
            # Uma consulta paralela mantém o rascunho, sem autorizar a proposta anterior.
            self.conversa.descartar_previa()
            self.cancelar(exceto="/plano")
            return self.agenda.executar(texto)
        if self.agenda.ultimo:
            resposta = ajustar_lembrete(self.agenda, entrada)
            if resposta:
                self.cancelar(exceto="/agenda")
                return resposta
        try:
            resposta = self.conversa.responder(entrada)
        except ValueError as erro:
            self.cancelar()
            return str(erro)
        if resposta is not None:
            self.cancelar(exceto="/plano")
            return resposta
        comando = entrada.strip().partition(" ")[0].casefold()
        if comando == "/sensor":
            from .equipe import sensor
            self.cancelar()
            return sensor(entrada.strip().partition(" ")[2])
        if comando == "/equipe":
            from .equipe import reunir
            self.cancelar()
            return reunir(self, entrada.strip().partition(" ")[2])
        if entrada.strip().split(maxsplit=1)[:1] and entrada.split()[0].casefold()=="/completar":
            from .linguagem.modelo import completar
            self.cancelar()
            return completar(self.pasta,entrada.strip().partition(" ")[2])
        som = self.som.responder(entrada)
        if som is not None:
            self.cancelar()
            return som
        decisao = pedido_decisao(entrada)
        if decisao:
            self.cancelar()
            return recomendar(self.agenda, int(decisao[1]) if decisao[1] else None)
        if not bruto.startswith("/") and re.search(r"[?？]|\b(?:talvez|n[aã]o|nem|nunca|quem sabe|acho que|ser[aá] que)\b", bruto):
            if (texto.startswith(("/pc abrir ", "/pc nota ", "/pc volume ", "/acao abrir ", "/acao pasta ",
                                 "/acao midia ", "/acao site ", "/conector consultar ", "/conector enviar ",
                                 "/whatsapp rascunho ", "/pesquisa "))
                    or (nome == "/agenda" and not texto.startswith("/agenda listar") and not texto.startswith("/agenda hoje"))
                    or texto.startswith(("/rotina criar ", "/plano retomar ", "/plano estudar "))):
                self.cancelar()
                return "Não executei nenhuma ação. Pode fazer um pedido direto?"
        if nome == "/rede":
            self.cancelar()
            if texto.casefold() in ("/rede ligar", "/rede desligar"):
                self.online = texto.casefold() == "/rede ligar"
            return ("Conexões permitidas nesta sessão. Use /rede desligar para voltar ao modo local."
                    if self.online else "Modo local. Use /rede ligar para permitir integrações nesta sessão.")
        if nome in self.modulos:
            self.cancelar(exceto=nome)
            if nome in ("/acao","/pesquisa","/conector"):
                self.modulos[nome].online = self.online
            if not self.online:
                if nome == "/discord":
                    partes = texto.casefold().split()
                    if (not self.modulos[nome].demonstracao and len(partes) > 1 and
                            partes[1] in ("status", "servidores", "canais", "ler", "compor", "confirmar")):
                        self.modulos[nome].cancelar()
                        return "Modo local. Use /discord demo para simular ou /rede ligar para conectar."
                if nome == "/whatsapp" and texto.casefold() == "/whatsapp confirmar":
                    self.modulos[nome].cancelar()
                    return "Modo local. Use /rede ligar e refaça o rascunho antes de abrir o WhatsApp."
                if nome == "/conector":
                    partes = texto.casefold().split()
                    if len(partes) > 1 and partes[1] in ("consultar", "enviar", "confirmar"):
                        self.modulos[nome].cancelar()
                        return "Modo local. Use /rede ligar para acessar conectores reais ou /conector demo."
            # Nunca reencaminhar a saída dos módulos como uma nova entrada.
            resultado = self.modulos[nome].executar(texto)
            if nome == "/whatsapp" and not self.online and self.modulos[nome].pendente:
                previa = self.modulos[nome].pendente.resumo()
                self.modulos[nome].cancelar()
                return previa + "Simulação local. Para abrir, use /rede ligar e refaça o rascunho."
            return resultado
        if nome in ("/ajuda", "/cancelar", "/limpar"):
            self.cancelar()
            if nome == "/limpar":
                self.som.limpar()
            return {"/ajuda": AJUDA, "/cancelar": "Ações pendentes canceladas.",
                    "/limpar": "Conversa removida da tela."}[nome]
        for modulo in self.modulos.values():
            modulo.cancelar()
        resposta = self.perfil.responder(texto)
        if resposta == DESCONHECIDO:
            if self.sugestoes is None:
                from .linguagem.exemplos import EXEMPLOS, ESTUDO
                self.sugestoes = Sugerir({**EXEMPLOS, "/plano": ESTUDO})
            return self.sugestoes.sugerir(texto) or resposta
        return resposta
