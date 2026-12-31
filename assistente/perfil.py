"""Previsão de preferências com uma rede pequena treinada localmente."""
import re
from pathlib import Path

from .aprendizado import prever, escolher_pergunta
from .memoria import episodios
from .memoria.associativa import Memoria
from .memoria.iniciativa import Recordacoes
from .memoria.momentos import Momentos, chave, descrever

DESCONHECIDO = "Ainda não entendi. Tente “gosto de chuva” ou “chuva = janela”."


def limpar(texto):
    return " ".join(texto.casefold().split()).strip(" .!?")


def tema_ambiguo(tema):
    # Valide cada tema antes de salvar qualquer parte de uma declaração composta.
    return bool(re.search(r"[,;!?]|\b(?:talvez|ou|mas|acho que|nao|nem|nunca|sera que|quem sabe|"
                          r"depende|do que|em vez de|prefiro|gosto|curto|e|porem|se|tambem|"
                          r"provavelmente|so que|ainda|agora)\b", chave(tema)))


class Perfil:
    def __init__(self, pasta):
        self.arquivo = Path(pasta) / "perfil.json"
        self.momentos = Momentos(self.arquivo.parent)
        self.rede = Memoria.abrir(Path(pasta) / "lembrancas.json")
        self.eventos = episodios.carregar(self.arquivo)
        self.gostos = {}
        self.referencia = ""
        self.alternativas = ()
        self.atualizar_gostos()
        self.exclusao = None
        self.edicao = None
        self.perguntados = set()
        self.pendente = None
        self.ativo = True
        self.recordacoes = Recordacoes()
        self.treinar()

    def atualizar_gostos(self):
        self.gostos.clear()
        self.comparacoes = {}
        for e in self.eventos:
            tema = e["tema"]
            if e["tipo"] == "passado":
                self.gostos.pop(tema, None)
            else:
                self.gostos[tema] = e["gosta"]
            if not self.gostos.get(tema):
                self.comparacoes = {par: valor for par, valor in self.comparacoes.items() if tema not in par}
            elif e.get("prefere_a") and self.gostos.get(e["prefere_a"]):
                par = frozenset((tema, e["prefere_a"]))
                self.comparacoes[par] = episodios.opiniao(e)

    def comparacoes_atuais(self, tema=None):
        return [valor for par, valor in self.comparacoes.items() if tema is None or tema in par]

    def salvar_opinioes(self, *novos):
        eventos = self.eventos + list(novos)
        episodios.salvar(self.arquivo, eventos)
        self.eventos = eventos
        self.atualizar_gostos()
        self.pendente = None
        self.referencia = novos[0]["tema"] if len(novos) == 1 else ""
        self.treinar()

    def origem(self, tema):
        if tema.startswith("#"):
            item = next((i for i in self.momentos.itens if "#"+str(i["id"]) == tema), None)
            if not item:
                return "Não encontrei esse momento."
            self.referencia = tema
            return (descrever(item) + f"\nOrigem · {item['origem']} · registro em {item['registro']}" +
                    (f" · revisado em {item['editado']}" if item.get("editado") else ""))
        temas = {e["tema"] for e in self.eventos if chave(e["tema"]) == chave(tema)}
        if tema not in temas and len(temas) == 1:
            tema = temas.pop()
        if not any(e["tema"] == tema for e in self.eventos):
            return "Qual preferência ou momento? Use /origem café ou /origem #1."
        self.referencia = tema
        atual = ("gosta de " if self.gostos.get(tema) else "não gosta de ") + tema
        if tema not in self.gostos:
            atual = f"sem opinião atual registrada sobre {tema}"
        atual = " • ".join([atual, *self.comparacoes_atuais(tema)])
        return f"Hoje · {atual}\nOrigem e histórico\n" + episodios.historico(self.eventos, tema)

    def troca(self, antigo, novo):
        passado = episodios.novo(antigo, True, None, "declaração sobre o passado", False)
        passado["tipo"] = "passado"
        atual = episodios.novo(novo, True, self.gostos.get(novo), "preferência declarada", False)
        self.salvar_opinioes(passado, atual)
        self.referencia = novo
        return f"Agora você prefere {novo}. Guardei {antigo} no histórico, sem presumir rejeição."

    def declarar_par(self, primeiro, segundo, prefere, mudou):
        if (chave(primeiro) == chave(segundo) or any(tema_ambiguo(t) for t in (primeiro, segundo))
                or any(self.grafia_duvidosa(t) for t in (primeiro, segundo))):
            return "Pode esclarecer os dois assuntos separadamente? Mantive o histórico."
        if prefere and self.gostos.get(segundo) is False:
            return f"Você passou a gostar de {segundo} ou só prefere essa opção entre as duas? Não alterei o perfil."
        a = episodios.novo(primeiro, not mudou, self.gostos.get(primeiro), "declaração", False)
        origem = "preferência declarada" if prefere else "declaração"
        b = episodios.novo(segundo, True, self.gostos.get(segundo), origem, False)
        if prefere and not mudou:
            b["prefere_a"] = primeiro
        self.salvar_opinioes(a, b)
        if mudou:
            return f"Você não gosta mais de {primeiro} e {'prefere' if prefere else 'gosta de'} {segundo}."
        if prefere:
            return f"Você gosta de {primeiro}, mas prefere {segundo}."
        return f"Você gosta de {primeiro} e também de {segundo}."

    def grafia_duvidosa(self, tema):
        return tema not in self.gostos and any(chave(t) == chave(tema) for t in self.gostos)

    def treinar(self):
        self.previsoes = prever(self.rede, self.gostos)

    def guardar_momento(self, texto, pessoas="", lugar="", data="", juntos=False, origem="relato"):
        self.exclusao = None
        self.edicao = None
        resultado = self.momentos.guardar(texto, pessoas, lugar, data, juntos, origem)
        self.referencia = f"#{self.momentos.proximo-1}"
        return resultado

    def consultar_momentos(self, tema):
        itens = self.momentos.buscar(tema)
        if len(itens) == 1:
            self.referencia = f"#{itens[0]['id']}"
        elif len(itens) >= 2:
            self.alternativas = tuple(f"#{i['id']}" for i in itens[:2])
        return "\n\n".join(map(descrever, itens)) or "Nenhum momento encontrado."

    def juntos(self):
        relatos = self.momentos.listar(juntos=True)
        conversas = episodios.interacoes(self.eventos)
        if conversas:
            return relatos + "\n\nPerguntas que fiz na conversa\n" + conversas
        return relatos

    def registrar(self, tema, gosta, origem="declaração", corrigir=False):
        if self.grafia_duvidosa(tema):
            return "Encontrei uma grafia parecida. Use o tema exato de /perfil para evitar confusão."
        if tema_ambiguo(tema):
            return "Qual é sua preferência atual? Diga uma por vez."
        if corrigir and tema not in self.gostos:
            return "Ainda não tenho uma preferência para corrigir sobre esse tema."
        evento = episodios.novo(tema, gosta, self.gostos.get(tema), origem, corrigir)
        self.salvar_opinioes(evento)
        return f"{evento['tipo'].capitalize()} registrada." if corrigir else f"Vou lembrar que você {'gosta' if gosta else 'não gosta'} de {tema}."

    def esquecer(self, tema):
        pares = [(a, b) for a, b in self.rede.pares if tema not in (a, b)]
        if len(pares) != len(self.rede.pares):
            rede = Memoria(pares)
            rede.salvar(self.arquivo.with_name("lembrancas.json"))
            self.rede = rede
        eventos = [e for e in self.eventos if e["tema"] != tema]
        if len(eventos) != len(self.eventos):
            eventos = [{k: v for k, v in e.items() if k != "prefere_a"}
                       if e.get("prefere_a") == tema else e for e in eventos]
            episodios.salvar(self.arquivo, eventos)
            self.eventos = eventos
            self.atualizar_gostos()
        self.perguntados.discard(tema)
        self.treinar()
        return "Assunto esquecido."

    def iniciativa(self):
        if not self.ativo or self.pendente or self.exclusao or self.edicao or self.recordacoes.convite:
            return
        convite = self.recordacoes.sugerir(self.momentos.itens)
        if convite:
            return convite
        opcoes = [t for t in self.rede.nomes if t not in self.gostos and t not in self.perguntados]
        if not opcoes:
            return
        # Prioriza os assuntos sobre os quais a rede está mais incerta.
        tema = escolher_pergunta(opcoes, self.previsoes)
        self.perguntados.add(tema)
        self.pendente = tema
        return f"Fiquei curiosa. Você gosta de {tema}? (sim, não ou pular)"

    def responder(self, texto):
        linha = limpar(texto)
        ultima, self.referencia = self.referencia, ""
        opcoes, self.alternativas = self.alternativas, ()
        if self.edicao:
            previa, self.edicao = self.edicao, None
            if texto.strip().casefold() == "/confirmar":
                return self.momentos.editar(*previa)
            if linha == "/cancelar":
                return "Edição cancelada."
        if self.exclusao:
            tema, ids = self.exclusao
            self.exclusao = None
            if texto.strip().casefold() == "/confirmar":
                self.momentos.apagar(ids)
                return self.esquecer(tema) if tema else "Momento apagado."
            if linha == "/cancelar":
                return "Exclusão cancelada."
        comando, _, tema = linha.partition(" ")
        pergunta = "?" in texto or "？" in texto
        resposta_exata = texto.strip().casefold()
        if resposta_exata not in ("sim", "não", "nao", "pular") and linha not in (
                "por quê", "por que", "porquê", "/motivo"):
            self.pendente = None
        if pergunta and (linha in ("sim", "não", "nao", "pular", "/recordar ligar", "/recordar desligar",
                                   "/pausar", "/retomar") or "=" in linha or comando in (
                                       "/apagar", "/esquecer", "/editar", "/guardar", "/juntos", "/corrigir")):
            self.recordacoes.convite = ()
            return "Não alterei sua memória. Pode esclarecer o pedido?"
        recordacao = self.recordacoes.responder(resposta_exata, self.momentos.itens)
        if recordacao:
            self.pendente = None
            return recordacao
        if linha == "/recordar":
            return "Use /recordar ligar ou /recordar desligar. Só entram momentos marcados como compartilhados."
        if linha in ("por quê", "por que", "porquê", "/motivo") and self.pendente:
            if self.pendente not in self.previsoes:
                return "Não tenho uma previsão confiável para esse assunto. Você pode responder sim, não ou pular."
            return "A rede tinha pouca certeza sobre esse assunto entre os que restavam. Só uso sua resposta para registrar um gosto."
        if not ultima and opcoes and linha in ("de onde veio isso", "como você sabe disso", "qual a origem"):
            self.alternativas = opcoes
            return f"De qual momento? {opcoes[0]} ou {opcoes[1]}? Também pode usar /origem #ID."
        if comando == "/origem" or linha in ("de onde veio isso", "de onde você sabe disso",
                "como você sabe", "como você sabe disso", "por que você lembra disso", "qual a origem"):
            return self.origem(tema if comando == "/origem" and tema else ultima)
        consulta = re.fullmatch(r"(?:eu (?:ainda )?gosto de|(?:voce )?lembra se (?:eu )?gosto de|como voce sabe que (?:eu )?gosto de) (.+)", chave(linha))
        if consulta and (pergunta or not linha.startswith("eu ")):
            return self.origem(linha[-len(consulta[1]):])
        if opcoes and linha in ("o primeiro", "o segundo", "a primeira", "a segunda"):
            return self.origem(opcoes[int("segund" in linha)])
        if comando == "/editar":
            self.pendente = None
            self.edicao, resposta = self.momentos.previa(texto)
            return resposta
        if comando == "/juntos" and not tema:
            return self.juntos()
        if comando in ("/guardar", "/juntos"):
            partes = texto.strip().split(maxsplit=1)
            campos = partes[1].split("|") if len(partes) == 2 else []
            if not campos or not campos[0].strip() or len(campos) > 4:
                return "Use /guardar relato | pessoas | lugar | data. Só o relato é obrigatório."
            campos += [""] * (4 - len(campos))
            return self.guardar_momento(*campos, juntos=comando == "/juntos")
        if comando == "/lembrar":
            return self.consultar_momentos(tema)
        if comando in ("/pessoas", "/lugares"):
            return self.momentos.indice(comando[1:])
        if comando == "/apagar":
            numero = tema.removeprefix("#")
            item = next((i for i in self.momentos.itens if str(i["id"]) == numero), None)
            if not item:
                return "Use /apagar seguido do número de um momento existente."
            self.exclusao = (None, {item["id"]})
            self.pendente = None
            return descrever(item) + "\nApagar este momento e limpar a tela? Digite /confirmar ou /cancelar."
        if linha in ("o que fizemos juntos", "o que fizemos juntas"):
            return self.juntos()
        pedido = re.fullmatch(
            r"(?:(?:voce )?lembra (?:de|da|do)|quem e(?: a| o)?|o que aconteceu(?: em| no| na)?) (.+)",
            chave(linha))
        if pedido:
            return self.consultar_momentos(pedido[1])
        relato = re.fullmatch(r"(?:guarde|lembre) que\s+(.+)", texto.strip(), re.I)
        if relato and not pergunta:
            quando = re.match(r"(hoje|ontem|anteontem)\b", relato[1], re.I)
            return self.guardar_momento(relato[1], data=quando[1] if quando else "")
        if comando in ("/histórico", "/historico"):
            return episodios.historico(self.eventos, tema)
        if comando == "/esquecer":
            ids = {i["id"] for i in self.momentos.buscar(tema, incluir_data=False)} if tema else set()
            if not tema or (not ids and not any(e["tema"] == tema for e in self.eventos) and tema not in self.rede.nomes):
                return "Não encontrei esse assunto. Use /esquecer seguido do tema exato."
            self.exclusao = (tema, ids)
            self.pendente = None
            numeros = ", ".join(f"#{i}" for i in sorted(ids))
            aviso = f"Isso inclui {len(ids)} relato(s) inteiro(s) ({numeros}). " if ids else ""
            return (f"Apagar os episódios e ligações de “{tema}” e limpar a conversa da tela? " + aviso +
                    "Digite /confirmar agora. Qualquer outra mensagem cancela.")
        if linha in ("/pausar", "/retomar"):
            self.ativo = linha == "/retomar"
            self.pendente = None
            return "Perguntas ativadas." if self.ativo else "Perguntas pausadas."
        if linha == "/perfil":
            itens = [("Gosta de " if g else "Não gosta de ") + t for t, g in self.gostos.items()]
            return " • ".join(itens + self.comparacoes_atuais()) or "Ainda não aprendi seus gostos."
        if self.pendente and linha in ("sim", "não", "nao", "pular"):
            if linha == "pular":
                self.pendente = None
                return "Tudo bem."
            return self.registrar(self.pendente, linha == "sim", origem="resposta")
        if linha in ("como você se chama", "qual seu nome", "qual é o seu nome"):
            return "Ainda não escolhi meu nome."
        if "=" in linha and (linha.startswith("/") or re.search(r"\b(?:nao|talvez|nunca|nem|ou)\b", chave(linha))):
            return "Não registrei uma ligação. Diga dois conceitos sem ressalvas."
        if "=" in linha:
            self.rede.ensinar(*linha.split("=", 1))
            self.rede.salvar(self.arquivo.with_name("lembrancas.json"))
            self.treinar()
            return "Aprendi essa ligação."
        if pergunta:
            return DESCONHECIDO
        par = re.fullmatch(
            r"(?:eu )?(?:(ainda|n[aã]o) )?gosto( mais)? de (.+?)(?:,? (?:mas|e) |, (?=agora |hoje ))"
            r"(?:(?:hoje|agora) )?(?:eu )?(tamb[eé]m )?(prefiro|gosto de|de) (.+)", linha)
        if par:
            estado, mais, primeiro, tambem, verbo, segundo = par.groups()
            mudou = estado in ("não", "nao")
            if ((mais and not mudou) or (verbo == "de" and not tambem)
                    or (mudou and verbo == "de") or (tambem and verbo == "prefiro")):
                return "De quais opções você gosta? Mantive o perfil."
            return self.declarar_par(primeiro, segundo, verbo == "prefiro", mudou)
        troca = re.fullmatch(r"(?:antes )?(?:eu )?gostava de (.+?)[, ]+(?:mas )?(?:agora|hoje) (?:eu )?(?:prefiro|gosto de) (.+)", linha)
        if troca:
            if any(map(self.grafia_duvidosa, troca.groups())):
                return "Confira a grafia em /perfil. Mantive as preferências anteriores."
            if any(map(tema_ambiguo, troca.groups())) or chave(troca[1]) == chave(troca[2]):
                return "Você continua gostando desse assunto? Não alterei o histórico."
            return self.troca(*troca.groups())
        contraste = re.fullmatch(r"(?:eu )?gostava de (.+?)[, ]+(?:mas )?(?:agora|hoje) (?:eu )?n[aã]o(?: gosto)?(?: mais)?", linha)
        if contraste:
            return self.registrar(contraste[1], False, origem="antes gostava, hoje não")
        if linha in ("mudei de ideia", "mudei de opinião"):
            self.referencia = ultima
            return f"Como você se sente sobre {ultima} agora?" if ultima in self.gostos else "Sobre qual assunto? Qual é sua opinião agora?"
        if linha in ("não gosto mais", "eu não gosto mais", "na verdade não gosto", "agora eu gosto", "agora gosto"):
            if ultima not in self.gostos:
                return "De qual assunto? Diga, por exemplo, “não gosto mais de café”."
            return self.registrar(ultima, linha.startswith("agora"))
        linha = re.sub(r"^(?:na verdade|mudei de ideia|hoje)[, ]+", "", linha)
        prefere = re.fullmatch(r"(?:agora )?(?:eu )?prefiro (.+)", linha)
        if prefere:
            return self.registrar(prefere[1], True, origem="preferência declarada")
        corrigir = comando == "/corrigir"
        frase = re.fullmatch(r"(?:agora )?(?:eu )?(?:(?:ainda|tamb[eé]m) )?(?:(não|nao|já não) )?(?:gosto(?: mais)? de|curto) (.+)", tema if corrigir else linha)
        if frase:
            return self.registrar(frase[2], not frase[1], corrigir=corrigir)
        if corrigir:
            return "Exemplo de correção — /corrigir não gosto de café"
        if linha in self.gostos:
            self.referencia = linha
            return f"Você disse que {'gosta' if self.gostos[linha] else 'não gosta'} de {linha}."
        itens = self.rede.lembrar(linha)
        if itens:
            return ", ".join(n if d else n + " (indireta)" for n, d in itens)
        return DESCONHECIDO
