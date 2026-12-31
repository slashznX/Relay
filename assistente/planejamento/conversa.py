"""Rascunho curto de estudo. Só o Planejador pode confirmar e persistir."""
from datetime import timedelta
import re
from time import monotonic
from ..memoria.momentos import chave

HORAS = "zero uma duas tres quatro cinco seis sete oito nove dez onze doze treze quatorze quinze dezesseis dezessete dezoito dezenove vinte".split()
NUMEROS = {nome: i for i, nome in enumerate(HORAS)}
NUMEROS.update(um=1, dois=2, catorze=14)
HORA = r"(\d{1,2}|"+ "|".join(NUMEROS) + r")(?:(?:h|:)(\d\d)?| (?:horas?))?( da (?:manha|tarde|noite))?"
DIA = r"(hoje|amanha|\d\d/\d\d/\d{4})"
MIN = r"(?:por |durante )?(\d{1,3}) *(minutos?|min|m|horas?)"
OPINIAO = re.compile(r"^(?:(?:na verdade|hoje|agora|antes|mudei de ideia)[, ]+)?"
                     r"(?:eu )?(?:ainda |tambem )?(?:ja )?(?:nao )?(?:gosto|gostava|prefiro|curto)\b")
INCERTEZA = re.compile(r"[?？]|\b(?:nao|nunca|jamais|nem|talvez|acho que|sera|quem sabe|"
                       r"pode ser|em duvida|tenho duvidas?|na duvida|possivelmente|provavelmente)\b")
ENCERRAR = re.compile(r"(?:deixa (?:pra|para) depois|esquec[ae](?: isso)?|cancel(?:ar?|e)|"
                      r"nao quero(?: mais)?(?: estudar)?|(?:mud[ae]|vamos mudar) de assunto|"
                      r"outro assunto|(?:agora )?(?:quero|vamos) falar (?:de|sobre) .+)")


def hora(m):
    h = NUMEROS.get(m[1], m[1])
    h, minuto = int(h), int(m[2] or 0)
    if m[3] and not 1 <= h <= 12:
        return ""
    if m[3]:
        h = h % 12 + (0 if m[3].endswith("manha") else 12)
    return f"{h:02}:{minuto:02}" if h < 24 and minuto < 60 else ""


def ajustar_lembrete(agenda, entrada):
    from ..agenda import formatar
    from .motor import horario
    s = chave(entrada).rstrip(".!?")
    if s == "/agenda confirmar":
        return
    if OPINIAO.match(s):
        agenda.cancelar()
        return
    if agenda.relogio() >= agenda.vence_contexto:
        agenda.cancelar()
        return "A qual lembrete você se refere?" if s.startswith(("as ", "melhor as ")) else None
    if agenda.pendente and agenda.relogio() >= agenda.pendente[1]:
        agenda.pendente = None
    original = agenda.ultimo
    if s in ("como ficou", "onde paramos", "e o lembrete"):
        if agenda.pendente:
            return "Prévia · " + formatar(agenda.pendente[2]) + "\nUse /agenda confirmar em 60 s."
        return formatar(original)
    ajuste = re.sub(r"^(?:melhor|na verdade|mude para|corrigindo|troque para)[, ]+", "", s)
    if "?" in entrada or "？" in entrada:
        agenda.cancelar()
        return None
    if not re.match(r"(?:as |amanha\b|hoje\b|\d{1,2}[:h])", ajuste):
        return
    atual = agenda.pendente[2] if agenda.pendente else original
    agenda.pendente = None
    momento = re.fullmatch("(?:"+DIA+r" )?(?:as )?(.+)", ajuste)
    m = re.fullmatch(HORA, momento[2]) if momento else None
    if not m or not hora(m):
        return "Qual horário para esse lembrete? Diga, por exemplo, amanhã às 10:00."
    dia = momento[1]
    if not dia and atual[2]:
        from datetime import datetime
        dia = datetime.fromisoformat(atual[2]).strftime("%d/%m/%Y")
    agora = agenda.relogio()
    try:
        novo = horario(f"{dia or ''} {hora(m)}".strip(), agora)
    except ValueError as erro:
        return str(erro)
    proposta = (original[0], original[1], novo.isoformat())
    agenda.pendente = (original, agora+timedelta(seconds=60), proposta)
    return f"Antes · {formatar(original)}\nPrévia · {formatar(proposta)}\nUse /agenda confirmar em 60 s."


