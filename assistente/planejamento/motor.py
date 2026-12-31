"""Planejamento de blocos em horário local, sem acesso a arquivos ou rede."""
from dataclasses import dataclass
from datetime import datetime, timedelta
import re


@dataclass(frozen=True)
class Etapa:
    texto: str
    minutos: int
    tarefa: int | None = None


@dataclass(frozen=True)
class Bloco:
    etapa: Etapa
    inicio: datetime

    @property
    def fim(self):
        return self.inicio + timedelta(minutes=self.etapa.minutos)


@dataclass(frozen=True)
class Objetivo:
    modo: str
    assunto: str
    inicio: datetime
    etapas: tuple[Etapa, ...]
    flexivel: bool = False


def horario(entrada, agora):
    if not entrada:
        return (agora + timedelta(minutes=5)).replace(second=0, microsecond=0)
    m = re.fullmatch(r"(?:(hoje|amanhã|amanha|\d\d/\d\d/\d{4}) +)?(?:[àa]s +)?(\d{1,2}):(\d\d)", entrada, re.I)
    if not m:
        raise ValueError("Use um horário como amanhã às 09:00 ou 25/12/2030 14:00.")
    dia = (m[1] or "").lower()
    try:
        base = datetime.strptime(dia, "%d/%m/%Y") if "/" in dia else agora
        quando = base.replace(hour=int(m[2]), minute=int(m[3]), second=0, microsecond=0)
        if dia.startswith("amanh") or (not dia and quando <= agora):
            quando += timedelta(days=1)
    except (ValueError, OverflowError):
        raise ValueError("Confira a data e a hora.") from None
    if quando <= agora or quando > agora + timedelta(days=366):
        raise ValueError("Escolha um horário futuro dentro dos próximos 366 dias.")
    return quando


def estudo(assunto, minutos):
    # O orçamento inclui as pausas e a revisão.
    if not 15 <= minutos <= 240:
        raise ValueError("Escolha uma sessão entre 15 e 240 minutos.")
    etapas = [Etapa(f"Preparar material de {assunto}", 3)]
    saldo = minutos - 8
    n = (saldo + 34) // 35
    foco, extra = divmod(saldo - 5 * (n - 1), n)
    for i in range(n):
        if i:
            etapas.append(Etapa("Pausa", 5))
        atividade = "Estudar" if not i else "Praticar"
        etapas.append(Etapa(f"{atividade} {assunto} ({i+1}/{n})", foco + int(i < extra)))
    etapas.append(Etapa(f"Revisar {assunto} e anotar dúvidas", 5))
    return tuple(etapas)


def objetivo(entrada, agora, pendencias):
    partes = [v.strip() for v in entrada.split("|")]
    pedido = partes[0]
    estudo_match = re.fullmatch(r"estudar (.+?) por (\d{1,3}) *(?:minutos?|min|m)(?: +(.+))?", pedido, re.I)
    if estudo_match and len(partes) == 1:
        assunto = estudo_match[1].strip()
        if not assunto or len(assunto) > 120:
            raise ValueError("Informe uma matéria de até 120 caracteres.")
        return Objetivo("estudo", assunto, horario(estudo_match[3], agora),
                        estudo(assunto, int(estudo_match[2])))
    dia = re.fullmatch(r"dia(?: +(.+))?", pedido, re.I)
    if dia and len(partes) == 1:
        if not pendencias:
            raise ValueError("Não há tarefas sem horário. Use “crie uma tarefa Ler” para começar.")
        etapas = tuple(Etapa(t, 25, i) for i, t in pendencias[:12])
        return Objetivo("dia", "Tarefas sem horário", horario(dia[1], agora), etapas, True)
    if pedido.casefold().startswith("projeto ") and len(partes) >= 3:
        assunto = pedido[8:].strip()
        if not 1 <= len(assunto) <= 100 or len(partes) > 14:
            raise ValueError("Use um título de até 100 caracteres e de 1 a 12 etapas.")
        etapas = []
        for parte in partes[2:]:
            m = re.fullmatch(r"(\d{1,3})\s+(.{1,160})", parte)
            if not m or not 1 <= int(m[1]) <= 240:
                raise ValueError("Cada etapa precisa de duração de 1 a 240 minutos e descrição.")
            etapas.append(Etapa(f"{assunto} · {m[2]}", int(m[1])))
        return Objetivo("projeto", assunto, horario(partes[1], agora), tuple(etapas))
    raise ValueError("Não identifiquei o objetivo. Use /plano para ver os formatos aceitos.")


def distribuir(meta, ocupados):
    """Projetos e estudos são contínuos. Tarefas avulsas cabem em intervalos separados."""
    janela = sorted(ocupados)
    cursor = meta.inicio
    resultado = []
    desvios = 0
    grupos = [(e,) for e in meta.etapas] if meta.flexivel else [meta.etapas]
    limite = meta.inicio.replace(hour=0, minute=0) + timedelta(days=1)
    for grupo in grupos:
        tamanho = timedelta(minutes=sum(e.minutos for e in grupo))
        for inicio, fim in janela:
            if cursor < fim and cursor + tamanho > inicio:
                cursor = fim.replace(second=0, microsecond=0)
                if cursor < fim:
                    cursor += timedelta(minutes=1)
                desvios += 1
        if cursor + tamanho > limite:
            if meta.flexivel and resultado:
                break
            raise ValueError("Não há espaço suficiente antes da meia-noite. Escolha outro início ou reduza o plano.")
        for etapa in grupo:
            bloco = Bloco(etapa, cursor)
            resultado.append(bloco)
            cursor = bloco.fim
        cursor += timedelta(minutes=5)
    return tuple(resultado), desvios