class Conversa:
    def __init__(self, plano):
        self.plano = plano
        self.limpar()

    def limpar(self):
        self.tema = self.dia = self.hora = ""
        self.opcoes = []
        self.minutos = 45
        self.numero = None
        self.resumo = ""
        self.vence = 0

    def descartar_previa(self):
        self.plano.cancelar()
        self.resumo = self.hora = ""
        self.opcoes = []

    def data(self, dia):
        if "/" in dia:
            return dia
        hoje = self.plano.agora().date()
        return (hoje + timedelta(days=int(dia == "amanha"))).strftime("%d/%m/%Y")

    def mostrar(self):
        if not self.tema:
            return "Qual matéria você quer estudar?"
        if self.opcoes:
            return "Qual horário? " + " ou ".join(self.opcoes) + "?"
        if not self.hora:
            return f"Estudar {self.tema} por {self.minutos} min. A que horas?"
        if not self.dia:
            return f"Às {self.hora}. Hoje ou amanhã?"
        quando = f"{self.dia} {self.hora}"
        if self.numero:
            comando = f"/plano retomar {self.numero} {quando}"
        else:
            comando = f"/plano estudar {self.tema} por {self.minutos} minutos {quando}"
        self.resumo = self.plano.executar(comando)
        return self.resumo

    def responder(self, entrada):
        if self.vence and monotonic() > self.vence:
            self.plano.cancelar()
            self.limpar()
        texto = " ".join(entrada.split()).rstrip(".!?？")
        s = chave(texto)
        if entrada.strip().casefold() == "/plano confirmar" and self.tema:
            resultado = self.plano.executar("/plano confirmar")
            if self.plano.pendente:
                self.resumo = resultado
            if self.plano.confirmado:
                self.numero = self.plano.confirmado
            return resultado
        if s.startswith("/"):
            self.limpar()
            return None
        if s in ("como ficou", "onde paramos", "como ficou o plano", "e o plano"):
            if not self.vence:
                return self.plano.executar("/plano agora") if s == "onde paramos" else None
            if self.plano.pendente:
                if monotonic() >= self.plano.pendente.vence:
                    self.plano.cancelar()
                    self.limpar()
                    return "A prévia expirou. Peça outra antes de confirmar."
                return self.resumo + "\nA consulta não renova a confirmação."
            if self.numero:
                return self.plano.executar(f"/plano ver {self.numero}")
            if self.tema and self.hora and self.dia:
                return "Não há uma prévia ativa. Peça outra proposta."
            return self.mostrar()
        inicio = re.fullmatch(r"(?:(?:quero|preciso|vou|planeje|bora) )?estudar(?: (.*))?", s)
        ajuste = re.sub(r"^(?:na verdade|melhor|corrigindo|mude para|troque para|quis dizer)[, ]+", "", s)
        if OPINIAO.match(s):
            self.limpar()
            return None
        if self.vence and ENCERRAR.fullmatch(s):
            self.limpar()
            self.plano.cancelar()
            return "Descartei o rascunho. Os horários salvos continuam iguais."
        if (inicio or self.vence) and INCERTEZA.search(chave(entrada)):
            escolhendo = bool(self.opcoes)
            self.descartar_previa()
            # Só preserve a matéria quando a dúvida for sobre a escolha de horário.
            sobre_hora = re.fullmatch(
                r"(?:(?:nao|nem|talvez|melhor|acho que|sera que)[, ]+)*"
                r"(?:(?:as )?" + HORA + r"|[oa] (?:primeir|segund)[oa])(?:,? nao)?", s)
            if self.tema and (sobre_hora or (escolhendo and s in ("nao sei", "nao tenho certeza", "estou em duvida"))):
                return "Não escolhi horário. " + self.mostrar()
            self.limpar()
            return "Não alterei o plano. Qual matéria e horário você quer?"
        if inicio and ("|" in texto or len(texto) > 250 or not entrada.isprintable()):
            self.limpar()
            self.plano.cancelar()
            return "Informe uma única matéria e horário por vez."
        if inicio:
            self.plano.cancelar()
            self.limpar()
            self.vence = monotonic()+300
            resto = inicio[1] or ""
            materia = re.split(r"(?:^| )(?=(?:por |durante |\d+ *(?:min|hora)|hoje\b|amanha\b|as |\d{1,2}[:h]))", resto, maxsplit=1)[0]
            if " ou " in materia:
                return "Qual matéria você quer estudar? Escolha uma por vez."
            if materia:
                self.tema = texto[inicio.start(1):inicio.start(1)+len(materia)]
            ajuste = resto[len(materia):].strip()
        elif not self.vence:
            if s.startswith(("melhor as ", "na verdade as ", "corrigindo para ")):
                return "Qual plano? Use “retomar plano 1 amanhã às 10:00” com o número correto."
            return None
        elif (not self.tema and not re.fullmatch(HORA+"|"+DIA, s)
              and re.fullmatch(r"[a-z -]{1,60}", s) and len(s.split()) < 4
              and not s.startswith(("gosto ", "prefiro ", "abra ", "me ", "as ", "hoje ", "amanha "))
              and " ou " not in s and s not in ("sim", "confirmar", "cancelar")):
            self.tema = texto
            ajuste = ""
        elif self.opcoes and ajuste in ("o primeiro", "o segundo", "a primeira", "a segunda"):
            ajuste = self.opcoes[int("segund" in ajuste)]
        elif ajuste != s and re.fullmatch(r"[a-z -]+", ajuste) and not re.fullmatch(HORA+"|"+DIA, ajuste) and not ajuste.startswith("as "):
            if self.numero:
                self.plano.cancelar()
                return "Para trocar a matéria de um plano salvo, confira /plano listar primeiro."
            self.tema = texto[-len(ajuste):]
            ajuste = ""
        elif not re.match(r"(?:as |hoje\b|amanha\b|\d|por |durante )", ajuste) and not re.fullmatch(HORA, ajuste):
            self.limpar()
            return None

        self.plano.cancelar()
        self.vence = monotonic()+300
        duracao = re.search(r"(?:^| )"+MIN+r"\b", ajuste) if not ajuste.startswith("as ") else None
        if duracao:
            minutos = int(duracao[1]) * (60 if duracao[2].startswith("hora") else 1)
            if self.numero:
                return "A retomada mantém a duração do plano salvo. Qual o novo horário?"
            if not 15 <= minutos <= 240:
                return "Quantos minutos? Escolha entre 15 e 240."
            self.minutos = minutos
            ajuste = (ajuste[:duracao.start()] + ajuste[duracao.end():]).strip()
        dia = re.search(r"(?:^| )"+DIA+r"\b", ajuste)
        if dia:
            self.dia = self.data(dia[1])
            ajuste = (ajuste[:dia.start()] + ajuste[dia.end():]).strip()
        if ajuste:
            self.opcoes = []
            self.hora = ""
            partes = ajuste.split(" ou ")
            for parte in partes:
                m = re.fullmatch(r"(?:as )?"+HORA, parte)
                if not m or not hora(m) or len(partes) > 2:
                    self.opcoes = []
                    return "Não entendi o horário. Pode indicar um horário único, como 14:30?"
                self.opcoes.append(hora(m))
            if len(self.opcoes) == 1:
                self.hora = self.opcoes.pop()
        return self.mostrar()
